"""Build offline Huawei NGPING and Windows ping scripts."""

from ipaddress import IPv4Address
import re

from workspace.huawei_lld import token
from workspace.huawei_ping_inputs import read_ping_tdf, read_ran_destinations
from workspace.huawei_ping_xlsx import write_ping_xlsx


SERVICE_LABELS = {"s1u": "S1U", "gn": "GN", "om": "OM"}
DEFAULT_VPNS = {"s1u": "VRF_S1", "gn": "VRF_Gn"}
WINDOWS_SOURCE = "PC Windows"


def _read_inputs(tdf: bytes, ran: bytes | None, ran_name: str):
    design = read_ping_tdf(tdf)
    ran_destinations = read_ran_destinations(ran, ran_name) if ran is not None else []
    return design, ran_destinations


def inspect_batch_ping(tdf: bytes, ran: bytes | None, ran_name: str = "") -> dict:
    design, ran_destinations = _read_inputs(tdf, ran, ran_name)
    destination_counts = {
        "s1u": len(ran_destinations),
        "gn": len(design["profiles"]["gn"]["destinations"]),
        "om": len(design["profiles"]["om"]["sources"]),
    }
    services = {}
    for kind, profile in design["profiles"].items():
        vpn = DEFAULT_VPNS.get(kind, "")
        suggestions = list(dict.fromkeys(filter(None, (vpn, profile["datacom_vrf"]))))
        services[kind] = {
            "source_ips": profile["sources"],
            "source_subnets": profile["subnets"],
            "vpn": vpn,
            "vpn_suggestions": suggestions,
            "destination_count": destination_counts[kind],
        }
    return {
        "node": design["node"],
        "ran_count": len(ran_destinations),
        "ran_vpns": list(dict.fromkeys(target["vpn"] for target in ran_destinations if target["vpn"])),
        "services": services,
    }


def _setting(options: dict, key: str, default: str, label: str) -> str:
    value = options.get(key, "")
    if not isinstance(value, str):
        raise ValueError(f"{label} harus berupa teks.")
    return value.strip() or default


def _source_ip(value: str, label: str) -> str:
    try:
        address = IPv4Address(value)
        if address.is_unspecified or address.is_multicast or int(address) == 0xFFFFFFFF:
            raise ValueError()
    except ValueError as error:
        raise ValueError(f"Isi IPv4 source {label} yang valid.") from error
    return str(address)


def _command(kind: str, source: str, destination: str, vpn: str) -> str:
    if kind == "om":
        return f"ping {destination}"
    packet_count = ",PACKETNUM=2" if kind == "s1u" else ""
    return (
        f'NGPING: IPTYPE=IPv4, VPNNAME="{vpn}", '
        f'SRCIPV4ADDR="{source}", DSTIPV4ADDR="{destination}"{packet_count};'
    )


def _windows_destinations(tdf_addresses: list[str], options: dict) -> list[str]:
    # Keep source_ip as the input field for the optional OM destination override.
    override = _setting(options, "source_ip", "", "IP tujuan")
    if override:
        try:
            return [str(IPv4Address(override))]
        except ValueError as error:
            raise ValueError("Isi IPv4 tujuan OM yang valid.") from error
    if not tdf_addresses:
        raise ValueError("Isi IPv4 tujuan OM atau lengkapi Local Service IP layanan OM di sheet TDF.")
    return tdf_addresses


def _ngping_settings(kind: str, profile: dict, ran_destinations: list[dict], options: dict):
    label = SERVICE_LABELS[kind]
    targets = ran_destinations if kind == "s1u" else [
        {"address": address, "vpn": ""} for address in profile["destinations"]
    ]
    if not targets:
        if kind == "s1u":
            raise ValueError("Unggah daftar IP RAN untuk membuat Ping S1U.")
        raise ValueError(f"Isi Destination IP layanan {label} di sheet TDF.")

    default_source = next(iter(profile["sources"]), "")
    source = _source_ip(_setting(options, "source_ip", default_source, "IP source"), label)
    vpn = token(_setting(options, "vpn", DEFAULT_VPNS[kind], "VPN name"), f"VPN name {label}")
    pairs = dict.fromkeys(
        (target["address"], token(target["vpn"] or vpn, f"VPN name {label}")) for target in targets
    )
    return source, pairs


def export_batch_ping(tdf: bytes, ran: bytes | None, ran_name: str, options: dict) -> tuple[str, bytes]:
    kind = options.get("service")
    if not isinstance(kind, str) or kind not in SERVICE_LABELS:
        raise ValueError("Pilih layanan S1U, GN, atau OM.")
    extension = options.get("format", "xlsx")
    if extension != "xlsx" and (kind != "om" or extension != "txt"):
        raise ValueError("Pilih format XLSX atau TXT untuk script OM.")
    label = SERVICE_LABELS[kind]
    design, ran_destinations = _read_inputs(tdf, None if kind == "om" else ran, ran_name)
    profile = design["profiles"][kind]
    if kind == "om":
        source = WINDOWS_SOURCE
        pairs = [(address, "") for address in _windows_destinations(profile["sources"], options)]
    else:
        source, pairs = _ngping_settings(kind, profile, ran_destinations, options)
    if len(pairs) > 10_000:
        raise ValueError("Satu berkas Batch Ping maksimal 10.000 perintah. Kurangi daftar IP tujuan.")
    rows = [
        {
            "source_ip": source,
            "destination_ip": destination,
            "vpn": vpn,
            "command": _command(kind, source, destination, vpn),
        }
        for destination, vpn in pairs
    ]

    node = re.sub(r"[^A-Za-z0-9_.-]+", "-", design["node"]).strip(".-")[:64] or "UPF"
    name = f"Ping_{label}_{node}.{extension}"
    if extension == "txt":
        return name, ("\r\n".join(row["command"] for row in rows) + "\r\n").encode("utf-8")
    return name, write_ping_xlsx(kind, rows)
