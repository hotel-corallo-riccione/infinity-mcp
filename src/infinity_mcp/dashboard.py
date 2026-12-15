"""Datawarehouse > Dashboard di analisi (page scr_pa_rep_odc_star_rep.jsp).

The page collects about 200 filter values, runs the stored procedure
scr_r_rep_odc_star_rep_stored_procedure (first SCRIVI_STRINGA, then the analysis, async),
counts the rows, and prints the report through the print system (spprintsys_bcontrol,
then servlet/Report). This module does the same without a browser. See docs/API.md.

The stored procedure only fills work tables for a random report id. It does not change
hotel data, so the calls use write=False (see docs/DECISIONS.md D11).
"""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Literal

from .client import QueryError, ScrignoClient, ScrignoError

log = logging.getLogger(__name__)

PAGE = "/jsp/scr_pa_rep_odc_star_rep.jsp"
PROCEDURE = "scr_r_rep_odc_star_rep_stored_procedure"
PROCEDURE_ASYNC = "scr_r_rep_odc_star_rep_stored_procedure_async"
PRINT_ROUTINE = "spprintsys_bcontrol"
PRINT_OUTPUT = "scr_odc_star_rep"
REPORT_SERVLET = "/servlet/Report"
COUNT_QUERY = {"P": "scr_q_rep_odc_star_rep_prev_conta", "C": "scr_q_rep_odc_star_rep_cons_conta"}
OPERATION = {"P": "PREVISIONE", "C": "CONSOLIDATO"}
TITLE = "Dashboard di analisi"

Analysis = Literal["previsione", "consolidato"]
Period = Literal["total", "day", "week", "week_weekday", "weekday"]
Format = Literal["XLSX", "XLS", "PDF"]

