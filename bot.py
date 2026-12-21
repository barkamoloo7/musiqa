
import asyncio
import logging
import os
import re
import tempfile
from pathlib import Path
from urllib.parse import urlparse
from html import escape

import yt_dlp
from aiogram import Bot, Dispatcher, F, types
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    FSInputFile,
)
from aiohttp import web


# ==================== SOZLAMALAR ====================

BOT_TOKEN = os.getenv("BOT_TOKEN")
PORT = int(os.getenv("PORT", "8080"))
OWNER_NAME = os.getenv("OWNER_NAME", "Bot admin")
COOKIE_FILE = os.getenv("COOKIE_FILE", "")

MAX_UPLOAD_BYTES = 49 * 1024 * 1024

if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN environment variable is required.")


# ==================== LOGGING ====================

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)

logger = logging.getLogger("musiqa_bot")


# ==================== BOT ====================

bot = Bot(
    token=BOT_TOKEN,
    default=DefaultBotProperties(
        parse_mode=ParseMode.HTML
    ),
)

dp = Dispatcher()

SEARCH_CACHE = {}


# ==================== PLATFORMS ====================

SUPPORTED_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "youtu.be",
    "music.youtube.com",
    "youtube-nocookie.com",
    "tiktok.com",
    "www.tiktok.com",
    "vm.tiktok.com",
    "vt.tiktok.com",
    "instagram.com",
    "www.instagram.com",
    "m.instagram.com",
}


# ==================== YORDAMCHI FUNKSIYALAR ====================

def safe_html(value: str) -> str:
    return escape(str(value))


def format_duration(seconds):

    if not seconds:
        return "?:??"

    seconds = int(seconds)

    minutes, secs = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)

    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"

    return f"{minutes}:{secs:02d}"


def is_supported_url(value: str) -> bool:

    try:
        parsed = urlparse(value.strip())
        host = (parsed.hostname or "").lower()

        return (
            parsed.scheme in {"http", "https"}
            and (
                host in SUPPORTED_HOSTS
                or any(
                    host.endswith("." + domain)
                    for domain in (
                        "youtube.com",
                        "tiktok.com",
                        "instagram.com",
                    )
                )
            )
        )

    except Exception:
        return False


# ==================== YT-DLP SOZLAMALARI ====================

def ydl_options(*, flat=False, output_template=None):

    opts = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "ignoreerrors": False,
        "retries": 2,
        "fragment_retries": 2,
        "socket_timeout": 20,
    }

    if flat:

        opts.update({
            "extract_flat": True,
            "skip_download": True,
            "default_search": "ytsearch10",
        })

    if output_template:

        opts["outtmpl"] = output_template

        opts["format"] = "bestaudio/best"

        opts["postprocessors"] = [
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": "192",
            }
        ]

    if COOKIE_FILE and Path(COOKIE_FILE).is_file():
        opts["cookiefile"] = COOKIE_FILE

    return opts


# ==================== YOUTUBE QIDIRUV ====================

def search_youtube(query: str, limit: int = 10):

    results = []

    opts = ydl_options(flat=True)

    opts["default_search"] = f"ytsearch{limit}"

    with yt_dlp.YoutubeDL(opts) as ydl:

        info = ydl.extract_info(
            f"ytsearch{limit}:{query}",
            download=False,
        )

    for entry in (info or {}).get("entries", []):

        if not entry:
            continue

        video_id = entry.get("id")

        if not video_id:
            continue

        results.append({
            "url": entry.get("url") or (
                f"https://www.youtube.com/watch?v={video_id}"
            ),
            "title": entry.get("title") or "Noma'lum qo'shiq",
            "duration": format_duration(entry.get("duration")),
        })

    return results


# ==================== AUDIO YUKLASH ====================

def download_audio(source: str, directory: str):

    output_template = str(
        Path(directory) / "%(title).100B-%(id)s.%(ext)s"
    )

    opts = ydl_options(
        output_template=output_template
    )

    with yt_dlp.YoutubeDL(opts) as ydl:

        info = ydl.extract_info(
            source,
            download=True,
        )

        prepared = ydl.prepare_filename(info)

        mp3_path = str(
            Path(prepared).with_suffix(".mp3")
        )

        if not Path(mp3_path).is_file():

            candidates = list(
                Path(directory).glob("*.mp3")
            )

            if candidates:
                mp3_path = str(candidates[0])

        if not Path(mp3_path).is_file():

            raise RuntimeError(
                "MP3 fayl yaratilmadi. FFmpeg o'rnatilganini tekshiring."
            )

        title = info.get("title") or "audio"

        return mp3_path, title


# ==================== TUGMALAR ====================

