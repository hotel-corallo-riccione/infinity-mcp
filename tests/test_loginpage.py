import pytest

from infinity_mcp import loginpage

from .conftest import login_html

HASHES = {"gsfr_qcompany_login": "abc"}


def test_parse_normal_page():
    page = loginpage.parse(login_html("1~x y", HASHES))
    assert page.form_id == "m0ect_form"
    assert page.fields["m_cAction"] == "login"
    assert page.fields["g_codute"] == "0.0"
    assert page.fields["error"] == "0"
    assert "g_codazi" in page.fields
    assert "chkForceLogin" not in page.fields  # Checkbox not checked: not sent.
    assert (page.error, page.warning, page.captcha, page.otp_enabled) == (0, "", False, False)
    assert page.extra == "1~x y"


def test_parse_already_logged_in():
    page = loginpage.parse(login_html("1~x y", HASHES, error=-100, warning="Utente connesso"))
    assert page.already_logged_in
    assert page.warning == "Utente connesso"


def test_parse_captcha():
    assert loginpage.parse(login_html("1~x y", HASHES, captcha=True)).captcha


def test_parse_other_page():
    assert not loginpage.is_login_page("<html><body>home</body></html>")
    with pytest.raises(ValueError):
        loginpage.parse("<html><body>home</body></html>")
