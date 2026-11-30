"""Batch Ping import regression cases with synthetic documentation addresses."""

from io import BytesIO
from ipaddress import IPv4Network
import unittest
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZipFile

from workspace.huawei_ping_inputs import read_ping_tdf, read_ran_destinations
from workspace.huawei_xlsx import MAIN, PACKAGE, REL, read_xlsx
from workspace.tests.test_huawei_lld import letters


def worksheet(rows, merges=()):
    parts = []
    for row, values in rows.items():
        cells = []
        for col, value in enumerate(values, start=1):
            if value:
                cells.append(f'<c r="{letters(col)}{row}" t="inlineStr"><is><t>{escape(value)}</t></is></c>')
        parts.append(f'<row r="{row}">{"".join(cells)}</row>')
    merged = "".join(f'<mergeCell ref="{cell_range}"/>' for cell_range in merges)
    return (
        f'<worksheet xmlns="{MAIN}"><sheetData>{"".join(parts)}</sheetData>'
        f"<mergeCells>{merged}</mergeCells></worksheet>"
    )


def workbook(sheets, extra=None):
    output = BytesIO()
    with ZipFile(output, "w", ZIP_DEFLATED) as archive:
        titles = []
        relationships = []
        for index, (name, contents) in enumerate(sheets.items(), start=1):
            titles.append(f'<sheet name="{name}" sheetId="{index}" r:id="rId{index}"/>')
            relationships.append(f'<Relationship Id="rId{index}" Target="worksheets/sheet{index}.xml"/>')
            archive.writestr(f"xl/worksheets/sheet{index}.xml", contents)
        archive.writestr("xl/workbook.xml", (
            f'<workbook xmlns="{MAIN}" xmlns:r="{REL}"><sheets>{"".join(titles)}</sheets></workbook>'
        ))
        archive.writestr("xl/_rels/workbook.xml.rels", (
            f'<Relationships xmlns="{PACKAGE}">{"".join(relationships)}</Relationships>'
        ))
        for name, contents in (extra or {}).items():
            archive.writestr(name, contents)
    return output.getvalue()


def ping_tdf_fixture(extra=None):
    tdf = worksheet({
        1: ("TDF example",),
        3: ("Local NE", "Service", "Local Service IP", "Datacom VRF Name", "Destination IP"),
        4: ("UPFLAB01", "S1U", "192.0.2.3/32(N3)\n192.0.2.4", "LAB_S1U"),
        5: ("", "Gn", "192.0.2.10/32(Gn)\n192.0.2.11/32", "LAB_GN", "198.51.100.1\n198.51.100.2"),
        6: ("", "", "", "", "198.51.100.3"),
        7: ("", "", "", "", "198.51.100.4"),
        8: ("", "Gn (N4)", "192.0.2.12", "LAB_N4", "198.51.100.5"),
        9: ("", "OM", "- 192.0.2.32/29\n- 192.0.2.34/29\n192.0.2.39/29\n192.0.2.11\n"
            "192.0.2.40 - 192.0.2.48\n192.0.2.50–55", "LAB_OM", "999.999.999.999"),
        10: ("", "", "", "DIFFERENT_OM_VRF"),
    }, ("A4:A10", "B5:B6", "C5:C7", "D5:D7"))
    unrelated = worksheet({20_001: ("row exceeds limit",)})
    return workbook({"TDF": tdf, "Other tab": unrelated}, extra=extra)


class HuaweiPingInputsTests(unittest.TestCase):
    def test_reads_txt_csv_and_xlsx_with_stable_vpn_dedupe(self):
        txt = "\ufeff198.51.100.1\r\n198.51.100.2\r\n198.51.100.1\r\n".encode()
        self.assertEqual(read_ran_destinations(txt, "targets.TXT"), [
            {"address": "198.51.100.1", "vpn": ""},
            {"address": "198.51.100.2", "vpn": ""},
        ])
        csv = ("VPN Name;IP RAN\nLAB_ONE;198.51.100.1\n"
               "LAB_TWO;198.51.100.1\nLAB_ONE;198.51.100.1\n;198.51.100.2").encode("utf-16")
        xlsx = workbook({"Targets": worksheet({
            1: ("VPN name", "IP eNodeB"),
            2: ("LAB_ONE", "198.51.100.1"),
            3: ("LAB_TWO", "198.51.100.1"),
            4: ("LAB_ONE", "198.51.100.1"),
            5: ("", "198.51.100.2"),
        })})
        expected = [
            {"address": "198.51.100.1", "vpn": "LAB_ONE"},
            {"address": "198.51.100.1", "vpn": "LAB_TWO"},
            {"address": "198.51.100.2", "vpn": ""},
        ]
        self.assertEqual(read_ran_destinations(csv, "targets.csv"), expected)
        self.assertEqual(read_ran_destinations(xlsx, "targets.xlsx"), expected)

    def test_malformed_ran_files_report_source_row(self):
        for data, suffix, message in (
            (b"Target IP\n198.51.100.1\nbad", "txt", "baris 3"),
            (b"198.51.100.1,LAB_VPN", "csv", "header IP target"),
            (b"Dest IP,VPN\n198.51.100.1,NAME;BAD", "csv", "nama VPN"),
            (b"2001:db8::1", "txt", "IPv4"),
            (b"198.51.100.1-198.51.100.10", "txt", "IPv4"),
        ):
            with self.subTest(suffix=suffix, message=message), self.assertRaisesRegex(ValueError, message):
                read_ran_destinations(data, f"targets.{suffix}")

    def test_tdf_uses_merged_and_unmerged_continuations_without_expanding_ranges(self):
        parsed = read_ping_tdf(ping_tdf_fixture())
        self.assertEqual(parsed["node"], "UPFLAB01")
        self.assertEqual(parsed["profiles"]["s1u"], {
            "datacom_vrf": "LAB_S1U", "sources": ["192.0.2.3", "192.0.2.4"],
            "destinations": [], "subnets": [],
        })
        self.assertEqual(parsed["profiles"]["gn"], {
            "datacom_vrf": "LAB_GN", "sources": ["192.0.2.10", "192.0.2.11"], "subnets": [],
            "destinations": ["198.51.100.1", "198.51.100.2", "198.51.100.3", "198.51.100.4"],
        })
        self.assertEqual(parsed["profiles"]["om"], {
            "datacom_vrf": "", "sources": [],
            "subnets": ["192.0.2.32/29"],
            "destinations": [],
        })
        self.assertEqual(parsed["om_networks"], [IPv4Network("192.0.2.32/29"), IPv4Network("192.0.2.11/32")])

    def test_selective_read_preserves_validation_of_the_full_archive(self):
        with self.assertRaisesRegex(ValueError, "20.000"):
            read_xlsx(ping_tdf_fixture())
        with self.assertRaisesRegex(ValueError, "Sheet XLSX tidak ditemukan"):
            read_xlsx(ping_tdf_fixture(), sheet_names={"Wrong tab"})
        with self.assertRaisesRegex(ValueError, "Macro"):
            read_ping_tdf(ping_tdf_fixture({"xl/vbaProject.bin": b"test"}))
