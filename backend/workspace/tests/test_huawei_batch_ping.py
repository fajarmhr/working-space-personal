from io import BytesIO
import json
from urllib.parse import unquote
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase

from workspace.huawei_workbook_xlsx import add_element, inline_cell, write_workbook
from workspace.huawei_xlsx import MAIN
from workspace.models import Activity, WorkspacePreferences


def tdf_upload():
    sheet = ET.Element("worksheet", xmlns=MAIN)
    body = add_element(sheet, "sheetData")
    rows = (
        ("Local NE", "Service", "Local Service IP", "Datacom VRF Name", "Destination IP"),
        ("UPFLAB01", "S1U", "192.0.2.10/32\n192.0.2.11/32", "DATACOM_S1", ""),
        ("UPFLAB01", "Gn", "192.0.2.20/32", "DATACOM_GN", "198.51.100.2"),
        ("UPFLAB01", "", "", "", "198.51.100.3"),
        ("UPFLAB01", "Gn (N4)", "192.0.2.30/32", "DATACOM_N4", "198.51.100.4"),
        ("UPFLAB01", "OM", "203.0.113.0/29\n203.0.113.8/29", "LAB_OM", "300.51.100.6"),
    )
    for number, values in enumerate(rows, start=1):
        row = add_element(body, "row", r=number)
        for column, value in zip("ABCDE", values, strict=True):
            inline_cell(row, f"{column}{number}", value, 0)
    workbook = write_workbook([("TDF", sheet)], ET.Element("styleSheet", xmlns=MAIN))
    return SimpleUploadedFile("design.xlsx", workbook)


class HuaweiBatchPingApiTests(TestCase):
    def setUp(self):
        self.client = Client(enforce_csrf_checks=True, HTTP_HOST="127.0.0.1:8000")
        self.token = self.client.get("/api/bootstrap").json()["csrf_token"]

    def enable_huawei(self):
        WorkspacePreferences.objects.update_or_create(pk=1, defaults={"huawei_enabled": True})

    def post(self, action, *, options=None, ran=None, csrf=True):
        data = {"tdf": tdf_upload()}
        if options is not None:
            data["options"] = json.dumps(options)
        if ran is not None:
            data["ran"] = SimpleUploadedFile("ran.csv", ran)
        return self.client.post(
            f"/api/huawei/batch-ping/{action}", data=data,
            **({"HTTP_X_CSRFTOKEN": self.token} if csrf else {}),
        )

    def test_inspection_is_local_and_huawei_workspace_is_required(self):
        self.assertEqual(self.post("inspect").status_code, 403)
        self.enable_huawei()
        self.assertEqual(self.post("inspect", csrf=False).status_code, 403)
        self.assertEqual(self.post("download", options={"service": "gn"}, csrf=False).status_code, 403)
        report = self.post("inspect")
        self.assertEqual(report.status_code, 200)
        self.assertEqual(report["Cache-Control"], "no-store")
        self.assertEqual(report.json()["services"]["s1u"]["source_ips"], ["192.0.2.10", "192.0.2.11"])
        self.assertEqual(report.json()["services"]["gn"]["destination_count"], 2)
        om = report.json()["services"]["om"]
        self.assertEqual(om["source_ips"], ["203.0.113.0", "203.0.113.8"])
        self.assertEqual(om["destination_count"], 2)
        self.assertEqual(om["vpn"], "")
        self.assertEqual(om["vpn_suggestions"], [])
        self.assertEqual(Activity.objects.count(), 0)

    def test_s1u_exports_separate_workbook_and_honors_per_target_vpn(self):
        self.enable_huawei()
        response = self.post(
            "download",
            ran=b"IP,VPN\n198.51.100.10,\n198.51.100.10,VRF_ALT\n198.51.100.10,VRF_ALT\n",
            options={"service": "s1u", "source_ip": "192.0.2.11", "vpn": "VRF_OVERRIDE"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(unquote(response["X-Ruang-Filename"]), "Ping_S1U_UPFLAB01.xlsx")
        ns = {"main": MAIN}
        with ZipFile(BytesIO(response.content)) as archive:
            workbook = ET.fromstring(archive.read("xl/workbook.xml"))
            self.assertEqual(len(workbook.findall("main:sheets/main:sheet", ns)), 1)
            worksheet = ET.fromstring(archive.read("xl/worksheets/sheet1.xml"))
        self.assertEqual(worksheet.find("main:autoFilter", ns).get("ref"), "A1:F3")
        expected = (
            'NGPING: IPTYPE=IPv4, VPNNAME="{vpn}", SRCIPV4ADDR="192.0.2.11", '
            'DSTIPV4ADDR="198.51.100.10",PACKETNUM=2;'
        )
        for cell, vpn in (("D2", "VRF_OVERRIDE"), ("D3", "VRF_ALT")):
            self.assertEqual(
                worksheet.findtext(f".//main:c[@r='{cell}']/main:is/main:t", namespaces=ns),
                expected.format(vpn=vpn),
            )

    def test_om_exports_windows_ping_to_tdf_local_service_ips(self):
        self.enable_huawei()
        response = self.post("download", options={"service": "om", "format": "txt"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "text/plain; charset=utf-8")
        self.assertEqual(unquote(response["X-Ruang-Filename"]), "Ping_OM_UPFLAB01.txt")
        expected = ["ping 203.0.113.0", "ping 203.0.113.8"]
        self.assertEqual(response.content.decode().splitlines(), expected)

        response = self.post("download", options={"service": "om"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(unquote(response["X-Ruang-Filename"]), "Ping_OM_UPFLAB01.xlsx")
        with ZipFile(BytesIO(response.content)) as archive:
            worksheet = ET.fromstring(archive.read("xl/worksheets/sheet1.xml"))
        ns = {"main": MAIN}
        commands = [
            worksheet.findtext(f".//main:c[@r='D{row}']/main:is/main:t", namespaces=ns)
            for row in (2, 3)
        ]
        self.assertEqual(commands, expected)
        self.assertEqual(worksheet.find("main:autoFilter", ns).get("ref"), "A1:F3")

    def test_om_manual_ip_replaces_tdf_targets(self):
        self.enable_huawei()
        response = self.post(
            "download", options={"service": "om", "source_ip": "203.0.113.10", "format": "txt"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content.decode().splitlines(), ["ping 203.0.113.10"])

    def test_invalid_options_and_missing_ran_report_clear_errors(self):
        self.enable_huawei()
        self.assertEqual(self.post("download", options={"service": "s1u"}).status_code, 422)
        self.assertEqual(self.post("download", options={"service": "gn", "format": "txt"}).status_code, 422)
        self.assertEqual(self.post("download", options={"service": "gn", "vpn": 'BAD";'}).status_code, 422)
        self.assertEqual(self.post("download", options={"service": "om", "source_ip": "::1"}).status_code, 422)
