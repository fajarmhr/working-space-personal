"""Huawei UPF initial configuration derived from the LLD NP Card Connection table."""

from dataclasses import dataclass
import re

from workspace.huawei_lld import SERVICE_SHEET, number, token
from workspace.huawei_upf_lld import LogicalIp, NpRecord, read_np_records
from workspace.huawei_xlsx import read_xlsx


EXTENSIONS = ("txt", "ini", "conf", "cfg")
DEFAULTS = {
    "ipv4_mtu": 1500,
    "ipv6_mtu": 1800,
    "slice_enabled": False,
    "license_id": "LKV3G5CUFM01",
    "license_enabled": True,
    "include_phif": True,
    "include_glif": False,
}
ADVANCED_FIELDS = {"ipv4_mtu", "ipv6_mtu", "slice_enabled", "license_id", "license_enabled"}
HOSTNAME_SUFFIX = ".node.5gc.mnc001.mcc510.3gppnetwork.org"

IPV4_GROUPS = {
    "saif": ("Saif1/1", 0),
    "scif": ("Scif1/1", 0),
    "paif": ("Paif1/1", 0),
    "n4if": ("N4if1/0", 0),
    "glif": ("Glif1/0", 0),
}
VPN_GROUP_ORDER = ("n4if", "paif", "scif", "phif", "glif", "saif", "sgi")


@dataclass(frozen=True)
class InterfaceBinding:
    vrf: str
    logical_ip: LogicalIp


def _group(value: str) -> str:
    match = re.match(r"(saif|scif|paif|n4(?:if)?|phif|glif|sgi)(?![a-z0-9])", value.strip(), re.I)
    name = match[1].lower() if match else ""
    return "n4if" if name == "n4" else name


def _read_nodes(data: bytes) -> dict[str, list[NpRecord]]:
    nodes: dict[str, list[NpRecord]] = {}
    for row in read_np_records(read_xlsx(data)):
        nodes.setdefault(row.node, []).append(row)
    return nodes


def _source_bindings(records: list[NpRecord]) -> tuple[list[str], dict[str, list[InterfaceBinding]]]:
    priorities = {service: index for index, service in enumerate(VPN_GROUP_ORDER)}
    vrfs: dict[str, int] = {}
    groups: dict[str, list[InterfaceBinding]] = {name: [] for name in (*IPV4_GROUPS, "phif")}
    seen = {}
    for row in records:
        source = f"{SERVICE_SHEET}!baris {row.row}"
        vrf = token(row.vrf, f"{source} VRF")
        rank = priorities.get(_group(row.logical_interface), len(priorities))
        vrfs[vrf] = min(vrfs.get(vrf, rank), rank)

        for logical_ip in row.logical_ips:
            label = logical_ip.label or row.logical_interface
            group = _group(label)
            if group not in groups or (not logical_ip.label and "," in row.logical_interface):
                raise ValueError(f"{source}: kelompok Logical Interface IP Address tidak dikenali.")
            family = 6 if group == "phif" else 4
            if logical_ip.address.version != family:
                raise ValueError(f"{source}: kelompok {group.upper()} memerlukan IPv{family}.")

            address = logical_ip.address
            key = (vrf, address.ip)
            signature = (group, address.network.prefixlen)
            if key in seen:
                if seen[key] != signature:
                    raise ValueError(f"{source}: satu alamat dalam VRF memiliki prefix atau kelompok berbeda.")
                continue
            seen[key] = signature
            groups[group].append(InterfaceBinding(vrf, logical_ip))

    return sorted(vrfs, key=vrfs.__getitem__), groups


def _default_hostname(node: str) -> str:
    return f"{node.lower()}{HOSTNAME_SUFFIX}"


def inspect_workbook(data: bytes) -> dict:
    nodes = _read_nodes(data)
    summaries = []
    for node, records in nodes.items():
        vrfs, groups = _source_bindings(records)
        summaries.append({
            "node": node,
            "hostname": _default_hostname(node),
            "vrfs": len(vrfs),
            "logical_ipv4": sum(len(groups[group]) for group in IPV4_GROUPS if group != "glif"),
            "logical_ipv6": len(groups["phif"]),
            "glif": len(groups["glif"]),
        })
    return {
        "nodes": list(nodes),
        "node_summaries": summaries,
        "defaults": DEFAULTS.copy(),
        "extensions": list(EXTENSIONS),
    }


def _flag(value, label: str) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"{label} harus berupa pilihan aktif/nonaktif.")
    return value


