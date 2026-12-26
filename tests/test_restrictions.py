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