def start_keyboard():

    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🔍 Qo'shiq qidirish",
                    switch_inline_query_current_chat="",
                ),
                InlineKeyboardButton(
                    text="ℹ️ Ma'lumot",
                    callback_data="about",
                ),
            ],
            [
                InlineKeyboardButton(
                    text="📖 Qo'llanma",
                    callback_data="help",
                )
            ],
        ]
    )


# ==================== START MATNI ====================

def start_text(name: str):

    return (
        f"🎶 <b>Assalomu alaykum, {safe_html(name)}!</b>\n\n"

        "🔥 <b>Musiqa botiga xush kelibsiz!</b>\n\n"

        "Menga qo'shiq nomi yoki ijrochi ismini yuboring.\n\n"

        "Yoki quyidagi platformalardan havola yuboring:\n"

        "▶️ YouTube\n"
        "🎵 TikTok\n"
        "📸 Instagram\n\n"

        "🎧 Audio MP3 192 kbps formatida yuboriladi "
        "(manba va FFmpeg imkon bersa).\n\n"

        "━━━━━━━━━━━━━━━━━━\n"

        f"👑 <b>Bot egasi:</b> {safe_html(OWNER_NAME)}"
    )


# ==================== START HANDLER ====================

@dp.message(CommandStart())
async def cmd_start(message: types.Message):

    name = (
        message.from_user.first_name
        if message.from_user
        else "Do'stim"
    )

    await message.answer(
        start_text(name),
        reply_markup=start_keyboard(),
    )


# ==================== HELP ====================

@dp.message(Command("help"))
async def cmd_help(message: types.Message):

    await message.answer(
        "📖 <b>Qo'llanma</b>\n\n"

        "1. Qo'shiq nomi yoki ijrochini yozing.\n"
        "2. Natijalardan kerakli raqamni tanlang.\n"
        "3. Yoki YouTube, TikTok yoki Instagram "
        "havolasini yuboring.\n\n"

        "Faqat o'zingiz yuklashga haqli bo'lgan "
        "yoki ruxsat berilgan kontentdan foydalaning."
    )


# ==================== ABOUT ====================

@dp.callback_query(F.data == "about")
async def cb_about(callback: types.CallbackQuery):

    await callback.answer()

    await callback.message.edit_text(
        "ℹ️ <b>Musiqa bot</b>\n\n"

        "🔎 Qidiruv: YouTube (yt-dlp)\n"
        "▶️ YouTube havolalari\n"
        "🎵 TikTok havolalari\n"
        "📸 Instagram havolalari\n"
        "🎧 Audio: MP3 192 kbps (FFmpeg orqali)\n\n"

        "Cookie ishlatilsa, u GitHub'ga yuklanmasligi kerak.",

        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text="🔙 Orqaga",
                        callback_data="back",
                    )
                ]
            ]
        ),
    )


# ==================== HELP CALLBACK ====================

@dp.callback_query(F.data == "help")
async def cb_help(callback: types.CallbackQuery):

    await callback.answer()

    await callback.message.edit_text(
        "📖 Qo'shiq nomini yuboring yoki "
        "qo'llab-quvvatlanadigan platforma "
        "havolasini jo'nating.",

        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text="🔙 Orqaga",
                        callback_data="back",
                    )
                ]
            ]
        ),
    )


# ==================== BACK ====================

@dp.callback_query(F.data == "back")
async def cb_back(callback: types.CallbackQuery):

    await callback.answer()

    name = (
        callback.from_user.first_name
        if callback.from_user
        else "Do'stim"
    )

    await callback.message.edit_text(
        start_text(name),
        reply_markup=start_keyboard(),
    )


# ==================== CLOSE ====================

@dp.callback_query(F.data == "close")
async def cb_close(callback: types.CallbackQuery):

    await callback.answer("Yopildi")

    await callback.message.delete()


# ==================== SEARCH ====================

async def run_search(query: str):

    return await asyncio.to_thread(
        search_youtube,
        query,
        10,
    )


