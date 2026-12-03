"""notion-bookmarks: a one-file web form that saves URLs to a Notion database."""
import html
import json
import os
import urllib.error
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
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        with e:
            raise RuntimeError(f"Notion {e.code}: {json.load(e).get('message', '')}") from None


def properties(url):
    """The only place a bookmark row is built."""
    return {"Name": {"title": [{"text": {"content": url}}]}, "URL": {"url": url}}


def normalize(url):
    """One spelling per page: lowercase scheme/host, no #fragment, tracking params or trailing slash."""
    p = urllib.parse.urlsplit(url)
    query = [(k, v) for k, v in urllib.parse.parse_qsl(p.query, keep_blank_values=True)
             if not k.startswith("utm_") and k not in ("fbclid", "gclid")]
    return urllib.parse.urlunsplit((p.scheme.lower(), p.netloc.lower(), p.path.rstrip("/"),
                                    urllib.parse.urlencode(query), ""))


def link(page, text):
    return '<a href="{}">{}</a>'.format(html.escape(page["url"]), text)


def save(raw):
    url, ds = normalize(raw), os.environ.get("NOTION_DATA_SOURCE_ID")
    # Match the raw spelling too, for rows saved before normalization or by other tools.
    found = notion("POST", f"/v1/data_sources/{ds}/query", {"page_size": 1, "filter": {"or": [
        {"property": "URL", "url": {"equals": u}} for u in {url, raw}]}})["results"]
    if found:
        return "⚠️ Already bookmarked on {} → {}".format(found[0]["created_time"][:10], link(found[0], "open in Notion"))
    page = notion("POST", "/v1/pages", {
        "parent": {"type": "data_source_id", "data_source_id": ds}, "properties": properties(url)})
    return "Saved ✓ " + link(page, "open in Notion")


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.reply(200, "")

    def do_POST(self):
        form = urllib.parse.parse_qs(self.rfile.read(int(self.headers.get("Content-Length", 0))).decode())
        url = form.get("url", [""])[0].strip()
        parts = urllib.parse.urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.netloc or len(url) > 2000:
            return self.reply(400, "Please enter an http(s) URL (up to 2000 characters).", url)
        try:
            self.reply(200, save(url))
        except Exception as e:
            self.reply(502, "Couldn't save: " + html.escape(str(e)), url)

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
