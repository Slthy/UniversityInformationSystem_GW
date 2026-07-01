"""
System admin routes: user management, course catalog, logs, database reset

All routes in this module are registered on the 'system_admin' blueprint.
"""

import os
import pymysql
from flask import session, flash, request, redirect, url_for, current_app, send_from_directory, render_template, Blueprint
from flask_babel import gettext as _
from utils.log_collector import admin_log_handler
from utils.create_db import run
from utils.decorators import login_required, role_required, _roles_from_session
from utils.functions import get_db_connection, to_minutes, get_user_data
from utils.security import hash_password

system_admin_bp = Blueprint('system_admin', __name__, url_prefix='/system_admin')


@system_admin_bp.app_context_processor
def inject_admin_logs():
    '''Inject admin logs into template context for ADMIN users'''
    if session.get('role') == 'ADMIN':
        return dict(logs=admin_log_handler.get_records())
    return dict(logs=[])


@system_admin_bp.route('/logs/clear', methods=['POST'])
@login_required
@role_required('system_admin')
def clear_logs():
    '''Clear all application logs'''
    admin_id = session.get('user_id', 'Unknown')
    admin_log_handler.clear()
    flash("Application logs cleared.", "success")
    current_app.logger.warning(f"Admin {admin_id} wiped the in-memory application logs.")
    return redirect(request.referrer or url_for('home'))


@system_admin_bp.route('/reset', methods=['POST'])
@login_required
@role_required('system_admin')
def reset_database():
    '''Reset the database to its initial state'''
    run(exit_on_finish=False)
    return redirect(url_for('auth.login'))


@system_admin_bp.route('/docs/')
@system_admin_bp.route('/docs/<path:filename>')
@login_required
@role_required('system_admin')
def serve_sphinx_docs(filename='index.html'):
    '''Serve Sphinx HTML documentation or fallback to PDF docs'''
    docs_build_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '../../docs/build/html'))
    if os.path.isdir(docs_build_dir):
        return send_from_directory(docs_build_dir, filename)

    pdf_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '../../docs/PDFs'))
    available_pdfs = []
    if os.path.isdir(pdf_dir):
        available_pdfs = sorted([f for f in os.listdir(pdf_dir) if f.lower().endswith('.pdf')])

    flash(_("Sphinx HTML docs are not built in this environment. Showing available PDF documentation instead."), "warning")
    return render_template('system_admin/docs_fallback.html', pdf_files=available_pdfs)


@system_admin_bp.route('/docs/pdf/<path:filename>')
@login_required
@role_required('system_admin')
def serve_pdf_docs(filename):
    '''Serve PDF documentation files'''
    pdf_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '../../docs/PDFs'))
    return send_from_directory(pdf_dir, filename)


