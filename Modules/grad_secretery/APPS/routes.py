import re
import uuid6
import pymysql

from bcrypt import gensalt, hashpw
from flask import current_app, flash, g, redirect, render_template, request, session, url_for
from flask_babel import _

from utils.decorators import login_required, role_required
from utils.functions import get_db_connection
from utils.functions import ( get_current_user_id, get_person_by_user_id, get_faculty_by_user_id,)
from . import apps_bp

@apps_bp.route("/", methods=["GET"])
@login_required
@role_required("grad_secretary", "registrar")
def index():
    """Render the graduate secretary admissions home page."""
    current_app.logger.info("Grad secretary APPS home endpoint accessed.")
    return render_template("grad_secretary/index.html")

def update_application_completeness(cursor, app_id):
    """Recalculate whether an application has complete materials and update its workflow status."""
    cursor.execute(
        '''
        SELECT
            app_id,
            workflow_status_code,
            submitted_at
        FROM applications
        WHERE app_id = %s
        ''',
        (app_id,),
    )
    application = cursor.fetchone()

    if not application:
        return False

    current_status = application['workflow_status_code']

    if current_status not in ('SUBMITTED', 'MATERIALS_PENDING', 'READY_FOR_REVIEW'):
        return False

    cursor.execute(
        '''
        SELECT
            COUNT(*) AS total_count,
            SUM(CASE WHEN status_code = 'RECEIVED' THEN 1 ELSE 0 END) AS received_count
        FROM transcripts
        WHERE app_id = %s
        ''',
        (app_id,),
    )
    transcript_counts = cursor.fetchone()

    cursor.execute(
        '''
        SELECT
            COUNT(*) AS total_count,
            SUM(CASE WHEN status_code = 'SUBMITTED' THEN 1 ELSE 0 END) AS submitted_count
        FROM application_references
        WHERE app_id = %s
        ''',
        (app_id,),
    )
    reference_counts = cursor.fetchone()

    total_transcripts = transcript_counts['total_count'] or 0
    received_transcripts = transcript_counts['received_count'] or 0

    total_references = reference_counts['total_count'] or 0
    submitted_references = reference_counts['submitted_count'] or 0

    required_reference_count = 3

    all_transcripts_received = (
        total_transcripts > 0
        and received_transcripts == total_transcripts
    )

    enough_references_submitted = (
        submitted_references >= required_reference_count
    )

    materials_complete = (
        all_transcripts_received
        and enough_references_submitted
    )

    if materials_complete:
        next_status = 'READY_FOR_REVIEW'
    else:
        next_status = 'MATERIALS_PENDING'

    if next_status == current_status:
        return materials_complete

    if next_status == 'READY_FOR_REVIEW':
        cursor.execute(
            '''
            UPDATE applications
            SET workflow_status_code = 'READY_FOR_REVIEW',
                review_ready_at = COALESCE(review_ready_at, NOW())
            WHERE app_id = %s
            ''',
            (app_id,),
        )
    else:
        cursor.execute(
            '''
            UPDATE applications
            SET workflow_status_code = 'MATERIALS_PENDING',
                review_ready_at = NULL
            WHERE app_id = %s
            ''',
            (app_id,),
        )

    return materials_complete


@apps_bp.route("/admissions", methods=["GET"])
@login_required
@role_required("grad_secretary", "registrar", "system_admin")
def gs_admissions():
    """Render the admissions workflow landing page for graduate secretary, registrar, and admin users."""
    current_app.logger.info("Grad secretary admissions landing endpoint accessed.")
    return render_template("grad_secretary/gs_admissions.html")

