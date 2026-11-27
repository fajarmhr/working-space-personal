"""TDF workbook regression tests with synthetic documentation addresses."""

from io import BytesIO
import unittest
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZipFile

from workspace.huawei_tdf import generate_tdf, inspect_tdf
from workspace.huawei_xlsx import read_xlsx
from workspace.tests.test_huawei_lld import MAIN, fixture, letters


def tdf_fixture(overrides=None, extra_dc=False):
    settings = {}
    records = (
        ("IPv4", "Saif(S1-U/N3)", "LAB_S1", "192.0.2.1", "200", "198.51.100.1/32(S1-U/N3)"),
        ("IPv6", "Phif", "LAB_PH", "2001:db8::1", "201", "2001:db8:1::1/128(Phif)"),
        ("IPv4", "N4/N9", "LAB_GN", "192.0.2.9", "202",
         "198.51.100.2/32(N4IP),198.51.100.3/32(N9IP-A(First)),198.51.100.4/32(N9IP-B(Second))"),
        ("IPv4", "Glif(UPF)_X3", "LAB_LI", "192.0.2.17", "203", "198.51.100.5/32(GLIF)"),
        ("IPv4", "SGi", "LAB_GI_V4", "192.0.2.25", "204", "-"),
        ("IPv6", "SGi", "LAB_GI_V6", "2001:db8::2", "204", "-"),
    )
    for row, (family, role, vrf, gateway, vlan, ips) in enumerate(records, start=4):
        columns = {1: "New", 2: "UPFLAB01", 3: "NP", 9: family, 13: gateway,
                   14: vlan, 15: role, 16: vrf, 17: ips}
        settings.update({(1, row, col): value for col, value in columns.items()})

    network_rows = [
        ("CloudOS",),
        ("Data Phase Type", "DC", "VRF(L3GW)", "IP Address Range", "IP Subnet Mask", "GateWay", "VLAN ID"),
        ("New", "Lab", "LAB_OM", "203.0.113.0", "255.255.255.248", "-", "-"),
        ("New", "Lab", "LAB_OTHER", "203.0.113.8", "29", "-", "101"),
    ]
    if extra_dc:
        network_rows.append(("New", "Extra", "LAB_OM", "203.0.113.16", "29", "-", "102"))
    network_rows.extend([
        ("5G Core P Layer Logical Network Design(Bare metal)",),
        ("Product Name", "Logical Network", "Network Address", "Subnet Mask",
         "Gateway Address", "VLAN ID", "Description"),
        ("UPFLAB01", "NP_LAB_OM", "203.0.113.24", "29", "203.0.113.26", "108", "UPF OM network"),
        ("UPFLAB02", "NP_LAB_OM", "203.0.113.32", "29", "-", "110", "UPF OM network"),
    ])
    data = []
    for row, values in enumerate(network_rows, start=8):
        cells = "".join(
            f'<c r="{letters(col)}{row}" t="inlineStr"><is><t>{escape(value)}</t></is></c>'
            for col, value in enumerate(values, start=1)
        )
        data.append(f'<row r="{row}">{cells}</row>')
    network_xml = f'<worksheet xmlns="{MAIN}"><sheetData>{"".join(data)}</sheetData></worksheet>'

    source = fixture(settings | (overrides or {}))
    output = BytesIO()
    with ZipFile(BytesIO(source)) as original, ZipFile(output, "w", ZIP_DEFLATED) as archive:
        for part in original.namelist():
            contents = original.read(part)
            if part == "xl/workbook.xml":
                contents = contents.replace(b'name="Routing"', b'name="Networks"')
            elif part == "xl/worksheets/sheet2.xml":
                contents = network_xml.encode()
            archive.writestr(part, contents)
    return output.getvalue()


def services_in(sheet):
    return {
        sheet.value(row, 4): tuple(sheet.value(row, col) for col in range(5, 10))
        for row, _ in sheet.rows() if row > 1
    }


