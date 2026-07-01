"""Authentication and authorization decorators for Flask route protection."""

from functools import wraps

import pymysql
from flask import abort, flash, redirect, session, url_for

from utils.constants import ROLE_ID_TO_NAME
from utils.functions import get_db_connection

ROLES = {
    'system_admin': 'ADMIN',
    'admin': 'ADMIN',
    'grad_secretary': 'GS',
    'gs': 'GS',
    'faculty_instructor': 'INSTRUCTOR',
    'faculty': 'INSTRUCTOR',
    'instructor': 'INSTRUCTOR',
    'student': 'STUDENT',
    'chair_of_admissions': 'CAC',
    'cac': 'CAC',
    'advisor': 'ADVISOR',
    'reviewer': 'REVIEWER',
    'applicant': 'APPLICANT',
    'alumni': 'ALUMNI',
    'registrar': 'REGISTRAR',
}


LEGACY_ROLE_ID_TO_NAME = {
    1: 'GS',
    2: 'INSTRUCTOR',
    3: 'STUDENT',
}


def _roles_from_session():
    """Return a normalized set of roles derived from session data."""
    session_roles = session.get('roles')
    if session_roles is None:
        session_roles = [session.get('role')] if session.get('role') is not None else []
    elif not isinstance(session_roles, (list, tuple, set)):
        session_roles = [session_roles]

    resolved = set()
    for role in session_roles:
        if role is None:
            continue

        if isinstance(role, str):
            stripped = role.strip()
            if not stripped:
                continue

            alias = stripped.lower()
            if alias in ROLES:
                resolved.add(ROLES[alias])
            else:
                resolved.add(stripped.upper())
            continue

        if isinstance(role, int):
            mapped = ROLE_ID_TO_NAME.get(role)
            if mapped:
                resolved.add(mapped)
            legacy = LEGACY_ROLE_ID_TO_NAME.get(role)
            if legacy:
                resolved.add(legacy)

    return resolved


def _get_user_roles(user_id):
    """Return active role names for a user, or ``None`` when unauthenticated/inactive."""
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        cursor.execute(
            "SELECT is_active FROM users WHERE user_id = %s",
            (user_id,)
        )
        user = cursor.fetchone()
        if not user or not user['is_active']:
            return None

        cursor.execute(
            """
            SELECT r.role_name
            FROM user_roles ur
            JOIN roles r ON r.role_id = ur.role_id
            WHERE ur.user_id = %s
            """,
            (user_id,)
        )
        return {row['role_name'] for row in cursor.fetchall()}
    except pymysql.Error:
        return None
    finally:
        if conn:
            conn.close()


def _redirect_to_login():
    """Flash a login-required message and redirect to the authentication page."""
    flash("Please log in to continue.", "error")
    return redirect(url_for('auth.login'))


def login_required(f):
    """Ensure the user session exists and maps to an active user with assigned roles."""
    @wraps(f)
    def decorated(*args, **kwargs):
        user_id = session.get('user_id')
        if not user_id:
            return _redirect_to_login()

        roles = _roles_from_session() or _get_user_roles(user_id)
        if not roles:
            session.clear()
            return _redirect_to_login()

        return f(*args, **kwargs)

    return decorated


def role_required(*roles):
    """Authorize access when the current user has at least one of the requested roles."""
    normalized = [r.strip().lower() for r in roles]
    unknown = [r for r in normalized if r not in ROLES]
    if unknown:
        raise ValueError(f"Unknown role alias(es): {', '.join(unknown)}")

    allowed = {ROLES[r] for r in normalized}

    def decorator(f):
        @wraps(f)
        def decorated(*args, **kwargs):
            user_id = session.get('user_id')
            if not user_id:
                return _redirect_to_login()

            current_roles = _roles_from_session() or _get_user_roles(user_id)
            if not current_roles:
                session.clear()
                return _redirect_to_login()

            if current_roles.isdisjoint(allowed):
                abort(403)
            return f(*args, **kwargs)

        return decorated

    return decorator
