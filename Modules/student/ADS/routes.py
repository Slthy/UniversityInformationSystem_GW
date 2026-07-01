from flask import render_template, session, request, redirect, url_for, flash, current_app, send_file
import pymysql
from flask_babel import _
from itertools import groupby
from fpdf import FPDF
from io import BytesIO
from . import ads_bp
from utils.decorators import login_required, role_required
from utils.functions import get_db_connection, _student_id, calculate_gpa

@ads_bp.route('/transcript')
@ads_bp.route('/transcript/<int:student_id>')
@login_required
@role_required('system_admin', 'student', 'alumni', 'advisor')
def transcript(student_id=None):
    '''Display student academic transcript with GPA and course history'''
    uid = session['user_id']
    all_courses = []
    graduation_info = None
    conn = None

    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        if student_id is None:
            student_id = _student_id(cursor, uid)
        else:
            # If viewing another student's transcript, check permissions
            if session.get('role') == 'ADVISOR':
                cursor.execute('''
                    SELECT f.faculty_id FROM faculty f
                    JOIN persons p ON p.person_id = f.person_id
                    WHERE p.user_id = %s
                ''', (uid,))
                faculty_record = cursor.fetchone()
                if not faculty_record:
                    flash(_("Authorization error."), "error")
                    return render_template('student/transcript.html', all_courses=[], total_credits=0, gpa=0.0, graduation_info=None)

                # Check if this student is their advisee
                cursor.execute('''
                    SELECT student_id FROM students
                    WHERE student_id = %s AND advisor_id = %s
                ''', (student_id, faculty_record['faculty_id']))
                if not cursor.fetchone():
                    flash(_("You don't have access to this student's transcript."), "error")
                    return render_template('student/transcript.html', all_courses=[], total_credits=0, gpa=0.0, graduation_info=None)
            elif session.get('role') not in ['SYSTEM_ADMIN']:
                flash(_("You don't have access to this student's transcript."), "error")
                return render_template('student/transcript.html', all_courses=[], total_credits=0, gpa=0.0, graduation_info=None)

        if not student_id:
            flash(_("Student profile not found."), "error")
            return render_template('student/transcript.html', all_courses=[], total_credits=0, gpa=0.0, graduation_info=None)

        cursor.execute('''
            SELECT d.department_code, c.course_number, c.title, c.credit_hours,
                   g.grade_code, t.term_name, co.year, g.grade_points, g.counts_toward_gpa
            FROM enrollment e
            JOIN course_offerings co ON co.offering_id = e.offering_id
            JOIN courses c ON c.course_id = co.course_id
            JOIN departments d ON d.department_id = c.department_id
            JOIN terms t ON t.term_id = co.term_id
            JOIN grades g ON g.grade_id = e.grade_id
            WHERE e.student_id = %s
            ORDER BY co.year, t.term_sort_order
        ''', (student_id,))
        all_courses = cursor.fetchall()

        if session.get('role') == 'ALUMNI':
            cursor.execute('''
                SELECT ga.graduation_year, t.term_name
                FROM graduation_applications ga
                JOIN terms t ON t.term_id = ga.graduation_term_id
                WHERE ga.student_id = %s
                ORDER BY ga.submitted_at DESC
                LIMIT 1
            ''', (student_id,))
            graduation_info = cursor.fetchone()

        current_app.logger.info(f"Student {uid} accessed their academic transcript.")
    except pymysql.Error as e:
        current_app.logger.error(f"DB error in transcript: {e}")
    finally:
        if conn:
            conn.close()

    total_credits = sum(c['credit_hours'] for c in all_courses if c['grade_code'] != 'IP')
    gpa_credits = sum(c['credit_hours'] for c in all_courses if c['counts_toward_gpa'] and c['grade_points'] is not None)
    total_points = sum(float(c['grade_points']) * c['credit_hours'] for c in all_courses if c['counts_toward_gpa'] and c['grade_points'] is not None)
    gpa = round(total_points / gpa_credits, 2) if gpa_credits > 0 else 0.0

    return render_template('student/transcript.html',
                           all_courses=all_courses,
                           total_credits=total_credits,
                           gpa=gpa,
                           graduation_info=graduation_info)

