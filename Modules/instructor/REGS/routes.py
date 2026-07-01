from flask import render_template, session, flash, redirect, url_for, current_app, request
from utils.decorators import role_required, login_required
from utils.functions import get_db_connection, _faculty_subquery
from . import regs_bp
import pymysql
from flask_babel import _

@regs_bp.route('/courses')
@login_required
@role_required('system_admin', 'faculty_instructor')
def courses():
    '''Display instructor assigned courses'''
    uid = session['user_id']
    my_courses = []
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(f'''
            SELECT co.offering_id, d.department_code, c.course_number, c.title, c.credit_hours,
                   t.term_name, co.year, cm.day_code, cm.start_time, cm.end_time
            FROM course_offerings co
            JOIN courses c ON c.course_id = co.course_id
            JOIN departments d ON d.department_id = c.department_id
            JOIN terms t ON t.term_id = co.term_id
            LEFT JOIN course_meetings cm ON cm.offering_id = co.offering_id
            WHERE co.instructor_id = ({_faculty_subquery()})
            ORDER BY co.year, t.term_sort_order, d.department_code, c.course_number
        ''', (uid,))
        my_courses = cursor.fetchall()
        current_app.logger.info(f"Instructor {uid} accessed their assigned courses list.")
    except pymysql.Error as e:
        flash(_("Error loading courses."), "error")
        current_app.logger.error(f"DB error in faculty courses: {e}")
    finally:
        if conn:
            conn.close()
    return render_template('faculty_instructor/faculty_courses.html', courses=my_courses)


@regs_bp.route('/roster')
@login_required
@role_required('system_admin', 'faculty_instructor')
def roster():
    '''Display class roster with enrollment and grades'''
    uid = session['user_id']
    roster_data = []
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(f'''
            SELECT d.department_code, c.course_number, c.title,
                   CONCAT(p.first_name, " ", p.last_name) AS student_name,
                   p.email, g.grade_code
            FROM course_offerings co
            JOIN courses c ON c.course_id = co.course_id
            JOIN departments d ON d.department_id = c.department_id
            JOIN enrollment e ON e.offering_id = co.offering_id
            JOIN grades g ON g.grade_id = e.grade_id
            JOIN students s ON s.student_id = e.student_id
            JOIN persons p ON p.person_id = s.person_id
            WHERE co.instructor_id = ({_faculty_subquery()})
            ORDER BY d.department_code, c.course_number, p.last_name
        ''', (uid,))
        roster_data = cursor.fetchall()
        current_app.logger.info(f"Instructor {uid} accessed their class roster.")
    except pymysql.Error as e:
        flash(_("Error loading roster."), "error")
        current_app.logger.error(f"DB error in faculty roster: {e}")
    finally:
        if conn:
            conn.close()
    return render_template('faculty_instructor/faculty_roster.html', roster=roster_data)


@regs_bp.route('/grades')
@login_required
@role_required('system_admin', 'faculty_instructor')
def grades():
    '''Display pending grades entry sheet for instructor'''
    uid = session['user_id']
    students = []
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(f'''
            SELECT e.enrollment_id, d.department_code, c.course_number, c.title,
                   CONCAT(p.first_name, " ", p.last_name) AS student_name,
                   g.grade_code
            FROM course_offerings co
            JOIN courses c ON c.course_id = co.course_id
            JOIN departments d ON d.department_id = c.department_id
            JOIN enrollment e ON e.offering_id = co.offering_id
            JOIN grades g ON g.grade_id = e.grade_id
            JOIN students s ON s.student_id = e.student_id
            JOIN persons p ON p.person_id = s.person_id
            WHERE co.instructor_id = ({_faculty_subquery()}) AND g.grade_code = 'IP'
            ORDER BY d.department_code, c.course_number, p.last_name
        ''', (uid,))
        students = cursor.fetchall()
        current_app.logger.info(f"Instructor {uid} accessed the pending grades entry sheet.")
    except pymysql.Error as e:
        flash(_("Error loading grades."), "error")
        current_app.logger.error(f"DB error in faculty grades: {e}")
    finally:
        if conn:
            conn.close()
    return render_template('faculty_instructor/faculty_grades.html', students=students)


@regs_bp.route('/submit_grade/<int:enrollment_id>', methods=['POST'])
@login_required
@role_required('system_admin', 'faculty_instructor')
def submit_grade(enrollment_id):
    '''Submit final grade for student enrollment'''
    uid = session['user_id']
    grade = request.form.get('grade')

    valid_grades = {'A', 'A-', 'B+', 'B', 'B-', 'C+', 'C', 'F'}
    if grade not in valid_grades:
        flash(_("Invalid grade selected."), "error")
        current_app.logger.warning(f"Instructor {uid} attempted to submit an invalid grade ('{grade}') for enrollment {enrollment_id}.")
        return redirect(url_for('instructor.regs.grades'))

    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(f'''
            SELECT e.enrollment_id, g.grade_code
            FROM enrollment e
            JOIN grades g ON g.grade_id = e.grade_id
            JOIN course_offerings co ON co.offering_id = e.offering_id
            WHERE e.enrollment_id = %s AND co.instructor_id = ({_faculty_subquery()})
        ''', (enrollment_id, uid))
        enrollment = cursor.fetchone()

        if not enrollment:
            flash(_("You are not authorized to grade this student."), "error")
            current_app.logger.warning(f"Instructor {uid} attempted to submit a grade for enrollment {enrollment_id} without authorization.")
            return redirect(url_for('instructor.regs.grades'))

        if enrollment['grade_code'] != 'IP':
            flash(_("Grade already submitted and cannot be changed."), "error")
            current_app.logger.warning(f"Instructor {uid} attempted to overwrite a locked grade for enrollment {enrollment_id}.")
            return redirect(url_for('instructor.regs.grades'))

        cursor.execute(
            '''
            UPDATE enrollment
            SET grade_id = (SELECT grade_id FROM grades WHERE grade_code = %s),
                grade_submitted_at = NOW()
            WHERE enrollment_id = %s
            ''',
            (grade, enrollment_id)
        )
        conn.commit()
        flash(_("Grade submitted successfully."), "success")
        current_app.logger.info(f"Instructor {uid} successfully submitted grade '{grade}' for enrollment {enrollment_id}.")
    except pymysql.Error as e:
        flash(_("A database error occurred."), "error")
        current_app.logger.error(f"DB error submitting grade: {e}")
    finally:
        if conn:
            conn.close()
    return redirect(url_for('instructor.regs.grades'))