@apps_bp.route("/admissions/status", methods=["GET"])
@login_required
@role_required("grad_secretary", "registrar", "system_admin")
def gs_application_status():
    """Display admissions workflow queues for pending materials, review status, and post-decision processing."""
    current_app.logger.info("Grad secretary application status endpoint accessed.")
    conn = get_db_connection()
    cursor = conn.cursor()

    try:
        cursor.execute(
            '''
            SELECT
                a.*,
                p.first_name,
                p.last_name,
                p.email,
                pr.program_code,
                pr.program_name,
                (
                    SELECT COUNT(*)
                    FROM transcripts t
                    WHERE t.app_id = a.app_id
                ) AS transcript_count,
                (
                    SELECT COUNT(*)
                    FROM transcripts t
                    WHERE t.app_id = a.app_id
                      AND t.status_code <> 'RECEIVED'
                ) AS pending_transcript_count
            FROM applications a
            JOIN persons p
                ON p.person_id = a.person_id
            JOIN programs pr
                ON pr.program_id = a.program_id
            WHERE a.workflow_status_code IN ('SUBMITTED', 'MATERIALS_PENDING')
              AND (
                    NOT EXISTS (
                        SELECT 1
                        FROM transcripts t
                        WHERE t.app_id = a.app_id
                    )
                    OR EXISTS (
                        SELECT 1
                        FROM transcripts t
                        WHERE t.app_id = a.app_id
                          AND t.status_code <> 'RECEIVED'
                    )
              )
            ORDER BY a.created_at DESC
            '''
        )
        transcript_pending_apps = cursor.fetchall()

        cursor.execute(
            '''
            SELECT
                a.*,
                p.first_name,
                p.last_name,
                p.email,
                pr.program_code,
                pr.program_name
            FROM applications a
            JOIN persons p
                ON p.person_id = a.person_id
            JOIN programs pr
                ON pr.program_id = a.program_id
            WHERE a.workflow_status_code = 'READY_FOR_REVIEW'
              AND NOT EXISTS (
                  SELECT 1
                  FROM reviews r
                  WHERE r.app_id = a.app_id
              )
            ORDER BY a.review_ready_at DESC, a.created_at DESC
            '''
        )
        ready_apps = cursor.fetchall()

        cursor.execute(
            '''
            SELECT
                a.*,
                p.first_name,
                p.last_name,
                p.email,
                pr.program_code,
                pr.program_name,
                (
                    SELECT COUNT(*)
                    FROM reviews r
                    WHERE r.app_id = a.app_id
                ) AS assigned_review_count,
                (
                    SELECT COUNT(*)
                    FROM reviews r
                    WHERE r.app_id = a.app_id
                      AND r.submitted_at IS NOT NULL
                ) AS completed_review_count
            FROM applications a
            JOIN persons p
                ON p.person_id = a.person_id
            JOIN programs pr
                ON pr.program_id = a.program_id
            WHERE a.workflow_status_code = 'UNDER_REVIEW'
              AND EXISTS (
                  SELECT 1
                  FROM reviews r
                  WHERE r.app_id = a.app_id
              )
              AND EXISTS (
                  SELECT 1
                  FROM reviews r
                  WHERE r.app_id = a.app_id
                    AND r.submitted_at IS NULL
              )
            ORDER BY a.created_at DESC
            '''
        )
        under_review_apps = cursor.fetchall()

        cursor.execute(
            '''
            SELECT
                a.*,
                p.first_name,
                p.last_name,
                p.email,
                pr.program_code,
                pr.program_name,
                (
                    SELECT COUNT(*)
                    FROM reviews r
                    WHERE r.app_id = a.app_id
                ) AS completed_review_count
            FROM applications a
            JOIN persons p
                ON p.person_id = a.person_id
            JOIN programs pr
                ON pr.program_id = a.program_id
            WHERE a.workflow_status_code = 'UNDER_REVIEW'
              AND NOT EXISTS (
                  SELECT 1
                  FROM application_decisions d
                  WHERE d.app_id = a.app_id
              )
              AND EXISTS (
                  SELECT 1
                  FROM reviews r
                  WHERE r.app_id = a.app_id
              )
              AND NOT EXISTS (
                  SELECT 1
                  FROM reviews r
                  WHERE r.app_id = a.app_id
                    AND r.submitted_at IS NULL
              )
            ORDER BY a.created_at DESC
            '''
        )
        decision_ready_apps = cursor.fetchall()

        cursor.execute(
            '''
            SELECT
                a.*,
                p.first_name,
                p.last_name,
                p.email,
                pr.program_code,
                pr.program_name,
                d.decision_code,
                aa.accepted_at,
                aa.deposit_received_at,
                aa.matriculated_at
            FROM applications a
            JOIN persons p
                ON p.person_id = a.person_id
            JOIN programs pr
                ON pr.program_id = a.program_id
            JOIN application_decisions d
                ON d.app_id = a.app_id
            JOIN application_acceptances aa
                ON aa.app_id = a.app_id
            WHERE d.decision_code IN ('ADMIT', 'ADMIT_WITH_AID')
              AND aa.accepted_at IS NOT NULL
              AND aa.deposit_received_at IS NULL
              AND aa.matriculated_at IS NULL
            ORDER BY aa.accepted_at DESC
            '''
        )
        deposit_ready_apps = cursor.fetchall()

        cursor.execute(
            '''
            SELECT
                a.*,
                p.first_name,
                p.last_name,
                p.email,
                pr.program_code,
                pr.program_name,
                d.decision_code,
                aa.accepted_at,
                aa.deposit_received_at,
                aa.matriculated_at
            FROM applications a
            JOIN persons p
                ON p.person_id = a.person_id
            JOIN programs pr
                ON pr.program_id = a.program_id
            JOIN application_decisions d
                ON d.app_id = a.app_id
            JOIN application_acceptances aa
                ON aa.app_id = a.app_id
            WHERE d.decision_code IN ('ADMIT', 'ADMIT_WITH_AID')
              AND a.workflow_status_code = 'OFFER_ACCEPTED'
              AND aa.accepted_at IS NOT NULL
              AND aa.deposit_received_at IS NOT NULL
              AND aa.matriculated_at IS NULL
            ORDER BY aa.deposit_received_at DESC
            '''
        )
        matriculation_ready_apps = cursor.fetchall()

        return render_template(
            "grad_secretary/gs_application_status.html",
            transcript_pending_apps=transcript_pending_apps,
            ready_apps=ready_apps,
            under_review_apps=under_review_apps,
            decision_ready_apps=decision_ready_apps,
            deposit_ready_apps=deposit_ready_apps,
            matriculation_ready_apps=matriculation_ready_apps,
        )

    finally:
        conn.close()

