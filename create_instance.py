"""
Flask application factory.

Call instance() to create and configure the Flask app with all blueprints
registered and the app-level routes (landing, REGS home, dashboard, and about me).
"""

from flask import Flask, session, render_template, redirect, request, flash, url_for, abort
import os, re, pymysql, requests, secrets
from urllib.parse import urlencode
from pathlib import Path
from dotenv import load_dotenv

from Modules.auth import auth_bp

from Modules.advisor import advisor_bp
from Modules.alumni import alumni_bp
from Modules.applicant import applicant_bp
from Modules.cac import cac_bp
from Modules.grad_secretery import grad_secretery_bp
from Modules.instructor import instructor_bp
from Modules.reviewer import reviewer_bp
from Modules.student import student_bp
from Modules.system_admin import system_admin_bp

from utils.functions import get_db_connection, get_user_profile, get_user_roles
from utils.decorators import login_required, role_required

from flask_babel import Babel, _, get_locale as babel_get_locale

from utils.logger import setup_logger
from utils.log_collector import admin_log_handler

babel = Babel()


def load_local_env_secrets():
    """Load OAuth variables from .env or a local secrets.sh when present."""
    load_dotenv()

    secrets_file = Path(__file__).resolve().parent / 'secrets.sh'
    if not secrets_file.exists():
        return

    export_pattern = re.compile(r'^\s*export\s+([A-Z0-9_]+)\s*=\s*["\']?(.*?)["\']?\s*$')   # obscure regex to env vars
    for line in secrets_file.read_text(encoding='utf-8').splitlines():
        match = export_pattern.match(line)
        if not match:
            continue
        key, value = match.groups()
        os.environ.setdefault(key, value)


def compile_translations(app): # compile .po catalogs to .mo so runtime translations are available
    translations_root = Path(app.root_path) / 'translations'
    if not translations_root.exists():
        return

    try:
        from babel.messages import pofile, mofile
    except Exception as exc:
        app.logger.warning(f"Could not import Babel message compiler: {exc}")
        return

    for po_path in translations_root.glob('*/LC_MESSAGES/messages.po'):
        mo_path = po_path.with_suffix('.mo')
        try:
            with po_path.open('r', encoding='utf-8') as po_file:
                catalog = pofile.read_po(po_file)
            with mo_path.open('wb') as mo_file:
                mofile.write_mo(mo_file, catalog)
        except Exception as exc:
            app.logger.warning(f"Could not compile translation catalog {po_path}: {exc}")

