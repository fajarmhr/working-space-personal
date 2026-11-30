from io import BytesIO
from ipaddress import IPv4Address
from itertools import product
import json
from unittest.mock import patch
from urllib.parse import unquote
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase

from workspace.huawei_workbook_xlsx import add_element, inline_cell, write_workbook
from workspace.huawei_xlsx import MAIN
from workspace.models import Activity, WorkspacePreferences


S1U_SOURCES = ("192.0.2.10", "192.0.2.11", "192.0.2.12", "192.0.2.13")
GN_SOURCES = ("192.0.2.20", "192.0.2.21")


def tdf_upload(*, node="UPFLAB01", s1u_vrf="DATACOM_S1", gn_vrf="DATACOM_GN",
               om_ips="203.0.113.0/29\n203.0.113.8/29"):
    sheet = ET.Element("worksheet", xmlns=MAIN)
    body = add_element(sheet, "sheetData")
    rows = (
        ("Local NE", "Service", "Local Service IP", "Datacom VRF Name", "Destination IP"),
        (node, "S1U", "\n".join(f"{ip}/32" for ip in S1U_SOURCES), s1u_vrf, ""),
        (node, "Gn", "\n".join(f"{ip}/32" for ip in GN_SOURCES), gn_vrf, "198.51.100.2"),
        (node, "", "", "", "198.51.100.3"),
        (node, "Gn (N4)", "192.0.2.30/32", "DATACOM_N4", "198.51.100.4"),
        (node, "OM", om_ips, "LAB_OM", "300.51.100.6"),
    )
    for number, values in enumerate(rows, start=1):
        row = add_element(body, "row", r=number)
        for column, value in zip("BDEIJ", values, strict=True):
            inline_cell(row, f"{column}{number}", value, 0)
    workbook = write_workbook([("TDF", sheet)], ET.Element("styleSheet", xmlns=MAIN))
    return SimpleUploadedFile("design.xlsx", workbook)


