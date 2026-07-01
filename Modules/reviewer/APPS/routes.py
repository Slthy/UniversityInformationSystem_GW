from flask import current_app, flash, redirect, render_template, request, url_for

from utils.decorators import login_required, role_required
from . import apps_bp
from utils.functions import get_current_user_id, get_db_connection, get_faculty_by_user_id, get_user_roles

@apps_bp.route("/", methods=["GET"])
@login_required
@role_required("reviewer", "chair_of_admissions")
def index():
    """Render the reviewer APPS landing page."""
    current_app.logger.info("Reviewer APPS index redirect accessed.")
    return redirect(url_for("reviewer.apps.assigned_reviews"))

@apps_bp.route("/assigned-reviews", methods=["GET"])
@login_required
@role_required("reviewer", "chair_of_admissions")
def assigned_reviews():
    """Display the applications currently assigned to the reviewer and any completed reviews."""
    current_app.logger.info("Reviewer assigned reviews endpoint accessed.")
    conn = get_db_connection()
    cursor = conn.cursor()
    user_id = get_current_user_id()

    try:
        faculty = get_faculty_by_user_id(user_id)

        if not faculty:
            flash('Faculty reviewer profile not found.', 'error')
            return redirect(url_for('dashboard'))

        cursor.execute(
            '''
            SELECT
                a.*,
                p.program_code,
                p.program_name,
                applicant.first_name,
                applicant.last_name,
                applicant.email,
                r.review_id,
                r.recommendation_code,
                r.assigned_at,
                r.submitted_at AS review_submitted_at
            FROM reviews r
            JOIN applications a
                ON a.app_id = r.app_id
            JOIN persons applicant
                ON applicant.person_id = a.person_id
            JOIN programs p
                ON p.program_id = a.program_id
            WHERE r.reviewer_id = %s
              AND r.submitted_at IS NULL
            ORDER BY r.assigned_at DESC
            ''',
            (faculty['faculty_id'],),
        )
        assigned_apps = cursor.fetchall()

        cursor.execute(
            '''
            SELECT
                a.app_id,
                a.workflow_status_code,
                a.semester,
                a.app_year,
                p.program_code,
                p.program_name,
                applicant.first_name,
                applicant.last_name,
                applicant.email,
                r.review_id,
                r.recommendation_code,
                r.assigned_at,
                r.submitted_at AS review_submitted_at
            FROM reviews r
            JOIN applications a
                ON a.app_id = r.app_id
            JOIN persons applicant
                ON applicant.person_id = a.person_id
            JOIN programs p
                ON p.program_id = a.program_id
            WHERE r.reviewer_id = %s
              AND r.submitted_at IS NOT NULL
            ORDER BY r.submitted_at DESC
            ''',
            (faculty['faculty_id'],),
        )
        completed_apps = cursor.fetchall()

        return render_template(
            "reviewer/assigned_reviews.html",
            assigned_apps=assigned_apps,
            completed_apps=completed_apps,
        )

    finally:
        conn.close()

@apps_bp.route('/references', methods=['GET'])
@login_required
@role_required('reviewer', 'chair_of_admissions', 'system_admin')
def recommendation_list():
    """Display recommendation letters available to the reviewer, CAC, or admin user."""
    current_app.logger.info("Reviewer recommendation list endpoint accessed.")
    conn = get_db_connection()
    cursor = conn.cursor()
    user_id = get_current_user_id()
    roles = get_user_roles(user_id)

    try:
        is_cac = 'CAC' in roles or 'ADMIN' in roles

        if is_cac:
            cursor.execute(
                '''
                SELECT
                    ar.*,
                    a.workflow_status_code,
                    a.semester,
                    a.app_year,
                    p.program_code,
                    p.program_name,
                    applicant.first_name AS applicant_first_name,
                    applicant.last_name AS applicant_last_name
                FROM application_references ar
                JOIN applications a
                    ON a.app_id = ar.app_id
                JOIN persons applicant
                    ON applicant.person_id = a.person_id
                JOIN programs p
                    ON p.program_id = a.program_id
                ORDER BY a.created_at DESC, ar.app_id, ar.slot_no
                '''
            )
            references = cursor.fetchall()
            role = 'Admin' if 'ADMIN' in roles else 'CAC'

        else:
            faculty = get_faculty_by_user_id(user_id)

            if not faculty:
                flash('Faculty reviewer profile not found.', 'error')
                return redirect(url_for('dashboard'))

            cursor.execute(
                '''
                SELECT DISTINCT
                    ar.*,
                    a.workflow_status_code,
                    a.semester,
                    a.app_year,
                    p.program_code,
                    p.program_name,
                    applicant.first_name AS applicant_first_name,
                    applicant.last_name AS applicant_last_name
                FROM application_references ar
                JOIN applications a
                    ON a.app_id = ar.app_id
                JOIN persons applicant
                    ON applicant.person_id = a.person_id
                JOIN programs p
                    ON p.program_id = a.program_id
                JOIN reviews r
                    ON r.app_id = a.app_id
                WHERE r.reviewer_id = %s
                ORDER BY a.created_at DESC, ar.app_id, ar.slot_no
                ''',
                (faculty['faculty_id'],),
            )
            references = cursor.fetchall()
            role = 'Reviewer'

        return render_template(
            'reviewer/recommendation_list.html',
            references=references,
            role=role,
        )

    finally:
        conn.close()

