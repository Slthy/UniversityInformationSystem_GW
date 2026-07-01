from flask import render_template, request, flash, redirect, url_for, current_app, session
from utils.decorators import role_required, login_required
from utils.functions import get_db_connection, calculate_gpa
from . import ads_bp
import pymysql

from flask_babel import _

# assign advisor to student
@ads_bp.route('/assign-advisor/<int:student_id>', methods=['POST'])
@login_required
@role_required('system_admin', 'grad_secretary', 'registrar')
def assign_advisor(student_id):
    """Assign or unassign an academic advisor for a student record."""
    conn = None
    gs_id = session.get('user_id', 'Unknown')
    try:
        advisor_id = request.form.get('advisor_id', '').strip()

        conn = get_db_connection()
        cursor = conn.cursor()

        if advisor_id and advisor_id != 'none':
            # validate advisor exists
            cursor.execute('SELECT faculty_id FROM faculty WHERE faculty_id = %s', (int(advisor_id),))
            advisor = cursor.fetchone()
            if not advisor:
                flash(_("Invalid advisor."), "error")
                return redirect(url_for('grad_secretery.ads.student_transcript', student_id=student_id))

            # assign advisor
            cursor.execute('UPDATE students SET advisor_id = %s WHERE student_id = %s', (int(advisor_id), student_id))
            flash(_("Advisor assigned successfully."), "success")
            current_app.logger.info(f"Grad Secretary {gs_id} assigned advisor {advisor_id} to student {student_id}.")
        else:
            # unassign advisor
            cursor.execute('UPDATE students SET advisor_id = NULL WHERE student_id = %s', (student_id,))
            flash(_("Advisor unassigned successfully."), "success")
            current_app.logger.info(f"Grad Secretary {gs_id} unassigned advisor from student {student_id}.")

        conn.commit()
    except pymysql.Error as e:
        flash(_("Error assigning advisor."), "error")
        current_app.logger.error(f"DB error in assign_advisor: {e}")
    finally:
        if conn:
            conn.close()

    return redirect(url_for('grad_secretery.regs.records'))

# student transcript
@ads_bp.route('/records/<int:student_id>')
@login_required
@role_required('system_admin', 'grad_secretary', 'registrar')
def student_transcript(student_id):
    """Display a student's transcript, completed coursework, and calculated GPA."""
    student = None
    courses = []
    gpa = 0.0
    conn = None
    gs_id = session.get('user_id', 'Unknown')
    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        # Get student info
        cursor.execute('''
            SELECT p.user_id, p.first_name, p.last_name, p.email, pr.program_name, pr.degree_level
            FROM students s
            JOIN persons p ON s.person_id = p.person_id
            JOIN programs pr ON s.program_id = pr.program_id
            WHERE s.student_id = %s
        ''', (student_id,))
        student = cursor.fetchone()

        # Get all courses
        cursor.execute('''
            SELECT e.enrollment_id, c.course_number, d.department_code, c.title, c.credit_hours,
                   g.grade_code, co.term_id, co.year,
                   t.term_name
            FROM enrollment e
            JOIN course_offerings co ON e.offering_id = co.offering_id
            JOIN courses c ON co.course_id = c.course_id
            JOIN departments d ON c.department_id = d.department_id
            JOIN grades g ON e.grade_id = g.grade_id
            JOIN terms t ON co.term_id = t.term_id
            WHERE e.student_id = (SELECT student_id FROM students WHERE student_id = %s)
            ORDER BY co.year, t.term_sort_order
        ''', (student_id,))
        courses = cursor.fetchall()

        gpa = calculate_gpa(courses, cursor)

        current_app.logger.info(f"Grad Secretary {gs_id} accessed the transcript for student ID {student_id}.")
    except pymysql.Error as e:
        flash(_("Error loading transcript."), "error")
        current_app.logger.error(f"DB error in gs transcript: {e}")
    finally:
        if conn:
            conn.close()
    return render_template('grad_secretary/gs_transcript.html', student=student, courses=courses, gpa=gpa)