PERIOD_CODES: dict[str, str] = {
    "total": "T",  # Somma del Periodo
    "day": "G",  # Ogni giorno del Periodo
    "week": "S",  # Raggruppato per settimana
    "week_weekday": "W",  # Per settimana/giorno della settimana
    "weekday": "D",  # Per giorno della settimana
}
# Tab DATI. Key -> (parameter, label in Scrigno).
DATA: dict[str, tuple[str, str]] = {
    "room_revenue": ("d1_apt", "Ricavi Appartamento"),
    "room_revenue_pct": ("d1_aptp", "% Ricavi Appartamento"),
    "room_nights": ("d1_rom", "Room Nights Occupate"),
    "room_nights_pct": ("d1_romp", "% Room Nights"),
    "adr": ("d1_arr", "Avege Room Rate"),
    "revpar": ("d1_rep", "Rev Par"),
    "rooms_available": ("d1_dis", "Camere disponibili"),
    "occupancy_pct": ("d1_roc", "% Room Occupate"),
    "bed_nights": ("d1_bed", "Numero BedNights"),
    "arrivals": ("d1_arv", "Numero Arrivi"),
    "average_stay": ("d1_sgm", "Soggiorno Medio"),
    "discounts": ("d1_sco", "Evidenzia sconti (già dedotti)"),
    "pickup_nights": ("d1_pickup", "Pick up su giorni/o"),
    "pickup_bookings": ("d1_pickup2", "Pick up Nr. Prenotazioni"),
    "column_totals": ("d1_tho", "Totali per colonna"),
}
# Tab SEGMENTI (Semplici). Key -> (parameter, label).
SEGMENTS: dict[str, tuple[str, str]] = {
    "channel": ("d2_scan", "Segmento canale"),
    "channel_sob": ("d2_sob", "Canale SOB"),
    "market": ("d2_smer", "Segmento mercato"),
    "market_tob": ("d2_tob", "Mercato TOB"),
    "rate": ("d2_tar", "Tariffa"),
    "contract": ("d2_con", "Contratto"),
    "origin": ("d2_ori", "Origine"),
    "summary": ("d2_riep", "Riepilogo"),
    "nationality": ("d2_naz", "Nazionalità (all)"),
    "nationality_main": ("d2_nazm", "Nazionalità (main)"),
    "packages": ("d2_pac", "Packages"),
    "room_type_sold_available": ("d2_tic", "Camera Vend. + Dispo"),
    "room_type_sold": ("d2_ven", "Tipo Camera Venduta"),
    "room_type_assigned": ("d2_ass", "Tipo Camera Assegnata"),
    "board": ("d2_ttm", "Trattamento"),
    "room_assigned": ("d2_cass", "Camera assegnata"),
    "agreement": ("d2_cnv", "Convenzione"),
    "sales_person": ("d2_comm", "Commerciale"),
}
# Tab STATO PRENO. Key -> (parameter, label).
BOOKING_STATUS: dict[str, tuple[str, str]] = {
    "guaranteed": ("d3_gar", "Garantite"),
    "optional": ("d3_opz", "Opzionate"),
    "optional_deposit": ("d3_dep", "Opzionate con deposito"),
    "offers": ("d3_off", "Offerte"),
    "waiting_list": ("d3_wl", "Wait List"),
}
# Report code (p_CodRep): (analysis, one column per day, children bands, client country).
REPORT_CODES: dict[tuple[str, bool, bool, bool], int] = {
    ("C", False, False, False): 1,
    ("C", False, True, False): 2,
    ("C", True, False, False): 7,
    ("C", False, False, True): 10,
    ("C", True, True, False): 8,
    ("C", False, True, True): 9,
    ("C", True, False, True): 11,
    ("C", True, True, True): 12,
    ("P", False, False, False): 3,
    ("P", False, True, False): 4,
    ("P", True, False, False): 13,
    ("P", False, False, True): 17,
    ("P", True, True, False): 14,
    ("P", False, True, True): 16,
    ("P", True, False, True): 18,
    ("P", True, True, True): 15,
}
DECLARE = re.compile(r"DeclareWVs\(\w+,\w+,'([\w.-]+)','([^']*)'")
# The print system writes the parameters of a report as a TrsJavascript text: one line
# "0\u0023<name>=<value>" for each value (\u0023 is written as these 6 characters).
REPORT_OPTIONS: tuple[tuple[str, str], ...] = (
    ("showOptionPanel", "false"),
    ("IgnoreForwardTo", "false"),
    ("ReportName", "{report}"),
    ("parms", "{parms}"),
    ("connStatus", "0"),
    ("m_cVZMParamBlock", ""),
    ("SubstituteQuery", ""),
    ("bPreview", "false"),
    ("maskParams", ""),
    ("vdmMask", ""),
    ("vdmDlg", ""),
    ("outputFormat", "{format}"),
    ("outputType", "DOCUMENT"),
    ("pageFormat", "A4"),
    ("pageWidth", "0"),
    ("pageHeight", "0"),
    ("rotation", "PORTRAIT"),
    ("marginTop", "1"),
    ("marginBottom", "1"),
    ("marginLeft", "1"),
    ("model", ""),
    ("editFields", "false"),
    ("mixedMerge", "false"),
    ("numberPage", "false"),
    ("duplexPrint", "false"),
    ("modelPdfA", "false"),
    ("ExternalServer", ""),
    ("xsltFile", ""),
    ("nNumPage", "1"),
    ("fiscalDoc", "false"),
    ("directPrint", "false"),
    ("language", ""),
    ("coverPrint", "false"),
    ("numPageCover", "false"),
    ("printerName", ""),
    ("docModel", ""),
    ("ExecAtGroup", ""),
    ("ExecAtEnd", ""),
    ("FileName", "{title}"),
    ("mailfrom", ""),
    ("mail", ""),
    ("subject", ""),
    ("msgtext", ""),
    ("mailCc", ""),
    ("mailBcc", ""),
    ("showAfterCreate", "false"),
    ("mode", "DOWNLOAD"),
    ("smtpHost", ""),
    ("smtpProtocol", ""),
    ("smtpPort", "0"),
    ("smtpUser", ""),
    ("smtpPassword", ""),
    ("smtpAuth", "false"),
    ("smtpSave", "false"),
    ("ForwardTo", ""),
    ("disModSettings", "false"),
    ("gMail", "true"),
    ("gDMS", "true"),
    ("gFax", "false"),
    ("gProcess", "true"),
    ("PDCODPROC", ""),
    ("PDDESCRI", ""),
    ("PDIDELAB", ""),
    ("hideParameterMask", "true"),
    ("formatLabels", ""),
    ("formatModels", ""),
    ("formatTypes", ""),
    ("ConfigObject", ""),
    ("ExecUrl", ""),
    ("printTitle", "{title}"),
    ("addFormat", "false"),
    ("canModReport", "true"),
    ("hidePreview", "false"),
    ("hidePrint", "false"),
    ("hideProcess", "false"),
    ("hideExport", "false"),
    ("hideCover", "true"),
    ("hideLanguage", "false"),
    ("hideSettings", "true"),
    ("hideFormat", "false"),
    ("nPreviewRows", "100"),
    ("PrinterObject", ""),
    ("ForceForwardTo", "false"),
    ("isSmartReport", "false"),
    ("m_cCaptcha", ""),
    ("printerCopies", "1"),
    ("csvHeader", "true"),
    ("csvSeparator", ""),
    ("hideFileMode", "true"),
    ("validatePrivacy", "true"),
    ("secUserPassword", ""),
    ("secOwnerPassword", ""),
    ("secAllowPrinting", "true"),
    ("secAllowDegradedPrinting", "true"),
    ("secAllowModifyContents", "true"),
    ("secAllowModifyAnnotations", "true"),
    ("secAllowFillIn", "true"),
    ("secAllowAssembly", "true"),
    ("secAllowScreenReaders", "true"),
    ("secAllowCopy", "true"),
    ("withNoDataMergeFiles", "true"),
    ("isReport", "true"),
    ("editOnlyMarkedFields", "false"),
)
FORMAT_NAMES = {"XLSX": "XLSX", "XLS": "XLS", "PDF": "PDF"}
EXTENSIONS = {"XLSX": ".xlsx", "XLS": ".xls", "PDF": ".pdf"}