@apps_bp.route('/admissions/transcript/<transcript_id>/receive', methods=['POST'])
@login_required
@role_required('grad_secretary', 'registrar', "system_admin")
def mark_transcript_received(transcript_id):
    """Mark a transcript as received and refresh the related application's material-completeness status."""
    current_app.logger.info("Grad secretary transcript receive endpoint accessed for transcript %s.", transcript_id)
    conn = get_db_connection()
    cursor = conn.cursor()

    try:
        cursor.execute(
            '''
            SELECT
                t.transcript_id,
                t.app_id,
                t.status_code
            FROM transcripts t
            WHERE t.transcript_id = %s
            ''',
            (transcript_id,),
        )
        transcript = cursor.fetchone()

        if not transcript:
            flash(_('Transcript record not found.'), 'error')
            return redirect(url_for('grad_secretery.apps.gs_application_status'))

        if transcript['status_code'] == 'RECEIVED':
            flash(_('Transcript has already been marked as received.'), 'info')
            return redirect(url_for('grad_secretery.apps.gs_application_status'))

        cursor.execute(
            '''
            UPDATE transcripts
            SET status_code = 'RECEIVED',
                received_at = NOW()
            WHERE transcript_id = %s
            ''',
            (transcript_id,),
        )

        is_complete = update_application_completeness(cursor, transcript['app_id'])

        conn.commit()

        if is_complete:
            flash(_('Transcript marked as received. All required materials are complete, so the application is ready for review.'),'success')
        else:
            flash(_('Transcript marked as received successfully.'), 'success')

        return redirect(url_for('grad_secretery.apps.gs_application_status'))

    except Exception:
        conn.rollback()
        flash(_('Transcript could not be marked as received. Please try again.'), 'error')
        return redirect(url_for('grad_secretery.apps.gs_application_status'))

    finally:
        conn.close()

