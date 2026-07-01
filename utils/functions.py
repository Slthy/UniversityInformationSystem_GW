"""Shared utility functions used across all blueprints."""

from datetime import timedelta

from flask import Blueprint, session

import pymysql

from utils.create_db import DB_CONFIG
from utils.constants import ROLE_ID_TO_NAME

def _has_advising_hold(cursor, student_id):
    """Return whether the given student currently has an active advising hold."""
    cursor.execute('SELECT advising_hold_active FROM students WHERE student_id = %s', (student_id,))
    hold_row = cursor.fetchone() or {}
    return bool(hold_row.get('advising_hold_active', False))


def get_db_connection():
    """
    Create and return a new database connection.

    :return: Active PyMySQL connection object configured using ``DB_CONFIG``.
    :rtype: pymysql.connections.Connection
    """
    return pymysql.connect(**DB_CONFIG)


def build_full_name(first_name=None, last_name=None, middle_name=None):
    """
    Build a normalized full name from person-name components.

    Empty or missing parts are ignored to avoid malformed strings.

    :param first_name: First/given name.
    :param last_name: Last/family name.
    :param middle_name: Optional middle name.
    :return: Space-joined full name (or empty string when all parts are missing).
    :rtype: str
    """
    parts = [
        (first_name or "").strip(),
        (middle_name or "").strip(),
        (last_name or "").strip(),
    ]
    return " ".join(part for part in parts if part)