@dataclass
class DashboardRequest:
    """The filters of the page. Defaults: the values that the page shows after load."""

    date_from: date
    date_to: date
    analysis: Analysis = "previsione"
    period: Period = "day"
    weeks: int = 4
    # "includi ultimo anno": actual, budget, otb (On the Books), forecast.
    last_year: set[str] = field(default_factory=lambda: {"actual"})
    # "includi anni precedenti": actual, budget, otb (OTB alla stessa data).
    previous_years: set[str] = field(default_factory=set)
    data: list[str] = field(default_factory=list)
    segments: list[str] = field(default_factory=lambda: ["summary"])
    client_analysis: bool = False
    booking_status: set[str] = field(
        default_factory=lambda: {"guaranteed", "optional", "optional_deposit"}
    )
    # "Calcolo Ricavi": distinct (each revenue in its column) or full.
    revenue_distinct: bool = False
    hotel: str | None = None  # Default: the default hotel of the user.
    structure: str = ""  # Empty: all structures.
    # Raw parameters that replace the computed ones (for options not listed here).
    extra: dict[str, str] = field(default_factory=dict)

    def check(self) -> None:
        unknown = (
            [k for k in self.data if k not in DATA]
            + [k for k in self.segments if k not in SEGMENTS]
            + [k for k in self.booking_status if k not in BOOKING_STATUS]
            + [k for k in self.last_year if k not in ("actual", "budget", "otb", "forecast")]
            + [k for k in self.previous_years if k not in ("actual", "budget", "otb")]
        )
        if unknown:
            raise ScrignoError(f"Unknown options: {', '.join(sorted(unknown))}.")
        if self.date_to < self.date_from:
            raise ScrignoError("date_to is before date_from.")


@dataclass
class DashboardResult:
    file: Path
    report: str
    rows: int
    session_id: str


def _flag(on: bool, value: str = "S") -> str:
    return value if on else "N"


