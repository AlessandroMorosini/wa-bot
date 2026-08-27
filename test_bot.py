"""Offline self-check: webhook contract + link handling, with DeepSeek/Notion/WhatsApp stubbed."""
import hashlib
import hmac
import json
import os
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

os.environ.update(DEEPSEEK_API_KEY="d", WA_TOKEN="t", WA_PHONE_ID="p", WA_APP_SECRET="secret", WA_VERIFY_TOKEN="verify",
                  MY_NUMBER="15551234567", NOTION_TOKEN="n", NOTION_DB_ID="0123456789abcdef0123456789abcdef")
import bot  # noqa: E402

calls = {"notion": [], "wa": []}
bot.spawn = lambda fn, *a: fn(*a)  # run handlers inline so asserts see them
bot.send_whatsapp = lambda text: calls["wa"].append(text)
real_fetch_text = bot.fetch_text
bot.fetch_text = lambda url: "some page text"
real_summarize = bot.summarize
bot.summarize = lambda url, text: {"title": "Great Post", "topic": "AI/ML", "type": "article", "summary": "s"}


def fake_notion(method, path, body=None):
    calls["notion"].append((path, body))
    dup = body and body.get("filter", {}).get("url", {}).get("equals") == "https://dup.com/x"
    return {"results": [{}] if dup else []}


bot.notion = fake_notion

srv = ThreadingHTTPServer(("127.0.0.1", 0), bot.Handler)
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{srv.server_port}"


def get(path):
    try:
        with urllib.request.urlopen(base + path) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, ""


def post(payload, sig=True):
    raw = json.dumps(payload).encode()
    h = {"Content-Type": "application/json"}
    if sig:
        h["X-Hub-Signature-256"] = "sha256=" + hmac.new(b"secret", raw, hashlib.sha256).hexdigest()
    try:
        with urllib.request.urlopen(urllib.request.Request(base + "/", data=raw, headers=h)) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code


def msg(text, sender="15551234567"):
    return {"entry": [{"changes": [{"value": {"messages": [{"from": sender, "type": "text", "text": {"body": text}}]}}]}]}


# webhook handshake
assert get("/?hub.mode=subscribe&hub.verify_token=verify&hub.challenge=abc123") == (200, "abc123")
assert get("/?hub.mode=subscribe&hub.verify_token=wrong&hub.challenge=abc123")[0] == 403
# signature
assert post(msg("https://a.com/p"), sig=False) == 403 and calls["notion"] == []
# happy path: dedup query, then page create, then confirmation
assert post(msg("look at this https://a.com/great-post.")) == 200
assert calls["notion"][0][0].endswith("/query") and calls["notion"][1][0] == "/pages"
props = calls["notion"][1][1]["properties"]
assert props["URL"]["url"] == "https://a.com/great-post" and props["Status"]["select"]["name"] == "Unread"
assert calls["wa"][-1].startswith("Saved [AI/ML / article] Great Post")
# duplicate
assert post(msg("https://dup.com/x")) == 200 and calls["wa"][-1] == "Already saved: https://dup.com/x"
# ignored: other sender, status-only payload
n = len(calls["notion"])
assert post(msg("https://b.com", sender="999")) == 200
assert post({"entry": [{"changes": [{"value": {"statuses": [{}]}}]}]}) == 200
assert len(calls["notion"]) == n
# non-url text gets help
assert post(msg("list")) == 200 and calls["wa"][-1] == bot.HELP and bot.NOTION_URL in bot.HELP


# fetch failure still summarizes from the URL alone
def blocked(url):
    raise urllib.error.HTTPError(url, 403, "Forbidden", {}, None)


bot.fetch_text = blocked
assert post(msg("https://openai.com/index/some-post")) == 200
assert calls["wa"][-1] == "Saved [AI/ML / article] Great Post (page blocked, guessed from URL)"
bot.fetch_text = lambda url: "some page text"


# summarize failure still saves the link
def boom(url, text):
    raise TimeoutError


bot.summarize = boom
assert post(msg("https://c.com/my_slow-page")) == 200
assert calls["notion"][-1][1]["properties"]["Name"]["title"][0]["text"]["content"] == "my slow page"
assert "(no summary: TimeoutError)" in calls["wa"][-1]


# notion failure is reported, not swallowed
def notion_down(method, path, body=None):
    raise ConnectionError


bot.notion = notion_down
assert post(msg("https://d.com/x")) == 200
assert calls["wa"][-1].startswith("Failed to save (ConnectionError)") and "https://d.com/x" in calls["wa"][-1]


# html stripping keeps meta content and drops scripts
class FakeResp:
    def __init__(self, b):
        self.b = b

    def read(self, n=None):
        return self.b

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass


# summarize parses the DeepSeek completion and coerces unknown enum values
completion = {"choices": [{"message": {"content": json.dumps({"title": "T", "topic": "Cooking", "type": "podcast", "summary": "s"})}}]}
bot.urllib.request.urlopen = lambda req, timeout=0: FakeResp(json.dumps(completion).encode())
assert real_summarize("https://x", "text") == {"title": "T", "topic": "Other", "type": "podcast", "summary": "s"}

page = '<html><head><title>T</title><meta property="og:description" content="Desc here"></head><body><script>var x=1;</script><p>Hello &amp; bye</p></body></html>'
bot.urllib.request.urlopen = lambda req, timeout=0: FakeResp(page.encode())
t = real_fetch_text("https://x")
assert "Desc here" in t and "Hello & bye" in t and "var x" not in t
print("ok")
