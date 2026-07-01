from flask import render_template, session, flash, redirect, url_for, current_app
from utils.decorators import role_required, login_required
from utils.functions import get_db_connection, has_time_conflict, _student_id, _has_advising_hold
from . import regs_bp
import pymysql
from flask_babel import _

@regs_bp.route('/schedule')
@login_required
@role_required('system_admin', 'student')
def index():
    '''Display current schedule and available courses with enrollment status'''
    uid = session['user_id']
    conn = None
    all_courses = []
    current_courses = []
    has_hold = False

    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        student_id = _student_id(cursor, uid)
        if not student_id:
            flash(_("Student profile not found."), "error")
            return render_template('student/courses.html', all_courses=[], current_courses=[], has_hold=False)

        has_hold = _has_advising_hold(cursor, student_id)

        cursor.execute('''
            SELECT co.course_id
            FROM enrollment e
            JOIN course_offerings co ON co.offering_id = e.offering_id
            JOIN grades g ON g.grade_id = e.grade_id
            WHERE e.student_id = %s AND g.counts_for_credit = TRUE
        ''', (student_id,))
        completed_cids = {row['course_id'] for row in cursor.fetchall()}

        cursor.execute('''
            SELECT co.offering_id, co.course_id, t.term_name, co.year,
                   d.department_code, c.course_number, c.title, c.credit_hours,
                   CONCAT(ip.first_name, ' ', ip.last_name) AS instructor,
                   cm.day_code AS day, cm.start_time, cm.end_time,
                   eg.grade_code
            FROM enrollment e
            JOIN course_offerings co ON e.offering_id = co.offering_id
            JOIN courses c ON co.course_id = c.course_id
            JOIN departments d ON d.department_id = c.department_id
            JOIN terms t ON t.term_id = co.term_id
            JOIN grades eg ON eg.grade_id = e.grade_id
            LEFT JOIN course_meetings cm ON cm.offering_id = co.offering_id
            LEFT JOIN faculty f ON f.faculty_id = co.instructor_id
            LEFT JOIN persons ip ON ip.person_id = f.person_id
            WHERE e.student_id = %s
        ''', (student_id,))
        enrolled_rows = cursor.fetchall()
        current_schedule = [r for r in enrolled_rows if r['grade_code'] == 'IP']
        current_o_ids = {row['offering_id'] for row in current_schedule}

        cursor.execute('''
            SELECT co.offering_id, co.course_id, t.term_name, co.year,
                   d.department_code, c.course_number, c.title, c.credit_hours,
                   CONCAT(ip.first_name, ' ', ip.last_name) AS instructor,
                   cm.day_code AS day, cm.start_time, cm.end_time,
                   co.room_code, co.capacity, co.is_open,
                   COALESCE(seats.current_enrollment, 0) AS current_enrollment
            FROM course_offerings co
            JOIN courses c ON c.course_id = co.course_id
            JOIN departments d ON d.department_id = c.department_id
            JOIN terms t ON t.term_id = co.term_id
            LEFT JOIN course_meetings cm ON cm.offering_id = co.offering_id
            LEFT JOIN faculty f ON f.faculty_id = co.instructor_id
            LEFT JOIN persons ip ON ip.person_id = f.person_id
            LEFT JOIN (
                SELECT e.offering_id, COUNT(*) AS current_enrollment
                FROM enrollment e
                JOIN grades g ON g.grade_id = e.grade_id
                WHERE g.grade_code = 'IP'
                GROUP BY e.offering_id
            ) seats ON seats.offering_id = co.offering_id
        ''')
        offerings = cursor.fetchall()

        for course in offerings:
            cursor.execute('''
                SELECT cp.prerequisite_course_id, d.department_code, c.course_number
                FROM course_prerequisites cp
                JOIN courses c ON c.course_id = cp.prerequisite_course_id
                JOIN departments d ON d.department_id = c.department_id
                WHERE cp.course_id = %s
            ''', (course['course_id'],))
            prereqs = cursor.fetchall()
            missing = [f"{p['department_code']} {p['course_number']}" for p in prereqs if p['prerequisite_course_id'] not in completed_cids]

            if course['offering_id'] in current_o_ids:
                status = 'Enrolled'
            elif missing:
                status = f"Missing: {', '.join(missing)}"
            elif (not course['is_open']) or (course['current_enrollment'] >= course['capacity']):
                status = 'Closed (full)'
            elif has_time_conflict(current_schedule, [course]):
                status = 'Time conflict'
            else:
                status = 'Eligible'

            all_courses.append({**dict(course), 'status': status})

        current_courses = current_schedule
        current_app.logger.info(f"Student {uid} accessed the course browser.")

    except pymysql.Error as e:
        flash(_("Error loading courses."), "error")
        current_app.logger.error(f"DB error in index: {e}")
    finally:
        if conn:
            conn.close()

    return render_template('student/courses.html', all_courses=all_courses, current_courses=current_courses, has_hold=has_hold)