def build_params(
    request: DashboardRequest,
    *,
    today: date,
    session_id: str,
    user: str,
    hotel: str,
    currency_hotel: str = "EUR",
    currency_centre: str = "EUR",
    currency_label: str = "",
    dday: str = "0",
) -> dict[str, str]:
    """All parameters of the stored procedure, like the page sends them (tab Date)."""
    code = "P" if request.analysis == "previsione" else "C"
    yesterday = today - timedelta(days=1)
    tomorrow = today + timedelta(days=1)
    ly, py = request.last_year, request.previous_years
    params: dict[str, str] = {
        "hotel": hotel,
        "checkmultihotel": "N",
        "multihotel": "",
        "alb": hotel,
        "struttura": request.structure,
        "tipo_analisi": code,
        "radio_periodo_date": "D",
        "tab": "2",
        "idSessione": session_id,
        "utenteCollegato": user,
        "sessionData": today.isoformat(),
        # Tab 1 (Periodo): not used with dates, the page still sends it.
        "s1_annoda": str(today.year),
        "s1_annoa": str(today.year),
        "s1_mese": f"{today.month:02d}",
        "s1_meseincorso": "N",
        "s1_c_act": "C",
        "s1_c_bud": "B",
        "s1_c_cum": "N",
        "s1_c_for": "F",
        "s1_c_sum": "N",
        "s1_c_for_prev": "N",
        "s1_fullyear": "N",
        "s1_avsby": "N",
        "s1_l_act": "N",
        "s1_l_bud": "N",
        "s1_l_cum": "N",
        "s1_l_for": "N",
        "s1_dataprev": yesterday.isoformat(),
        "s1_dataprev_loop": today.isoformat(),
        "s1_prev_a_oggi": "N",
        "s1_c_tar": "N",
        "s1_prec_a": "N",
        "s1_quarter": "N",
        "s1_n_anni": "0",
        "s1_tipo_riferimento": "E",
        # Tab 2 (Date).
        "s2_dal": request.date_from.isoformat(),
        "s2_al": request.date_to.isoformat(),
        "s2_tipo_periodo": PERIOD_CODES[request.period],
        "s2_n_settimane": str(request.weeks),
        "s2_c_act": _flag("actual" in ly, "C"),
        "s2_c_budd": _flag("budget" in ly, "B"),
        "s2_c_ford": _flag("otb" in ly, "F"),
        "s2_c_ford_prev": _flag("forecast" in ly, "F"),
        "s2_l_act": _flag("actual" in py, "C"),
        "s2_l_budd": _flag("budget" in py, "B"),
        "s2_l_ford": _flag("otb" in py, "F"),
        "s2_fiera": "",
        "s2_l_fiera": "N",
        "s2_fiera_codice_ragg": "",
        "s2_weekdays": "N",
        "s2_dday": dday,
        # Tab 3 and 4 (Pace): not used, the page still sends them.
        "s3_anno": str(today.year),
        "s3_precedente": "N",
        "s3_mese": "00",
        "s3_c_act": "N",
        "s3_c_for": "F",
        "s3_analizza_per": "Q",
        "s3_annualita": "0",
        "s3_anticipo1": "0",
        "s3_anticipo2": "0",
        "s3_anticipo3": "0",
        "s3_anticipo4": "0",
        "s3_quantita": "P",
        "s3_data_prev": today.isoformat(),
        "s3_prev_a_oggi": "N",
        "s3_l_act": "N",
        "s3_l_for": "N",
        "s3_prec_a": "N",
        "s3_n_anni": "0",
        "s4_pace_dal": tomorrow.isoformat(),
        "s4_pace_al": tomorrow.isoformat(),
        "s4_leadtime": "N",
        "s4_leadtime2": "N",
        "s4_tipo_periodo": "G",
        "s4_c_act": "N",
        "s4_c_for": "F",
        "s4_analizza_per": "Q",
        "s4_num_giorni": "0",
        "s4_lungh_intervallo": "0",
        "s4_prima_data_periodo": "",
        "s4_annualitad": "0",
        "s4_anticipo1d": "0",
        "s4_anticipo2d": "0",
        "s4_anticipo3d": "0",
        "s4_anticipo4d": "0",
        "s4_quantita": "P",
        "s4_data_prev": yesterday.isoformat(),
        "s4_prev_a_oggi": "N",
    }
    # Tab DATI. Numero BedNights is always on (the page shows it checked and disabled),
    # and "sconti percentuali" is on by default.
    chosen = set(request.data)
    for key, (name, _label) in DATA.items():
        params[name] = _flag(key in chosen)
    params.update(
        {
            "d1_bed": "S",
            "d1_cap": "N",
            "d1_ig": "N",
            "d1_sconti_percentuali": "S",
            "d1_giorni_pu": "0",
        }
    )
    # Tab SEGMENTI (Semplici).
    params["d2_segmenti"] = "S"
    segments = set(request.segments)
    for key, (name, _label) in SEGMENTS.items():
        params[name] = _flag(key in segments)
    for name in ("d2_hot", "d2_pia", "d2_eta", "d2_rit"):
        params[name] = "N"
    params.update({"d2_segm1": "", "d2_segm2": "", "d2_segm3": "", "d2_esteso": "0"})
    # Tab AGENZIA: off.
    params.update(
        {
            "d2_age": "N",
            "d2a_cordate": "N",
            "d2a_cla_codice": "A",
            "d2a_multiage": "N",
            "d2a_seleziona_ditta": "S",
            "d2a_anagrafica": "A",
            "d2a_danome": "A",
            "d2a_anome": "AZZZZZ",
            "d2a_raggruppamento": "N",
            "d2a_naz_age_dettaglio": "N",
            "d2a_naz_age_main_dettaglio": "N",
            "d2a_conv_codice": "",
        }
    )
    for n in (1, 2, 3):
        params[f"d2a_key_aff_codice_{n}"] = ""
        params[f"d2a_key_tdi_{n}"] = ""
    # Tab CLIENTI. With "Analisi Clienti" the page also checks the client country.
    params.update(
        {
            "d2_clip": _flag(request.client_analysis),
            "d2c_naz_cli_main": "N",
            "d2c_naz_cli": _flag(request.client_analysis),
            "d2c_stanaz": "PERNAZIONE",
            "d2c_regioni_clienti": "NO",
        }
    )
    # Tab STATO PRENO.
    status = set(request.booking_status)
    for key, (name, _label) in BOOKING_STATUS.items():
        params[name] = _flag(key in status)
    params.update(
        {
            "d3_ann": "N",
            "d3_canc": "N",
            "d3_cancellazioni": "N",
            "d3_overb": "E",
            "d3_stati": "S",
        }
    )
    if code == "C":  # The page forces these for the consolidated analysis.
        for name in ("d3_gar", "d3_opz", "d3_dep", "d3_off", "d3_wl"):
            params[name] = "N"
        params["d3_cancellazioni"] = "2"
    # Tab OUTPUT.
    params.update(
        {
            "d5_decimali": "2",
            "d4_puntodecimale": "N",
            "d5_in": "0",
            "d5_valuta": "E",
            "d5_cambio": "1",
            "d5_cambio_odierno": "1",
            "CODICE_VALUTA_CENTRO": currency_centre,
            "CODICE_VALUTA_HOTEL": currency_hotel,
            "VALUTA_ALTERNATIVA": currency_label,
        }
    )
    # Tab ALTRI. Room nights and day use on; children bands shown (page defaults).
    params.update(
        {
            "d5_ospiti": "E",
            "d5_calcolo_roomnights": "B",
            "d5_opz_52sett": "N",
            **{f"d5_b{n}": "N" for n in range(1, 10)},
            "d5_vedi_infant": "S",
            "d5_vedi_famiglie_monogenitore": "N",
            "d5_vedi_famiglie": "N",
            "d5_arrivi_famiglie": "N",
            "d5_add_apt_netto": "S",
            "d5_add_ris_netto": "S",
            "d5_ris_netto": "S",
            "d5_gr1_netto": "S",
            "d5_gr2_netto": "S",
            "d5_gr3_netto": "S",
            "d5_ext_netto": "S",
            "d5_sceglitutti": "S",
            "d5_vediseparati": _flag(request.revenue_distinct),
            "d5_n_fasce_infant": "0",
            "d5_dayuse_gia_incluse": "SI",
        }
    )
    params.update(request.extra)
    return params


