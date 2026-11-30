"""Parse RAN destination lists and source profiles for Huawei Batch Ping."""

import codecs
import csv
from io import StringIO
from ipaddress import IPv4Address, IPv4Interface, IPv4Network
from pathlib import PurePath
import re
from typing import TypedDict

from workspace.huawei_xlsx import MAX_UPLOAD, read_xlsx


DESTINATION_HEADERS = {
    "ip", "ipv4", "ipaddr", "ipaddress", "destip", "dstip", "destinationip",
    "destinationipaddress", "targetip", "targetipaddress", "alamatip", "iptujuan",
    "ipran", "ranip", "ipenodeb", "enodebip", "ipgnodeb", "gnodebip",
}
VPN_HEADERS = {"vpn", "vpnname", "vpninstance", "vpninstancename", "vrf", "vrfname"}
TDF_ROLES = ("s1u", "gn", "om")
IP_TOKEN = re.compile(r"(?<![A-Za-z0-9./:])(?:[0-9]{1,3}\.){3}[0-9]{1,3}(?:/[0-9]{1,3})?(?![A-Za-z0-9./:])")
VPN_TOKEN = re.compile(r"[A-Za-z0-9_.:/-]{1,100}")
RANGE_JOIN = re.compile(r"[ \t]*(?:-|–|—|~|to|sampai|hingga)[ \t]*", re.IGNORECASE)
RANGE_SUFFIX = re.compile(r"[ \t]*[-–—~][ \t]*[0-9]{1,3}(?![A-Za-z0-9./:])")


class RanDestination(TypedDict):
    address: str
    vpn: str


class PingProfile(TypedDict):
    sources: list[str]
    destinations: list[str]
    subnets: list[str]
    datacom_vrf: str


class PingTdf(TypedDict):
    node: str
    profiles: dict[str, PingProfile]
    om_networks: list[IPv4Network]


def _header(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", value.casefold())


def _ran_rows(rows: list[tuple[int, list[str]]], source: str) -> list[RanDestination]:
    rows = [
        (number, [value.strip() for value in row])
        for number, row in rows
        if any(value.strip() for value in row) and not (len(row) == 1 and row[0].lstrip().startswith("#"))
    ]
    if not rows:
        return []

    header = [_header(value) for value in rows[0][1]]
    ip_columns = [index for index, title in enumerate(header) if title in DESTINATION_HEADERS]
    vpn_columns = [index for index, title in enumerate(header) if title in VPN_HEADERS]
    if len(ip_columns) > 1 or len(vpn_columns) > 1:
        raise ValueError(f"{source}: gunakan satu kolom IP target dan maksimal satu kolom VPN.")
    populated = [index for index, value in enumerate(rows[0][1]) if value]
    ip_column = ip_columns[0] if ip_columns else populated[0]
    vpn_column = vpn_columns[0] if vpn_columns else None

    targets = []
    for number, row in rows[1:] if ip_columns else rows:
        location = f"{source}!baris {number}"
        if not ip_columns and any(value for index, value in enumerate(row) if index != ip_column):
            raise ValueError(f"{location}: gunakan satu kolom alamat IPv4 atau sertakan header IP target.")
        address = row[ip_column] if ip_column < len(row) else ""
        try:
            canonical = str(IPv4Address(address))
        except ValueError as error:
            raise ValueError(f"{location}: IP target IPv4 tidak valid.") from error
        vpn = row[vpn_column] if vpn_column is not None and vpn_column < len(row) else ""
        if vpn and not VPN_TOKEN.fullmatch(vpn):
            raise ValueError(f"{location}: nama VPN tidak valid.")
        targets.append(RanDestination(address=canonical, vpn=vpn))
    return targets


def _text_rows(data: bytes) -> list[tuple[int, list[str]]]:
    encoding = "utf-16" if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)) else "utf-8-sig"
    try:
        text = data.decode(encoding)
    except UnicodeError as error:
        raise ValueError("Berkas target harus menggunakan encoding UTF-8 atau UTF-16 dengan BOM.") from error
    header = next((line for line in text.splitlines() if line.strip() and not line.lstrip().startswith("#")), "")
    try:
        delimiter = csv.Sniffer().sniff(header, delimiters=",;\t").delimiter
    except csv.Error:
        delimiter = ","
    try:
        reader = csv.reader(StringIO(text, newline=""), delimiter=delimiter, strict=True)
        return [(reader.line_num, row) for row in reader]
    except csv.Error as error:
        raise ValueError("Format tabel TXT/CSV target tidak valid.") from error


