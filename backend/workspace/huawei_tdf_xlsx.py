"""Write the fixed TDF workbook layout using the standard library."""

from textwrap import wrap
from xml.etree import ElementTree as ET

from workspace.huawei_workbook_xlsx import add_element as _add, inline_cell, write_workbook
from workspace.huawei_xlsx import MAIN


HEADERS = (
    "Location", "Local NE", "Local Operator", "Service", "Local Service IP",
    "Local Physical Port IP", "Gateway IP", "NFV VLAN", "Datacom VRF Name",
)
WIDTHS = (14, 15, 17, 18, 46, 25, 43, 16, 26)


def _height(values: tuple[str, ...]) -> int:
    lines = max(
        sum(max(1, len(wrap(line, width - 2))) for line in value.split("\n"))
        for width, value in zip(WIDTHS, values, strict=True)
    )
    return min(409, max(30, lines * 15 + 6))


def _worksheet(metadata: tuple[str, ...], services: list[tuple[str, ...]]) -> ET.Element:
    sheet = ET.Element("worksheet", xmlns=MAIN)
    _add(sheet, "sheetFormatPr", defaultRowHeight=15)
    cols = _add(sheet, "cols")
    for col, width in enumerate(WIDTHS, start=1):
        _add(cols, "col", min=col, max=col, width=width, customWidth=1)
    body = _add(sheet, "sheetData")

    header = _add(body, "row", r=1, ht=_height(HEADERS), customHeight=1)
    for col, name in enumerate(HEADERS):
        inline_cell(header, f"{chr(65 + col)}1", name, 2 if col == len(HEADERS) - 1 else 1)
    for index, service in enumerate(services, start=2):
        values = (*metadata, *service) if index == 2 else ("", "", "", *service)
        row = _add(body, "row", r=index, ht=_height(values), customHeight=1)
        for col, value in enumerate(values):
            inline_cell(row, f"{chr(65 + col)}{index}", value, 3)
    if len(services) > 1:
        merged = _add(sheet, "mergeCells", count=len(metadata))
        for col in "ABC":
            _add(merged, "mergeCell", ref=f"{col}2:{col}{len(services) + 1}")
    return sheet


def _styles() -> ET.Element:
    styles = ET.Element("styleSheet", xmlns=MAIN)
    fonts = _add(styles, "fonts", count=2)
    for bold in (False, True):
        font = _add(fonts, "font")
        if bold:
            _add(font, "b")
        _add(font, "sz", val=11)
        _add(font, "name", val="Calibri")
    fills = _add(styles, "fills", count=5)
    for kind in ("none", "gray125"):
        _add(_add(fills, "fill"), "patternFill", patternType=kind)
    for color in ("FFFFFF00", "FFDCE6F1", "FFEBF1DE"):
        fill = _add(_add(fills, "fill"), "patternFill", patternType="solid")
        _add(fill, "fgColor", rgb=color)
        _add(fill, "bgColor", indexed=64)
    borders = _add(styles, "borders", count=2)
    for styled in (False, True):
        border = _add(borders, "border")
        for side in ("left", "right", "top", "bottom"):
            _add(border, side, **({"style": "thin"} if styled else {}))
        _add(border, "diagonal")
    _add(_add(styles, "cellStyleXfs", count=1), "xf", numFmtId=0, fontId=0, fillId=0, borderId=0)
    cell_formats = _add(styles, "cellXfs", count=4)
    _add(cell_formats, "xf", numFmtId=0, fontId=0, fillId=0, borderId=0, xfId=0)
    for font, fill in ((1, 2), (1, 3), (0, 4)):
        xf = _add(cell_formats, "xf", numFmtId=0, fontId=font, fillId=fill, borderId=1,
                  xfId=0, applyFont=1, applyFill=1, applyBorder=1, applyAlignment=1)
        _add(xf, "alignment", vertical="top", wrapText=1)
    _add(_add(styles, "cellStyles", count=1), "cellStyle", name="Normal", xfId=0, builtinId=0)
    return styles


def write_tdf_xlsx(
    location: str,
    local_ne: str,
    local_operator: str,
    services: list[tuple[str, ...]],
) -> bytes:
    pool = ET.Element("worksheet", xmlns=MAIN)
    _add(pool, "sheetData")
    return write_workbook([
        ("TDF", _worksheet((location, local_ne, local_operator), services)),
        (f"IP Pool {local_ne}", pool),
    ], _styles())
