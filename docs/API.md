# Scrigno web app: internal API

Infinity Scrigno has no public API that we know of. This file lists the requests that
the web app sends and that this server uses. No real data here: only paths, fields and
shapes.

Status of each item:
- **seen**: seen in a real page or reply.
- **code**: read from the framework JavaScript, not seen in a real reply yet.
- **guess**: not checked.

## Framework

Zucchetti SitePainter / Portal Studio (Java, Tomcat). Web root:
`https://iscrigno.gpdatiweb.com/scrigno430` (`scrigno430` is probably the version).
Framework files: `servlet/SPPrxy/<hash>/<file>.js` (`stdFunctions.js`,
`visualweb/VisualWEB.js`, `CPJSONStruct.js`, `PageletLib.js`). **seen**

A page is a "portlet" (`jsp/<name>_portlet.jsp`) or a page made of portlets. The page
script makes one object per control: `new ZtVWeb._TC(...)` (text box), `_VC` (hidden
variable), `_SQP` (query), `SPLinkerCtrl` (call to a routine or page). **seen**

## Session

| Item | Value | Status |
| --- | --- | --- |
| Session cookie | `JSESSIONID=<id>.tomcat<n>`, path `/scrigno430`, Secure, HttpOnly | seen |
| Settings cookie | `sprsc=<value>`, path `/scrigno430`. If the value starts with `C`, the browser sends its regional settings first (see Login) | seen |
| Session key | `<meta content="id=<n>~<token> <hex key>, serverdatetime=<YYYYMMDDhhmmss UTC>, servertz=<ms>" name="m_cExtra" />` in each page. New for each session | seen |
| Session ended | Reply header `JSURL-Message: cp_login...`, or a redirect to `jsp/login.jsp`. `jsp/home.jsp` without a session is a short script: `window.location=...'/servlet/cp_login?m_cURL='+'jsp/home.jsp'` | seen |
| Idle timeout, keepalive | Not known | — |
| Logout | Not known | — |

One session per user: a second login of the same user gets error `-100` and the page
offers "Forza accesso" (force login), which disconnects the other user. This server never
uses it. **code**

## Login

1. `GET jsp/login.jsp`. Gives the cookies, the session key and the form. **seen**
2. The page runs the query `gsfr_qcompany_login` (see Queries) to fill the company list
   `g_codazi`. Fields: `COCODAZI` (code), `COTITLE` (name), `SCFLGDEF`. The browser
   selects the first company. A `POST` works before login. **seen**
3. `POST servlet/cp_login`, `application/x-www-form-urlencoded`, a normal form submit (not
   AJAX). **seen**
4. The first reply is HTTP 200 with
   `JSURL-Message: cp_login 'L\'accesso alla funzionalità richiede la rilevazione preventiva dei regional settings dal browser.'`,
   a new `sprsc` cookie that starts with `C`, and
   `<meta http-equiv="refresh" content='3;url=//<host>:443/scrigno430/servlet/cp_login?m_cParameterCache=<id>&m_cDontLoop=<id>'>`.
   The server keeps the form fields under `m_cParameterCache`. **seen**
5. `GET servlet/SPRegionalSettingsGatherer/?decsep=,&milsep=.&datePattern=DD-MM-YYYY&dateTimePattern=DD-MM-YYYY hh:mm:ss&tzo=<minutes, JS getTimezoneOffset>&clientDateTime=<YYYYMMDDhhmmss>`. **seen**
6. `GET` the refresh URL. It runs the login with the kept fields (no password sent
   again). **seen**
   - Success: `302` to `//<host>:443/scrigno430/servlet/../jsp/home.jsp`. The home page
     (about 400 KB) has a new `m_cExtra` key.
   - Failure: `302` to `../jsp/login.jsp?m_cParameterCache=<id>` with
     `JSURL-Message: cp_login '<message>|<code>'`. The login page then shows the result.

Note: the server probably makes the user session at step 3, before it asks for the
regional settings. A client that stops after step 3 can leave a session open, and the
next login of the same user gets `-100`.

Form `m0ect_form` (portlet `gsfr_login_standard`). Fields and start values: **seen**

