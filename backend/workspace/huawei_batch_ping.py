"""Build offline Huawei NGPING and Windows ping scripts."""

from ipaddress import IPv4Address, IPv4Network
import re

from workspace.huawei_lld import token
from workspace.huawei_om_ping_logs import parse_om_ping_log
from workspace.huawei_ping_inputs import read_ping_tdf, read_ran_destinations
from workspace.huawei_ping_xlsx import write_ping_xlsx


SERVICE_LABELS = {"s1u": "S1U", "gn": "GN", "om": "OM"}
WINDOWS_SOURCE = "PC Windows"
MAX_COMMANDS = 10_000
COMMAND_LIMIT_MESSAGE = "Satu berkas Batch Ping maksimal 10.000 perintah."


def _read_inputs(tdf: bytes, ran: bytes | None, ran_name: str):
    design = read_ping_tdf(tdf)
    ran_destinations = read_ran_destinations(ran, ran_name) if ran is not None else []
    return design, ran_destinations


def inspect_batch_ping(tdf: bytes, ran: bytes | None, ran_name: str = "") -> dict:
    design, ran_destinations = _read_inputs(tdf, ran, ran_name)
    om_ranges = _om_host_ranges(design["om_networks"])
    om_count = _om_host_count(om_ranges)
    om_suggestions = _om_addresses(om_ranges) if om_count <= MAX_COMMANDS else []
    destination_counts = {
        "s1u": len(ran_destinations),
        "gn": len(design["profiles"]["gn"]["destinations"]),
        "om": om_count,
    }
    services = {}
    for kind, profile in design["profiles"].items():
        vpn = profile["datacom_vrf"]
        services[kind] = {
            "source_ips": om_suggestions if kind == "om" else profile["sources"],
            "source_subnets": profile["subnets"],
            "vpn": vpn,
            "vpn_suggestions": [vpn] if vpn else [],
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


def _om_host_ranges(networks: list[IPv4Network]) -> list[range]:
    ranges = []
    for network in networks:
        # IPv4 /31 and /32 use every address in the prefix.
        offset = 1 if network.prefixlen < 31 else 0
        ranges.append(range(int(network.network_address) + offset, int(network.broadcast_address) + 1 - offset))
    return ranges


def _om_host_count(ranges: list[range]) -> int:
    # Count the union before enumerating addresses, including when the CIDR is oversized.
    count = end = 0
    for addresses in sorted(ranges, key=lambda addresses: addresses.start):
        count += max(0, addresses.stop - max(end, addresses.start))
        end = max(end, addresses.stop)
    return count


def _om_addresses(ranges: list[range]) -> list[str]:
    unique = dict.fromkeys(address for addresses in ranges for address in addresses)
    return [str(IPv4Address(address)) for address in unique]


def _windows_destinations(networks: list[IPv4Network], options: dict) -> list[str]:
    # Keep source_ip as the input field for the optional OM destination override.
    override = _setting(options, "source_ip", "", "IP tujuan")
    if override:
        try:
            return [str(IPv4Address(override))]
        except ValueError as error:
            raise ValueError("Isi IPv4 tujuan OM yang valid.") from error
    if not networks:
        raise ValueError("Isi IPv4 tujuan OM atau lengkapi Local Service IP layanan OM di sheet TDF.")
    ranges = _om_host_ranges(networks)
    if _om_host_count(ranges) > MAX_COMMANDS:
        raise ValueError(f"{COMMAND_LIMIT_MESSAGE} Kurangi CIDR atau isi satu IP tujuan OM.")
    return _om_addresses(ranges)


def preview_om_script(tdf: bytes, options: dict) -> dict:
    design = read_ping_tdf(tdf)
    targets = _windows_destinations(design["om_networks"], options)
    commands = [_command("om", WINDOWS_SOURCE, target, "") for target in targets]
    return {"node": design["node"], "script": "\r\n".join(commands) + "\r\n", "target_count": len(targets)}


def inspect_om_results(log: bytes) -> dict:
    return {
        "rows": [{"destination_ip": address, **result} for address, result in parse_om_ping_log(log).items()],
    }


def export_om_results(log: bytes, options: dict) -> bytes:
    results = parse_om_ping_log(log)
    na_ips = options.get("na_ips", [])
    if not isinstance(na_ips, list) or len(na_ips) > MAX_COMMANDS:
        raise ValueError("Pilihan NA harus berupa daftar IP tujuan yang valid.")
    if any(not isinstance(address, str) or address not in results or results[address]["loss_percent"] != 100
           for address in na_ips):
        raise ValueError("Status NA hanya tersedia untuk IP tujuan dengan 100% packet loss di log.")
    na_targets = set(na_ips)
    rows = []
    for address, result in results.items():
        status = "OK"
        if result["loss_percent"] == 100:
            status = "NA" if address in na_targets else "NOK"
        rows.append({
            **result,
            "source_ip": WINDOWS_SOURCE,
            "destination_ip": address,
            "vpn": "",
            "command": _command("om", WINDOWS_SOURCE, address, ""),
            "status": status,
        })
    return write_ping_xlsx("om", rows, reviewed=True)


def _ngping_settings(kind: str, profile: dict, ran_destinations: list[dict], options: dict):
    label = SERVICE_LABELS[kind]
    targets = ran_destinations if kind == "s1u" else [
        {"address": address, "vpn": ""} for address in profile["destinations"]
    ]
    if not targets:
        if kind == "s1u":
            raise ValueError("Unggah daftar IP RAN untuk membuat Ping S1U.")
        raise ValueError(f"Isi Destination IP layanan {label} di sheet TDF.")

    source_override = _setting(options, "source_ip", "", "IP source")
    sources = [source_override] if source_override else profile["sources"]
    if not sources:
        raise ValueError(f"Isi IPv4 source {label} atau lengkapi Local Service IP di sheet TDF.")
    sources = [_source_ip(source, label) for source in sources]

    vpn = _setting(options, "vpn", profile["datacom_vrf"], "VPN name")
    if vpn:
        token(vpn, f"VPN name {label}")
    elif any(not target["vpn"] for target in targets):
        raise ValueError(f"Isi VPN {label} atau lengkapi Datacom VRF Name di kolom I sheet TDF.")

    pairs = dict.fromkeys((target["address"], target["vpn"] or vpn) for target in targets)
    return sources, pairs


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
        sources = [WINDOWS_SOURCE]
        pairs = [(address, "") for address in _windows_destinations(design["om_networks"], options)]
    else:
        sources, pairs = _ngping_settings(kind, profile, ran_destinations, options)
    if len(sources) * len(pairs) > MAX_COMMANDS:
        raise ValueError(f"{COMMAND_LIMIT_MESSAGE} Kurangi jumlah IP sumber atau tujuan.")
    rows = [
        {
            "source_ip": source,
            "destination_ip": destination,
            "vpn": vpn,
            "command": _command(kind, source, destination, vpn),
        }
        for source in sources
        for destination, vpn in pairs
    ]

    node = re.sub(r"[^A-Za-z0-9_.-]+", "-", design["node"]).strip(".-")[:64] or "UPF"
    name = f"Ping_{label}_{node}.{extension}"
    if extension == "txt":
        return name, ("\r\n".join(row["command"] for row in rows) + "\r\n").encode("utf-8")
    return name, write_ping_xlsx(kind, rows)