@apps_bp.route('/admissions/applications/<app_id>/deposit', methods=['POST'])
@login_required
@role_required('grad_secretary', 'registrar', "system_admin")
def record_deposit(app_id):
    """Record an admitted applicant's enrollment deposit and advance the application to the offer-accepted stage."""
    current_app.logger.info("Grad secretary deposit record endpoint accessed for app %s.", app_id)
    conn = get_db_connection()
    cursor = conn.cursor()

    try:
        cursor.execute(
            '''
            SELECT
                a.app_id,
                a.workflow_status_code,
                a.person_id,
                d.decision_code,
                aa.accepted_at,
                aa.deposit_received_at,
                aa.matriculated_at
            FROM applications a
            JOIN application_decisions d
                ON d.app_id = a.app_id
            LEFT JOIN application_acceptances aa
                ON aa.app_id = a.app_id
            WHERE a.app_id = %s
            ''',
            (app_id,),
        )
        application = cursor.fetchone()

        if not application:
            flash(_('Application not found.'), 'error')
            return redirect(url_for('grad_secretery.apps.gs_application_status'))

        if application['decision_code'] not in ('ADMIT', 'ADMIT_WITH_AID'):
            flash(_('Deposit can only be recorded for admitted applications.'), 'error')
            return redirect(url_for('grad_secretery.apps.gs_application_status'))

        if not application['accepted_at']:
            flash(_('Deposit cannot be recorded until the applicant accepts the offer.'), 'error')
            return redirect(url_for('grad_secretery.apps.gs_application_status'))

        if application['matriculated_at']:
            flash(_('This applicant has already been matriculated.'), 'info')
            return redirect(url_for('grad_secretery.apps.gs_application_status'))

        if application['deposit_received_at']:
            flash(_('Deposit has already been marked as received.'), 'info')
            return redirect(url_for('grad_secretery.apps.gs_application_status'))

        cursor.execute(
            '''
            UPDATE application_acceptances
            SET deposit_received_at = NOW()
            WHERE app_id = %s
              AND accepted_at IS NOT NULL
              AND deposit_received_at IS NULL
            ''',
            (app_id,),
        )

        conn.commit()
        flash(_('Deposit marked as received successfully.'), 'success')
        return redirect(url_for('grad_secretery.apps.gs_application_status'))

    except Exception:
        conn.rollback()
        flash(_('Deposit could not be recorded. Please try again.'), 'error')
        return redirect(url_for('grad_secretery.apps.gs_application_status'))

    finally:
        conn.close()

    #After deposit is recieved, redirect to matriculation page. Converts applicant to a student. APPS is done.