| Field | Start value | Note |
| --- | --- | --- |
| `m_cUserName`, `m_cPassword` | | Login data |
| `g_codazi` | | Company code (select) |
| `m_cAction` | `login` | |
| `m_cURL` | empty | Page after login |
| `m_cURLOnError` | `jsp/login.jsp` | Page after a failed login |
| `m_cForceLogin` | empty | `S` = force login. Never set it |
| `chkForceLogin` | not checked | Checkbox, not sent |
| `g_codute` | `0.0` | |
| `error` | `0` | |
| `m_cCaptcha` | empty | Captcha text, shown only after failed logins |
| `m_cOTP` | empty | One-time password, if `w_OTPSettings` starts with `S` |
| `w_OTPSettings` | `NA` | `<S/N><mode>`. Mode `U` = OTP for some users only |
| `w_Modal`, `w_mailmodel`, `w_FirstCodAzi`, `g_UserCode`, `g_UserName`, `ssoStatus`, `m_cInstance`, `pLang`, `pUrl`, `g_Idcompany`, `w_GSPRIVACYLINK`, `w_GSPRIVACYBANNER`, `w_viewOTP` | empty | |

On failure the login page comes back. Its script has the result: **seen**

```js
this.error.Value(<code>);
this.Warning.Value('<message>');
```

| Code | Meaning | Status |
| --- | --- | --- |
| `-100` | `Utente già loggato su altra sessione`: user already connected (force login offered) | seen |
| `0` | `Utente non riconosciuto`: wrong user name or password | seen |
| `-101` | System in maintenance | code |
| `-210`, `-211` | Error after login (a log link is shown) | code |

Captcha: in a normal page the script has `this.m_cCaptcha.Hide(); this.image_captcha.Hide();`
after `// Captcha`. If these lines are missing, a captcha is needed. **guess**

## Queries (SQLDataProviderServer)

A page defines its queries in the script: **seen**

```js
this.<name>=new ZtVWeb._SQP(this,{"cmd":"<query name>","cmdHash":"<hex>","parms":"p_a=ctrl_a,p_b",
  "nrows":"10","count":"false","auto_exec":"false",...});
```

- `cmdHash` changes with each session. A client must read it from the page in the same
  session. **seen**
- `parms`: `<query parameter>=<page control>` or one name for both. The value of the
  control is sent. **code**

Request (`VisualWEB.js`, `_doQuery`): `POST servlet/SQLDataProviderServer`,
`application/x-www-form-urlencoded`. **code**

| Field | Value |
| --- | --- |
| `rows` | Rows per page |
| `startrow` | First row (0 = first) |
| `count` | `true` to get the total number of rows |
| `cmdhash` | `cmdHash` of the page |
| `sqlcmd` | Query name |
| `isclientdb` | `false` |
| `<parameter>` | One field per parameter. Dates `YYYY-MM-DD`, date and time `YYYY-MM-DD hh:mm:ss` |
| `queryfilter` | Optional filter, SQL-like (`field = 'x' and ...`) |
| `orderby` | Optional |
| `m_cCheck` | Token, see below |

`POST` works (company list before login). A `GET` with the same fields gets
`ERROR: invalid data`. **seen**

Reply: JSON. If it does not start with `{`, it is encoded with `LibJavascript.xap`
(pass phrase `prova`, 4 hex digits per character). **code**

```json
{"Fields": ["FIELD_A", "FIELD_B"],
 "Data": [["a", 1], ["b", 2], "<bof><eof>,<type letters>,<count>"],
 "Captions": [...], "Totals": {...}}
```

- Last item of `Data`: state string. Second letter `t` = more rows on the server. Type
  letters: one per field (`C` text, `N` number, `D` date, `T` date and time, `L` logical,
  `M` memo). Count `-1` = not counted. **code**
- Error: `{"ERROR": "<message>"}` or plain text `ERROR: <message>`. **code** / **seen**

## m_cCheck token

`LibJavascript.tkn(key, value)` in `stdFunctions.js`. **code**, the Python port
(`sitepainter.check_token`) gives the same output as the JavaScript (tests).

