from flask import render_template, session, flash, redirect, url_for, request, current_app, jsonify
from utils.decorators import role_required, login_required
from utils.functions import get_db_connection, has_time_conflict
from . import regs_bp
import pymysql
from flask_babel import _

# Student records list
@regs_bp.route('/records')
@login_required
@role_required('system_admin', 'grad_secretary', 'registrar')
def records():
    """Display the student records list with advisor and graduation-application information."""
    students = []
    advisors = []
    conn = None
    gs_id = session.get('user_id', 'Unknown')
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute('''
            SELECT s.student_id, p.user_id,
                   CONCAT(p.first_name, " ", p.last_name) AS name,
                   p.email, pr.program_code,
                   s.matriculated_at, s.current_status, s.advisor_id,
                   ga.graduation_application_id, ga.audit_result
            FROM students s
            JOIN persons p ON s.person_id = p.person_id
            JOIN programs pr ON s.program_id = pr.program_id
            LEFT JOIN graduation_applications ga ON ga.student_id = s.student_id
            ORDER BY p.last_name, p.first_name
        ''')
        students = cursor.fetchall()

        # Get available advisors
        cursor.execute('''
            SELECT f.faculty_id, CONCAT(p.first_name, " ", p.last_name) AS name
            FROM faculty f
            JOIN persons p ON f.person_id = p.person_id
            JOIN users u ON u.user_id = p.user_id
            JOIN user_roles ur ON ur.user_id = u.user_id
            JOIN roles r ON r.role_id = ur.role_id
            WHERE r.role_name = 'ADVISOR'
            ORDER BY p.last_name, p.first_name
        ''')
        advisors = cursor.fetchall()

        current_app.logger.info(f"Grad Secretary {gs_id} accessed the global student records list.")
    except pymysql.Error as e:
        flash(_("Error loading student records."), "error")
        current_app.logger.error(f"DB error in gs records: {e}")
    finally:
        if conn:
            conn.close()
    return render_template('grad_secretary/gs_records.html', students=students, advisors=advisors)

# Schedule view
@regs_bp.route('/schedule')
@login_required
@role_required('system_admin', 'grad_secretary', 'registrar')
def schedule():
    """Display scheduled course offerings and the data needed to add or manage them."""
    courses = []
    available_courses = []
    available_terms = []
    available_years = []
    conn = None
    gs_id = session.get('user_id', 'Unknown')
    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        # Get all scheduled course offerings
        cursor.execute('''
            SELECT co.offering_id, d.department_code, c.course_number, c.title, c.credit_hours,
                   t.term_name, co.year, cm.day_code, cm.start_time, cm.end_time,
                   CONCAT(p.first_name, " ", p.last_name) AS instructor, co.instructor_id,
                   co.room_code, co.capacity, co.is_open,
                   COALESCE(seats.current_enrollment, 0) AS current_enrollment
            FROM course_offerings co
            JOIN courses c ON c.course_id = co.course_id
            JOIN departments d ON d.department_id = c.department_id
            JOIN terms t ON t.term_id = co.term_id
            LEFT JOIN course_meetings cm ON cm.offering_id = co.offering_id
            LEFT JOIN faculty f ON f.faculty_id = co.instructor_id
            LEFT JOIN persons p ON p.person_id = f.person_id
            LEFT JOIN (
                SELECT e.offering_id, COUNT(*) AS current_enrollment
                FROM enrollment e
                JOIN grades g ON g.grade_id = e.grade_id
                WHERE g.grade_code = 'IP'
                GROUP BY e.offering_id
            ) seats ON seats.offering_id = co.offering_id
            ORDER BY co.year, t.term_sort_order, d.department_code, c.course_number, cm.day_code, cm.start_time
        ''')
        courses = cursor.fetchall()

        # Get available courses for dropdown
        cursor.execute('''
            SELECT c.course_id, d.department_code, c.course_number, c.title, c.credit_hours
            FROM courses c
            JOIN departments d ON d.department_id = c.department_id
            ORDER BY d.department_code, c.course_number
        ''')
        available_courses = cursor.fetchall()

        # Get available terms
        cursor.execute('''
            SELECT term_id, term_name, term_sort_order
            FROM terms
            ORDER BY term_sort_order
        ''')
        available_terms = cursor.fetchall()

        # Get all instructors for dropdown
        cursor.execute('''
            SELECT f.faculty_id, CONCAT(p.first_name, " ", p.last_name) AS full_name
            FROM faculty f
            JOIN persons p ON f.person_id = p.person_id
            JOIN users u ON u.user_id = p.user_id
            JOIN user_roles ur ON ur.user_id = u.user_id
            JOIN roles r ON r.role_id = ur.role_id
            WHERE r.role_name = 'INSTRUCTOR'
            ORDER BY p.last_name, p.first_name
        ''')
        available_instructors = cursor.fetchall()

        available_years = [2024, 2025, 2026]

        current_app.logger.info(f"Grad Secretary {gs_id} accessed the full course schedule.")
    except pymysql.Error as e:
        flash(_("Error loading schedule."), "error")
        current_app.logger.error(f"DB error in gs schedule: {e}")
    finally:
        if conn:
            conn.close()
    return render_template('grad_secretary/gs_schedule.html',
                         courses=courses,
                         available_courses=available_courses,
                         available_terms=available_terms,
                         available_years=available_years,
                         available_instructors=available_instructors)


