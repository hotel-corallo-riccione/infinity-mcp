from datetime import date
from pathlib import Path

import httpx2
import pytest

from infinity_mcp import dashboard
from infinity_mcp.client import QueryError, ScrignoError
from infinity_mcp.sitepainter import QueryResult

pytestmark = pytest.mark.anyio

TODAY = date(2025, 3, 10)


def sample_request(**changes) -> dashboard.DashboardRequest:
    values = dict(
        date_from=date(2025, 3, 15),
        date_to=date(2025, 3, 31),
        last_year={"actual", "otb"},
        previous_years={"actual", "otb"},
        data=["room_nights", "adr", "rooms_available", "occupancy_pct", "arrivals"],
        segments=["summary", "board", "room_type_sold", "room_type_assigned"],
        client_analysis=True,
        booking_status={"guaranteed", "optional_deposit"},
        revenue_distinct=True,
    )
    values.update(changes)
    return dashboard.DashboardRequest(**values)


def params(request=None) -> dict[str, str]:
    return dashboard.build_params(
        request or sample_request(),
        today=TODAY,
        session_id="123",
        user="sample-user",
        hotel="H99",
        currency_label="Euro e.r.>>",
    )


def test_build_params_like_the_page():
    found = params()
    assert len(found) == 203  # Same names as the page sends (without NOME_FUNZIONE).
    assert found["tipo_analisi"] == "P"
    assert (found["tab"], found["radio_periodo_date"]) == ("2", "D")
    assert (found["s2_dal"], found["s2_al"], found["s2_tipo_periodo"]) == (
        "2025-03-15",
        "2025-03-31",
        "G",
    )
    assert (found["s2_c_act"], found["s2_c_ford"], found["s2_c_budd"]) == ("C", "F", "N")
    assert (found["s2_l_act"], found["s2_l_ford"]) == ("C", "F")
    assert (found["d1_rom"], found["d1_arr"], found["d1_apt"], found["d1_bed"]) == (
        "S",
        "S",
        "N",
        "S",
    )
    assert (found["d2_ttm"], found["d2_ven"], found["d2_ass"], found["d2_riep"]) == ("S",) * 4
    assert (found["d2_clip"], found["d2c_naz_cli"]) == ("S", "S")
    assert (found["d3_gar"], found["d3_opz"], found["d3_dep"]) == ("S", "N", "S")
    assert found["d5_vediseparati"] == "S"
    assert (found["s1_dataprev"], found["s4_pace_dal"]) == ("2025-03-09", "2025-03-11")
    assert (found["hotel"], found["alb"], found["utenteCollegato"]) == ("H99", "H99", "sample-user")


def test_consolidated_clears_booking_states():
    found = params(sample_request(analysis="consolidato"))
    assert found["tipo_analisi"] == "C"
    assert found["d3_gar"] == found["d3_dep"] == "N"
    assert found["d3_cancellazioni"] == "2"


def test_report_code():
    assert dashboard.report_code(params()) == 15  # Day, children bands, client country.
    assert dashboard.report_code(params(sample_request(client_analysis=False))) == 14
    assert dashboard.report_code(params(sample_request(period="total"))) == 16
    assert dashboard.report_code(params(sample_request(analysis="consolidato"))) == 12


def test_unknown_options():
    with pytest.raises(ScrignoError, match="nope"):
        sample_request(data=["nope"]).check()
    with pytest.raises(ScrignoError, match="before"):
        sample_request(date_to=date(2025, 3, 1)).check()


def test_report_options():
    text = dashboard.report_options("rep_x", "a=1&b=2", "XLSX")
    lines = text.splitlines()
    assert lines[0] == "Rows=0"
    assert "0\\u0023ReportName=rep_x" in lines
    assert "0\\u0023parms=a=1&b=2" in lines
    assert "0\\u0023outputFormat=XLSX" in lines
    assert "0\\u0023mode=DOWNLOAD" in lines
    assert len(lines) == 1 + len(dashboard.REPORT_OPTIONS)


class StubClient:
    """Answers the calls of dashboard.run like Scrigno. Sample data only."""

    def __init__(self, rows: int = 42) -> None:
        self.rows = rows
        self.calls: list[tuple[str, dict]] = []

    async def page(self, url):
        return ""

    async def call(self, routine, *, page, params=None, write=True):
        assert write is False
        self.calls.append((routine, dict(params or {})))
        return {
            "scr_f_scrigno_utente_collegato": "sample-user",
            "scr_f_scrigno_hotel_default_utente": "H99",
            "scr_f_scrigno_idrandomsession": "777",
            "scr_f_scrigno_leggi_default": "",
            "scr_r_rep_odc_star_rep_stored_procedure": "",
            "scr_r_rep_odc_star_rep_stored_procedure_async": "-12345",
        }[routine]

    async def wait_async(self, message, *, page, timeout):
        self.calls.append(("wait", {"message": message}))

    async def query(self, cmd, *, page, params=None):
        self.calls.append((cmd, dict(params or {})))
        if cmd.endswith("codice_valuta"):
            return QueryResult(
                ["CODICE_VALUTA_HOTEL"], [{"CODICE_VALUTA_HOTEL": "EUR"}], "C", 1, False
            )
        return QueryResult(["N_RIGHE"], [{"N_RIGHE": str(self.rows)}], "N", 1, False)

    async def start(self, routine, *, page, params=None):
        self.calls.append((routine, dict(params or {})))
        return "<script>DeclareWVs(false,false,'rep_sample','outputFormat=XLS&idSessione=777');"

    async def request(self, method, url, **kwargs):
        self.calls.append((url, kwargs["data"]))
        return httpx2.Response(
            200,
            content=b"PK-sample",
            headers={"content-disposition": 'attachment; filename="Dashboard di analisi.xlsx"'},
        )


async def test_run_saves_the_file(tmp_path: Path):
    client = StubClient()
    result = await dashboard.run(client, sample_request(), tmp_path, today=TODAY)  # type: ignore[arg-type]
    assert result.file.read_bytes() == b"PK-sample"
    assert result.file.name == "dashboard-previsione-2025-03-15-2025-03-31.xlsx"
    assert (result.rows, result.report, result.session_id) == (42, "rep_sample", "777")
    names = [name for name, _ in client.calls]
    first = names.index("scr_r_rep_odc_star_rep_stored_procedure")
    assert names[first + 1] == "scr_r_rep_odc_star_rep_stored_procedure_async"
    assert names[first + 2] == "wait"
    procedure = dict(client.calls)["scr_r_rep_odc_star_rep_stored_procedure"]
    assert procedure["NOME_FUNZIONE"] == "SCRIVI_STRINGA"
    assert procedure["idSessione"] == "777"
    assert procedure["VALUTA_ALTERNATIVA"] == " e.r.>>"
    printed = dict(client.calls)["spprintsys_bcontrol"]
    assert printed["p_CodRep"] == "15"
    report = dict(client.calls)["/servlet/Report"]
    assert report["ReportName"] == "rep_sample"
    assert "0\\u0023outputFormat=XLSX" in report["m_cWv"]


async def test_run_without_data(tmp_path: Path):
    with pytest.raises(QueryError, match="Nessun dato"):
        await dashboard.run(StubClient(rows=0), sample_request(), tmp_path, today=TODAY)  # type: ignore[arg-type]
    assert list(tmp_path.iterdir()) == []
