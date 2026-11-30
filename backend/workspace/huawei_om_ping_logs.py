"""Read completed IPv4 ping summaries from uploaded terminal logs."""

import codecs
from ipaddress import IPv4Address
import re
from typing import TypedDict

from workspace.huawei_xlsx import MAX_UPLOAD


MAX_LOG_RESULTS = 10_000
TERMINAL_ESCAPE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
WINDOWS_START = re.compile(r"^Pinging\s+(?P<target>.+?)\s+with\s+", re.IGNORECASE)
WINDOWS_STATS = re.compile(r"^(?:Ping statistics for|Statistik ping untuk)\s+(?P<target>[^:]+):", re.IGNORECASE)
UNIX_START = re.compile(r"^PING\s+(?P<target>\S+(?:\s+\([^()]+\))?)")
UNIX_STATS = re.compile(r"^---\s+(?P<target>.+?)\s+ping statistics\s+---", re.IGNORECASE)
PING_COMMAND = re.compile(r"^(?:.*?[>$#]\s*)?ping(?:\.exe)?\s+(?P<arguments>.+)$", re.IGNORECASE)
TARGET_ALIAS = re.compile(r"(?P<name>\S+)\s+[\[(](?P<address>[^\])]+)[\])]")
PERCENT = r"(?P<loss>[0-9]{1,3}(?:[.,][0-9]{1,8})?)\s*%"
COUNT = r"[0-9]{1,10}"
WINDOWS_SUMMARY = re.compile(
    rf"^(?:Packets|Paket)\s*:\s*(?:Sent|Terkirim)\s*=\s*(?P<sent>{COUNT})\s*,\s*"
    rf"(?:Received|Diterima)\s*=\s*(?P<received>{COUNT})\s*,\s*"
    rf"(?:Lost|Hilang)\s*=\s*(?P<lost>{COUNT})\s*\({PERCENT}\s*(?:loss|hilang)\)",
    re.IGNORECASE,
)
UNIX_SUMMARY = re.compile(
    rf"^(?P<sent>{COUNT})\s+packets?\s+transmitted,\s*(?P<received>{COUNT})\s+(?:packets?\s+)?received"
    rf"(?:\s*,\s*[+-]?{COUNT}\s+(?:duplicates?|errors?|packets?\s+lost)){{0,4}}"
    rf"\s*,\s*{PERCENT}\s+packet loss\b",
    re.IGNORECASE,
)
LOSS_ONLY = re.compile(rf"^\(?{PERCENT}\s*(?:packet loss|loss|hilang)\)?[,.]?$", re.IGNORECASE)


class OmPingResult(TypedDict):
    loss_percent: float
    result: str
    sent: int | None
    received: int | None
    lost: int | None


def _decode(data: bytes) -> str:
    if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        encoding = "utf-16"
    else:
        # PowerShell and some Windows terminal loggers may write UTF-16 without a BOM.
        sample = data[:1024]
        even = sample[::2].count(0)
        odd = sample[1::2].count(0)
        if odd > max(even, len(sample) // 4):
            encoding = "utf-16-le"
        elif even > max(odd, len(sample) // 4):
            encoding = "utf-16-be"
        else:
            encoding = "utf-8-sig"
    try:
        log = data.decode(encoding)
    except UnicodeDecodeError as error:
        if encoding != "utf-8-sig":
            raise ValueError("Encoding log ping UTF-16 tidak valid.") from error
        log = data.decode("cp1252", errors="replace")
    if "\0" in log:
        raise ValueError("Unggah log ping dalam format teks.")
    return log


def _target(label: str) -> tuple[str, str]:
    label = label.strip()
    alias = TARGET_ALIAS.fullmatch(label)
    name, address = alias.groups() if alias else (label, label)
    try:
        canonical = str(IPv4Address(address))
    except ValueError:
        canonical = ""
    return name.casefold(), canonical


def _summary(line: str) -> OmPingResult | None:
    match = WINDOWS_SUMMARY.match(line) or UNIX_SUMMARY.match(line) or LOSS_ONLY.fullmatch(line)
    if not match:
        return None
    fields = match.groupdict()
    percentage = fields["loss"].replace(",", ".")
    loss_percent = float(percentage)
    if loss_percent > 100:
        return None
    if "sent" not in fields:
        return OmPingResult(loss_percent=loss_percent, result=f"({percentage}% loss)",
                            sent=None, received=None, lost=None)

    sent, received = int(fields["sent"]), int(fields["received"])
    lost = sent - received
    if sent == 0 or lost < 0 or ("lost" in fields and int(fields["lost"]) != lost):
        return None
    return OmPingResult(
        loss_percent=loss_percent,
        result=f"Packets: Sent = {sent}, Received = {received}, Lost = {lost} ({percentage}% loss)",
        sent=sent, received=received, lost=lost,
    )


def parse_om_ping_log(data: bytes) -> dict[str, OmPingResult]:
    if not data or len(data) > MAX_UPLOAD:
        raise ValueError("Ukuran log ping harus 1 byte hingga 10 MB.")

    results: dict[str, OmPingResult] = {}
    name = address = ""
    for raw in _decode(data).splitlines():
        line = TERMINAL_ESCAPE.sub("", raw).strip()
        header = WINDOWS_START.match(line) or UNIX_START.match(line)
        if header:
            name, address = _target(header["target"])
            continue

        statistics = WINDOWS_STATS.match(line) or UNIX_STATS.match(line)
        if statistics:
            statistics_name, statistics_address = _target(statistics["target"])
            if statistics_address or statistics_name != name:
                name, address = statistics_name, statistics_address
            continue

        command = PING_COMMAND.match(line)
        if command:
            name, address = _target(command["arguments"].split()[-1].strip("\"'"))
            continue

        if address and (result := _summary(line)) is not None:
            results[address] = result
            name = address = ""
            if len(results) > MAX_LOG_RESULTS:
                raise ValueError("Satu log ping maksimal 10.000 IP tujuan.")

    if not results:
        raise ValueError("Log tidak berisi ringkasan packet loss untuk tujuan IPv4.")
    return results
