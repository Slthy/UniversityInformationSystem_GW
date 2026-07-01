def test_faculty_view_courses(client, mock_db):
    with client.session_transaction() as sess:
        sess['user_id'] = 10000001
        sess['role'] = 2

    mock_db.fetchall.return_value = [
        {
            'offering_id': 1,
            'department_code': 'CS',
            'course_number': '500',
            'title': 'Adv CS',
            'credit_hours': 3,
            'term_name': 'Fall',
            'year': 2024,
            'day_code': 'W',
            'start_time': '14:00',
            'end_time': '16:00',
        }
    ]

    response = client.get('/instructor/regs/courses')
    assert response.status_code == 200
    assert b"Adv CS" in response.data


def test_faculty_submit_grade_valid(client, mock_db):
    with client.session_transaction() as sess:
        sess['user_id'] = 10000001
        sess['role'] = 2

    mock_db.fetchone.return_value = {'enrollment_id': 5, 'grade_code': 'IP'}

    response = client.post('/instructor/regs/submit_grade/5', data={'grade': 'A'}, follow_redirects=True)
    assert b"Grade submitted successfully" in response.data

    update_call = mock_db.execute.call_args_list[1]
    assert 'UPDATE enrollment' in update_call[0][0]


def test_faculty_submit_grade_invalid(client, mock_db):
    with client.session_transaction() as sess:
        sess['user_id'] = 10000001
        sess['role'] = 2

    response = client.post('/instructor/regs/submit_grade/5', data={'grade': 'Z'}, follow_redirects=True)
    assert b"Invalid grade selected" in response.data
