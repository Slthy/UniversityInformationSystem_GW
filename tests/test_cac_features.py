def test_registrar_can_open_admissions_review_dashboard(client, mock_db):
    with client.session_transaction() as sess:
        sess['user_id'] = 10000004
        sess['role'] = 'REGISTRAR'

    mock_db.fetchall.side_effect = [
        [{'role_name': 'REGISTRAR'}],
        [],
    ]

    response = client.get('/cac/apps/admissions/review-dashboard')

    assert response.status_code == 200
