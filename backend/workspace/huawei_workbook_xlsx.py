"""Common OOXML packaging for generated Huawei workbooks."""

from io import BytesIO
import re
from xml.etree import ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile

from workspace.huawei_xlsx import MAIN, PACKAGE, REL


INVALID_XML = re.compile(r"[^\x09\x0A\x0D\x20-\uD7FF\uE000-\uFFFD\U00010000-\U0010FFFF]")


def add_element(parent: ET.Element, tag: str, **attrs) -> ET.Element:
    return ET.SubElement(parent, tag, {key: str(value) for key, value in attrs.items()})


def inline_cell(row: ET.Element, ref: str, value: str, style: int) -> None:
    if len(value.encode("utf-16-le", errors="surrogatepass")) > 65_534 or INVALID_XML.search(value):
        raise ValueError("Isi sel melebihi batas Excel atau mengandung karakter tidak valid.")
    cell = add_element(row, "c", r=ref, s=style, t="inlineStr")
    # Text stays literal even when its first character is an equals sign.
    add_element(add_element(cell, "is"), "t", **{"xml:space": "preserve"}).text = value


def write_workbook(
    sheets: list[tuple[str, ET.Element]], styles: ET.Element, *, recalculate: bool = False,
) -> bytes:
    add = add_element
    content_types = ET.Element("Types", xmlns="http://schemas.openxmlformats.org/package/2006/content-types")
    add(content_types, "Default", Extension="rels", ContentType="application/vnd.openxmlformats-package.relationships+xml")
    add(content_types, "Default", Extension="xml", ContentType="application/xml")
    workbook_parts = [
        ("workbook.xml", "sheet.main"),
        ("styles.xml", "styles"),
        *((f"worksheets/sheet{index}.xml", "worksheet") for index in range(1, len(sheets) + 1)),
    ]
    for path, kind in workbook_parts:
        add(content_types, "Override", PartName=f"/xl/{path}",
            ContentType=f"application/vnd.openxmlformats-officedocument.spreadsheetml.{kind}+xml")

    root_rels = ET.Element("Relationships", xmlns=PACKAGE)
    add(root_rels, "Relationship", Id="rId1", Type=f"{REL}/officeDocument", Target="xl/workbook.xml")
    workbook = ET.Element("workbook", {"xmlns": MAIN, "xmlns:r": REL})
    add(add(workbook, "bookViews"), "workbookView")
    sheet_list = add(workbook, "sheets")
    workbook_rels = ET.Element("Relationships", xmlns=PACKAGE)
    parts = {
        "[Content_Types].xml": content_types,
        "_rels/.rels": root_rels,
        "xl/workbook.xml": workbook,
        "xl/_rels/workbook.xml.rels": workbook_rels,
        "xl/styles.xml": styles,
    }
    for index, (name, worksheet) in enumerate(sheets, start=1):
        rid = f"rId{index}"
        path = f"worksheets/sheet{index}.xml"
        add(sheet_list, "sheet", name=name, sheetId=index, **{"r:id": rid})
        add(workbook_rels, "Relationship", Id=rid, Type=f"{REL}/worksheet", Target=path)
        parts[f"xl/{path}"] = worksheet
    add(workbook_rels, "Relationship", Id=f"rId{len(sheets) + 1}", Type=f"{REL}/styles", Target="styles.xml")
    if recalculate:
        add(workbook, "calcPr", calcMode="auto", fullCalcOnLoad=1)

    output = BytesIO()
    with ZipFile(output, "w", compression=ZIP_DEFLATED) as archive:
        for path, part in parts.items():
            archive.writestr(path, ET.tostring(part, encoding="utf-8", xml_declaration=True))
    return output.getvalue()
