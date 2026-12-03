import os
import subprocess
import sys
import threading
import time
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
        if path.startswith("/v1/data_sources/") and path.endswith("/query"):
            wanted = {f["url"]["equals"] for f in body["filter"]["or"]}
            return {"results": [p for p in self.pages if p["properties"]["URL"]["url"] in wanted]}
        raise AssertionError(f"unexpected Notion call {method} {path}")


class AppTest(unittest.TestCase):
    def setUp(self):
        self.notion = FakeNotion()
        self.fetched, self.page = [], ("text/html; charset=utf-8", b"<html><title>Default</title>")
        self.orig = app.notion, app.fetch, app.public
        app.notion, app.fetch, app.public = self.notion, self.fake_fetch, lambda host: True
        self.server = app.make_server(0)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        app.notion, app.fetch, app.public = self.orig

    def fake_fetch(self, url):
        self.fetched.append(url)
        if isinstance(self.page, Exception):
            raise self.page
        return self.page

    def names(self):
        return [p["properties"]["Name"]["title"][0]["text"]["content"] for p in self.notion.pages]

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

    def test_normalize(self):
        for raw in ["https://Example.com/post/", "https://example.com/post#comments",
                    "HTTPS://EXAMPLE.COM/post?utm_source=x&utm_medium=y", "https://example.com/post?fbclid=1&gclid=2"]:
            self.assertEqual(app.normalize(raw), "https://example.com/post", raw)
        self.assertEqual(app.normalize("https://example.com/p?id=7&utm_source=x"), "https://example.com/p?id=7")
        self.assertEqual(app.normalize("https://example.com/"), "https://example.com")

    def test_duplicate_warns_and_does_not_create(self):
        self.post("https://example.com/post")
        status, body = self.post("https://EXAMPLE.com/post/?utm_source=feed#top")
        self.assertEqual(status, 200)
        self.assertIn("Already bookmarked on 2026-12-03", body)
        self.assertIn('href="https://notion.so/p0"', body)
        self.assertEqual(len(self.notion.pages), 1)

    def test_new_url_is_saved_normalized(self):
        self.post("https://example.com/a?utm_source=x")
        self.post("https://example.com/b")
        self.assertEqual([p["properties"]["URL"]["url"] for p in self.notion.pages],
                         ["https://example.com/a", "https://example.com/b"])

    def test_duplicate_of_unnormalized_older_row(self):
        # Rows saved by other tools (e.g. Markd) keep their raw URL; an exact re-save must still match.
        self.notion.pages.append({"id": "old", "url": "https://notion.so/old", "created_time": "2026-04-20T00:00:00.000Z",
                                  "properties": {"URL": {"url": "https://example.com/old/"}}})
        status, body = self.post("https://example.com/old/")
        self.assertIn("Already bookmarked on 2026-04-20", body)
        self.assertEqual(len(self.notion.pages), 1)

    def test_title_is_unescaped_and_tidied(self):
        self.page = ("text/html", b"<head><TITLE data-x=1>\n  A &amp; B \xe2\x80\x94 Blog\n</TITLE><title>2nd</title>")
        self.post("https://example.com/post")
        self.assertEqual(self.names(), ["A & B — Blog"])

    def test_long_title_is_truncated(self):
        self.page = ("text/html", b"<title>" + b"x" * 500 + b"</title>")
        self.post("https://example.com/post")
        self.assertEqual(len(self.names()[0]), 200)

    def test_title_falls_back_to_url(self):
        cases = {"no title": ("text/html", b"<h1>hi</h1>"), "empty title": ("text/html", b"<title> </title>"),
                 "pdf": ("application/pdf", b"%PDF <title>no</title>"),
                 "error": OSError("refused"), "timeout": TimeoutError("timed out")}
        for i, (case, page) in enumerate(cases.items()):
            with self.subTest(case):
                self.page = page
                status, _ = self.post(f"https://example.com/{i}")
                self.assertEqual(status, 200)
                self.assertEqual(self.names()[-1], f"https://example.com/{i}")

    def test_private_hosts_are_never_fetched(self):
        app.public = self.orig[2]
        for url in ["http://10.0.0.1/x", "http://127.0.0.1:11434/api", "http://localhost/x",
                    "http://169.254.169.254/latest", "http://100.64.0.1/", "http://[::1]/"]:
            with self.subTest(url):
                status, body = self.post(url)
                self.assertIn("Saved", body)
        self.assertEqual(self.fetched, [])
        self.assertTrue(app.public("93.184.215.14"))

    def test_duplicate_is_not_fetched(self):
        self.post("https://example.com/post")
        self.post("https://example.com/post#again")
        self.assertEqual(self.fetched, ["https://example.com/post"])

    def test_get_prefills_form_escaped_and_never_writes(self):
        payload = 'https://example.com/?q="><script>alert(1)</script>'
        with urllib.request.urlopen(self.base + "/?" + urllib.parse.urlencode({"url": payload})) as r:
            body = r.read().decode()
        self.assertIn('value="https://example.com/?q=&quot;&gt;&lt;script&gt;alert(1)&lt;/script&gt;"', body)
        self.assertNotIn("<script>", body)
        self.assertEqual(self.notion.calls, [])

    def test_notion_error_is_shown(self):
        def broken(*args):
            raise RuntimeError("Notion 401: <token> invalid")
        app.notion = broken
        status, body = self.post("https://example.com/post")
        self.assertEqual(status, 502)
        self.assertIn("Notion 401: &lt;token&gt; invalid", body)


class ShutdownTest(unittest.TestCase):
    def test_exits_promptly_on_sigterm(self):
        # As PID 1 in a container, Python ignores SIGTERM unless the app handles it.
        proc = subprocess.Popen([sys.executable, app.__file__], env={**os.environ, "PORT": "0"})
        time.sleep(0.5)
        proc.terminate()
        self.assertEqual(proc.wait(timeout=3), 0)


if __name__ == "__main__":
    unittest.main()
