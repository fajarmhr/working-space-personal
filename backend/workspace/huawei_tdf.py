"""Build the UPF TDF workbook from the LLD's service and management tables."""

from dataclasses import dataclass
from ipaddress import ip_address, ip_network
import re

from workspace.huawei_lld import normalized
from workspace.huawei_tdf_xlsx import write_tdf_xlsx
from workspace.huawei_upf_lld import NpRecord, read_np_records
from workspace.huawei_xlsx import Sheet, read_xlsx


DEFAULTS = {
    "location": "Palembang",
    "local_operator": "IOH",
    "include_phif": True,
    "include_glif": True,
}
SERVICE_ORDER = ("S1U", "Gn", "Gn (N4)", "Phif", "Li", "Sgi")
OM_VRF = re.compile(r"(?:^|[^a-z0-9])o(?:a)?m(?:$|[^a-z0-9])", re.IGNORECASE)
MANAGEMENT_SECTIONS = ("CloudOS", "PaaS Lite I Layer Network Design")
BARE_METAL_SECTION = "5G Core P Layer Logical Network Design(Bare metal)"


@dataclass(frozen=True)
class TdfService:
    name: str
    local_ip: str
    gateway: str
    vlan: str
    vrf: str

    def cells(self) -> tuple[str, ...]:
        return self.name, self.local_ip, "", self.gateway, self.vlan, self.vrf


def inspect_tdf(data: bytes) -> dict:
    sheets = read_xlsx(data)
    _networks_sheet(sheets)
    nodes = sorted({record.node for record in read_np_records(sheets)})
    return {
        "nodes": nodes,
        "defaults": {**DEFAULTS, "local_ne": nodes[0] if len(nodes) == 1 else ""},
    }


def _text(options: dict, key: str, label: str, default: str, limit: int) -> str:
    field = options.get(key, default)
    if not isinstance(field, str):
        raise ValueError(f"{label} harus berisi 1–{limit} karakter.")
    field = field.strip() or default
    if not 1 <= len(field) <= limit:
        raise ValueError(f"{label} harus berisi 1–{limit} karakter.")
    if any(ord(char) < 32 for char in field):
        raise ValueError(f"{label} mengandung karakter kontrol.")
    return field


def _enabled(options: dict, key: str) -> bool:
    field = options.get(key, DEFAULTS[key])
    if not isinstance(field, bool):
        raise ValueError(f"{key} harus berupa pilihan aktif atau nonaktif.")
    return field


def _networks_sheet(sheets: list[Sheet]) -> Sheet:
    sheet = next((sheet for sheet in sheets if sheet.name == "Networks"), None)
    if sheet is None:
        raise ValueError("Sheet 'Networks' diperlukan untuk TDF.")
    return sheet


def _ip_service(label: str) -> str:
    label = label.casefold()
    if "n4" in label:
        return "Gn (N4)"
    if "n9" in label or "gn" in label:
        return "Gn"
    return ""


def _np_source(record: NpRecord) -> str:
    return f"5G Core Service IP Design!baris {record.row}"


def _record_services(record: NpRecord) -> dict[str, list[str]]:
    role = record.logical_interface.casefold()
    ips = [entry.source_text for entry in record.logical_ips]
    if any(key in role for key in ("saif", "s1-u", "s1u", "n3")):
        return {"S1U": ips}
    if "phif" in role:
        return {"Phif": ips} if record.ip_version == 6 else {}
    if "glif" in role or normalized(role) == "li":
        return {"Li": ips}
    if "sgi" in role:
        return {"Sgi": []}
    if "n4" in role and "n9" in role:
        groups: dict[str, list[str]] = {}
        for entry in record.logical_ips:
            service = _ip_service(entry.label)
            if not service or ("n4" in entry.label.casefold() and "n9" in entry.label.casefold()):
                raise ValueError(f"{_np_source(record)}: keterangan IP perlu penanda N4 atau N9/Gn.")
            groups.setdefault(service, []).append(entry.source_text)
        if not groups:
            raise ValueError(f"{_np_source(record)}: daftar IP N4/N9 kosong.")
        return groups
    service = _ip_service(role)
    return {service: ips} if service else {}


def _gateway(value: str, family: int, source: str) -> str:
    try:
        parsed = ip_address(value)
        if parsed.version != family or "%" in value:
            raise ValueError()
    except ValueError as error:
        raise ValueError(f"{source}: gateway IPv{family} tidak valid.") from error
    return value


