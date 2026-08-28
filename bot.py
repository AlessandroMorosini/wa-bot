"""WhatsApp -> Notion reading-list bot.

Send a link to the bot's WhatsApp number; it fetches the page, asks DeepSeek for a
title/topic/summary, and files a row in a Notion database. Stdlib only.
"""
import hashlib
import hmac
import html
import json
import os
import re
import threading
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DEEPSEEK_API_KEY = os.environ.get("DEEPSEEK_API_KEY", "")
WA_TOKEN = os.environ.get("WA_TOKEN", "")
WA_PHONE_ID = os.environ.get("WA_PHONE_ID", "")
WA_APP_SECRET = os.environ.get("WA_APP_SECRET", "")
WA_VERIFY_TOKEN = os.environ.get("WA_VERIFY_TOKEN", "")
MY_NUMBER = os.environ.get("MY_NUMBER", "")
NOTION_TOKEN = os.environ.get("NOTION_TOKEN", "")
NOTION_DB_ID = os.environ.get("NOTION_DB_ID", "")
PORT = int(os.environ.get("PORT", "8080"))

NOTION_URL = f"https://www.notion.so/{NOTION_DB_ID.replace('-', '')}"
HELP = f"Send me a link and I'll file it. Your list: {NOTION_URL}"

# Must match the select options in the Notion database exactly.
TOPICS = ["AI/ML", "Research", "Coding", "Productivity", "Finance", "Health", "Science", "Culture", "Other"]
TYPES = ["article", "podcast", "video", "paper", "other"]
PROMPT = (
    "You file links into a personal reading list. Given a URL and the page's extracted text, reply with json only, exactly this shape: "
    '{"title": "the item\'s real title", "topic": one of ' + json.dumps(TOPICS) + ', "type": one of ' + json.dumps(TYPES) + ', '
    '"summary": "two plain sentences: what it is and why it might be worth the time", '
    '"minutes": integer, estimated time to read, listen to or watch the whole thing}. '
    "If the text is thin or looks like a bot wall, infer what you can from the URL."
)
URL_RE = re.compile(r"https?://[^\s<>\"']+")


# ---------- page fetch + summarize ----------

def fetch_text(url):
    """Return meta-tag contents plus visible text of the page, capped at 8k chars."""
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Macintosh) AppleWebKit/537.36 Chrome/120 Safari/537.36"})
    with urllib.request.urlopen(req, timeout=15) as r:
        raw = r.read(300_000).decode("utf-8", errors="ignore")
    metas = re.findall(r'<meta[^>]+content="([^"]*)"', raw, flags=re.I)
    body = re.sub(r"<(script|style|noscript)[^>]*>.*?</\1>", " ", raw, flags=re.S | re.I)
    body = re.sub(r"<[^>]+>", " ", body)
    text = " ".join(metas) + "\n" + body
    text = html.unescape(re.sub(r"\s+", " ", text))
    return f"(the full page has about {len(body.split())} words)\n" + text[:8000]