@dp.message(F.text & ~F.text.startswith("/"))
async def handle_text(message: types.Message):

    query = (message.text or "").strip()

    if not query:
        return

    greetings = {
        "salom",
        "assalomu alaykum",
        "assalom",
        "hi",
        "hello",
        "privet",
    }

    if query.lower() in greetings:

        await message.answer(
            "Va alaykum assalom! "
            "Qo'shiq nomi yoki havola yuboring 🎵"
        )

        return

    # Havola bo'lsa yuklashga yuboramiz
    if is_supported_url(query):

        await process_download(
            message,
            query,
        )

        return

    # Boshqa havolalar
    if re.match(r"^https?://", query, flags=re.I):

        await message.answer(
            "Bu havola hozircha qo'llab-quvvatlanmaydi. "
            "YouTube, TikTok yoki Instagram havolasini yuboring."
        )

        return

    if len(query) < 2:

        await message.answer(
            "Kamida 2 ta harf kiriting."
        )

        return

    status = await message.answer(
        f"🔎 <b>{safe_html(query)}</b> qidirilmoqda..."
    )

    try:

        results = await run_search(query)

    except Exception:

        logger.exception("YouTube search failed")

        await status.edit_text(
            "Qidiruvda xatolik yuz berdi. "
            "Keyinroq qayta urinib ko'ring."
        )

        return

    if not results:

        await status.edit_text(
            "Hech narsa topilmadi. "
            "Boshqa nom bilan urinib ko'ring."
        )

        return

    import secrets

    search_id = secrets.token_hex(4)

    SEARCH_CACHE[search_id] = results

    lines = [
        f"🎧 <b>{safe_html(query)}</b> bo'yicha natijalar:\n"
    ]

    buttons = []

    for index, item in enumerate(results):

        lines.append(
            f"<b>{index + 1}.</b> "
            f"{safe_html(item['title'][:75])} "
            f"<code>[{safe_html(item['duration'])}]</code>"
        )

        buttons.append(
            InlineKeyboardButton(
                text=str(index + 1),
                callback_data=f"dl:{search_id}:{index}",
            )
        )

    rows = [
        buttons[i:i + 5]
        for i in range(0, len(buttons), 5)
    ]

    rows.append([
        InlineKeyboardButton(
            text="❌ Yopish",
            callback_data="close",
        )
    ])

    await status.edit_text(
        "\n".join(lines)
        + "\n\nYuklash uchun raqamni tanlang:",

        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=rows
        ),
    )


# ==================== AUDIO YUKLASH HANDLER ====================

async def process_download(
    message: types.Message,
    source: str,
):

    status = await message.answer(
        "⬇️ Audio yuklanmoqda, biroz kuting..."
    )

    try:

        with tempfile.TemporaryDirectory(
            prefix="musiqa_"
        ) as temp_dir:

            mp3_path, title = await asyncio.to_thread(
                download_audio,
                source,
                temp_dir,
            )

            file_size = Path(mp3_path).stat().st_size

            if file_size > MAX_UPLOAD_BYTES:

                raise RuntimeError(
                    "Fayl Telegram bot yuklash limitidan katta."
                )

            audio = FSInputFile(
                mp3_path,
                filename="audio.mp3",
            )

            await message.answer_audio(
                audio=audio,
                title=title[:64],
                performer="Musiqa bot",
                caption=(
                    f"🎵 <b>{safe_html(title[:900])}</b>"
                ),
            )

        await status.delete()

    except Exception as exc:

        logger.exception("Audio download failed")

        short_error = safe_html(str(exc)[:350])

        await status.edit_text(
            "😔 Yuklab bo'lmadi.\n"

            f"<code>{short_error}</code>\n\n"

            "Agar xato davom etsa, Render loglarini tekshiring."
        )


# ==================== SEARCH NATIJASINI YUKLASH ====================

@dp.callback_query(F.data.startswith("dl:"))
async def cb_download(callback: types.CallbackQuery):

    parts = callback.data.split(":")

    if len(parts) != 3:

        await callback.answer(
            "Noto'g'ri so'rov",
            show_alert=True,
        )

        return

    items = SEARCH_CACHE.get(parts[1])

    if not items:

        await callback.answer(
            "Qidiruv eskirgan. Qo'shiqni qayta qidiring.",
            show_alert=True,
        )

        return

    try:

        index = int(parts[2])

        selected = items[index]

    except (ValueError, IndexError):

        await callback.answer(
            "Natija topilmadi",
            show_alert=True,
        )

        return

    await callback.answer("Yuklanmoqda...")

    await process_download(
        callback.message,
        selected["url"],
    )


# ==================== RENDER WEB SERVER ====================

async def health_check(request):

    return web.Response(
        text="Musiqa bot is running."
    )


async def start_web_server():

    app = web.Application()

    app.router.add_get(
        "/",
        health_check,
    )

    runner = web.AppRunner(app)

    await runner.setup()

    site = web.TCPSite(
        runner,
        "0.0.0.0",
        PORT,
    )

    await site.start()

    logger.info(
        "Health server started on port %s",
        PORT,
    )


# ==================== MAIN ====================

async def main():

    if COOKIE_FILE and Path(COOKIE_FILE).is_file():

        logger.info(
            "Optional cookie file found."
        )

    else:

        logger.info(
            "No cookie file configured; continuing without cookies."
        )

    await start_web_server()

    await bot.delete_webhook(
        drop_pending_updates=True
    )

    logger.info(
        "Bot polling started."
    )

    try:

        await dp.start_polling(bot)

    finally:

        await bot.session.close()


if __name__ == "__main__":

    asyncio.run(main())