@ads_bp.route('/form1', methods=['GET', 'POST'])
@login_required
@role_required('system_admin', 'student')
def form1():
    '''Handle Form 1 submission and display for course selection'''
    uid = session['user_id']
    conn = None
    student = None
    latest_form1 = None
    form1_courses = []
    available_courses = []

    # Handle POST request - form submission
    if request.method == 'POST':
        try:
            conn = get_db_connection()
            cursor = conn.cursor()
            student_id = _student_id(cursor, uid)

            if not student_id:
                flash(_("Student profile not found."), "error")
                return redirect(url_for('student.ads.form1'))

            # Get selected courses from form
            selected_course_ids = request.form.getlist('courses')
            if not selected_course_ids:
                flash(_("Please select at least one course."), "error")
                return redirect(url_for('student.ads.form1'))

            # Check if form1 already exists
            cursor.execute('SELECT form1_id FROM form1 WHERE student_id = %s', (student_id,))
            existing_form = cursor.fetchone()

            if existing_form:
                form1_id = existing_form['form1_id']
                # Update existing form1
                cursor.execute('''
                    UPDATE form1
                    SET audit_result = 'PENDING',
                        advisor_decision = 'PENDING',
                        submitted_at = NOW(),
                        audit_performed_at = NULL,
                        advisor_decision_at = NULL
                    WHERE form1_id = %s
                ''', (form1_id,))

                # Delete existing course entries
                cursor.execute('DELETE FROM form1_courses WHERE form1_id = %s', (form1_id,))
            else:
                # Create new form1 record
                cursor.execute('''
                    INSERT INTO form1 (student_id, submitted_at)
                    VALUES (%s, NOW())
                ''', (student_id,))
                form1_id = cursor.lastrowid

            # Insert selected courses into form1_courses
            for course_id in selected_course_ids:
                cursor.execute('''
                    INSERT INTO form1_courses (form1_id, course_id)
                    VALUES (%s, %s)
                ''', (form1_id, course_id))

            # Delete any active graduation application
            cursor.execute('''
                DELETE FROM graduation_applications
                WHERE student_id = %s
            ''', (student_id,))

            conn.commit()

            flash(_("Form 1 submitted successfully."), "success")
            current_app.logger.info(f"Student {uid} submitted Form1 with {len(selected_course_ids)} courses.")

        except pymysql.Error as e:
            flash(_("Error submitting Form 1."), "error")
            current_app.logger.error(f"DB error in form1 submission: {e}")
            if conn:
                conn.rollback()
        finally:
            if conn:
                conn.close()

        return redirect(url_for('student.ads.form1'))
    
    # Handle GET request - display form
    marked_course = set()
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        student_id = _student_id(cursor, uid)

        if not student_id:
            flash(_("Student profile not found."), "error")
            return render_template('student/form1.html', student=None, latest_form1=None, form1_courses=[], available_courses=[], marked_course=set())

        # Get student info
        cursor.execute('''
            SELECT s.student_id, p.first_name, p.last_name, p.email,
                   d.department_code, prog.program_code, prog.program_name, prog.program_id
            FROM students s
            JOIN persons p ON p.person_id = s.person_id
            JOIN programs prog ON prog.program_id = s.program_id
            JOIN departments d ON d.department_id = prog.department_id
            WHERE s.student_id = %s
        ''', (student_id,))
        student = cursor.fetchone()

        # Get all available courses for selection
        if student:
            cursor.execute('''
                SELECT c.course_id, d.department_code, c.course_number,
                       c.title, c.credit_hours
                FROM courses c
                JOIN departments d ON d.department_id = c.department_id
                ORDER BY d.department_code, c.course_number
            ''')
            available_courses = cursor.fetchall()

            # Get courses student has taken/in progress
            cursor.execute('''
                SELECT DISTINCT co.course_id
                FROM enrollment e
                JOIN course_offerings co ON co.offering_id = e.offering_id
                JOIN grades g ON g.grade_id = e.grade_id
                WHERE e.student_id = %s AND (g.counts_for_credit = TRUE OR g.grade_code = 'IP')
            ''', (student_id,))
            marked_course = {row['course_id'] for row in cursor.fetchall()}

            # Get latest form1
            cursor.execute('''
                SELECT form1_id, audit_result, advisor_decision, submitted_at,
                       audit_performed_at, advisor_decision_at
                FROM form1
                WHERE student_id = %s
                ORDER BY submitted_at DESC
                LIMIT 1
            ''', (student_id,))
            latest_form1 = cursor.fetchone()

            # Get courses associated with latest form1
            if latest_form1:
                cursor.execute('''
                    SELECT c.course_id, d.department_code, c.course_number,
                           c.title, c.credit_hours
                    FROM form1_courses fc
                    JOIN courses c ON c.course_id = fc.course_id
                    JOIN departments d ON d.department_id = c.department_id
                    WHERE fc.form1_id = %s
                    ORDER BY d.department_code, c.course_number
                ''', (latest_form1['form1_id'],))
                form1_courses = cursor.fetchall()
                marked_course.update({course['course_id'] for course in form1_courses})

        current_app.logger.info(f"Student {uid} accessed Form1.")

    except pymysql.Error as e:
        flash(_("Error loading Form 1."), "error")
        current_app.logger.error(f"DB error in form1: {e}")
    finally:
        if conn:
            conn.close()

    return render_template('student/form1.html',
                         student=student,
                         latest_form1=latest_form1,
                         form1_courses=form1_courses,
                         available_courses=available_courses,
                         marked_course=marked_course)

