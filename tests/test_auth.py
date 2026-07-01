import bcrypt
from werkzeug.security import generate_password_hash

from utils.security import hash_password

def test_login_page_loads(client):
    response = client.get('/auth/login')
    assert response.status_code == 200


def test_successful_login(client, mock_db):
    user = {
        'user_id': 10000008,
        'password_hash': bcrypt.hashpw(b"password123", bcrypt.gensalt()),
        'first_name': 'Test',
    }
    mock_db.fetchone.side_effect = [user, {'role_name': 'STUDENT'}]

    response = client.post('/auth/login', data={'username': 'student', 'password': 'password123'})

    assert response.status_code == 302
    assert response.headers['Location'].endswith('/dashboard')


def test_successful_login_case_insensitive_username(client, mock_db):
    user = {
        'user_id': 10000004,
        'password_hash': bcrypt.hashpw(b"registrar123", bcrypt.gensalt()),
        'first_name': 'Registrar',
    }
    mock_db.fetchone.side_effect = [user, {'role_name': 'REGISTRAR'}]

    response = client.post('/auth/login', data={'username': 'ReGiStRaR', 'password': 'registrar123'})

    assert response.status_code == 302
    assert response.headers['Location'].endswith('/dashboard')


def test_failed_login(client, mock_db):
    mock_db.fetchone.return_value = None

    response = client.post('/auth/login', data={'username': 'nobody', 'password': 'wrongpassword'})

    assert response.status_code == 200
    assert b"Invalid username or password." in response.data


def test_successful_login_with_pepper(client, mock_db):
    with client.application.app_context():
        client.application.config['PASSWORD_PEPPER'] = 'test-pepper'
        user = {
            'user_id': 10000008,
            'password_hash': hash_password("password123"),
            'first_name': 'Test',
        }

    mock_db.fetchone.side_effect = [user, {'role_name': 'STUDENT'}]
    response = client.post('/auth/login', data={'username': 'student', 'password': 'password123'})

    assert response.status_code == 302
    assert response.headers['Location'].endswith('/dashboard')


def test_successful_login_with_legacy_werkzeug_hash(client, mock_db):
    user = {
        'user_id': 10000008,
        'password_hash': generate_password_hash("password123"),
        'first_name': 'Test',
    }

    mock_db.fetchone.side_effect = [user, {'role_name': 'STUDENT'}]
    response = client.post('/auth/login', data={'username': 'student', 'password': 'password123'})

    assert response.status_code == 302
    assert response.headers['Location'].endswith('/dashboard')


def test_logout(client):
    with client.session_transaction() as sess:
        sess['user_id'] = 10000008
        sess['email'] = 'student@regs.edu'

    response = client.get('/auth/logout')
    assert response.status_code == 302
    assert response.headers['Location'].endswith('/auth/login')

    with client.session_transaction() as sess:
        assert 'user_id' not in sess


def test_registration_existing_email(client, mock_db):
    mock_db.fetchone.return_value = {'user_id': 12345}

    response = client.post('/auth/register', data={
        'username': 'existing_user',
        'password': 'password123',
        'confirm_password': 'password123',
    })

    assert response.status_code == 200
    assert b"Username already taken." in response.data