@regs_bp.route('/schedule/available-instructors')
@login_required
@role_required('system_admin', 'grad_secretary', 'registrar')
def available_instructors():
    """Return instructors who are available for a proposed course meeting without a time conflict."""
    semester = request.args.get('semester', '').strip()
    year = request.args.get('year', '').strip()
    day = request.args.get('day', '').strip()
    start_time = request.args.get('start_time', '').strip()
    end_time = request.args.get('end_time', '').strip()

    if not all([semester, year, day, start_time, end_time]):
        return jsonify({'error': _("Missing required fields.")}), 400

    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        cursor.execute('SELECT term_id FROM terms WHERE term_name = %s', (semester,))
        term = cursor.fetchone()
        if not term:
            return jsonify({'error': _("Invalid semester selected.")}), 400

        cursor.execute('''
            SELECT f.faculty_id, d.department_code, p.last_name AS full_name
            FROM faculty f
            JOIN persons p ON p.person_id = f.person_id
            LEFT JOIN departments d ON d.department_id = f.department_id
            JOIN users u ON u.user_id = p.user_id
            JOIN user_roles ur ON ur.user_id = u.user_id
            JOIN roles r ON r.role_id = ur.role_id
            WHERE r.role_name = 'INSTRUCTOR'
            ORDER BY p.last_name, p.first_name
        ''')
        instructors = cursor.fetchall()

        requested_time = [{'day': day, 'start_time': start_time, 'end_time': end_time}]
        available = []
        for instructor in instructors:
            cursor.execute('''
                SELECT cm.day_code AS day, cm.start_time, cm.end_time
                FROM course_offerings co
                JOIN course_meetings cm ON cm.offering_id = co.offering_id
                WHERE co.instructor_id = %s
                  AND co.term_id = %s
                  AND co.year = %s
            ''', (instructor['faculty_id'], term['term_id'], year))
            current_schedule = cursor.fetchall()

            if not has_time_conflict(current_schedule, requested_time):
                available.append(instructor)

        return jsonify({'instructors': available}), 200
    except pymysql.Error as e:
        current_app.logger.error(f"DB error in available_instructors: {e}")
        return jsonify({'error': _("Error loading available instructors.")}), 500
    finally:
        if conn:
            conn.close()