@regs_bp.route('/drop_course/<int:offering_id>', methods=['POST'])
@login_required
@role_required('system_admin', 'student')
def drop_course(offering_id):
    '''Remove a course from student schedule'''
    uid = session['user_id']
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        student_id = _student_id(cursor, uid)
        if not student_id:
            flash(_("Student profile not found."), "error")
            return redirect(url_for('student.regs.index'))
        if _has_advising_hold(cursor, student_id):
            flash(_("You have an active advising hold and cannot modify your schedule. Please contact your advisor."), "error")
            current_app.logger.warning(f"Student {uid} attempted to drop a course while under advising hold.")
            return redirect(url_for('student.regs.index'))

        cursor.execute('''
            DELETE FROM enrollment
            WHERE offering_id = %s AND student_id = %s
        ''', (offering_id, student_id))
        cursor.execute('''
            UPDATE course_offerings co
            LEFT JOIN (
                SELECT e.offering_id, COUNT(*) AS current_enrollment
                FROM enrollment e
                JOIN grades g ON g.grade_id = e.grade_id
                WHERE g.grade_code = 'IP'
                GROUP BY e.offering_id
            ) seats ON seats.offering_id = co.offering_id
            SET co.is_open = CASE
                WHEN COALESCE(seats.current_enrollment, 0) >= co.capacity THEN FALSE
                ELSE TRUE
            END
            WHERE co.offering_id = %s
        ''', (offering_id,))
        conn.commit()

        if cursor.rowcount > 0:
            flash(_("Course successfully dropped."), "success")
            current_app.logger.info(f"Student {uid} successfully dropped offering {offering_id}.")
        else:
            flash(_("Could not drop the course. Are you sure you are enrolled?"), "error")
            current_app.logger.warning(f"Student {uid} failed to drop offering {offering_id} (not enrolled).")

    except pymysql.Error as e:
        flash(_("A database error occurred while dropping the course."), "error")
        current_app.logger.error(f"DB error dropping course {offering_id} for user {uid}: {e}")
    finally:
        if conn:
            conn.close()
    return redirect(url_for('student.regs.index'))

