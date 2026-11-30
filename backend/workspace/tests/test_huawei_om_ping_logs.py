from collections import Counter
import unittest
from unittest.mock import patch

from workspace.huawei_om_ping_logs import parse_om_ping_log


class HuaweiOmPingLogTests(unittest.TestCase):
    def test_reads_windows_transcript_with_overwritten_terminal_lines(self):
        log = b"\r\n".join((
            b"===== Terminal capture started =====",
            b"ping 192.0.2.1",
            b"Pinging 192.0.2.1 with 32 bytes of data:",
            b"Ping statistics for 192.0.2.1: time=8ms TTL=44",
            b"    Packets: Sent = 4, Received = 4, Lost = 0 (0% loss),",
            rb"C:\Users\example>ping 192.0.2.2verage = 10ms",
            b"Pinging 192.0.2.2 with 32 bytes of data:",
            b"\x1b[32mPing statistics for 192.0.2.2:\x1b[0m",
            b"    Packets: Sent = 4, Received = 0, Lost = 4 (100% loss),",
        ))
        rows = parse_om_ping_log(log)
        self.assertEqual(list(rows), ["192.0.2.1", "192.0.2.2"])
        self.assertEqual(Counter(row["loss_percent"] for row in rows.values()), {0.0: 1, 100.0: 1})
        self.assertEqual(rows["192.0.2.2"], {
            "loss_percent": 100.0, "sent": 4, "received": 0, "lost": 4,
            "result": "Packets: Sent = 4, Received = 0, Lost = 4 (100% loss)",
        })

    def test_reads_unix_and_busybox_summaries_with_decimal_separator(self):
        log = b"""PING lab.example (192.0.2.3) 56(84) bytes of data.
--- lab.example ping statistics ---
8 packets transmitted, 7 received, +1 errors, 12,500% packet loss, time 789ms
PING 192.0.2.4 (192.0.2.4): 56 data bytes
--- 192.0.2.4 ping statistics ---
4 packets transmitted, 0 packets received, 100.0% packet loss
"""
        rows = parse_om_ping_log(log)
        self.assertEqual(rows["192.0.2.3"]["loss_percent"], 12.5)
        self.assertEqual(rows["192.0.2.3"]["lost"], 1)
        self.assertIn("(12.500% loss)", rows["192.0.2.3"]["result"])
        self.assertEqual(rows["192.0.2.4"]["loss_percent"], 100)

    def test_skips_incomplete_attempts_and_uses_latest_valid_result(self):
        log = b"""100% packet loss
Pinging first.test [192.0.2.5] with 32 bytes of data:
    100% loss
Pinging 192.0.2.5 with 32 bytes of data:
    (25% loss)
Pinging 192.0.2.5 with 32 bytes of data:
Request timed out.
PING 2001:db8::1 (2001:db8::1) 56 data bytes
4 packets transmitted, 0 packets received, 100.0% packet loss
Pinging 192.0.2.6 with 32 bytes of data:
Ping statistics for 192.0.2.6:
    Packets: Sent = 4, Received = 4, Lost = 4 (100% loss),
Pinging 192.0.2.7 with 32 bytes of data:
Request timed out.
--- other.test ping statistics ---
2 packets transmitted, 0 packets received, 100% packet loss
"""
        self.assertEqual(parse_om_ping_log(log), {"192.0.2.5": {
            "loss_percent": 25, "sent": None, "received": None, "lost": None,
            "result": "(25% loss)",
        }})

    def test_decodes_windows_utf16_and_legacy_transcripts(self):
        log = """Log café
Statistik ping untuk 192.0.2.8:
    Paket: Terkirim = 4, Diterima = 3, Hilang = 1 (25,0% hilang),
"""
        for encoding in ("utf-8-sig", "utf-16", "utf-16-le", "utf-16-be", "cp1252"):
            with self.subTest(encoding=encoding):
                row = parse_om_ping_log(log.encode(encoding))["192.0.2.8"]
                self.assertEqual(row["loss_percent"], 25)
                self.assertEqual(row["sent"], 4)

    def test_rejects_missing_summaries_and_caps_upload_and_unique_targets(self):
        with self.assertRaisesRegex(ValueError, "ringkasan packet loss"):
            parse_om_ping_log(b"ping 192.0.2.9\nRequest timed out.\n")
        with patch("workspace.huawei_om_ping_logs.MAX_UPLOAD", 10):
            with self.assertRaisesRegex(ValueError, "10 MB"):
                parse_om_ping_log(b"a" * 11)
        with patch("workspace.huawei_om_ping_logs.MAX_LOG_RESULTS", 1):
            with self.assertRaisesRegex(ValueError, "10.000 IP"):
                parse_om_ping_log(b"ping 192.0.2.9\n100% loss\nping 192.0.2.10\n0% loss\n")
