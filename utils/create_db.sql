SET FOREIGN_KEY_CHECKS = 0;

DROP TABLE IF EXISTS graduation_applications;
DROP TABLE IF EXISTS form1_courses;
DROP TABLE IF EXISTS form1;
DROP TABLE IF EXISTS advising_form_courses;
DROP TABLE IF EXISTS advising_form;
DROP TABLE IF EXISTS enrollment;
DROP TABLE IF EXISTS course_meetings;
DROP TABLE IF EXISTS course_offerings;
DROP TABLE IF EXISTS course_prerequisites;
DROP TABLE IF EXISTS program_required_courses;
DROP TABLE IF EXISTS courses;
DROP TABLE IF EXISTS alumni;
DROP TABLE IF EXISTS students;
DROP TABLE IF EXISTS faculty;
DROP TABLE IF EXISTS application_acceptances;
DROP TABLE IF EXISTS review_reference_assessments;
DROP TABLE IF EXISTS reviews;
DROP TABLE IF EXISTS application_decisions;
DROP TABLE IF EXISTS application_toefl_scores;
DROP TABLE IF EXISTS gre_scores;
DROP TABLE IF EXISTS transcripts;
DROP TABLE IF EXISTS application_references;
DROP TABLE IF EXISTS previous_degrees;
DROP TABLE IF EXISTS work_experiences;
DROP TABLE IF EXISTS applications;
DROP TABLE IF EXISTS addresses;
DROP TABLE IF EXISTS support_chat_messages;
DROP TABLE IF EXISTS support_chat_threads;
DROP TABLE IF EXISTS user_oauth_accounts;
DROP TABLE IF EXISTS persons;
DROP TABLE IF EXISTS user_roles;
DROP TABLE IF EXISTS users;
DROP TABLE IF EXISTS grades;
DROP TABLE IF EXISTS terms;
DROP TABLE IF EXISTS program_requirements;
DROP TABLE IF EXISTS programs;
DROP TABLE IF EXISTS departments;
DROP TABLE IF EXISTS roles;

SET FOREIGN_KEY_CHECKS = 1;

-- =============================================================
-- REFERENCE TABLES
-- =============================================================
CREATE TABLE roles (
    role_id INT AUTO_INCREMENT PRIMARY KEY,
    role_name VARCHAR(50) NOT NULL UNIQUE,
    CHECK (role_name IN ('ADMIN', 'GS', 'CAC', 'ADVISOR', 'REVIEWER', 'INSTRUCTOR', 
                         'APPLICANT', 'STUDENT', 'ALUMNI', 'REGISTRAR'))
);

INSERT IGNORE INTO roles (role_name) VALUES
    ('ADMIN'),
    ('GS'),
    ('CAC'),
    ('ADVISOR'),
    ('REVIEWER'),
    ('INSTRUCTOR'),
    ('APPLICANT'),
    ('STUDENT'),
    ('ALUMNI'),
    ('REGISTRAR');

CREATE TABLE departments (
    department_id INT AUTO_INCREMENT PRIMARY KEY,
    department_code VARCHAR(10) NOT NULL UNIQUE,
    department_name VARCHAR(100) NOT NULL,
    CONSTRAINT chk_departments_code CHECK (department_code IN ('CSCI', 'ECE', 'MATH'))
) ENGINE=InnoDB;

INSERT INTO departments (department_code, department_name) VALUES
('CSCI', 'Computer Science'),
('ECE', 'Electrical and Computer Engineering'),
('MATH', 'Mathematics');

CREATE TABLE programs (
    program_id INT AUTO_INCREMENT PRIMARY KEY,
    department_id INT NOT NULL,
    program_code VARCHAR(20) NOT NULL UNIQUE,
    program_name VARCHAR(255) NOT NULL,
    degree_level VARCHAR(10) NOT NULL,
    CONSTRAINT fk_programs_department FOREIGN KEY (department_id) REFERENCES departments(department_id),
    CONSTRAINT chk_programs_code CHECK (program_code IN ('MS', 'PHD')),
    CONSTRAINT chk_programs_level CHECK (degree_level IN ('Masters', 'Doctorate'))
) ENGINE=InnoDB;

INSERT INTO programs (department_id, program_code, program_name, degree_level)
SELECT d.department_id, 'MS', 'Master of Science', 'Masters'
FROM departments d WHERE d.department_code = 'CSCI';

INSERT INTO programs (department_id, program_code, program_name, degree_level)
SELECT d.department_id, 'PHD', 'Doctor of Philosophy', 'Doctorate'
FROM departments d WHERE d.department_code = 'CSCI';

CREATE TABLE program_requirements (
    requirement_id INT AUTO_INCREMENT PRIMARY KEY,
    program_id INT NOT NULL UNIQUE,
    min_gpa DECIMAL(3,2) NOT NULL,
    min_total_credits INT NOT NULL,
    max_non_cs_credits INT NOT NULL DEFAULT 0,
    max_grade_below_b INT NOT NULL,
    CONSTRAINT fk_program_requirements_program FOREIGN KEY (program_id) REFERENCES programs(program_id) ON DELETE CASCADE,
    CONSTRAINT chk_program_requirements_gpa CHECK (min_gpa BETWEEN 0.00 AND 4.00),
    CONSTRAINT chk_program_requirements_credits CHECK (min_total_credits > 0)
) ENGINE=InnoDB;

INSERT INTO program_requirements (program_id, min_gpa, min_total_credits, max_non_cs_credits, max_grade_below_b)
SELECT program_id, 3.00, 30, 6, 2 FROM programs WHERE program_code = 'MS';

INSERT INTO program_requirements (program_id, min_gpa, min_total_credits, max_non_cs_credits, max_grade_below_b)
SELECT program_id, 3.50, 36, 999, 1 FROM programs WHERE program_code = 'PHD';

CREATE TABLE terms (
    term_id INT AUTO_INCREMENT PRIMARY KEY,
    term_name VARCHAR(20) NOT NULL UNIQUE,
    term_sort_order TINYINT NOT NULL UNIQUE,
    CONSTRAINT chk_terms_name CHECK (term_name IN ('Spring', 'Summer', 'Fall'))
) ENGINE=InnoDB;

INSERT INTO terms (term_name, term_sort_order) VALUES
('Spring', 1),
('Summer', 2),
('Fall', 3);

CREATE TABLE grades (
    grade_id INT AUTO_INCREMENT PRIMARY KEY,
    grade_code VARCHAR(5) NOT NULL UNIQUE,
    grade_points DECIMAL(3,2) NULL,
    counts_toward_gpa BOOLEAN NOT NULL DEFAULT TRUE,
    counts_for_credit BOOLEAN NOT NULL DEFAULT TRUE,
    CONSTRAINT chk_grade_code CHECK (grade_code IN ('A', 'A-', 'B+', 'B', 'B-', 'C+', 'C', 'F', 'IP'))
) ENGINE=InnoDB;

INSERT INTO grades (grade_code, grade_points, counts_toward_gpa, counts_for_credit) VALUES
('A', 4.00, TRUE, TRUE),
('A-', 3.70, TRUE, TRUE),
('B+', 3.30, TRUE, TRUE),
('B', 3.00, TRUE, TRUE),
('B-', 2.70, TRUE, TRUE),
('C+', 2.30, TRUE, TRUE),
('C', 2.00, TRUE, TRUE),
('F', 0.00, TRUE, FALSE),
('IP', NULL, FALSE, FALSE);

-- =============================================================
-- AUTH + PERSON
-- =============================================================

CREATE TABLE users (
    user_id INT AUTO_INCREMENT PRIMARY KEY,
    username VARCHAR(100) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    last_login_at DATETIME NULL
) ENGINE=InnoDB;