@system_admin_bp.route('/register', methods=['GET', 'POST'])
@login_required
@role_required('system_admin')
def sys_admin_register():
    '''Create a new user with specified role and details'''
    if request.method == 'POST':
        first_name = request.form['first_name']
        last_name = request.form['last_name']
        middle_name = request.form.get('middle_name') or None
        email = request.form['email']
        username = request.form['username']
        password = request.form['password']
        password_hash = hash_password(password)
        admin_id = session.get('user_id', 'Unknown')

        role_name = request.form.get('role')

        conn = get_db_connection()
        cursor = conn.cursor()

        try:
            # Check if email already exists
            cursor.execute("SELECT user_id FROM persons WHERE email = %s", (email,))
            existing_user = cursor.fetchone()
            if existing_user:
                flash(_("Email already exists."), "error")
                current_app.logger.warning(f"Admin {admin_id} failed to create user: Email '{email}' is already in use.")
                return render_template('system_admin/sys_admin_register.html')

            # Check if username already exists
            cursor.execute("SELECT user_id FROM users WHERE username = %s", (username,))
            existing_username = cursor.fetchone()
            if existing_username:
                flash(_("Username already exists."), "error")
                current_app.logger.warning(f"Admin {admin_id} failed to create user: Username '{username}' is already in use.")
                return render_template('system_admin/sys_admin_register.html')

            # Create user in users table
            cursor.execute(
                "INSERT INTO users (username, password_hash, is_active) VALUES (%s, %s, TRUE)",
                (username, password_hash)
            )
            user_id = cursor.lastrowid

            # Create person record
            cursor.execute(
                "INSERT INTO persons (user_id, first_name, middle_name, last_name, email) VALUES (%s, %s, %s, %s, %s)",
                (user_id, first_name, middle_name, last_name, email)
            )
            person_id = cursor.lastrowid

            # Assign role
            cursor.execute("SELECT role_id FROM roles WHERE role_name = %s", (role_name,))
            role = cursor.fetchone()
            if role:
                cursor.execute(
                    "INSERT INTO user_roles (user_id, role_id) VALUES (%s, %s)",
                    (user_id, role['role_id'])
                )

            # Handle student specific fields
            if role_name == 'STUDENT':
                program_id = request.form.get('program_id')
                if program_id:
                    cursor.execute(
                        "INSERT INTO students (person_id, program_id, matriculated_at) VALUES (%s, %s, NOW())",
                        (person_id, program_id)
                    )

            # Handle faculty specific fields
            if role_name in ['ADVISOR', 'REVIEWER', 'INSTRUCTOR', 'CAC']:
                department_id = request.form.get('department_id')
                if department_id:
                    cursor.execute(
                        "INSERT INTO faculty (person_id, department_id) VALUES (%s, %s)",
                        (person_id, department_id)
                    )

            conn.commit()
            flash(_("User created successfully."), "success")
            current_app.logger.info(f"Admin {admin_id} successfully created user {user_id} (Role: {role_name}, Email: {email})")
            return redirect(url_for('system_admin.view_users'))

        except pymysql.IntegrityError as e:
            conn.rollback()
            flash(_("A database error occurred. Ensure all required fields are filled and are unique."), "error")
            current_app.logger.error(f"IntegrityError during admin user creation: {e}")
        except Exception as e:
            conn.rollback()
            flash(_("An unexpected error occurred."), "error")
            current_app.logger.error(f"Error during user creation: {e}")
        finally:
            conn.close()

    return render_template('system_admin/sys_admin_register.html')


@system_admin_bp.route('/users/delete', methods=['POST'])
@login_required
@role_required('system_admin')
def delete_user():
    '''Delete a user and all associated records'''
    admin_id = session.get('user_id', 'Unknown')
    user_id = request.form.get('user_id')
    conn = None

    if not user_id:
        flash("Invalid user ID.", "error")
        return redirect(url_for('system_admin.view_users'))

    # Prevent admin from deleting themselves
    if int(user_id) == int(admin_id):
        flash("Cannot delete your own account.", "error")
        current_app.logger.warning(f"Admin {admin_id} attempted to delete their own account.")
        return redirect(url_for('system_admin.view_users'))

    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        # students.admit_app_id -> applications.app_id has no ON DELETE action, so clear it first.
        cursor.execute("""
            UPDATE students s
            JOIN persons p ON p.person_id = s.person_id
            SET s.admit_app_id = NULL
            WHERE p.user_id = %s
        """, (user_id,))

        # Delete cascades to persons, addresses, user_roles due to ON DELETE CASCADE
        cursor.execute('DELETE FROM users WHERE user_id = %s', (user_id,))
        conn.commit()

        flash("User deleted successfully.", "success")
        current_app.logger.info(f"Admin {admin_id} deleted user ID {user_id}.")
    except pymysql.Error as e:
        flash("Error deleting user.", "error")
        current_app.logger.error(f"DB error in delete_user: {e}")
    finally:
        if conn:
            conn.close()

    return redirect(url_for('system_admin.view_users'))


@system_admin_bp.route('/users/<int:uid>/roles/add', methods=['POST'])
@login_required
@role_required('system_admin')
def add_user_role(uid):
    '''Add a role to a user'''
    admin_id = session.get('user_id', 'Unknown')
    role_name = (request.form.get('role_name') or '').strip().upper()
    conn = None

    if not role_name:
        flash("Please select a role.", "error")
        return redirect(url_for('system_admin.edit_user', uid=uid))

    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        cursor.execute("SELECT role_id FROM roles WHERE role_name = %s", (role_name,))
        role = cursor.fetchone()
        if not role:
            flash("Invalid role selected.", "error")
            current_app.logger.warning(f"Admin {admin_id} attempted to assign invalid role '{role_name}' to user {uid}.")
            return redirect(url_for('system_admin.edit_user', uid=uid))

        cursor.execute(
            "SELECT 1 FROM user_roles WHERE user_id = %s AND role_id = %s",
            (uid, role['role_id'])
        )
        if cursor.fetchone():
            flash("User already has that role.", "info")
            return redirect(url_for('system_admin.edit_user', uid=uid))

        cursor.execute(
            "INSERT INTO user_roles (user_id, role_id) VALUES (%s, %s)",
            (uid, role['role_id'])
        )
        conn.commit()

        flash(f"Role {role_name} added.", "success")
        current_app.logger.info(f"Admin {admin_id} added role {role_name} to user {uid}.")
    except pymysql.Error as e:
        flash("Error adding role.", "error")
        current_app.logger.error(f"DB error in add_user_role: {e}")
    finally:
        if conn:
            conn.close()

    return redirect(url_for('system_admin.edit_user', uid=uid))


