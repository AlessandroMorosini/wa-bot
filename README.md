# wa-bot

Send a link to a WhatsApp number. The bot fetches the page, asks an LLM for a title, topic and two-sentence summary, and files a row in a Notion database. You get a one-line confirmation back.

```
WhatsApp message -> Meta webhook -> bot.py -> LLM -> Notion row -> WhatsApp reply
```

One Python file, standard library only, no dependencies. Python 3.9 or newer.

The summarizer is DeepSeek because it is cheap: one call per link, a fraction of a cent. `summarize()` posts the standard OpenAI chat-completions shape, so any provider with a compatible endpoint (OpenAI, Groq, OpenRouter, a local server) is a three-line change in `bot.py`: the URL, the model name, and the key. The Anthropic API has a different request shape and needs a slightly bigger edit.

## What you need

- A Facebook account (for the Meta developer app and the free WhatsApp test number).
- A Notion workspace.
- A DeepSeek API key, or another LLM key.
- A machine that can run the bot with a public HTTPS URL. ngrok on a laptop is enough to start.

The whole setup takes about 45 minutes and costs nothing. You will collect 7 values and paste them into `.env`.

## Setup

### 1. Notion

Create a database with these properties. Names and types must match exactly; `bot.py` writes to them by name.

| Property | Type | Options |
|---|---|---|
| Name | Title | |
| URL | URL | |
| Topic | Select | `AI/ML`, `Research`, `Coding`, `Productivity`, `Finance`, `Health`, `Science`, `Culture`, `Other` |
| Type | Select | `article`, `podcast`, `video`, `paper`, `other` |
| Status | Select | `Unread`, `Read` |
| Summary | Text | |

To change the topics or types, edit the `TOPICS` and `TYPES` lists at the top of `bot.py` and the select options in Notion together. The model is asked to pick from those lists; anything outside them is filed as `Other`.

Then:

1. Copy the database id from its URL. It is the 32 hex characters after the last `/` and before `?v=`. This is `NOTION_DB_ID`.
2. Open https://www.notion.so/developers/tokens, click **New token**, tick **Notion API**, create it. Copy the token now; Notion never shows it again. This is `NOTION_TOKEN`. The token acts as you, so it already has access to the database.

### 2. LLM key

https://platform.deepseek.com/api_keys, create a key. This is `DEEPSEEK_API_KEY`.

### 3. Meta app and WhatsApp test number

On Meta's side you create a developer app. The app comes with a free test phone number; that number is the bot. It can talk to at most 5 pre-approved numbers, and yours will be the one. No business verification, no phone number of your own.

If your Facebook account has no two-factor authentication, turn it on first. Meta blocks some settings pages without it. A brand-new Facebook account cannot create a business portfolio for about an hour.

**Create the app**

1. https://developers.facebook.com/apps/creation/. App name anything, contact email yours, **Next**.
2. Use case: **Connect with customers through WhatsApp**. If it is not offered, pick **Other**, then app type **Business**.
3. Business: **Create a business portfolio**, any name. If you already own one, select it.
4. Finish the wizard and open the dashboard. Meta changes this layout often. The WhatsApp screens live either under a **WhatsApp** entry in the left sidebar or under **Use cases -> Customize**. Both lead to the same two pages: one with the test number and a token, one with the webhook configuration.

**Test number, your number, temporary token**

On the page with the test number (called **API Setup**, or **Step 1: Try it out**):

1. **From** shows `Test number: +1 555 ...`. Next to it is **Phone number ID**, about 15 digits. Copy it. This is `WA_PHONE_ID`. Also note the **WhatsApp Business Account ID**; you need it once, in step 6.
2. **To**: open **Manage phone number list**, add your WhatsApp number, type the 6-digit code that arrives on your phone.
3. Write your number down the way the bot needs it: digits only, country code first, no plus, no spaces. Italy: `393331234567`. US: `16175551234`. This is `MY_NUMBER`. A typo here is the most common reason the bot stays silent, because it ignores every other sender.
4. **Generate access token**, allow everything it asks, copy the token. This is `WA_TOKEN` for now. It expires in 24 hours; step 7 replaces it.
5. **Send message**. A `hello_world` template arrives on your phone from the test number. Reply anything to it. That chat is where you will send links.

**App secret and verify token**

1. Left sidebar **App settings -> Basic -> App secret -> Show**. This is `WA_APP_SECRET`. The bot uses it to check that webhook calls come from Meta.
2. Invent a random string, e.g. `mango-tiger-4471`. This is `WA_VERIFY_TOKEN`. You paste it in `.env` and once more in Meta's webhook form; Meta uses it to prove the URL is yours.

### 4. Run the bot

```sh
git clone https://github.com/AlessandroMorosini/wa-bot.git
cd wa-bot
cp .env.example .env
# paste the 7 values into .env; no spaces around the =
set -a; source .env; set +a
python3 bot.py        # prints "listening on :8080"
```

`missing env vars: X` means that value is empty in `.env`.