@apps_bp.route('/admissions/applications/<app_id>/matriculate', methods=['POST'])
@login_required
@role_required('grad_secretary', 'registrar', "system_admin")
def matriculate_applicant(app_id):
    """Matriculate an admitted applicant after deposit receipt and create the corresponding student record."""
    current_app.logger.info("Grad secretary matriculate endpoint accessed for app %s.", app_id)
    conn = get_db_connection()
    cursor = conn.cursor()
    matriculated_by_user_id = get_current_user_id()

    try:
        cursor.execute(
            '''
            SELECT
                a.app_id,
                a.person_id,
                a.program_id,
                a.workflow_status_code,
                d.decision_code,
                aa.accepted_at,
                aa.deposit_received_at,
                aa.matriculated_at,
                s.student_id AS existing_student_id,
                s.admit_app_id AS existing_student_admit_app_id
            FROM applications a
            LEFT JOIN application_decisions d
                ON d.app_id = a.app_id
            LEFT JOIN application_acceptances aa
                ON aa.app_id = a.app_id
            LEFT JOIN students s
                ON s.person_id = a.person_id
            WHERE a.app_id = %s
            ''',
            (app_id,),
        )
        application = cursor.fetchone()

        if not application:
            flash(_('Application not found.'), 'error')
            return redirect(url_for('grad_secretery.apps.gs_application_status'))

        if application['decision_code'] not in ('ADMIT', 'ADMIT_WITH_AID'):
            flash(_('Only admitted applicants can be matriculated.'), 'error')
            return redirect(url_for('grad_secretery.apps.gs_application_status'))

        if not application['accepted_at']:
            flash(_('Applicant must accept the offer before matriculation.'), 'error')
            return redirect(url_for('grad_secretery.apps.gs_application_status'))

        if not application['deposit_received_at']:
            flash(_('Deposit must be received before matriculation.'), 'error')
            return redirect(url_for('grad_secretery.apps.gs_application_status'))

        if application['matriculated_at']:
            flash(_('This applicant has already been matriculated.'), 'info')
            return redirect(url_for('grad_secretery.apps.gs_application_status'))

        if application['existing_student_id'] and application['existing_student_admit_app_id'] != app_id:
            flash(_('This person already has a student record.'), 'error')
            return redirect(url_for('grad_secretery.apps.gs_application_status'))

        if not application['existing_student_id']:
            cursor.execute(
                '''
                INSERT INTO students (
                    person_id,
                    program_id,
                    admit_app_id,
                    current_status,
                    matriculated_at
                )
                VALUES (%s, %s, %s, 'ACTIVE', NOW())
                ''',
                (
                    application['person_id'],
                    application['program_id'],
                    app_id,
                ),
            )

        cursor.execute(
            '''
            INSERT IGNORE INTO user_roles (user_id, role_id)
            SELECT p.user_id, r.role_id
            FROM persons p
            JOIN roles r
                ON r.role_name = 'STUDENT'
            WHERE p.person_id = %s
            ''',
            (application['person_id'],),
        )

        cursor.execute(
            '''
            UPDATE application_acceptances
            SET matriculated_by_user_id = %s,
                matriculated_at = NOW()
            WHERE app_id = %s
              AND accepted_at IS NOT NULL
              AND deposit_received_at IS NOT NULL
              AND matriculated_at IS NULL
            ''',
            (matriculated_by_user_id, app_id),
        )

        cursor.execute(
            '''
            UPDATE applications
            SET workflow_status_code = 'MATRICULATED'
            WHERE app_id = %s
            ''',
            (app_id,),
        )

        cursor.execute(
            '''
            DELETE ur
            FROM user_roles ur
            JOIN roles r
                ON r.role_id = ur.role_id
            JOIN persons p
                ON p.user_id = ur.user_id
            WHERE p.person_id = %s
              AND r.role_name = 'APPLICANT'
            ''',
            (application['person_id'],),
        )

        conn.commit()
        flash(_('Applicant matriculated successfully.'), 'success')
        return redirect(url_for('grad_secretery.apps.gs_application_status'))

    except Exception:
        conn.rollback()
        flash(_('Applicant could not be matriculated. Please try again.'), 'error')
        return redirect(url_for('grad_secretery.apps.gs_application_status'))

    finally:
        conn.close()

