import os

import pymysql.cursors
from dotenv import load_dotenv

load_dotenv()

# database configuration info
DB_CONFIG = {
    "host": os.environ.get("DB_HOST", "127.0.0.1"),
    "port": int(os.environ.get("DB_PORT", "3306")),
    "database": os.environ.get("DB_NAME", "academic_portal"),
    "user": os.environ.get("DB_USER", "academic_portal"),
    "password": os.environ.get("DB_PASSWORD", ""),
    "cursorclass": pymysql.cursors.DictCursor,
    "charset": "utf8mb4",
    "autocommit": False,
}

# role id to role name mapping
ROLE_ID_TO_NAME = {1: 'ADMIN', 2: 'GS', 3: 'CAC', 4: 'ADVISOR', 5: 'REVIEWER', 6: 'INSTRUCTOR', 7: 'APPLICANT', 8: 'STUDENT', 9: 'ALUMNI', 10: 'REGISTRAR'}

# list of required tables for the application
REQUIRED_TABLES = [
    "departments",
    "programs",
    "program_requirements",
    "terms",
    "grades",
    "users",
    "user_roles",
    "persons",
    "addresses",
    "user_oauth_accounts",
    "support_chat_threads",
    "support_chat_messages",
    "faculty",
    "applications",
    "students",
    "alumni",
    "work_experiences",
    "previous_degrees",
    "application_references",
    "transcripts",
    "gre_scores",
    "application_toefl_scores",
    "reviews",
    "review_reference_assessments",
    "application_decisions",
    "application_acceptances",
    "courses",
    "program_required_courses",
    "course_prerequisites",
    "course_offerings",
    "course_meetings",
    "enrollment",
    "advising_form",
    "advising_form_courses",
    "form1",
    "form1_courses",
    "graduation_applications",
]
