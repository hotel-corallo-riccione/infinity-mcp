import json

import pytest

from infinity_mcp import sitepainter

from .conftest import login_html, portlet_html, reply

KEY = "1700000000000~abcdefghijklmn 0123456789abcdef"
BASE = "https://scrigno.test/scrigno430"
NONCE = "k0nce1234520250101120000"
PREFIX = f"{NONCE}https://scrigno.test:/scrigno430/1700000000000~abcdefghijklmn "

# Made with LibJavascript.tkn from stdFunctions.js (Node), with the same key and nonce.
JS_TOKENS = {
    "gsfr_qcompany_login": PREFIX + "67e4cf0e32ea8dc3",
    "/scrigno430/servlet/some_routine": PREFIX + "13110470da03bb3",
    "": PREFIX,
    "àé€": PREFIX + "37ebc72d233d",
}


@pytest.mark.parametrize(("value", "expected"), JS_TOKENS.items())
def test_check_token_matches_the_javascript(value, expected):
    assert sitepainter.check_token(KEY, value, BASE, nonce=NONCE) == expected


def test_check_token_has_a_new_nonce_each_time():
    first = sitepainter.check_token(KEY, "q", BASE)
    second = sitepainter.check_token(KEY, "q", BASE)
    assert first != second
    assert first[:1].islower() and first[10:24].isdigit()


def test_script_base_keeps_the_colon_without_port():
    assert sitepainter.script_base(BASE) == "https://scrigno.test:/scrigno430/"
    assert sitepainter.script_base("http://h:8080/app/") == "http://h:8080/app/"


def _xap_encode(password: str, text: str) -> str:
    seed = ord(password[0])
    for char in password[1:]:
        seed ^= ord(char)
    position = seed % len(password)
    out = []
    for char in text:
        position = (position + 1) % len(password)
        if position == seed % len(password):
            seed ^= ord(password[position])
        out.append(f"{ord(char) ^ (ord(password[position]) ^ seed):04x}")
    return "".join(out)


def test_decode_reply_plain_and_scrambled():
    text = reply(["A"], [[1]])
    assert sitepainter.decode_reply(text) == json.loads(text)
    assert sitepainter.decode_reply(_xap_encode("prova", text)) == json.loads(text)


def test_decode_reply_from_the_javascript():
    # LibJavascript.xap('prova', ...) gives this text back (made with Node).
    encoded = (
        "00770039004c0061001f000f0010001600370032003c005200000041004c0024003d004a001f0078"
        "007400410048002b0059002a00300050005c00780073004f003c005c0033003900300001"
    )
    assert sitepainter.unscramble(encoded) == '{"Fields":["a"],"Data":[[1],"tf,N,1"]}'


def test_decode_reply_refuses_other_text():
    with pytest.raises(ValueError):
        sitepainter.decode_reply("<html>")


def test_query_rows():
    result = sitepainter.query_rows(json.loads(reply(["ROOM", "GUESTS"], [["101", 2]], True)))
    assert result.rows == [{"ROOM": "101", "GUESTS": 2}]
    assert result.types == "CC"
    assert result.more is True
    assert result.count is None


def test_query_rows_error():
    with pytest.raises(ValueError, match="no table"):
        sitepainter.query_rows({"ERROR": "no table"})


def test_dataobjs_variables_and_extra():
    page = login_html("1~x y", {"gsfr_qcompany_login": "abc"})
    found = sitepainter.dataobjs(page)
    assert [(q.name, q.cmd, q.cmd_hash, q.nrows) for q in found] == [
        ("doCompanyLogin", "gsfr_qcompany_login", "abc", 1000)
    ]
    values = sitepainter.variables(page)
    assert values["m_cAction"] == "login"
    assert values["m_cURLOnError"] == "jsp/login.jsp"
    assert sitepainter.extra_id(page) == "1~x y"
    assert sitepainter.extra_id("<html></html>") is None


def test_dataobj_parameters_and_linkers():
    page = portlet_html("1~x y", [("db", "scr_q", "h", "p_date=w_date,p_room")])
    (query,) = sitepainter.dataobjs(page)
    assert query.parameters == {"p_date": "w_date", "p_room": "p_room"}
    (linker,) = sitepainter.linkers(page)
    assert (linker.servlet, linker.action, linker.m_cid) == ("scr_bsample", "function", "00ff")


def test_function_result():
    assert sitepainter.function_result("<!--\nFunction return value:abc\r\n -->") == ("abc", None)
    assert sitepainter.function_result(
        "<!--\nError message:no table\nFunction return value: -->"
    ) == ("", "no table")
    assert sitepainter.function_result("plain") == ("plain", None)
