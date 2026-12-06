
import asyncio
import logging
import os
import tempfile
from pathlib import Path

from fastapi import FastAPI, Request, HTTPException
from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

from honour_checker import (
    check_accounts,
    check_player_uid,
    parse_account_line,
    MAX_ACCOUNTS,
)

from security import (
    RateLimiter,
    valid_webhook_secret,
    safe_unlink,
)


logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)

log = logging.getLogger("myff-honour-bot")

BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "").strip()
ADMIN_ID = os.getenv("ADMIN_ID", "").strip()

MAX_FILE_BYTES = 256 * 1024
USER_COOLDOWN_SECONDS = int(
    os.getenv("USER_COOLDOWN_SECONDS", "15")
)

if not BOT_TOKEN:
    raise RuntimeError(
        "TELEGRAM_BOT_TOKEN environment variable is required"
    )

if not WEBHOOK_SECRET or len(WEBHOOK_SECRET) < 24:
    raise RuntimeError(
        "Set WEBHOOK_SECRET to a random string of at least 24 characters"
    )


limiter = RateLimiter(USER_COOLDOWN_SECONDS)

telegram_app = Application.builder().token(BOT_TOKEN).build()

api = FastAPI(title="MYFF Honour Bot")


def is_admin(user_id: int) -> bool:
    return bool(ADMIN_ID) and str(user_id) == ADMIN_ID

