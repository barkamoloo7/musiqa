import asyncio
import logging
import os
import uuid
from aiogram import Bot, Dispatcher, F, types
from aiogram.filters import CommandStart, Command
from aiogram.types import (
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    FSInputFile,
)
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiohttp import web
import yt_dlp

# ==================== SOZLAMALAR ====================
BOT_TOKEN = os.getenv("BOT_TOKEN", "SIZNING_BOT_TOKENINGIZ")
PORT = int(os.getenv("PORT", 8080))
DOWNLOAD_DIR = "downloads"
os.makedirs(DOWNLOAD_DIR, exist_ok=True)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

bot = Bot(
    token=BOT_TOKEN,
    default=DefaultBotProperties(parse_mode=ParseMode.HTML)
)
dp = Dispatcher()

# Qidiruv natijalarini vaqtincha saqlash (xotirada)
SEARCH_CACHE = {}

# ==================== YORDAMCHI FUNKSIYALAR ====================
def format_duration(seconds: int | None) -> str:
    if not seconds:
        return "0:00"
    mins, secs = divmod(int(seconds), 60)
    hours, mins = divmod(mins, 60)
    if hours > 0:
        return f"{hours}:{mins:02d}:{secs:02d}"
    return f"{mins}:{secs:02d}"


def search_youtube(query: str, limit: int = 10) -> list[dict]:
    """YouTube'dan qo'shiqlarni tezkor qidirish."""
    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "extract_flat": True,
        "skip_download": True,
        "default_search": f"ytsearch{limit}",
        "extractor_args": {
            "youtube": {
                "player_client": ["android", "web"]
            }
        },
    }
    if os.path.exists("cookies.txt"):
        ydl_opts["cookiefile"] = "cookies.txt"

    results = []
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(f"ytsearch{limit}:{query}", download=False)
        if not info or "entries" not in info:
            return results
        for entry in info["entries"]:
            if not entry:
                continue
            video_id = entry.get("id")
            title = entry.get("title", "Noma'lum qo'shiq")
            duration = entry.get("duration")
            if video_id:
                results.append({
                    "id": video_id,
                    "title": title,
                    "duration": format_duration(duration),
                })
    return results


def download_audio(video_id: str) -> tuple[str, str, str]:
    """Qo'shiqni MP3 formatda yuklab olish."""
    url = f"https://www.youtube.com/watch?v={video_id}"
    unique_id = uuid.uuid4().hex[:8]
    outtmpl = os.path.join(DOWNLOAD_DIR, f"{unique_id}.%(ext)s")

    ydl_opts = {
        "format": "bestaudio/best",
        "outtmpl": outtmpl,
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "extractor_args": {
            "youtube": {
                "player_client": ["android", "web"]
            }
        },
        "postprocessors": [
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": "192",
            }
        ],
    }
    if os.path.exists("cookies.txt"):
        ydl_opts["cookiefile"] = "cookies.txt"

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=True)
        title = info.get("title", "Musiqa")
        uploader = info.get("uploader", "Noma'lum ijrochi")
        mp3_path = os.path.join(DOWNLOAD_DIR, f"{unique_id}.mp3")
        return mp3_path, title, uploader


# ==================== HANDLERLAR ====================
@dp.message(CommandStart())
async def cmd_start(message: types.Message):
    user_name = message.from_user.first_name
    text = (
        f"🎶 <b>Assalomu alaykum, {user_name}!</b>\n\n"
        f"✨ Eng tezkor va zamonaviy musiqa botiga xush kelibsiz!\n"
        f"Menga shunchaki <b>qo'shiq nomi</b> yoki <b>ijrochi ismini</b> yozing — "
        f"men sizga bir zumda topib beraman! 🚀\n\n"
        f"👑 <b>Bot egasi:</b> Muhammadamin\n"
        f"🎧 <i>Musiqa olamidan zavq oling!</i>"
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="🔍 Qidiruvni boshlash", switch_inline_query_current_chat=""),
            InlineKeyboardButton(text="ℹ️ Ma'lumot", callback_data="about_bot"),
        ]
    ])
    await message.answer(text, reply_markup=kb)


@dp.message(Command("help"))
async def cmd_help(message: types.Message):
    text = (
        "📖 <b>Botdan foydalanish bo'yicha qo'llanma:</b>\n\n"
        "1️⃣ Istalgan qo'shiq yoki xonanda nomini yozing.\n"
        "2️⃣ Chiqqan 10 ta natijadan keraklisini tanlang.\n"
        "3️⃣ Bot sizga sifatli <b>MP3</b> formatda yuboradi! 🎵\n\n"
        "👑 <b>Bot egasi:</b> Muhammadamin"
    )
    await message.answer(text)


@dp.callback_query(F.data == "about_bot")
async def cb_about(callback: types.CallbackQuery):
    text = (
        "🌟 <b>Musiqa Bot haqida:</b>\n\n"
        "⚡ Tezkor qidiruv tizimi\n"
        "🎧 Yuqori sifatli MP3 yuklash\n"
        "🔥 24/7 uzluksiz ishlash\n\n"
        "👑 <b>Egasi:</b> Muhammadamin"
    )
    await callback.answer()
    await callback.message.edit_text(
        text,
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🔙 Orqaga", callback_data="back_start")]
        ])
    )


