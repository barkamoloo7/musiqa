import asyncio
import logging
import os
import re
import uuid
import urllib.parse
import aiohttp
from bs4 import BeautifulSoup
from aiogram import Bot, Dispatcher, F, types
from aiogram.filters import CommandStart, Command
from aiogram.types import (
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    FSInputFile,
    BufferedInputFile,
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

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    )
}

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

bot = Bot(
    token=BOT_TOKEN,
    default=DefaultBotProperties(parse_mode=ParseMode.HTML)
)
dp = Dispatcher()

# Qidiruv natijalarini vaqtincha saqlash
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


# ---------- 1. SOUNDCLOUD (Asosiy, bloklamaydigan manba) ----------
def search_soundcloud(query: str, limit: int = 10) -> list[dict]:
    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "extract_flat": True,
        "skip_download": True,
    }
    results = []
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(f"scsearch{limit}:{query}", download=False)
            if not info or "entries" not in info:
                return results
            for entry in info["entries"]:
                if not entry:
                    continue
                track_url = entry.get("url") or entry.get("webpage_url")
                title = entry.get("title", "Noma'lum qo'shiq")
                duration = entry.get("duration")
                if track_url:
                    results.append({
                        "source": "soundcloud",
                        "url": track_url,
                        "title": title,
                        "artist": entry.get("uploader", "SoundCloud"),
                        "duration": format_duration(duration),
                    })
    except Exception as e:
        logger.warning(f"SoundCloud qidiruv xatosi: {e}")
    return results


def download_from_soundcloud(track_url: str) -> tuple[str, str, str]:
    unique_id = uuid.uuid4().hex[:8]
    outtmpl = os.path.join(DOWNLOAD_DIR, f"{unique_id}.%(ext)s")
    ydl_opts = {
        "format": "bestaudio/best",
        "outtmpl": outtmpl,
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "postprocessors": [
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": "192",
            }
        ],
    }
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(track_url, download=True)
        title = info.get("title", "Musiqa")
        uploader = info.get("uploader", "Noma'lum ijrochi")
        mp3_path = os.path.join(DOWNLOAD_DIR, f"{unique_id}.mp3")
        return mp3_path, title, uploader


# ---------- 2. HITMOS / ZAYCEV MUQOBILI (Zaxira manba) ----------
async def search_hitmos(query: str, limit: int = 10) -> list[dict]:
    results = []
    encoded = urllib.parse.quote(query)
    url = f"https://rus.hitmotop.com/search?q={encoded}"
    try:
        timeout = aiohttp.ClientTimeout(total=10)
        async with aiohttp.ClientSession(headers=HEADERS, timeout=timeout) as session:
            async with session.get(url) as resp:
                if resp.status != 200:
                    return results
                html = await resp.text()
        soup = BeautifulSoup(html, "html.parser")
        tracks = soup.select("li.tracks__item")
        for track in tracks[:limit]:
            title_el = track.select_one(".track__title")
            artist_el = track.select_one(".track__desc")
            duration_el = track.select_one(".track__fulltime")
            dl_btn = track.select_one("a.track__download-btn")

            if not dl_btn or not dl_btn.get("href"):
                continue

            title = title_el.get_text(strip=True) if title_el else "Musiqa"
            artist = artist_el.get_text(strip=True) if artist_el else "Noma'lum"
            duration = duration_el.get_text(strip=True) if duration_el else "0:00"
            mp3_url = dl_btn["href"]

            results.append({
                "source": "direct_mp3",
                "url": mp3_url,
                "title": f"{artist} - {title}",
                "artist": artist,
                "duration": duration,
            })
    except Exception as e:
        logger.warning(f"Hitmos qidiruv xatosi: {e}")
    return results


# ---------- 3. MUZMO (Zaxira manba) ----------
async def search_muzmo(query: str, limit: int = 10) -> list[dict]:
    results = []
    encoded = urllib.parse.quote(query)
    url = f"https://muzmo.cc/search?q={encoded}"
    try:
        timeout = aiohttp.ClientTimeout(total=10)
        async with aiohttp.ClientSession(headers=HEADERS, timeout=timeout) as session:
            async with session.get(url) as resp:
                if resp.status != 200:
                    return results
                html = await resp.text()
        soup = BeautifulSoup(html, "html.parser")
        for item in soup.select("a[href*='/info?id=']")[:limit]:
            text = item.get_text(" ", strip=True)
            href = item.get("href", "")
            match = re.search(r"id=(\d+)", href)
            if not match:
                continue
            track_id = match.group(1)
            dl_url = f"https://muzmo.cc/get_music?id={track_id}"
            results.append({
                "source": "direct_mp3",
                "url": dl_url,
                "title": text[:60] if text else "Musiqa",
                "artist": "Muzmo",
                "duration": "--:--",
            })
    except Exception as e:
        logger.warning(f"Muzmo qidiruv xatosi: {e}")
    return results