In a second terminal, expose port 8080 with ngrok:

```sh
brew install ngrok    # or https://ngrok.com/download
ngrok config add-authtoken <token from https://dashboard.ngrok.com/get-started/your-authtoken>
ngrok http 8080 --url https://<your-domain>.ngrok-free.app
```

Free ngrok accounts get one static domain at https://dashboard.ngrok.com/domains. Use it, so the URL survives restarts.

### 5. Point Meta at the bot

Both terminals must be running; Meta calls the URL the moment you click Verify.

1. Your app, **WhatsApp -> Configuration** (or **Step 2: Production setup -> Configure webhooks**).
2. **Callback URL**: `https://<your-domain>.ngrok-free.app/`. **Verify token**: the string from `.env`. **Verify and save**.
   The bot terminal shows `GET /?hub.mode=subscribe... 200`. A `403` means the verify token differs. No line at all means ngrok or the bot is not running.
3. **Webhook fields -> Manage**: subscribe to **messages**.

### 6. Subscribe the app to the WhatsApp account

Verification alone does not deliver messages. Run this once, with the temporary token from step 3 and the WhatsApp Business Account ID:

```sh
curl -X POST "https://graph.facebook.com/v25.0/<WABA_ID>/subscribed_apps" \
  -H "Authorization: Bearer $WA_TOKEN"
# -> {"success":true}
```

Now send a link from your phone. Within about 10 seconds you get `Saved [Topic / type] Title` back and a row appears in Notion.

### 7. Permanent token

The temporary token dies after 24 hours. Replace it with a system user token that never expires.

1. https://business.facebook.com/settings/system-users. **Add**, name it, role **Admin**.
2. **Assign assets**: under **Apps** tick your app with **Manage app**; under **WhatsApp accounts** tick your account with **Manage WhatsApp Business accounts**.
3. **Generate token**: your app, expiration **Never**, permissions `whatsapp_business_messaging` and `whatsapp_business_management`. Copy it; it is shown once.
4. Put it in `.env` as `WA_TOKEN`, restart the bot.

## Using it

- Send a link: filed, with a summary in the Summary column. Several links in one message all get filed.
- Send the same link again: `Already saved`.
- Send plain text: the bot replies with the link to your Notion database.

Replies that mean something went wrong:

- `Saved ... (page blocked, guessed from URL)`: the site refused the fetch (common for sites with bot walls). The model filed it from the URL alone.
- `Saved ... (no summary: HTTPError)`: the LLM call failed; the link is filed with a title made from the URL. On every link, this usually means the API key is wrong or out of credit.
- `Failed to save (HTTPError), link kept in this chat`: Notion rejected the write. Usually a wrong token, or the database properties do not match the table above.
- Silence: the message never reached the bot. Check `MY_NUMBER`, the **messages** subscription, step 6, and that ngrok is up.

## Keeping it running

The bot only works while the process and the tunnel are up. Two options.

**A small always-on host** (any VPS, Fly.io, Railway). Copy the folder, set the env vars, run `python3 bot.py`, point the Meta callback URL at the host's HTTPS address and verify again. No ngrok needed.

**Your Mac, via launchd.** Two user agents in `~/Library/LaunchAgents/` start the bot and ngrok at login and restart them if they crash. The bot one:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.example.wa-bot</string>
  <key>ProgramArguments</key><array>
    <string>/bin/zsh</string><string>-c</string>
    <string>cd /Users/you/wa-bot &amp;&amp; set -a &amp;&amp; source .env &amp;&amp; set +a &amp;&amp; exec /usr/bin/python3 bot.py</string>
  </array>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>StandardOutPath</key><string>/Users/you/wa-bot/logs/bot.log</string>
  <key>StandardErrorPath</key><string>/Users/you/wa-bot/logs/bot.log</string>
</dict></plist>
```

The ngrok one is the same with `ProgramArguments` set to `/opt/homebrew/bin/ngrok http 8080 --url https://<your-domain>.ngrok-free.app --log stdout`. Then:

```sh
mkdir -p logs
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.example.wa-bot.plist
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.example.wa-bot-ngrok.plist

launchctl list | grep wa-bot                          # running? both lines show a PID
tail -f logs/bot.log                                  # what is it doing
launchctl kickstart -k gui/$(id -u)/com.example.wa-bot   # restart after editing .env
launchctl bootout gui/$(id -u)/com.example.wa-bot     # stop
```

Two macOS details. launchd jobs cannot read files under `~/Desktop`, `~/Documents` or `~/Downloads`, so keep the folder somewhere like `~/wa-bot`. And the bot is down while the Mac sleeps; Meta retries delivery with growing gaps for days, so links sent meanwhile are filed after it wakes, up to an hour later.

## Tests

```sh
python3 test_bot.py   # prints "ok"
```

Runs offline. It starts the server on a random port and stubs the LLM, Notion and WhatsApp calls. It covers the verify handshake, signature checking, filing, duplicates, ignored senders, the help reply, and every failure path.
