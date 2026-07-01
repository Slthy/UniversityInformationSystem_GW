import re
import uuid6

from bcrypt import gensalt, hashpw
from flask import current_app, flash, g, redirect, render_template, request, session, url_for
from flask_babel import _

from utils.decorators import login_required, role_required
from utils.functions import get_db_connection
from utils.functions import ( get_current_user_id, get_person_by_user_id, get_faculty_by_user_id,)
from . import apps_bp
from datetime import date
import pymysql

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

def parse_gre_score(value, low, high):
    """Return int if value is a valid integer in [low, high], else None."""
    try:
        v = int(value)
        return v if low <= v <= high else None
    except (TypeError, ValueError):
        return None

def generate_prefixed_id(prefix):
   """Generate a UUIDv7-based identifier with a semantic prefix."""
   return f"{prefix}-{uuid6.uuid7()}"

def generate_next_application_id(cursor):
    """Start from 1000000 and increment, finding the first available number and choose it as app_id."""
    start_number = 10000000

    cursor.execute(
        '''
        SELECT CAST(SUBSTRING(app_id, 5) AS UNSIGNED) AS app_number
        FROM applications
        WHERE app_id REGEXP '^APP-[0-9]+$'
        ORDER BY app_number
        '''
    )

    next_number = start_number

    for row in cursor.fetchall():
        app_number = row['app_number']

        if app_number < next_number:
            continue

        if app_number == next_number:
            next_number += 1
            continue

        break

    return f'APP-{next_number:08d}'

@apps_bp.route('/')
@login_required
@role_required('applicant')
def index():
    """Render the applicant homepage with submitted applications and any active admission offer."""
    current_app.logger.info("Applicant homepage endpoint accessed.")
    conn = get_db_connection()
    cursor = conn.cursor()

    user_id = get_current_user_id()
    person = get_person_by_user_id(user_id)

    applications = []
    latest_application = None
    offer_application = None

    if person:
        cursor.execute(
            '''
            SELECT
                a.app_id,
                a.semester,
                a.app_year,
                a.workflow_status_code,
                p.program_code,
                p.program_name,
                d.decision_code,
                aa.accepted_at,
                aa.deposit_received_at,
                aa.matriculated_at
            FROM applications a
            JOIN programs p
                ON p.program_id = a.program_id
            LEFT JOIN application_decisions d
                ON d.app_id = a.app_id
            LEFT JOIN application_acceptances aa
                ON aa.app_id = a.app_id
            WHERE a.person_id = %s
            ORDER BY a.created_at DESC
            ''',
            (person['person_id'],),
        )
        applications = cursor.fetchall()

        if applications:
            latest_application = applications[0]
            offer_application = next(
                (
                    app for app in applications
                    if app['decision_code'] in ('ADMIT', 'ADMIT_WITH_AID')
                    and not app['matriculated_at']
                ),
                None,
            )

    conn.close()

    return render_template(
        'applicant/applicant_homepage.html',
        person=person,
        applications=applications,
        latest_application=latest_application,
        offer_application=offer_application,
    )