# Change grade for an enrollment
@ads_bp.route('/override-grades/<int:enroll_id>', methods=['POST'])
@login_required
@role_required('system_admin', 'grad_secretary', 'registrar')
def submit_override(enroll_id):
    """Override the recorded grade for a specific enrollment."""
    conn = None
    gs_id = session.get('user_id', 'Unknown')
    student_id = None
    try:
        grade_code = request.form.get('grade', '').strip().upper()

        conn = get_db_connection()
        cursor = conn.cursor()

        cursor.execute('SELECT grade_id FROM grades WHERE grade_code = %s', (grade_code,))
        grade = cursor.fetchone()

        if not grade:
            flash(_("Invalid grade code."), "error")
            return redirect(url_for('grad_secretery.ads.submit_override', enroll_id=enroll_id))

        # get student_id for redirect
        cursor.execute('SELECT student_id FROM enrollment WHERE enrollment_id = %s', (enroll_id,))
        enrollment = cursor.fetchone()
        if enrollment:
            student_id = enrollment.get('student_id')

        # Update the grade 
        cursor.execute(
            'UPDATE enrollment SET grade_id = %s WHERE enrollment_id = %s',
            (grade['grade_id'], enroll_id)
        )
        conn.commit()

        flash(_("Grade updated successfully."), "success")
        current_app.logger.info(f"Grad Secretary {gs_id} overrode grade for enrollment ID {enroll_id} to {grade_code}.")

    except pymysql.Error as e:
        flash(_("Error updating grade."), "error")
        current_app.logger.error(f"DB error in submit_override: {e}")
    finally:
        if conn:
            conn.close()

    if student_id:
        return redirect(url_for('grad_secretery.ads.student_transcript', student_id=student_id))
    return redirect(url_for('grad_secretery.regs.records'))

