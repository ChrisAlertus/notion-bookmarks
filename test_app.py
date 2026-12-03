import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request

import app


class FakeNotion:
    """In-memory stand-in for app.notion: records calls, stores created pages."""

    def __init__(self):
        self.calls, self.pages = [], []

    def __call__(self, method, path, body=None):
        self.calls.append((method, path, body))
        if path == "/v1/pages":
            page = {"id": f"p{len(self.pages)}", "url": f"https://notion.so/p{len(self.pages)}",
                    "created_time": "2026-12-03T12:00:00.000Z", "properties": body["properties"]}
            self.pages.append(page)
            return page
        raise AssertionError(f"unexpected Notion call {method} {path}")


class AppTest(unittest.TestCase):
    def setUp(self):
        self.notion = FakeNotion()
        self.orig_notion, app.notion = app.notion, self.notion
        self.server = app.make_server(0)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        app.notion = self.orig_notion

    def post(self, url):
        data = urllib.parse.urlencode({"url": url}).encode()
        try:
            with urllib.request.urlopen(self.base + "/", data) as r:
                return r.status, r.read().decode()
        except urllib.error.HTTPError as e:
            with e:
                return e.code, e.read().decode()

    def test_post_creates_page(self):
        status, body = self.post("https://example.com/post")
        self.assertEqual(status, 200)
        self.assertIn("Saved", body)
        self.assertEqual(len(self.notion.pages), 1)
        self.assertEqual(self.notion.pages[0]["properties"]["URL"], {"url": "https://example.com/post"})

    def test_rejects_bad_urls_without_calling_notion(self):
        for bad in ["", "   ", "javascript:alert(1)", "not a url", "ftp://example.com/x",
                    "https://", "https://example.com/" + "a" * 2000]:
            with self.subTest(bad=bad[:40]):
                status, body = self.post(bad)
                self.assertEqual(status, 400)
                self.assertIn("http(s) URL", body)
        self.assertEqual(self.notion.calls, [])

    def test_notion_error_is_shown(self):
        def broken(*args):
            raise RuntimeError("Notion 401: <token> invalid")
        app.notion = broken
        status, body = self.post("https://example.com/post")
        self.assertEqual(status, 502)
        self.assertIn("Notion 401: &lt;token&gt; invalid", body)


if __name__ == "__main__":
    unittest.main()
