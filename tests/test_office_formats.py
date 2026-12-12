"""XLSX and PPTX text extraction. The packages are built here by hand (no Office library needed), so the tests
pin the exact XML the readers rely on: shared strings, inline strings, booleans, gaps between cells, sheet order,
slide order from presentation.xml (not file names), speaker notes, and the safety limits."""
import io
import zipfile

import pytest

from core.errors import ApiError
from services import knowledge as K

MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG = "http://schemas.openxmlformats.org/package/2006/relationships"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
P = "http://schemas.openxmlformats.org/presentationml/2006/main"


def pack(parts: dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, text in parts.items():
            z.writestr(name, text)
    return buf.getvalue()


def rels(*items):
    body = "".join(f'<Relationship Id="{i}" Type="{t}" Target="{target}"/>' for i, t, target in items)
    return f'<?xml version="1.0"?><Relationships xmlns="{PKG}">{body}</Relationships>'


def xlsx() -> bytes:
    return pack({
        "xl/workbook.xml": f'<workbook xmlns="{MAIN}" xmlns:r="{REL}"><sheets>'
                           '<sheet name="Grahas" sheetId="1" r:id="rId1"/><sheet name="Empty" sheetId="2" r:id="rId2"/>'
                           '<sheet name="Notes" sheetId="3" r:id="rId3"/></sheets></workbook>',
        "xl/_rels/workbook.xml.rels": rels(("rId1", REL + "/worksheet", "worksheets/sheet1.xml"),
                                           ("rId2", REL + "/worksheet", "worksheets/sheet2.xml"),
                                           ("rId3", REL + "/worksheet", "worksheets/sheet3.xml"),
                                           ("rId9", REL + "/sharedStrings", "sharedStrings.xml")),
        "xl/sharedStrings.xml": f'<sst xmlns="{MAIN}"><si><t>Graha</t></si><si><t>Rashi</t></si>'
                                '<si><r><t>Su</t></r><r><t>rya</t></r></si><si><t>Mesha</t></si></sst>',
        "xl/worksheets/sheet1.xml": f'<worksheet xmlns="{MAIN}"><sheetData>'
                                    '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c><c r="C1" t="inlineStr"><is><t>Degree</t></is></c></row>'
                                    '<row r="2"><c r="A2" t="s"><v>2</v></c><c r="B2" t="s"><v>3</v></c><c r="C2"><f>1+9</f><v>10.5</v></c></row>'
                                    '<row r="3"><c r="A3" t="inlineStr"><is><t>Vakri</t></is></c><c r="C3" t="b"><v>0</v></c></row>'
                                    '</sheetData></worksheet>',
        "xl/worksheets/sheet2.xml": f'<worksheet xmlns="{MAIN}"><sheetData/></worksheet>',
        "xl/worksheets/sheet3.xml": f'<worksheet xmlns="{MAIN}"><sheetData><row r="1"><c r="B1" t="inlineStr"><is><t>only B</t></is></c></row></sheetData></worksheet>',
    })


def slide(*paras):
    body = "".join(f"<a:p><a:r><a:t>{t}</a:t></a:r></a:p>" for t in paras)
    return f'<p:sld xmlns:p="{P}" xmlns:a="{A}"><p:cSld><p:spTree><p:sp><p:txBody>{body}</p:txBody></p:sp></p:spTree></p:cSld></p:sld>'


def pptx() -> bytes:
    return pack({
        # presentation order is slide2.xml first: order comes from sldIdLst, not from file names
        "ppt/presentation.xml": f'<p:presentation xmlns:p="{P}" xmlns:r="{REL}"><p:sldIdLst>'
                                '<p:sldId id="256" r:id="rId7"/><p:sldId id="257" r:id="rId6"/></p:sldIdLst></p:presentation>',
        "ppt/_rels/presentation.xml.rels": rels(("rId6", REL + "/slide", "slides/slide1.xml"),
                                                ("rId7", REL + "/slide", "slides/slide2.xml")),
        "ppt/slides/slide1.xml": slide("Dasha basics", "Vimshottari is 120 years"),
        "ppt/slides/slide2.xml": slide("Introduction"),
        "ppt/slides/_rels/slide1.xml.rels": rels(("rId1", REL + "/notesSlide", "../notesSlides/notesSlide1.xml")),
        "ppt/notesSlides/notesSlide1.xml": slide("Say: the Moon's nakshatra sets the start", "2"),
    })


def test_xlsx_sheets_rows_and_cell_types():
    out = K.extract("chart.xlsx", xlsx())
    assert [loc for loc, _ in out] == ["sheet: Grahas", "sheet: Notes"]           # empty sheet skipped
    assert out[0][1].splitlines() == ["Graha | Rashi | Degree", "Surya | Mesha | 10.5", "Vakri |  | FALSE"]
    assert out[1][1] == " | only B"                                                  # column gap kept


def test_pptx_slides_in_presentation_order_with_notes():
    out = K.extract("talk.pptx", pptx())
    assert out == [("slide 1", "Introduction"),
                   ("slide 2", "Dasha basics\nVimshottari is 120 years\nNotes:\nSay: the Moon's nakshatra sets the start")]


def test_office_files_go_through_the_isolated_parser():
    assert {".xlsx", ".pptx"} <= K.ISOLATED_SUFFIXES and ".xlsx" in K.SUPPORTED
    assert K.extract_isolated("chart.xlsx", xlsx())[0][0] == "sheet: Grahas"


@pytest.mark.parametrize("name,data,code", [
    ("x.xlsx", b"not a zip", "content_mismatch"),
    ("x.pptx", pack({"ppt/presentation.xml": f'<p:presentation xmlns:p="{P}"/>'}), "no_text"),
    ("x.xlsx", pack({"xl/workbook.xml": '<!DOCTYPE x [<!ENTITY a "b">]><workbook/>'}), "corrupt"),
    ("x.pptx", pack({"other.xml": "<a/>"}), "corrupt"),
])
def test_bad_office_files_are_refused_cleanly(name, data, code):
    with pytest.raises(ApiError) as e:
        K.extract(name, data)
    assert e.value.code == code and e.value.status == 422


def test_relationship_targets_cannot_leave_the_package():
    data = pack({
        "xl/workbook.xml": f'<workbook xmlns="{MAIN}" xmlns:r="{REL}"><sheets><sheet name="S" r:id="rId1"/></sheets></workbook>',
        "xl/_rels/workbook.xml.rels": rels(("rId1", REL + "/worksheet", "../../etc/passwd")),
    })
    with pytest.raises(ApiError):
        K.extract("x.xlsx", data)


def test_cell_limit(monkeypatch):
    monkeypatch.setattr(K, "MAX_OFFICE_CELLS", 3)
    with pytest.raises(ApiError) as e:
        K.extract("x.xlsx", xlsx())
    assert "cells" in e.value.message