def _vlan(value: str, source: str) -> str:
    if not re.fullmatch(r"[0-9]{1,4}", value) or not 1 <= int(value) <= 4094:
        raise ValueError(f"{source}: VLAN harus bernilai 1–4094.")
    return value


def _gn_lines(ips: dict[str, None]) -> str:
    lines = []
    previous_group = ""
    for ip in ips:
        group = ip.partition("(")[2].partition("(")[0].rstrip(")").casefold()
        if previous_group and group and group != previous_group:
            lines.append("")
        lines.append(ip)
        previous_group = group
    return "\n".join(lines)


def _np_service(name: str, entries: list[tuple[NpRecord, list[str]]]) -> TdfService:
    bindings: dict[int, dict[tuple[str, str], None]] = {}
    vrfs: dict[int, str] = {}
    local_ips: dict[str, None] = {}
    for record, ips in entries:
        source = _np_source(record)
        family = record.ip_version
        if not record.vrf or record.vrf == "-":
            raise ValueError(f"{source}: VRF untuk {name} kosong.")
        if vrfs.setdefault(family, record.vrf) != record.vrf:
            raise ValueError(f"{source}: beberapa VRF IPv{family} ditemukan untuk {name}.")
        binding = (_gateway(record.gateway, family, source), _vlan(record.vlan, source))
        bindings.setdefault(family, {})[binding] = None
        local_ips.update(dict.fromkeys(ips))

    families = sorted(bindings)
    gateway_groups = ["\n".join(gateway for gateway, _ in bindings[family]) for family in families]
    vlans = [vlan for family in families for _, vlan in bindings[family]]
    if name == "Sgi":
        # IPv4 and IPv6 share the physical VLANs. The template displays the IPv6 VRF when present.
        return TdfService(name, "in IP Pool Sheet", "\n\n".join(gateway_groups),
                          "\n".join(dict.fromkeys(vlans)), vrfs[families[-1]])
    if len(set(vrfs.values())) != 1:
        raise ValueError(f"{name}: beberapa VRF ditemukan untuk satu baris TDF.")
    if not local_ips:
        raise ValueError(f"{name}: daftar IP layanan kosong di LLD.")
    service_ips = _gn_lines(local_ips) if name == "Gn" else "\n".join(local_ips)
    return TdfService(name, service_ips, "\n".join(gateway_groups),
                      "\n".join(vlans), vrfs[families[0]])


def _service_rows(records: list[NpRecord], include_phif: bool, include_glif: bool) -> list[TdfService]:
    selected = set(SERVICE_ORDER)
    if not include_phif:
        selected.remove("Phif")
    if not include_glif:
        selected.remove("Li")
    groups: dict[str, list[tuple[NpRecord, list[str]]]] = {}
    for record in records:
        for name, ips in _record_services(record).items():
            if name in selected:
                groups.setdefault(name, []).append((record, ips))
    return [_np_service(name, groups[name]) for name in SERVICE_ORDER if name in groups]


def _network_records(sheet: Sheet, title: str, required: tuple[str, ...]):
    rows = [(row, values) for row, values in sheet.rows() if any(v.strip() for v in values.values())]
    starts = [i for i, (_, values) in enumerate(rows) if normalized(values.get(1, "")) == normalized(title)]
    if not starts:
        return
    if len(starts) != 1:
        raise ValueError(f"Networks: judul bagian '{title}' muncul lebih dari sekali.")
    start = starts[0]
    if start + 1 == len(rows):
        raise ValueError(f"Networks: header bagian '{title}' kosong.")
    _, values = rows[start + 1]
    columns = {normalized(value): col for col, value in values.items() if value.strip()}
    missing = [name for name in required if normalized(name) not in columns]
    if missing:
        raise ValueError(f"Networks: bagian '{title}' memerlukan kolom {', '.join(missing)}.")
    for row, values in rows[start + 2:]:
        if len({value.strip() for value in values.values() if value.strip()}) <= 2:
            break
        fields = {name: sheet.value(row, columns[normalized(name)]) for name in required}
        yield row, fields