def _command_settings(options: dict) -> dict:
    advanced = options.get("advanced", {})
    if not isinstance(advanced, dict) or advanced.keys() - ADVANCED_FIELDS:
        raise ValueError("Parameter lanjutan initial config tidak valid.")
    settings = DEFAULTS | advanced
    settings["ipv4_mtu"] = number(settings["ipv4_mtu"], "MTU IPv4", 68, 65535)
    settings["ipv6_mtu"] = number(settings["ipv6_mtu"], "MTU IPv6", 1280, 65535)
    for field, label in (("slice_enabled", "Slice"), ("license_enabled", "Status license")):
        settings[field] = _flag(settings[field], label)
    license_id = settings["license_id"]
    if not isinstance(license_id, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", license_id):
        raise ValueError("License ID harus berisi 1–64 huruf, angka, garis bawah, atau minus.")
    for field, label in (("include_phif", "PHIF"), ("include_glif", "GLIF")):
        settings[field] = _flag(options.get(field, settings[field]), label)
    return settings


def _switch(enabled: bool) -> str:
    return "ENABLE" if enabled else "DISABLE"


def _logic_commands(
    bindings: list[InterfaceBinding], name_prefix: str, first_index: int, settings: dict,
) -> list[str]:
    commands = []
    slice_switch = _switch(settings["slice_enabled"])
    for index, binding in enumerate(bindings, first_index):
        logical_ip = binding.logical_ip
        address = logical_ip.source_text.split("/", 1)[0]
        name = f"{name_prefix}/{index}"
        if logical_ip.address.version == 4:
            parameters = (
                f'IPV4ADDRESS1="{address}", IPV4MASK1="{logical_ip.address.netmask}", '
                f'IPV4MTU={settings["ipv4_mtu"]}, VPNINSTANCE="{binding.vrf}", IPVERSION=IPV4'
            )
        else:
            parameters = (
                f'IPV6ADDRESS1="{address}", IPV6MTU={settings["ipv6_mtu"]}, '
                f'VPNINSTANCE="{binding.vrf}", IPVERSION=IPV6, '
                f"IPV6PREFIXLEN1={logical_ip.address.network.prefixlen}"
            )
        commands.append(f'ADD LOGICINF:NAME="{name}", {parameters}, SLICEATTRSW={slice_switch};')
    return commands


def generate_script(data: bytes, options: dict) -> dict:
    node = options.get("node")
    if not isinstance(node, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}", node):
        raise ValueError("Pilih NE yang valid.")
    extension = options.get("extension")
    if extension not in EXTENSIONS:
        raise ValueError("Pilih format .txt, .ini, .conf, atau .cfg.")
    hostname = options.get("hostname", "")
    if isinstance(hostname, str):
        hostname = hostname.strip() or _default_hostname(node)
    label_pattern = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
    if (
        not isinstance(hostname, str) or len(hostname) > 253
        or not re.fullmatch(rf"{label_pattern}(?:\.{label_pattern})*", hostname)
    ):
        raise ValueError("Hostname harus berupa nama DNS yang valid.")

    settings = _command_settings(options)
    nodes = _read_nodes(data)
    if node not in nodes:
        raise ValueError("NE yang dipilih tidak ditemukan pada LLD.")
    vrfs, groups = _source_bindings(nodes[node])
    if not settings["include_glif"]:
        groups["glif"] = []
    blocks = [[f'ADD VPNINST:VPNINSTANCE="{vrf}";' for vrf in vrfs]]
    for group, (prefix, first_index) in IPV4_GROUPS.items():
        if groups[group]:
            blocks.append(_logic_commands(groups[group], prefix, first_index, settings))
    blocks.append([
        f'SET UPINFO:HOSTNAME="{hostname}";',
        f'SET LICENSESWITCH:LICITEM="{settings["license_id"]}", SWITCH={_switch(settings["license_enabled"])};',
    ])
    phif = groups["phif"] if settings["include_phif"] else []
    if phif:
        blocks.append(_logic_commands(phif, "Phif1/0", 1, settings))

    return {
        "name": f"{node} initial config.{extension}",
        "content": "\r\n\r\n".join("\r\n".join(block) for block in blocks) + "\r\n\r\n\r\n",
        "summary": {
            "vrfs": len(vrfs),
            "logical_ipv4": sum(len(groups[group]) for group in IPV4_GROUPS),
            "logical_ipv6": len(phif),
        },
    }
