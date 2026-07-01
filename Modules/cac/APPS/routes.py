import uuid6

from flask import current_app, flash, redirect, render_template, request, url_for
from flask_babel import _

from utils.decorators import login_required, role_required
from utils.functions import get_current_user_id, get_db_connection, get_user_roles
from . import apps_bp
import re
from datetime import date


def generate_prefixed_id(prefix):
    """Generate a UUIDv7-based identifier with a semantic prefix."""
    return f"{prefix}-{uuid6.uuid7()}"

def parse_gre_score(value, low, high):
    """Return int if value is a valid integer in [low, high], else None."""
    try:
        v = int(value)
        return v if low <= v <= high else None
    except (TypeError, ValueError):
        return None

def update_application_completeness(cursor, app_id):
    """Recalculate whether an application has all required materials and update workflow status."""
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

    next_status = 'READY_FOR_REVIEW' if materials_complete else 'MATERIALS_PENDING'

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

@apps_bp.route("/", methods=["GET"])
@login_required
@role_required("chair_of_admissions","system_admin")
def cac_home():
    """Render the admissions committee home page."""
    current_app.logger.info("CAC admissions home endpoint accessed.")
    return render_template("cac/cac.html")

@apps_bp.route('/admissions/review-dashboard', methods=['GET'])
@login_required
@role_required('grad_secretary', 'registrar', 'chair_of_admissions', 'system_admin')
def admissions_review_dashboard():
    """Display applications in the review pipeline and show reviewer assignment options for authorized staff."""
    current_app.logger.info("CAC admissions review dashboard endpoint accessed.")
    conn = get_db_connection()
    cursor = conn.cursor()
    user_id = get_current_user_id()
    roles = get_user_roles(user_id)

    try:
        cursor.execute(
            '''
            SELECT
                a.app_id,
                a.workflow_status_code,
                a.semester,
                a.app_year,
                a.created_at,
                a.submitted_at,
                a.review_ready_at,
                a.decision_at,
                applicant.first_name,
                applicant.last_name,
                applicant.email,
                p.program_code,
                p.program_name,
                d.decision_code,
                d.decision_at AS final_decision_at,
                COUNT(r.review_id) AS assigned_review_count,
                SUM(CASE WHEN r.submitted_at IS NOT NULL THEN 1 ELSE 0 END) AS completed_review_count
            FROM applications a
            JOIN persons applicant
                ON applicant.person_id = a.person_id
            JOIN programs p
                ON p.program_id = a.program_id
            LEFT JOIN reviews r
                ON r.app_id = a.app_id
            LEFT JOIN application_decisions d
                ON d.app_id = a.app_id
            WHERE a.workflow_status_code IN (
                'READY_FOR_REVIEW',
                'UNDER_REVIEW',
                'DECISION_ACCEPTED',
                'DECISION_REJECTED',
                'OFFER_ACCEPTED',
                'MATRICULATED'
            )
            GROUP BY
                a.app_id,
                a.workflow_status_code,
                a.semester,
                a.app_year,
                a.created_at,
                a.submitted_at,
                a.review_ready_at,
                a.decision_at,
                applicant.first_name,
                applicant.last_name,
                applicant.email,
                p.program_code,
                p.program_name,
                d.decision_code,
                d.decision_at
            ORDER BY a.created_at DESC
            '''
        )
        applications = cursor.fetchall()

        reviewers = []

        if 'CAC' in roles or 'ADMIN' in roles:
            cursor.execute(
                '''
                SELECT DISTINCT
                    f.faculty_id,
                    person.first_name,
                    person.last_name,
                    person.email,
                    d.department_code,
                    d.department_name
                FROM faculty f
                JOIN persons person
                    ON person.person_id = f.person_id
                JOIN users u
                    ON u.user_id = person.user_id
                JOIN departments d
                    ON d.department_id = f.department_id
                JOIN user_roles ur
                    ON ur.user_id = person.user_id
                JOIN roles r
                    ON r.role_id = ur.role_id
                WHERE r.role_name IN ('REVIEWER', 'CAC')
                  AND u.is_active = TRUE
                ORDER BY person.last_name, person.first_name
                '''
            )
            reviewers = cursor.fetchall()

        if 'ADMIN' in roles:
            role = 'ADMIN'
        elif 'CAC' in roles:
            role = 'CAC'
        elif 'REGISTRAR' in roles:
            role = 'REGISTRAR'
        else:
            role = 'GS'

        return render_template(
            'cac/admissions_review_dashboard.html',
            applications=applications,
            reviewers=reviewers,
            role=role,
        )

    finally:
        conn.close()