- `key`: session key from `m_cExtra` (`<first> <second>`).
- `value`: query name (`sqlcmd`) for a query; URL path (`/scrigno430/servlet/<name>`) for
  a routine call with `m_cAction`.
- `id = <10 random chars a-z0-9, first a-z><local time YYYYMMDDhhmmss><base><first>`,
  where `base` is `https://<host>:<port>/scrigno430/` (the colon stays when the port is
  empty).
- RC4 key = `<second><id>`. Input = the value as UTF-16LE bytes. The output bytes are
  folded into 8 bytes (XOR stream, the last byte at each position wins), read from the
  position `len % 8`, as hex, with the leading zeros removed.
- Token = `<id> <hex>`.

## Routines (SPLinker)

A page defines its routine calls in the script, each followed by its id: **seen**

```js
this.<name>=new ZtVWeb.SPLinkerCtrl(this,{"servlet":"<routine>","action":"function","entity_type":"routine","parms":"p_a=ctrl_a,p_b",...});
this.<name>.m_cID='<hex>';
```

The `m_cID` changes with each session, like `cmdHash`. **seen**

Call, actions `function` and `async routine`: **seen**

- `POST servlet/<routine>`, `application/x-www-form-urlencoded`.
- Fields: one field per parameter, `m_cAllowedCmds` (the `allowedEntities` value of the
  linker; it changes with each page render), `m_cID`, and `m_cAction=executeAsync` for an
  `async routine`. No `m_cCheck`.
- Reply: HTML. A return value is in `<!-- Function return value:<value> -->`. When the
  routine fails, the text has `\nError message:<message>` before it. A routine without a
  return value answers a page with "Ok routine eseguita.".
- `async routine`: the return value is a message id (a negative or positive integer).
  Then `POST servlet/SPAsyncServlet` with `m_cOp=0`, `m_cAsyncMessageId=<id>` (and the
  `m_cAllowedCmds`, `m_cID` of the `SPLinker_SPAsyncServlet` linker) every second. It
  answers `IN` while the routine runs and `OUT` when it has ended.

Call, action `start` (opens a window): **seen**

- `GET servlet/<routine>?<parameters>&m_cAllowedCmds=...&m_cAction=start&m_cParameterSequence=<names, comma>&m_cMode=hyperlink&m_cID=...&m_cAtExit=close&m_cCheck=<token of /scrigno430/servlet/<routine>>`.

Routine calls can change data. The client uses `write=True` unless the routine is known
to only read. Known to only read: `scr_f_scrigno_*` (ids, user, hotel, settings),
`SPAsyncServlet` (state), and the report routines of the Dashboard di analisi (they fill
work tables for a random report id).

## Home page and menu

- Areas: query `rows:gsfr_fget_apparea` of `jsp/home.jsp` (no parameters). Fields:
  `AACODICE`, `AATITLE`, `AAMENU` (menu file, `scrigno_<area>.vmn`), `AALANDING`,
  `AADEFAULT`, `AAPARENT`, `CHILDNUM`, `LINKMENU`, `AAPRIORITY`, `AAEXTERNALURL`,
  `AAFLGEXTERNAL`. **seen**
- Menu of an area: `GET servlet/SPXMLMenuProvider?file=<AAMENU>&add_login=no&depth=10&start_uid=`
  (the browser uses POST with `depth=1`). Reply: XML `<SPVMNMenu>` with nested
  `<MenuItem>` (`caption`, `link`, `target`, `type`, `uid`, `elements`, `extended`).
  `start_uid=MenuView` gives an empty menu. **seen**
- Links: `../jsp/<page>.jsp` (pages), or `spprintsys_bcontrol?p_CodRep=1&p_CodOut=<report>`
  (print reports). **seen**
- `infinity-mcp menu` lists all items.

## Report pages (pattern)

Most data pages (`jsp/scr_pa_*.jsp`) are made of portlets (`jsp/scr_p_*_portlet.jsp`).
They work in three steps: **seen** in the page scripts, not run yet