async def download_direct_mp3(url: str) -> bytes:
    timeout = aiohttp.ClientTimeout(total=25)
    async with aiohttp.ClientSession(headers=HEADERS, timeout=timeout) as session:
        async with session.get(url, allow_redirects=True) as resp:
            resp.raise_for_status()
            return await resp.read()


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
        "2️⃣ Chiqqan natijalardan keraklisini tanlang.\n"
        "3️⃣ Bot sizga sifatli <b>MP3</b> formatda yuboradi! 🎵\n\n"
        "👑 <b>Bot egasi:</b> Muhammadamin"
    )
    await message.answer(text)


@dp.callback_query(F.data == "about_bot")
async def cb_about(callback: types.CallbackQuery):
    text = (
        "🌟 <b>Musiqa Bot haqida:</b>\n\n"
        "⚡ SoundCloud + Hitmos + Muzmo tezkor qidiruv\n"
        "🎧 Yuqori sifatli MP3 yuklash\n"
        "🔥 24/7 uzluksiz ishlash (YouTube'siz)\n\n"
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

    # Uchta manbadan parallel qidirish (YouTube'siz)
    sc_task = asyncio.to_thread(search_soundcloud, query, 6)
    hm_task = search_hitmos(query, 6)
    mz_task = search_muzmo(query, 4)

    sc_res, hm_res, mz_res = await asyncio.gather(sc_task, hm_task, mz_task)

    # Natijalarni birlashtirish (jami 10 tagacha)
    combined = (hm_res[:5] + sc_res[:5] + mz_res[:3])[:10]

    if not combined:
        await status_msg.edit_text(
            f"❌ <b>«{query}»</b> bo'yicha hech qanday qo'shiq topilmadi.\n"
            f"Boshqa nom bilan urinib ko'ring! 🎶"
        )
        return

    search_id = uuid.uuid4().hex[:8]
    SEARCH_CACHE[search_id] = combined

    lines = [f"🎵 <b>«{query}»</b> bo'yicha topilgan qo'shiqlar:\n"]
    buttons_row1 = []
    buttons_row2 = []

    for idx, item in enumerate(combined, start=1):
        short_title = item["title"][:45] + ("..." if len(item["title"]) > 45 else "")
        badge = "☁️" if item["source"] == "soundcloud" else "⚡"
        lines.append(f"<b>{idx}.</b> {badge} {short_title}  <code>[{item['duration']}]</code>")
        btn = InlineKeyboardButton(
            text=f"{idx}",
            callback_data=f"dl:{search_id}:{idx-1}"
        )
        if idx <= 5:
            buttons_row1.append(btn)
        else:
            buttons_row2.append(btn)

    lines.append("\n👇 <i>Yuklab olish uchun raqamni tanlang:</i>")
    kb_rows = [buttons_row1]
    if buttons_row2:
        kb_rows.append(buttons_row2)
    kb_rows.append([InlineKeyboardButton(text="❌ Yopish", callback_data="close_msg")])

    await status_msg.edit_text("\n".join(lines), reply_markup=InlineKeyboardMarkup(inline_keyboard=kb_rows))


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

    await callback.answer("⏳ Yuklanmoqda...")
    wait_msg = await callback.message.answer(
        f"⬇️ <b>«{selected['title'][:45]}»</b> yuklanmoqda... Biroz kuting! 🎧"
    )

    mp3_path = None
    try:
        bot_username = (await bot.get_me()).username
        if selected["source"] == "soundcloud":
            mp3_path, title, uploader = await asyncio.to_thread(
                download_from_soundcloud, selected["url"]
            )
            audio_file = FSInputFile(mp3_path, filename=f"{title[:50]}.mp3")
        else:
            mp3_bytes = await download_direct_mp3(selected["url"])
            title = selected["title"]
            uploader = selected["artist"]
            audio_file = BufferedInputFile(mp3_bytes, filename=f"{title[:50]}.mp3")

        caption = (
            f"🎵 <b>{title}</b>\n"
            f"🎤 <i>{uploader}</i>\n\n"
            f"✨ <b>Bot egasi:</b> Muhammadamin\n"
            f"🤖 @{bot_username}"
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
            "😔 Ushbu qo'shiqni yuklab bo'lmadi. Ro'yxatdan boshqa variantni tanlab ko'ring!"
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