@apps_bp.route('/admissions/reviewers/assign', methods=['POST'])
@login_required
@role_required('chair_of_admissions', "system_admin")
def assign_reviewers():
    """Assign selected reviewers to a an application in ready for review status and move it into under review status."""
    current_app.logger.info("CAC assign reviewers endpoint accessed.")
    conn = get_db_connection()
    cursor = conn.cursor()

    try:
        application_id = request.form.get('application_id', '').strip()
        reviewer_ids = request.form.getlist('reviewer_id')

        if not application_id or not reviewer_ids:
            flash(_('You must choose at least one reviewer.'), 'error')
            return redirect(url_for('cac.apps.admissions_review_dashboard'))

        cursor.execute(
            '''
            SELECT
                app_id,
                workflow_status_code
            FROM applications
            WHERE app_id = %s
            ''',
            (application_id,),
        )
        application = cursor.fetchone()

        if not application:
            flash(_('Application not found.'), 'error')
            return redirect(url_for('cac.apps.admissions_review_dashboard'))

        if application['workflow_status_code'] != 'READY_FOR_REVIEW':
            flash(_('Reviewers can only be assigned to applications that are ready for review.'), 'error')
            return redirect(url_for('cac.apps.admissions_review_dashboard'))

        cursor.execute(
            '''
            SELECT review_id
            FROM reviews
            WHERE app_id = %s
            LIMIT 1
            ''',
            (application_id,),
        )
        existing_reviews = cursor.fetchone()

        if existing_reviews:
            flash(_('Reviewers have already been assigned for this application.'), 'error')
            return redirect(url_for('cac.apps.admissions_review_dashboard'))

        valid_reviewers = []

        for reviewer_id in reviewer_ids:
            try:
                reviewer_id = int(reviewer_id)
            except ValueError:
                flash(_('One of the selected reviewers is invalid.'), 'error')
                return redirect(url_for('cac.apps.admissions_review_dashboard'))

            cursor.execute(
                '''
                SELECT DISTINCT
                    f.faculty_id,
                    person.first_name,
                    person.last_name
                FROM faculty f
                JOIN persons person
                    ON person.person_id = f.person_id
                JOIN users u
                    ON u.user_id = person.user_id
                JOIN user_roles ur
                    ON ur.user_id = person.user_id
                JOIN roles r
                    ON r.role_id = ur.role_id
                WHERE f.faculty_id = %s
                  AND u.is_active = TRUE
                  AND r.role_name IN ('REVIEWER', 'CAC')
                ''',
                (reviewer_id,),
            )
            reviewer = cursor.fetchone()

            if not reviewer:
                flash(_('One of the selected reviewers is invalid.'), 'error')
                return redirect(url_for('cac.apps.admissions_review_dashboard'))

            valid_reviewers.append(reviewer_id)

        for reviewer_id in valid_reviewers:
            cursor.execute(
                '''
                INSERT INTO reviews (
                    review_id,
                    app_id,
                    reviewer_id
                )
                VALUES (%s, %s, %s)
                ''',
                (
                    generate_prefixed_id('REV'),
                    application_id,
                    reviewer_id,
                ),
            )

        cursor.execute(
            '''
            UPDATE applications
            SET workflow_status_code = 'UNDER_REVIEW'
            WHERE app_id = %s
            ''',
            (application_id,),
        )

        conn.commit()
        flash(_('Reviewers assigned successfully.'), 'success')
        return redirect(url_for('cac.apps.admissions_review_dashboard'))

    except Exception:
        conn.rollback()
        flash(_('Reviewers could not be assigned. Please try again.'), 'error')
        return redirect(url_for('cac.apps.admissions_review_dashboard'))

    finally:
        conn.close()