def report_code(params: Mapping[str, str]) -> int:
    """p_CodRep, like the page (fai_stampa): analysis, days, children bands, client country."""
    by_day = params["tab"] == "2" and params["s2_tipo_periodo"] == "G"
    children = params.get("d5_vedi_infant") == "S"
    country = (params.get("d2_clip") == "S" and params.get("d2c_naz_cli") == "S") or "22" in (
        params.get("d2_segm1"),
        params.get("d2_segm2"),
        params.get("d2_segm3"),
    )
    return REPORT_CODES[(params["tipo_analisi"], by_day, children, country)]


def report_options(report: str, parms: str, output: str, title: str = TITLE) -> str:
    """The m_cWv text of servlet/Report."""
    values = {"report": report, "parms": parms, "format": output, "title": title}
    lines = ["Rows=0"]
    for name, value in REPORT_OPTIONS:
        lines.append(f"0\\u0023{name}={value.format(**values)}")
    return "\n".join(lines) + "\n"


def output_file(folder: Path, request: DashboardRequest, extension: str) -> Path:
    name = (
        f"dashboard-{request.analysis}-{request.date_from.isoformat()}-"
        f"{request.date_to.isoformat()}{extension}"
    )
    return folder / name


async def _setting(client: ScrignoClient, name: str, hotel: str = "") -> str:
    params = {"pCodiceDefault": name}
    if hotel:
        params["pHotCodice"] = hotel
    return await client.call("scr_f_scrigno_leggi_default", page=PAGE, params=params, write=False)


