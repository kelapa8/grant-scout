import io
import json
import unittest
from unittest.mock import patch
from scout import Github, preliminary, verify
from test_scout import Client, item


class BoundaryTests(unittest.TestCase):
    def test_restriction_is_not_cleared_by_price(self):
        result = verify(Client(), preliminary(item(start_role_denied=True)))
        self.assertIn("restriction", result["reason"])
        self.assertFalse(result["eligible"])

    def test_reject_private_before_getting_issue(self):
        for meta in [{"private": True}, {}, {"private": False, "visibility": "internal"}]:
            with self.subTest(meta=meta):
                with patch("subprocess.check_output", return_value=json.dumps({
                    "match": "connected",
                    "connector": {"gateway_base_url": "https://gateway.example/api"}
                })):
                    gh = Github("connector")
                with patch.object(gh.opener, "open", return_value=io.BytesIO(json.dumps(meta).encode())) as op:
                    row = verify(gh, preliminary(item()))
                    self.assertEqual(op.call_count, 1)
                    self.assertTrue(op.call_args.args[0].full_url.endswith("/repos/org/repo"))
                    self.assertIsNone(row["checked_at"])
                    self.assertEqual(row["labels"], [])

    def test_unexpected_issue_not_displayed(self):
        client = Client()
        for issue in ({"title": "Hidden"}, {"state": "open", "assignees": [], "labels": [],
                                           "html_url": "https://github.com/a/b/issues/42", "title": "Hidden"}):
            with patch.object(client, "get", return_value=issue):
                result = verify(client, preliminary(item()))
                self.assertIsNone(result["checked_at"])
                self.assertNotEqual(result["title"], "Hidden")

    def test_repository_read_scope(self):
        client = Github("public")
        for path in ["/repos/org/repo/actions/secrets", "/repos/org/repo/issues/1/comments",
                     "/repos/org/repo/issues/2?foo=bar", "/repos/./repo/issues/3"]:
            with self.assertRaises(ValueError):
                client.get(path)

    def test_connector_public_read_only(self):
        with patch("subprocess.check_output", return_value=json.dumps({
            "match": "connected", "connector": {"gateway_base_url": "https://gateway.example/api"}
        })):
            gh = Github("connector")
        public = {"visibility":"public", "private":False, "full_name":"org/repo"}
        with patch.object(gh.opener, "open", side_effect=[
                io.BytesIO(json.dumps(public).encode()), io.BytesIO(json.dumps(dict(Client().get(""),number=42,html_url="https://github.com/org/repo/issues/42")).encode())
        ]) as op:
            result = verify(gh, preliminary(item()))
            self.assertIsNotNone(result["checked_at"])
            self.assertEqual(op.call_count, 2)
            for call in op.call_args_list:
                req = call.args[0]
                self.assertTrue(req.full_url.startswith("https://gateway.example/api/repos/org/repo"))
                self.assertEqual(req.get_method(), "GET")
                self.assertFalse(req.has_header("Authorization"))

    def discover(self, base):
        with patch("subprocess.check_output", return_value=json.dumps({
            "match": "connected", "connector": {"gateway_base_url": base}
        })):
            return Github("connector")

    def test_sprites_2_internal_gateway_accepted(self):
        # Documented Sprites 2 form: plain HTTP on the Sprite-only host.
        base = "http://sprite.internal/v1/gateway/github/conn_gh789abc012"
        self.assertEqual(self.discover(base).base, base)

    def test_plain_http_only_for_github_gateway_path(self):
        for base in ("http://sprite.internal", "http://sprite.internal/v1/gateway/slack/conn_1",
                     "http://sprite.internal/v1/gateway/github", "http://sprite.internal:8080/v1/gateway/github/conn_1",
                     "http://sprite.internal.example.com/v1/gateway/github/conn_1",
                     "http://user@sprite.internal/v1/gateway/github/conn_1",
                     "http://sprite.internal/v1/gateway/github/conn_1/../../slack/conn_2",
                     "http://gateway.example/v1/gateway/github/conn_1"):
            with self.subTest(base=base), self.assertRaises(RuntimeError):
                self.discover(base)