@apps_bp.route('/admissions/applications/<app_id>', methods=['GET'])
@login_required
@role_required('grad_secretary', 'registrar', 'chair_of_admissions', 'reviewer', "system_admin")
def view_application(app_id):
    """Display the full admissions record, materials, references, and reviews for a single application."""
    current_app.logger.info("CAC view application endpoint accessed for app %s.", app_id)
    conn = get_db_connection()
    cursor = conn.cursor()

    try:
        cursor.execute(
            '''
            SELECT
                a.*,
                person.first_name,
                person.middle_name,
                person.last_name,
                person.email,
                person.phone,
                person.date_of_birth,
                addr.line_one,
                addr.line_two,
                addr.city,
                addr.state_region,
                addr.postal_code,
                addr.country_code,
                p.program_code,
                p.program_name,
                d.decision_code,
                d.decision_at AS final_decision_at,
                d.internal_note
            FROM applications a
            JOIN persons person
                ON person.person_id = a.person_id
            JOIN programs p
                ON p.program_id = a.program_id
            LEFT JOIN addresses addr
                ON addr.person_id = person.person_id
               AND addr.is_primary = TRUE
            LEFT JOIN application_decisions d
                ON d.app_id = a.app_id
            WHERE a.app_id = %s
            ''',
            (app_id,),
        )
        application = cursor.fetchone()

        if not application:
            flash(_('Application not found.'), 'error')
            return redirect(url_for('cac.apps.admissions_review_dashboard'))

        cursor.execute(
            '''
            SELECT *
            FROM gre_scores
            WHERE app_id = %s
            ''',
            (app_id,),
        )
        gre = cursor.fetchone()

        cursor.execute(
            '''
            SELECT
                app_id,
                total_score,
                exam_date
            FROM application_toefl_scores
            WHERE app_id = %s
            ''',
            (app_id,),
        )
        toefl = cursor.fetchone()

        cursor.execute(
            '''
            SELECT *
            FROM previous_degrees
            WHERE app_id = %s
            ORDER BY degree_order
            ''',
            (app_id,),
        )
        previous_degrees = cursor.fetchall()

        cursor.execute(
            '''
            SELECT
                t.*,
                pd.degree_order,
                pd.degree_type,
                pd.university_name
            FROM transcripts t
            LEFT JOIN previous_degrees pd
                ON pd.degree_id = t.degree_id
            WHERE t.app_id = %s
            ORDER BY pd.degree_order, t.transcript_id
            ''',
            (app_id,),
        )
        transcripts = cursor.fetchall()

        cursor.execute(
            '''
            SELECT *
            FROM work_experiences
            WHERE app_id = %s
            ORDER BY sort_order
            ''',
            (app_id,),
        )
        work_experience = cursor.fetchall()

        cursor.execute(
            '''
            SELECT *
            FROM application_references
            WHERE app_id = %s
            ORDER BY slot_no
            ''',
            (app_id,),
        )
        references = cursor.fetchall()

        cursor.execute(
            '''
            SELECT
                r.*,
                reviewer_person.first_name AS reviewer_first_name,
                reviewer_person.last_name AS reviewer_last_name,
                advisor_person.first_name AS advisor_first_name,
                advisor_person.last_name AS advisor_last_name
            FROM reviews r
            JOIN faculty reviewer
                ON reviewer.faculty_id = r.reviewer_id
            JOIN persons reviewer_person
                ON reviewer_person.person_id = reviewer.person_id
            LEFT JOIN faculty advisor
                ON advisor.faculty_id = r.recommended_advisor_id
            LEFT JOIN persons advisor_person
                ON advisor_person.person_id = advisor.person_id
            WHERE r.app_id = %s
            ORDER BY r.assigned_at
            ''',
            (app_id,),
        )
        reviews = cursor.fetchall()

        return render_template(
            'cac/view_application.html',
            application=application,
            gre=gre,
            toefl=toefl,
            previous_degrees=previous_degrees,
            transcripts=transcripts,
            work_experience=work_experience,
            references=references,
            reviews=reviews,
        )

    finally:
        conn.close()

