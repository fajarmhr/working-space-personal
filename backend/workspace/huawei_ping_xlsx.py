"""One Excel result workbook per Huawei batch ping interface."""

from collections import Counter
import re
from xml.etree import ElementTree as ET

from workspace.huawei_workbook_xlsx import add_element as _add, inline_cell, write_workbook
from workspace.huawei_xlsx import MAIN


SHEET_NAMES = {"s1u": "PING S1U Script", "gn": "PING GN Script", "om": "PING OM Script"}
HEADERS = ("Source IP", "Dest IP", "Vrf", "Script", "Result", "Status")
WIDTHS = (23, 23, 21, 64, 31, 11, 3, 12, 10, 14)
RESULT_FIELDS = ("source_ip", "destination_ip", "vpn", "command")
WHITESPACE = str.maketrans("\r\n\t", "   ")


def _result_state(raw: str, marker: str, windows: bool, statuses: tuple[str, ...]) -> tuple[str, float | None, str]:
    normalized = re.sub(r" +", " ", raw.translate(WHITESPACE)).strip(" ").upper()
    if normalized in statuses:
        return normalized, None, normalized
    before, found, after = normalized.partition(marker)
    token = before[-64:].strip().rsplit(" ", 1)[-1]
    if windows:
        token = token.removeprefix("(")
    if not found or marker in after or not re.fullmatch(r"[+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)", token):
        return normalized, None, ""
    loss = float(token)
    status = ("OK" if loss == 0 else "NOK") if 0 <= loss <= 100 else ""
    return normalized, loss, status


def _formula_cell(row: ET.Element, ref: str, formula: str, value: str | int | float | None, style: int) -> None:
    cached_value = "" if value is None else str(value)
    kind = "str" if isinstance(value, str) or value is None else "n"
    cell = _add(row, "c", r=ref, s=style, t=kind)
    _add(cell, "f").text = formula
    _add(cell, "v").text = cached_value


def _result_formulas(row: ET.Element, index: int, raw: str, windows: bool, statuses: tuple[str, ...]) -> str:
    marker = "% LOSS" if windows else "% PACKET LOSS"
    normalized, loss, status = _result_state(raw, marker, windows, statuses)
    result, clean, metric = f"E{index}", f"K{index}", f"L{index}"
    manual_status = ",".join(f'{clean}="{value}"' for value in statuses)
    _formula_cell(
        row, f"F{index}",
        f'IF(OR({manual_status}),{clean},'
        f'IF(AND(ISNUMBER({metric}),{metric}>=0,{metric}<=100),IF({metric}=0,"OK","NOK"),""))',
        status, 4,
    )
    _formula_cell(
        row, clean,
        f'UPPER(TRIM(SUBSTITUTE(SUBSTITUTE(SUBSTITUTE({result},CHAR(13)," "),CHAR(10)," "),CHAR(9)," ")))',
        normalized, 0,
    )
    position = f'SEARCH("{marker}",{clean})'
    tail = f"TRIM(RIGHT(LEFT({clean},{position}-1),64))"
    # The prefix keeps bare numeric input textual through SUBSTITUTE.
    token = f'TRIM(RIGHT(SUBSTITUTE("x "&{tail}," ",REPT(" ",64)),64))'
    if windows:
        token = f'IF(LEFT({token},1)="(",MID({token},2,64),{token})'
    _formula_cell(
        row, metric,
        f'IFERROR(IF(OR(LEN({token})=0,IFERROR(SEARCH("{marker}",{clean},{position}+1),0)>0,'
        f'RIGHT({tail},1)="%"),"",_xlfn.NUMBERVALUE({token},".",CHAR(1))),"")',
        loss, 0,
    )
    return status


def _reviewed_result(row: ET.Element, index: int, item: dict) -> str:
    loss = item.get("loss_percent")
    status = item.get("status", "")
    if loss is None:
        if status != "":
            raise ValueError("Status hasil ping OM memerlukan packet loss.")
        return ""
    if type(loss) not in (int, float) or not 0 <= loss <= 100:
        raise ValueError("Packet loss ping OM harus 0–100%.")
    if status not in (("NOK", "NA") if loss == 100 else ("OK",)):
        raise ValueError("Status hasil ping OM tidak sesuai dengan packet loss.")
    inline_cell(row, f"F{index}", status, 4)
    _add(_add(row, "c", r=f"G{index}", s=5, t="n"), "v").text = str(loss / 100)
    return status


