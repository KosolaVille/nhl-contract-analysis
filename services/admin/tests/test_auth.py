from nhl_admin.auth import check_password, password_configured


def test_short_or_missing_password_disables_login():
    assert not password_configured(None)
    assert not password_configured("short")
    assert not check_password("short", "short")


def test_password_check():
    expected = "a-long-enough-secret"
    assert check_password(expected, expected)
    assert not check_password("wrong-password-xx", expected)
    assert not check_password("", expected)