@apps_bp.route('/admissions/applications/<app_id>/edit', methods=['GET', 'POST'])
@login_required
@role_required('grad_secretary', 'chair_of_admissions', "system_admin")
def edit_application(app_id):
    """Render and process staff edits to applicant, application, score, degree, and recommender details."""
    current_app.logger.info("CAC edit application endpoint accessed for app %s with method %s.", app_id, request.method)
    conn = get_db_connection()
    cursor = conn.cursor()

    def load_edit_abilities():
        """Load the application and related records needed to populate the edit form."""
        cursor.execute(
            '''
            SELECT
                a.*,
                person.first_name,
                person.middle_name,
                person.last_name,
                person.email,
                person.phone,
                person.date_of_birth,
                addr.address_id,
                addr.line_one,
                addr.line_two,
                addr.city,
                addr.state_region,
                addr.postal_code,
                addr.country_code
            FROM applications a
            JOIN persons person
                ON person.person_id = a.person_id
            LEFT JOIN addresses addr
                ON addr.person_id = person.person_id
               AND addr.is_primary = TRUE
            WHERE a.app_id = %s
            ''',
            (app_id,),
        )
        application = cursor.fetchone()

        if not application:
            return None

        cursor.execute(
            '''
            SELECT *
            FROM gre_scores
            WHERE app_id = %s
            ''',
            (app_id,),
        )
        gre = cursor.fetchone()

        cursor.execute(
            '''
            SELECT *
            FROM application_toefl_scores
            WHERE app_id = %s
            ''',
            (app_id,),
        )
        toefl = cursor.fetchone()

        cursor.execute(
            '''
            SELECT *
            FROM previous_degrees
            WHERE app_id = %s
            ORDER BY degree_order
            ''',
            (app_id,),
        )
        previous_degrees = cursor.fetchall()

        cursor.execute(
            '''
            SELECT *
            FROM work_experiences
            WHERE app_id = %s
            ORDER BY sort_order
            ''',
            (app_id,),
        )
        work_experience = cursor.fetchall()

        cursor.execute(
            '''
            SELECT *
            FROM application_references
            WHERE app_id = %s
            ORDER BY slot_no
            ''',
            (app_id,),
        )
        references = cursor.fetchall()

        cursor.execute('SELECT * FROM departments ORDER BY department_code')
        departments = cursor.fetchall()

        cursor.execute(
            '''
            SELECT
                program_id,
                department_id,
                program_code,
                program_name
            FROM programs
            ORDER BY program_code
            '''
        )
        programs = cursor.fetchall()

        return {
            'application': application,
            'gre': gre,
            'toefl': toefl,
            'previous_degrees': previous_degrees,
            'work_experience': work_experience,
            'references': references,
            'departments': departments,
            'programs': programs,
        }

    try:
        context = load_edit_abilities()

        if not context:
            flash(_('Application not found.'), 'error')
            return redirect(url_for('cac.apps.admissions_review_dashboard'))

        if request.method == 'GET':
            return render_template('cac/edit_application.html', **context)

        try:
            application = context['application']

            editable_statuses = {'SUBMITTED', 'MATERIALS_PENDING', 'READY_FOR_REVIEW',
                'UNDER_REVIEW', 'DECISION_ACCEPTED', 'DECISION_REJECTED','OFFER_ACCEPTED'}
            if application['workflow_status_code'] not in editable_statuses:
                flash(
                    _('This application can no longer be edited after matriculation.'),
                    'error',
                )
                return redirect(url_for('cac.apps.view_application', app_id=app_id))

            first_name = request.form.get('first_name', '').strip()
            middle_name = request.form.get('middle_name', '').strip() or None
            last_name = request.form.get('last_name', '').strip()
            email = request.form.get('email', '').strip()
            phone = request.form.get('phone', '').strip() or None
            date_of_birth = request.form.get('date_of_birth', '').strip() or None

            line_one = request.form.get('line_one', '').strip()
            line_two = request.form.get('line_two', '').strip() or None
            city = request.form.get('city', '').strip()
            state_region = request.form.get('state_region', '').strip() or None
            postal_code = request.form.get('postal_code', '').strip()
            country_code = request.form.get('country_code', '').strip() or 'US'

            program_id = request.form.get('program_id', '').strip()
            semester = request.form.get('semester', '').strip()
            app_year = request.form.get('app_year', '').strip()
            areas_of_interest = request.form.get('areas_of_interest', '').strip() or None
            experience_summary = request.form.get('experience_summary', '').strip() or None

            if not all([first_name, last_name, email]):
                flash(_('First name, last name, and email are required.'), 'error')
                context = load_edit_abilities()
                return render_template('cac/edit_application.html', **context)

            if not all([line_one, city, postal_code]):
                flash(_('Address line 1, city, and postal code are required.'), 'error')
                context = load_edit_abilities()
                return render_template('cac/edit_application.html', **context)

            if not all([program_id, semester, app_year]):
                flash(_('Program, semester, and application year are required.'), 'error')
                context = load_edit_abilities()
                return render_template('cac/edit_application.html', **context)

            if semester not in ('Spring', 'Fall'):
                flash(_('Semester must be Spring or Fall.'), 'error')
                context = load_edit_abilities()
                return render_template('cac/edit_application.html', **context)

            try:
                program_id = int(program_id)
                app_year = int(app_year)
            except ValueError:
                flash(_('Program and application year must be valid numbers.'), 'error')
                context = load_edit_abilities()
                return render_template('cac/edit_application.html', **context)

            if date_of_birth:
                try:
                    date.fromisoformat(date_of_birth)
                except ValueError:
                    flash(_('Date of birth is invalid.'), 'error')
                    context = load_edit_abilities()
                    return render_template('cac/edit_application.html', **context)

            cursor.execute(
                '''
                SELECT program_id, program_code
                FROM programs
                WHERE program_id = %s
                ''',
                (program_id,),
            )
            program = cursor.fetchone()

            if not program:
                flash(_('Selected program does not exist.'), 'error')
                context = load_edit_abilities()
                return render_template('cac/edit_application.html', **context)

            cursor.execute(
                '''
                SELECT person_id
                FROM persons
                WHERE email = %s
                  AND person_id <> %s
                ''',
                (email, application['person_id']),
            )
            email_owner = cursor.fetchone()

            if email_owner:
                flash(_('This email is already used by another person.'), 'error')
                context = load_edit_abilities()
                return render_template('cac/edit_application.html', **context)

            cursor.execute(
                '''
                SELECT app_id
                FROM applications
                WHERE person_id = %s
                  AND program_id = %s
                  AND semester = %s
                  AND app_year = %s
                  AND app_id <> %s
                ''',
                (
                    application['person_id'],
                    program_id,
                    semester,
                    app_year,
                    app_id,
                ),
            )
            duplicate_application = cursor.fetchone()

            if duplicate_application:
                flash(_('This applicant already has another application for that program and term.'), 'error')
                context = load_edit_abilities()
                return render_template('cac/edit_application.html', **context)

            verbal = parse_gre_score(request.form.get('verbal', ''), 130, 170)
            quantitative = parse_gre_score(request.form.get('quantitative', ''), 130, 170)
            subject_score = parse_gre_score(request.form.get('subject_score', ''), 200, 990)
            subject_name = request.form.get('subject_name', '').strip() or None
            gre_exam_date = request.form.get('gre_exam_date', '').strip() or None

            if (subject_name and subject_score is None) or (subject_score is not None and not subject_name):
                flash(_('GRE subject test name and score must either both be provided or both be left blank.'), 'error')
                context = load_edit_abilities()
                return render_template('cac/edit_application.html', **context)

            if gre_exam_date:
                try:
                    gre_exam_date_obj = date.fromisoformat(gre_exam_date)
                except ValueError:
                    flash(_('GRE exam date is invalid.'), 'error')
                    context = load_edit_abilities()
                    return render_template('cac/edit_application.html', **context)

                if gre_exam_date_obj > date.today():
                    flash(_('GRE exam date cannot be in the future.'), 'error')
                    context = load_edit_abilities()
                    return render_template('cac/edit_application.html', **context)

            if program['program_code'].upper() == 'PHD' and not (verbal and quantitative):
                flash(_('GRE Verbal and Quantitative scores are required for PhD applicants.'), 'error')
                context = load_edit_abilities()
                return render_template('cac/edit_application.html', **context)

            toefl_score_raw = request.form.get('toefl_score', '').strip()
            toefl_score = None

            if toefl_score_raw:
                try:
                    toefl_score = int(toefl_score_raw)
                except ValueError:
                    flash(_('TOEFL score must be a number.'), 'error')
                    context = load_edit_abilities()
                    return render_template('cac/edit_application.html', **context)

                if not 0 <= toefl_score <= 120:
                    flash(_('TOEFL score must be between 0 and 120.'), 'error')
                    context = load_edit_abilities()
                    return render_template('cac/edit_application.html', **context)

            toefl_exam_date = request.form.get('toefl_exam_date', '').strip() or None

            if toefl_exam_date:
                try:
                    toefl_exam_date_obj = date.fromisoformat(toefl_exam_date)
                except ValueError:
                    flash(_('TOEFL exam date is invalid.'), 'error')
                    context = load_edit_abilities()
                    return render_template('cac/edit_application.html', **context)

                if toefl_exam_date_obj > date.today():
                    flash(_('TOEFL exam date cannot be in the future.'), 'error')
                    context = load_edit_abilities()
                    return render_template('cac/edit_application.html', **context)

            previous_degree_rows = []
            degree_ids = request.form.getlist('degree_id[]')
            degree_types = request.form.getlist('degree_type[]')
            degree_years = request.form.getlist('degree_year[]')
            university_names = request.form.getlist('university_name[]')
            major_names = request.form.getlist('major_name[]')
            degree_gpas = request.form.getlist('degree_gpa[]')

            degree_field_lists = [
                degree_ids,
                degree_types,
                degree_years,
                university_names,
                major_names,
                degree_gpas,
            ]

            if len({len(values) for values in degree_field_lists}) != 1:
                flash(_('Previous degree rows are inconsistent.'), 'error')
                context = load_edit_abilities()
                return render_template('cac/edit_application.html', **context)

            existing_degree_ids = {row['degree_id'] for row in context['previous_degrees']}

            for slot_no, values in enumerate(
                zip(
                    degree_ids,
                    degree_types,
                    degree_years,
                    university_names,
                    major_names,
                    degree_gpas,
                ),
                start=1,
            ):
                degree_id, degree_type, degree_year, university_name, major_name, degree_gpa = values

                degree_id = degree_id.strip()
                degree_type = degree_type.strip()
                degree_year = degree_year.strip()
                university_name = university_name.strip()
                major_name = major_name.strip()
                degree_gpa = degree_gpa.strip()

                if not any([degree_type, degree_year, university_name, major_name, degree_gpa]):
                    continue

                if not degree_id:
                    flash(
                        _('Adding a new previous degree is not supported from this screen yet.'),
                        'error',
                    )
                    context = load_edit_abilities()
                    return render_template('cac/edit_application.html', **context)

                if degree_id not in existing_degree_ids:
                    flash(_('One previous degree row could not be matched to this application.'), 'error')
                    context = load_edit_abilities()
                    return render_template('cac/edit_application.html', **context)

                if not all([degree_type, degree_year, university_name, major_name]):
                    flash(
                        _('Each previous degree must include type, year, university, and major.'),
                        'error',
                    )
                    context = load_edit_abilities()
                    return render_template('cac/edit_application.html', **context)

                if degree_type not in ('BS', 'BA', 'MS'):
                    flash(_('Previous degree type must be BS, BA, or MS.'), 'error')
                    context = load_edit_abilities()
                    return render_template('cac/edit_application.html', **context)

                try:
                    degree_year = int(degree_year)
                except ValueError:
                    flash(_('Previous degree year must be a valid number.'), 'error')
                    context = load_edit_abilities()
                    return render_template('cac/edit_application.html', **context)

                try:
                    degree_gpa = float(degree_gpa) if degree_gpa else None
                except ValueError:
                    flash(_('Previous degree GPA must be a valid number.'), 'error')
                    context = load_edit_abilities()
                    return render_template('cac/edit_application.html', **context)

                if degree_gpa is not None and not 0.0 <= degree_gpa <= 4.0:
                    flash(_('Previous degree GPA must be between 0.00 and 4.00.'), 'error')
                    context = load_edit_abilities()
                    return render_template('cac/edit_application.html', **context)

                previous_degree_rows.append({
                    'degree_id': degree_id,
                    'degree_type': degree_type,
                    'degree_year': degree_year,
                    'degree_gpa': degree_gpa,
                    'university_name': university_name,
                    'major_name': major_name,
                })

            if not previous_degree_rows:
                flash(_('At least one previous degree is required.'), 'error')
                context = load_edit_abilities()
                return render_template('cac/edit_application.html', **context)

            submitted_degree_ids = {row['degree_id'] for row in previous_degree_rows}

            if existing_degree_ids - submitted_degree_ids:
                flash(
                    _('Removing an existing previous degree is not supported from this screen yet.'),
                    'error',
                )
                context = load_edit_abilities()
                return render_template('cac/edit_application.html', **context)

            reference_rows = []
            reference_ids = request.form.getlist('reference_id[]')
            ref_first_names = request.form.getlist('ref_first_name[]')
            ref_last_names = request.form.getlist('ref_last_name[]')
            ref_emails = request.form.getlist('ref_email[]')
            ref_phones = request.form.getlist('ref_phone[]')
            ref_affiliations = request.form.getlist('ref_affiliation[]')
            ref_titles = request.form.getlist('ref_title[]')

            reference_field_lists = [
                reference_ids,
                ref_first_names,
                ref_last_names,
                ref_emails,
                ref_phones,
                ref_affiliations,
                ref_titles,
            ]

            if not all(len(values) == 3 for values in reference_field_lists):
                flash(_('Exactly three recommender rows must be submitted.'), 'error')
                context = load_edit_abilities()
                return render_template('cac/edit_application.html', **context)

            existing_reference_ids = {row['reference_id'] for row in context['references']}

            for values in zip(
                reference_ids,
                ref_first_names,
                ref_last_names,
                ref_emails,
                ref_phones,
                ref_affiliations,
                ref_titles,
            ):
                (
                    reference_id,
                    ref_first_name,
                    ref_last_name,
                    ref_email,
                    ref_phone,
                    ref_affiliation,
                    ref_title,
                ) = values

                reference_id = reference_id.strip()
                ref_first_name = ref_first_name.strip()
                ref_last_name = ref_last_name.strip()
                ref_email = ref_email.strip()
                ref_phone = ref_phone.strip() or None
                ref_affiliation = ref_affiliation.strip()
                ref_title = ref_title.strip()

                if not reference_id or reference_id not in existing_reference_ids:
                    flash(_('One recommender row could not be matched to this application.'), 'error')
                    context = load_edit_abilities()
                    return render_template('cac/edit_application.html', **context)

                if not all([ref_first_name, ref_last_name, ref_email, ref_affiliation, ref_title]):
                    flash(
                        _('Each recommender row requires first name, last name, email, affiliation, and title.'),
                        'error',
                    )
                    context = load_edit_abilities()
                    return render_template('cac/edit_application.html', **context)

                reference_rows.append({
                    'reference_id': reference_id,
                    'ref_first_name': ref_first_name,
                    'ref_last_name': ref_last_name,
                    'ref_email': ref_email,
                    'ref_phone': ref_phone,
                    'ref_affiliation': ref_affiliation,
                    'ref_title': ref_title,
                })

            normalized_reference_emails = [row['ref_email'].lower() for row in reference_rows]
            if len(set(normalized_reference_emails)) != 3:
                flash(_('Each recommender email must be unique.'), 'error')
                context = load_edit_abilities()
                return render_template('cac/edit_application.html', **context)

            cursor.execute(
                '''
                UPDATE persons
                SET first_name = %s,
                    middle_name = %s,
                    last_name = %s,
                    email = %s,
                    phone = %s,
                    date_of_birth = %s
                WHERE person_id = %s
                ''',
                (
                    first_name,
                    middle_name,
                    last_name,
                    email,
                    phone,
                    date_of_birth,
                    application['person_id'],
                ),
            )

            if application['address_id']:
                cursor.execute(
                    '''
                    UPDATE addresses
                    SET line_one = %s,
                        line_two = %s,
                        city = %s,
                        state_region = %s,
                        postal_code = %s,
                        country_code = %s
                    WHERE address_id = %s
                    ''',
                    (
                        line_one,
                        line_two,
                        city,
                        state_region,
                        postal_code,
                        country_code,
                        application['address_id'],
                    ),
                )
            else:
                cursor.execute(
                    '''
                    INSERT INTO addresses (
                        person_id,
                        line_one,
                        line_two,
                        city,
                        state_region,
                        postal_code,
                        country_code,
                        is_primary
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, TRUE)
                    ''',
                    (
                        application['person_id'],
                        line_one,
                        line_two,
                        city,
                        state_region,
                        postal_code,
                        country_code,
                    ),
                )

            cursor.execute(
                '''
                UPDATE applications
                SET program_id = %s,
                    semester = %s,
                    app_year = %s,
                    areas_of_interest = %s,
                    experience_summary = %s
                WHERE app_id = %s
                ''',
                (
                    program_id,
                    semester,
                    app_year,
                    areas_of_interest,
                    experience_summary,
                    app_id,
                ),
            )

            gre_has_any_value = any([
                verbal is not None,
                quantitative is not None,
                subject_score is not None,
                subject_name,
                gre_exam_date,
            ])

            if gre_has_any_value:
                cursor.execute(
                    '''
                    SELECT app_id
                    FROM gre_scores
                    WHERE app_id = %s
                    ''',
                    (app_id,),
                )
                existing_gre = cursor.fetchone()

                if existing_gre:
                    cursor.execute(
                        '''
                        UPDATE gre_scores
                        SET verbal = %s,
                            quantitative = %s,
                            total = %s,
                            subject_score = %s,
                            subject_name = %s,
                            exam_date = %s
                        WHERE app_id = %s
                        ''',
                        (
                            verbal,
                            quantitative,
                            verbal + quantitative if verbal and quantitative else None,
                            subject_score,
                            subject_name,
                            gre_exam_date,
                            app_id,
                        ),
                    )
                else:
                    cursor.execute(
                        '''
                        INSERT INTO gre_scores (
                            app_id,
                            verbal,
                            quantitative,
                            total,
                            subject_score,
                            subject_name,
                            exam_date
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s)
                        ''',
                        (
                            app_id,
                            verbal,
                            quantitative,
                            verbal + quantitative if verbal and quantitative else None,
                            subject_score,
                            subject_name,
                            gre_exam_date,
                        ),
                    )
            else:
                cursor.execute(
                    '''
                    DELETE FROM gre_scores
                    WHERE app_id = %s
                    ''',
                    (app_id,),
                )

            toefl_has_any_value = (
                toefl_score is not None or toefl_exam_date
            )

            if toefl_has_any_value:
                cursor.execute(
                    '''
                    SELECT app_id
                    FROM application_toefl_scores
                    WHERE app_id = %s
                    ''',
                    (app_id,),
                )
                existing_toefl = cursor.fetchone()

                if existing_toefl:
                    cursor.execute(
                        '''
                        UPDATE application_toefl_scores
                        SET total_score = %s,
                            exam_date = %s
                        WHERE app_id = %s
                        ''',
                        (
                            toefl_score,
                            toefl_exam_date,
                            app_id,
                        ),
                    )
                else:
                    cursor.execute(
                        '''
                        INSERT INTO application_toefl_scores (
                            app_id,
                            total_score,
                            exam_date
                        )
                        VALUES (%s, %s, %s)
                        ''',
                        (
                            app_id,
                            toefl_score,
                            toefl_exam_date,
                        ),
                    )
            else:
                cursor.execute(
                    '''
                    DELETE FROM application_toefl_scores
                    WHERE app_id = %s
                    ''',
                    (app_id,),
                )

            for row in previous_degree_rows:
                cursor.execute(
                    '''
                    UPDATE previous_degrees
                    SET degree_type = %s,
                        degree_year = %s,
                        degree_gpa = %s,
                        university_name = %s,
                        major_name = %s
                    WHERE degree_id = %s
                      AND app_id = %s
                    ''',
                    (
                        row['degree_type'],
                        row['degree_year'],
                        row['degree_gpa'],
                        row['university_name'],
                        row['major_name'],
                        row['degree_id'],
                        app_id,
                    ),
                )

            for row in reference_rows:
                cursor.execute(
                    '''
                    UPDATE application_references
                    SET ref_first_name = %s,
                        ref_last_name = %s,
                        ref_email = %s,
                        ref_phone = %s,
                        ref_affiliation = %s,
                        ref_title = %s
                    WHERE reference_id = %s
                      AND app_id = %s
                    ''',
                    (
                        row['ref_first_name'],
                        row['ref_last_name'],
                        row['ref_email'],
                        row['ref_phone'],
                        row['ref_affiliation'],
                        row['ref_title'],
                        row['reference_id'],
                        app_id,
                    ),
                )


            update_application_completeness(cursor, app_id)

            conn.commit()
            flash(_('Application updated successfully.'), 'success')
            return redirect(url_for('cac.apps.view_application', app_id=app_id))

        except Exception as exc:
            conn.rollback()
            flash(_('Application update failed: %(error)s', error=str(exc)), 'error')

            context = load_edit_abilities()
            return render_template('cac/edit_application.html', **context)

    finally:
        conn.close()