@apps_bp.route("/applicants-report", methods=["GET"])
@login_required
@role_required("grad_secretary", "registrar", "system_admin")
def gs_applicants_report():
    """Display a filterable report of graduate applicants by semester, year, or degree program."""
    semester = request.args.get("semester", "").strip()
    year = request.args.get("year", "").strip()
    program_id = request.args.get("program_id", "").strip()

    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT program_id, program_code, degree_level FROM programs ORDER BY program_code")
        programs = cursor.fetchall()

        cursor.execute("SELECT DISTINCT app_year FROM applications WHERE app_year IS NOT NULL ORDER BY app_year DESC")
        years = [r["app_year"] for r in cursor.fetchall()]

        where = ["a.workflow_status_code != 'DRAFT'"]
        params = []
        if semester:
            where.append("a.semester = %s")
            params.append(semester)
        if year:
            where.append("a.app_year = %s")
            params.append(int(year))
        if program_id:
            where.append("a.program_id = %s")
            params.append(int(program_id))

        cursor.execute(f"""
            SELECT a.app_id, p.first_name, p.last_name, p.email,
                   pr.program_code, pr.degree_level,
                   a.semester, a.app_year, a.workflow_status_code, a.submitted_at
            FROM applications a
            JOIN persons p ON p.person_id = a.person_id
            JOIN programs pr ON pr.program_id = a.program_id
            WHERE {' AND '.join(where)}
            ORDER BY p.last_name, p.first_name
        """, tuple(params))
        applicants = cursor.fetchall()

        current_app.logger.info("GS applicants report accessed: semester=%s year=%s program_id=%s", semester, year, program_id)
        return render_template("grad_secretary/gs_applicants_report.html",
            applicants=applicants, programs=programs, years=years,
            sel_semester=semester, sel_year=year, sel_program_id=program_id)
    except pymysql.Error as e:
        flash(_("Error loading applicants report."), "error")
        current_app.logger.error("DB error in gs_applicants_report: %s", e)
        return render_template("grad_secretary/gs_applicants_report.html",
            applicants=[], programs=[], years=[],
            sel_semester="", sel_year="", sel_program_id="")
    finally:
        conn.close()

@apps_bp.route("/admitted-report", methods=["GET"])
@login_required
@role_required("grad_secretary", "registrar", "system_admin")
def gs_admitted_report():
    """Display a filterable report of admitted students by semester, year, or degree program."""
    semester = request.args.get("semester", "").strip()
    year = request.args.get("year", "").strip()
    program_id = request.args.get("program_id", "").strip()

    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT program_id, program_code, degree_level FROM programs ORDER BY program_code")
        programs = cursor.fetchall()

        cursor.execute("SELECT DISTINCT app_year FROM applications WHERE app_year IS NOT NULL ORDER BY app_year DESC")
        years = [r["app_year"] for r in cursor.fetchall()]

        where = ["d.decision_code IN ('ADMIT', 'ADMIT_WITH_AID')"]
        params = []
        if semester:
            where.append("a.semester = %s")
            params.append(semester)
        if year:
            where.append("a.app_year = %s")
            params.append(int(year))
        if program_id:
            where.append("a.program_id = %s")
            params.append(int(program_id))

        cursor.execute(f"""
            SELECT a.app_id, p.first_name, p.last_name, p.email,
                   pr.program_code, pr.degree_level,
                   a.semester, a.app_year, d.decision_code,
                   aa.accepted_at, aa.deposit_received_at, aa.matriculated_at
            FROM applications a
            JOIN persons p ON p.person_id = a.person_id
            JOIN programs pr ON pr.program_id = a.program_id
            JOIN application_decisions d ON d.app_id = a.app_id
            LEFT JOIN application_acceptances aa ON aa.app_id = a.app_id
            WHERE {' AND '.join(where)}
            ORDER BY p.last_name, p.first_name
        """, tuple(params))
        admitted = cursor.fetchall()

        current_app.logger.info("GS admitted report accessed: semester=%s year=%s program_id=%s", semester, year, program_id)
        return render_template("grad_secretary/gs_admitted_report.html",
            admitted=admitted, programs=programs, years=years,
            sel_semester=semester, sel_year=year, sel_program_id=program_id)
    except pymysql.Error as e:
        flash(_("Error loading admitted students report."), "error")
        current_app.logger.error("DB error in gs_admitted_report: %s", e)
        return render_template("grad_secretary/gs_admitted_report.html",
            admitted=[], programs=[], years=[],
            sel_semester="", sel_year="", sel_program_id="")
    finally:
        conn.close()