@apps_bp.route('/application', methods=['GET', 'POST'])
@login_required
@role_required('applicant')
def application():
    """Render and process the graduate application submission workflow."""
    current_app.logger.info("Applicant application endpoint accessed with method %s.", request.method)
    conn = get_db_connection()
    cursor = conn.cursor()

    try:
        user_id = get_current_user_id()

        def render_application_form(form_data=None, error_message=None):
            cursor.execute('SELECT * FROM departments WHERE department_code = "CSCI" ORDER BY department_code')
            departments = cursor.fetchall()

            cursor.execute('SELECT * FROM programs ORDER BY program_code')
            programs = cursor.fetchall()

            return render_template(
                'applicant/application.html',
                departments=departments,
                programs=programs,
                form_data=form_data,
                error_message=error_message,
            )

        def render_form_error(message):
            return render_application_form(
                form_data=request.form,
                error_message=message,
            )

        if request.method == 'GET':
            return render_application_form()

        existing_person = get_person_by_user_id(user_id)

        first_name = request.form.get('first_name', '').strip()
        middle_name = request.form.get('middle_name', '').strip() or None
        last_name = request.form.get('last_name', '').strip()
        email = request.form.get('email', '').strip()
        phone = request.form.get('phone', '').strip() or None
        date_of_birth = request.form.get('date_of_birth', '').strip()
        ssn = request.form.get('ssn', '').strip()

        line_one = request.form.get('line_one', '').strip()
        line_two = request.form.get('line_two', '').strip() or None
        city = request.form.get('city', '').strip()
        state_region = request.form.get('state_region', '').strip() or None
        postal_code = request.form.get('postal_code', '').strip()
        country_code = request.form.get('country_code', 'US').strip() or 'US'

        program_id = request.form.get('program_id', '').strip()
        semester = request.form.get('semester', '').strip()
        app_year = request.form.get('app_year', '').strip()
        areas_of_interest = request.form.get('areas_of_interest', '').strip() or None
        experience_summary = request.form.get('experience_summary', '').strip() or None

        if not all([first_name, last_name, email, date_of_birth, ssn]):
            return render_form_error(_('Some personal information fields are missing.'))

        if not re.fullmatch(r'\d{9}', ssn):
            return render_form_error(_('Social Security Number must be exactly 9 digits.'))

        if not all([line_one, city, postal_code]):
            return render_form_error(_('Address, city, and postal code are required.'))

        if not all([program_id, semester, app_year]):
            return render_form_error(_('Some academic information fields are missing.'))

        if semester not in ('Spring', 'Fall'):
            return render_form_error(_('Semester must be Spring or Fall.'))

        try:
            program_id = int(program_id)
            app_year = int(app_year)
        except ValueError:
            return render_form_error(_('Program and application year must be valid numbers.'))

        cursor.execute(
            '''
            SELECT p.program_id, p.program_code
            FROM programs p
            JOIN departments d
                ON d.department_id = p.department_id
            WHERE p.program_id = %s
              AND d.department_code = 'CSCI'
            ''',
            (program_id,),
        )
        program = cursor.fetchone()

        if not program:
            return render_form_error(_('Selected program does not exist.'))

        cursor.execute(
            '''
            SELECT person_id
            FROM persons
            WHERE email = %s AND user_id <> %s
            ''',
            (email, user_id),
        )
        email_owner = cursor.fetchone()

        if email_owner:
            return render_form_error(_('This email is already used by another account.'))

        verbal = parse_gre_score(request.form.get('verbal', ''), 130, 170)
        quantitative = parse_gre_score(request.form.get('quantitative', ''), 130, 170)
        subject_score = parse_gre_score(request.form.get('subject_score', ''), 200, 990)
        subject_name = request.form.get('subject_name', '').strip() or None
        if (subject_name and subject_score is None) or (subject_score is not None and not subject_name):
            return render_form_error(_('GRE subject test name and score must either both be provided or both be left blank.'))
        gre_exam_date = request.form.get('gre_exam_date', '').strip() or None
        if gre_exam_date:
            try:
                gre_exam_date_obj = date.fromisoformat(gre_exam_date)
            except ValueError:
                return render_form_error(_('GRE exam date is invalid.'))

            if gre_exam_date_obj > date.today():
                return render_form_error(_('GRE exam date cannot be in the future.'))

        if program['program_code'].upper() == 'PHD' and not (verbal and quantitative):
            return render_form_error(_('GRE Verbal and Quantitative scores are required for PhD applicants.'))

        toefl_score_raw = request.form.get('toefl_score', '').strip()
        toefl_score = None

        if toefl_score_raw:
            try:
                toefl_score = int(toefl_score_raw)
            except ValueError:
                return render_form_error(_('TOEFL score must be a number.'))

            if not 0 <= toefl_score <= 120:
                return render_form_error(_('TOEFL score must be between 0 and 120.'))

        toefl_exam_date = request.form.get('toefl_exam_date', '').strip() or None
        if toefl_exam_date:
            try:
                toefl_exam_date_obj = date.fromisoformat(toefl_exam_date)
            except ValueError:
                return render_form_error(_('TOEFL exam date is invalid.'))

            if toefl_exam_date_obj > date.today():
                return render_form_error(_('TOEFL exam date cannot be in the future.'))

        work_rows = []
        employer_names = request.form.getlist('employer_name[]')
        job_titles = request.form.getlist('job_title[]')
        descriptions = request.form.getlist('description[]')
        start_dates = request.form.getlist('start_date[]')
        end_dates = request.form.getlist('end_date[]')

        for index, (employer_name, job_title, description, start_date, end_date) in enumerate(
            zip(employer_names, job_titles, descriptions, start_dates, end_dates),
            start=1,
        ):
            employer_name = employer_name.strip()
            job_title = job_title.strip()
            description = description.strip()

            if start_date:
                try:
                    start_date_obj = date.fromisoformat(start_date)
                except ValueError:
                    return render_form_error(_('Work experience #%(index)s has an invalid start date.', index=index))
            else:
                start_date_obj = None

            if end_date:
                try:
                    end_date_obj = date.fromisoformat(end_date)
                except ValueError:
                    return render_form_error(_('Work experience #%(index)s has an invalid end date.', index=index))
            else:
                end_date_obj = None

            if start_date_obj and end_date_obj and end_date_obj < start_date_obj:
                return render_form_error(_('Work experience #%(index)s end date cannot be before the start date.', index=index))

            if employer_name or job_title:
                work_rows.append((
                    generate_prefixed_id('W'),
                    index,
                    employer_name or None,
                    job_title or None,
                    description or None,
                    start_date or None,
                    end_date or None,
                ))

        previous_degree_rows = []
        degree_types = request.form.getlist('degree_type[]')
        degree_years = request.form.getlist('degree_year[]')
        university_names = request.form.getlist('university_name[]')
        major_names = request.form.getlist('major_name[]')
        degree_gpas = request.form.getlist('degree_gpa[]')

        for index, (degree_type, degree_year, university_name, major_name, degree_gpa) in enumerate(
            zip(degree_types, degree_years, university_names, major_names, degree_gpas),
            start=1,
        ):
            if index > 2:
                break

            degree_type = degree_type.strip()
            degree_year = degree_year.strip()
            university_name = university_name.strip()
            major_name = major_name.strip()
            degree_gpa = degree_gpa.strip()

            if not any([degree_type, degree_year, university_name, major_name, degree_gpa]):
                continue

            if not all([degree_type, degree_year, university_name, major_name]):
                return render_form_error(_('Each previous degree must include type, year, university, and major.'))

            if degree_type not in ('BS', 'BA', 'MS'):
                return render_form_error(_('Previous degree type must be BS, BA, or MS.'))

            try:
                degree_year = int(degree_year)
                degree_gpa = float(degree_gpa) if degree_gpa else None
            except ValueError:
                return render_form_error(_('Previous degree year and GPA must be valid numbers.'))

            if degree_gpa is not None and not 0.0 <= degree_gpa <= 4.0:
                return render_form_error(_('GPA must be between 0.00 and 4.00.'))

            previous_degree_rows.append((
                generate_prefixed_id('D'),
                index,
                degree_type,
                degree_year,
                degree_gpa,
                university_name,
                major_name,
            ))

        if not previous_degree_rows:
            return render_form_error(_('At least one previous degree is required.'))

        ref_first_names = request.form.getlist('ref_first_name[]')
        ref_last_names = request.form.getlist('ref_last_name[]')
        ref_emails = request.form.getlist('ref_email[]')
        ref_phones = request.form.getlist('ref_phone[]')
        ref_affiliations = request.form.getlist('ref_affiliation[]')
        ref_titles = request.form.getlist('ref_title[]')

        reference_field_lists = [
            ref_first_names,
            ref_last_names,
            ref_emails,
            ref_phones,
            ref_affiliations,
            ref_titles,
        ]

        if not all(len(field_values) == 3 for field_values in reference_field_lists):
            return render_form_error(_('Exactly three recommendation requests are required.'))

        reference_rows = []

        for slot_no, values in enumerate(
            zip(
                ref_first_names,
                ref_last_names,
                ref_emails,
                ref_phones,
                ref_affiliations,
                ref_titles,
            ),
            start=1,
        ):
            ref_first_name, ref_last_name, ref_email, ref_phone, ref_affiliation, ref_title = values

            ref_first_name = ref_first_name.strip()
            ref_last_name = ref_last_name.strip()
            ref_email = ref_email.strip()
            ref_phone = ref_phone.strip() or None
            ref_affiliation = ref_affiliation.strip()
            ref_title = ref_title.strip()

            if not all([ref_first_name, ref_last_name, ref_email, ref_affiliation, ref_title]):
                return render_form_error(_('All fields for recommendation request #%(slot_no)s are required except phone.', slot_no=slot_no))

            reference_rows.append((
                generate_prefixed_id('R'),
                slot_no,
                ref_first_name,
                ref_last_name,
                ref_email,
                ref_phone,
                ref_affiliation,
                ref_title,
                generate_prefixed_id('RT'),
            ))

        normalized_reference_emails = [row[4].lower() for row in reference_rows]
        if len(set(normalized_reference_emails)) != 3:
            return render_form_error(_('Each recommendation request must use a different recommender email address.'))

        transcript_method = request.form.get('transcript_method', 'MAIL').strip() or 'MAIL'
        registrar_url = request.form.get('registrar_url', '').strip() or None
        mailed_sent_at = request.form.get('mailed_sent_at', '').strip() or None

        if transcript_method not in ('MAIL', 'ONLINE'):
            return render_form_error(_('Transcript method must be MAIL or ONLINE.'))

        if transcript_method == 'ONLINE' and not registrar_url:
            return render_form_error(_('Registrar URL is required for online transcripts.'))

        person_id = existing_person['person_id'] if existing_person else None

        if person_id:
            cursor.execute(
                '''
                SELECT app_id
                FROM applications
                WHERE person_id = %s
                  AND program_id = %s
                  AND semester = %s
                  AND app_year = %s
                ''',
                (person_id, program_id, semester, app_year),
            )
            duplicate_application = cursor.fetchone()

            if duplicate_application:
                return render_form_error(_('You already have an application for this program and term.'))

        ssn_hash = hashpw(ssn.encode('utf-8'), gensalt()).decode('utf-8')

        try:
            if existing_person:
                cursor.execute(
                    '''
                    UPDATE persons
                    SET first_name = %s,
                        middle_name = %s,
                        last_name = %s,
                        email = %s,
                        phone = %s,
                        date_of_birth = %s,
                        ssn_hash = %s
                    WHERE person_id = %s
                    ''',
                    (
                        first_name,
                        middle_name,
                        last_name,
                        email,
                        phone,
                        date_of_birth,
                        ssn_hash,
                        person_id,
                    ),
                )
            else:
                cursor.execute(
                    '''
                    INSERT INTO persons (
                        user_id,
                        first_name,
                        middle_name,
                        last_name,
                        email,
                        phone,
                        date_of_birth,
                        ssn_hash
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    ''',
                    (
                        user_id,
                        first_name,
                        middle_name,
                        last_name,
                        email,
                        phone,
                        date_of_birth,
                        ssn_hash,
                    ),
                )
                person_id = cursor.lastrowid

            cursor.execute(
                '''
                SELECT address_id
                FROM addresses
                WHERE person_id = %s
                  AND is_primary = TRUE
                LIMIT 1
                ''',
                (person_id,),
            )
            address = cursor.fetchone()

            if address:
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
                        address['address_id'],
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
                        person_id,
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
                SELECT app_id
                FROM applications
                WHERE person_id = %s
                  AND program_id = %s
                  AND semester = %s
                  AND app_year = %s
                ''',
                (person_id, program_id, semester, app_year),
            )
            duplicate_application = cursor.fetchone()

            if duplicate_application:
                conn.rollback()
                return render_form_error(_('You already have an application for this program and term.'))

            app_id = None

            for attempt in range(5):
                app_id = generate_next_application_id(cursor)

                try:
                    cursor.execute(
                        '''
                        INSERT INTO applications (
                            app_id,
                            person_id,
                            program_id,
                            semester,
                            app_year,
                            workflow_status_code,
                            areas_of_interest,
                            experience_summary,
                            submitted_at
                        )
                        VALUES (%s, %s, %s, %s, %s, 'SUBMITTED', %s, %s, NOW())
                        ''',
                        (
                            app_id,
                            person_id,
                            program_id,
                            semester,
                            app_year,
                            areas_of_interest,
                            experience_summary,
                        ),
                    )
                    break

                except pymysql.IntegrityError as exc:
                    error_code = exc.args[0] if exc.args else None
                    error_message = exc.args[1] if len(exc.args) > 1 else str(exc)

                    if error_code == 1062 and 'PRIMARY' in error_message:
                        continue

                    raise
            else:
                raise RuntimeError('Could not generate a unique application ID.')

            for work_id, sort_order, employer_name, job_title, description, start_date, end_date in work_rows:
                cursor.execute(
                    '''
                    INSERT INTO work_experiences (
                        work_experience_id,
                        app_id,
                        sort_order,
                        employer_name,
                        job_title,
                        description,
                        start_date,
                        end_date
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    ''',
                    (
                        work_id,
                        app_id,
                        sort_order,
                        employer_name,
                        job_title,
                        description,
                        start_date,
                        end_date,
                    ),
                )

            for degree_id, degree_order, degree_type, degree_year, degree_gpa, university_name, major_name in previous_degree_rows:
                cursor.execute(
                    '''
                    INSERT INTO previous_degrees (
                        degree_id,
                        app_id,
                        degree_order,
                        degree_type,
                        degree_year,
                        degree_gpa,
                        university_name,
                        major_name
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    ''',
                    (
                        degree_id,
                        app_id,
                        degree_order,
                        degree_type,
                        degree_year,
                        degree_gpa,
                        university_name,
                        major_name,
                    ),
                )

                cursor.execute(
                    '''
                    INSERT INTO transcripts (
                        transcript_id,
                        app_id,
                        degree_id,
                        method_code,
                        status_code,
                        registrar_url,
                        mailed_sent_at
                    )
                    VALUES (%s, %s, %s, %s, 'PENDING', %s, %s)
                    ''',
                    (
                        generate_prefixed_id('T'),
                        app_id,
                        degree_id,
                        transcript_method,
                        registrar_url,
                        mailed_sent_at,
                    ),
                )

            for reference_id, slot_no, ref_first_name, ref_last_name, ref_email, ref_phone, ref_affiliation, ref_title, submission_token in reference_rows:
                cursor.execute(
                    '''
                    INSERT INTO application_references (
                        reference_id,
                        app_id,
                        slot_no,
                        ref_first_name,
                        ref_last_name,
                        ref_email,
                        ref_phone,
                        ref_affiliation,
                        ref_title,
                        submission_token,
                        status_code,
                        requested_at
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'REQUESTED', NOW())
                    ''',
                    (
                        reference_id,
                        app_id,
                        slot_no,
                        ref_first_name,
                        ref_last_name,
                        ref_email,
                        ref_phone,
                        ref_affiliation,
                        ref_title,
                        submission_token,
                    ),
                )

            if toefl_score is not None or toefl_exam_date:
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

            if verbal or quantitative or subject_score or subject_name or gre_exam_date:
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

            update_application_completeness(cursor, app_id)

            conn.commit()
            flash(_('Application submitted successfully. Share the recommendation links below with your recommenders.'), 'success')

            return redirect(url_for(
                'applicant.apps.recommendation_request_email',
                app_id=app_id,
            ))

        except Exception as exc:
            conn.rollback()
            return render_form_error(_('Application submission failed: %(error)s', error=exc))

    finally:
        conn.close()

@apps_bp.route('/recommendation-request/<app_id>')
@login_required
@role_required('applicant')
def recommendation_request_email(app_id):
    """Show generated recommendation request links for a submitted application."""
    current_app.logger.info("Applicant recommendation request endpoint accessed for app %s.", app_id)
    conn = get_db_connection()
    cursor = conn.cursor()

    user_id = get_current_user_id()

    try:
        person = get_person_by_user_id(user_id)

        if not person:
            flash(_('Applicant profile not found.'), 'error')
            return redirect(url_for('applicant.apps.index'))

        cursor.execute(
            '''
            SELECT
                a.app_id,
                a.person_id,
                a.program_id,
                a.semester,
                a.app_year,
                a.workflow_status_code,
                p.program_code,
                p.program_name,
                applicant.first_name AS applicant_first_name,
                applicant.last_name AS applicant_last_name
            FROM applications a
            JOIN programs p
                ON p.program_id = a.program_id
            JOIN persons applicant
                ON applicant.person_id = a.person_id
            WHERE a.app_id = %s
              AND a.person_id = %s
            ''',
            (app_id, person['person_id']),
        )
        application = cursor.fetchone()

        if not application:
            flash(_('Application not found.'), 'error')
            return redirect(url_for('applicant.apps.index'))

        cursor.execute(
            '''
            SELECT
                reference_id,
                app_id,
                slot_no,
                ref_first_name,
                ref_last_name,
                ref_email,
                ref_phone,
                ref_affiliation,
                ref_title,
                submission_token,
                status_code,
                requested_at,
                submitted_at
            FROM application_references
            WHERE app_id = %s
            ORDER BY slot_no
            ''',
            (app_id,),
        )
        references = cursor.fetchall()

        if not references:
            flash(_('No recommendation requests were found for this application.'), 'error')
            return redirect(url_for('applicant.apps.index'))

        return render_template(
            'applicant/recommendation_request_email.html',
            application=application,
            references=references,
        )

    finally:
        conn.close()

@apps_bp.route('/status')
@login_required
@role_required('applicant')
def status():
    """Display current application statuses, missing materials, and admissions outcomes."""
    current_app.logger.info("Applicant status endpoint accessed.")
    conn = get_db_connection()
    cursor = conn.cursor()

    user_id = get_current_user_id()

    person = get_person_by_user_id(user_id)

    if not person:
        return render_template(
            'applicant/status.html',
            person=None,
            application_statuses=[],
            page_message=_('No applicant profile found.'),
        )

    cursor.execute(
        '''
        SELECT *
        FROM applications a
        JOIN programs p
            ON p.program_id = a.program_id
        LEFT JOIN application_decisions d
            ON d.app_id = a.app_id
        WHERE a.person_id = %s
        ORDER BY a.created_at DESC
        ''',(person['person_id'],),
    )
    applications = cursor.fetchall()

    application_statuses = []

    required_reference_count = 3

    for application in applications:
        cursor.execute(
            '''
            SELECT *
            FROM transcripts t
            LEFT JOIN previous_degrees pd
                ON pd.degree_id = t.degree_id
            WHERE t.app_id = %s
            ORDER BY pd.degree_order, t.transcript_id''',(application['app_id'],),
        )
        transcripts = cursor.fetchall()

        cursor.execute(
            '''
            SELECT *
            FROM application_references
            WHERE app_id = %s
            ORDER BY slot_no
            ''',
            (application['app_id'],),
        )
        references = cursor.fetchall()

        missing_items = []

        if not transcripts:
            missing_items.append(_('official transcript'))
        elif any(transcript['status_code'] != 'RECEIVED' for transcript in transcripts):
            missing_items.append(_('official transcript'))

        submitted_reference_count = sum(
            1 for reference in references
            if reference['status_code'] == 'SUBMITTED'
        )

        if submitted_reference_count < required_reference_count:
            missing_items.append(
                _('%(count)s recommendation letter(s)', count=required_reference_count - submitted_reference_count)
            )

        workflow_status = application['workflow_status_code']
        decision_code = application['decision_code']

        if workflow_status == 'WITHDRAWN':
            status_message = _('This application has been withdrawn.')

        elif decision_code == 'REJECT':
            status_message = _('Your application for admission has been denied.')

        elif decision_code in ('ADMIT', 'ADMIT_WITH_AID'):
            status_message = (
                _('Congratulations, you have been admitted. The formal letter of acceptance will be mailed.')
            )

        elif workflow_status in ('DECISION_ACCEPTED', 'OFFER_ACCEPTED', 'MATRICULATED'):
            status_message = (
                _('Congratulations, you have been admitted. The formal letter of acceptance will be mailed.')
            )

        elif workflow_status == 'DECISION_REJECTED':
            status_message = _('Your application for admission has been denied.')

        elif missing_items:
            status_message = _('Application incomplete - missing %(items)s', items=', '.join(missing_items))

        elif workflow_status in ('SUBMITTED', 'MATERIALS_PENDING'):
            status_message = _('Application submitted. Materials are being checked.')

        elif workflow_status in ('READY_FOR_REVIEW', 'UNDER_REVIEW'):
            status_message = _('Application complete and under review. No decision yet.')

        elif workflow_status == 'DRAFT':
            status_message = _('Application draft has not been submitted yet.')

        else:
            status_message = _('Application status is pending.')

        application_statuses.append({
            'application': application,
            'transcripts': transcripts,
            'references': references,
            'missing_items': missing_items,
            'submitted_reference_count': submitted_reference_count,
            'required_reference_count': required_reference_count,
            'status_message': status_message,
        })

    page_message = None

    if not application_statuses:
        page_message = _('No application found.')

    conn.close()

    return render_template(
        'applicant/status.html',
        person=person,
        application_statuses=application_statuses,
        page_message=page_message,
    )

#Applicant accepts or rejects the admission offer.
@apps_bp.route('/applications/<app_id>/accept-offer', methods=['GET', 'POST'])
@login_required
@role_required('applicant')
def accept_offer(app_id):
    """Allow an admitted applicant to accept an offer and persist acceptance state."""
    current_app.logger.info(
        "Applicant accept-offer endpoint accessed for app %s with method %s.",
        app_id,
        request.method,
    )
    conn = get_db_connection()
    cursor = conn.cursor()

    user_id = get_current_user_id()
    person = get_person_by_user_id(user_id)

    if not person:
        flash(_('Applicant profile not found.'), 'error')
        return redirect(url_for('applicant.apps.index'))

    def get_offer_application():
        cursor.execute(
            '''
            SELECT
                a.app_id,
                a.person_id,
                a.program_id,
                a.semester,
                a.app_year,
                a.workflow_status_code,
                a.decision_at,
                p.program_code,
                p.program_name,
                d.decision_code,
                d.decision_at AS final_decision_at,
                aa.accepted_at,
                aa.deposit_received_at,
                aa.matriculated_at
            FROM applications a
            JOIN programs p
                ON p.program_id = a.program_id
            JOIN application_decisions d
                ON d.app_id = a.app_id
            LEFT JOIN application_acceptances aa
                ON aa.app_id = a.app_id
            WHERE a.app_id = %s
                AND a.person_id = %s
            ''',
            (app_id, person['person_id']),
        )
        return cursor.fetchone()

    application = get_offer_application()

    if not application:
        flash(_('Application not found.'), 'error')
        return redirect(url_for('applicant.apps.index'))

    if application['decision_code'] not in ('ADMIT', 'ADMIT_WITH_AID'):
        flash(_('Only admitted applicants can accept an offer.'), 'error')
        return redirect(url_for('applicant.apps.status'))

    if application['workflow_status_code'] == 'WITHDRAWN':
        flash(_('This application has been withdrawn.'), 'error')
        return redirect(url_for('applicant.apps.status'))

    if application['workflow_status_code'] == 'MATRICULATED' or application['matriculated_at']:
        flash(_('This offer has already moved to matriculation.'), 'info')
        return render_template(
            'applicant/accept_offer.html',
            application=application,
            person=person,
            already_accepted=True,
        )

    if request.method == 'GET':
        return render_template(
            'applicant/accept_offer.html',
            application=application,
            person=person,
            already_accepted=bool(application['accepted_at']),
        )

    if application['accepted_at']:
        flash(_('You have already accepted this offer.'), 'info')
        return render_template(
            'applicant/accept_offer.html',
            application=application,
            person=person,
            already_accepted=True,
        )

    try:
        cursor.execute(
            '''
            INSERT INTO application_acceptances (
                app_id,
                accepted_at
            )
            VALUES (%s, NOW())
            ON DUPLICATE KEY UPDATE
                accepted_at = COALESCE(accepted_at, NOW())
            ''',
            (app_id,),
        )

        cursor.execute(
            '''
            UPDATE applications
            SET workflow_status_code = 'OFFER_ACCEPTED'
            WHERE app_id = %s
              AND workflow_status_code = 'DECISION_ACCEPTED'
            ''',
            (app_id,),
        )

        conn.commit()

    except Exception:
        conn.rollback()
        flash(_('Offer could not be accepted. Please try again.'), 'error')
        return render_template(
            'applicant/accept_offer.html',
            application=application,
            person=person,
            already_accepted=False,
        )

    application = get_offer_application()

    flash(_('Offer accepted successfully. Your deposit is still pending.'), 'success')

    conn.close()

    return render_template(
        'applicant/accept_offer.html',
        application=application,
        person=person,
        already_accepted=True,
    )

@apps_bp.route('/recommendation/<submission_token>', methods=['GET', 'POST'])
def recommendation_submit(submission_token):
    """Accept and store a recommender's letter using a secure tokenized submission link."""
    current_app.logger.info(
        "Applicant recommendation submission endpoint accessed for token %s with method %s.",
        submission_token,
        request.method,
    )
    conn = get_db_connection()
    cursor = conn.cursor()

    try:
        cursor.execute(
            '''
            SELECT
                ar.*,
                a.semester,
                a.app_year,
                p.program_code,
                p.program_name,
                applicant.first_name AS applicant_first_name,
                applicant.last_name AS applicant_last_name
            FROM application_references ar
            JOIN applications a
                ON a.app_id = ar.app_id
            JOIN programs p
                ON p.program_id = a.program_id
            JOIN persons applicant
                ON applicant.person_id = a.person_id
            WHERE ar.submission_token = %s
            ''',
            (submission_token,),
        )
        reference = cursor.fetchone()

        if not reference:
            flash(_('Recommendation request not found.'), 'error')
            return redirect(url_for('home'))

        if reference['status_code'] == 'SUBMITTED':
            return render_template(
                'support/recommendation_submitted.html',
                reference=reference,
            )

        if request.method == 'POST':
            letter_text = request.form.get('recommendation', '').strip()

            if not letter_text:
                flash(_('Recommendation letter cannot be empty.'), 'error')
                return render_template(
                    'support/recommendations.html',
                    reference=reference,
                )

            cursor.execute(
                '''
                UPDATE application_references
                SET letter_text = %s,
                    status_code = 'SUBMITTED',
                    submitted_at = NOW()
                WHERE reference_id = %s
                ''',
                (letter_text, reference['reference_id']),
            )

            update_application_completeness(cursor, reference['app_id'])

            conn.commit()

            cursor.execute(
                '''
                SELECT
                    ar.*,
                    a.semester,
                    a.app_year,
                    p.program_code,
                    p.program_name,
                    applicant.first_name AS applicant_first_name,
                    applicant.last_name AS applicant_last_name
                FROM application_references ar
                JOIN applications a
                    ON a.app_id = ar.app_id
                JOIN programs p
                    ON p.program_id = a.program_id
                JOIN persons applicant
                    ON applicant.person_id = a.person_id
                WHERE ar.reference_id = %s
                ''',
                (reference['reference_id'],),
            )
            reference = cursor.fetchone()

            return render_template(
                'support/recommendation_submitted.html',
                reference=reference,
            )

        return render_template(
            'support/recommendations.html',
            reference=reference,
        )

    except Exception:
        conn.rollback()
        flash(_('Recommendation could not be submitted. Please try again.'), 'error')
        return render_template(
            'support/recommendations.html',
            reference=reference if 'reference' in locals() else None,
        )

    finally:
        conn.close()