@apps_bp.route('/admissions/applications/<app_id>/decision', methods=['GET', 'POST'])
@login_required
@role_required('grad_secretary', 'registrar', 'chair_of_admissions', "system_admin")
def final_decision(app_id):
    """Render and record the final admissions decision for an application after review requirements are satisfied."""
    current_app.logger.info("CAC final decision endpoint accessed for app %s with method %s.", app_id, request.method)
    conn = get_db_connection()
    cursor = conn.cursor()
    decided_by_user_id = get_current_user_id()

    try:
        cursor.execute(
            '''
            SELECT
                a.*,
                applicant.first_name,
                applicant.middle_name,
                applicant.last_name,
                applicant.email,
                p.program_code,
                p.program_name,
                d.decision_code,
                d.internal_note,
                d.decision_at
            FROM applications a
            JOIN persons applicant
                ON applicant.person_id = a.person_id
            JOIN programs p
                ON p.program_id = a.program_id
            LEFT JOIN application_decisions d
                ON d.app_id = a.app_id
            WHERE a.app_id = %s
            ''',
            (app_id,),
        )
        application = cursor.fetchone()

        if not application:
            flash(_('Application not found.'), 'error')
            return redirect(url_for('cac.apps.admissions_review_dashboard'))

        cursor.execute(
            '''
            SELECT
                r.*,
                reviewer_person.first_name AS reviewer_first_name,
                reviewer_person.last_name AS reviewer_last_name,
                advisor_person.first_name AS recommended_advisor_first_name,
                advisor_person.last_name AS recommended_advisor_last_name,
                advisor_person.email AS recommended_advisor_email
            FROM reviews r
            JOIN faculty reviewer
                ON reviewer.faculty_id = r.reviewer_id
            JOIN persons reviewer_person
                ON reviewer_person.person_id = reviewer.person_id
            LEFT JOIN faculty recommended_advisor
                ON recommended_advisor.faculty_id = r.recommended_advisor_id
            LEFT JOIN persons advisor_person
                ON advisor_person.person_id = recommended_advisor.person_id
            WHERE r.app_id = %s
            ORDER BY r.submitted_at, r.review_id
            ''',
            (app_id,),
        )
        reviews = cursor.fetchall()
        cursor.execute(
            '''
            SELECT
                r.review_id,
                ar.reference_id,
                ar.slot_no,
                ar.ref_first_name,
                ar.ref_last_name,
                ar.ref_email,
                ar.letter_text,
                assessment.letter_rating,
                assessment.is_generic,
                assessment.is_credible
            FROM reviews r
            JOIN application_references ar
                ON ar.app_id = r.app_id
            LEFT JOIN review_reference_assessments assessment
                ON assessment.review_id = r.review_id
               AND assessment.reference_id = ar.reference_id
            WHERE r.app_id = %s
            ORDER BY r.review_id, ar.slot_no
            ''',
            (app_id,),
        )
        reference_assessments = cursor.fetchall()

        reference_assessments_by_review = {}
        for row in reference_assessments:
            reference_assessments_by_review.setdefault(row['review_id'], []).append(row)

        cursor.execute(
            '''
            SELECT
                COUNT(*) AS total_reviews,
                SUM(CASE WHEN submitted_at IS NULL THEN 1 ELSE 0 END) AS pending_reviews
            FROM reviews
            WHERE app_id = %s
            ''',
            (app_id,),
        )
        review_counts = cursor.fetchone()

        total_reviews = review_counts['total_reviews'] or 0
        pending_reviews = review_counts['pending_reviews'] or 0

        if total_reviews == 0:
            flash(_('Final decision cannot be entered until reviewers have been assigned.'), 'error')
            return redirect(url_for('cac.apps.admissions_review_dashboard'))

        if pending_reviews > 0:
            flash(_('Final decision cannot be entered until all reviews are submitted.'), 'error')
            return redirect(url_for('cac.apps.admissions_review_dashboard'))

        review_summary = {
            'reject_count': sum(1 for review in reviews if review['recommendation_code'] == 'REJECT'),
            'borderline_count': sum(1 for review in reviews if review['recommendation_code'] == 'BORDERLINE'),
            'admit_no_aid_count': sum(1 for review in reviews if review['recommendation_code'] == 'ADMIT_NO_AID'),
            'admit_with_aid_count': sum(1 for review in reviews if review['recommendation_code'] == 'ADMIT_WITH_AID'),
        }

        if request.method == 'POST':
            decision_code = request.form.get('decision_code', '').strip()
            internal_note = request.form.get('internal_note', '').strip() or None

            if application['decision_code']:
                flash(_('A final decision has already been recorded for this application.'), 'info')
                return redirect(url_for('cac.apps.admissions_review_dashboard'))

            if decision_code not in ('ADMIT', 'ADMIT_WITH_AID', 'REJECT'):
                flash(_('Please select a valid final decision.'), 'error')
                return render_template(
                    'cac/final_decision.html',
                    application=application,
                    reviews=reviews,
                    review_summary=review_summary,
                    reference_assessments_by_review=reference_assessments_by_review,
                )

            next_workflow_status = (
                'DECISION_REJECTED'
                if decision_code == 'REJECT'
                else 'DECISION_ACCEPTED'
            )

            cursor.execute(
                '''
                INSERT INTO application_decisions (
                    app_id,
                    decision_code,
                    decided_by_user_id,
                    internal_note,
                    decision_at
                )
                VALUES (%s, %s, %s, %s, NOW())
                ''',
                (app_id, decision_code, decided_by_user_id, internal_note),
            )

            cursor.execute(
                '''
                UPDATE applications
                SET workflow_status_code = %s,
                    decision_at = NOW()
                WHERE app_id = %s
                ''',
                (next_workflow_status, app_id),
            )

            conn.commit()
            flash(_('Final decision recorded successfully.'), 'success')
            return redirect(url_for('cac.apps.admissions_review_dashboard'))

        return render_template(
            'cac/final_decision.html',
            application=application,
            reviews=reviews,
            review_summary=review_summary,
            reference_assessments_by_review=reference_assessments_by_review,
        )

    except Exception:
        conn.rollback()
        flash(_('Final decision could not be recorded. Please try again.'), 'error')
        return redirect(url_for('cac.apps.admissions_review_dashboard'))

    finally:
        conn.close()