def _worksheet(kind: str, rows: list[dict], reviewed: bool) -> ET.Element:
    windows = kind == "om"
    manual_statuses = ("OK", "NOK", "NA") if windows else ("OK", "NOK")
    sheet = ET.Element("worksheet", xmlns=MAIN)
    view = _add(_add(sheet, "sheetViews"), "sheetView", workbookViewId=0, showGridLines=0)
    _add(view, "pane", ySplit=1, topLeftCell="A2", activePane="bottomLeft", state="frozen")
    _add(view, "selection", pane="bottomLeft", activeCell="A2", sqref="A2")
    _add(sheet, "sheetFormatPr", defaultRowHeight=30)
    columns = _add(sheet, "cols")
    widths = (*WIDTHS[:3], 28, *WIDTHS[4:]) if windows else WIDTHS
    if reviewed:
        widths = (*widths[:4], 46, widths[5], 17, *widths[7:])
    for index, width in enumerate(widths, start=1):
        _add(columns, "col", min=index, max=index, width=width, customWidth=1,
             **({"hidden": 1} if windows and index == 3 else {}))
    if not reviewed:
        # Keep calculated normalization visible through Excel's Unhide command.
        _add(columns, "col", min=11, max=12, width=16, customWidth=1, hidden=1)
    body = _add(sheet, "sheetData")
    header = _add(body, "row", r=1, ht=23, customHeight=1)
    headings = ("Source", *HEADERS[1:]) if windows else HEADERS
    summary_headings = ("Result", "Count", "Percentage")
    if reviewed:
        header_columns = "ABCDEFGHIJ"
        headings = (*headings, "Packet loss", *summary_headings)
    else:
        header_columns = "ABCDEFHIJKL"
        headings = (*headings, *summary_headings, "Normalized result", "Packet loss")
    for column, text in zip(header_columns, headings, strict=True):
        inline_cell(header, f"{column}1", text, 1)

    statuses: Counter[str] = Counter()
    last_row = len(rows) + 1
    result_range = f"$F$2:$F${last_row}"
    for index in range(2, max(last_row, len(manual_statuses) + 2) + 1):
        row = _add(body, "row", r=index)
        if index <= last_row:
            item = rows[index - 2]
            for column, field in zip("ABCD", RESULT_FIELDS, strict=True):
                inline_cell(row, f"{column}{index}", item[field], 2)
            raw = item.get("result", item.get("status", ""))
            if raw is None:
                raw = ""
            if not isinstance(raw, str):
                raise ValueError("Hasil ping harus berupa teks.")
            inline_cell(row, f"E{index}", raw, 3)
            if reviewed:
                status = _reviewed_result(row, index, item)
            else:
                status = _result_formulas(row, index, raw, windows, manual_statuses)
            statuses[status] += 1

    completed = statuses["OK"] + statuses["NOK"]
    for index, status in enumerate((*manual_statuses, "Pending"), start=2):
        row = body[index - 1]
        inline_cell(row, f"H{index}", status, 2)
        if status == "Pending":
            _formula_cell(row, f"I{index}", f"ROWS({result_range})-SUM($I$2:$I${index - 1})", statuses[""], 4)
        else:
            count = statuses[status]
            _formula_cell(row, f"I{index}", f"COUNTIF({result_range},H{index})", count, 4)
            if status in {"OK", "NOK"}:
                _formula_cell(row, f"J{index}", f'IF(SUM($I$2:$I$3)=0,"",I{index}/SUM($I$2:$I$3))',
                              count / completed if completed else None, 5)
        # The OOXML cell sequence follows column order.
        row[:] = sorted(row, key=lambda cell: cell.get("r")[0])

    last_column = "G" if reviewed else "F"
    _add(sheet, "autoFilter", ref=f"A1:{last_column}{last_row}")
    conditional = _add(sheet, "conditionalFormatting", sqref=f"F2:F{last_row}")
    for index, status in enumerate(("OK", "NOK")):
        rule = _add(conditional, "cfRule", type="cellIs", operator="equal", dxfId=index, priority=index + 1)
        _add(rule, "formula").text = f'"{status}"'
    return sheet


def _styles() -> ET.Element:
    styles = ET.Element("styleSheet", xmlns=MAIN)
    fonts = _add(styles, "fonts", count=2)
    for index in range(2):
        font = _add(fonts, "font")
        if index:
            _add(font, "b")
        _add(font, "sz", val=11)
        _add(font, "color", rgb="FFFFFFFF" if index else "FF172637")
        _add(font, "name", val="Calibri")
    fills = _add(styles, "fills", count=4)
    for kind in ("none", "gray125"):
        _add(_add(fills, "fill"), "patternFill", patternType=kind)
    for color in ("FF244566", "FFFFF5DC"):
        fill = _add(_add(fills, "fill"), "patternFill", patternType="solid")
        _add(fill, "fgColor", rgb=color)
        _add(fill, "bgColor", indexed=64)
    border = _add(_add(styles, "borders", count=1), "border")
    for name in ("left", "right", "top", "bottom", "diagonal"):
        _add(border, name)
    _add(_add(styles, "cellStyleXfs", count=1), "xf", numFmtId=0, fontId=0, fillId=0, borderId=0)
    formats = _add(styles, "cellXfs", count=6)
    _add(formats, "xf", numFmtId=0, fontId=0, fillId=0, borderId=0, xfId=0)
    for font, fill, number_format, horizontal in (
        (1, 2, 0, "left"), (0, 0, 0, "left"), (0, 3, 49, "left"), (0, 0, 0, "center"), (0, 0, 10, "center"),
    ):
        style = _add(formats, "xf", numFmtId=number_format, fontId=font, fillId=fill, borderId=0, xfId=0,
                     applyFont=1, applyFill=1, applyNumberFormat=1, applyAlignment=1)
        _add(style, "alignment", horizontal=horizontal, vertical="center", wrapText=1)
    _add(_add(styles, "cellStyles", count=1), "cellStyle", name="Normal", xfId=0, builtinId=0)
    differential = _add(styles, "dxfs", count=2)
    for text, background in (("FF19663B", "FFE6F5EB"), ("FF982929", "FFFBE8E6")):
        rule = _add(differential, "dxf")
        _add(_add(rule, "font"), "color", rgb=text)
        fill = _add(_add(rule, "fill"), "patternFill", patternType="solid")
        _add(fill, "fgColor", rgb=background)
        _add(fill, "bgColor", rgb=background)
    return styles


def write_ping_xlsx(kind: str, rows: list[dict], *, reviewed: bool = False) -> bytes:
    if not isinstance(kind, str) or kind not in SHEET_NAMES:
        raise ValueError("Pilih interface ping S1U, GN, atau OM.")
    if not rows or len(rows) > 1_048_575:
        raise ValueError("Jumlah baris hasil ping harus 1–1.048.575.")
    if reviewed and kind != "om":
        raise ValueError("Ekspor hasil log ping hanya tersedia untuk OM.")
    return write_workbook([(SHEET_NAMES[kind], _worksheet(kind, rows, reviewed))], _styles(), recalculate=True)