1. Routines give the report keys: `scr_f_scrigno_idrandomsession` (session id),
   `scr_f_scrigno_utente_collegato` (user), `scr_f_scrigno_hotel_default_utente`
   (hotel), `scr_f_scrigno_leggi_default` (settings, `pCodiceDefault=<name>`).
2. A routine `scr_r_<report>` (sometimes `..._async`, through `SPAsyncServlet`) runs a
   stored procedure with the filters and the keys. It fills a work table.
3. Queries `scr_q_<report>_*` read the work table with the keys (`w_session_id` or
   `w_idSessione`, `w_session_utente`, ...).

| Page | Portlet with the data | Routine | Queries |
| --- | --- | --- | --- |
| Analisi Produzione ADR e REVPAR `scr_pa_history_forecast.jsp` | `scr_p_history_forecast_portlet.jsp` | `scr_r_history_forecast_async` (`HOTEL`, `STRUTTURA`, `DATADAL`, `DATAAL`, `..._LY`, `NETTOIVA=S`, `INCLUDI_OSPITI=N`, `session_id`, `session_id_ly`) | `scr_q_history_forecast_dati`, `scr_q_history_forecast_datisett` |
| Clienti in casa `scr_pa_rep_hpp_rep_clienti.jsp` | page | `scr_r_hpp_rep_clienti` | `scr_q_report_lista_clienti_totale` (arrivals, departures, staying) |
| Movimenti previsti `scr_pa_rep_crs_rep_movprev.jsp` | `scr_p_rep_crs_rep_movprev_iframe_zoom_portlet.jsp` | `scr_r_rep_crs_rep_movprev` | not seen |
| Bilancio periodico `scr_pa_hpp_rep_bilanciostat.jsp` | `scr_p_hpp_rep_bilanciostat_iframe_tab*_portlet.jsp` | `scr_r_hpp_rep_bilanciostat` | not seen |
| Incassi per periodo `scr_pa_riepilogo_incassi.jsp` | page | `scr_r_rep_hpp_rep_contiemessi(_async)` | not seen |
| Disponibilità `scr_pa_crs_visualizza_disponibilita.jsp` | `scr_p_crs_visualizza_disponibilita_portlet.jsp` | not seen | not seen |

## Dashboard di analisi (Datawarehouse)

Page `jsp/scr_pa_rep_odc_star_rep.jsp` (all portlets in one page). Recorded with a
browser on 2026-12-15. **seen**

1. Values: `scr_f_scrigno_utente_collegato` (user), `scr_f_scrigno_hotel_default_utente`
   (hotel code), query `scr_q_rep_odc_star_rep_codice_valuta` (`albergo`; fields
   `CODICE_VALUTA_HOTEL`, `CODICE_VALUTA_CENTRO`), `scr_f_scrigno_leggi_default` with
   `pCodiceDefault=STARREP_VALUTA_ALTERNATIVA` (else `SCRIGNOREP_VALUTA_ALTERNATIVA` +
   ` e.r.>>`) and `SCRIGNOREP_DDAY`.
2. `scr_f_scrigno_idrandomsession`: report id (`idSessione`).
3. `scr_r_rep_odc_star_rep_stored_procedure` (function) with `NOME_FUNZIONE=SCRIVI_STRINGA`
   and the 203 filter parameters.
4. `scr_r_rep_odc_star_rep_stored_procedure_async` (async routine) with
   `NOME_FUNZIONE=PREVISIONE` (or `CONSOLIDATO`, `PACE`) and the same parameters. Wait
   with `SPAsyncServlet` (about 60 s for 17 days).
5. Query `scr_q_rep_odc_star_rep_prev_conta` (or `_cons_conta`, `_pace_conta`) with
   `idSessione`, `utenteCollegato`, `sessionData`: field `N_RIGHE`. 0 = no data.
6. `spprintsys_bcontrol` (start) with `p_CodOut=scr_odc_star_rep`, `p_CodRep=<n>`,
   `idSessione`, `utenteCollegato`, `sessionData`. The page has
   `DeclareWVs(false,false,'<report name>','<report parameters>', ...)`.
