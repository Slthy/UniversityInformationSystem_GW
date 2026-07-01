def test_gs_records_view(client, mock_db):
    with client.session_transaction() as sess:
        sess['user_id'] = 10000002
        sess['role'] = 1

    mock_db.fetchall.side_effect = [
        [
            {
                'student_id': 1,
                'user_id': 10000008,
                'name': 'Student Name',
                'email': 'student@regs.edu',
                'program_code': 'MS',
                'matriculated_at': None,
                'current_status': 'ACTIVE',
                'advisor_id': None,
                'graduation_application_id': None,
                'audit_result': None,
            }
        ],
        [],
    ]

    response = client.get('/grad_secretery/regs/records')
    assert response.status_code == 200
    assert b"Student Name" in response.data


def test_gs_submit_override(client, mock_db):
    with client.session_transaction() as sess:
        sess['user_id'] = 10000002
        sess['role'] = 1

    mock_db.fetchone.return_value = {'grade_id': 2}

    response = client.post('/grad_secretery/ads/override-grades/10', data={'grade': 'B+'}, follow_redirects=True)
    assert b"Grade updated successfully" in response.data
    assert mock_db.execute.called