async def start(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    msg = (
        "👋 Welcome to MYFF Honour Bot!\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        "📌 AVAILABLE COMMANDS\n\n"
        "🔐 Guest Account Check\n"
        "/check UID|PASSWORD\n\n"
        "👤 Player UID Check\n"
        "/player UID\n\n"
        "📂 Bulk Account Check\n"
        "Upload a .txt file containing accounts.\n\n"
        "📝 SUPPORTED TXT FORMATS\n\n"
        "1️⃣ Guest Account:\n"
        "UID|PASSWORD\n\n"
        "2️⃣ Player UID:\n"
        "UID\n\n"
        "Both formats can be mixed in one file.\n\n"
        f"📊 Maximum Bulk Limit: {MAX_ACCOUNTS} accounts/file\n\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "ℹ️ OTHER COMMANDS\n\n"
        "/status - Check bot status\n"
        "/help - Show help message\n\n"
        "🔒 Use only accounts you are authorized to access."
    )

    await update.effective_message.reply_text(msg)
    
async def help_cmd(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    await start(update, context)


async def status_cmd(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    await update.effective_message.reply_text(
        "🟢 Bot service is running."
    )


async def check_cmd(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    user = update.effective_user
    message = update.effective_message

    if not user or not message:
        return

    if message.chat.type != "private":
        await message.reply_text(
            "For account safety, use /check only in a private chat."
        )
        return

    raw = " ".join(context.args).strip()

    parsed = parse_account_line(raw)

    if not parsed:
        await message.reply_text(
            "Format: /check UID|PASSWORD"
        )
        return

    if not limiter.allow(user.id):
        await message.reply_text(
            "Please wait a few seconds before another request."
        )
        return

    # Best-effort removal of the message containing credentials.
    try:
        await message.delete()
    except Exception:
        pass

    status = await message.reply_text(
        "⏳ Checking Guest account…"
    )

    try:
        results = await asyncio.to_thread(
            check_accounts,
            [parsed]
        )

        result_text = results[0]["formatted"]

        await status.edit_text(
            result_text[:4000]
        )

    except Exception:
        log.exception("Single account check failed")

        await status.edit_text(
            "❌ Check failed. Please try again later."
        )


async def player_cmd(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    user = update.effective_user
    message = update.effective_message

    if not user or not message:
        return

    if message.chat.type != "private":
        await message.reply_text(
            "For account safety, use /player only in a private chat."
        )
        return

    if (
        len(context.args) != 1
        or not context.args[0].isdigit()
    ):
        await message.reply_text(
            "Format: /player PLAYER_UID"
        )
        return

    if not limiter.allow(user.id):
        await message.reply_text(
            "Please wait a few seconds before another request."
        )
        return

    player_uid = context.args[0]

    status = await message.reply_text(
        "🔎 Checking Player UID…"
    )

    try:
        result = await asyncio.to_thread(
            check_player_uid,
            player_uid
        )

        await status.edit_text(
            result["formatted"][:4000]
        )

    except Exception:
        log.exception("Player UID check failed")

        await status.edit_text(
            "❌ Check failed. Please try again later."
        )


async def document_handler(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    user = update.effective_user
    message = update.effective_message

    if not user or not message or not message.document:
        return

    doc = message.document

    if (
        not doc.file_name
        or not doc.file_name.lower().endswith(".txt")
    ):
        await message.reply_text(
            "Please upload a .txt file."
        )
        return

    if doc.file_size and doc.file_size > MAX_FILE_BYTES:
        await message.reply_text(
            "File is too large. Maximum size is 256 KB."
        )
        return

    if not limiter.allow(user.id):
        await message.reply_text(
            "Please wait a few seconds before another request."
        )
        return

    progress = await message.reply_text(
        "📥 File received. Processing…"
    )

    temp_path = None

    try:
        tg_file = await context.bot.get_file(
            doc.file_id
        )

        with tempfile.NamedTemporaryFile(
            prefix="myff_",
            suffix=".txt",
            delete=False
        ) as tmp:
            temp_path = Path(tmp.name)

        await tg_file.download_to_drive(
            custom_path=temp_path
        )

        raw_lines = temp_path.read_text(
            encoding="utf-8-sig",
            errors="replace"
        ).splitlines()

        accounts = []

        for line in raw_lines:
            parsed = parse_account_line(line)

            if parsed:
                accounts.append(parsed)

        if not accounts:
            await progress.edit_text(
                "No valid account lines found. "
                "Expected UID|PASSWORD."
            )
            return

        if len(accounts) > MAX_ACCOUNTS:
            await progress.edit_text(
                f"Too many accounts: {len(accounts)} found. "
                f"Limit is {MAX_ACCOUNTS} per file."
            )
            return

        await progress.edit_text(
            f"🔎 Checking {len(accounts)} account(s)…"
        )

        results = await asyncio.to_thread(
            check_accounts,
            accounts
        )

        report = "\n\n".join(
            item["formatted"]
            for item in results
        )

        with tempfile.NamedTemporaryFile(
            prefix="honour_results_",
            suffix=".txt",
            mode="w",
            encoding="utf-8",
            delete=False
        ) as out:
            out.write("MYFF HONOUR CHECKER RESULTS\n")
            out.write("=" * 30 + "\n\n")
            out.write(report)

            report_path = Path(out.name)

        try:
            with report_path.open("rb") as f:
                await message.reply_document(
                    document=f,
                    filename="honour_results.txt",
                    caption=(
                        f"✅ Completed: {len(results)} account(s)."
                    )
                )

            await progress.edit_text(
                "✅ Check completed. Results file sent."
            )

        finally:
            safe_unlink(report_path)

    except Exception:
        log.exception("Bulk check failed")

        await progress.edit_text(
            "❌ Processing failed. "
            "Check the file format and try again."
        )

    finally:
        safe_unlink(temp_path)


# Telegram command registration
telegram_app.add_handler(
    CommandHandler("start", start)
)

telegram_app.add_handler(
    CommandHandler("help", help_cmd)
)

telegram_app.add_handler(
    CommandHandler("status", status_cmd)
)

telegram_app.add_handler(
    CommandHandler("check", check_cmd)
)

telegram_app.add_handler(
    CommandHandler("player", player_cmd)
)

telegram_app.add_handler(
    MessageHandler(
        filters.Document.ALL,
        document_handler
    )
)


# FastAPI startup
@api.on_event("startup")
async def startup():
    await telegram_app.initialize()
    await telegram_app.start()

    external_url = os.getenv(
        "RENDER_EXTERNAL_URL",
        ""
    ).rstrip("/")

    if external_url:
        webhook_url = (
            f"{external_url}/telegram/{WEBHOOK_SECRET}"
        )

        await telegram_app.bot.set_webhook(
            url=webhook_url,
            allowed_updates=Update.ALL_TYPES,
            drop_pending_updates=False,
        )

        log.info("Telegram webhook configured")

        try:
            info = await telegram_app.bot.get_webhook_info()

            log.info(
                "WEBHOOK DIAGNOSTIC: configured=%s pending=%s last_error=%s",
                bool(info.url),
                info.pending_update_count,
                info.last_error_message,
            )

        except Exception:
            log.exception("Webhook diagnostic failed")

    else:
        log.warning(
            "RENDER_EXTERNAL_URL missing; webhook was not configured"
        )


# FastAPI shutdown
@api.on_event("shutdown")
async def shutdown():
    try:
        # Do not delete the Telegram webhook during Render restarts.
        await telegram_app.stop()
        await telegram_app.shutdown()

    except Exception:
        log.exception("Shutdown cleanup failed")


@api.api_route("/", methods=["GET", "HEAD"])
async def root():
    return {
        "service": "MYFF Honour Bot",
        "status": "ok"
    }


@api.api_route(
    "/health",
    methods=["GET", "HEAD"]
)
async def health():
    return {
        "status": "ok",
        "service": "MYFF Honour Bot",
        "version": "1.0.0"
    }


@api.post("/telegram/{secret}")
async def telegram_webhook(
    secret: str,
    request: Request
):
    if not valid_webhook_secret(
        secret,
        WEBHOOK_SECRET
    ):
        raise HTTPException(
            status_code=403,
            detail="Forbidden"
        )

    try:
        payload = await request.json()

        update = Update.de_json(
            payload,
            telegram_app.bot
        )

        log.info(
            "TELEGRAM UPDATE RECEIVED: update_id=%s",
            update.update_id
        )

        await telegram_app.process_update(update)

    except Exception:
        log.exception(
            "Webhook update processing failed"
        )

        raise HTTPException(
            status_code=400,
            detail="Invalid update"
        )

    return {"ok": True}