def read_ran_destinations(data: bytes, filename: str) -> list[RanDestination]:
    if not data or len(data) > MAX_UPLOAD:
        raise ValueError("Ukuran berkas target harus 1 byte hingga 10 MB.")
    suffix = PurePath(filename).suffix.casefold()
    if suffix == ".xlsx":
        targets = []
        for sheet in read_xlsx(data):
            rows = [(row, [values.get(col, "") for col in range(1, max(values) + 1)])
                    for row, values in sheet.rows()]
            targets.extend(_ran_rows(rows, sheet.name))
    elif suffix in {".txt", ".csv"}:
        targets = _ran_rows(_text_rows(data), "Daftar target")
    else:
        raise ValueError("Pilih daftar target dalam format TXT, CSV, atau XLSX.")

    unique = {(target["address"], target["vpn"]): target for target in targets}
    if not unique:
        raise ValueError("Daftar target tidak berisi alamat IPv4.")
    return list(unique.values())


def _interfaces(value: str, location: str) -> list[IPv4Interface]:
    tokens = list(IP_TOKEN.finditer(value))
    ranges = set()
    for index, (first, last) in enumerate(zip(tokens, tokens[1:])):
        if RANGE_JOIN.fullmatch(value[first.end():last.start()]):
            ranges.update((index, index + 1))
    try:
        return [
            IPv4Interface(token.group())
            for index, token in enumerate(tokens)
            if index not in ranges and not RANGE_SUFFIX.match(value[token.end():])
        ]
    except ValueError as error:
        raise ValueError(f"{location}: alamat IPv4 atau prefix tidak valid.") from error


def _host(interface: IPv4Interface) -> bool:
    return (interface.network.prefixlen >= 31
            or interface.ip not in (interface.network.network_address, interface.network.broadcast_address))


def read_ping_tdf(data: bytes) -> PingTdf:
    sheet, = read_xlsx(data, sheet_names={"TDF"})
    rows = list(sheet.rows())
    required = {"localne", "service", "localserviceip"}
    for header, row in rows:
        columns = {_header(value): col for col, value in row.items() if value.strip()}
        if required <= columns.keys():
            break
    else:
        raise ValueError("TDF perlu header Local NE, Service, dan Local Service IP.")

    profiles: dict[str, PingProfile] = {
        role: {"sources": [], "destinations": [], "subnets": [], "datacom_vrf": ""}
        for role in TDF_ROLES
    }
    om_networks: dict[IPv4Network, None] = {}
    nodes = set()
    role = ""
    for number, _ in rows:
        if number <= header:
            continue
        service = _header(sheet.value(number, columns["service"]))
        node = sheet.value(number, columns["localne"])
        if service:
            # Reset on unrelated services such as Gn (N4).
            role = service if service in profiles else ""
        if not role:
            continue
        if node:
            nodes.add(node)
        profile = profiles[role]
        source = f"TDF!baris {number} (Local Service IP)"
        local = _interfaces(sheet.value(number, columns["localserviceip"]), source)
        if role == "om":
            om_networks.update(dict.fromkeys(address.network for address in local))
            continue
        profile["sources"].extend(str(address.ip) for address in local if _host(address))
        if "destinationip" in columns:
            source = f"TDF!baris {number} (Destination IP)"
            destination = _interfaces(sheet.value(number, columns["destinationip"]), source)
            profile["destinations"].extend(str(address.ip) for address in destination)
        if "datacomvrfname" in columns:
            vrf = sheet.value(number, columns["datacomvrfname"])
            if vrf and profile["datacom_vrf"] and vrf != profile["datacom_vrf"]:
                raise ValueError(f"TDF!baris {number}: beberapa nilai Datacom VRF ditemukan untuk {role.upper()}.")
            if vrf:
                profile["datacom_vrf"] = vrf

    if len(nodes) != 1:
        raise ValueError("TDF harus memiliki satu Local NE untuk layanan S1U, Gn, atau OM.")
    for profile in profiles.values():
        for field in ("sources", "destinations"):
            profile[field] = list(dict.fromkeys(profile[field]))
    profiles["om"]["subnets"] = [str(network) for network in om_networks if network.prefixlen < 32]
    node, = nodes
    return PingTdf(node=node, profiles=profiles, om_networks=list(om_networks))