@system_admin_bp.route('/users/<int:uid>/roles/remove', methods=['POST'])
@login_required
@role_required('system_admin')
def remove_user_role(uid):
    '''Remove a role from a user'''
    admin_id = session.get('user_id', 'Unknown')
    role_name = (request.form.get('role_name') or '').strip().upper()
    conn = None

    if not role_name:
        flash("Please select a role to remove.", "error")
        return redirect(url_for('system_admin.edit_user', uid=uid))

    if int(uid) == int(admin_id) and role_name == 'ADMIN':
        flash("Cannot remove your own ADMIN role.", "error")
        current_app.logger.warning(f"Admin {admin_id} attempted to remove their own ADMIN role.")
        return redirect(url_for('system_admin.edit_user', uid=uid))

    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        cursor.execute("SELECT role_id FROM roles WHERE role_name = %s", (role_name,))
        role = cursor.fetchone()
        if not role:
            flash("Invalid role selected.", "error")
            return redirect(url_for('system_admin.edit_user', uid=uid))

        cursor.execute(
            "DELETE FROM user_roles WHERE user_id = %s AND role_id = %s",
            (uid, role['role_id'])
        )
        if cursor.rowcount == 0:
            flash("User does not have that role.", "info")
            return redirect(url_for('system_admin.edit_user', uid=uid))

        cursor.execute("SELECT COUNT(*) AS role_count FROM user_roles WHERE user_id = %s", (uid,))
        remaining = cursor.fetchone()
        if remaining and remaining['role_count'] == 0:
            conn.rollback()
            flash("A user must have at least one role.", "error")
            return redirect(url_for('system_admin.edit_user', uid=uid))

        conn.commit()
        flash(f"Role {role_name} removed.", "success")
        current_app.logger.info(f"Admin {admin_id} removed role {role_name} from user {uid}.")
    except pymysql.Error as e:
        flash("Error removing role.", "error")
        current_app.logger.error(f"DB error in remove_user_role: {e}")
    finally:
        if conn:
            conn.close()

    return redirect(url_for('system_admin.edit_user', uid=uid))


@system_admin_bp.route('/users/edit/<int:uid>/assign', methods=['POST'])
@login_required
@role_required('system_admin')
def assign_course(uid):
    '''Assign a course offering to a faculty member'''
    admin_id = session.get('user_id', 'Unknown')
    o_id = request.form.get('o_id')
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute('UPDATE c_offering SET i_id = %s WHERE o_id = %s', (uid, o_id))
        conn.commit()
        flash("Course assigned successfully.", "success")
        current_app.logger.info(f"Admin {admin_id} assigned course offering {o_id} to faculty ID {uid}.")
    except pymysql.Error as e:
        flash("Error assigning course.", "error")
        current_app.logger.warning(f"DB error in assign_course: {e}")
    finally:
        if conn:
            conn.close()
    return redirect(url_for('system_admin.edit_user', uid=uid))


@system_admin_bp.route('/users/edit/<int:uid>/unassign/<int:o_id>', methods=['POST'])
@login_required
@role_required('system_admin')
def unassign_course(uid, o_id):
    '''Remove a course offering from a faculty member'''
    admin_id = session.get('user_id', 'Unknown')
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute('UPDATE c_offering SET i_id = NULL WHERE o_id = %s AND i_id = %s', (o_id, uid))
        conn.commit()
        flash("Course unassigned successfully.", "success")
        current_app.logger.info(f"Admin {admin_id} unassigned course offering {o_id} from faculty ID {uid}.")
    except pymysql.Error as e:
        flash("Error unassigning course.", "error")
        current_app.logger.warning(f"DB error in unassign_course: {e}")
    finally:
        if conn:
            conn.close()
    return redirect(url_for('system_admin.edit_user', uid=uid))


