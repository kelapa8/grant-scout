import tempfile, unittest, base64, json
from pathlib import Path
from unittest.mock import patch
from scout import preliminary, verify, scan, Store, Github

def item(**kw):
    return dict(repo_full="org/repo",number=42,kind="issue",amount_usd=75,title="Fix bug",state="OPEN",sources=["devpool"],paid_before=5,**kw)

class Client:
    mode="connector"
    def get(self,path):
        if "/contents/" in path:
            return {"sha":"fixture","encoding":"base64","content":base64.b64encode(json.dumps({"bounties":[item()]}).encode()).decode()}
        return {"state":"open","title":"Fix bug","labels":[{"name":"Price: 75 USD"}],"author_association":"MEMBER","assignees":[]}

class Tests(unittest.TestCase):
    def test_live_matching_label_not_confirmed(self):
        a=scan(Client())
        self.assertEqual(a["rows"][0]["status"],"review")
        self.assertIn("matching",a["rows"][0]["reason"])
        self.assertEqual(a["confirmed_funding"],0)
    def test_proposal(self):
        x=item();x["title"]="Bounty proposal $75"
        self.assertEqual(preliminary(x)["status"],"proposal")
    def test_busy(self):
        self.assertEqual(preliminary(item(claims=1))["status"],"review")
    def test_bad_repo(self):
        x=item();x["repo_full"]="a/../../b"
        self.assertIsNone(preliminary(x))
    def test_title_only(self):
        x=item();x["sources"]=["title"]
        self.assertEqual(preliminary(x)["status"],"unverified")
    def test_connector_discovery(self):
        with patch("scout.reviewed_connector",return_value="conn_1"),patch("subprocess.check_output",return_value='{"match":"connected","connector":{"gateway_base_url":"http://sprite.internal/v1/gateway/github/conn_1"},"candidates":[{"gateway_base_url":"http://sprite.internal/v1/gateway/github/conn_1"}]}'):
            self.assertEqual(Github("connector").base,"http://sprite.internal/v1/gateway/github/conn_1")
    def test_connector_denied(self):
        with patch("subprocess.check_output",return_value='{"match":"restricted"}'):
            with self.assertRaises(RuntimeError): Github("connector")
    def test_store_failure_preserves_success(self):
        with tempfile.TemporaryDirectory() as d:
            db=Store(Path(d)/"test.db")
            db.save({"mode":"public"}); db.save(error="test")
            self.assertEqual(db.view()["latest"]["mode"],"public")
            self.assertEqual(db.view()["error"],"test")
    def test_no_write_path(self):
        with self.assertRaises(ValueError): Github("public").get("/user")
    def test_invalid_amount(self):
        x=item();x["amount_usd"]=float("nan")
        self.assertIsNone(preliminary(x))

if __name__=="__main__":unittest.main()
