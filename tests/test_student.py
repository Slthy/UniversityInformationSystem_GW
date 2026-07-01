def test_student_index_loads(client, mock_db):
    with client.session_transaction() as sess:
        sess['user_id'] = 10000008
        sess['role'] = 3

    mock_db.fetchone.return_value = {'student_id': 1}
    mock_db.fetchall.side_effect = [
        [],
        [],
        [
            {
                'offering_id': 1,
                'course_id': 101,
                'term_name': 'Fall',
                'year': 2024,
                'department_code': 'CS',
                'course_number': '101',
                'title': 'Intro',
                'credit_hours': 3,
                'instructor': 'Dr. Smith',
                'day': 'M',
                'start_time': '10:00',
                'end_time': '11:00',
                'room_code': 'SCI-101',
                'capacity': 30,
                'is_open': True,
                'current_enrollment': 12,
            }
        ],
        [],
    ]

    response = client.get('/student/regs/schedule')
    assert response.status_code == 200
    assert b"Intro" in response.data


def test_student_add_course_conflict(client, mock_db):
    with client.session_transaction() as sess:
        sess['user_id'] = 10000008
        sess['role'] = 3

    mock_db.fetchone.side_effect = [
        {'student_id': 1},
        {'course_id': 102},
    ]
    mock_db.fetchall.side_effect = [
        [{'day': 'M', 'start_time': '10:00:00', 'end_time': '11:00:00'}],
        [],
        [],
        [{'day': 'M', 'start_time': '10:30:00', 'end_time': '11:30:00'}],
    ]

    response = client.post('/student/regs/add_course/2', follow_redirects=False)

    assert response.status_code == 302
    assert response.headers['Location'].endswith('/student/regs/schedule')

    with client.session_transaction() as sess:
        flashes = dict(sess['_flashes'])
        assert "Time conflict" in flashes.get('error', '')


def test_student_add_course_rejects_full_class(client, mock_db):
    with client.session_transaction() as sess:
        sess['user_id'] = 10000008
        sess['role'] = 3

    mock_db.fetchone.side_effect = [
        {'student_id': 1},
        {'course_id': 102},
        {'capacity': 30, 'is_open': False, 'current_enrollment': 30},
    ]
    mock_db.fetchall.side_effect = [
        [],
    ]

    response = client.post('/student/regs/add_course/2', follow_redirects=False)

    assert response.status_code == 302
    assert response.headers['Location'].endswith('/student/regs/schedule')

    with client.session_transaction() as sess:
        flashes = dict(sess['_flashes'])
        assert "capacity has been reached" in flashes.get('error', '')


def test_student_drop_course(client, mock_db):
    with client.session_transaction() as sess:
        sess['user_id'] = 10000008
        sess['role'] = 3

    mock_db.fetchone.return_value = {'student_id': 1}
    mock_db.rowcount = 1
    response = client.post('/student/regs/drop_course/1', follow_redirects=True)

    assert mock_db.execute.called
    assert b"Course successfully dropped" in response.data
