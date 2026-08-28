# wa-bot

Send a link to a WhatsApp number. The bot fetches the page, asks an LLM for a title, topic and two-sentence summary, and files a row in a Notion database. You get a one-line confirmation back.

```
WhatsApp message -> Meta webhook -> bot.py -> LLM -> Notion row -> WhatsApp reply
```

One Python file, standard library only, Python 3.9+.

The summarizer is DeepSeek because it is cheap (a fraction of a cent per link). `summarize()` posts the standard OpenAI chat-completions shape, so any compatible provider (OpenAI, Groq, OpenRouter, a local server) is a change of URL, model name and key in `bot.py`.

## Setup

You will collect 7 values for `.env`. Nothing here costs money.

### 1. Notion

Create a database with these properties. Names and types must match exactly.

| Property | Type | Options |
|---|---|---|
| Name | Title | |
| URL | URL | |
| Topic | Select | `AI/ML`, `Research`, `Coding`, `Productivity`, `Finance`, `Health`, `Science`, `Culture`, `Other` |
| Type | Select | `article`, `podcast`, `video`, `paper`, `other` |
| Status | Select | `Unread`, `Done` |
| Summary | Text | |
| Minutes | Number | estimated reading or listening time |

To change topics or types, edit `TOPICS` / `TYPES` in `bot.py` and the Notion options together.

- `NOTION_DB_ID`: the 32 hex characters in the database URL, between the last `/` and `?v=`.
- `NOTION_TOKEN`: https://www.notion.so/developers/tokens, **New token**, tick **Notion API**. Copy it now; it is shown once. It acts as you, so it already sees the database.

### 2. LLM key

`DEEPSEEK_API_KEY`: https://platform.deepseek.com/api_keys.

### 3. Meta app

A Meta developer app comes with a free WhatsApp test number. That number is the bot. It can message up to 5 pre-approved numbers; yours will be one. No business verification needed. Turn on two-factor authentication on your Facebook account first, or some settings pages are blocked.

1. https://developers.facebook.com/apps/creation/. Use case **Connect with customers through WhatsApp** (or **Other** then type **Business**). Create a business portfolio when asked.
2. Open the page with the test number (**WhatsApp -> API Setup**, or **Use cases -> Customize -> Try it out**; Meta moves it around).
   - `WA_PHONE_ID`: the **Phone number ID** next to the test number. Also note the **WhatsApp Business Account ID** for step 6.
   - **To -> Manage phone number list**: add your number, enter the code sent to your phone.
   - `MY_NUMBER`: your number as digits only, country code first, no plus (`393331234567`, `16175551234`). The bot ignores every other sender, so a typo here means silence.
   - `WA_TOKEN`: **Generate access token**. Expires in 24h; step 7 replaces it.
   - **Send message**, then reply anything to the `hello_world` that arrives. That chat is where you send links.
3. `WA_APP_SECRET`: **App settings -> Basic -> App secret -> Show**.
4. `WA_VERIFY_TOKEN`: any string you invent. You paste it in `.env` and in the webhook form.

### 4. Run

```sh
git clone https://github.com/AlessandroMorosini/wa-bot.git && cd wa-bot
cp .env.example .env      # fill in the 7 values, no spaces around =
set -a; source .env; set +a
python3 bot.py            # listening on :8080
```

In a second terminal, expose the port. Free ngrok accounts get one static domain at https://dashboard.ngrok.com/domains.

```sh
brew install ngrok
ngrok config add-authtoken <from https://dashboard.ngrok.com/get-started/your-authtoken>
ngrok http 8080 --url https://<your-domain>.ngrok-free.app
```

### 5. Webhook

With both terminals running: your app, **WhatsApp -> Configuration** (or **Production setup -> Configure webhooks**).

- Callback URL `https://<your-domain>.ngrok-free.app/`, verify token from `.env`, **Verify and save**. The bot logs `GET ... 200`; a `403` means the token differs.
- **Webhook fields -> Manage**: subscribe to **messages**.

### 6. Subscribe the app to the account

Without this, verification passes but no messages arrive.

```sh
curl -X POST "https://graph.facebook.com/v25.0/<WABA_ID>/subscribed_apps" -H "Authorization: Bearer $WA_TOKEN"
# {"success":true}
```

Send a link from your phone. Within about 10 seconds you get `Saved [Topic / type] Title` and a row in Notion.

### 7. Permanent token

https://business.facebook.com/settings/system-users: **Add** a system user with role **Admin**. **Assign assets**: your app with **Manage app**, your WhatsApp account with **Manage WhatsApp Business accounts**. **Generate token**: your app, expiration **Never**, permissions `whatsapp_business_messaging` and `whatsapp_business_management`. Put it in `.env` as `WA_TOKEN` and restart the bot.

## Replies

- `Saved [Topic / type ~N min] Title`: filed with a summary and an estimated time.
- `Already saved: <url>`: duplicate.
- Plain text gets the link to your database.
- `Saved ... (page blocked, guessed from URL)`: the site refused the fetch; filed from the URL alone.
- `Saved ... (no summary: HTTPError)`: LLM call failed; filed with a title made from the URL. On every link: bad key or no credit.
- `Failed to save (...)`: Notion rejected the write. Bad token, or properties do not match the table above.
- Silence: check `MY_NUMBER`, the **messages** subscription, step 6, and that ngrok is up.

## Keeping it running

Any always-on host works: set the env vars, run `python3 bot.py`, point the Meta callback URL at its HTTPS address, verify again. No ngrok needed.

On a Mac, two launchd user agents in `~/Library/LaunchAgents/` keep the bot and ngrok up across logins and crashes:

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

Same file for ngrok with `ProgramArguments` = `/opt/homebrew/bin/ngrok http 8080 --url https://<your-domain>.ngrok-free.app --log stdout`. Then `mkdir logs` and `launchctl bootstrap gui/$(id -u) <plist>` for each. Restart after editing `.env` with `launchctl kickstart -k gui/$(id -u)/com.example.wa-bot`, stop with `launchctl bootout`.

Keep the folder outside `~/Desktop`, `~/Documents` and `~/Downloads`; launchd jobs cannot read them. The bot is down while the Mac sleeps; Meta retries for days, so links sent meanwhile are filed after it wakes.
