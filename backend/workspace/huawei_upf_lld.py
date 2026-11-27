"""Source records from the NP Card Connection section of the UPF LLD."""

from dataclasses import dataclass
from ipaddress import IPv4Interface, IPv6Interface, ip_interface
import re

from workspace.huawei_lld import SERVICE_SHEET, normalized, table, version
from workspace.huawei_xlsx import Sheet


@dataclass(frozen=True)
class LogicalIp:
    address: IPv4Interface | IPv6Interface
    label: str
    source_text: str


@dataclass(frozen=True)
class NpRecord:
    row: int
    node: str
    logical_interface: str
    ip_version: int
    gateway: str
    vlan: str
    vrf: str
    logical_ips: tuple[LogicalIp, ...]


def _logical_entries(value: str, source: str):
    start = 0
    depth = 0
    for index, character in enumerate(value):
        if character == "(":
            depth += 1
        elif character == ")":
            depth -= 1
            if depth < 0:
                raise ValueError(f"{source}: kurung pada keterangan IP tidak seimbang.")
        elif depth == 0 and character in ",\r\n":
            yield value[start:index].strip()
            start = index + 1
    if depth:
        raise ValueError(f"{source}: kurung pada keterangan IP tidak seimbang.")
    yield value[start:].strip()


def _logical_ips(value: str, family: int, source: str) -> tuple[LogicalIp, ...]:
    if value in {"", "-"}:
        return ()

    addresses = []
    for entry in filter(None, _logical_entries(value, source)):
        match = re.fullmatch(r"([\da-fA-F:.]+/[0-9]+)(?:\s*\((.*)\))?", entry, re.S)
        if not match:
            raise ValueError(f"{source}: gunakan format alamat/prefix atau alamat/prefix(keterangan).")
        try:
            address = ip_interface(match[1])
        except ValueError as error:
            raise ValueError(f"{source}: alamat atau prefix IP tidak valid.") from error
        if address.version != family:
            raise ValueError(f"{source}: jenis alamat berbeda dari IPv{family} pada kolom IP Version.")
        addresses.append(LogicalIp(address, (match[2] or "").strip(), entry))
    if not addresses:
        raise ValueError(f"{source}: daftar alamat IP kosong.")
    return tuple(addresses)


def read_np_records(sheets: list[Sheet]) -> list[NpRecord]:
    sheet = next((sheet for sheet in sheets if sheet.name == SERVICE_SHEET), None)
    if sheet is None:
        raise ValueError(f"Sheet '{SERVICE_SHEET}' diperlukan.")

    np = table(sheet, {"NE Name", "VRF", "Logical Interface IP Address", "IP Version", "Network Card Type"})
    interface_column = next(
        (name for name in ("Logical Interfacce", "Logical Interface") if normalized(name) in np.columns),
        "Logical Interfacce",
    )

    records = []
    for row in np.records:
        source = np.source(row)
        node = np.get(row, "NE Name")
        if not node:
            raise ValueError(f"{source}: NE Name kosong.")
        family = version(np.get(row, "IP Version"), source)
        records.append(NpRecord(
            row=row,
            node=node,
            logical_interface=np.get(row, interface_column),
            ip_version=family,
            gateway=np.get(row, "Gateway Address"),
            vlan=np.get(row, "VLAN ID(VM)"),
            vrf=np.get(row, "VRF"),
            logical_ips=_logical_ips(
                np.get(row, "Logical Interface IP Address"), family, f"{source} (Logical Interface IP Address)",
            ),
        ))
    return records
