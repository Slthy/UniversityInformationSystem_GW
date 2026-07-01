from flask import render_template, flash, session, current_app, request
from flask_babel import _
from utils.decorators import login_required, role_required
from utils.functions import get_db_connection
import pymysql
from . import ads_bp

# List of all advisees of the advisor
@ads_bp.route("/advisees_list", methods=['GET', 'POST'])
@login_required
@role_required('advisor', 'system_admin')
def advisees_list():
    """Render the advisor's roster of assigned advisees and each student's Form 1 status."""
    uid = session['user_id']
    advisees = []
    conn = None

    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        # Get faculty_id 
        cursor.execute('''
            SELECT f.faculty_id
            FROM faculty f
            JOIN persons p ON p.person_id = f.person_id
            WHERE p.user_id = %s
        ''', (uid,))
        faculty_record = cursor.fetchone()

        if not faculty_record:
            current_app.logger.warning(f"User {uid} with advisor role has no faculty record")
            return render_template("advisor/ads_list.html", advisees=[])

        faculty_id = faculty_record['faculty_id']

        # Get advisees of the advisor
        cursor.execute('''
            SELECT s.student_id, p.first_name, p.last_name, p.email,
                   prog.program_code, prog.program_name, d.department_code,
                   s.current_status, s.matriculated_at, COALESCE(f1.audit_result, 'NOT_SUBMITTED') as form1_status
            FROM students s
            JOIN persons p ON p.person_id = s.person_id
            JOIN programs prog ON prog.program_id = s.program_id
            JOIN departments d ON d.department_id = prog.department_id
            LEFT JOIN form1 f1 ON f1.student_id = s.student_id
            WHERE s.advisor_id = %s
            ORDER BY p.last_name, p.first_name
        ''', (faculty_id,))
        advisees = cursor.fetchall()

        current_app.logger.info(f"Advisor {uid} accessed advisees list with {len(advisees)} advisees")

    except pymysql.Error as e:
        flash(_("Error loading advisees list."), "error")
        current_app.logger.error(f"DB error in advisees_list: {e}")
    finally:
        if conn:
            conn.close()

    return render_template("advisor/ads_list.html", advisees=advisees)

# Review Form 1 for a specific student
@ads_bp.route('/form1_review/<int:student_id>', methods=['GET', 'POST'])
@login_required
@role_required('advisor', 'system_admin')
def form1_review(student_id):
    """Display and process advisor approval decisions for a student's submitted Form 1."""
    uid = session['user_id']
    conn = None

    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        # Get faculty_id
        cursor.execute('''
            SELECT f.faculty_id
            FROM faculty f
            JOIN persons p ON p.person_id = f.person_id
            WHERE p.user_id = %s
        ''', (uid,))
        faculty_record = cursor.fetchone()

        if not faculty_record:
            current_app.logger.warning(f"User {uid} with advisor role has no faculty record")
            flash(_("Authorization error."), "error")
            return render_template("advisor/form1_review.html")

        faculty_id = faculty_record['faculty_id']

        # Get Form 1 record for the student and check if the advisor has access to it
        cursor.execute('''
            SELECT s.student_id, p.first_name, p.last_name, p.email, p.user_id,
                   f1.form1_id, f1.audit_result, f1.advisor_decision,
                   f1.submitted_at, f1.audit_performed_at
            FROM students s
            JOIN persons p ON p.person_id = s.person_id
            JOIN form1 f1 ON f1.student_id = s.student_id
            WHERE s.student_id = %s AND s.advisor_id = %s
        ''', (student_id, faculty_id))
        form1_record = cursor.fetchone()

        if not form1_record:
            flash(_("Form 1 not found or you don't have access to this student."), "error")
            return render_template("advisor/form1_review.html")

        # Handle form submission 
        if request.method == 'POST':
            decision = request.form.get('decision')

            if decision not in ['APPROVED', 'REJECTED']:
                flash(_("Invalid decision."), "error")
                return render_template("advisor/form1_review.html", form1=form1_record)
            
            # Update advisor decision in the database
            cursor.execute('''
                UPDATE form1
                SET advisor_decision = %s, advisor_decision_at = NOW()
                WHERE form1_id = %s
            ''', (decision, form1_record['form1_id']))
            conn.commit()

            # lift advising hold
            if decision in ['APPROVED']:
                cursor.execute('''
                    UPDATE students
                    SET advising_hold_active = FALSE, advising_hold_lifted_at = NOW()
                    WHERE student_id = %s
                ''', (student_id,))
                conn.commit()

            flash(_("Form 1 decision saved successfully."), "success")
            current_app.logger.info(f"Advisor {uid} set Form 1 decision to {decision} for student {student_id}")
            return render_template("advisor/form1_review.html", form1=form1_record, decision_saved=True)

        # Get courses for the Form 1 record
        cursor.execute('''
            SELECT d.department_code, c.course_number, c.title, c.credit_hours
            FROM form1_courses fc
            JOIN courses c ON c.course_id = fc.course_id
            JOIN departments d ON d.department_id = c.department_id
            WHERE fc.form1_id = %s
        ''', (form1_record['form1_id'],))
        courses = cursor.fetchall()

        return render_template("advisor/form1_review.html", form1=form1_record, courses=courses)

    except pymysql.Error as e:
        flash(_("Error loading Form 1 review."), "error")
        current_app.logger.error(f"DB error in form1_review: {e}")
        return render_template('advisor/form1_review.html')
    finally:
        if conn:
            conn.close()