@dp.callback_query(F.data == "back_start")
async def cb_back_start(callback: types.CallbackQuery):
    user_name = callback.from_user.first_name
    text = (
        f"🎶 <b>Assalomu alaykum, {user_name}!</b>\n\n"
        f"✨ Eng tezkor va zamonaviy musiqa botiga xush kelibsiz!\n"
        f"Menga shunchaki <b>qo'shiq nomi</b> yoki <b>ijrochi ismini</b> yozing — "
        f"men sizga bir zumda topib beraman! 🚀\n\n"
        f"👑 <b>Bot egasi:</b> Muhammadamin\n"
        f"🎧 <i>Musiqa olamidan zavq oling!</i>"
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="🔍 Qidiruvni boshlash", switch_inline_query_current_chat=""),
            InlineKeyboardButton(text="ℹ️ Ma'lumot", callback_data="about_bot"),
        ]
    ])
    await callback.answer()
    await callback.message.edit_text(text, reply_markup=kb)


@dp.message(F.text & ~F.text.startswith("/"))
async def handle_search(message: types.Message):
    query = message.text.strip()
    if len(query) < 2:
        await message.answer("⚠️ Iltimos, kamida 2 ta harf kiriting.")
        return

    status_msg = await message.answer(f"🔎 <b>«{query}»</b> bo'yicha qidirilmoqda... ⏳")

    try:
        results = await asyncio.to_thread(search_youtube, query, 10)
    except Exception as e:
        logger.error(f"Qidiruv xatosi: {e}")
        await status_msg.edit_text(
            "😔 Kechirasiz, qidiruvda xatolik yuz berdi. Birozdan so'ng qayta urinib ko'ring."
        )
        return

    if not results:
        await status_msg.edit_text(
            f"❌ <b>«{query}»</b> bo'yicha hech qanday qo'shiq topilmadi.\n"
            f"Boshqa nom bilan urinib ko'ring! 🎶"
        )
        return

    # Natijalarni keshga saqlash
    search_id = uuid.uuid4().hex[:8]
    SEARCH_CACHE[search_id] = results

    lines = [f"🎵 <b>«{query}»</b> bo'yicha topilgan qo'shiqlar:\n"]
    buttons_row1 = []
    buttons_row2 = []

    for idx, item in enumerate(results, start=1):
        short_title = item["title"][:45] + ("..." if len(item["title"]) > 45 else "")
        lines.append(f"<b>{idx}.</b> {short_title}  <code>[{item['duration']}]</code>")
        btn = InlineKeyboardButton(
            text=f"{idx}",
            callback_data=f"dl:{search_id}:{idx-1}"
        )
        if idx <= 5:
            buttons_row1.append(btn)
        else:
            buttons_row2.append(btn)

    lines.append("\n👇 <i>Yuklab olish uchun raqamni tanlang:</i>")
    kb = InlineKeyboardMarkup(inline_keyboard=[
        buttons_row1,
        buttons_row2,
        [InlineKeyboardButton(text="❌ Yopish", callback_data="close_msg")]
    ])

    await status_msg.edit_text("\n".join(lines), reply_markup=kb)


@dp.callback_query(F.data == "close_msg")
async def cb_close(callback: types.CallbackQuery):
    await callback.answer("Yopildi 👌")
    await callback.message.delete()


@dp.callback_query(F.data.startswith("dl:"))
async def cb_download(callback: types.CallbackQuery):
    parts = callback.data.split(":")
    if len(parts) != 3:
        await callback.answer("Xato so'rov!", show_alert=True)
        return

    search_id, idx_str = parts[1], parts[2]
    items = SEARCH_CACHE.get(search_id)
    if not items:
        await callback.answer(
            "⏳ Qidiruv muddati tugagan. Iltimos, qo'shiq nomini qayta yozing!",
            show_alert=True
        )
        return

    idx = int(idx_str)
    selected = items[idx]
    video_id = selected["id"]

    await callback.answer("⏳ Yuklanmoqda...")
    wait_msg = await callback.message.answer(
        f"⬇️ <b>«{selected['title'][:45]}»</b> yuklanmoqda... Biroz kuting! 🎧"
    )

    mp3_path = None
    try:
        mp3_path, title, uploader = await asyncio.to_thread(download_audio, video_id)

        audio_file = FSInputFile(mp3_path, filename=f"{title[:50]}.mp3")
        caption = (
            f"🎵 <b>{title}</b>\n"
            f"🎤 <i>{uploader}</i>\n\n"
            f"✨ <b>Bot egasi:</b> Muhammadamin\n"
            f"🤖 @{(await bot.get_me()).username}"
        )
        await callback.message.answer_audio(
            audio=audio_file,
            title=title,
            performer=uploader,
            caption=caption
        )
        await wait_msg.delete()
    except Exception as e:
        logger.error(f"Yuklash xatosi: {e}")
        await wait_msg.edit_text(
            "😔 Ushbu qo'shiqni yuklab bo'lmadi. Boshqa variantni tanlab ko'ring."
        )
    finally:
        if mp3_path and os.path.exists(mp3_path):
            try:
                os.remove(mp3_path)
            except OSError:
                pass


# ==================== RENDER.COM WEB SERVER ====================
async def health_check(request):
    return web.Response(text="Bot is running 24/7! Owner: Muhammadamin")


async def start_web_server():
    app = web.Application()
    app.router.add_get("/", health_check)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", PORT)
    await site.start()
    logger.info(f"Web server {PORT} portda ishga tushdi.")


async def main():
    await start_web_server()
    await bot.delete_webhook(drop_pending_updates=True)
    logger.info("Bot polling rejimida ishga tushdi...")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
