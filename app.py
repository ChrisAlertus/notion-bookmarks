"""notion-bookmarks: a one-file web form that saves URLs to a Notion database."""
import html
import json
import os
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

NOTION_VERSION = "2026-12-01"
PAGE = """<!doctype html><meta name=viewport content="width=device-width">
<title>Bookmarks</title><body style="font:16px system-ui;max-width:40em;margin:2em auto;padding:0 1em">
<h1>Bookmark</h1><p>{message}</p>
<form method=post><input name=url value="{url}" placeholder="https://…" autofocus
style="width:100%;font:inherit;padding:.4em"><p><button>Save</button></form>"""


def notion(method, path, body=None):
    """The one call to the Notion API. Tests replace this."""
    req = urllib.request.Request(
        "https://api.notion.com" + path, method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Authorization": "Bearer " + os.environ["NOTION_TOKEN"],
                 "Notion-Version": NOTION_VERSION, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.load(r)


def properties(url):
    """The only place a bookmark row is built."""
    return {"Name": {"title": [{"text": {"content": url}}]}, "URL": {"url": url}}


def save(url):
    page = notion("POST", "/v1/pages", {
        "parent": {"type": "data_source_id", "data_source_id": os.environ.get("NOTION_DATA_SOURCE_ID")},
        "properties": properties(url)})
    return 'Saved ✓ <a href="{}">open in Notion</a>'.format(html.escape(page["url"]))


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.reply(200, "")

    def do_POST(self):
        form = urllib.parse.parse_qs(self.rfile.read(int(self.headers.get("Content-Length", 0))).decode())
        url = form.get("url", [""])[0].strip()
        self.reply(200, save(url))

    def reply(self, status, message, url=""):
        body = PAGE.format(message=message, url=html.escape(url)).encode()
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(body)


def make_server(port):
    return ThreadingHTTPServer(("", port), Handler)


if __name__ == "__main__":
    make_server(int(os.environ.get("PORT", 8080))).serve_forever()
