from utils.decorators import role_required


def test_role_required_supports_new_aliases(client, mocker):
    client.application.add_url_rule(
        "/_test_cac_alias",
        "test_cac_alias",
        role_required("CAC")(lambda: "ok"),
    )

    with client.session_transaction() as sess:
        sess["user_id"] = 123

    mocker.patch("utils.decorators._get_user_roles", return_value={"CAC"})
    response = client.get("/_test_cac_alias")

    assert response.status_code == 200
    assert response.data == b"ok"


def test_role_required_denies_when_user_has_no_roles(client, mocker):
    client.application.add_url_rule(
        "/_test_missing_roles",
        "test_missing_roles",
        role_required("student")(lambda: "ok"),
    )

    with client.session_transaction() as sess:
        sess["user_id"] = 123

    mocker.patch("utils.decorators._get_user_roles", return_value=set())
    response = client.get("/_test_missing_roles", follow_redirects=False)

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/auth/login")