@system_admin_bp.route('/users')
@login_required
@role_required('system_admin', 'grad_secretary', 'advisor', 'reviewer', 'faculty_instructor', 'registrar')
def view_users():
    '''Display filtered list of users with statistics'''
    viewer_id = session.get('user_id', 'Unknown')
    viewer_roles = _roles_from_session()
    users = []
    report_stats = {}
    programs = []
    roles = []
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        first_name = (request.args.get('first_name') or '').strip()
        last_name = (request.args.get('last_name') or '').strip()
        student_number = (request.args.get('student_number') or '').strip()
        role_name = (request.args.get('role_name') or '').strip().upper()
        program_id = request.args.get('program_id') or None
        semester = (request.args.get('semester') or '').strip()
        year = request.args.get('year') or None
        population = (request.args.get('population') or 'all').strip()

        users = get_user_data(
            cursor,
            viewer_user_id=viewer_id,
            viewer_roles=viewer_roles,
            first_name=first_name or None,
            last_name=last_name or None,
            student_number=student_number or None,
            role_name=role_name or None,
            program_id=program_id,
            semester=semester or None,
            year=year,
            population=population,
        )

        cursor.execute("SELECT program_id, program_code, program_name FROM programs ORDER BY program_code")
        programs = cursor.fetchall()
        cursor.execute("SELECT role_name FROM roles ORDER BY role_name")
        roles = cursor.fetchall()

        report_stats = {
            'total_rows': len(users),
            'total_applicants': sum(1 for u in users if u.get('app_id')),
            'total_admitted': sum(1 for u in users if u.get('student_id') and u.get('app_id')),
            'total_rejected': sum(1 for u in users if u.get('workflow_status_code') == 'DECISION_REJECTED'),
        }
        gre_values = [u['gre_total'] for u in users if u.get('gre_total') is not None]
        report_stats['average_gre'] = round(sum(gre_values) / len(gre_values), 2) if gre_values else None

        current_app.logger.info(f"User {viewer_id} accessed filtered user list. Total rows: {len(users)}")

    except pymysql.Error as e:
        flash("Error loading users.", "error")
        current_app.logger.error(f"DB error in view_users: {e}")
    finally:
        if conn:
            conn.close()

    return render_template(
        'system_admin/view_users.html',
        users=users,
        programs=programs,
        roles=roles,
        report_stats=report_stats,
        selected={
            'first_name': request.args.get('first_name', ''),
            'last_name': request.args.get('last_name', ''),
            'student_number': request.args.get('student_number', ''),
            'role_name': request.args.get('role_name', ''),
            'program_id': request.args.get('program_id', ''),
            'semester': request.args.get('semester', ''),
            'year': request.args.get('year', ''),
            'population': request.args.get('population', 'all'),
        },
        can_manage='ADMIN' in viewer_roles,
        viewer_roles=viewer_roles,
    )