@ads_bp.route('/form1/audit', methods=['POST'])
@login_required
@role_required('system_admin', 'student')
def audit_form1():
    '''Validate Form 1 courses against program requirements'''
    uid = session['user_id']
    conn = None

    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        student_id = _student_id(cursor, uid)

        if not student_id:
            flash(_("Student profile not found."), "error")
            return redirect(url_for('student.ads.form1'))

        # Get the latest form1
        cursor.execute('''
            SELECT form1_id FROM form1
            WHERE student_id = %s
            ORDER BY submitted_at DESC
            LIMIT 1
        ''', (student_id,))
        form1_record = cursor.fetchone()

        if not form1_record:
            flash(_("No Form 1 submission found."), "error")
            return redirect(url_for('student.ads.form1'))

        form1_id = form1_record['form1_id']

        # Get courses in form1
        cursor.execute('''
            SELECT fc.course_id, c.title, d.department_code, c.credit_hours
            FROM form1_courses fc
            JOIN courses c ON c.course_id = fc.course_id
            JOIN departments d ON d.department_id = c.department_id
            WHERE fc.form1_id = %s
        ''', (form1_id,))
        form1_courses = cursor.fetchall()

        # Get student's program and requirements
        cursor.execute('''
            SELECT s.program_id, pr.min_total_credits, pr.max_non_cs_credits
            FROM students s
            JOIN program_requirements pr ON pr.program_id = s.program_id
            WHERE s.student_id = %s
        ''', (student_id,))
        program_info = cursor.fetchone()

        if not program_info:
            flash(_("Program information not found."), "error")
            return redirect(url_for('student.ads.form1'))

        program_id = program_info['program_id']
        min_total_credits = program_info['min_total_credits']
        max_non_cs_credits = program_info['max_non_cs_credits']

        # Get required courses for program
        cursor.execute('''
            SELECT prc.course_id
            FROM program_required_courses prc
            WHERE prc.program_id = %s
        ''', (program_id,))
        required_courses = {row['course_id'] for row in cursor.fetchall()}

        # Perform audit checks
        errors = []

        # Check 0: Maximum courses allowed
        if len(form1_courses) > 12:
            errors.append(f"Maximum 12 courses allowed: {len(form1_courses)} courses selected")

        # Check 1: Total credits
        total_credits = sum(course['credit_hours'] for course in form1_courses)
        if total_credits < min_total_credits:
            errors.append(f"Minimum credits: {total_credits} < {min_total_credits} required")

        # Check 2: Non-CS credits
        non_cs_credits = sum(course['credit_hours'] for course in form1_courses
                            if course['department_code'] != 'CSCI')
        if non_cs_credits > max_non_cs_credits:
            errors.append(f"Non-CS credits: {non_cs_credits} > {max_non_cs_credits} allowed")

        # Check 3: Required courses
        form1_course_ids = {course['course_id'] for course in form1_courses}
        missing_required = required_courses - form1_course_ids
        if missing_required:
            cursor.execute('''
                SELECT d.department_code, c.course_number
                FROM courses c
                JOIN departments d ON d.department_id = c.department_id
                WHERE c.course_id IN ({})
            '''.format(','.join(['%s'] * len(missing_required))), list(missing_required))
            missing_courses = cursor.fetchall()
            missing_str = ', '.join(f"{c['department_code']} {c['course_number']}"
                                   for c in missing_courses)
            errors.append(f"Missing required courses: {missing_str}")

        # Check 4: Prerequisites satisfied
        cursor.execute('''
            SELECT cp.course_id, cp.prerequisite_course_id,
                   c.title, d.department_code, c.course_number,
                   main_c.course_number AS main_course_number, main_d.department_code AS main_department_code
            FROM course_prerequisites cp
            JOIN courses c ON c.course_id = cp.prerequisite_course_id
            JOIN departments d ON d.department_id = c.department_id
            JOIN courses main_c ON main_c.course_id = cp.course_id
            JOIN departments main_d ON main_d.department_id = main_c.department_id
            WHERE cp.course_id IN ({})
        '''.format(','.join(['%s'] * len(form1_course_ids))), list(form1_course_ids))
        prerequisites = cursor.fetchall()

        unsatisfied_by_course = {}
        for prereq in prerequisites:
            if prereq['prerequisite_course_id'] not in form1_course_ids:
                course_key = f"{prereq['main_department_code']} {prereq['main_course_number']}"
                if course_key not in unsatisfied_by_course:
                    unsatisfied_by_course[course_key] = []
                unsatisfied_by_course[course_key].append(f"{prereq['department_code']} {prereq['course_number']}")

        if unsatisfied_by_course:
            for course, missing_prereqs in sorted(unsatisfied_by_course.items()):
                errors.append(f"Missing prerequisite for {course}: {', '.join(sorted(set(missing_prereqs)))}")

        # Update audit result
        if errors:
            audit_result = 'REJECTED'
            error_msg = " | ".join(errors)
            flash(_("Audit failed: ") + error_msg, "error")
        else:
            audit_result = 'APPROVED'
            flash(_("Audit passed successfully!"), "success")

        # Update timestamp 
        cursor.execute('''
            UPDATE form1
            SET audit_result = %s,
                audit_performed_at = NOW()
            WHERE form1_id = %s
        ''', (audit_result, form1_id))
        conn.commit()

        current_app.logger.info(f"Student {uid} ran Form1 audit with result: {audit_result}")

    except pymysql.Error as e:
        flash(_("Error performing audit."), "error")
        current_app.logger.error(f"DB error in audit_form1: {e}")
        if conn:
            conn.rollback()
    finally:
        if conn:
            conn.close()

    return redirect(url_for('student.ads.form1'))