class HuaweiBatchPingApiTests(TestCase):
    def setUp(self):
        self.client = Client(enforce_csrf_checks=True, HTTP_HOST="127.0.0.1:8000")
        self.token = self.client.get("/api/bootstrap").json()["csrf_token"]

    def enable_huawei(self):
        WorkspacePreferences.objects.update_or_create(pk=1, defaults={"huawei_enabled": True})

    def post(self, action, *, tdf=None, options=None, ran=None, csrf=True):
        data = {"tdf": tdf if tdf is not None else tdf_upload()}
        if options is not None:
            data["options"] = json.dumps(options)
        if ran is not None:
            data["ran"] = SimpleUploadedFile("ran.csv", ran)
        return self.client.post(
            f"/api/huawei/batch-ping/{action}", data=data,
            **({"HTTP_X_CSRFTOKEN": self.token} if csrf else {}),
        )

    def assert_ngping_rows(self, response, rows, *, packet_count=""):
        self.assertEqual(response.status_code, 200)
        ns = {"main": MAIN}
        with ZipFile(BytesIO(response.content)) as archive:
            workbook = ET.fromstring(archive.read("xl/workbook.xml"))
            self.assertEqual(len(workbook.findall("main:sheets/main:sheet", ns)), 1)
            worksheet = ET.fromstring(archive.read("xl/worksheets/sheet1.xml"))
        self.assertEqual(worksheet.find("main:autoFilter", ns).get("ref"), f"A1:F{len(rows) + 1}")
        cells = {
            cell.get("r"): cell.findtext("main:is/main:t", namespaces=ns)
            for cell in worksheet.findall("main:sheetData/main:row/main:c", ns)
        }
        actual = [tuple(cells[f"{column}{row}"] for column in "ABCD") for row in range(2, len(rows) + 2)]
        expected = [
            (source, destination, vpn,
             f'NGPING: IPTYPE=IPv4, VPNNAME="{vpn}", SRCIPV4ADDR="{source}", '
             f'DSTIPV4ADDR="{destination}"{packet_count};')
            for source, destination, vpn in rows
        ]
        self.assertCountEqual(actual, expected)

    def test_inspection_is_local_and_huawei_workspace_is_required(self):
        self.assertEqual(self.post("inspect").status_code, 403)
        self.enable_huawei()
        self.assertEqual(self.post("inspect", csrf=False).status_code, 403)
        self.assertEqual(self.post("download", options={"service": "gn"}, csrf=False).status_code, 403)
        report = self.post("inspect")
        self.assertEqual(report.status_code, 200)
        self.assertEqual(report["Cache-Control"], "no-store")
        self.assertEqual(report.json()["services"]["s1u"]["source_ips"], list(S1U_SOURCES))
        self.assertEqual(report.json()["services"]["gn"]["destination_count"], 2)
        om = report.json()["services"]["om"]
        self.assertEqual(om["source_ips"], [f"203.0.113.{host}" for host in (*range(1, 7), *range(9, 15))])
        self.assertEqual(om["destination_count"], 12)
        self.assertEqual(om["vpn"], "")
        self.assertEqual(om["vpn_suggestions"], [])
        self.assertEqual(Activity.objects.count(), 0)

    def test_ngping_uses_column_i_vrf_and_every_source_destination_pair_per_site(self):
        self.enable_huawei()
        ran = b"IP RAN\n198.51.100.10\n198.51.100.11\n"
        for node, s1u_vrf, gn_vrf in (
            ("UPFLAB01", "DATACOM_S1", "DATACOM_GN"),
            ("UPFLAB02", "SITE2_S1u", "SITE2_Gn"),
        ):
            site = {"node": node, "s1u_vrf": s1u_vrf, "gn_vrf": gn_vrf}
            report = self.post("inspect", tdf=tdf_upload(**site), ran=ran)
            self.assertEqual(report.status_code, 200)
            self.assertEqual(report.json()["node"], node)
            for service, vpn, sources, destinations, packet_count in (
                ("s1u", s1u_vrf, S1U_SOURCES, ("198.51.100.10", "198.51.100.11"), ",PACKETNUM=2"),
                ("gn", gn_vrf, GN_SOURCES, ("198.51.100.2", "198.51.100.3"), ""),
            ):
                with self.subTest(node=node, service=service):
                    settings = report.json()["services"][service]
                    self.assertEqual(settings["vpn"], vpn)
                    self.assertEqual(settings["vpn_suggestions"], [vpn])
                    self.assertEqual(settings["source_ips"], list(sources))
                    response = self.post(
                        "download", tdf=tdf_upload(**site), options={"service": service},
                        ran=ran if service == "s1u" else None,
                    )
                    self.assert_ngping_rows(
                        response, list(product(sources, destinations, (vpn,))), packet_count=packet_count,
                    )
                    self.assertEqual(unquote(response["X-Ruang-Filename"]), f"Ping_{service.upper()}_{node}.xlsx")

    def test_s1u_exports_separate_workbook_and_honors_per_target_vpn(self):
        self.enable_huawei()
        response = self.post(
            "download",
            ran=b"IP,VPN\n198.51.100.10,\n198.51.100.10,VRF_ALT\n198.51.100.10,VRF_ALT\n",
            options={"service": "s1u", "source_ip": "192.0.2.11", "vpn": "VRF_OVERRIDE"},
        )
        self.assert_ngping_rows(
            response,
            [("192.0.2.11", "198.51.100.10", "VRF_OVERRIDE"), ("192.0.2.11", "198.51.100.10", "VRF_ALT")],
            packet_count=",PACKETNUM=2",
        )
        self.assertEqual(unquote(response["X-Ruang-Filename"]), "Ping_S1U_UPFLAB01.xlsx")

    def test_empty_tdf_vrf_requires_vpn_for_every_target(self):
        self.enable_huawei()
        site = {"s1u_vrf": "", "gn_vrf": ""}
        report = self.post("inspect", tdf=tdf_upload(**site))
        self.assertEqual(report.status_code, 200)
        mixed_ran = b"IP,VPN\n198.51.100.10,RAN_VRF\n198.51.100.11,\n"
        for service, ran in (("s1u", mixed_ran), ("gn", None)):
            with self.subTest(service=service):
                settings = report.json()["services"][service]
                self.assertEqual(settings["vpn"], "")
                self.assertEqual(settings["vpn_suggestions"], [])
                response = self.post(
                    "download", tdf=tdf_upload(**site), options={"service": service}, ran=ran,
                )
                self.assertEqual(response.status_code, 422)
        response = self.post(
            "download", tdf=tdf_upload(**site), options={"service": "s1u"},
            ran=b"IP,VPN\n198.51.100.10,RAN_VRF\n",
        )
        self.assert_ngping_rows(
            response, list(product(S1U_SOURCES, ("198.51.100.10",), ("RAN_VRF",))), packet_count=",PACKETNUM=2",
        )

    def test_combination_limit_is_checked_before_building_commands(self):
        self.enable_huawei()
        first = IPv4Address("198.18.0.1")
        ran = "\n".join(str(first + index) for index in range(2_501)).encode()
        with patch("workspace.huawei_batch_ping._command") as command:
            response = self.post("download", options={"service": "s1u"}, ran=ran)
        self.assertEqual(response.status_code, 422)
        self.assertIn("10.000", response.json()["detail"])
        command.assert_not_called()

    def test_om_exports_unique_hosts_for_overlapping_cidrs_and_single_ips(self):
        self.enable_huawei()
        om_ips = "203.0.113.3\n203.0.113.2/29\n203.0.113.0/30\n203.0.113.9/31\n203.0.113.20/32"
        addresses = [f"203.0.113.{host}" for host in (3, 1, 2, 4, 5, 6, 8, 9, 20)]
        expected = [f"ping {address}" for address in addresses]
        inspection = self.post("inspect", tdf=tdf_upload(om_ips=om_ips))
        self.assertEqual(inspection.status_code, 200)
        self.assertEqual(inspection.json()["services"]["om"]["destination_count"], len(expected))

        response = self.post(
            "download", tdf=tdf_upload(om_ips=om_ips), options={"service": "om", "format": "txt"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "text/plain; charset=utf-8")
        self.assertEqual(unquote(response["X-Ruang-Filename"]), "Ping_OM_UPFLAB01.txt")
        self.assertEqual(response.content.decode().splitlines(), expected)

        response = self.post("download", tdf=tdf_upload(om_ips=om_ips), options={"service": "om"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(unquote(response["X-Ruang-Filename"]), "Ping_OM_UPFLAB01.xlsx")
        with ZipFile(BytesIO(response.content)) as archive:
            worksheet = ET.fromstring(archive.read("xl/worksheets/sheet1.xml"))
        ns = {"main": MAIN}
        for col, values in (("B", addresses), ("D", expected)):
            self.assertEqual([
                worksheet.findtext(f".//main:c[@r='{col}{row}']/main:is/main:t", namespaces=ns)
                for row in range(2, len(expected) + 2)
            ], values)
        self.assertEqual(worksheet.find("main:autoFilter", ns).get("ref"), f"A1:F{len(expected) + 1}")

    def test_om_checks_expanded_count_before_building_commands(self):
        self.enable_huawei()
        om_ips = "0.0.0.0/0"
        report = self.post("inspect", tdf=tdf_upload(om_ips=om_ips))
        self.assertEqual(report.status_code, 200)
        om = report.json()["services"]["om"]
        self.assertEqual(om["destination_count"], 2**32 - 2)
        self.assertEqual(om["source_ips"], [])
        with patch("workspace.huawei_batch_ping._command") as command:
            response = self.post("download", tdf=tdf_upload(om_ips=om_ips), options={"service": "om"})
        self.assertEqual(response.status_code, 422)
        self.assertIn("10.000", response.json()["detail"])
        command.assert_not_called()

    def test_om_manual_ip_replaces_tdf_targets(self):
        self.enable_huawei()
        response = self.post(
            "download", tdf=tdf_upload(om_ips="0.0.0.0/0"),
            options={"service": "om", "source_ip": "203.0.113.10", "format": "txt"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content.decode().splitlines(), ["ping 203.0.113.10"])

    def test_invalid_options_and_missing_ran_report_clear_errors(self):
        self.enable_huawei()
        self.assertEqual(self.post("download", options={"service": "s1u"}).status_code, 422)
        self.assertEqual(self.post("download", options={"service": "gn", "format": "txt"}).status_code, 422)
        self.assertEqual(self.post("download", options={"service": "gn", "vpn": 'BAD";'}).status_code, 422)
        self.assertEqual(self.post("download", options={"service": "om", "source_ip": "::1"}).status_code, 422)