@dataclass(frozen=True)
class ManagementNetwork:
    row: int
    address: str
    mask: str
    gateway: str
    vlan: str
    vrf: str = ""
    dc: str = ""
    logical_network: str = ""

    def cells(self) -> tuple[str, str, str]:
        source = f"Networks!baris {self.row}"
        try:
            network = ip_network(f"{self.address}/{self.mask}")
        except ValueError as error:
            raise ValueError(f"{source}: alamat jaringan atau subnet mask OM tidak valid.") from error
        if self.gateway in {"", "-"}:
            gateway = str(next(iter(network.hosts())))
        else:
            gateway = _gateway(self.gateway, network.version, source)
            if ip_address(gateway) not in network:
                raise ValueError(f"{source}: gateway OM berada di luar subnet.")
        vlan = "" if self.vlan in {"", "-"} else _vlan(self.vlan, source)
        return network.with_prefixlen, gateway, vlan


def _management_service(sheet: Sheet, node: str) -> TdfService | None:
    infrastructure = []
    for title in MANAGEMENT_SECTIONS:
        fields = ("DC", "VRF(L3GW)", "IP Address Range", "IP Subnet Mask", "GateWay", "VLAN ID")
        for row, values in _network_records(sheet, title, fields):
            vrf = values["VRF(L3GW)"]
            if OM_VRF.search(vrf):
                infrastructure.append(ManagementNetwork(
                    row, values["IP Address Range"], values["IP Subnet Mask"],
                    values["GateWay"], values["VLAN ID"], vrf, values["DC"],
                ))

    bare_metal = []
    fields = ("Product Name", "Logical Network", "Network Address", "Subnet Mask",
              "Gateway Address", "VLAN ID", "Description")
    for row, values in _network_records(sheet, BARE_METAL_SECTION, fields):
        if values["Product Name"] == node and OM_VRF.search(values["Description"]):
            bare_metal.append(ManagementNetwork(
                row, values["Network Address"], values["Subnet Mask"],
                values["Gateway Address"], values["VLAN ID"],
                logical_network=values["Logical Network"],
            ))
    if not infrastructure and not bare_metal:
        return None

    vrfs = {item.vrf for item in infrastructure}
    if len(vrfs) > 1:
        vrfs = {vrf for vrf in vrfs if any(
            re.search(rf"(?<![a-z0-9]){re.escape(vrf)}(?![a-z0-9])", item.logical_network, re.IGNORECASE)
            for item in bare_metal
        )}
    if len(vrfs) != 1:
        raise ValueError("Networks: VRF OM untuk Local NE sumber tidak dapat ditentukan secara unik.")
    vrf, = vrfs
    infrastructure = [item for item in infrastructure if item.vrf == vrf]
    dcs = {item.dc for item in infrastructure if item.dc not in {"", "-"}}
    if len(dcs) > 1:
        raise ValueError("Networks: beberapa DC mempunyai VRF OM yang sama. Gunakan LLD untuk satu DC.")

    networks = list(dict.fromkeys(item.cells() for item in (*infrastructure, *bare_metal)))
    return TdfService(
        "OM", "\n".join(address for address, _, _ in networks),
        "\n".join(gateway for _, gateway, _ in networks),
        "\n".join(vlan for _, _, vlan in networks if vlan), vrf,
    )


def generate_tdf(data: bytes, options: dict) -> tuple[str, bytes]:
    sheets = read_xlsx(data)
    networks = _networks_sheet(sheets)
    records = read_np_records(sheets)
    nodes = {record.node for record in records}
    default_node = next(iter(nodes)) if len(nodes) == 1 else ""
    node = _text(options, "source_node", "NE sumber", default_node, 100)
    if node not in nodes:
        raise ValueError("NE sumber tidak ditemukan pada LLD.")
    local_ne = _text(options, "local_ne", "Local NE", node, 23)
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_. -]*", local_ne):
        raise ValueError("Local NE hanya boleh berisi huruf, angka, spasi, titik, garis bawah, atau tanda hubung.")
    location = _text(options, "location", "Location", DEFAULTS["location"], 100)
    operator = _text(options, "local_operator", "Local Operator", DEFAULTS["local_operator"], 100)

    services = _service_rows(
        [record for record in records if record.node == node],
        _enabled(options, "include_phif"), _enabled(options, "include_glif"),
    )
    management = _management_service(networks, node)
    if management:
        services.append(management)
    if not services:
        raise ValueError("Layanan TDF tidak ditemukan untuk NE sumber yang dipilih.")
    content = write_tdf_xlsx(location, local_ne, operator, [service.cells() for service in services])
    return f"TDF_{local_ne}.xlsx", content
