"""Synthetic batch ping workbooks contain only documentation addresses."""

from io import BytesIO
import unittest
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from workspace.huawei_ping_xlsx import write_ping_xlsx


BASE_ROW = {
    "source_ip": "192.0.2.10",
    "destination_ip": "198.51.100.20",
    "vpn": "VRF_LAB",
    "command": 'PNG IPV4:VPNINSTANCE="VRF_LAB",SRCIPV4="192.0.2.10",DSTIPV4="198.51.100.20";',
}


def workbook_parts(kind, rows, *, reviewed=False):
    with ZipFile(BytesIO(write_ping_xlsx(kind, rows, reviewed=reviewed))) as workbook:
        book = ET.fromstring(workbook.read("xl/workbook.xml"))
        sheet = ET.fromstring(workbook.read("xl/worksheets/sheet1.xml"))
        styles = ET.fromstring(workbook.read("xl/styles.xml"))
    return book, sheet, styles


class HuaweiPingWorkbookTests(unittest.TestCase):
    def test_exports_one_sheet_per_interface_and_defaults_to_pending(self):
        for kind in ("s1u", "gn", "om"):
            with self.subTest(kind=kind):
                book, sheet, styles = workbook_parts(kind, [BASE_ROW])
                self.assertEqual([node.get("name") for node in book.findall(".//{*}sheet")], [f"PING {kind.upper()} Script"])
                self.assertEqual(book.find("{*}calcPr").get("calcMode"), "auto")
                self.assertEqual(sheet.find("{*}autoFilter").get("ref"), "A1:F2")
                self.assertEqual(sheet.find(".//{*}pane").get("state"), "frozen")
                cells = {cell.get("r"): cell for cell in sheet.findall(".//{*}c")}
                if kind != "om":
                    self.assertEqual(cells["A1"].findtext("{*}is/{*}t"), "Source IP")
                self.assertEqual(cells["D2"].findtext("{*}is/{*}t"), BASE_ROW["command"])
                self.assertEqual(cells["E2"].findtext("{*}is/{*}t"), "")
                self.assertEqual(cells["F2"].findtext("{*}v"), "")
                pending = 5 if kind == "om" else 4
                self.assertEqual(cells[f"H{pending}"].findtext("{*}is/{*}t"), "Pending")
                self.assertEqual(cells[f"I{pending}"].findtext("{*}v"), "1")
                self.assertEqual(cells["J2"].findtext("{*}v"), "")
                percent_style = int(cells["J2"].get("s"))
                self.assertEqual(styles.find("{*}cellXfs")[percent_style].get("numFmtId"), "10")

    def test_om_workbook_uses_windows_command_and_loss_summary(self):
        row = {**BASE_ROW, "source_ip": "PC Windows", "vpn": "", "command": "ping 198.51.100.20"}
        summaries = [
            "Packets: Sent = 4, Received = 4, Lost = 0 (0% loss),",
            "Packets: Sent = 4, Received = 3, Lost = 1 (25% loss),",
            "100% loss",
            "(% loss)",
            "OK",
            " na \r\n",
        ]
        _, sheet, _ = workbook_parts("om", [{**row, "result": raw} for raw in summaries])
        cells = {cell.get("r"): cell for cell in sheet.findall(".//{*}c")}
        self.assertEqual(sheet.find(".//{*}col[@min='3']").get("hidden"), "1")
        self.assertEqual(sheet.find("{*}autoFilter").get("ref"), "A1:F7")
        for address, value in {"A1": "Source", "A2": "PC Windows", "B2": "198.51.100.20", "D2": row["command"]}.items():
            self.assertEqual(cells[address].findtext("{*}is/{*}t"), value)
        self.assertIn('SEARCH("% LOSS",K2)', cells["L2"].findtext("{*}f"))
        self.assertEqual(
            [cells[f"F{row}"].findtext("{*}v") for row in range(2, 8)], ["OK", "NOK", "NOK", "", "OK", "NA"],
        )
        self.assertIn('K7="NA"', cells["F7"].findtext("{*}f"))
        self.assertEqual(cells["H4"].findtext("{*}is/{*}t"), "NA")
        self.assertEqual(cells["I4"].findtext("{*}f"), "COUNTIF($F$2:$F$7,H4)")
        self.assertEqual(cells["I5"].findtext("{*}f"), "ROWS($F$2:$F$7)-SUM($I$2:$I$4)")
        for address, expected in {"I2": "2", "I3": "2", "I4": "1", "I5": "1", "J2": "0.5", "J3": "0.5"}.items():
            self.assertEqual(cells[address].findtext("{*}v"), expected)
        self.assertIn("I2/SUM($I$2:$I$3)", cells["J2"].findtext("{*}f"))
        self.assertIn("I3/SUM($I$2:$I$3)", cells["J3"].findtext("{*}f"))
        self.assertNotIn("J4", cells)

    def test_reviewed_om_workbook_keeps_status_and_numeric_loss_separate(self):
        row = {**BASE_ROW, "source_ip": "PC Windows", "vpn": "", "command": "ping 198.51.100.20"}
        _, sheet, styles = workbook_parts("om", [
            {**row, "result": "Packets: Sent = 4, Received = 3, Lost = 1 (25% loss)",
             "status": "OK", "loss_percent": 25},
            {**row, "result": "4 packets transmitted, 0 received, 100% packet loss",
             "status": "NOK", "loss_percent": 100},
            {**row, "result": "100% pérdida", "status": "NA", "loss_percent": 100},
        ], reviewed=True)
        cells = {cell.get("r"): cell for cell in sheet.findall(".//{*}c")}
        self.assertEqual(sheet.find("{*}autoFilter").get("ref"), "A1:G4")
        self.assertEqual(cells["G1"].findtext("{*}is/{*}t"), "Packet loss")
        self.assertEqual(cells["E4"].findtext("{*}is/{*}t"), "100% pérdida")
        for index, status, loss in ((2, "OK", 0.25), (3, "NOK", 1.0), (4, "NA", 1.0)):
            status_cell = cells[f"F{index}"]
            loss_cell = cells[f"G{index}"]
            self.assertEqual(status_cell.findtext("{*}is/{*}t"), status)
            self.assertIsNone(status_cell.find("{*}f"))
            self.assertEqual(loss_cell.get("t"), "n")
            self.assertEqual(float(loss_cell.findtext("{*}v")), loss)
            self.assertEqual(styles.find("{*}cellXfs")[int(loss_cell.get("s"))].get("numFmtId"), "10")
        for address, value in {"I2": "1", "I3": "1", "I4": "1", "I5": "0", "J2": "0.5", "J3": "0.5"}.items():
            self.assertEqual(cells[address].findtext("{*}v"), value)
        self.assertIn("SUM($I$2:$I$3)", cells["J2"].findtext("{*}f"))

    def test_reviewed_om_rejects_status_inconsistent_with_loss(self):
        for status, loss in (("NA", 25), ("NOK", 0), ("OK", 100)):
            with self.subTest(status=status, loss=loss), self.assertRaisesRegex(ValueError, "packet loss"):
                write_ping_xlsx("om", [{**BASE_ROW, "status": status, "loss_percent": loss}], reviewed=True)

    def test_recognizes_only_valid_results_and_maintains_summary_formulas(self):
        samples = [
            ("Summary:\r\n0.00% packet loss", "OK"), ("  12.5% packet loss ", "NOK"),
            (" nok ", "NOK"), ("0.00%% packet loss", ""), ("101% packet loss", ""),
            ("-1% packet loss", ""), ("=unrecognized()", ""),
            ("0% packet loss\n1% packet loss", ""), ("% packet loss", ""), ("NA", ""),
        ]
        _, sheet, _ = workbook_parts("gn", [{**BASE_ROW, "result": raw} for raw, _ in samples])
        last_row = len(samples) + 1
        self.assertEqual(sheet.find("{*}autoFilter").get("ref"), f"A1:F{last_row}")
        cells = {cell.get("r"): cell for cell in sheet.findall(".//{*}c")}
        for row, (raw, status) in enumerate(samples, 2):
            self.assertIsNone(cells[f"E{row}"].find("{*}f"))
            self.assertEqual(cells[f"E{row}"].findtext("{*}is/{*}t"), raw.replace("\r\n", "\n"))
            self.assertEqual(cells[f"F{row}"].findtext("{*}v"), status)
            self.assertIn("ISNUMBER", cells[f"F{row}"].findtext("{*}f"))
        for address, expected in {"I2": 1, "I3": 2, "I4": 7, "J2": 1 / 3, "J3": 2 / 3}.items():
            self.assertAlmostEqual(float(cells[address].findtext("{*}v")), expected)
        self.assertIn(f"$F$2:$F${last_row}", cells["I2"].findtext("{*}f"))
        self.assertIn("SUM($I$2:$I$3)", cells["J2"].findtext("{*}f"))
