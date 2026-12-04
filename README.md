# MYFF Honour Bot

A public Telegram bot that checks Free Fire honour score and ban status through the configured JWT and FFInfo APIs.

## Features

- `/start`, `/help`, `/status`
- `/check UID|PASSWORD` in private chat
- Upload a `.txt` file for bulk checking
- Maximum 50 valid accounts per file
- Sends `honour_results.txt`
- Does not write passwords or JWT tokens into the result file or application logs
- FastAPI webhook endpoint and `/health` for Render monitoring

## Input format

One account per line:

```text
UID|PASSWORD
```

The extended format is also accepted:

```text
UID|PASSWORD||IND||||||4
```

Lines beginning with `#` and blank lines are ignored.

## Deploy on Render

1. Create a **private** GitHub repository and upload these project files.
2. In Render choose **New → Web Service**, then select that private repository.
3. Runtime: Python. Build command: `pip install -r requirements.txt`.
4. Start command: `uvicorn bot:api --host 0.0.0.0 --port $PORT`.
5. Health check path: `/health`.
6. Add environment variables:
   - `TELEGRAM_BOT_TOKEN`: your Telegram bot token
   - `WEBHOOK_SECRET`: random secret, minimum 24 characters (Render blueprint can generate it)
   - `ADMIN_ID`: your numeric Telegram user ID (optional; currently reserved for future admin-only commands)
   - `JWT_API_URL`: `https://jwt-api-lovat.vercel.app/token`
   - `FFINFO_API_URL`: `https://ffinfo-puce.vercel.app/info`
7. Deploy. Render sets `RENDER_EXTERNAL_URL`; the app uses it to register the Telegram webhook.

Do not paste bot tokens or account passwords into GitHub, source files, or public chats.

## UptimeRobot

Create an HTTP(s) monitor for:

```text
https://YOUR-RENDER-SERVICE.onrender.com/health
```

It reports availability; it does **not** guarantee that a free Render service stays awake. Render free services may sleep after inactivity. For dependable 24/7 operation, use an always-on paid service or a suitable always-on host. Do not treat monitoring pings as a guaranteed sleep-prevention method.

## Security and privacy notes

- The bot is public. Anyone can submit credentials to the configured APIs, so only use accounts you are authorized to access.
- `/check` attempts to delete the message containing credentials, but Telegram deletion is best-effort. Prefer uploading a private `.txt` file in a private chat.
- Temporary uploaded and result files are deleted after processing. The service does not intentionally persist uploaded account files.
- API providers receive the UID and password/token exchange data required by their endpoints. Review those providers' privacy and security before using real credentials.
- Use HTTPS Telegram chats and never share account files in groups.
- In-memory cooldowns reset when Render restarts. This is basic abuse control, not strong global rate limiting.
- Python source obfuscation cannot make code impossible to reverse engineer. Keep the GitHub repository private and protect deployment secrets.

## Important limitations

- The script expects the JWT endpoint to accept `uid` and `password` query parameters and return `account_id` with a successful `status`.
- It expects the FFInfo endpoint to accept `uid=<account_id>` and return `BasicInformation` and `BanStatus`.
- Third-party API changes, quotas, bans, or downtime can cause checks to fail. Test with one authorized account before bulk use.
- This project has not been live-tested against your deployed API credentials or Telegram bot token.