@ads_bp.route('/graduation_application', methods=['GET', 'POST'])
@login_required
@role_required('system_admin', 'student')
def graduation_application():
    '''Handle graduation application submission and display'''
    uid = session['user_id']
    conn = None
    student = None
    latest_grad_app = None
    form1_status = None
    available_terms = []

    # Handle POST request - form submission
    if request.method == 'POST':
        try:
            conn = get_db_connection()
            cursor = conn.cursor()
            student_id = _student_id(cursor, uid)

            if not student_id:
                flash(_("Student profile not found."), "error")
                return redirect(url_for('student.ads.graduation_application'))

            # Get form inputs
            graduation_term_id = request.form.get('graduation_term_id')
            graduation_year = request.form.get('graduation_year')

            if not graduation_term_id or not graduation_year:
                flash(_("Please select a graduation term and year."), "error")
                return redirect(url_for('student.ads.graduation_application'))

            # Verify form1 exists and is fully approved
            cursor.execute('''
                SELECT form1_id FROM form1
                WHERE student_id = %s AND audit_result = 'APPROVED' AND advisor_decision = 'APPROVED'
                ORDER BY submitted_at DESC LIMIT 1
            ''', (student_id,))
            form1_record = cursor.fetchone()

            if not form1_record:
                flash(_("Form 1 must be approved before submitting graduation application."), "error")
                return redirect(url_for('student.ads.graduation_application'))

            form1_id = form1_record['form1_id']

            # Check if student already has a graduation application
            cursor.execute('''
                SELECT graduation_application_id FROM graduation_applications
                WHERE student_id = %s
            ''', (student_id,))
            existing_app = cursor.fetchone()

            if existing_app:
                # Update existing graduation application
                cursor.execute('''
                    UPDATE graduation_applications
                    SET form1_id = %s, graduation_term_id = %s, graduation_year = %s, audit_result = 'PENDING', gs_decision = 'PENDING', submitted_at = NOW()
                    WHERE graduation_application_id = %s
                ''', (form1_id, graduation_term_id, graduation_year, existing_app['graduation_application_id']))
            else:
                # Insert new graduation application
                cursor.execute('''
                    INSERT INTO graduation_applications (student_id, form1_id, graduation_term_id, graduation_year)
                    VALUES (%s, %s, %s, %s)
                ''', (student_id, form1_id, graduation_term_id, graduation_year))

            conn.commit()

            flash(_("Graduation application submitted successfully."), "success")
            current_app.logger.info(f"Student {uid} submitted graduation application.")

        except pymysql.Error as e:
            flash(_("Error submitting graduation application."), "error")
            current_app.logger.error(f"DB error in graduation application submission: {e}")
            if conn:
                conn.rollback()
        finally:
            if conn:
                conn.close()

        return redirect(url_for('student.ads.graduation_application'))
    
    # Handle GET request - display form
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        student_id = _student_id(cursor, uid)

        if not student_id:
            flash(_("Student profile not found."), "error")
            return render_template('student/graduation_application.html', student=None, latest_grad_app=None, form1_status=None, available_terms=[])

        # Get student info
        cursor.execute('''
            SELECT s.student_id, p.first_name, p.last_name, p.email,
                   d.department_code, prog.program_code, prog.program_name, prog.program_id
            FROM students s
            JOIN persons p ON p.person_id = s.person_id
            JOIN programs prog ON prog.program_id = s.program_id
            JOIN departments d ON d.department_id = prog.department_id
            WHERE s.student_id = %s
        ''', (student_id,))
        student = cursor.fetchone()

        if student:
            # Get latest graduation application
            cursor.execute('''
                SELECT ga.graduation_application_id, ga.graduation_year, ga.audit_result,
                       ga.gs_decision, ga.submitted_at, ga.cleared_at, t.term_name
                FROM graduation_applications ga
                JOIN terms t ON t.term_id = ga.graduation_term_id
                WHERE ga.student_id = %s
                ORDER BY ga.submitted_at DESC
                LIMIT 1
            ''', (student_id,))
            latest_grad_app = cursor.fetchone()

            # Get form1 status
            cursor.execute('''
                SELECT form1_id, audit_result, advisor_decision
                FROM form1
                WHERE student_id = %s
                ORDER BY submitted_at DESC
                LIMIT 1
            ''', (student_id,))
            form1_record = cursor.fetchone()

            if form1_record:
                form1_status = {
                    'form1_id': form1_record['form1_id'],
                    'audit_result': form1_record['audit_result'],
                    'advisor_decision': form1_record['advisor_decision'],
                    'is_approved': form1_record['audit_result'] == 'APPROVED' and form1_record['advisor_decision'] == 'APPROVED'
                }

            # Get available terms
            cursor.execute('''
                SELECT term_id, term_name FROM terms
                ORDER BY term_sort_order
            ''')
            available_terms = cursor.fetchall()

        current_app.logger.info(f"Student {uid} accessed graduation application.")

    except pymysql.Error as e:
        flash(_("Error loading graduation application."), "error")
        current_app.logger.error(f"DB error in graduation application: {e}")
    finally:
        if conn:
            conn.close()

    return render_template('student/graduation_application.html',
                         student=student,
                         latest_grad_app=latest_grad_app,
                         form1_status=form1_status,
                         available_terms=available_terms)

