"""No GitHub requests. Run with the development interpreter."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi import HTTPException

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from updates import Updates, Preferences, latest, version


def release(tag="v1.10.0", **extra):
    return dict(tag_name=tag, draft=False, prerelease=False, body="notes") | extra


class UpdateTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.app = self.launch()

    def launch(self):
        return Updates(self.home, "1.9.0")

    @patch("updates.latest")
    def test_skip_and_interval(self, fetch):
        app = self.app
        self.assertFalse(app.check(True)["auto"])
        fetch.assert_not_called()
        app.configure(Preferences(auto=True))
        fetch.return_value = release()
        self.assertTrue(self.launch().check(True)["notify"])
        self.assertFalse(self.launch().check(True)["notify"])
        fetch.assert_called_once()
        app = self.launch()
        app.configure(Preferences(skip="v1.10.0"))
        app.save(attempt="2020-01-01T00:00:00+00:00")
        self.assertFalse(self.launch().check(True)["notify"])
        self.assertTrue(self.launch().check()["notify"])
        fetch.return_value = release("v2.0.0")
        self.launch().save(attempt="")
        app = self.launch()
        self.assertTrue(app.check(True)["notify"])
        app.configure(Preferences(skip=""))
        self.assertEqual(self.launch().status()["skipped"], "")

    @patch("updates.latest")
    def test_versions(self, fetch):
        self.assertGreater(version("v1.10.0"), version("v1.9.0"))
        for tag in ("v1.9.0", "1.8.99"):
            fetch.return_value = release(tag)
            self.assertFalse(self.app.check()["available"])
        for bad in (release(draft=True), release(prerelease=True), release("v3.1.0-beta"),
                    release("v2.1.0/../../other")):
            fetch.return_value = bad
            with self.assertRaises(HTTPException):
                self.app.check()
        self.assertEqual(self.launch().status()["latest"], "1.8.99")

    @patch("updates.http.client.HTTPSConnection")
    def test_network(self, connect):
        conn = connect.return_value
        response = conn.getresponse.return_value
        response.status = 200
        response.read.return_value = b'{"tag_name":"v1.10.0","draft":false,"prerelease":false}'
        self.app.configure(Preferences(auto=True))
        cached = self.app.check()
        connect.assert_called_with("api.github.com", timeout=5)
        self.assertEqual(conn.request.call_args.args, ("GET", "/repos/BigHeadGDev/ProjectPlanner/releases/latest"))
        self.assertNotIn("Authorization", conn.request.call_args.kwargs["headers"])
        for status in (302, 403, 429, 500):
            response.status = status
            with self.assertRaises(HTTPException):
                self.app.check()
        for exc in (TimeoutError(), OSError("offline")):
            conn.request.side_effect = exc
            self.app.save(attempt="")
            with self.assertRaises(HTTPException):
                self.launch().check(True)
            before = conn.request.call_count
            state = self.launch().check(True)
            self.assertFalse(state["notify"])
            self.assertEqual(conn.request.call_count, before)
            self.assertEqual(state["checked"], cached["checked"])
            self.assertEqual(state["latest"], cached["latest"])
        with patch("updates.os.startfile") as start:
            self.app.open_page(True)
            start.assert_called_once_with("https://github.com/BigHeadGDev/ProjectPlanner/releases/tag/v1.10.0")


if __name__ == "__main__":
    unittest.main()