# Schedule course
@regs_bp.route('/schedule/add', methods=['POST'])
@login_required
@role_required('system_admin', 'grad_secretary', 'registrar')
def add_offering():
    """Create a new course offering for the selected term and meeting details."""
    gs_id = session.get('user_id', 'Unknown')
    conn = None
    try:
        course_id = request.form.get('course_id', '').strip()
        term_id = request.form.get('term_id', '').strip()
        year = request.form.get('year', '').strip()
        day = request.form.get('day', '').strip()
        start_time = request.form.get('start_time', '').strip()
        end_time = request.form.get('end_time', '').strip()
        instructor_id = request.form.get('instructor_id', '').strip()
        room_code = request.form.get('room_code', '').strip() or None
        capacity_raw = request.form.get('capacity', '').strip()

        try:
            capacity = int(capacity_raw)
            if capacity <= 0:
                raise ValueError
        except (TypeError, ValueError):
            flash(_("Capacity must be a positive number."), "error")
            return redirect(url_for('grad_secretery.regs.schedule'))

        conn = get_db_connection()
        cursor = conn.cursor()

        # validate course exists
        cursor.execute("SELECT course_id FROM courses WHERE course_id = %s", (course_id,))
        course = cursor.fetchone()
        if not course:
            flash(_("Invalid course selected."), "error")
            return redirect(url_for('grad_secretery.regs.schedule'))

        # validate term exists
        cursor.execute("SELECT term_id FROM terms WHERE term_id = %s", (term_id,))
        term = cursor.fetchone()
        if not term:
            flash(_("Invalid semester selected."), "error")
            return redirect(url_for('grad_secretery.regs.schedule'))

        # validate instructor if provided
        if instructor_id:
            cursor.execute("SELECT faculty_id FROM faculty WHERE faculty_id = %s", (instructor_id,))
            instructor = cursor.fetchone()
            if not instructor:
                flash(_("Invalid instructor selected."), "error")
                return redirect(url_for('grad_secretery.regs.schedule'))

            cursor.execute("""
                SELECT
                    cm.day_code AS day,
                    cm.start_time,
                    cm.end_time
                FROM course_offerings co
                JOIN course_meetings cm ON cm.offering_id = co.offering_id
                WHERE co.instructor_id = %s
                  AND co.term_id = %s
                  AND co.year = %s
            """, (instructor_id, term_id, year))
            current_schedule = cursor.fetchall()

            new_times = [{
                'day': day,
                'start_time': start_time,
                'end_time': end_time
            }]

            if has_time_conflict(current_schedule, new_times):
                flash(_("Selected instructor is not available in that time period."), "error")
                return redirect(url_for('grad_secretery.regs.schedule'))
        else:
            instructor_id = None

        # create offering
        cursor.execute("""
            INSERT INTO course_offerings (course_id, term_id, year, section_number, instructor_id, room_code, capacity, is_open)
            VALUES (%s, %s, %s, 1, %s, %s, %s, TRUE)
        """, (course_id, term_id, year, instructor_id, room_code, capacity))
        conn.commit()

        offering_id = cursor.lastrowid

        # create meeting
        cursor.execute("""
            INSERT INTO course_meetings (offering_id, day_code, start_time, end_time)
            VALUES (%s, %s, %s, %s)
        """, (offering_id, day, start_time, end_time))
        conn.commit()

        flash(_("Course scheduled successfully."), "success")
        current_app.logger.info(
            f"GS {gs_id} scheduled course {course_id} for term {term_id} {year} with instructor {instructor_id}."
        )

    except pymysql.IntegrityError:
        flash(_("This course offering already exists for that semester and section."), "error")
    except pymysql.Error as e:
        flash(_("Error scheduling course."), "error")
        current_app.logger.error(f"DB error in add_offering: {e}")
    finally:
        if conn:
            conn.close()

    return redirect(url_for('grad_secretery.regs.schedule'))


# Update instructor assignment for existing offering
@regs_bp.route('/schedule/assign-instructor', methods=['POST'])
@login_required
@role_required('system_admin', 'grad_secretary', 'registrar')
def assign_instructor():
    """Assign an instructor to an existing course offering after validating availability."""
    gs_id = session.get('user_id', 'Unknown')
    conn = None
    try:
        offering_id = request.form.get('offering_id', '').strip()
        instructor_id = request.form.get('instructor_id', '').strip()

        if not offering_id:
            flash(_("Invalid offering selected."), "error")
            return redirect(url_for('grad_secretery.regs.schedule'))

        conn = get_db_connection()
        cursor = conn.cursor()

        # Validate offering exists
        cursor.execute("""
            SELECT co.offering_id, co.term_id, co.year, cm.day_code, cm.start_time, cm.end_time
            FROM course_offerings co
            LEFT JOIN course_meetings cm ON cm.offering_id = co.offering_id
            WHERE co.offering_id = %s
        """, (offering_id,))
        offering = cursor.fetchone()
        if not offering:
            flash(_("Invalid offering selected."), "error")
            return redirect(url_for('grad_secretery.regs.schedule'))

        # If assigning an instructor, validate and check for conflicts
        if instructor_id:
            cursor.execute("SELECT faculty_id FROM faculty WHERE faculty_id = %s", (instructor_id,))
            instructor = cursor.fetchone()
            if not instructor:
                flash(_("Invalid instructor selected."), "error")
                return redirect(url_for('grad_secretery.regs.schedule'))

            # Check for time conflicts
            cursor.execute("""
                SELECT
                    cm.day_code AS day,
                    cm.start_time,
                    cm.end_time
                FROM course_offerings co
                JOIN course_meetings cm ON cm.offering_id = co.offering_id
                WHERE co.instructor_id = %s
                  AND co.term_id = %s
                  AND co.year = %s
                  AND co.offering_id != %s
            """, (instructor_id, offering['term_id'], offering['year'], offering_id))
            current_schedule = cursor.fetchall()

            requested_time = [{
                'day': offering['day_code'],
                'start_time': offering['start_time'],
                'end_time': offering['end_time']
            }] if offering['day_code'] else []

            if requested_time and has_time_conflict(current_schedule, requested_time):
                flash(_("Selected instructor is not available in that time period."), "error")
                return redirect(url_for('grad_secretery.regs.schedule'))
        else:
            instructor_id = None

        # Update offering
        cursor.execute("""
            UPDATE course_offerings
            SET instructor_id = %s
            WHERE offering_id = %s
        """, (instructor_id, offering_id))
        conn.commit()

        flash(_("Instructor assigned successfully."), "success")
        current_app.logger.info(
            f"GS {gs_id} assigned instructor {instructor_id} to offering {offering_id}."
        )

    except pymysql.Error as e:
        flash(_("Error assigning instructor."), "error")
        current_app.logger.error(f"DB error in assign_instructor: {e}")
    finally:
        if conn:
            conn.close()

    return redirect(url_for('grad_secretery.regs.schedule'))


