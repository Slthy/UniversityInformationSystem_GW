"""
Authentication routes: registration, login, logout

All routes in this module are registered on the 'auth' blueprint and are
accessible under the /auth URL prefix.
"""

from flask import Blueprint, current_app, flash, redirect, render_template, request, session, url_for
from flask_babel import _

from utils.functions import get_db_connection, get_primary_role, get_user_roles
from utils.security import hash_password, verify_password

auth_bp = Blueprint('auth', __name__)

@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    """Authenticate a user by username/email and password, then initialize session roles."""
    current_app.logger.info("Auth login endpoint accessed with method %s.", request.method)
    if request.method == 'POST':
        username = request.form['username'].strip()
        normalized_username = username
        password = request.form['password']
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            '''
            SELECT u.user_id, u.password_hash, p.first_name
            FROM users u
            LEFT JOIN persons p ON p.user_id = u.user_id
            WHERE LOWER(u.username) = LOWER(%s)
               OR LOWER(COALESCE(p.email, '')) = LOWER(%s)
            ''',
            (normalized_username, normalized_username)
        )
        user = cursor.fetchone()
        if user:
            if verify_password(password, user['password_hash']):
                role = get_primary_role(cursor, user['user_id'])
                cursor.execute(
                    'UPDATE users SET last_login_at = NOW() WHERE user_id = %s',
                    (user['user_id'],)
                )
                conn.commit()
                conn.close()
                roles = get_user_roles(user['user_id'])
                session.clear()
                session['user_id'] = user['user_id']
                session['role'] = role
                session['roles'] = roles
                flash(_("Welcome back, %(name)s!", name=user['first_name'] or username), "success")
                return redirect(url_for('dashboard'))
        conn.close()
        flash(_("Invalid username or password."), "error")
    return render_template('auth/login.html')


@auth_bp.route('/register', methods=['GET', 'POST'])
def register():
    """Create a new applicant account and assign the default APPLICANT role."""
    current_app.logger.info("Auth register endpoint accessed with method %s.", request.method)
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        confirm_password = request.form['confirm_password']

        if password != confirm_password:
            flash(_("Passwords do not match."), "error")
            return render_template('auth/register.html')

        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute('SELECT user_id FROM users WHERE username = %s', (username,))
        if cursor.fetchone():
            conn.close()
            flash(_("Username already taken."), "error")
            return render_template('auth/register.html')

        hashed = hash_password(password)
        cursor.execute(
            'INSERT INTO users (username, password_hash) VALUES (%s, %s)',
            (username, hashed)
        )
        user_id = cursor.lastrowid
        cursor.execute(
            '''
            INSERT INTO user_roles (user_id, role_id)
            SELECT %s, role_id FROM roles WHERE role_name = 'APPLICANT'
            ''',
            (user_id,)
        )
        conn.commit()
        conn.close()
        flash(_("Registration successful! Please log in."), "success")
        return redirect(url_for('auth.login'))

    return render_template('auth/register.html')


@auth_bp.route('/logout')
def logout():
    """Clear all session state and return the user to the login page."""
    current_app.logger.info("Auth logout endpoint accessed.")
    session.clear()
    return redirect(url_for('auth.login'))