@apps_bp.route('/admissions/statistics', methods=['GET'])
@login_required
@role_required('grad_secretary', 'registrar', 'system_admin')
def gs_admissions_statistics():
    """Display aggregate admissions statistics filterable by semester, year, and program."""
    sel_semester = request.args.get('semester', '').strip()
    sel_year = request.args.get('year', '').strip()
    sel_program_id = request.args.get('program_id', '').strip()

    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            "SELECT program_id, program_code, degree_level FROM programs ORDER BY program_code"
        )
        programs = cursor.fetchall()

        cursor.execute(
            "SELECT DISTINCT app_year FROM applications WHERE app_year IS NOT NULL ORDER BY app_year DESC"
        )
        years = [r["app_year"] for r in cursor.fetchall()]

        where = ["a.workflow_status_code != 'DRAFT'"]
        params = []
        if sel_semester:
            where.append("a.semester = %s")
            params.append(sel_semester)
        if sel_year:
            where.append("a.app_year = %s")
            params.append(int(sel_year))
        if sel_program_id:
            where.append("a.program_id = %s")
            params.append(int(sel_program_id))

        where_clause = " AND ".join(where)

        cursor.execute(
            f"SELECT COUNT(*) AS cnt FROM applications a WHERE {where_clause}",
            tuple(params)
        )
        total_applicants = cursor.fetchone()["cnt"]

        cursor.execute(
            f"""SELECT COUNT(*) AS cnt
                FROM applications a
                JOIN application_decisions d ON d.app_id = a.app_id
                WHERE {where_clause}
                  AND d.decision_code IN ('ADMIT', 'ADMIT_WITH_AID')""",
            tuple(params)
        )
        total_admitted = cursor.fetchone()["cnt"]

        cursor.execute(
            f"""SELECT COUNT(*) AS cnt
                FROM applications a
                JOIN application_decisions d ON d.app_id = a.app_id
                WHERE {where_clause}
                  AND d.decision_code = 'REJECT'""",
            tuple(params)
        )
        total_rejected = cursor.fetchone()["cnt"]

        cursor.execute(
            f"""SELECT AVG(g.total) AS avg_gre
                FROM applications a
                JOIN application_decisions d ON d.app_id = a.app_id
                JOIN gre_scores g ON g.app_id = a.app_id
                WHERE {where_clause}
                  AND d.decision_code IN ('ADMIT', 'ADMIT_WITH_AID')""",
            tuple(params)
        )
        avg_gre_result = cursor.fetchone()["avg_gre"]
        avg_gre_admitted = round(float(avg_gre_result), 1) if avg_gre_result else None

        cursor.execute(
            f"""SELECT COUNT(*) AS cnt
                FROM applications a
                JOIN application_decisions d ON d.app_id = a.app_id
                JOIN application_acceptances aa ON aa.app_id = a.app_id
                WHERE {where_clause}
                  AND d.decision_code IN ('ADMIT', 'ADMIT_WITH_AID')
                  AND aa.accepted_at IS NOT NULL""",
            tuple(params)
        )
        total_accepted = cursor.fetchone()["cnt"]

        cursor.execute(
            f"""SELECT COUNT(*) AS cnt
                FROM applications a
                WHERE {where_clause}
                  AND a.workflow_status_code = 'MATRICULATED'""",
            tuple(params)
        )
        total_matriculated = cursor.fetchone()["cnt"]

        current_app.logger.info(
            "GS admissions statistics accessed: semester=%s year=%s program_id=%s",
            sel_semester, sel_year, sel_program_id
        )
        return render_template(
            "grad_secretary/gs_statistics.html",
            programs=programs, years=years,
            sel_semester=sel_semester, sel_year=sel_year, sel_program_id=sel_program_id,
            total_applicants=total_applicants,
            total_admitted=total_admitted,
            total_rejected=total_rejected,
            avg_gre_admitted=avg_gre_admitted,
            total_accepted=total_accepted,
            total_matriculated=total_matriculated,
        )
    except pymysql.Error as e:
        flash(_("Error loading admissions statistics."), "error")
        current_app.logger.error("DB error in gs_admissions_statistics: %s", e)
        return render_template(
            "grad_secretary/gs_statistics.html",
            programs=[], years=[],
            sel_semester="", sel_year="", sel_program_id="",
            total_applicants=0, total_admitted=0, total_rejected=0,
            avg_gre_admitted=None, total_accepted=0, total_matriculated=0,
        )
    finally:
        conn.close()