# Remove course offering
@regs_bp.route('/schedule/remove', methods=['POST'])
@login_required
@role_required('system_admin', 'grad_secretary', 'registrar')
def remove_offering():
    """Remove a course offering from the published schedule."""
    gs_id = session.get('user_id', 'Unknown')
    conn = None
    try:
        offering_id = request.form.get('offering_id', '').strip()

        if not offering_id:
            flash(_("Invalid offering selected."), "error")
            return redirect(url_for('grad_secretery.regs.schedule'))

        conn = get_db_connection()
        cursor = conn.cursor()

        # Validate offering exists
        cursor.execute("SELECT offering_id FROM course_offerings WHERE offering_id = %s", (offering_id,))
        offering = cursor.fetchone()
        if not offering:
            flash(_("Invalid offering selected."), "error")
            return redirect(url_for('grad_secretery.regs.schedule'))

        # Delete course meetings first (foreign key constraint)
        cursor.execute("DELETE FROM course_meetings WHERE offering_id = %s", (offering_id,))
        conn.commit()

        # Delete offering
        cursor.execute("DELETE FROM course_offerings WHERE offering_id = %s", (offering_id,))
        conn.commit()

        flash(_("Course offering removed successfully."), "success")
        current_app.logger.info(f"GS {gs_id} removed course offering {offering_id}.")

    except pymysql.Error as e:
        flash(_("Error removing course offering."), "error")
        current_app.logger.error(f"DB error in remove_offering: {e}")
    finally:
        if conn:
            conn.close()

    return redirect(url_for('grad_secretery.regs.schedule'))

@regs_bp.route('/reports/current-students', methods=['GET'])
@login_required
@role_required('system_admin', 'grad_secretary', 'registrar')
def gs_current_students_report():
    """Display a filterable report of currently active and graduation-cleared students."""
    sel_program_id = request.args.get('program_id', '').strip()
    sel_admit_year = request.args.get('admit_year', '').strip()

    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        cursor.execute(
            "SELECT program_id, program_code, degree_level FROM programs ORDER BY program_code"
        )
        programs = cursor.fetchall()

        cursor.execute(
            "SELECT DISTINCT first_registration_year FROM students "
            "WHERE first_registration_year IS NOT NULL "
            "  AND current_status IN ('ACTIVE', 'CLEARED_FOR_GRADUATION') "
            "ORDER BY first_registration_year DESC"
        )
        admit_years = [r['first_registration_year'] for r in cursor.fetchall()]

        where = ["s.current_status IN ('ACTIVE', 'CLEARED_FOR_GRADUATION')"]
        params = []
        if sel_program_id:
            where.append("s.program_id = %s")
            params.append(int(sel_program_id))
        if sel_admit_year:
            where.append("s.first_registration_year = %s")
            params.append(int(sel_admit_year))

        cursor.execute(f"""
            SELECT s.student_id, p.first_name, p.last_name, p.email,
                   pr.program_code, pr.degree_level,
                   t.term_name AS admit_term, s.first_registration_year,
                   s.current_status, s.advising_hold_active,
                   CONCAT(fp.first_name, ' ', fp.last_name) AS advisor_name
            FROM students s
            JOIN persons p   ON s.person_id  = p.person_id
            JOIN programs pr ON s.program_id = pr.program_id
            LEFT JOIN terms t   ON s.first_registration_term_id = t.term_id
            LEFT JOIN faculty f ON s.advisor_id = f.faculty_id
            LEFT JOIN persons fp ON f.person_id = fp.person_id
            WHERE {' AND '.join(where)}
            ORDER BY s.first_registration_year DESC, p.last_name
        """, tuple(params))
        students = cursor.fetchall()

        current_app.logger.info(
            "GS current students report accessed: program_id=%s admit_year=%s",
            sel_program_id, sel_admit_year
        )
        return render_template(
            'grad_secretary/gs_current_students.html',
            students=students, programs=programs, admit_years=admit_years,
            sel_program_id=sel_program_id, sel_admit_year=sel_admit_year,
        )
    except pymysql.Error as e:
        flash(_("Error loading current students report."), "error")
        current_app.logger.error("DB error in gs_current_students_report: %s", e)
        return render_template(
            'grad_secretary/gs_current_students.html',
            students=[], programs=[], admit_years=[],
            sel_program_id='', sel_admit_year='',
        )
    finally:
        if conn:
            conn.close()
