from infinity_mcp.menu import parse_menu

MENU = """<?xml version="1.0" encoding="UTF-8"?>
<SPVMNMenu>
<MenuItem>
<caption>Listini</caption>
<MenuItem>
<caption>Listino&#x20;Servizi</caption>
<link>../jsp/sample_list.jsp</link>
<target>main</target>
<type>Page</type>
<uid>AAAAAAAAAA</uid>
<elements>0</elements>
</MenuItem>
<icon></icon>
<link></link>
<uid>BBBBBBBBBB</uid>
<elements>1</elements>
</MenuItem>
<MenuItem>
<caption>Report</caption>
<link>spprintsys_bcontrol?p_CodRep=1&amp;p_CodOut=sample</link>
<type>Page</type>
<uid>CCCCCCCCCC</uid>
</MenuItem>
</SPVMNMenu>"""


def test_parse_menu():
    items = parse_menu(MENU, ("Revenue",))
    assert [(i.path, i.link) for i in items] == [
        (("Revenue", "Listini", "Listino Servizi"), "../jsp/sample_list.jsp"),
        (("Revenue", "Report"), "spprintsys_bcontrol?p_CodRep=1&p_CodOut=sample"),
    ]