7. `POST servlet/Report` with `ReportName`, `m_cAction=execute` and `m_cWv`: text lines
   `Rows=0`, then `0\u0023<name>=<value>` (the 6 characters `\u0023`), with
   `parms=<report parameters>`, `outputFormat=XLSX` (or `XLS`, `PDF`),
   `mode=DOWNLOAD`, `FileName`, `printTitle`. Reply: the file
   (`Content-Disposition: attachment`).

Parameters (event emitters of the portlets; `S`/`N` unless written):

| Group | Parameters |
| --- | --- |
| Main | `hotel`, `alb` (hotel code), `checkmultihotel`, `multihotel`, `struttura` (empty = all), `tipo_analisi` (`C` consolidato, `P` previsione, `A` pace), `radio_periodo_date` (`P` periodo, `D` date), `tab` (1 periodo C/P, 2 date C/P, 3 and 4 pace), `idSessione`, `utenteCollegato`, `sessionData` |
| Date (tab 2) | `s2_dal`, `s2_al` (YYYY-MM-DD), `s2_tipo_periodo` (`T` sum, `G` each day, `S` by week, `W` week and weekday, `D` weekday), `s2_n_settimane`, last year `s2_c_act` (`C`), `s2_c_budd` (`B`), `s2_c_ford` (`F`, On the Books), `s2_c_ford_prev` (`F`, Forecast); previous years `s2_l_act` (`C`), `s2_l_budd` (`B`), `s2_l_ford` (`F`, OTB alla stessa data) |
| DATI | `d1_apt` Ricavi Appartamento, `d1_aptp`, `d1_rom` Room Nights, `d1_romp`, `d1_arr` ADR, `d1_rep` RevPar, `d1_dis` Camere disponibili, `d1_roc` % occupate, `d1_bed` BedNights (always `S`), `d1_arv` Arrivi, `d1_sgm` Soggiorno medio, `d1_sco`, `d1_pickup`, `d1_pickup2`, `d1_tho`, `d1_sconti_percentuali` (`S`) |
| SEGMENTI | `d2_segmenti` (`S` semplici), `d2_riep` Riepilogo, `d2_ttm` Trattamento, `d2_ven` Tipo camera venduta, `d2_ass` Tipo camera assegnata, `d2_scan`, `d2_sob`, `d2_smer`, `d2_tob`, `d2_tar`, `d2_con`, `d2_ori`, `d2_naz`, `d2_nazm`, `d2_pac`, `d2_tic`, `d2_cass`, `d2_cnv`, `d2_comm`, ... |
| CLIENTI | `d2_clip` Analisi Clienti (the page then also sets `d2c_naz_cli=S`) |
| STATO PRENO | `d3_gar`, `d3_opz` Opzionate, `d3_dep`, `d3_off`, `d3_wl` (consolidato: all `N`, `d3_cancellazioni=2`) |
| ALTRI | `d5_vediseparati` Distinct, `d5_sceglitutti` Full, `d5_calcolo_roomnights` (`B`), `d5_vedi_infant` (`S`) |

`p_CodRep` (page function `fai_stampa`): previsione 3 base, 4 children, 13 day, 17
client country, 14 day+children, 16 children+country, 18 day+country, 15 all;
consolidato 1, 2, 7, 10, 8, 9, 11, 12 in the same order. Children = `d5_vedi_infant=S`
(default). Country = `d2_clip=S` and `d2c_naz_cli=S`.

The report is one sheet: 2 header rows with the filters, then one row per day, segment
and data type, 157 columns for the example.

Format XLS (Stampa > Formato XLS > Scarica, as the hotel uses it): the same sheet
"Doc 1", plus Scrigno's Excel macros (VBA modules `MAIN`, `Riepiloghi`, `Numerici`,
`Grafici`). When the user opens the file in Excel and enables the macros, they make the
sheets Riepilogo, TipoVenduta, TipoAssegnata, Trattamento (pivot tables, one for each
chosen segment) and DBase (raw data, 59 columns). The server never runs the macros.
XLSX has no macros: only "Doc 1". The print window has a field for an Excel model
(`tbModelXls`, `w_docModel`), empty for this report: the macros come with the report.
Checked 2026-12-16: the file from the tool and the file from the browser have the same
sheet and the same macros. **seen**