@system_admin_bp.route('/users/edit/<int:uid>', methods=['GET', 'POST'])
@login_required
@role_required('system_admin')
def edit_user(uid):
    '''Edit user details, manage roles, and handle course assignments'''
    admin_id = session.get('user_id', 'Unknown')
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        if request.method == 'GET':
            current_app.logger.info(f"Admin {admin_id} accessed the edit page for user ID {uid}.")

        if request.method == 'POST':
            email = request.form.get('email')
            first_name = request.form.get('first_name')
            last_name = request.form.get('last_name')
            line_one = request.form.get('line_one')
            line_two = request.form.get('line_two')
            city = request.form.get('city')
            state_region = request.form.get('state_region')
            postal_code = request.form.get('postal_code')
            country_code = request.form.get('country_code', 'US')

            try:
                cursor.execute('''
                    UPDATE persons SET first_name = %s, last_name = %s, email = %s
                    WHERE user_id = %s
                ''', (first_name, last_name, email, uid))

                cursor.execute('''
                    INSERT INTO addresses (person_id, line_one, line_two, city, state_region, postal_code, country_code, is_primary)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, TRUE)
                    ON DUPLICATE KEY UPDATE
                    line_one=VALUES(line_one), line_two=VALUES(line_two), city=VALUES(city),
                    state_region=VALUES(state_region), postal_code=VALUES(postal_code), country_code=VALUES(country_code)
                ''', (uid, line_one, line_two, city, state_region, postal_code, country_code))

                conn.commit()
                flash("User updated successfully.", "success")
                current_app.logger.info(f"Admin {admin_id} successfully updated account details for user ID {uid}.")
                return redirect(url_for('system_admin.view_users'))
            except pymysql.IntegrityError:
                flash("That email is already in use.", "error")
                current_app.logger.warning(f"Admin {admin_id} failed to update user {uid}: Email '{email}' is already in use.")

        cursor.execute('''
            SELECT u.user_id, p.first_name, p.last_name, p.email, p.phone, p.date_of_birth
            FROM users u
            JOIN persons p ON u.user_id = p.user_id
            WHERE u.user_id = %s
        ''', (uid,))
        user = cursor.fetchone()

        cursor.execute('''
            SELECT r.role_name
            FROM user_roles ur
            JOIN roles r ON ur.role_id = r.role_id
            WHERE ur.user_id = %s
            ORDER BY r.role_name
        ''', (uid,))
        current_roles = [row['role_name'] for row in cursor.fetchall()]
        user['roles'] = current_roles

        cursor.execute('''
            SELECT role_name
            FROM roles
            ORDER BY role_name
        ''')
        all_roles = [row['role_name'] for row in cursor.fetchall()]
        addable_roles = [role for role in all_roles if role not in current_roles]

        cursor.execute('''
            SELECT address_id, line_one, line_two, city, state_region, postal_code, country_code
            FROM addresses
            WHERE person_id = %s AND is_primary = TRUE
            LIMIT 1
        ''', (uid,))
        address = cursor.fetchone()

        assigned_courses = []
        available_courses = []
        student_courses = []
        available_student_courses = []

        is_instructor = 'INSTRUCTOR' in current_roles

        if is_instructor:
            cursor.execute('''
                SELECT co.offering_id, c.course_id, c.department_id, c.course_number, c.title,
                       cm.day_code, cm.start_time, cm.end_time
                FROM course_offerings co
                JOIN courses c ON co.course_id = c.course_id
                LEFT JOIN course_meetings cm ON co.offering_id = cm.offering_id
                WHERE co.instructor_id = (SELECT faculty_id FROM faculty WHERE person_id = %s)
            ''', (uid,))
            assigned_courses = cursor.fetchall()

            assigned_offering_ids = {c['offering_id'] for c in assigned_courses}
            assigned_times = [
                (c['day_code'], c['start_time'], c['end_time'])
                for c in assigned_courses
                if c['day_code'] and c['start_time'] and c['end_time']
            ]

            cursor.execute('''
                SELECT co.offering_id, c.course_id, c.department_id, c.course_number, c.title,
                       cm.day_code, cm.start_time, cm.end_time
                FROM course_offerings co
                JOIN courses c ON co.course_id = c.course_id
                LEFT JOIN course_meetings cm ON co.offering_id = cm.offering_id
                WHERE co.instructor_id IS NULL
            ''')
            all_courses = cursor.fetchall()

            for course in all_courses:
                if course['offering_id'] in assigned_offering_ids:
                    continue
                if not course['day_code'] or not course['start_time'] or not course['end_time']:
                    continue
                conflict = False
                for day, start, end in assigned_times:
                    if course['day_code'] != day:
                        continue
                    cs = to_minutes(course['start_time'])
                    ce = to_minutes(course['end_time'])
                    es = to_minutes(start)
                    ee = to_minutes(end)
                    if not (cs >= ee + 30 or ce <= es - 30):
                        conflict = True
                        break
                if not conflict:
                    available_courses.append(course)

        is_student = 'STUDENT' in current_roles

        if is_student:
            cursor.execute('''
                SELECT e.enrollment_id, co.offering_id, c.course_id, c.course_number, c.title,
                       cm.day_code, cm.start_time, cm.end_time, g.grade_code
                FROM enrollment e
                JOIN course_offerings co ON e.offering_id = co.offering_id
                JOIN courses c ON co.course_id = c.course_id
                LEFT JOIN course_meetings cm ON co.offering_id = cm.offering_id
                JOIN grades g ON e.grade_id = g.grade_id
                WHERE e.student_id = (SELECT student_id FROM students WHERE person_id = %s)
                AND g.grade_code = 'IP'
            ''', (uid,))
            student_courses = cursor.fetchall()

            current_offering_ids = {c['offering_id'] for c in student_courses}
            current_schedule = [(c['day_code'], c['start_time'], c['end_time'])
                                for c in student_courses
                                if c['day_code'] and c['start_time'] and c['end_time']]

            cursor.execute('''
                SELECT DISTINCT co.course_id FROM enrollment e
                JOIN course_offerings co ON e.offering_id = co.offering_id
                JOIN grades g ON e.grade_id = g.grade_id
                WHERE e.student_id = (SELECT student_id FROM students WHERE person_id = %s)
                AND g.grade_code != 'IP'
            ''', (uid,))
            completed_course_ids = {row['course_id'] for row in cursor.fetchall()}

            cursor.execute('''
                SELECT co.offering_id, c.course_id, c.course_number, c.title,
                       cp.prerequisite_course_id,
                       cm.day_code, cm.start_time, cm.end_time
                FROM course_offerings co
                JOIN courses c ON co.course_id = c.course_id
                LEFT JOIN course_prerequisites cp ON c.course_id = cp.course_id
                LEFT JOIN course_meetings cm ON co.offering_id = cm.offering_id
            ''')
            all_offerings = cursor.fetchall()

            for course in all_offerings:
                if course['offering_id'] in current_offering_ids:
                    continue
                if not course['day_code'] or not course['start_time'] or not course['end_time']:
                    continue

                cursor.execute('''
                    SELECT COUNT(*) as prereq_count FROM course_prerequisites
                    WHERE course_id = %s
                ''', (course['course_id'],))
                prereq_info = cursor.fetchone()

                if prereq_info['prereq_count'] > 0:
                    cursor.execute('''
                        SELECT prerequisite_course_id FROM course_prerequisites
                        WHERE course_id = %s
                    ''', (course['course_id'],))
                    required_prereqs = {row['prerequisite_course_id'] for row in cursor.fetchall()}

                    if not required_prereqs.issubset(completed_course_ids):
                        continue

                conflict = False
                for day, start, end in current_schedule:
                    if course['day_code'] != day:
                        continue
                    cs = to_minutes(course['start_time'])
                    ce = to_minutes(course['end_time'])
                    es = to_minutes(start)
                    ee = to_minutes(end)
                    if not (cs >= ee + 30 or ce <= es - 30):
                        conflict = True
                        break
                if not conflict:
                    available_student_courses.append(course)

    except pymysql.Error as e:
        flash("Error loading user.", "error")
        current_app.logger.warning(f"DB error in edit_user: {e}")
        user = None
        address = None
        current_roles = []
        addable_roles = []
        assigned_courses = []
        available_courses = []
        student_courses = []
        available_student_courses = []
    finally:
        if conn:
            conn.close()

    return render_template('system_admin/edit_user.html', user=user, address=address,
                           current_roles=current_roles,
                           addable_roles=addable_roles,
                           assigned_courses=assigned_courses,
                           available_courses=available_courses,
                           student_courses=student_courses,
                           available_student_courses=available_student_courses)