def instance(): 
    """Create, configure, and return the Flask application."""
    load_local_env_secrets()
    app = Flask(__name__)
    app.secret_key = os.environ.get('SECRET_KEY', 'local-development-only')
    app.config['PASSWORD_PEPPER'] = os.environ.get('PASSWORD_PEPPER', '')
    app.config['LANGUAGES'] = ['en', 'it', 'ar', 'es', 'fr', 'hi']
    app.config['BABEL_DEFAULT_LOCALE'] = 'en'
    app.config['BABEL_TRANSLATION_DIRECTORIES'] = 'translations'
    app.config['GOOGLE_CLIENT_ID'] = os.environ.get('GOOGLE_CLIENT_ID', '')
    app.config['GOOGLE_CLIENT_SECRET'] = os.environ.get('GOOGLE_CLIENT_SECRET', '')
    app.config['GITHUB_CLIENT_ID'] = os.environ.get('GITHUB_CLIENT_ID', '')
    app.config['GITHUB_CLIENT_SECRET'] = os.environ.get('GITHUB_CLIENT_SECRET', '')

    def get_locale():
        if 'lang' in session:
            return session['lang']
        return request.accept_languages.best_match(['en', 'it', 'ar', 'es', 'fr', 'hi'])

    babel.init_app(app, locale_selector=get_locale)
    setup_logger(app)
    compile_translations(app)

    @app.context_processor
    def inject_active_language():
        locale = babel_get_locale()
        active_lang = str(locale or app.config.get('BABEL_DEFAULT_LOCALE', 'en'))
        return {'active_lang': active_lang}

    app.register_blueprint(auth_bp, url_prefix='/auth')
    app.register_blueprint(advisor_bp)
    app.register_blueprint(alumni_bp)
    app.register_blueprint(applicant_bp)
    app.register_blueprint(cac_bp)
    app.register_blueprint(grad_secretery_bp)
    app.register_blueprint(instructor_bp)
    app.register_blueprint(reviewer_bp)
    app.register_blueprint(student_bp)
    app.register_blueprint(system_admin_bp)

    def oauth_provider_config(provider):
        callback_uri = url_for('oauth_callback', provider=provider, _external=True)
        if provider == 'google':
            return {
                'client_id': app.config.get('GOOGLE_CLIENT_ID'),
                'client_secret': app.config.get('GOOGLE_CLIENT_SECRET'),
                'auth_url': 'https://accounts.google.com/o/oauth2/v2/auth',
                'token_url': 'https://oauth2.googleapis.com/token',
                'userinfo_url': 'https://openidconnect.googleapis.com/v1/userinfo',
                'scope': 'openid email profile',
                'redirect_uri': callback_uri,
            }
        if provider == 'github':
            return {
                'client_id': app.config.get('GITHUB_CLIENT_ID'),
                'client_secret': app.config.get('GITHUB_CLIENT_SECRET'),
                'auth_url': 'https://github.com/login/oauth/authorize',
                'token_url': 'https://github.com/login/oauth/access_token',
                'userinfo_url': 'https://api.github.com/user',
                'emails_url': 'https://api.github.com/user/emails',
                'scope': 'read:user user:email',
                'redirect_uri': callback_uri,
            }
        return None

    def oauth_display_providers(mode='login'):
        providers = []
        for provider in ('google', 'github'):
            config = oauth_provider_config(provider)
            providers.append(
                {
                    'key': provider,
                    'label': provider.title(),
                    'configured': bool(config and config['client_id'] and config['client_secret']),
                    'auth_url': url_for('oauth_start', provider=provider, mode=mode),
                }
            )
        return providers

    def oauth_fetch_identity(provider, code):
        config = oauth_provider_config(provider)
        if not config or not config['client_id'] or not config['client_secret']:
            return None, _('OAuth is not configured for this provider.')

        token_resp = requests.post(
            config['token_url'],
            data={
                'client_id': config['client_id'],
                'client_secret': config['client_secret'],
                'code': code,
                'redirect_uri': config['redirect_uri'],
                'grant_type': 'authorization_code',
            },
            headers={'Accept': 'application/json'},
            timeout=15,
        )
        if token_resp.status_code >= 400:
            return None, _('OAuth token exchange failed.')
        token_data = token_resp.json()
        access_token = token_data.get('access_token')
        if not access_token:
            return None, _('OAuth token exchange did not return an access token.')

        if provider == 'google':
            info_resp = requests.get(
                config['userinfo_url'],
                headers={'Authorization': f'Bearer {access_token}'},
                timeout=15,
            )
            if info_resp.status_code >= 400:
                return None, _('Could not read your Google profile.')
            profile = info_resp.json()
            provider_user_id = profile.get('sub')
            email = profile.get('email')
            if not provider_user_id:
                return None, _('Could not determine Google account identity.')
            return {'provider_user_id': provider_user_id, 'email': email}, None

        if provider == 'github':
            user_resp = requests.get(
                config['userinfo_url'],
                headers={
                    'Authorization': f'Bearer {access_token}',
                    'Accept': 'application/vnd.github+json',
                },
                timeout=15,
            )
            if user_resp.status_code >= 400:
                return None, _('Could not read your GitHub profile.')
            gh_user = user_resp.json()
            provider_user_id = str(gh_user.get('id')) if gh_user.get('id') is not None else None
            email = gh_user.get('email')
            if not email:
                emails_resp = requests.get(
                    config['emails_url'],
                    headers={
                        'Authorization': f'Bearer {access_token}',
                        'Accept': 'application/vnd.github+json',
                    },
                    timeout=15,
                )
                if emails_resp.status_code < 400:
                    emails = emails_resp.json()
                    primary = next((e for e in emails if e.get('primary')), None)
                    email = (primary or (emails[0] if emails else {})).get('email')
            if not provider_user_id:
                return None, _('Could not determine GitHub account identity.')
            return {'provider_user_id': provider_user_id, 'email': email}, None

        return None, _('Unsupported OAuth provider.')

    def establish_session_for_user(user_id):
        conn = get_db_connection()
        try:
            cursor = conn.cursor()
            user = get_user_profile(cursor, user_id)
        finally:
            conn.close()
        if not user:
            return False

        role = (
            user.get('role')
            or user.get('role_name')
            or user.get('role_code')
            or session.get('role')
        )
        roles = get_user_roles(user_id)
        session['user_id'] = user_id
        session['role'] = role
        session['roles'] = roles
        if user.get('email'):
            session['email'] = user.get('email')
        return True

    @app.route('/set_language', methods=['POST'])
    def set_language():
        language = request.form.get('language')
        if language in ['en', 'it', 'ar', 'es', 'fr', 'hi']:
            session['lang'] = language
        return redirect(request.referrer or url_for('home'))

    @app.route('/')
    def landing():
        if 'role' in session:
            return redirect(url_for('dashboard'))
        return redirect(url_for('auth.login'))

    @app.route('/regs')
    def home():
        if 'role' not in session:
            return render_template('regs_home.html')

        return redirect(url_for('dashboard'))

    @app.route('/dashboard')
    def dashboard():
        if 'role' not in session:
            return redirect('/auth/login')

        conn = get_db_connection()
        cursor = conn.cursor()
        user = get_user_profile(cursor, session['user_id'])
        conn.close()

        logs = []
        if 'ADMIN' in session.get('roles', [session.get('role')]):
            logs = admin_log_handler.get_records()

        return render_template('dashboard.html', data=user, logs=logs)

    @app.route('/about_me', methods=['GET', 'POST'])
    @login_required
    def about_me():
        conn = None
        user = None
        address = None
        linked_accounts = []
        linked_by_provider = {}

        try:
            conn = get_db_connection()
            cursor = conn.cursor()
            user_id = session['user_id']

            if request.method == 'POST':
                first_name = (request.form.get('first_name') or '').strip()
                last_name = (request.form.get('last_name') or '').strip()
                email = (request.form.get('email') or '').strip()
                line_one = (request.form.get('line_one') or '').strip()
                line_two = (request.form.get('line_two') or '').strip() or None
                city = (request.form.get('city') or '').strip()
                state = (request.form.get('state') or '').strip()
                zip_code = (request.form.get('zip') or '').strip()
                country_code = (request.form.get('country_code') or 'US').strip() or 'US'

                if not all([first_name, last_name, email, line_one, city, state, zip_code, country_code]):
                    flash(_('First name, last name, email, and all required address fields must be provided.'), 'error')
                else:
                    try:
                        cursor.execute(
                            '''
                            SELECT person_id
                            FROM persons
                            WHERE user_id = %s
                            ''',
                            (user_id,),
                        )
                        person = cursor.fetchone()
                        person_id = person['person_id'] if person else None

                        if person_id:
                            cursor.execute(
                                '''
                                UPDATE persons
                                SET first_name = %s,
                                    last_name = %s,
                                    email = %s
                                WHERE person_id = %s
                                ''',
                                (first_name, last_name, email, person_id),
                            )
                        else:
                            cursor.execute(
                                '''
                                INSERT INTO persons (
                                    user_id,
                                    first_name,
                                    last_name,
                                    email
                                )
                                VALUES (%s, %s, %s, %s)
                                ''',
                                (user_id, first_name, last_name, email),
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
                        existing_address = cursor.fetchone()

                        if existing_address:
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
                                    state,
                                    zip_code,
                                    country_code,
                                    existing_address['address_id'],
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
                                    state,
                                    zip_code,
                                    country_code,
                                ),
                            )

                        conn.commit()
                        flash(_('Profile updated successfully.'), 'success')
                        app.logger.info(
                            f"User {user_id}'s account has been updated successfully."
                        )
                        session['email'] = email

                    except pymysql.IntegrityError:
                        conn.rollback()
                        flash(_('That email is already in use.'), 'error')
                        app.logger.warning(
                            f"User {user_id}'s account update has failed. constraint: email"
                        )

            cursor.execute(
                '''
                SELECT provider, provider_email, linked_at
                FROM user_oauth_accounts
                WHERE user_id = %s
                ORDER BY provider ASC
                ''',
                (user_id,),
            )
            linked_accounts = cursor.fetchall()
            linked_by_provider = {
                row['provider']: row
                for row in linked_accounts
            }
            user = get_user_profile(cursor, user_id)
            address = user if user else None

        except pymysql.Error as e:
            flash(_('Error loading profile.'), 'error')
            app.logger.error(f'DB error in about_me: {e}')
            user = None
            address = None
            linked_accounts = []
            linked_by_provider = {}
        finally:
            if conn:
                conn.close()

        return render_template(
            'about_me.html',
            data=user,
            address=address,
            linked_accounts=linked_accounts,
            linked_by_provider=linked_by_provider,
            oauth_providers=oauth_display_providers(mode='link'),
        )

    @app.route('/auth/oauth/<provider>/unlink', methods=['POST'])
    @login_required
    def oauth_unlink(provider):
        if provider not in ('google', 'github'):
            abort(404)

        conn = get_db_connection()
        try:
            cursor = conn.cursor()
            cursor.execute(
                '''
                DELETE FROM user_oauth_accounts
                WHERE user_id = %s AND provider = %s
                ''',
                (session['user_id'], provider),
            )
            conn.commit()
        finally:
            conn.close()

        flash(_(f'Your {provider.title()} account has been unlinked.'), 'success')
        return redirect(url_for('about_me'))

    @app.route('/auth/oauth/<provider>')
    def oauth_start(provider):
        mode = request.args.get('mode', 'login')
        if mode not in ('login', 'link'):
            mode = 'login'
        if mode == 'link' and 'user_id' not in session:
            flash(_('Please log in first to link an external account.'), 'error')
            return redirect(url_for('auth.login'))

        config = oauth_provider_config(provider)
        if not config:
            abort(404)
        if not config['client_id'] or not config['client_secret']:
            flash(_('OAuth is not configured for this provider.'), 'error')
            return redirect(url_for('about_me' if mode == 'link' else 'auth.login'))

        state = secrets.token_urlsafe(24)
        session['oauth_state'] = state
        session['oauth_mode'] = mode
        session['oauth_provider'] = provider
        auth_params = {
            'client_id': config['client_id'],
            'redirect_uri': config['redirect_uri'],
            'response_type': 'code',
            'scope': config['scope'],
            'state': state,
        }
        return redirect(f"{config['auth_url']}?{urlencode(auth_params)}")

    @app.route('/auth/oauth/<provider>/callback')
    def oauth_callback(provider):
        expected_provider = session.get('oauth_provider')
        expected_state = session.get('oauth_state')
        mode = session.get('oauth_mode', 'login')
        session.pop('oauth_provider', None)
        session.pop('oauth_state', None)
        session.pop('oauth_mode', None)

        if expected_provider != provider:
            flash(_('OAuth provider mismatch. Please try again.'), 'error')
            return redirect(url_for('auth.login'))

        if not expected_state or request.args.get('state') != expected_state:
            flash(_('Invalid OAuth state. Please try again.'), 'error')
            return redirect(url_for('auth.login'))

        code = request.args.get('code')
        if not code:
            flash(_('OAuth login was cancelled or did not return a code.'), 'error')
            return redirect(url_for('auth.login'))

        identity, err = oauth_fetch_identity(provider, code)
        if err:
            flash(err, 'error')
            return redirect(url_for('about_me' if mode == 'link' else 'auth.login'))

        conn = get_db_connection()
        try:
            cursor = conn.cursor()
            if mode == 'link':
                if 'user_id' not in session:
                    flash(_('Please log in first to link an external account.'), 'error')
                    return redirect(url_for('auth.login'))
                try:
                    cursor.execute(
                        '''
                        INSERT INTO user_oauth_accounts (user_id, provider, provider_user_id, provider_email)
                        VALUES (%s, %s, %s, %s)
                        ON DUPLICATE KEY UPDATE
                            provider_user_id = VALUES(provider_user_id),
                            provider_email = VALUES(provider_email),
                            linked_at = CURRENT_TIMESTAMP
                        ''',
                        (session['user_id'], provider, identity['provider_user_id'], identity.get('email')),
                    )
                    conn.commit()
                    flash(_(f'Your {provider.title()} account is now linked.'), 'success')
                except pymysql.IntegrityError:
                    flash(_('That external account is already linked to a different user.'), 'error')
                return redirect(url_for('about_me'))

            linked = cursor.execute(
                '''
                SELECT user_id
                FROM user_oauth_accounts
                WHERE provider = %s AND provider_user_id = %s
                ''',
                (provider, identity['provider_user_id']),
            )
            linked = cursor.fetchone()
        finally:
            conn.close()

        if not linked:
            flash(_('No local user is linked to that external account. Please log in normally and link it on About Me.'), 'error')
            return redirect(url_for('auth.login'))

        if not establish_session_for_user(linked['user_id']):
            flash(_('Linked local account could not be loaded.'), 'error')
            return redirect(url_for('auth.login'))
        flash(_('You have logged in successfully.'), 'success')
        return redirect(url_for('dashboard'))

    @app.route('/student/chat', methods=['GET', 'POST'])
    @login_required
    @role_required('student')
    def student_chat():
        conn = get_db_connection()
        try:
            cursor = conn.cursor()
            cursor.execute(
                '''
                SELECT thread_id
                FROM support_chat_threads
                WHERE student_user_id = %s
                ORDER BY created_at DESC
                LIMIT 1
                ''',
                (session['user_id'],),
            )
            thread_row = cursor.fetchone()
            thread_id = thread_row.get('thread_id') if thread_row else None
            if not thread_id:
                cursor.execute(
                    '''
                    INSERT INTO support_chat_threads (student_user_id)
                    VALUES (%s)
                    ''',
                    (session['user_id'],),
                )
                conn.commit()
                thread_id = cursor.lastrowid

            if request.method == 'POST':
                message_text = request.form.get('message', '').strip()
                if message_text:
                    cursor.execute(
                        '''
                        INSERT INTO support_chat_messages (thread_id, sender_user_id, sender_role, message_text)
                        VALUES (%s, %s, %s, %s)
                        ''',
                        (thread_id, session['user_id'], session.get('role', 'STUDENT'), message_text),
                    )
                    cursor.execute(
                        '''
                        UPDATE support_chat_threads
                        SET is_answered = 0,
                            answered_by_user_id = NULL,
                            answered_at = NULL,
                            last_message_at = NOW()
                        WHERE thread_id = %s
                        ''',
                        (thread_id,),
                    )
                    conn.commit()
                return redirect(url_for('student_chat'))

            cursor.execute(
                '''
                SELECT
                    m.message_text,
                    m.created_at,
                    m.sender_user_id,
                    COALESCE(p.first_name, u.username) AS sender_name,
                    m.sender_role
                FROM support_chat_messages m
                LEFT JOIN users u ON u.user_id = m.sender_user_id
                LEFT JOIN persons p ON p.user_id = u.user_id
                WHERE m.thread_id = %s
                ORDER BY m.created_at ASC
                ''',
                (thread_id,),
            )
            messages = cursor.fetchall()
            return render_template('student/chat.html', messages=messages, thread_id=thread_id)
        finally:
            conn.close()

    @app.route('/support/chats')
    @login_required
    @role_required('grad_secretary', 'system_admin')
    def support_chat_list():
        conn = get_db_connection()
        try:
            cursor = conn.cursor()
            cursor.execute(
                '''
                SELECT
                    t.thread_id,
                    t.student_user_id,
                    t.is_answered,
                    t.answered_at,
                    t.last_message_at,
                    COALESCE(p.first_name, u.username) AS student_name,
                    ans.username AS answered_by_username,
                    (
                        SELECT m.message_text
                        FROM support_chat_messages m
                        WHERE m.thread_id = t.thread_id
                        ORDER BY m.created_at DESC
                        LIMIT 1
                    ) AS last_message
                FROM support_chat_threads t
                LEFT JOIN users u ON u.user_id = t.student_user_id
                LEFT JOIN persons p ON p.user_id = u.user_id
                LEFT JOIN users ans ON ans.user_id = t.answered_by_user_id
                ORDER BY t.is_answered ASC, t.last_message_at DESC
                '''
            )
            threads = cursor.fetchall()
            return render_template('support/chat_list.html', threads=threads)
        finally:
            conn.close()

    @app.route('/support/chats/<int:thread_id>', methods=['GET', 'POST'])
    @login_required
    @role_required('grad_secretary', 'system_admin')
    def support_chat_thread(thread_id):
        conn = get_db_connection()
        try:
            cursor = conn.cursor()
            cursor.execute(
                '''
                SELECT
                    t.thread_id,
                    t.student_user_id,
                    t.is_answered,
                    COALESCE(p.first_name, u.username) AS student_name
                FROM support_chat_threads t
                LEFT JOIN users u ON u.user_id = t.student_user_id
                LEFT JOIN persons p ON p.user_id = u.user_id
                WHERE t.thread_id = %s
                ''',
                (thread_id,),
            )
            thread = cursor.fetchone()
            if not thread:
                abort(404)

            if request.method == 'POST':
                message_text = request.form.get('message', '').strip()
                if message_text:
                    cursor.execute(
                        '''
                        INSERT INTO support_chat_messages (thread_id, sender_user_id, sender_role, message_text)
                        VALUES (%s, %s, %s, %s)
                        ''',
                        (thread_id, session['user_id'], session.get('role', 'GS'), message_text),
                    )
                    cursor.execute(
                        '''
                        UPDATE support_chat_threads
                        SET is_answered = 1,
                            answered_by_user_id = %s,
                            answered_at = NOW(),
                            last_message_at = NOW()
                        WHERE thread_id = %s
                        ''',
                        (session['user_id'], thread_id),
                    )
                    conn.commit()
                return redirect(url_for('support_chat_thread', thread_id=thread_id))

            cursor.execute(
                '''
                SELECT
                    m.message_text,
                    m.created_at,
                    m.sender_user_id,
                    COALESCE(p.first_name, u.username) AS sender_name,
                    m.sender_role
                FROM support_chat_messages m
                LEFT JOIN users u ON u.user_id = m.sender_user_id
                LEFT JOIN persons p ON p.user_id = u.user_id
                WHERE m.thread_id = %s
                ORDER BY m.created_at ASC
                ''',
                (thread_id,),
            )
            messages = cursor.fetchall()
            return render_template('support/chat_thread.html', thread=thread, messages=messages)
        finally:
            conn.close()

    return app