async def run(
    client: ScrignoClient,
    request: DashboardRequest,
    folder: Path,
    *,
    output: Format = "XLSX",
    today: date | None = None,
    timeout: float = 900.0,
) -> DashboardResult:
    """Run the analysis and save the printed report in `folder`."""
    request.check()
    today = today or date.today()
    await client.page(PAGE)  # Ids of the routines and hashes of the queries.

    user = await client.call("scr_f_scrigno_utente_collegato", page=PAGE, write=False)
    hotel = request.hotel or await client.call(
        "scr_f_scrigno_hotel_default_utente", page=PAGE, write=False
    )
    currency = await client.query(
        "scr_q_rep_odc_star_rep_codice_valuta", page=PAGE, params={"albergo": hotel}
    )
    row = currency.rows[0] if currency.rows else {}
    label = await _setting(client, "STARREP_VALUTA_ALTERNATIVA")
    if not label:
        label = (await _setting(client, "SCRIGNOREP_VALUTA_ALTERNATIVA")) + " e.r.>>"
    dday = await _setting(client, "SCRIGNOREP_DDAY") or "0"
    session_id = await client.call("scr_f_scrigno_idrandomsession", page=PAGE, write=False)
    if not session_id.isdigit():
        raise QueryError(f"Scrigno gave no report id: {session_id[:100]!r}")

    params = build_params(
        request,
        today=today,
        session_id=session_id,
        user=user,
        hotel=hotel,
        currency_hotel=str(row.get("CODICE_VALUTA_HOTEL") or "EUR"),
        currency_centre=str(row.get("CODICE_VALUTA_CENTRO") or "EUR"),
        currency_label=label,
        dday=dday,
    )
    code = params["tipo_analisi"]

    # 1. Header line with the parameters. 2. The analysis (async), then wait.
    await client.call(
        PROCEDURE, page=PAGE, params={"NOME_FUNZIONE": "SCRIVI_STRINGA", **params}, write=False
    )
    message = await client.call(
        PROCEDURE_ASYNC, page=PAGE, params={"NOME_FUNZIONE": OPERATION[code], **params}, write=False
    )
    if not message.lstrip("-").isdigit():
        raise QueryError(f"The Scrigno analysis did not start: {message[:200]!r}")
    await client.wait_async(message, page=PAGE, timeout=timeout)

    keys = {"idSessione": session_id, "utenteCollegato": user, "sessionData": params["sessionData"]}
    count = await client.query(COUNT_QUERY[code], page=PAGE, params=keys)
    rows = int(float((count.rows[0] if count.rows else {}).get("N_RIGHE") or 0))
    if rows == 0:
        raise QueryError("Scrigno has no data for these filters (Nessun dato presente).")

    # 3. Print: the print system gives the report name and its parameters.
    report_id = report_code(params)
    start = await client.start(
        PRINT_ROUTINE,
        page=PAGE,
        params={"p_CodOut": PRINT_OUTPUT, "p_CodRep": str(report_id), **keys},
    )
    declared = DECLARE.search(start)
    if not declared:
        raise QueryError("The Scrigno print window has no report name.")
    report, parms = declared.group(1), declared.group(2)

    response = await client.request(
        "POST",
        REPORT_SERVLET,
        data={
            "ReportName": report,
            "m_cWv": report_options(report, parms, FORMAT_NAMES[output]),
            "m_cAction": "execute",
        },
    )
    disposition = response.headers.get("content-disposition", "")
    if "attachment" not in disposition:
        raise QueryError(
            f"Scrigno did not send a file ({response.headers.get('content-type')}): "
            f"{response.text[:200]!r}"
        )
    folder.mkdir(parents=True, exist_ok=True)
    target = output_file(folder, request, EXTENSIONS[output])
    target.write_bytes(response.content)
    log.info("Saved %s (%d bytes, %d rows)", target, len(response.content), rows)
    return DashboardResult(file=target, report=report, rows=rows, session_id=session_id)


def describe_options() -> dict[str, dict[str, str]]:
    """Option keys and their Scrigno labels, for the tool description."""

    def labels(table: Mapping[str, tuple[str, str]]) -> dict[str, str]:
        return {key: label for key, (_name, label) in table.items()}

    return {
        "data": labels(DATA),
        "segments": labels(SEGMENTS),
        "booking_status": labels(BOOKING_STATUS),
        "period": {
            "total": "Somma del Periodo",
            "day": "Ogni giorno del Periodo",
            "week": "Raggruppato per settimana",
            "week_weekday": "Per settimana/giorno della settimana",
            "weekday": "Per giorno della settimana",
        },
    }
