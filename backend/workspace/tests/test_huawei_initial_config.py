"""Synthetic UPF LLD fixtures with documentation-only address ranges."""

import unittest

from workspace.huawei_initial_config import generate_script, inspect_workbook
from workspace.huawei_upf_lld import read_np_records
from workspace.huawei_xlsx import read_xlsx
from workspace.tests.test_huawei_lld import fixture


IPV4_LOGICAL_IPS = (
    "198.51.100.10/32(Paif(S5-p/S8-p)),\n"
    "198.51.100.11/32(Saif(S1-U, N3)), "
    "198.51.100.12/28(N4-Sx),198.51.100.13/32(Scif(S5-s/S8-s))"
)


def initial_fixture(overrides=None):
    settings = {
        (1, 3, 15): "Logical Interface",
        (1, 4, 15): "N4if,Paif,Scif,Saif",
        (1, 4, 17): IPV4_LOGICAL_IPS,
        (1, 5, 15): "Phif",
        (1, 5, 16): "VPN_V6",
        (1, 5, 17): "2001:db8:0:0:0:0:0:5/128(Phif),2001:db8::6/128(Phif)",
    }
    rows = {
        6: ("UPFLAB01", "Glif", "VPN_LI", "203.0.113.2/32(Glif(UPF)_X3),203.0.113.3/32(Glif)"),
        7: ("UPFLAB01", "N4if", "VPN_LAB", IPV4_LOGICAL_IPS),
        8: ("UPFLAB02", "Saif", "VPN_OTHER", "203.0.113.4/32(Saif)"),
    }
    for row, (node, interface, vrf, logical_ips) in rows.items():
        for column, value in {1: "New", 2: node, 3: "NP", 9: "IPv4", 15: interface, 16: vrf, 17: logical_ips}.items():
            settings[1, row, column] = value
    return fixture(settings | (overrides or {}))


class HuaweiInitialConfigTests(unittest.TestCase):
    def test_inspects_shared_np_records_without_returning_addresses(self):
        data = initial_fixture()
        records = read_np_records(read_xlsx(data))
        self.assertEqual([record.row for record in records], [4, 5, 6, 7, 8])
        first, second, *_ = records
        self.assertEqual(first.logical_interface, "N4if,Paif,Scif,Saif")
        self.assertEqual((first.vlan, first.gateway, first.vrf), ("200", "192.0.2.1", "VPN_LAB"))
        self.assertEqual(first.logical_ips[1].label, "Saif(S1-U, N3)")
        self.assertEqual(second.node, first.node)
        self.assertEqual(second.ip_version, 6)
        self.assertEqual(second.logical_ips[0].source_text, "2001:db8:0:0:0:0:0:5/128(Phif)")

        result = inspect_workbook(data)
        self.assertEqual(result["nodes"], ["UPFLAB01", "UPFLAB02"])
        self.assertEqual(result["node_summaries"][0], {
            "node": "UPFLAB01",
            "hostname": "upflab01.node.5gc.mnc001.mcc510.3gppnetwork.org",
            "vrfs": 3,
            "logical_ipv4": 4,
            "logical_ipv6": 2,
            "glif": 2,
        })

    def test_generates_same_content_for_four_extensions_with_default_group_order(self):
        data = initial_fixture()
        base_options = {"node": "UPFLAB01", "extension": "conf"}
        default = generate_script(data, base_options)
        self.assertEqual(generate_script(data, {**base_options, "hostname": " "}), default)
        self.assertEqual(default["summary"], {"vrfs": 3, "logical_ipv4": 4, "logical_ipv6": 2})
        self.assertEqual([line.split(":", 1)[0] for line in default["content"].splitlines() if line], [
            "ADD VPNINST", "ADD VPNINST", "ADD VPNINST",
            "ADD LOGICINF", "ADD LOGICINF", "ADD LOGICINF", "ADD LOGICINF",
            "SET UPINFO", "SET LICENSESWITCH", "ADD LOGICINF", "ADD LOGICINF",
        ])
        names = [line.split('"')[1] for line in default["content"].splitlines() if line.startswith("ADD LOGICINF")]
        self.assertEqual(names, ["Saif1/1/0", "Scif1/1/0", "Paif1/1/0", "N4if1/0/0", "Phif1/0/1", "Phif1/0/2"])
        self.assertIn('IPV4MASK1="255.255.255.240", IPV4MTU=1500', default["content"])
        self.assertIn('IPV6ADDRESS1="2001:db8:0:0:0:0:0:5", IPV6MTU=1800', default["content"])
        self.assertIn('SET LICENSESWITCH:LICITEM="LKV3G5CUFM01", SWITCH=ENABLE;', default["content"])
        self.assertNotIn("VPN_OTHER", default["content"])
        for extension in ("txt", "ini", "conf", "cfg"):
            with self.subTest(extension=extension):
                result = generate_script(data, {**base_options, "extension": extension})
                self.assertEqual(result["content"], default["content"])
                self.assertEqual(result["name"], f"UPFLAB01 initial config.{extension}")

    def test_optional_groups_and_manual_settings(self):
        result = generate_script(initial_fixture(), {
            "node": "UPFLAB01",
            "hostname": "custom.lab.example",
            "extension": "cfg",
            "include_glif": True,
            "include_phif": False,
            "advanced": {"ipv4_mtu": 1600, "slice_enabled": True, "license_id": "LAB_TEST", "license_enabled": False},
        })
        content = result["content"]
        self.assertEqual(result["summary"], {"vrfs": 3, "logical_ipv4": 6, "logical_ipv6": 0})
        ordered = ['NAME="N4if1/0/0"', 'NAME="Glif1/0/0"', 'NAME="Glif1/0/1"', 'SET UPINFO:HOSTNAME="custom.lab.example"']
        positions = [content.index(entry) for entry in ordered]
        self.assertEqual(positions, sorted(positions))
        self.assertIn('IPV4MTU=1600, VPNINSTANCE="VPN_LI", IPVERSION=IPV4, SLICEATTRSW=ENABLE', content)
        self.assertIn('SET LICENSESWITCH:LICITEM="LAB_TEST", SWITCH=DISABLE;', content)
        self.assertNotIn("IPV6ADDRESS1", content)
        absent = generate_script(initial_fixture(), {"node": "UPFLAB02", "extension": "txt", "include_glif": True})
        self.assertEqual(absent["summary"], {"vrfs": 1, "logical_ipv4": 1, "logical_ipv6": 0})

    def test_rejects_malformed_addresses_conflicts_and_unsafe_options(self):
        for value in ("198.51.100.10/32(Paif(", "198.51.100.10/34(Paif)", "2001:db8::5/128"):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, r"baris 4 .*Logical Interface IP Address"):
                inspect_workbook(initial_fixture({(1, 4, 17): value}))
        with self.assertRaisesRegex(ValueError, "prefix atau kelompok berbeda"):
            inspect_workbook(initial_fixture({(1, 7, 17): "198.51.100.10/28(Paif)"}))

        data = initial_fixture()
        base_options = {"node": "UPFLAB01", "extension": "conf"}
        for options in (
            {"extension": "exe"}, {"hostname": 'host";'}, {"node": "UPFLAB03"},
            {"include_glif": "true"}, {"include_phif": 0}, {"advanced": {"ipv6_mtu": 500}},
            {"advanced": {"slice_enabled": 1}}, {"advanced": {"license_id": 'X";'}},
        ):
            with self.subTest(options=options), self.assertRaises(ValueError):
                generate_script(data, base_options | options)
