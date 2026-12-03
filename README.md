# notion-bookmarks

A one-file web form that saves the URL you're reading to a Notion database, with the page's title and the time it was saved. It warns you when you've already saved that page.

![demo](docs/demo.gif)

- **Deterministic, no AI.** The page's `<title>` is grabbed with a plain fetch and a regex, so no model ever reads page content.
- **Tiny.** About 130 lines of stdlib Python (`app.py`). No dependencies and no image build. It runs on the official [Chainguard Python](https://images.chainguard.dev/directory/image/python/overview) image, with the code mounted from a ConfigMap.
- **Private.** It's served only on your tailnet through the [Tailscale Kubernetes operator](https://tailscale.com/kb/1236/kubernetes-operator).

## What a save does

1. Checks the input is an `http(s)` URL of at most 2000 characters.
2. Normalizes it: lowercase scheme and host, no `#fragment`, no `utm_*`/`fbclid`/`gclid`, no trailing `/`.
3. Queries the Notion data source for that URL (or the exact URL you typed). If it's found, shows **⚠️ Already bookmarked on <date>** and writes nothing.
4. Fetches the page's `<title>` (5 s timeout, first 256 KB). It falls back to the URL for PDFs, untitled pages or errors. Hosts that resolve to private, loopback, link-local or CGNAT addresses are never fetched (SSRF guard).
5. Creates the row: **Name** = title, **URL** = normalized URL. **Saved** is Notion's built-in *Created time* column.

A `GET` never writes. `/?url=…` only prefills the form, so link previews and prefetchers can't create bookmarks.

## Bookmarklet

Make a browser bookmark with this as its URL. Clicking it opens the form prefilled with the current tab, and **Save** stores it:

```
javascript:location='https://notion-bookmarks.<your-tailnet>.ts.net/?url='+encodeURIComponent(location.href)
```

## iOS share sheet (Shortcut)

A share-sheet Shortcut can save the link in one tap: it POSTs to the form directly and shows the result as a notification. The iPhone must be connected to the tailnet (Tailscale app on). The Shortcuts app moves its menus around between iOS versions, so look for these actions by name:

1. Create a new shortcut called **Bookmark**. Turn on **Show in Share Sheet**, receiving **URLs** and **Safari web pages**. If there's no input, have it ask for a URL or use the clipboard.
2. **Get URLs from Input** (Shortcut Input). This extracts the link when an app shares text.
3. **Get Contents of URL** set to `https://notion-bookmarks.<your-tailnet>.ts.net/`, method **POST**, request body **Form**, with one field: key `url`, value the URLs from step 2.
4. **Get Text from Input** (the result of step 3).
5. **If** the text contains `Saved`, **Show Notification** "Saved to Notion ✓". **Otherwise**, **If** it contains `Already`, **Show Notification** "Already bookmarked". **Otherwise**, **Show Result** (the text, so you see the real error).

Then tap **Share → Bookmark** from Safari or most other apps.

If you'd rather check the URL before saving, replace steps 3–5 with **URL Encode** and **Open URLs** on `https://notion-bookmarks.<your-tailnet>.ts.net/?url=` plus the encoded URL. That opens the prefilled form, like the bookmarklet.

Neither version breaks the rule that a link alone never writes. The Shortcut runs only when you tap it, and it sends the same POST as the Save button.

## Setup

1. **Notion database** with a title column `Name`, a URL column `URL`, and (optionally) a *Created time* column `Saved`. Copy its data source ID from the database menu: *Manage data sources → Copy data source ID*.
2. **Notion integration:** at <https://www.notion.so/my-integrations>, create an internal integration with *Read content* and *Insert content*. Then add it to the database under ••• → *Connections*.
3. **`.env`** (gitignored):
   ```
   NOTION_TOKEN=ntn_…
   NOTION_DATA_SOURCE_ID=…
   ```

## Run locally

```bash
docker run --rm --env-file .env -p 8080:8080 -v "$PWD":/app:ro cgr.dev/chainguard/python -u /app/app.py
```

Then open <http://localhost:8080>.

## Test

The tests run in the same image as production and use a fake Notion and a fake page fetcher:

```bash
docker run --rm -v "$PWD":/w -w /w cgr.dev/chainguard/python -m unittest -v
```

## Deploy (k3s)

Create the Secret once. Its values are read from `.env` and sent over stdin, so nothing is written to disk on the node:

```bash
set -a; . ./.env; set +a
ssh homelab 'kubectl create namespace bookmarks; kubectl create -f -' <<EOF
apiVersion: v1
kind: Secret
metadata: { name: notion, namespace: bookmarks }
stringData: { NOTION_TOKEN: "$NOTION_TOKEN", NOTION_DATA_SOURCE_ID: "$NOTION_DATA_SOURCE_ID" }
EOF
```

Then, after every change:

```bash
./deploy.sh
```

`deploy.sh` copies `app.py` and `k8s/` to the node and runs `kubectl apply -k`. A code change produces a new ConfigMap hash, which rolls the pod automatically. The image is pinned by digest in `k8s/kustomization.yaml`. To update it, run:

```bash
docker buildx imagetools inspect cgr.dev/chainguard/python:latest
```

Then paste the new index digest into the pin.

## Extending: categories or a one-line summary

Saving deliberately stays one fast, deterministic path, and `properties(url, title)` is the only place a row is built. To add categorization or a summary, add a separate **enrich** step that runs *after* the row is created (for example, in a background thread). It reads the page, asks a model, and PATCHes `Tags`/`Summary` on that row. If enrichment is slow, fails or gets prompt-injected, the bookmark is still saved and the save path never changes.
