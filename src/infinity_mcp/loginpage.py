"""Read the Scrigno login page (jsp/login.jsp, portlet gsfr_login_standard).

The page is made by SitePainter. The hidden fields have no value attribute: the
JavaScript sets them (ZtVWeb._VC). The server writes the result of the last login try
into the page script: `this.error.Value(<code>); this.Warning.Value('<text>');`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from . import html, sitepainter

USERNAME_FIELD = "m_cUserName"
PASSWORD_FIELD = "m_cPassword"
COMPANY_FIELD = "g_codazi"
FORCE_FIELDS = ("chkForceLogin", "m_cForceLogin")
# Query that fills the company list, and its value field.
COMPANY_QUERY = "gsfr_qcompany_login"
COMPANY_CODE_FIELD = "COCODAZI"

# Error codes seen in the page script.
ERROR_ALREADY_LOGGED_IN = -100  # The page then offers "Forza accesso" (force login).
ERROR_MAINTENANCE = -101
ERROR_AFTER_LOGIN = (-210, -211)

_RESULT = re.compile(
    r"this\.error\.Value\((-?[\d.]+)\);\s*this\.Warning\.Value\('((?:[^'\\]|\\.)*)'\);"
)
_CAPTCHA_BLOCK = re.compile(r"// Captcha(.*?)// Logo", re.S)
_OTP_SETTINGS = "w_OTPSettings"


@dataclass(frozen=True)
class LoginPage:
    form_id: str
    fields: dict[str, str]
    error: int
    warning: str
    captcha: bool
    otp_enabled: bool
    extra: str | None

    @property
    def already_logged_in(self) -> bool:
        return self.error == ERROR_ALREADY_LOGGED_IN


def is_login_page(page: str) -> bool:
    return f"name='{USERNAME_FIELD}'" in page and "gsfr_login" in page


def parse(page: str) -> LoginPage:
    """Read the login form. Raise ValueError if the page has no login form."""
    inputs = html.form_inputs(page)
    form_id = next(
        (item.form_id for item in inputs if item.name == USERNAME_FIELD and item.form_id),
        None,
    )
    if form_id is None:
        raise ValueError("no login form in the page")
    start = sitepainter.variables(page)
    fields: dict[str, str] = {}
    for item in inputs:
        if item.form_id != form_id or not item.name or item.type in html.SKIP_INPUT_TYPES:
            continue
        if item.type == "checkbox":
            continue  # Not checked: the browser does not send it.
        fields[item.name] = item.value or start.get(item.name, "")
    for name in html.select_names(page, form_id):
        fields.setdefault(name, "")
    if "error" in fields and not fields["error"]:
        fields["error"] = "0"  # The page script sets this.error.Value(0).

    error, warning = 0, ""
    result = _RESULT.search(page)
    if result:
        try:
            error = int(float(result.group(1)))
        except ValueError:
            error = 0
        warning = html.text(sitepainter.js_unescape(result.group(2)))

    block = _CAPTCHA_BLOCK.search(page)
    captcha = bool(block) and "m_cCaptcha.Hide()" not in block.group(1)
    return LoginPage(
        form_id=form_id,
        fields=fields,
        error=error,
        warning=warning,
        captcha=captcha,
        otp_enabled=start.get(_OTP_SETTINGS, "NA")[:1] == "S",
        extra=sitepainter.extra_id(page),
    )