# Review Graduation Application for a specific student
@ads_bp.route('/graduation_review/<int:student_id>', methods=['GET', 'POST'])
@login_required
@role_required('system_admin', 'grad_secretary', 'registrar')
def graduation_review(student_id):
    """Render and process the graduate secretary review of a student's graduation application."""
    uid = session.get('user_id', 'Unknown')
    conn = None

    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        # Get Graduation Application record for the student
        cursor.execute('''
            SELECT s.student_id, p.first_name, p.last_name, p.email, p.user_id,
                   ga.graduation_application_id, ga.audit_result, ga.gs_decision,
                   ga.submitted_at, ga.audit_performed_at, ga.form1_id,
                   ga.graduation_term_id, ga.graduation_year
            FROM students s
            JOIN persons p ON p.person_id = s.person_id
            JOIN graduation_applications ga ON ga.student_id = s.student_id
            WHERE s.student_id = %s
        ''', (student_id,))
        graduation_record = cursor.fetchone()

        if not graduation_record:
            flash(_("Graduation application not found."), "error")
            return render_template("grad_secretary/graduation_review.html", graduation=None)

        # Handle form submission
        if request.method == 'POST':
            decision = request.form.get('decision')

            if decision not in ['APPROVED', 'REJECTED']:
                flash(_("Invalid decision."), "error")
                return render_template("grad_secretary/graduation_review.html", graduation=graduation_record)

            # Update grad secretary decision in the database
            cursor.execute('''
                UPDATE graduation_applications
                SET gs_decision = %s, gs_decision_at = NOW()
                WHERE graduation_application_id = %s
            ''', (decision, graduation_record['graduation_application_id']))

            if decision == 'APPROVED':
                user_id = graduation_record['user_id']

                try:
                    # Get transcript for GPA calculation
                    cursor.execute('''
                        SELECT d.department_code, c.course_number, c.title, c.credit_hours, g.grade_code, g.grade_points
                        FROM enrollment e
                        JOIN course_offerings co ON co.offering_id = e.offering_id
                        JOIN courses c ON c.course_id = co.course_id
                        JOIN departments d ON d.department_id = c.department_id
                        JOIN grades g ON g.grade_id = e.grade_id
                        WHERE e.student_id = %s
                        ORDER BY d.department_code, c.course_number
                    ''', (student_id,))
                    transcript = cursor.fetchall()

                    # Calculate final GPA
                    final_gpa = calculate_gpa(transcript, cursor)

                    # Look up role IDs
                    cursor.execute("SELECT role_id FROM roles WHERE role_name = 'STUDENT'")
                    student_role = cursor.fetchone()
                    cursor.execute("SELECT role_id FROM roles WHERE role_name = 'ALUMNI'")
                    alumni_role = cursor.fetchone()

                    if student_role and alumni_role:
                        # Remove STUDENT role from user_roles
                        cursor.execute(
                            "DELETE FROM user_roles WHERE user_id = %s AND role_id = %s",
                            (user_id, student_role['role_id'])
                        )
                        # Add ALUMNI role to user_roles
                        cursor.execute(
                            "INSERT IGNORE INTO user_roles (user_id, role_id) VALUES (%s, %s)",
                            (user_id, alumni_role['role_id'])
                        )

                    # Update student status to ALUMNI
                    cursor.execute(
                        "UPDATE students SET current_status = 'ALUMNI' WHERE student_id = %s",
                        (student_id,)
                    )

                    # Insert into alumni table
                    cursor.execute('''
                        INSERT INTO alumni (student_id, graduation_term_id, graduation_year, final_gpa)
                        VALUES (%s, %s, %s, %s)
                        ON DUPLICATE KEY UPDATE final_gpa = VALUES(final_gpa)
                    ''', (student_id, graduation_record['graduation_term_id'],
                          graduation_record['graduation_year'], final_gpa))
                except pymysql.Error as approval_error:
                    current_app.logger.error(f"Error during graduation approval for student {student_id}: {approval_error}")
                    raise

            conn.commit()

            flash(_("Graduation application decision saved successfully."), "success")
            current_app.logger.info(f"Grad Secretary {uid} set graduation application decision to {decision} for student {student_id}")
            return redirect(url_for('grad_secretery.regs.records'))

        # Get student transcript with grades
        cursor.execute('''
            SELECT d.department_code, c.course_number, c.title, c.credit_hours, g.grade_code
            FROM enrollment e
            JOIN course_offerings co ON co.offering_id = e.offering_id
            JOIN courses c ON c.course_id = co.course_id
            JOIN departments d ON d.department_id = c.department_id
            JOIN grades g ON g.grade_id = e.grade_id
            WHERE e.student_id = %s
            ORDER BY d.department_code, c.course_number
        ''', (student_id,))
        transcript = cursor.fetchall()

        return render_template("grad_secretary/graduation_review.html", graduation=graduation_record, transcript=transcript)

    except pymysql.Error as e:
        flash(_("Error loading graduation application review."), "error")
        current_app.logger.error(f"DB error in graduation_review: {e}")
        return render_template('grad_secretary/graduation_review.html', graduation=None)
    finally:
        if conn:
            conn.close()