CREATE TABLE user_roles (
    user_id INT NOT NULL,
    role_id INT NOT NULL,
    assigned_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (user_id, role_id),
    CONSTRAINT fk_user_roles_user FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE,
    CONSTRAINT fk_user_roles_role FOREIGN KEY (role_id) REFERENCES roles(role_id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE persons (
    person_id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT NOT NULL UNIQUE,
    first_name VARCHAR(100) NOT NULL,
    middle_name VARCHAR(100) NULL,
    last_name VARCHAR(100) NOT NULL,
    email VARCHAR(255) NOT NULL UNIQUE,
    phone VARCHAR(25) NULL,
    date_of_birth DATE NULL,
    ssn_hash VARCHAR(255) NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT fk_persons_user FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE addresses (
    address_id INT AUTO_INCREMENT PRIMARY KEY,
    person_id INT NOT NULL,
    line_one VARCHAR(255) NOT NULL,
    line_two VARCHAR(255) NULL,
    city VARCHAR(100) NOT NULL,
    state_region VARCHAR(100) NULL,
    postal_code VARCHAR(20) NOT NULL,
    country_code VARCHAR(10) NOT NULL DEFAULT 'US',
    is_primary BOOLEAN NOT NULL DEFAULT TRUE,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT fk_addresses_person FOREIGN KEY (person_id) REFERENCES persons(person_id) ON DELETE CASCADE,
    INDEX idx_addresses_person_primary (person_id, is_primary)
) ENGINE=InnoDB;

CREATE TABLE user_oauth_accounts (
    user_id INT NOT NULL,
    provider VARCHAR(20) NOT NULL,
    provider_user_id VARCHAR(255) NOT NULL,
    provider_email VARCHAR(255) NULL,
    linked_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (user_id, provider),
    CONSTRAINT fk_user_oauth_accounts_user FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE,
    UNIQUE KEY uniq_provider_identity (provider, provider_user_id),
    INDEX idx_user_oauth_accounts_provider_email (provider, provider_email)
) ENGINE=InnoDB;

CREATE TABLE support_chat_threads (
    thread_id INT AUTO_INCREMENT PRIMARY KEY,
    student_user_id INT NOT NULL,
    is_answered TINYINT(1) NOT NULL DEFAULT 0,
    answered_by_user_id INT NULL,
    answered_at DATETIME NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    last_message_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT fk_support_chat_threads_student FOREIGN KEY (student_user_id) REFERENCES users(user_id) ON DELETE CASCADE,
    CONSTRAINT fk_support_chat_threads_answered_by FOREIGN KEY (answered_by_user_id) REFERENCES users(user_id) ON DELETE SET NULL,
    INDEX idx_support_chat_threads_answered (is_answered, last_message_at),
    INDEX idx_support_chat_threads_student (student_user_id)
) ENGINE=InnoDB;

CREATE TABLE support_chat_messages (
    message_id INT AUTO_INCREMENT PRIMARY KEY,
    thread_id INT NOT NULL,
    sender_user_id INT NOT NULL,
    sender_role VARCHAR(20) NOT NULL,
    message_text TEXT NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_support_chat_messages_thread FOREIGN KEY (thread_id) REFERENCES support_chat_threads(thread_id) ON DELETE CASCADE,
    CONSTRAINT fk_support_chat_messages_sender FOREIGN KEY (sender_user_id) REFERENCES users(user_id) ON DELETE CASCADE,
    INDEX idx_support_chat_messages_thread_created (thread_id, created_at)
) ENGINE=InnoDB;

-- =============================================================
-- FACULTY / STUDENT / ALUMNI
-- =============================================================

CREATE TABLE faculty (
    faculty_id INT AUTO_INCREMENT PRIMARY KEY,
    person_id INT NOT NULL UNIQUE,
    department_id INT NOT NULL,
    CONSTRAINT fk_faculty_person FOREIGN KEY (person_id) REFERENCES persons(person_id) ON DELETE CASCADE,
    CONSTRAINT fk_faculty_department FOREIGN KEY (department_id) REFERENCES departments(department_id)
) ENGINE=InnoDB;

CREATE TABLE applications (
    app_id VARCHAR(50) PRIMARY KEY,
    person_id INT NOT NULL,
    program_id INT NOT NULL,
    semester VARCHAR(10) NOT NULL,
    app_year INT NOT NULL,
    workflow_status_code VARCHAR(30) NOT NULL,
    areas_of_interest VARCHAR(200) NULL,
    experience_summary TEXT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    submitted_at DATETIME NULL,
    review_ready_at DATETIME NULL,
    decision_at DATETIME NULL,
    CONSTRAINT fk_applications_person FOREIGN KEY (person_id) REFERENCES persons(person_id) ON DELETE CASCADE,
    CONSTRAINT fk_applications_program FOREIGN KEY (program_id) REFERENCES programs(program_id),
    CONSTRAINT chk_applications_semester CHECK (semester IN ('Spring', 'Fall')),
    CONSTRAINT chk_applications_workflow CHECK (workflow_status_code IN (
        'DRAFT', 'SUBMITTED', 'MATERIALS_PENDING', 'READY_FOR_REVIEW', 'UNDER_REVIEW',
        'DECISION_ACCEPTED', 'DECISION_REJECTED', 'OFFER_ACCEPTED', 'MATRICULATED', 'WITHDRAWN'
    )),
    UNIQUE KEY uq_applications_person_program_term (person_id, program_id, semester, app_year),
    INDEX idx_applications_search (program_id, semester, app_year, workflow_status_code),
    INDEX idx_applications_person (person_id)
) ENGINE=InnoDB;

CREATE TABLE students (
    student_id INT AUTO_INCREMENT PRIMARY KEY,
    person_id INT NOT NULL UNIQUE,
    program_id INT NOT NULL,
    admit_app_id VARCHAR(50) NULL UNIQUE,
    advisor_id INT NULL,
    advising_hold_active BOOLEAN NOT NULL DEFAULT TRUE,
    first_registration_term_id INT NULL,
    first_registration_year INT NULL,
    current_status VARCHAR(20) NOT NULL DEFAULT 'ACTIVE',
    matriculated_at DATETIME NULL DEFAULT CURRENT_TIMESTAMP,
    advising_hold_lifted_at DATETIME NULL,
    CONSTRAINT fk_students_person FOREIGN KEY (person_id) REFERENCES persons(person_id) ON DELETE CASCADE,
    CONSTRAINT fk_students_program FOREIGN KEY (program_id) REFERENCES programs(program_id),
    CONSTRAINT fk_students_application FOREIGN KEY (admit_app_id) REFERENCES applications(app_id),
    CONSTRAINT fk_students_advisor FOREIGN KEY (advisor_id) REFERENCES faculty(faculty_id),
    CONSTRAINT fk_students_first_term FOREIGN KEY (first_registration_term_id) REFERENCES terms(term_id),
    CONSTRAINT chk_students_status CHECK (current_status IN ('ACTIVE', 'CLEARED_FOR_GRADUATION', 'ALUMNI')),
    INDEX idx_students_program (program_id),
    INDEX idx_students_advisor (advisor_id),
    INDEX idx_students_status (current_status)
) ENGINE=InnoDB;

CREATE TABLE alumni (
    alumni_id INT AUTO_INCREMENT PRIMARY KEY,
    student_id INT NOT NULL UNIQUE,
    graduation_term_id INT NOT NULL,
    graduation_year INT NOT NULL,
    final_gpa DECIMAL(3,2) NOT NULL,
    graduated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_alumni_student FOREIGN KEY (student_id) REFERENCES students(student_id),
    CONSTRAINT fk_alumni_term FOREIGN KEY (graduation_term_id) REFERENCES terms(term_id)
) ENGINE=InnoDB;

-- =============================================================
-- APPLICATION DETAILS
-- =============================================================

CREATE TABLE work_experiences (
    work_experience_id VARCHAR(50) PRIMARY KEY,
    app_id VARCHAR(50) NOT NULL,
    sort_order INT NOT NULL,
    employer_name VARCHAR(100) NULL,
    job_title VARCHAR(100) NULL,
    description TEXT NULL,
    start_date DATE NULL,
    end_date DATE NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_work_experiences_application FOREIGN KEY (app_id) REFERENCES applications(app_id) ON DELETE CASCADE,
    UNIQUE KEY uq_work_experiences_order (app_id, sort_order)
) ENGINE=InnoDB;

CREATE TABLE previous_degrees (
    degree_id VARCHAR(50) PRIMARY KEY,
    app_id VARCHAR(50) NOT NULL,
    degree_order INT NOT NULL,
    degree_type VARCHAR(20) NOT NULL,
    degree_year INT NOT NULL,
    degree_gpa DECIMAL(3,2) NULL,
    university_name VARCHAR(100) NOT NULL,
    major_name VARCHAR(100) NOT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_previous_degrees_application FOREIGN KEY (app_id) REFERENCES applications(app_id) ON DELETE CASCADE,
    CONSTRAINT chk_previous_degrees_order CHECK (degree_order IN (1, 2)),
    CONSTRAINT chk_previous_degrees_type CHECK (degree_type IN ('BS', 'BA', 'MS')),
    CONSTRAINT chk_previous_degrees_gpa CHECK (degree_gpa IS NULL OR degree_gpa BETWEEN 0.00 AND 4.00),
    UNIQUE KEY uq_previous_degrees_order (app_id, degree_order)
) ENGINE=InnoDB;

CREATE TABLE application_references (
    reference_id VARCHAR(50) PRIMARY KEY,
    app_id VARCHAR(50) NOT NULL,
    slot_no INT NOT NULL,
    ref_first_name VARCHAR(50) NOT NULL,
    ref_last_name VARCHAR(50) NOT NULL,
    ref_email VARCHAR(100) NOT NULL,
    ref_phone VARCHAR(50) NULL,
    ref_affiliation VARCHAR(100) NOT NULL,
    ref_title VARCHAR(100) NOT NULL,
    submission_token VARCHAR(100) NOT NULL UNIQUE,
    letter_text TEXT NULL,
    status_code VARCHAR(20) NOT NULL DEFAULT 'REQUESTED',
    requested_at DATETIME NULL,
    submitted_at DATETIME NULL,
    CONSTRAINT fk_application_references_application FOREIGN KEY (app_id) REFERENCES applications(app_id) ON DELETE CASCADE,
    CONSTRAINT chk_application_references_slot CHECK (slot_no BETWEEN 1 AND 3),
    CONSTRAINT chk_application_references_status CHECK (status_code IN ('REQUESTED', 'SUBMITTED')),
    CONSTRAINT chk_application_references_letter CHECK (status_code <> 'SUBMITTED' OR letter_text IS NOT NULL),
    UNIQUE KEY uq_application_references_slot (app_id, slot_no),
    INDEX idx_application_references_app_status (app_id, status_code)
) ENGINE=InnoDB;

CREATE TABLE transcripts (
    transcript_id VARCHAR(50) PRIMARY KEY,
    app_id VARCHAR(50) NOT NULL,
    degree_id VARCHAR(50) NOT NULL,
    method_code VARCHAR(20) NOT NULL,
    status_code VARCHAR(20) NOT NULL DEFAULT 'PENDING',
    registrar_url VARCHAR(255) NULL,
    mailed_sent_at DATETIME NULL,
    received_at DATETIME NULL,
    CONSTRAINT fk_transcripts_application FOREIGN KEY (app_id) REFERENCES applications(app_id) ON DELETE CASCADE,
    CONSTRAINT fk_transcripts_degree FOREIGN KEY (degree_id) REFERENCES previous_degrees(degree_id) ON DELETE CASCADE,
    CONSTRAINT chk_transcripts_method CHECK (method_code IN ('MAIL', 'ONLINE')),
    CONSTRAINT chk_transcripts_status CHECK (status_code IN ('PENDING', 'RECEIVED')),
    CONSTRAINT chk_transcripts_online_url CHECK (method_code <> 'ONLINE' OR registrar_url IS NOT NULL),
    CONSTRAINT chk_transcripts_received_date CHECK (status_code <> 'RECEIVED' OR received_at IS NOT NULL),
    UNIQUE KEY uq_transcripts_app_degree (app_id, degree_id),
    INDEX idx_transcripts_app_status (app_id, status_code)
) ENGINE=InnoDB;

CREATE TABLE gre_scores (
    app_id VARCHAR(50) PRIMARY KEY,
    verbal INT NULL,
    quantitative INT NULL,
    total INT NULL,
    subject_score INT NULL,
    subject_name VARCHAR(50) NULL,
    exam_date DATE NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_gre_scores_application FOREIGN KEY (app_id) REFERENCES applications(app_id) ON DELETE CASCADE,
    CONSTRAINT chk_gre_scores_verbal CHECK (verbal IS NULL OR verbal BETWEEN 130 AND 170),
    CONSTRAINT chk_gre_scores_quant CHECK (quantitative IS NULL OR quantitative BETWEEN 130 AND 170),
    CONSTRAINT chk_gre_scores_total CHECK (total IS NULL OR total = verbal + quantitative),
    CONSTRAINT chk_gre_scores_subject CHECK (
        (subject_name IS NULL AND subject_score IS NULL) OR
        (subject_name IS NOT NULL AND subject_score IS NOT NULL)
    )
) ENGINE=InnoDB;

CREATE TABLE application_toefl_scores (
    app_id VARCHAR(50) PRIMARY KEY,
    total_score INT NULL,
    exam_date DATE NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_application_toefl_scores_application FOREIGN KEY (app_id) REFERENCES applications(app_id) ON DELETE CASCADE,
    CONSTRAINT chk_application_toefl_scores_total CHECK (total_score IS NULL OR total_score BETWEEN 0 AND 120)
) ENGINE=InnoDB;

CREATE TABLE reviews (
    review_id VARCHAR(50) PRIMARY KEY,
    app_id VARCHAR(50) NOT NULL,
    reviewer_id INT NOT NULL,
    recommendation_code VARCHAR(30) NULL,
    recommended_advisor_id INT NULL,
    comments VARCHAR(500) NULL,
    reject_reason_code CHAR(1) NULL,
    deficiency_courses VARCHAR(200) NULL,
    assigned_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    submitted_at DATETIME NULL,
    CONSTRAINT fk_reviews_application FOREIGN KEY (app_id) REFERENCES applications(app_id) ON DELETE CASCADE,
    CONSTRAINT fk_reviews_reviewer FOREIGN KEY (reviewer_id) REFERENCES faculty(faculty_id),
    CONSTRAINT fk_reviews_recommended_advisor FOREIGN KEY (recommended_advisor_id) REFERENCES faculty(faculty_id),
    CONSTRAINT chk_reviews_recommendation CHECK (recommendation_code IN ('REJECT', 'BORDERLINE', 'ADMIT_NO_AID', 'ADMIT_WITH_AID')),
    CONSTRAINT chk_reviews_reject_reason CHECK (
        reject_reason_code IS NULL OR reject_reason_code IN ('A', 'B', 'C', 'D', 'E')
    ),
    CONSTRAINT chk_reviews_reject_dependency CHECK (recommendation_code <> 'REJECT' OR reject_reason_code IS NOT NULL),
    UNIQUE KEY uq_reviews_app_reviewer (app_id, reviewer_id),
    INDEX idx_reviews_app (app_id),
    INDEX idx_reviews_reviewer (reviewer_id)
) ENGINE=InnoDB;

CREATE TABLE review_reference_assessments (
    review_id VARCHAR(50) NOT NULL,
    reference_id VARCHAR(50) NOT NULL,
    letter_rating INT NULL,
    is_generic BOOLEAN NULL,
    is_credible BOOLEAN NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (review_id, reference_id),
    CONSTRAINT fk_review_reference_assessments_review FOREIGN KEY (review_id) REFERENCES reviews(review_id) ON DELETE CASCADE,
    CONSTRAINT fk_review_reference_assessments_reference FOREIGN KEY (reference_id) REFERENCES application_references(reference_id) ON DELETE CASCADE,
    CONSTRAINT chk_review_reference_assessments_rating CHECK (letter_rating IS NULL OR letter_rating BETWEEN 1 AND 5)
) ENGINE=InnoDB;

CREATE TABLE application_decisions (
    app_id VARCHAR(50) PRIMARY KEY,
    decision_code VARCHAR(30) NOT NULL,
    decided_by_user_id INT NOT NULL,
    internal_note TEXT NULL,
    decision_at DATETIME NOT NULL,
    CONSTRAINT fk_application_decisions_application FOREIGN KEY (app_id) REFERENCES applications(app_id) ON DELETE CASCADE,
    CONSTRAINT fk_application_decisions_user FOREIGN KEY (decided_by_user_id) REFERENCES users(user_id),
    CONSTRAINT chk_application_decisions_code CHECK (decision_code IN ('ADMIT', 'ADMIT_WITH_AID', 'REJECT'))
) ENGINE=InnoDB;

CREATE TABLE application_acceptances (
    app_id VARCHAR(50) PRIMARY KEY,
    accepted_at DATETIME NULL,
    deposit_received_at DATETIME NULL,
    matriculated_by_user_id INT NULL,
    matriculated_at DATETIME NULL,
    CONSTRAINT fk_application_acceptances_application FOREIGN KEY (app_id) REFERENCES applications(app_id) ON DELETE CASCADE,
    CONSTRAINT fk_application_acceptances_user FOREIGN KEY (matriculated_by_user_id) REFERENCES users(user_id),
    CONSTRAINT chk_application_acceptances_deposit CHECK (deposit_received_at IS NULL OR accepted_at IS NOT NULL),
    CONSTRAINT chk_application_acceptances_matriculation CHECK (matriculated_at IS NULL OR (accepted_at IS NOT NULL AND deposit_received_at IS NOT NULL))
) ENGINE=InnoDB;

-- =============================================================
-- COURSES / REGISTRATION
-- =============================================================

CREATE TABLE courses (
    course_id INT AUTO_INCREMENT PRIMARY KEY,
    department_id INT NOT NULL,
    course_number VARCHAR(10) NOT NULL,
    title VARCHAR(255) NOT NULL,
    credit_hours INT NOT NULL,
    description TEXT NULL,
    CONSTRAINT fk_courses_department FOREIGN KEY (department_id) REFERENCES departments(department_id),
    CONSTRAINT chk_courses_credits CHECK (credit_hours > 0),
    UNIQUE KEY uq_courses_department_number (department_id, course_number)
) ENGINE=InnoDB;

CREATE TABLE program_required_courses (
    program_id INT NOT NULL,
    course_id INT NOT NULL,
    PRIMARY KEY (program_id, course_id),
    CONSTRAINT fk_program_required_courses_program FOREIGN KEY (program_id) REFERENCES programs(program_id) ON DELETE CASCADE,
    CONSTRAINT fk_program_required_courses_course FOREIGN KEY (course_id) REFERENCES courses(course_id) ON DELETE CASCADE
) ENGINE=InnoDB;

INSERT IGNORE INTO program_required_courses (program_id, course_id)
SELECT prog.program_id, c.course_id
FROM programs prog
JOIN courses c ON c.department_id = (SELECT department_id FROM departments WHERE department_code = 'CSCI')
WHERE prog.program_code = 'MS' AND c.course_number IN ('6212', '6221', '6461');

CREATE TABLE course_prerequisites (
    course_id INT NOT NULL,
    prerequisite_course_id INT NOT NULL,
    PRIMARY KEY (course_id, prerequisite_course_id),
    CONSTRAINT fk_course_prerequisites_course FOREIGN KEY (course_id) REFERENCES courses(course_id) ON DELETE CASCADE,
    CONSTRAINT fk_course_prerequisites_prereq FOREIGN KEY (prerequisite_course_id) REFERENCES courses(course_id) ON DELETE CASCADE,
    CONSTRAINT chk_course_prerequisites_self CHECK (course_id <> prerequisite_course_id),
    INDEX idx_course_prerequisites_course (course_id)
) ENGINE=InnoDB;

CREATE TABLE course_offerings (
    offering_id INT AUTO_INCREMENT PRIMARY KEY,
    course_id INT NOT NULL,
    term_id INT NOT NULL,
    year INT NOT NULL,
    section_number INT NOT NULL DEFAULT 1,
    instructor_id INT NULL,
    room_code VARCHAR(50) NULL,
    capacity INT NOT NULL DEFAULT 30,
    is_open BOOLEAN NOT NULL DEFAULT TRUE,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_course_offerings_course FOREIGN KEY (course_id) REFERENCES courses(course_id) ON DELETE CASCADE,
    CONSTRAINT fk_course_offerings_term FOREIGN KEY (term_id) REFERENCES terms(term_id),
    CONSTRAINT fk_course_offerings_instructor FOREIGN KEY (instructor_id) REFERENCES faculty(faculty_id),
    CONSTRAINT chk_course_offerings_year CHECK (year BETWEEN 2000 AND 2100),
    CONSTRAINT chk_course_offerings_capacity CHECK (capacity > 0),
    UNIQUE KEY uq_course_offerings_unique_section (course_id, term_id, year, section_number),
    INDEX idx_course_offerings_term_year (term_id, year),
    INDEX idx_course_offerings_instructor (instructor_id)
) ENGINE=InnoDB;

CREATE TABLE course_meetings (
    meeting_id INT AUTO_INCREMENT PRIMARY KEY,
    offering_id INT NOT NULL,
    day_code VARCHAR(1) NOT NULL,
    start_time TIME NOT NULL,
    end_time TIME NOT NULL,
    CONSTRAINT fk_course_meetings_offering FOREIGN KEY (offering_id) REFERENCES course_offerings(offering_id) ON DELETE CASCADE,
    CONSTRAINT chk_course_meetings_day CHECK (day_code IN ('M', 'T', 'W', 'R', 'F')),
    CONSTRAINT chk_course_meetings_time CHECK (end_time > start_time),
    UNIQUE KEY uq_course_meetings_unique_slot (offering_id, day_code, start_time, end_time),
    INDEX idx_course_meetings_offering_day (offering_id, day_code)
) ENGINE=InnoDB;

CREATE TABLE enrollment (
    enrollment_id INT AUTO_INCREMENT PRIMARY KEY,
    student_id INT NOT NULL,
    offering_id INT NOT NULL,
    grade_id INT NOT NULL,
    enrolled_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    grade_submitted_at DATETIME NULL,
    CONSTRAINT fk_enrollment_student FOREIGN KEY (student_id) REFERENCES students(student_id) ON DELETE CASCADE,
    CONSTRAINT fk_enrollment_offering FOREIGN KEY (offering_id) REFERENCES course_offerings(offering_id) ON DELETE CASCADE,
    CONSTRAINT fk_enrollment_grade FOREIGN KEY (grade_id) REFERENCES grades(grade_id),
    UNIQUE KEY uq_enrollment_student_offering (student_id, offering_id),
    INDEX idx_enrollment_student (student_id),
    INDEX idx_enrollment_offering (offering_id)
) ENGINE=InnoDB;

-- =============================================================
-- ADVISING / FORM 1 / GRADUATION
-- =============================================================

CREATE TABLE advising_form (
    advising_form_id INT AUTO_INCREMENT PRIMARY KEY,
    student_id INT NOT NULL,
    term_id INT NOT NULL,
    year INT NOT NULL,
    advisor_decision VARCHAR(20) NOT NULL DEFAULT 'PENDING',
    advisor_approved_by_faculty_id INT NULL,
    submitted_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    advisor_reviewed_at DATETIME NULL,
    CONSTRAINT fk_advising_form_student FOREIGN KEY (student_id) REFERENCES students(student_id) ON DELETE CASCADE,
    CONSTRAINT fk_advising_form_term FOREIGN KEY (term_id) REFERENCES terms(term_id),
    CONSTRAINT fk_advising_form_approver FOREIGN KEY (advisor_approved_by_faculty_id) REFERENCES faculty(faculty_id),
    CONSTRAINT chk_advising_form_decision CHECK (advisor_decision IN ('PENDING', 'APPROVED', 'REJECTED')),
    UNIQUE KEY uq_advising_form_student_term (student_id, term_id, year),
    INDEX idx_advising_form_student (student_id)
) ENGINE=InnoDB;

CREATE TABLE advising_form_courses (
    advising_form_id INT NOT NULL,
    course_id INT NOT NULL,
    PRIMARY KEY (advising_form_id, course_id),
    CONSTRAINT fk_advising_form_courses_form FOREIGN KEY (advising_form_id) REFERENCES advising_form(advising_form_id) ON DELETE CASCADE,
    CONSTRAINT fk_advising_form_courses_course FOREIGN KEY (course_id) REFERENCES courses(course_id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE form1 (
    form1_id INT AUTO_INCREMENT PRIMARY KEY,
    student_id INT NOT NULL,
    audit_result VARCHAR(20) NOT NULL DEFAULT 'PENDING',
    advisor_decision VARCHAR(20) NOT NULL DEFAULT 'PENDING',
    submitted_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    audit_performed_at DATETIME NULL,
    advisor_decision_at DATETIME NULL,
    CONSTRAINT fk_form1_student FOREIGN KEY (student_id) REFERENCES students(student_id) ON DELETE CASCADE,
    CONSTRAINT chk_form1_audit_result CHECK (audit_result IN ('PENDING', 'APPROVED', 'REJECTED')),
    CONSTRAINT chk_form1_advisor_decision CHECK (advisor_decision IN ('PENDING', 'APPROVED', 'REJECTED')),
    UNIQUE KEY uq_form1_student (student_id)
) ENGINE=InnoDB;

CREATE TABLE form1_courses (
    form1_id INT NOT NULL,
    course_id INT NOT NULL,
    PRIMARY KEY (form1_id, course_id),
    CONSTRAINT fk_form1_courses_form FOREIGN KEY (form1_id) REFERENCES form1(form1_id) ON DELETE CASCADE,
    CONSTRAINT fk_form1_courses_course FOREIGN KEY (course_id) REFERENCES courses(course_id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE graduation_applications (
    graduation_application_id INT AUTO_INCREMENT PRIMARY KEY,
    student_id INT NOT NULL,
    form1_id INT NOT NULL,
    graduation_term_id INT NOT NULL,
    graduation_year INT NOT NULL,
    audit_result VARCHAR(20) NOT NULL DEFAULT 'PENDING',
    gs_decision VARCHAR(20) NOT NULL DEFAULT 'PENDING',
    submitted_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    audit_performed_at DATETIME NULL,
    gs_decision_at DATETIME NULL,
    cleared_at DATETIME NULL,
    CONSTRAINT fk_graduation_applications_student FOREIGN KEY (student_id) REFERENCES students(student_id),
    CONSTRAINT fk_graduation_applications_form1 FOREIGN KEY (form1_id) REFERENCES form1(form1_id),
    CONSTRAINT fk_graduation_applications_term FOREIGN KEY (graduation_term_id) REFERENCES terms(term_id),
    CONSTRAINT chk_graduation_applications_audit CHECK (audit_result IN ('PENDING', 'APPROVED', 'REJECTED')),
    CONSTRAINT chk_graduation_applications_gs CHECK (gs_decision IN ('PENDING', 'APPROVED', 'REJECTED')),
    INDEX idx_graduation_applications_student (student_id),
    INDEX idx_graduation_applications_term_year (graduation_term_id, graduation_year)
) ENGINE=InnoDB;

-- =============================================================
-- SEED USERS
-- =============================================================

-- Test Admin
INSERT INTO users (user_id, username, password_hash, is_active)
VALUES (10000000, 'admin', '$2b$12$z6a5mxuWuIosWjIXeOrCVuV8j9HfBjQxqnVKSisXC6yDJbmaoPgtm', TRUE); -- admin123

INSERT IGNORE INTO user_roles (user_id, role_id)
SELECT u.user_id, r.role_id
FROM users u, roles r
WHERE u.username = 'admin' AND r.role_name = 'ADMIN';

INSERT INTO persons (user_id, first_name, last_name, email)
SELECT user_id, 'Admin', 'Admin', 'admin@test.edu' FROM users WHERE username = 'admin';

-- Test Student
INSERT INTO users (user_id, username, password_hash, is_active)
VALUES (10000001, 'student', '$2b$12$P3Yr7nKrAcUW8pZyE1VE4.yD21aV7W4Ky9e7AZEGKQM5LLg3enxLm', TRUE); -- student123

INSERT IGNORE INTO user_roles (user_id, role_id)
SELECT u.user_id, r.role_id
FROM users u, roles r
WHERE u.username = 'student' AND r.role_name = 'STUDENT';

INSERT INTO persons (user_id, first_name, last_name, email)
SELECT user_id, 'Student', 'Student', 'john.smith@test.edu' FROM users WHERE username = 'student';

INSERT INTO students (person_id, program_id, first_registration_term_id, first_registration_year)
SELECT p.person_id, prog.program_id, t.term_id, 2024
FROM persons p
JOIN users u ON p.user_id = u.user_id
JOIN programs prog ON prog.program_code = 'MS'
JOIN terms t ON t.term_name = 'Spring'
WHERE u.username = 'student';

-- Enrollment for student
INSERT INTO enrollment (student_id, offering_id, grade_id, grade_submitted_at)
SELECT s.student_id, co.offering_id, g.grade_id, NOW()
FROM students s
JOIN persons p ON s.person_id = p.person_id
JOIN users u ON p.user_id = u.user_id
JOIN courses c ON c.course_number IN ('6212', '6220', '6221', '6232', '6233', '6241', '6242', '6246', '6251', '6254', '6461')
JOIN departments d ON c.department_id = d.department_id AND d.department_code = 'CSCI'
JOIN course_offerings co ON co.course_id = c.course_id AND co.term_id = (SELECT term_id FROM terms WHERE term_name = 'Spring') AND co.year = 2024
JOIN grades g ON g.grade_code = 'A'
WHERE u.username = 'student'
ON DUPLICATE KEY UPDATE grade_id = VALUES(grade_id), grade_submitted_at = VALUES(grade_submitted_at);

INSERT INTO enrollment (student_id, offering_id, grade_id, grade_submitted_at)
SELECT s.student_id, co.offering_id, g.grade_id, NOW()
FROM students s
JOIN persons p ON s.person_id = p.person_id
JOIN users u ON p.user_id = u.user_id
JOIN courses c ON c.course_number = '6241' AND c.department_id = (SELECT department_id FROM departments WHERE department_code = 'ECE')
JOIN course_offerings co ON co.course_id = c.course_id AND co.term_id = (SELECT term_id FROM terms WHERE term_name = 'Spring') AND co.year = 2024
JOIN grades g ON g.grade_code = 'A'
WHERE u.username = 'student'
ON DUPLICATE KEY UPDATE grade_id = VALUES(grade_id), grade_submitted_at = VALUES(grade_submitted_at);

-- Test Advisor
INSERT INTO users (user_id, username, password_hash, is_active)
VALUES (10000002, 'advisor', '$2b$12$n5/s6jyF6.tXfnGJRG7UNeDDZ3fgHWBUwDznBg4uPd8m4wcmeRlQC', TRUE); -- advisor123

INSERT IGNORE INTO user_roles (user_id, role_id)
SELECT u.user_id, r.role_id
FROM users u, roles r
WHERE u.username = 'advisor' AND r.role_name = 'ADVISOR';

INSERT INTO persons (user_id, first_name, last_name, email)
SELECT user_id, 'Advisor', 'Advisor', 'jane.advisor@test.edu' FROM users WHERE username = 'advisor';

INSERT INTO faculty (person_id, department_id)
SELECT p.person_id, d.department_id
FROM persons p
JOIN users u ON p.user_id = u.user_id
JOIN departments d ON d.department_code = 'CSCI'
WHERE u.username = 'advisor';

-- Test GS
INSERT INTO users (user_id, username, password_hash, is_active)
VALUES (10000003, 'gs', '$2b$12$exCwPEbGVo.LhnCTzwg7wuWNltnspdUHZrXwMLVSwpP2TnFS8pG2S', TRUE); -- gs123

INSERT IGNORE INTO user_roles (user_id, role_id)
SELECT u.user_id, r.role_id
FROM users u, roles r
WHERE u.username = 'gs' AND r.role_name = 'GS';

INSERT INTO persons (user_id, first_name, last_name, email)
SELECT user_id, 'GS', 'GS', 'gs@test.edu' FROM users WHERE username = 'gs';

INSERT INTO faculty (person_id, department_id)
SELECT p.person_id, d.department_id
FROM persons p
JOIN users u ON p.user_id = u.user_id
JOIN departments d ON d.department_code = 'CSCI'
WHERE u.username = 'gs';


-- Test Registrar
INSERT INTO users (user_id, username, password_hash, is_active)
VALUES (10000004, 'registrar', 'seed', TRUE); -- replaced by create_db.py reseed_users_with_peppered_hashes

INSERT IGNORE INTO user_roles (user_id, role_id)
SELECT u.user_id, r.role_id
FROM users u, roles r
WHERE u.username = 'registrar' AND r.role_name = 'REGISTRAR';

INSERT INTO persons (user_id, first_name, last_name, email)
SELECT user_id, 'Registrar', 'Registrar', 'registrar@test.edu' FROM users WHERE username = 'registrar';

-- Test CAC
INSERT INTO users (user_id, username, password_hash, is_active)
VALUES (10000005, 'cac', '$2b$12$.nCe./WC7/cbaQAMFS51FOR03sd0II.gOhFqTyEJVhFBC9u4feymK', TRUE); -- cac123

INSERT IGNORE INTO user_roles (user_id, role_id)
SELECT u.user_id, r.role_id
FROM users u, roles r
WHERE u.username = 'cac' AND r.role_name = 'CAC';

INSERT INTO persons (user_id, first_name, last_name, email)
SELECT user_id, 'CAC', 'CAC', 'cac@test.edu' FROM users WHERE username = 'cac';

INSERT INTO faculty (person_id, department_id)
SELECT p.person_id, d.department_id
FROM persons p
JOIN users u ON p.user_id = u.user_id
JOIN departments d ON d.department_code = 'CSCI'
WHERE u.username = 'cac';

-- =============================================================
-- COURSE CATALOG
-- =============================================================

INSERT IGNORE INTO courses (department_id, course_number, title, credit_hours)
SELECT d.department_id, c.course_number, c.title, c.credit_hours
FROM (
    SELECT 'CSCI' AS dept_code, '6221' AS course_number, 'SW Paradigms' AS title, 3 AS credit_hours
    UNION ALL SELECT 'CSCI', '6461', 'Computer Architecture', 3
    UNION ALL SELECT 'CSCI', '6212', 'Algorithms', 3
    UNION ALL SELECT 'CSCI', '6220', 'Machine Learning', 3
    UNION ALL SELECT 'CSCI', '6232', 'Networks 1', 3
    UNION ALL SELECT 'CSCI', '6233', 'Networks 2', 3
    UNION ALL SELECT 'CSCI', '6241', 'Database 1', 3
    UNION ALL SELECT 'CSCI', '6242', 'Database 2', 3
    UNION ALL SELECT 'CSCI', '6246', 'Compilers', 3
    UNION ALL SELECT 'CSCI', '6260', 'Multimedia', 3
    UNION ALL SELECT 'CSCI', '6251', 'Cloud Computing', 3
    UNION ALL SELECT 'CSCI', '6254', 'SW Engineering', 3
    UNION ALL SELECT 'CSCI', '6262', 'Graphics 1', 3
    UNION ALL SELECT 'CSCI', '6283', 'Security 1', 3
    UNION ALL SELECT 'CSCI', '6284', 'Cryptography', 3
    UNION ALL SELECT 'CSCI', '6286', 'Network Security', 3
    UNION ALL SELECT 'CSCI', '6325', 'Algorithms 2', 3
    UNION ALL SELECT 'CSCI', '6339', 'Embedded Systems', 3
    UNION ALL SELECT 'CSCI', '6384', 'Cryptography 2', 3
    UNION ALL SELECT 'ECE', '6241', 'Communication Theory', 3
    UNION ALL SELECT 'ECE', '6242', 'Information Theory', 2
    UNION ALL SELECT 'MATH', '6210', 'Logic', 2
) c
JOIN departments d ON d.department_code = c.dept_code;

-- =============================================================
-- COURSE PREREQUISITES
-- =============================================================

INSERT IGNORE INTO course_prerequisites (course_id, prerequisite_course_id)
SELECT c1.course_id, c2.course_id
FROM courses c1
JOIN courses c2 ON c1.department_id = c2.department_id
JOIN (
    SELECT 'CSCI' AS dept_code, '6233' AS course_number, '6232' AS prereq_number
    UNION ALL SELECT 'CSCI', '6242', '6241'
    UNION ALL SELECT 'CSCI', '6246', '6461'
    UNION ALL SELECT 'CSCI', '6246', '6212'
    UNION ALL SELECT 'CSCI', '6251', '6461'
    UNION ALL SELECT 'CSCI', '6254', '6221'
    UNION ALL SELECT 'CSCI', '6283', '6212'
    UNION ALL SELECT 'CSCI', '6284', '6212'
    UNION ALL SELECT 'CSCI', '6286', '6283'
    UNION ALL SELECT 'CSCI', '6286', '6232'
    UNION ALL SELECT 'CSCI', '6325', '6212'
    UNION ALL SELECT 'CSCI', '6339', '6461'
    UNION ALL SELECT 'CSCI', '6339', '6212'
    UNION ALL SELECT 'CSCI', '6384', '6284'
) p ON p.dept_code = 'CSCI'
WHERE c1.course_number = p.course_number AND c2.course_number = p.prereq_number;

-- =============================================================
-- COURSE SCHEDULE 
-- =============================================================

-- Create course offerings for Spring and Fall 2024
INSERT INTO course_offerings (course_id, term_id, year, section_number, capacity)
SELECT c.course_id, t.term_id, 2024, 1, 30
FROM courses c
JOIN departments d ON c.department_id = d.department_id
JOIN terms t ON t.term_name IN ('Spring', 'Fall')
JOIN (
    SELECT 'CSCI' AS dept_code, '6221' AS course_number
    UNION ALL SELECT 'CSCI', '6461'
    UNION ALL SELECT 'CSCI', '6212'
    UNION ALL SELECT 'CSCI', '6232'
    UNION ALL SELECT 'CSCI', '6233'
    UNION ALL SELECT 'CSCI', '6241'
    UNION ALL SELECT 'CSCI', '6242'
    UNION ALL SELECT 'CSCI', '6246'
    UNION ALL SELECT 'CSCI', '6251'
    UNION ALL SELECT 'CSCI', '6254'
    UNION ALL SELECT 'CSCI', '6260'
    UNION ALL SELECT 'CSCI', '6262'
    UNION ALL SELECT 'CSCI', '6283'
    UNION ALL SELECT 'CSCI', '6284'
    UNION ALL SELECT 'CSCI', '6286'
    UNION ALL SELECT 'CSCI', '6384'
    UNION ALL SELECT 'CSCI', '6339'
    UNION ALL SELECT 'ECE', '6241'
    UNION ALL SELECT 'ECE', '6242'
    UNION ALL SELECT 'MATH', '6210'
) sched ON sched.dept_code = d.department_code AND sched.course_number = c.course_number;

-- Add course meetings for both Spring and Fall 2024
INSERT INTO course_meetings (offering_id, day_code, start_time, end_time)
SELECT co.offering_id, sched.day_code, sched.start_time, sched.end_time
FROM course_offerings co
JOIN courses c ON co.course_id = c.course_id
JOIN departments d ON c.department_id = d.department_id
JOIN (
    SELECT 'CSCI' AS dept_code, '6221' AS course_number, 'M' AS day_code, '15:00:00' AS start_time, '17:30:00' AS end_time
    UNION ALL SELECT 'CSCI', '6461', 'T', '15:00:00', '17:30:00'
    UNION ALL SELECT 'CSCI', '6212', 'W', '15:00:00', '17:30:00'
    UNION ALL SELECT 'CSCI', '6232', 'M', '18:00:00', '20:30:00'
    UNION ALL SELECT 'CSCI', '6233', 'T', '18:00:00', '20:30:00'
    UNION ALL SELECT 'CSCI', '6241', 'W', '18:00:00', '20:30:00'
    UNION ALL SELECT 'CSCI', '6242', 'R', '18:00:00', '20:30:00'
    UNION ALL SELECT 'CSCI', '6246', 'T', '15:00:00', '17:30:00'
    UNION ALL SELECT 'CSCI', '6251', 'M', '18:00:00', '20:30:00'
    UNION ALL SELECT 'CSCI', '6254', 'M', '15:30:00', '18:00:00'
    UNION ALL SELECT 'CSCI', '6260', 'R', '18:00:00', '20:30:00'
    UNION ALL SELECT 'CSCI', '6262', 'W', '18:00:00', '20:30:00'
    UNION ALL SELECT 'CSCI', '6283', 'T', '18:00:00', '20:30:00'
    UNION ALL SELECT 'CSCI', '6284', 'M', '18:00:00', '20:30:00'
    UNION ALL SELECT 'CSCI', '6286', 'W', '18:00:00', '20:30:00'
    UNION ALL SELECT 'CSCI', '6384', 'W', '15:00:00', '17:30:00'
    UNION ALL SELECT 'CSCI', '6339', 'R', '16:00:00', '18:30:00'
    UNION ALL SELECT 'ECE', '6241', 'M', '18:00:00', '20:30:00'
    UNION ALL SELECT 'ECE', '6242', 'T', '18:00:00', '20:30:00'
    UNION ALL SELECT 'MATH', '6210', 'W', '18:00:00', '20:30:00'
) sched ON sched.dept_code = d.department_code AND sched.course_number = c.course_number
WHERE co.year = 2024;

-- =============================================================
-- DEMONSTRATION USERS + DATA
-- =============================================================

-- Core users
INSERT INTO users (user_id, username, password_hash, is_active) VALUES
    (10000101, 'narahari', '$2b$12$Lexne2kW7WrbGU4Itj2Loe5rftSobopLVyiVGgyW.swjwahNhwmBW', TRUE),   
    (10000102, 'choi', '$2b$12$frshR6eXonKdjt.y06KHZubjvVpFAVP0KYbfwhT5tNvvqY6hL9wKS', TRUE),     
    (10000103, 'parmer', '$2b$12$.pTqK6t2ffWSRH9WCikcD.qyuF5Q1hvISM6JM1hWrVHscOj5sb8fy', TRUE),     
    (10000105, 'wood', '$2b$12$p6sQtLmdHisb5cUBjZ61/usKH4ESNJivQlkOqkJwCs4DOpgSfkjAa', TRUE),            
    (88888888, 'billie', '$2b$12$ddVSqggBXB6RWL.8tDPRxeQsABdSS269pbPG0gq.msyEeKTOob4G.', TRUE),    
    (99999999, 'diana', '$2b$12$dwvJvfMegbfu9zI59HiK4.Qhn6D/.782t70WD.SySUlCHfjkA3ZDG', TRUE),      
    (55555555, 'paul', '$2b$12$hFSZ3n83p4H4Dtf24BjV5.CIi3urXWnIN77rRWMHFVsPQyhUl5zvm', TRUE),       
    (66666666, 'george', '$2b$12$AqXUYbPE9O1F41IyxKqhGubm5py3eXpmLho.BRa/RT6sl95BzjZia', TRUE),     
    (10000110, 'ringoS', '$2b$12$FLev0cqe397g01.0Ji2AueE4UQVq4Vf7bqjdM9MynK6RWD98qqf1a', TRUE),     
    (77777777, 'eric', '$2b$12$dRJf0GLz7nL8gGaGsDYiNuCHko83yA.sYgY8MVwOyetJ0dYoceU4y', TRUE),       
    (12312312, 'john', '$2b$12$M34oXKZybR7a7kc/wZFRoOesjiTl.p.sNKz8tbF8dvCRh/NGaDbsO', TRUE),       
    (66666667, 'ringoA', '$2b$12$VZb66h2PPua93EPcArK5Xe.SNgU4qd22uxEuEHQTe7n8Lxn124v7i', TRUE);     

-- Personal Information
INSERT INTO persons (user_id, first_name, last_name, email, ssn_hash)
SELECT u.user_id, p.first_name, p.last_name, p.email, p.ssn_hash
FROM users u
JOIN (
    SELECT 'narahari' AS username, 'Narahari' AS first_name, 'Narahari' AS last_name, 'narahari@seed.edu' AS email, NULL AS ssn_hash
    UNION ALL SELECT 'choi', 'Choi', 'Choi', 'choi@seed.edu', NULL
    UNION ALL SELECT 'parmer', 'Parmer', 'Parmer', 'parmer@seed.edu', NULL
    UNION ALL SELECT 'wood', 'Wood', 'Wood', 'wood@seed.edu', NULL
    UNION ALL SELECT 'billie', 'Billie', 'Holiday', 'billie.holiday@seed.edu', NULL
    UNION ALL SELECT 'diana', 'Diana', 'Krall', 'diana.krall@seed.edu', NULL
    UNION ALL SELECT 'paul', 'Paul', 'McCartney', 'paul.mccartney@seed.edu', NULL
    UNION ALL SELECT 'george', 'George', 'Harrison', 'george.harrison@seed.edu', NULL
    UNION ALL SELECT 'ringoS', 'Ringo', 'Starr', 'ringo.phd@seed.edu', NULL
    UNION ALL SELECT 'eric', 'Eric', 'Clapton', 'eric.clapton@seed.edu', NULL
    UNION ALL SELECT 'john', 'John', 'Lennon', 'john.lennon@seed.edu', '111-11-1111'
    UNION ALL SELECT 'ringoA', 'Ringo', 'Starr', 'ringo.applicant@seed.edu', '222-11-1111'
) p ON p.username = u.username;

-- Role assignments
INSERT IGNORE INTO user_roles (user_id, role_id)
SELECT u.user_id, r.role_id FROM users u
JOIN roles r ON r.role_name = 'INSTRUCTOR'
WHERE u.username IN ('narahari', 'choi', 'parmer', 'wood');

INSERT IGNORE INTO user_roles (user_id, role_id)
SELECT u.user_id, r.role_id FROM users u
JOIN roles r ON r.role_name = 'ADVISOR'
WHERE u.username IN ('narahari', 'parmer');

INSERT IGNORE INTO user_roles (user_id, role_id)
SELECT u.user_id, r.role_id FROM users u
JOIN roles r ON r.role_name = 'REVIEWER'
WHERE u.username IN ('narahari', 'wood');

INSERT IGNORE INTO user_roles (user_id, role_id)
SELECT u.user_id, r.role_id FROM users u
JOIN roles r ON r.role_name = 'STUDENT'
WHERE u.username IN ('billie', 'diana', 'paul', 'george', 'ringoS');

INSERT IGNORE INTO user_roles (user_id, role_id)
SELECT u.user_id, r.role_id FROM users u
JOIN roles r ON r.role_name = 'ALUMNI'
WHERE u.username IN ('eric');

INSERT IGNORE INTO user_roles (user_id, role_id)
SELECT u.user_id, r.role_id FROM users u
JOIN roles r ON r.role_name = 'APPLICANT'
WHERE u.username IN ('john', 'ringoA');

-- Faculty records
INSERT INTO faculty (person_id, department_id)
SELECT p.person_id, d.department_id
FROM persons p
JOIN users u ON u.user_id = p.user_id
JOIN departments d ON d.department_code = 'CSCI'
WHERE u.username IN ('narahari', 'choi', 'parmer', 'wood');

-- Assign instructors
UPDATE course_offerings co
JOIN courses c ON c.course_id = co.course_id
JOIN departments d ON d.department_id = c.department_id
JOIN faculty f ON f.faculty_id = (
    SELECT f2.faculty_id
    FROM faculty f2
    JOIN persons p2 ON p2.person_id = f2.person_id
    JOIN users u2 ON u2.user_id = p2.user_id
    WHERE u2.username = 'narahari'
    LIMIT 1
)
SET co.instructor_id = f.faculty_id
WHERE d.department_code = 'CSCI' AND c.course_number = '6461';

UPDATE course_offerings co
JOIN courses c ON c.course_id = co.course_id
JOIN departments d ON d.department_id = c.department_id
JOIN faculty f ON f.faculty_id = (
    SELECT f2.faculty_id
    FROM faculty f2
    JOIN persons p2 ON p2.person_id = f2.person_id
    JOIN users u2 ON u2.user_id = p2.user_id
    WHERE u2.username = 'choi'
    LIMIT 1
)
SET co.instructor_id = f.faculty_id
WHERE d.department_code = 'CSCI' AND c.course_number = '6212';

-- Student records
INSERT INTO students (person_id, program_id, advisor_id, first_registration_term_id, first_registration_year, current_status, advising_hold_active)
SELECT p.person_id, prog.program_id,
       (SELECT f.faculty_id FROM faculty f JOIN persons fp ON fp.person_id = f.person_id JOIN users fu ON fu.user_id = fp.user_id WHERE fu.username = 'narahari' LIMIT 1),
       t.term_id, 2024, 'ACTIVE', FALSE
FROM persons p
JOIN users u ON u.user_id = p.user_id
JOIN programs prog ON prog.program_code = 'MS'
JOIN terms t ON t.term_name = 'Spring'
WHERE u.username IN ('billie', 'diana', 'paul');

INSERT INTO students (person_id, program_id, advisor_id, first_registration_term_id, first_registration_year, current_status, advising_hold_active)
SELECT p.person_id, prog.program_id,
       (SELECT f.faculty_id FROM faculty f JOIN persons fp ON fp.person_id = f.person_id JOIN users fu ON fu.user_id = fp.user_id WHERE fu.username = 'parmer' LIMIT 1),
       t.term_id, 2024, 'ACTIVE', FALSE
FROM persons p
JOIN users u ON u.user_id = p.user_id
JOIN programs prog ON prog.program_code = 'MS'
JOIN terms t ON t.term_name = 'Spring'
WHERE u.username IN ('george');

INSERT INTO students (person_id, program_id, advisor_id, first_registration_term_id, first_registration_year, current_status, advising_hold_active)
SELECT p.person_id, prog.program_id,
       (SELECT f.faculty_id FROM faculty f JOIN persons fp ON fp.person_id = f.person_id JOIN users fu ON fu.user_id = fp.user_id WHERE fu.username = 'parmer' LIMIT 1),
       t.term_id, 2024, 'ACTIVE', FALSE
FROM persons p
JOIN users u ON u.user_id = p.user_id
JOIN programs prog ON prog.program_code = 'PHD'
JOIN terms t ON t.term_name = 'Spring'
WHERE u.username IN ('ringoS');

INSERT INTO students (person_id, program_id, first_registration_term_id, first_registration_year, current_status, advising_hold_active)
SELECT p.person_id, prog.program_id, t.term_id, 2010, 'ALUMNI', FALSE
FROM persons p
JOIN users u ON u.user_id = p.user_id
JOIN programs prog ON prog.program_code = 'MS'
JOIN terms t ON t.term_name = 'Spring'
WHERE u.username = 'eric';

-- REGS requirements: Billie enrolled in CSCI 6461 + CSCI 6212
INSERT INTO enrollment (student_id, offering_id, grade_id)
SELECT s.student_id, co.offering_id, g.grade_id
FROM students s
JOIN persons p ON p.person_id = s.person_id
JOIN users u ON u.user_id = p.user_id
JOIN course_offerings co ON co.term_id = (SELECT term_id FROM terms WHERE term_name = 'Spring') AND co.year = 2024
JOIN courses c ON c.course_id = co.course_id
JOIN departments d ON d.department_id = c.department_id AND d.department_code = 'CSCI'
JOIN grades g ON g.grade_code = 'IP'
WHERE u.username = 'billie' AND c.course_number IN ('6461', '6212');

-- ADS historical enrollments
INSERT INTO enrollment (student_id, offering_id, grade_id, grade_submitted_at)
SELECT s.student_id, co.offering_id, g.grade_id, NOW()
FROM students s
JOIN persons p ON p.person_id = s.person_id
JOIN users u ON u.user_id = p.user_id
JOIN course_offerings co ON co.term_id = (SELECT term_id FROM terms WHERE term_name = 'Spring') AND co.year = 2024
JOIN courses c ON c.course_id = co.course_id
JOIN departments d ON d.department_id = c.department_id AND d.department_code = 'CSCI'
JOIN grades g ON g.grade_code = 'A'
WHERE u.username = 'paul' AND c.course_number IN ('6221', '6212', '6461', '6232', '6233');

INSERT INTO enrollment (student_id, offering_id, grade_id, grade_submitted_at)
SELECT s.student_id, co.offering_id, g.grade_id, NOW()
FROM students s
JOIN persons p ON p.person_id = s.person_id
JOIN users u ON u.user_id = p.user_id
JOIN course_offerings co ON co.term_id = (SELECT term_id FROM terms WHERE term_name = 'Spring') AND co.year = 2024
JOIN courses c ON c.course_id = co.course_id
JOIN departments d ON d.department_id = c.department_id AND d.department_code = 'CSCI'
JOIN grades g ON g.grade_code = 'B'
WHERE u.username = 'paul' AND c.course_number IN ('6241', '6246', '6262', '6283', '6242');

INSERT INTO enrollment (student_id, offering_id, grade_id, grade_submitted_at)
SELECT s.student_id, co.offering_id, g.grade_id, NOW()
FROM students s
JOIN persons p ON p.person_id = s.person_id
JOIN users u ON u.user_id = p.user_id
JOIN course_offerings co ON co.term_id = (SELECT term_id FROM terms WHERE term_name = 'Spring') AND co.year = 2024
JOIN courses c ON c.course_id = co.course_id
JOIN departments d ON d.department_id = c.department_id AND d.department_code = 'CSCI'
JOIN grades g ON g.grade_code = 'B'
WHERE u.username = 'george' AND c.course_number IN ('6221', '6461', '6212', '6232', '6233', '6241', '6242', '6283', '6284');

INSERT INTO enrollment (student_id, offering_id, grade_id, grade_submitted_at)
SELECT s.student_id, co.offering_id, g.grade_id, NOW()
FROM students s
JOIN persons p ON p.person_id = s.person_id
JOIN users u ON u.user_id = p.user_id
JOIN course_offerings co ON co.term_id = (SELECT term_id FROM terms WHERE term_name = 'Spring') AND co.year = 2024
JOIN courses c ON c.course_id = co.course_id
JOIN departments d ON d.department_id = c.department_id
JOIN grades g ON g.grade_code = 'C'
WHERE u.username = 'george' AND d.department_code = 'ECE' AND c.course_number = '6242';

INSERT INTO enrollment (student_id, offering_id, grade_id, grade_submitted_at)
SELECT s.student_id, co.offering_id, g.grade_id, NOW()
FROM students s
JOIN persons p ON p.person_id = s.person_id
JOIN users u ON u.user_id = p.user_id
JOIN course_offerings co ON co.term_id = (SELECT term_id FROM terms WHERE term_name = 'Spring') AND co.year = 2024
JOIN courses c ON c.course_id = co.course_id
JOIN departments d ON d.department_id = c.department_id AND d.department_code = 'CSCI'
JOIN grades g ON g.grade_code = 'A'
WHERE u.username = 'ringoS' AND c.course_number IN ('6221', '6212', '6461', '6232', '6233', '6241', '6242', '6246', '6251', '6262', '6283', '6284');

INSERT INTO enrollment (student_id, offering_id, grade_id, grade_submitted_at)
SELECT s.student_id, co.offering_id, g.grade_id, NOW()
FROM students s
JOIN persons p ON p.person_id = s.person_id
JOIN users u ON u.user_id = p.user_id
JOIN course_offerings co ON co.term_id = (SELECT term_id FROM terms WHERE term_name = 'Spring') AND co.year = 2024
JOIN courses c ON c.course_id = co.course_id
JOIN departments d ON d.department_id = c.department_id AND d.department_code = 'CSCI'
JOIN grades g ON g.grade_code = 'B'
WHERE u.username = 'eric' AND c.course_number IN ('6221', '6212', '6461', '6232', '6233', '6241', '6242');

INSERT INTO enrollment (student_id, offering_id, grade_id, grade_submitted_at)
SELECT s.student_id, co.offering_id, g.grade_id, NOW()
FROM students s
JOIN persons p ON p.person_id = s.person_id
JOIN users u ON u.user_id = p.user_id
JOIN course_offerings co ON co.term_id = (SELECT term_id FROM terms WHERE term_name = 'Spring') AND co.year = 2024
JOIN courses c ON c.course_id = co.course_id
JOIN departments d ON d.department_id = c.department_id AND d.department_code = 'CSCI'
JOIN grades g ON g.grade_code = 'A'
WHERE u.username = 'eric' AND c.course_number IN ('6283', '6284', '6286');

INSERT INTO alumni (student_id, graduation_term_id, graduation_year, final_gpa, graduated_at)
SELECT s.student_id, t.term_id, 2014, 3.40, '2014-05-15 00:00:00'
FROM students s
JOIN persons p ON p.person_id = s.person_id
JOIN users u ON u.user_id = p.user_id
JOIN terms t ON t.term_name = 'Spring'
WHERE u.username = 'eric';

-- APPS requirements: one complete/no-reviews and one incomplete application
INSERT INTO applications (app_id, person_id, program_id, semester, app_year, workflow_status_code, areas_of_interest, submitted_at, review_ready_at)
SELECT 'APP-12312312', p.person_id, prog.program_id, 'Fall', 2024, 'READY_FOR_REVIEW', 'Systems', NOW(), NOW()
FROM persons p
JOIN users u ON u.user_id = p.user_id
JOIN programs prog ON prog.program_code = 'MS'
WHERE u.username = 'john';

INSERT INTO applications (app_id, person_id, program_id, semester, app_year, workflow_status_code, areas_of_interest, submitted_at)
SELECT 'APP-66666667', p.person_id, prog.program_id, 'Fall', 2024, 'DRAFT', 'AI', NULL
FROM persons p
JOIN users u ON u.user_id = p.user_id
JOIN programs prog ON prog.program_code = 'MS'
WHERE u.username = 'ringoA';

INSERT INTO previous_degrees (degree_id, app_id, degree_order, degree_type, degree_year, degree_gpa, university_name, major_name)
VALUES ('PD-12312312-1', 'APP-12312312', 1, 'BS', 2022, 3.80, 'Example University', 'Computer Science');

INSERT INTO transcripts (transcript_id, app_id, degree_id, method_code, status_code, registrar_url, received_at)
VALUES ('TR-12312312-1', 'APP-12312312', 'PD-12312312-1', 'ONLINE', 'RECEIVED', 'https://registrar.example.edu', NOW());

SET FOREIGN_KEY_CHECKS = 1;
