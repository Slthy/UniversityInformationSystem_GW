
def test_student_chat_get_creates_thread_and_renders_messages(client, mock_db):
    with client.session_transaction() as sess:
        sess['user_id'] = 10000008
        sess['role'] = 3

    mock_db.fetchone.return_value = None
    mock_db.lastrowid = 42
    mock_db.fetchall.return_value = [
        {
            'message_text': 'Hello from student',
            'created_at': '2026-04-20 10:00:00',
            'sender_user_id': 10000008,
            'sender_name': 'Student User',
            'sender_role': 'STUDENT',
        }
    ]

    response = client.get('/student/chat')

    assert response.status_code == 200
    assert b'Hello from student' in response.data


def test_student_chat_post_sends_message_and_redirects(client, mock_db):
    with client.session_transaction() as sess:
        sess['user_id'] = 10000008
        sess['role'] = 3

    mock_db.fetchone.return_value = {'thread_id': 99}

    response = client.post('/student/chat', data={'message': 'Need help please'}, follow_redirects=False)

    assert response.status_code == 302
    assert response.headers['Location'].endswith('/student/chat')
    assert mock_db.execute.called


def test_support_chat_list_loads_for_gs(client, mock_db):
    with client.session_transaction() as sess:
        sess['user_id'] = 10000002
        sess['role'] = 1

    mock_db.fetchall.return_value = [
        {
            'thread_id': 12,
            'student_user_id': 10000008,
            'is_answered': 0,
            'answered_at': None,
            'last_message_at': '2026-04-20 13:00:00',
            'student_name': 'Student User',
            'answered_by_username': None,
            'last_message': 'Need help with registration',
        }
    ]

    response = client.get('/support/chats')

    assert response.status_code == 200
    assert b'Student User' in response.data


def test_support_chat_thread_returns_404_when_thread_missing(client, mock_db):
    with client.session_transaction() as sess:
        sess['user_id'] = 10000002
        sess['role'] = 1

    mock_db.fetchone.return_value = None

    response = client.get('/support/chats/404')

    assert response.status_code == 404


def test_support_chat_thread_post_marks_thread_answered(client, mock_db):
    with client.session_transaction() as sess:
        sess['user_id'] = 10000002
        sess['role'] = 1

    mock_db.fetchone.return_value = {
        'thread_id': 12,
        'student_user_id': 10000008,
        'is_answered': 0,
        'student_name': 'Student User',
    }

    response = client.post('/support/chats/12', data={'message': 'Please submit Form 1.'}, follow_redirects=False)

    assert response.status_code == 302
    assert response.headers['Location'].endswith('/support/chats/12')
    assert mock_db.execute.called