@ads_bp.route('/reports/graduating', methods=['GET'])
@login_required
@role_required('system_admin', 'grad_secretary', 'registrar')
def gs_graduating_report():
    """Display a filterable report of students whose graduation application has been approved."""
    sel_semester = request.args.get('semester', '').strip()
    sel_year = request.args.get('year', '').strip()
    sel_program_id = request.args.get('program_id', '').strip()

    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        cursor.execute(
            "SELECT program_id, program_code, degree_level FROM programs ORDER BY program_code"
        )
        programs = cursor.fetchall()

        cursor.execute(
            "SELECT DISTINCT ga.graduation_year FROM graduation_applications ga "
            "WHERE ga.graduation_year IS NOT NULL ORDER BY ga.graduation_year DESC"
        )
        years = [r['graduation_year'] for r in cursor.fetchall()]

        where = ["ga.gs_decision = 'APPROVED'"]
        params = []
        if sel_semester:
            where.append("t.term_name = %s")
            params.append(sel_semester)
        if sel_year:
            where.append("ga.graduation_year = %s")
            params.append(int(sel_year))
        if sel_program_id:
            where.append("s.program_id = %s")
            params.append(int(sel_program_id))

        cursor.execute(f"""
            SELECT p.first_name, p.last_name, p.email,
                   pr.program_code, pr.degree_level,
                   t.term_name, ga.graduation_year, ga.gs_decision_at, s.student_id
            FROM graduation_applications ga
            JOIN students s  ON ga.student_id   = s.student_id
            JOIN persons p   ON s.person_id     = p.person_id
            JOIN programs pr ON s.program_id    = pr.program_id
            JOIN terms t     ON ga.graduation_term_id = t.term_id
            WHERE {' AND '.join(where)}
            ORDER BY p.last_name, p.first_name
        """, tuple(params))
        graduating = cursor.fetchall()

        current_app.logger.info(
            "GS graduating report accessed: semester=%s year=%s program_id=%s",
            sel_semester, sel_year, sel_program_id
        )
        return render_template(
            'grad_secretary/gs_graduating_report.html',
            graduating=graduating, programs=programs, years=years,
            sel_semester=sel_semester, sel_year=sel_year, sel_program_id=sel_program_id,
        )
    except pymysql.Error as e:
        flash(_("Error loading graduating students report."), "error")
        current_app.logger.error("DB error in gs_graduating_report: %s", e)
        return render_template(
            'grad_secretary/gs_graduating_report.html',
            graduating=[], programs=[], years=[],
            sel_semester='', sel_year='', sel_program_id='',
        )
    finally:
        if conn:
            conn.close()

@ads_bp.route('/reports/alumni', methods=['GET'])
@login_required
@role_required('system_admin', 'grad_secretary', 'registrar')
def gs_alumni_report():
    """Display a filterable report of program alumni."""
    sel_semester = request.args.get('semester', '').strip()
    sel_year = request.args.get('year', '').strip()
    sel_program_id = request.args.get('program_id', '').strip()

    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        cursor.execute(
            "SELECT program_id, program_code, degree_level FROM programs ORDER BY program_code"
        )
        programs = cursor.fetchall()

        cursor.execute(
            "SELECT DISTINCT al.graduation_year FROM alumni al "
            "WHERE al.graduation_year IS NOT NULL ORDER BY al.graduation_year DESC"
        )
        years = [r['graduation_year'] for r in cursor.fetchall()]

        where = ["1=1"]
        params = []
        if sel_semester:
            where.append("t.term_name = %s")
            params.append(sel_semester)
        if sel_year:
            where.append("al.graduation_year = %s")
            params.append(int(sel_year))
        if sel_program_id:
            where.append("s.program_id = %s")
            params.append(int(sel_program_id))

        cursor.execute(f"""
            SELECT p.first_name, p.last_name, p.email,
                   pr.program_code, pr.degree_level,
                   t.term_name, al.graduation_year, al.final_gpa, al.graduated_at,
                   s.student_id
            FROM alumni al
            JOIN students s  ON al.student_id        = s.student_id
            JOIN persons p   ON s.person_id          = p.person_id
            JOIN programs pr ON s.program_id         = pr.program_id
            JOIN terms t     ON al.graduation_term_id = t.term_id
            WHERE {' AND '.join(where)}
            ORDER BY al.graduation_year DESC, p.last_name
        """, tuple(params))
        alumni_list = cursor.fetchall()

        current_app.logger.info(
            "GS alumni report accessed: semester=%s year=%s program_id=%s",
            sel_semester, sel_year, sel_program_id
        )
        return render_template(
            'grad_secretary/gs_alumni_report.html',
            alumni_list=alumni_list, programs=programs, years=years,
            sel_semester=sel_semester, sel_year=sel_year, sel_program_id=sel_program_id,
        )
    except pymysql.Error as e:
        flash(_("Error loading alumni report."), "error")
        current_app.logger.error("DB error in gs_alumni_report: %s", e)
        return render_template(
            'grad_secretary/gs_alumni_report.html',
            alumni_list=[], programs=[], years=[],
            sel_semester='', sel_year='', sel_program_id='',
        )
    finally:
        if conn:
            conn.close()