@apps_bp.route('/reviews/<app_id>', methods=['GET', 'POST'])
@login_required
@role_required('reviewer', 'chair_of_admissions')
def review_application(app_id):
    """Render and process an assigned review for a specific admissions application."""
    current_app.logger.info(
        "Reviewer application review endpoint accessed for application %s with method %s.",
        app_id,
        request.method,
    )
    conn = get_db_connection()
    cursor = conn.cursor()
    user_id = get_current_user_id()

    try:
        faculty = get_faculty_by_user_id(user_id)

        if not faculty:
            flash('Faculty reviewer profile not found.', 'error')
            return redirect(url_for('dashboard'))

        cursor.execute(
            '''
            SELECT
                a.*,
                applicant.first_name,
                applicant.middle_name,
                applicant.last_name,
                applicant.email,
                applicant.phone,
                p.program_code,
                p.program_name
            FROM applications a
            JOIN persons applicant
                ON applicant.person_id = a.person_id
            JOIN programs p
                ON p.program_id = a.program_id
            WHERE a.app_id = %s
            ''',
            (app_id,),
        )
        application = cursor.fetchone()

        if not application:
            flash('Application not found.', 'error')
            return redirect(url_for('reviewer.apps.assigned_reviews'))

        if application['workflow_status_code'] not in ('READY_FOR_REVIEW', 'UNDER_REVIEW'):
            flash('This application is not ready for review.', 'error')
            return redirect(url_for('reviewer.apps.assigned_reviews'))

        cursor.execute(
            '''
            SELECT *
            FROM reviews
            WHERE app_id = %s
              AND reviewer_id = %s
            ''',
            (app_id, faculty['faculty_id']),
        )
        assigned_review = cursor.fetchone()

        if not assigned_review:
            flash('You are not assigned to review this application.', 'error')
            return redirect(url_for('reviewer.apps.assigned_reviews'))

        cursor.execute(
            '''
            SELECT *
            FROM previous_degrees
            WHERE app_id = %s
            ORDER BY degree_order
            ''',
            (app_id,),
        )
        degrees = cursor.fetchall()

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
            FROM work_experiences
            WHERE app_id = %s
            ORDER BY sort_order
            ''',
            (app_id,),
        )
        work_experience = cursor.fetchall()

        cursor.execute(
            '''
            SELECT
                ar.*,
                assessment.letter_rating,
                assessment.is_generic,
                assessment.is_credible
            FROM application_references ar
            LEFT JOIN review_reference_assessments assessment
                ON assessment.reference_id = ar.reference_id
               AND assessment.review_id = %s
            WHERE ar.app_id = %s
            ORDER BY ar.slot_no
            ''',
            (assigned_review['review_id'], app_id),
        )
        references = cursor.fetchall()

        cursor.execute(
            '''
            SELECT DISTINCT
                f.faculty_id,
                person.first_name,
                person.last_name,
                person.email,
                d.department_code
            FROM faculty f
            JOIN persons person
                ON person.person_id = f.person_id
            JOIN users u
                ON u.user_id = person.user_id
            JOIN departments d
                ON d.department_id = f.department_id
            JOIN user_roles ur
                ON ur.user_id = u.user_id
            JOIN roles r
                ON r.role_id = ur.role_id
            WHERE u.is_active = TRUE
              AND r.role_name = 'ADVISOR'
            ORDER BY person.last_name, person.first_name
            '''
        )
        advisors = cursor.fetchall()

        if request.method == 'POST':
            recommendation_code = request.form.get('recommendation_code', '').strip() or None
            recommended_advisor_id = request.form.get('recommended_advisor_id', '').strip() or None
            comments = request.form.get('comments', '').strip() or None
            reject_reason_code = request.form.get('reject_reason_code', '').strip() or None
            deficiency_courses = request.form.get('deficiency_courses', '').strip() or None

            if recommendation_code not in ('REJECT', 'BORDERLINE', 'ADMIT_NO_AID', 'ADMIT_WITH_AID'):
                flash('Please select a valid recommendation.', 'error')
                return render_template(
                    'reviewer/reviewapp.html',
                    application=application,
                    degrees=degrees,
                    gre=gre,
                    work_experience=work_experience,
                    references=references,
                    advisors=advisors,
                    review=assigned_review,
                )

            if recommendation_code == 'REJECT' and not reject_reason_code:
                flash('A reject reason is required when the recommendation is Reject.', 'error')
                return render_template(
                    'reviewer/reviewapp.html',
                    application=application,
                    degrees=degrees,
                    gre=gre,
                    work_experience=work_experience,
                    references=references,
                    advisors=advisors,
                    review=assigned_review,
                )

            if recommendation_code != 'REJECT':
                reject_reason_code = None

            if recommended_advisor_id:
                try:
                    recommended_advisor_id = int(recommended_advisor_id)
                except ValueError:
                    flash('Recommended advisor is invalid.', 'error')
                    return redirect(url_for('reviewer.apps.review_application', app_id=app_id))
            else:
                recommended_advisor_id = None

            for reference in references:
                reference_id = reference['reference_id']
                letter_rating = request.form.get(f'letter_rating_{reference_id}', '').strip()
                is_generic = request.form.get(f'is_generic_{reference_id}', '').strip()
                is_credible = request.form.get(f'is_credible_{reference_id}', '').strip()

                letter_rating_value = None
                if letter_rating:
                    try:
                        letter_rating_value = int(letter_rating)
                    except ValueError:
                        flash('Letter rating must be a number.', 'error')
                        return redirect(url_for('reviewer.apps.review_application', app_id=app_id))

                    if not 1 <= letter_rating_value <= 5:
                        flash('Letter rating must be between 1 and 5.', 'error')
                        return redirect(url_for('reviewer.apps.review_application', app_id=app_id))

                is_generic_value = None
                if is_generic == 'Y':
                    is_generic_value = True
                elif is_generic == 'N':
                    is_generic_value = False

                is_credible_value = None
                if is_credible == 'Y':
                    is_credible_value = True
                elif is_credible == 'N':
                    is_credible_value = False

                cursor.execute(
                    '''
                    INSERT INTO review_reference_assessments (
                        review_id,
                        reference_id,
                        letter_rating,
                        is_generic,
                        is_credible
                    )
                    VALUES (%s, %s, %s, %s, %s)
                    ON DUPLICATE KEY UPDATE
                        letter_rating = VALUES(letter_rating),
                        is_generic = VALUES(is_generic),
                        is_credible = VALUES(is_credible)
                    ''',
                    (
                        assigned_review['review_id'],
                        reference_id,
                        letter_rating_value,
                        is_generic_value,
                        is_credible_value,
                    ),
                )

            cursor.execute(
                '''
                UPDATE reviews
                SET recommendation_code = %s,
                    recommended_advisor_id = %s,
                    comments = %s,
                    reject_reason_code = %s,
                    deficiency_courses = %s,
                    submitted_at = NOW()
                WHERE review_id = %s
                ''',
                (
                    recommendation_code,
                    recommended_advisor_id,
                    comments,
                    reject_reason_code,
                    deficiency_courses,
                    assigned_review['review_id'],
                ),
            )

            cursor.execute(
                '''
                SELECT review_id
                FROM reviews
                WHERE app_id = %s
                  AND submitted_at IS NULL
                LIMIT 1
                ''',
                (app_id,),
            )
            incomplete_review = cursor.fetchone()

            conn.commit()

            if not incomplete_review:
                flash(
                    'Review submitted successfully. All reviews are complete and the application is ready for a final decision.',
                    'success',
                )
            else:
                flash('Review submitted successfully.', 'success')

            return redirect(url_for('reviewer.apps.assigned_reviews'))

        return render_template(
            'reviewer/reviewapp.html',
            application=application,
            degrees=degrees,
            gre=gre,
            toefl=toefl,
            work_experience=work_experience,
            references=references,
            advisors=advisors,
            review=assigned_review,
        )

    except Exception:
        conn.rollback()
        flash('The review could not be processed. Please try again.', 'error')
        return redirect(url_for('reviewer.apps.assigned_reviews'))

    finally:
        conn.close()
