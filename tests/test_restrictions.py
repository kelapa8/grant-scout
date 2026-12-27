from pathlib import Path
import unittest
from unittest.mock import patch
from scout import preliminary, verify
from test_scout import Client, item


class Checks(unittest.TestCase):
    def test_closed_and_assigned(self):
        for update in ({"state":"closed"}, {"assignees":[{}]}, {"locked":True}, {"pull_request":{"url":"sample"}}):
            with patch.object(Client, "get", return_value=dict(Client().get(""), **update)):
                self.assertEqual(verify(Client(), preliminary(item()))["status"], "excluded")

    def test_failed_check_never_presents_index_as_live(self):
        with patch.object(Client, "get", side_effect=TimeoutError()):
            row = verify(Client(), preliminary(item()))
        self.assertIsNone(row["checked_at"])
        self.assertEqual(row["status"], "unverified")

    def test_open_tab_does_not_keep_the_sprite_awake(self):
        # Every request resets the Sprite's idle timer. Poll only until the first result, then stop.
        page = (Path(__file__).resolve().parents[1] / "index.html").read_text()
        self.assertNotIn("setInterval", page)
        self.assertIn("if(!current&&tries++<12)setTimeout(load,5000)", page)