def summarize(url, text):
    req = urllib.request.Request(
        "https://api.deepseek.com/chat/completions",
        data=json.dumps({
            "model": "deepseek-v4-flash",
            "max_tokens": 1024,
            "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": PROMPT}, {"role": "user", "content": f"URL: {url}\n\nPAGE TEXT:\n{text}"}],
        }).encode(),
        headers={"Authorization": f"Bearer {DEEPSEEK_API_KEY}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        meta = json.loads(json.load(r)["choices"][0]["message"]["content"])  # empty content -> JSONDecodeError -> fallback save
    # JSON mode doesn't enforce enums; unknown values would create new Notion select options.
    return {
        "title": str(meta.get("title") or fallback_meta(url)["title"]),
        "topic": meta.get("topic") if meta.get("topic") in TOPICS else "Other",
        "type": meta.get("type") if meta.get("type") in TYPES else "other",
        "summary": str(meta.get("summary") or ""),
        "minutes": int(m.group()) if (m := re.search(r"\d+", str(meta.get("minutes", "")))) else None,
    }


def fallback_meta(url):
    """Used when fetch or DeepSeek fails: never lose the link."""
    p = urllib.parse.urlparse(url)
    slug = p.path.rstrip("/").rsplit("/", 1)[-1]
    title = re.sub(r"[-_+]+", " ", urllib.parse.unquote(slug)).strip() or p.netloc
    return {"title": title[:200], "topic": "Other", "type": "other", "summary": "", "minutes": None}


# ---------- notion ----------

def notion(method, path, body=None):
    req = urllib.request.Request(
        "https://api.notion.com/v1" + path,
        data=json.dumps(body).encode() if body is not None else None,
        method=method,
        headers={"Authorization": f"Bearer {NOTION_TOKEN}", "Notion-Version": "2022-06-28", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)


def already_saved(url):
    res = notion("POST", f"/databases/{NOTION_DB_ID}/query", {"filter": {"property": "URL", "url": {"equals": url}}, "page_size": 1})
    return bool(res.get("results"))


def save(url, meta):
    notion("POST", "/pages", {
        "parent": {"database_id": NOTION_DB_ID},
        "properties": {
            "Name": {"title": [{"text": {"content": meta["title"][:2000]}}]},
            "URL": {"url": url},
            "Topic": {"select": {"name": meta["topic"]}},
            "Type": {"select": {"name": meta["type"]}},
            "Status": {"select": {"name": "Unread"}},
            "Summary": {"rich_text": [{"text": {"content": meta["summary"][:2000]}}]},
            "Minutes": {"number": meta["minutes"]},
        },
    })


# ---------- whatsapp ----------

def send_whatsapp(text):
    req = urllib.request.Request(
        f"https://graph.facebook.com/v25.0/{WA_PHONE_ID}/messages",
        data=json.dumps({"messaging_product": "whatsapp", "to": MY_NUMBER, "type": "text", "text": {"body": text}}).encode(),
        headers={"Authorization": f"Bearer {WA_TOKEN}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=20) as r:
        r.read()


def handle_link(url):
    try:
        if already_saved(url):
            send_whatsapp(f"Already saved: {url}")
            return
        try:
            text, note = fetch_text(url), ""
        except Exception as e:  # sites that block scrapers: let the model work from the URL alone
            text, note = f"(page could not be fetched: {type(e).__name__})", " (page blocked, guessed from URL)"
        try:
            meta = summarize(url, text)
        except Exception as e:  # save the bare link rather than drop it
            meta, note = fallback_meta(url), f" (no summary: {type(e).__name__})"
        save(url, meta)
        mins = f" ~{meta['minutes']} min" if meta["minutes"] else ""
        send_whatsapp(f"Saved [{meta['topic']} / {meta['type']}{mins}] {meta['title']}{note}")
    except Exception as e:  # Notion down / not connected: say so instead of going silent
        send_whatsapp(f"Failed to save ({type(e).__name__}), link kept in this chat: {url}")


def handle_text(body):
    urls = URL_RE.findall(body)
    if not urls:
        send_whatsapp(HELP)
    for u in urls:
        handle_link(u.rstrip(".,)"))


def spawn(fn, *args):
    threading.Thread(target=fn, args=args, daemon=True).start()


class Handler(BaseHTTPRequestHandler):
    def _reply(self, code, text=""):
        self.send_response(code)
        self.end_headers()
        self.wfile.write(text.encode())

    def do_GET(self):  # Meta webhook verification handshake
        q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        if q.get("hub.mode") == ["subscribe"] and WA_VERIFY_TOKEN and q.get("hub.verify_token") == [WA_VERIFY_TOKEN]:
            self._reply(200, q.get("hub.challenge", [""])[0])
        else:
            self._reply(403)

    def do_POST(self):
        raw = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        expected = "sha256=" + hmac.new(WA_APP_SECRET.encode(), raw, hashlib.sha256).hexdigest()
        if not WA_APP_SECRET or not hmac.compare_digest(expected, self.headers.get("X-Hub-Signature-256", "")):
            self._reply(403)
            return
        self._reply(200)  # ack first; Meta retries anything that isn't a fast 200
        for entry in json.loads(raw or b"{}").get("entry", []):
            for change in entry.get("changes", []):
                for m in change.get("value", {}).get("messages", []):  # status updates have no "messages"
                    if m.get("from") == MY_NUMBER and m.get("type") == "text":
                        spawn(handle_text, m["text"]["body"])


if __name__ == "__main__":
    missing = [k for k in ("DEEPSEEK_API_KEY", "WA_TOKEN", "WA_PHONE_ID", "WA_APP_SECRET", "WA_VERIFY_TOKEN", "MY_NUMBER", "NOTION_TOKEN", "NOTION_DB_ID") if not globals()[k]]
    if missing:
        raise SystemExit(f"missing env vars: {', '.join(missing)}")
    print(f"listening on :{PORT}")
    ThreadingHTTPServer(("", PORT), Handler).serve_forever()