@ads_bp.route('/audit_application/<int:application_id>', methods=['POST'])
@login_required
@role_required('system_admin', 'student')
def audit_application(application_id):
    '''Validate graduation application against degree requirements'''
    uid = session['user_id']
    conn = None
    errors = []

    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        student_id = _student_id(cursor, uid)

        if not student_id:
            flash(_("Student profile not found."), "error")
            return redirect(url_for('student.ads.graduation_application'))

        # Fetch application 
        cursor.execute('''
            SELECT ga.graduation_application_id, ga.student_id, ga.form1_id,
                   s.program_id
            FROM graduation_applications ga
            JOIN students s ON s.student_id = ga.student_id
            WHERE ga.graduation_application_id = %s
        ''', (application_id,))
        app_record = cursor.fetchone()

        form1_id = app_record['form1_id']
        program_id = app_record['program_id']

        # Load program requirements
        cursor.execute('''
            SELECT min_gpa, max_grade_below_b
            FROM program_requirements
            WHERE program_id = %s
        ''', (program_id,))
        requirement = cursor.fetchone()

        if not requirement:
            flash(_("Program requirements not found."), "error")
            return redirect(url_for('student.ads.graduation_application'))

        min_gpa = float(requirement['min_gpa'])
        max_grade_below_b = int(requirement['max_grade_below_b'])

        # Check 1: Compare transcript vs form1 courses
        cursor.execute('''
            SELECT DISTINCT co.course_id
            FROM enrollment e
            JOIN course_offerings co ON co.offering_id = e.offering_id
            JOIN grades g ON g.grade_id = e.grade_id
            WHERE e.student_id = %s AND g.grade_code != 'IP'
        ''', (student_id,))
        transcript_courses = cursor.fetchall()
        transcript_course_ids = {row['course_id'] for row in transcript_courses}

        cursor.execute('''
            SELECT course_id FROM form1_courses WHERE form1_id = %s
        ''', (form1_id,))
        form1_courses = cursor.fetchall()
        form1_course_ids = {row['course_id'] for row in form1_courses}

        if transcript_course_ids != form1_course_ids:
            errors.append("Transcript courses do not match Form 1")

        # 5. Check 2: Compare GPA vs minimum GPA requirement
        cursor.execute('''
            SELECT g.grade_code, c.credit_hours
            FROM enrollment e
            JOIN course_offerings co ON co.offering_id = e.offering_id
            JOIN courses c ON c.course_id = co.course_id
            JOIN grades g ON g.grade_id = e.grade_id
            WHERE e.student_id = %s
        ''', (student_id,))
        transcript_courses = cursor.fetchall()
        gpa = calculate_gpa(transcript_courses, cursor)

        if gpa < min_gpa:
            errors.append(f"GPA {gpa:.2f} is below minimum {min_gpa:.2f}")

        # 6. Check 3: Compare grades below B vs maximum allowed
        cursor.execute('''
            SELECT COUNT(*) AS cnt
            FROM enrollment e
            JOIN grades g ON g.grade_id = e.grade_id
            WHERE e.student_id = %s AND g.grade_points IS NOT NULL AND g.grade_points < 3.0
        ''', (student_id,))
        grades_below_b = cursor.fetchone()
        grades_below_b_count = int(grades_below_b['cnt']) if grades_below_b else 0

        if grades_below_b_count > max_grade_below_b:
            errors.append(f"Grades below B {grades_below_b_count} exceed maximum {max_grade_below_b}")

        # Update result
        if errors:
            audit_result = 'REJECTED'
            error_msg = " | ".join(errors)
            flash(_("Audit failed: ") + error_msg, "error")
        else:
            audit_result = 'APPROVED'
            flash(_("Audit passed successfully!"), "success")

        cursor.execute('''
            UPDATE graduation_applications
            SET audit_result = %s, audit_performed_at = NOW()
            WHERE graduation_application_id = %s
        ''', (audit_result, application_id))
        conn.commit()

        current_app.logger.info(f"Student {uid} ran graduation application audit with result: {audit_result}")

    except pymysql.Error as e:
        flash(_("Error performing audit."), "error")
        current_app.logger.error(f"DB error in audit_application: {e}")
        if conn:
            conn.rollback()
    finally:
        if conn:
            conn.close()

    return redirect(url_for('student.ads.graduation_application'))