class HuaweiTdfTests(unittest.TestCase):
    def test_defaults_build_full_tdf_and_empty_ip_pool(self):
        data = tdf_fixture()
        defaults = inspect_tdf(data)
        self.assertEqual(defaults["nodes"], ["UPFLAB01"])
        self.assertEqual(defaults["defaults"], {
            "location": "Palembang", "local_operator": "IOH", "local_ne": "UPFLAB01",
            "include_phif": True, "include_glif": True,
        })
        name, result = generate_tdf(data, {
            "source_node": "", "local_ne": " ", "location": "", "local_operator": "  ",
        })
        self.assertEqual(name, "TDF_UPFLAB01.xlsx")
        tdf, pool = read_xlsx(result)
        self.assertEqual((tdf.name, pool.name, pool.cells), ("TDF", "IP Pool UPFLAB01", {}))
        self.assertEqual(tuple(tdf.value(1, col) for col in range(1, 10)), (
            "Location", "Local NE", "Local Operator", "Service", "Local Service IP",
            "Local Physical Port IP", "Gateway IP", "NFV VLAN", "Datacom VRF Name",
        ))
        self.assertEqual(tuple(tdf.value(2, col) for col in range(1, 4)), ("Palembang", "UPFLAB01", "IOH"))
        services = services_in(tdf)
        self.assertEqual(list(services), ["S1U", "Gn", "Gn (N4)", "Phif", "Li", "Sgi", "OM"])
        self.assertEqual(services["Gn"], (
            "198.51.100.3/32(N9IP-A(First))\n\n198.51.100.4/32(N9IP-B(Second))",
            "", "192.0.2.9", "202", "LAB_GN",
        ))
        self.assertEqual(services["Gn (N4)"][0], "198.51.100.2/32(N4IP)")
        self.assertEqual(services["Phif"], ("2001:db8:1::1/128(Phif)", "", "2001:db8::1", "201", "LAB_PH"))
        self.assertEqual(services["Sgi"], ("in IP Pool Sheet", "", "192.0.2.25\n\n2001:db8::2", "204", "LAB_GI_V6"))
        self.assertEqual(services["OM"], (
            "203.0.113.0/29\n203.0.113.24/29", "", "203.0.113.1\n203.0.113.26", "108", "LAB_OM",
        ))

    def test_manual_metadata_toggles_and_literal_xlsx_cells(self):
        name, result = generate_tdf(tdf_fixture(), {
            "local_ne": "Custom-UPF",
            "location": "Laboratory",
            "local_operator": "=1+1",
            "include_phif": False,
            "include_glif": False,
        })
        self.assertEqual(name, "TDF_Custom-UPF.xlsx")
        tdf, pool = read_xlsx(result)
        self.assertEqual(pool.name, "IP Pool Custom-UPF")
        self.assertEqual(tuple(tdf.value(2, col) for col in range(1, 4)), ("Laboratory", "Custom-UPF", "=1+1"))
        self.assertEqual(list(services_in(tdf)), ["S1U", "Gn", "Gn (N4)", "Sgi", "OM"])

    def test_rejects_uncertain_sources_and_invalid_options(self):
        with self.assertRaisesRegex(ValueError, "Sheet 'Networks'"):
            inspect_tdf(fixture())
        with self.assertRaisesRegex(ValueError, "penanda N4 atau N9"):
            generate_tdf(tdf_fixture({(1, 6, 17): "198.51.100.2/32(unlabeled)"}), {})
        with self.assertRaisesRegex(ValueError, "beberapa DC"):
            generate_tdf(tdf_fixture(extra_dc=True), {"location": "Lab"})
        for options, error in (
            ({"local_ne": "invalid/sheet"}, "Local NE"),
            ({"local_ne": "a" * 24}, "Local NE"),
            ({"source_node": "unknown-node"}, "NE sumber"),
            ({"include_glif": "true"}, "include_glif"),
            ({"location": None}, "Location"),
        ):
            with self.subTest(options=options), self.assertRaisesRegex(ValueError, error):
                generate_tdf(tdf_fixture(), options)
