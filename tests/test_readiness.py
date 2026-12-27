import unittest
from scout import scan_health, utc, allowed_repo


class Readiness(unittest.TestCase):
    def test_only_complete_connector_scans_pass(self):
        record = dict(mode="connector", scanned_at=utc(), index_generated=utc(),
                      source_sha="b"*40, rows=[dict(checked_at=utc(), status="review")],
                      selected=1, reads={"index": 1, "metadata": 1, "issue": 1})
        self.assertTrue(scan_health({"latest":record})["ready"])
        for change in ({"mode":"public"}, {"selected":2}, {"source_sha":"invalid"},
                       {"rows":[]}, {"reads":{"index":1}}, {"index_generated":None},
                       {"index_generated":"2000-01-01T00:00:00+00:00"},
                       {"scanned_at":"2000-01-01T00:00:00+00:00"}):
            self.assertFalse(scan_health({"latest":dict(record,**change)})["ready"])
        self.assertFalse(scan_health({"latest":record, "error":"scan failure"})["ready"])

    def test_reject_personal_namespace_and_relative_components(self):
        self.assertFalse(allowed_repo("kelapa8/another-project"))
        self.assertFalse(allowed_repo("any/."))

    def test_private_boundary_never_uses_direct_api(self):
        import json
        from unittest.mock import patch
        from scout import Github
        for target in ["https://api.github.com", "https://github.com", "http://untrusted.example"]:
            with patch("subprocess.check_output",return_value=json.dumps({
                "match":"connected","connector":{"gateway_base_url":target}
            })):
                with self.assertRaises(RuntimeError):
                    Github("connector")

    def test_a_scan_is_due_right_after_a_long_suspension(self):
        # A suspended Sprite resumes inside time.sleep, so only the wall clock shows the lost hours.
        from scout import wait_until_due
        now, naps = [1000.0], []
        def nap(seconds):
            naps.append(seconds)
            now[0] += 86400 if len(naps) == 3 else seconds
        wait_until_due(3600, clock=lambda: now[0], sleep=nap)
        self.assertEqual(len(naps), 3)
        naps.clear()
        now[0] = 0
        def plain(seconds):
            naps.append(seconds)
            now[0] += seconds
        wait_until_due(12, clock=lambda: now[0], sleep=plain)
        self.assertEqual(sum(naps), 12)