def to_minutes(t):
    """
    Convert a MySQL TIME-like value to minutes since midnight.

    Accepts either a ``datetime.timedelta`` or a string formatted as ``HH:MM[:SS]``.

    :param t: Time value to convert.
    :type t: datetime.timedelta or str
    :return: Total minutes since midnight.
    :rtype: int
    """
    if isinstance(t, timedelta):
        return int(t.total_seconds() // 60)
    parts = str(t).split(':')
    return int(parts[0]) * 60 + int(parts[1])


def has_time_conflict(current_schedule, new_times):
    """
    Determine whether new meeting times conflict with an existing schedule.

    A conflict occurs if two meetings overlap on the same day with less than
    a 30-minute buffer between them.

    :param current_schedule: Existing meetings (typically from DB query).
    :type current_schedule: list[dict]
    :param new_times: Proposed meetings to check.
    :type new_times: list[dict]
    :return: ``True`` if a conflict exists, otherwise ``False``.
    :rtype: bool
    """
    for new in new_times:
        if not new.get('start_time') or not new.get('end_time'):
            continue
        new_start = to_minutes(new['start_time'])
        new_end = to_minutes(new['end_time'])

        for existing in current_schedule:
            if not existing.get('start_time') or not existing.get('end_time'):
                continue
            if existing['day'] != new['day']:
                continue

            ex_start = to_minutes(existing['start_time'])
            ex_end = to_minutes(existing['end_time'])

            if not (new_start >= ex_end + 30 or new_end <= ex_start - 30):
                return True
    return False


def get_primary_role(cursor, user_id):
    """
    Retrieve the primary role of a user.

    The function prioritizes roles based on a predefined hierarchy. If the
    current schema is unavailable, it falls back to legacy role structures.

    :param cursor: Active database cursor.
    :type cursor: pymysql.cursors.Cursor
    :param user_id: User identifier.
    :type user_id: int
    :return: Role name if found, otherwise ``None``.
    :rtype: str | None
    """
    try:
        cursor.execute(
            """
            SELECT r.role_name
            FROM user_roles ur
            JOIN roles r ON r.role_id = ur.role_id
            WHERE ur.user_id = %s
            ORDER BY FIELD(r.role_name, 'ADMIN','GS','INSTRUCTOR','STUDENT','ADVISOR','CAC','REVIEWER','APPLICANT','ALUMNI','REGISTRAR')
            LIMIT 1
            """,
            (user_id,),
        )
        row = cursor.fetchone()
        if row and row.get('role_name') is not None:
            return row.get('role_name')
    except pymysql.Error as e:
        if not (getattr(e, 'args', ()) and e.args[0] in (1054, 1146)):
            raise

    # fallback legacy implementations
    try:
        cursor.execute(
            '''
            SELECT role_id
            FROM user_roles
            WHERE user_id = %s
            ORDER BY role_id
            LIMIT 1
            ''',
            (user_id,),
        )
        row = cursor.fetchone()
        if row and row.get('role_id') is not None:
            return ROLE_ID_TO_NAME.get(row['role_id'])
    except pymysql.Error as e:
        if not (getattr(e, 'args', ()) and e.args[0] in (1054, 1146)):
            raise

    for sql in (
        'SELECT role FROM users WHERE user_id = %s',
        'SELECT role FROM users WHERE id = %s',
        'SELECT role_id FROM users WHERE user_id = %s',
        'SELECT role_id FROM users WHERE id = %s',
    ):
        try:
            cursor.execute(sql, (user_id,))
            row = cursor.fetchone()
            if not row:
                continue
            if 'role' in row and row['role'] is not None:
                return ROLE_ID_TO_NAME.get(row['role'], row['role'])
            if 'role_id' in row and row['role_id'] is not None:
                return ROLE_ID_TO_NAME.get(row['role_id'])
        except pymysql.Error:
            continue

    return None


def get_user_profile(cursor, user_id):
    """
    Retrieve a merged user profile combining authentication and personal data.

    :param cursor: Active database cursor.
    :type cursor: pymysql.cursors.Cursor
    :param user_id: User identifier.
    :type user_id: int
    :return: Dictionary containing user profile fields, or ``None`` if not found.
    :rtype: dict | None
    """
    cursor.execute(
        """
        SELECT
            u.user_id,
            u.username,
            u.created_at,
            p.person_id,
            p.first_name,
            p.middle_name,
            p.last_name,
            p.email,
            a.address_id,
            a.line_one,
            a.line_two,
            a.city,
            a.state_region,
            a.postal_code,
            a.country_code
        FROM users u
        LEFT JOIN persons p ON p.user_id = u.user_id
        LEFT JOIN addresses a ON a.person_id = p.person_id AND a.is_primary = TRUE
        WHERE u.user_id = %s
        """,
        (user_id,),
    )
    row = cursor.fetchone()
    if not row:
        return None

    role_name = get_primary_role(cursor, user_id)

    return {
        'user_id': row['user_id'],
        'username': row['username'],
        'created_at': row['created_at'],
        'person_id': row['person_id'],
        'fname': row['first_name'],
        'mname': row['middle_name'],
        'lname': row['last_name'],
        'email': row['email'],
        'role': role_name,
        'role_name': role_name,
        'address_id': row['address_id'],
        'line_one': row['line_one'],
        'line_two': row['line_two'],
        'city': row['city'],
        'state': row['state_region'],
        'zip': row['postal_code'],
        'country_code': row['country_code'],
        'full_name': build_full_name(row['first_name'], row['last_name'], row['middle_name']),
    }


def calculate_gpa(courses, cursor):
    """
    Compute GPA from a list of completed courses.

    Courses with grade ``IP`` are excluded.

    :param courses: List of course dictionaries containing ``grade_code`` and ``credit_hours``.
    :type courses: list[dict]
    :param cursor: Active database cursor.
    :type cursor: pymysql.cursors.Cursor
    :return: GPA rounded to two decimal places.
    :rtype: float
    """
    if not courses:
        return 0.0

    total_credits = 0
    total_points = 0

    for course in courses:
        if course['grade_code'] != 'IP':
            cursor.execute(
                'SELECT grade_points FROM grades WHERE grade_code = %s',
                (course['grade_code'],)
            )
            grade_row = cursor.fetchone()
            if grade_row and grade_row['grade_points']:
                total_points += grade_row['grade_points'] * course['credit_hours']
                total_credits += course['credit_hours']

    return round(total_points / total_credits, 2) if total_credits > 0 else 0.0


def _student_id(cursor, user_id):
    """
    Retrieve the student ID associated with a user.

    :param cursor: Active database cursor.
    :param user_id: User identifier.
    :return: Student ID or ``None``.
    """
    cursor.execute('''
        SELECT s.student_id
        FROM students s
        JOIN persons p ON p.person_id = s.person_id
        WHERE p.user_id = %s
    ''', (user_id,))
    row = cursor.fetchone()
    if not row:
        return None
    return row.get('student_id')


def _get_faculty_id(cursor, user_id):
    """
    Retrieve the faculty ID associated with a user.

    :param cursor: Active database cursor.
    :param user_id: User identifier.
    :return: Faculty ID or ``None``.
    """
    cursor.execute('''
        SELECT f.faculty_id
        FROM faculty f
        JOIN persons p ON p.person_id = f.person_id
        WHERE p.user_id = %s
    ''', (user_id,))
    row = cursor.fetchone()
    if not row:
        return None
    return row.get('faculty_id')


def _get_student_id(cursor, user_id):
    """
    Retrieve the student ID associated with a user.

    (Duplicate helper retained for backward compatibility.)

    :param cursor: Active database cursor.
    :param user_id: User identifier.
    :return: Student ID or ``None``.
    """
    return _student_id(cursor, user_id)


def _faculty_subquery() -> str:
    """
    Return a reusable SQL subquery to fetch a faculty ID from a user ID.

    :return: SQL string for faculty lookup.
    :rtype: str
    """
    return """
        SELECT f.faculty_id
        FROM faculty f
        JOIN persons p ON p.person_id = f.person_id
        WHERE p.user_id = %s
    """


def get_user_data(
    cursor,
    viewer_user_id,
    viewer_roles,
    *,
    first_name=None,
    last_name=None,
    student_number=None,
    role_name=None,
    program_id=None,
    semester=None,
    year=None,
    population='all',
):
    """
    Fetch user-centric reporting data with role-scoped visibility and optional filters.

    :param cursor: Active database cursor.
    :param viewer_user_id: Logged-in user id requesting the report.
    :param viewer_roles: Normalized uppercase roles available to the requester.
    :param first_name: Optional partial first-name search.
    :param last_name: Optional partial last-name search.
    :param student_number: Optional exact or partial student number search.
    :param role_name: Optional exact role-name filter.
    :param program_id: Optional program filter.
    :param semester: Optional semester filter (e.g., Spring/Fall).
    :param year: Optional year filter.
    :param population: Optional population report selector.
    :return: List of matching user/report rows.
    """
    normalized_roles = {str(role).upper() for role in (viewer_roles or set())}
    can_view_all = bool({'ADMIN', 'GS', 'REGISTRAR'} & normalized_roles)

    where_clauses = []
    params = []

    if not can_view_all:
        visibility_rules = []
        if 'ADVISOR' in normalized_roles:
            visibility_rules.append(
                """
                s.advisor_id = (
                    SELECT f.faculty_id
                    FROM faculty f
                    JOIN persons fp ON fp.person_id = f.person_id
                    WHERE fp.user_id = %s
                )
                """
            )
            params.append(viewer_user_id)

        if 'REVIEWER' in normalized_roles:
            visibility_rules.append(
                """
                EXISTS (
                    SELECT 1
                    FROM reviews rv
                    JOIN faculty rf ON rf.faculty_id = rv.reviewer_id
                    JOIN persons rp ON rp.person_id = rf.person_id
                    WHERE rv.app_id = a.app_id
                      AND rp.user_id = %s
                )
                """
            )
            params.append(viewer_user_id)

        if 'INSTRUCTOR' in normalized_roles:
            visibility_rules.append(
                """
                EXISTS (
                    SELECT 1
                    FROM enrollment e
                    JOIN course_offerings co ON co.offering_id = e.offering_id
                    JOIN faculty fi ON fi.faculty_id = co.instructor_id
                    JOIN persons ip ON ip.person_id = fi.person_id
                    WHERE e.student_id = s.student_id
                      AND ip.user_id = %s
                )
                """
            )
            params.append(viewer_user_id)

        visibility_rules.append("u.user_id = %s")
        params.append(viewer_user_id)
        where_clauses.append(f"({' OR '.join(visibility_rules)})")

    if first_name:
        where_clauses.append("p.first_name LIKE %s")
        params.append(f"%{first_name.strip()}%")

    if last_name:
        where_clauses.append("p.last_name LIKE %s")
        params.append(f"%{last_name.strip()}%")

    if student_number:
        where_clauses.append("CAST(s.student_id AS CHAR) LIKE %s")
        params.append(f"%{str(student_number).strip()}%")

    if role_name:
        where_clauses.append("EXISTS (SELECT 1 FROM user_roles ur2 JOIN roles r2 ON r2.role_id = ur2.role_id WHERE ur2.user_id = u.user_id AND r2.role_name = %s)")
        params.append(role_name)

    if program_id:
        where_clauses.append("(s.program_id = %s OR a.program_id = %s)")
        params.extend([program_id, program_id])

    if semester:
        where_clauses.append("(a.semester = %s OR grad_term.term_name = %s)")
        params.extend([semester, semester])

    if year:
        where_clauses.append("(a.app_year = %s OR al.graduation_year = %s)")
        params.extend([year, year])

    population_filters = {
        'graduate_applicants': "a.app_id IS NOT NULL",
        'admitted_students': "s.admit_app_id IS NOT NULL",
        'graduating_students': "ga.gs_decision = 'APPROVED'",
        'alumni': "(s.current_status = 'ALUMNI' OR al.alumni_id IS NOT NULL)",
        'current_students': "s.student_id IS NOT NULL AND COALESCE(s.current_status, '') <> 'ALUMNI'",
    }
    if population in population_filters:
        where_clauses.append(population_filters[population])

    where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""

    cursor.execute(
        f"""
        SELECT
            u.user_id,
            p.person_id,
            p.first_name,
            p.last_name,
            p.email,
            s.student_id,
            s.current_status,
            pr.program_id,
            pr.program_code,
            pr.program_name,
            pr.degree_level,
            a.app_id,
            a.semester,
            a.app_year,
            a.workflow_status_code,
            gs.total AS gre_total,
            al.alumni_id,
            al.graduation_year,
            grad_term.term_name AS graduation_term,
            GROUP_CONCAT(DISTINCT r.role_name ORDER BY r.role_name SEPARATOR ', ') AS roles
        FROM users u
        LEFT JOIN persons p ON p.user_id = u.user_id
        LEFT JOIN user_roles ur ON ur.user_id = u.user_id
        LEFT JOIN roles r ON r.role_id = ur.role_id
        LEFT JOIN students s ON s.person_id = p.person_id
        LEFT JOIN applications a ON a.app_id = (
            SELECT aa.app_id
            FROM applications aa
            WHERE aa.person_id = p.person_id
            ORDER BY aa.created_at DESC
            LIMIT 1
        )
        LEFT JOIN programs pr ON pr.program_id = COALESCE(s.program_id, a.program_id)
        LEFT JOIN gre_scores gs ON gs.app_id = a.app_id
        LEFT JOIN graduation_applications ga ON ga.student_id = s.student_id
        LEFT JOIN alumni al ON al.student_id = s.student_id
        LEFT JOIN terms grad_term ON grad_term.term_id = al.graduation_term_id
        {where_sql}
        GROUP BY
            u.user_id, p.person_id, p.first_name, p.last_name, p.email,
            s.student_id, s.current_status,
            pr.program_id, pr.program_code, pr.program_name, pr.degree_level,
            a.app_id, a.semester, a.app_year, a.workflow_status_code, gs.total,
            al.alumni_id, al.graduation_year, grad_term.term_name
        ORDER BY p.last_name, p.first_name, u.user_id
        """,
        tuple(params),
    )
    return cursor.fetchall()


def build_role_blueprint(name, import_name, *child_blueprints):
    """
    Create a parent blueprint for a role and register child blueprints.

    This is used to organize modular route groups under a role-specific
    URL prefix (e.g., ``/student``, ``/admin``).

    :param name: Blueprint name and URL prefix.
    :type name: str
    :param import_name: Caller module's ``__name__``.
    :type import_name: str
    :param child_blueprints: Blueprints to register under the parent.
    :type child_blueprints: tuple[Blueprint]
    :return: Configured parent blueprint.
    :rtype: flask.Blueprint
    """
    parent = Blueprint(name, import_name, url_prefix=f'/{name}')
    for blueprint in child_blueprints:
        parent.register_blueprint(blueprint)
    return parent

def get_user_roles(user_id):
    """
    Return all role names assigned to a user as uppercase strings.
    """

    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT r.role_name
            FROM user_roles ur
            JOIN roles r ON r.role_id = ur.role_id
            WHERE ur.user_id = %s
            ORDER BY r.role_name
            """,
            (user_id,),
        )
        rows = cursor.fetchall()
        return [row["role_name"].upper() for row in rows]
    finally:
        conn.close()


def get_current_user_id():
    """
    Return the currently logged-in user's ID from the Flask session.
    """
    return session.get("user_id")


def get_person_by_user_id(user_id):
    """
    Return the person record associated with a given user ID.
    """
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT * 
            FROM persons
            WHERE user_id = %s
            """,
            (user_id,),
        )
        return cursor.fetchone()
    finally:
        conn.close()


def get_faculty_by_user_id(user_id):
    """
    Return the faculty record linked to a given user ID.
    """
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT
                f.faculty_id,
                f.person_id,
                f.department_id,
                p.user_id,
                p.first_name,
                p.middle_name,
                p.last_name,
                p.email,
                p.phone
            FROM faculty f
            JOIN persons p
                ON p.person_id = f.person_id
            WHERE p.user_id = %s
            """,
            (user_id,),
        )
        return cursor.fetchone()
    finally:
        conn.close()