@system_admin_bp.route('/users/edit/<int:uid>/enroll', methods=['POST'])
@login_required
@role_required('system_admin')
def admin_enroll_student(uid):
    '''Enroll a student in a course offering'''
    admin_id = session.get('user_id', 'Unknown')
    o_id = request.form.get('o_id')
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO enrollment (plan_id, o_id, grade)
            VALUES ((SELECT plan_id FROM plan WHERE owner_id = %s), %s, 'IP')
        ''', (uid, o_id))
        conn.commit()
        flash("Course added to student's plan.", "success")
        current_app.logger.info(f"Admin {admin_id} enrolled student {uid} in offering {o_id}.")
    except pymysql.IntegrityError:
        flash("Student is already enrolled in this course.", "error")
    except pymysql.Error as e:
        flash("Error enrolling student.", "error")
        current_app.logger.warning(f"DB error in admin_enroll_student: {e}")
    finally:
        if conn:
            conn.close()
    return redirect(url_for('system_admin.edit_user', uid=uid))


@system_admin_bp.route('/users/edit/<int:uid>/drop/<int:o_id>', methods=['POST'])
@login_required
@role_required('system_admin')
def admin_drop_student(uid, o_id):
    '''Drop a student from a course offering'''
    admin_id = session.get('user_id', 'Unknown')
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute('''
            DELETE FROM enrollment
            WHERE o_id = %s
            AND plan_id = (SELECT plan_id FROM plan WHERE owner_id = %s)
        ''', (o_id, uid))
        conn.commit()
        flash("Course dropped from student's plan.", "success")
        current_app.logger.info(f"Admin {admin_id} dropped student {uid} from offering {o_id}.")
    except pymysql.Error as e:
        flash("Error dropping course.", "error")
        current_app.logger.warning(f"DB error in admin_drop_student: {e}")
    finally:
        if conn:
            conn.close()
    return redirect(url_for('system_admin.edit_user', uid=uid))


@system_admin_bp.route('/courses')
@login_required
@role_required('system_admin')
def course_catalog():
    '''Display all courses with filtering and add options'''
    admin_id = session.get('user_id', 'Unknown')
    courses = []
    departments = []
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        # Get all courses with department information
        cursor.execute(
            '''
            SELECT
                c.course_id,
                c.course_number,
                c.title,
                c.credit_hours,
                c.description,
                d.department_code,
                d.department_name
            FROM courses c
            JOIN departments d ON c.department_id = d.department_id
            ORDER BY d.department_code, c.course_number
            '''
        )
        courses = cursor.fetchall()

        # Get all departments for the add course form
        cursor.execute('SELECT department_id, department_code, department_name FROM departments ORDER BY department_code')
        departments = cursor.fetchall()

        current_app.logger.info(f"Admin {admin_id} accessed the course catalog. Total courses: {len(courses)}")

    except pymysql.Error as e:
        flash(_("Error loading courses."), "error")
        current_app.logger.error(f"DB error in course_catalog: {e}")
    finally:
        if conn:
            conn.close()

    return render_template('system_admin/course_catalog.html', courses=courses, departments=departments)


@system_admin_bp.route('/courses/delete', methods=['POST'])
@login_required
@role_required('system_admin')
def delete_course():
    '''Delete a course from the catalog'''
    admin_id = session.get('user_id', 'Unknown')
    course_id = request.form.get('course_id')
    conn = None

    if not course_id:
        flash(_("Invalid course ID."), "error")
        return redirect(url_for('system_admin.course_catalog'))

    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        cursor.execute('DELETE FROM courses WHERE course_id = %s', (course_id,))
        conn.commit()

        flash(_("Course deleted successfully."), "success")
        current_app.logger.info(f"Admin {admin_id} deleted course ID {course_id}.")
    except pymysql.Error as e:
        flash(_("Error deleting course."), "error")
        current_app.logger.error(f"DB error in delete_course: {e}")
    finally:
        if conn:
            conn.close()

    return redirect(url_for('system_admin.course_catalog'))


@system_admin_bp.route('/courses/add', methods=['POST'])
@login_required
@role_required('system_admin')
def add_course():
    '''Add a new course to the catalog'''
    admin_id = session.get('user_id', 'Unknown')
    conn = None

    department_id = request.form.get('department_id')
    course_number = request.form.get('course_number')
    title = request.form.get('title')
    credit_hours = request.form.get('credit_hours')
    description = request.form.get('description')

    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        cursor.execute(
            '''
            INSERT INTO courses (department_id, course_number, title, credit_hours, description)
            VALUES (%s, %s, %s, %s, %s)
            ''',
            (department_id, course_number, title, credit_hours, description)
        )
        conn.commit()
        flash(_("Course added successfully."), "success")
        current_app.logger.info(f"Admin {admin_id} added new course: {course_number} - {title}")

    except pymysql.IntegrityError as e:
        if conn:
            conn.rollback()
        flash(_("A course with this number may already exist in this department."), "error")
        current_app.logger.warning(f"Admin {admin_id} failed to add course: {e}")
    except pymysql.Error as e:
        if conn:
            conn.rollback()
        flash(_("Error adding course."), "error")
        current_app.logger.error(f"DB error in add_course: {e}")
    finally:
        if conn:
            conn.close()

    return redirect(url_for('system_admin.course_catalog'))
