
def test_student_regs_schedule_loads_current_routes(client, mock_db):
    with client.session_transaction() as sess:
        sess['user_id'] = 10000008
        sess['role'] = 3

    mock_db.fetchone.return_value = {'student_id': 2001}
    mock_db.fetchall.side_effect = [
        [],
        [],
        [
            {
                'offering_id': 11,
                'course_id': 501,
                'term_name': 'Fall',
                'year': 2026,
                'department_code': 'CS',
                'course_number': '6212',
                'title': 'Advanced Software Paradigms',
                'credit_hours': 3,
                'instructor': 'Dr. Smith',
                'day': 'M',
                'start_time': '09:00:00',
                'end_time': '10:15:00',
                'room_code': 'SCI-210',
                'capacity': 40,
                'is_open': True,
                'current_enrollment': 15,
            }
        ],
        [],
    ]

    response = client.get('/student/regs/schedule')

    assert response.status_code == 200
    assert b'Advanced Software Paradigms' in response.data
    assert b'Eligible' in response.data


def test_available_instructors_requires_all_fields(client, mock_db):
    with client.session_transaction() as sess:
        sess['user_id'] = 10000002
        sess['role'] = 1

    response = client.get('/grad_secretery/regs/schedule/available-instructors?semester=Fall')

    assert response.status_code == 400
    assert response.get_json()['error']


def test_registrar_can_open_schedule_page(client, mock_db):
    with client.session_transaction() as sess:
        sess['user_id'] = 10000004
        sess['role'] = 'REGISTRAR'

    mock_db.fetchall.side_effect = [[], [], [], []]
    response = client.get('/grad_secretery/regs/schedule')

    assert response.status_code == 200


def test_available_instructors_filters_out_conflicts(client, mock_db):
    with client.session_transaction() as sess:
        sess['user_id'] = 10000002
        sess['role'] = 1

    mock_db.fetchone.return_value = {'term_id': 1}
    mock_db.fetchall.side_effect = [
        [
            {'faculty_id': 10, 'department_code': 'CS', 'full_name': 'Alex Busy'},
            {'faculty_id': 11, 'department_code': 'CS', 'full_name': 'Jamie Free'},
        ],
        [{'day': 'M', 'start_time': '10:00:00', 'end_time': '11:00:00'}],
        [{'day': 'M', 'start_time': '08:00:00', 'end_time': '09:00:00'}],
    ]

    response = client.get(
        '/grad_secretery/regs/schedule/available-instructors'
        '?semester=Fall&year=2026&day=M&start_time=10:30:00&end_time=11:30:00'
    )

    assert response.status_code == 200
    payload = response.get_json()
    assert len(payload['instructors']) == 1
    assert payload['instructors'][0]['faculty_id'] == 11


def test_add_offering_rejects_invalid_department(client, mock_db):
    with client.session_transaction() as sess:
        sess['user_id'] = 10000002
        sess['role'] = 1

    mock_db.fetchone.side_effect = [None, None]

    response = client.post(
        '/grad_secretery/regs/schedule/add',
        data={
            'dept': 'ZZ',
            'number': '9999',
            'name': 'Special Topics',
            'credits': 3,
            'semester': 'Fall',
            'year': '2026',
            'day': 'W',
            'start_time': '13:00:00',
            'end_time': '14:15:00',
        },
        follow_redirects=False,
    )

    assert response.status_code == 302
    assert response.headers['Location'].endswith('/grad_secretery/regs/schedule')


def test_registrar_can_open_records_page(client, mock_db):
    with client.session_transaction() as sess:
        sess['user_id'] = 10000004
        sess['role'] = 'REGISTRAR'

    mock_db.fetchall.side_effect = [[], []]
    response = client.get('/grad_secretery/regs/records')

    assert response.status_code == 200