@ads_bp.route('/transcript/download')
@login_required
@role_required('student')
def download_transcript():
    '''Generate and download transcript as PDF file'''
    uid = session['user_id']
    conn = None

    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        student_id = _student_id(cursor, uid)
        if not student_id:
            flash(_("Student profile not found."), "error")
            return redirect(url_for('student.ads.transcript'))

        # Get student info
        cursor.execute('''
            SELECT s.student_id, p.first_name, p.last_name, p.email, prog.program_code, dep.department_name
            FROM students s
            JOIN persons p ON p.person_id = s.person_id
            JOIN programs prog ON prog.program_id = s.program_id
            JOIN departments dep ON dep.department_id = prog.department_id
            WHERE s.student_id = %s
        ''', (student_id,))
        student = cursor.fetchone()

        # Get all courses
        cursor.execute('''
            SELECT d.department_code, c.course_number, c.title, c.credit_hours,
                   g.grade_code, t.term_name, co.year, g.grade_points, g.counts_toward_gpa
            FROM enrollment e
            JOIN course_offerings co ON co.offering_id = e.offering_id
            JOIN courses c ON c.course_id = co.course_id
            JOIN departments d ON d.department_id = c.department_id
            JOIN terms t ON t.term_id = co.term_id
            JOIN grades g ON g.grade_id = e.grade_id
            WHERE e.student_id = %s
            ORDER BY co.year, t.term_sort_order
        ''', (student_id,))
        all_courses = cursor.fetchall()

        current_app.logger.info(f"Student {uid} downloaded their academic transcript.")
    except pymysql.Error as e:
        current_app.logger.error(f"DB error in download_transcript: {e}")
        flash(_("Error generating transcript."), "error")
        return redirect(url_for('student.ads.transcript'))
    finally:
        if conn:
            conn.close()

    if not student or not all_courses:
        flash(_("Cannot generate transcript."), "error")
        return redirect(url_for('student.ads.transcript'))

    # Calculate GPA
    total_credits = sum(c['credit_hours'] for c in all_courses if c['grade_code'] != 'IP')
    gpa_credits = sum(c['credit_hours'] for c in all_courses if c['counts_toward_gpa'] and c['grade_points'] is not None)
    total_points = sum(float(c['grade_points']) * c['credit_hours'] for c in all_courses if c['counts_toward_gpa'] and c['grade_points'] is not None)
    cumulative_gpa = round(total_points / gpa_credits, 2) if gpa_credits > 0 else 0.0

    # Create PDF
    pdf = FPDF()
    pdf.add_page()
    pdf.set_margins(20, 20, 20)

    # Header
    pdf.set_font('Helvetica', 'B', 16)
    pdf.cell(0, 10, 'Academic Lifecycle Portal', ln=True, align='C')
    pdf.set_font('Helvetica', '', 12)
    pdf.cell(0, 8, 'Unofficial Academic Transcript', ln=True, align='C')
    pdf.ln(6)

    # Divider
    pdf.line(20, pdf.get_y(), 190, pdf.get_y())
    pdf.ln(6)

    # Student info
    pdf.set_font('Helvetica', 'B', 11)
    pdf.cell(40, 7, 'Name:', ln=False)
    pdf.set_font('Helvetica', '', 11)
    pdf.cell(0, 7, f"{student['first_name']} {student['last_name']}", ln=True)

    pdf.set_font('Helvetica', 'B', 11)
    pdf.cell(40, 7, 'Student ID:', ln=False)
    pdf.set_font('Helvetica', '', 11)
    pdf.cell(0, 7, str(student['student_id']), ln=True)

    pdf.set_font('Helvetica', 'B', 11)
    pdf.cell(40, 7, 'Program:', ln=False)
    pdf.set_font('Helvetica', '', 11)
    pdf.cell(0, 7, student.get('department_name') or 'N/A', ln=True)

    pdf.set_font('Helvetica', 'B', 11)
    pdf.cell(40, 7, 'Email:', ln=False)
    pdf.set_font('Helvetica', '', 11)
    pdf.cell(0, 7, student.get('email') or 'N/A', ln=True)
    pdf.ln(4)

    pdf.line(20, pdf.get_y(), 190, pdf.get_y())
    pdf.ln(6)

    # Group rows by year + term
    def term_sort_key(row):
        term_order = {'Fall': 1, 'Spring': 2, 'Summer': 3}
        return (row['year'], term_order.get(row['term_name'], 99))

    sorted_rows = sorted(all_courses, key=term_sort_key)
    grouped = groupby(sorted_rows, key=lambda r: (r['year'], r['term_name']))

    for (year, term), courses in grouped:
        courses = list(courses)

        # Term header
        pdf.set_font('Helvetica', 'B', 11)
        pdf.set_fill_color(230, 230, 230)
        pdf.cell(0, 8, f'{term} {year}', ln=True, fill=True)
        pdf.ln(1)

        # Column headers
        pdf.set_font('Helvetica', 'B', 10)
        pdf.cell(30, 7, 'Course', border='B')
        pdf.cell(90, 7, 'Title', border='B')
        pdf.cell(20, 7, 'Credits', border='B', align='C')
        pdf.cell(20, 7, 'Grade', border='B', align='C')
        pdf.ln()

        # Course rows
        pdf.set_font('Helvetica', '', 10)
        term_points = 0
        term_credits = 0
        for course in courses:
            course_code = f"{course['department_code']} {course['course_number']}"
            pdf.cell(30, 7, course_code)
            pdf.cell(90, 7, course['title'])
            pdf.cell(20, 7, str(course['credit_hours']), align='C')
            pdf.cell(20, 7, course['grade_code'], align='C')
            pdf.ln()

            # Accumulate for term GPA
            if course['grade_code'] != 'IP' and course['counts_toward_gpa'] and course['grade_points'] is not None:
                term_points += float(course['grade_points']) * course['credit_hours']
                term_credits += course['credit_hours']

        # Term GPA
        if term_credits > 0:
            term_gpa = term_points / term_credits
            pdf.set_font('Helvetica', 'I', 10)
            pdf.cell(0, 7, f'Term GPA: {term_gpa:.2f}', align='R')
            pdf.ln()

    # GPA summary
    pdf.line(20, pdf.get_y(), 190, pdf.get_y())
    pdf.ln(4)
    pdf.set_font('Helvetica', 'B', 11)
    gpa_text = f"Cumulative GPA: {cumulative_gpa}"
    pdf.cell(80, 7, gpa_text)
    pdf.cell(60, 7, f"Total Credits: {total_credits}")
    pdf.ln()

    pdf_bytes = pdf.output()
    if isinstance(pdf_bytes, str):
        pdf_bytes = pdf_bytes.encode('latin-1')

    pdf_io = BytesIO(pdf_bytes)
    return send_file(pdf_io, mimetype='application/pdf', as_attachment=True,
                     download_name=f'transcript_{student["student_id"]}.pdf')