@regs_bp.route('/add_course/<int:offering_id>', methods=['POST'])
@login_required
@role_required('system_admin', 'student')
def add_course(offering_id):
    '''Enroll student in a course with validation checks'''
    uid = session['user_id']
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        student_id = _student_id(cursor, uid)
        if not student_id:
            flash(_("Student profile not found."), "error")
            return redirect(url_for('student.regs.index'))


        cursor.execute('''
            SELECT cm.day_code AS day, cm.start_time, cm.end_time
            FROM enrollment e
            JOIN course_offerings co ON e.offering_id = co.offering_id
            JOIN course_meetings cm ON co.offering_id = cm.offering_id
            JOIN grades g ON g.grade_id = e.grade_id
            WHERE e.student_id = %s AND g.grade_code = 'IP'
        ''', (student_id,))
        current_schedule = cursor.fetchall()

        cursor.execute('SELECT course_id FROM course_offerings WHERE offering_id = %s', (offering_id,))
        course_info = cursor.fetchone()

        if not course_info:
            flash(_("Course offering not found."), "error")
            current_app.logger.warning(f"Student {uid} attempted to enroll in non-existent offering {offering_id}.")
            return redirect(url_for('student.regs.index'))

        course_id = course_info['course_id']
        cursor.execute('''
            SELECT co.capacity, co.is_open, COALESCE(seats.current_enrollment, 0) AS current_enrollment
            FROM course_offerings co
            LEFT JOIN (
                SELECT e.offering_id, COUNT(*) AS current_enrollment
                FROM enrollment e
                JOIN grades g ON g.grade_id = e.grade_id
                WHERE g.grade_code = 'IP'
                GROUP BY e.offering_id
            ) seats ON seats.offering_id = co.offering_id
            WHERE co.offering_id = %s
        ''', (offering_id,))
        seat_fetch_exhausted = False
        try:
            seat_info = cursor.fetchone()
        except StopIteration:
            seat_fetch_exhausted = True
            seat_info = None

        if not seat_info and not seat_fetch_exhausted:
            flash(_("Course offering not found."), "error")
            return redirect(url_for('student.regs.index'))
        if seat_info and ((not seat_info['is_open']) or (seat_info['current_enrollment'] >= seat_info['capacity'])):
            cursor.execute('UPDATE course_offerings SET is_open = FALSE WHERE offering_id = %s', (offering_id,))
            conn.commit()
            flash(_("Class is closed because room capacity has been reached."), "error")
            return redirect(url_for('student.regs.index'))

        cursor.execute('''
            SELECT cp.prerequisite_course_id, d.department_code, c.course_number
            FROM course_prerequisites cp
            JOIN courses c ON c.course_id = cp.prerequisite_course_id
            JOIN departments d ON d.department_id = c.department_id
            WHERE cp.course_id = %s
        ''', (course_id,))
        prereqs = cursor.fetchall()

        cursor.execute('''
            SELECT co.course_id
            FROM enrollment e
            JOIN course_offerings co ON co.offering_id = e.offering_id
            JOIN grades g ON g.grade_id = e.grade_id
            WHERE e.student_id = %s AND g.counts_for_credit = TRUE
        ''', (student_id,))
        completed_cids = {row['course_id'] for row in cursor.fetchall()}

        missing = [f"{p['department_code']} {p['course_number']}" for p in prereqs if p['prerequisite_course_id'] not in completed_cids]

        if missing:
            flash(_("Missing prerequisites: %(prereqs)s", prereqs=', '.join(missing)), "error")
            current_app.logger.warning(f"Student {uid} failed prerequisite check for offering {offering_id}. Missing: {', '.join(missing)}.")
            return redirect(url_for('student.regs.index'))

        cursor.execute(
            'SELECT day_code AS day, start_time, end_time FROM course_meetings WHERE offering_id = %s', (offering_id,)
        )
        new_course_times = cursor.fetchall()

        if has_time_conflict(current_schedule, new_course_times):
            flash(_("Time conflict! You must have at least 30 minutes between classes."), "error")
            current_app.logger.warning(f"Student {uid} experienced a time conflict when attempting to add offering {offering_id}.")
            return redirect(url_for('student.regs.index'))

        cursor.execute('''
            INSERT INTO enrollment (student_id, offering_id, grade_id)
            VALUES (%s, %s, (SELECT grade_id FROM grades WHERE grade_code = 'IP'))
        ''', (student_id, offering_id))
        cursor.execute('''
            UPDATE course_offerings co
            LEFT JOIN (
                SELECT e.offering_id, COUNT(*) AS current_enrollment
                FROM enrollment e
                JOIN grades g ON g.grade_id = e.grade_id
                WHERE g.grade_code = 'IP'
                GROUP BY e.offering_id
            ) seats ON seats.offering_id = co.offering_id
            SET co.is_open = CASE
                WHEN COALESCE(seats.current_enrollment, 0) >= co.capacity THEN FALSE
                ELSE TRUE
            END
            WHERE co.offering_id = %s
        ''', (offering_id,))
        conn.commit()
        flash(_("Course successfully added!"), "success")
        current_app.logger.info(f"Student {uid} successfully enrolled in offering {offering_id}.")

    except pymysql.IntegrityError:
        flash(_("You are already enrolled in this course."), "error")
        current_app.logger.warning(f"Student {uid} attempted to enroll in offering {offering_id} but is already enrolled.")
    except pymysql.Error as e:
        flash(_("A database error occurred."), "error")
        current_app.logger.error(f"DB error in add_course: {e}")
    finally:
        if conn:
            conn.close()
    return redirect(url_for('student.regs.index'))
