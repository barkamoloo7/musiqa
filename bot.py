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

# ==================== SOZLAMALAR ====================
BOT_TOKEN = os.getenv("BOT_TOKEN", "SIZNING_BOT_TOKENINGIZ")
PORT = int(os.getenv("PORT", 8080))
BANNER_PATH = "banner.png"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "uz,ru;q=0.9,en;q=0.8",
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


# ==================== DIZAYN VA TUGMALAR ====================
def get_start_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(
                text="🔍 Qo'shiq qidirish",
                switch_inline_query_current_chat=""
            ),
            InlineKeyboardButton(text="ℹ️ Ma'lumot", callback_data="about_bot"),
        ],
        [
            InlineKeyboardButton(text="📖 Qo'llanma", callback_data="help_bot"),
        ]
    ])


def get_start_text(user_name: str) -> str:
    return (
        f"🎶✨ <b>Assalomu alaykum, {user_name}!</b> ✨🎶\n\n"
        f"🔥 <b>Eng tezkor va zamonaviy musiqa botiga xush kelibsiz!</b>\n"
        f"🎧 Menga shunchaki <b>qo'shiq nomi</b> yoki <b>ijrochi ismini</b> yozing — "
        f"bir zumda eng sifatli <b>MP3</b> formatda topib beraman! 🚀\n\n"
        f"⚡ <i>O'zbek, rus va jahon xitlari • DRM'siz • 24/7 ishlaydi</i>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"👑 <b>Bot egasi:</b> Muhammadamin\n"
        f"💎 <i>Musiqa olamidan zavq oling!</i>"
    )


# ==================== 1. UZHITS.NET (O'zbekcha xitlar) ====================
async def search_uzhits(query: str, limit: int = 8) -> list[dict]:
    results = []
    encoded = urllib.parse.quote(query)
    urls = [
        f"https://uzhits.net/index.php?do=search&subaction=search&story={encoded}",
        f"https://uzhits.net/search/{encoded}/",
    ]
    timeout = aiohttp.ClientTimeout(total=10)
    try:
        async with aiohttp.ClientSession(headers=HEADERS, timeout=timeout) as session:
            for url in urls:
                try:
                    async with session.get(url) as resp:
                        if resp.status != 200:
                            logger.warning(f"Uzhits status {resp.status}: {url}")
                            continue
                        html = await resp.text()
                except Exception as req_err:
                    logger.warning(f"Uzhits so'rov xatosi: {req_err}")
                    continue

                soup = BeautifulSoup(html, "html.parser")
                items = soup.select(".track-item, .ftrack, .audio-item, .short, .track")
                for item in items:
                    dl_link = item.select_one("a[href$='.mp3'], a[download], a.dl-btn, a.download")
                    if not dl_link or not dl_link.get("href"):
                        mp3_attr = item.get("data-url") or item.get("data-mp3") or item.get("data-file")
                        if not mp3_attr:
                            continue
                        mp3_url = mp3_attr
                    else:
                        mp3_url = dl_link["href"]

                    if mp3_url.startswith("/"):
                        mp3_url = "https://uzhits.net" + mp3_url
                    elif not mp3_url.startswith("http"):
                        continue

                    title_el = item.select_one(".track-title, .title, .ftitle, h2, h3, a.title")
                    artist_el = item.select_one(".track-artist, .artist, .fartist")
                    dur_el = item.select_one(".track-time, .duration, .time")

                    title = title_el.get_text(" ", strip=True) if title_el else "O'zbekcha musiqa"
                    artist = artist_el.get_text(" ", strip=True) if artist_el else "Uzhits"
                    duration = dur_el.get_text(strip=True) if dur_el else "--:--"

                    full_title = (
                        f"{artist} - {title}"
                        if artist not in ("Uzhits", "") and artist.lower() not in title.lower()
                        else title
                    )
                    results.append({
                        "url": mp3_url,
                        "title": full_title[:70],
                        "artist": artist,
                        "duration": duration,
                        "badge": "🇺🇿",
                    })
                    if len(results) >= limit:
                        return results

                if not results:
                    for a in soup.select("a[href*='.mp3']")[:limit]:
                        href = a.get("href", "")
                        if href.startswith("/"):
                            href = "https://uzhits.net" + href
                        text = a.get_text(" ", strip=True) or "Musiqa"
                        if href.startswith("http"):
                            results.append({
                                "url": href,
                                "title": text[:65],
                                "artist": "Uzhits",
                                "duration": "--:--",
                                "badge": "🇺🇿",
                            })
                if results:
                    return results
    except Exception as e:
        logger.warning(f"Uzhits qidiruv xatosi: {e}")
    return results


# ==================== 2. HITMOS (Rus, jahon va o'zbek xitlari) ====================
async def search_hitmos(query: str, limit: int = 8) -> list[dict]:
    results = []
    encoded = urllib.parse.quote(query)
    url = f"https://rus.hitmotop.com/search?q={encoded}"
    try:
        timeout = aiohttp.ClientTimeout(total=10)
        async with aiohttp.ClientSession(headers=HEADERS, timeout=timeout) as session:
            async with session.get(url) as resp:
                if resp.status != 200:
                    logger.warning(f"Hitmos status {resp.status}")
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
                "url": mp3_url,
                "title": f"{artist} - {title}",
                "artist": artist,
                "duration": duration,
                "badge": "⚡",
            })
    except Exception as e:
        logger.warning(f"Hitmos qidiruv xatosi: {e}")
    return results


# ==================== 3. MUZMO (Zaxira manba) ====================
async def search_muzmo(query: str, limit: int = 5) -> list[dict]:
    results = []
    encoded = urllib.parse.quote(query)
    url = f"https://muzmo.cc/search?q={encoded}"
    try:
        timeout = aiohttp.ClientTimeout(total=10)
        async with aiohttp.ClientSession(headers=HEADERS, timeout=timeout) as session:
            async with session.get(url) as resp:
                if resp.status != 200:
                    logger.warning(f"Muzmo status {resp.status}")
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
                "url": dl_url,
                "title": text[:60] if text else "Musiqa",
                "artist": "Muzmo",
                "duration": "--:--",
                "badge": "🎵",
            })
    except Exception as e:
        logger.warning(f"Muzmo qidiruv xatosi: {e}")
    return results


# ==================== TO'G'RIDAN-TO'G'RI MP3 YUKLASH ====================
async def download_direct_mp3(url: str) -> bytes:
    timeout = aiohttp.ClientTimeout(total=25)
    async with aiohttp.ClientSession(headers=HEADERS, timeout=timeout) as session:
        async with session.get(url, allow_redirects=True) as resp:
            resp.raise_for_status()
            data = await resp.read()
            if len(data) < 5000:
                raise ValueError("Yuklangan fayl haqiqiy MP3 emas (juda kichik).")
            return data


# ==================== HANDLERLAR ====================
@dp.message(CommandStart())
async def cmd_start(message: types.Message):
    user_name = message.from_user.first_name
    text = get_start_text(user_name)
    kb = get_start_keyboard()

    if os.path.exists(BANNER_PATH):
        photo = FSInputFile(BANNER_PATH)
        await message.answer_photo(photo=photo, caption=text, reply_markup=kb)
    else:
        await message.answer(text, reply_markup=kb)


@dp.message(Command("help"))
async def cmd_help(message: types.Message):
    text = (
        "📖✨ <b>Botdan foydalanish qo'llanmasi:</b>\n\n"
        "1️⃣ Istalgan qo'shiq yoki xonanda nomini yozing ✍️\n"
        "2️⃣ Chiqqan 10 ta natijadan kerakli raqamni bosing 🔢\n"
        "3️⃣ Bot sizga sifatli <b>MP3</b> formatda darhol yuboradi! 🎵\n\n"
        "👑 <b>Bot egasi:</b> Muhammadamin"
    )
    await message.answer(text)


@dp.callback_query(F.data == "about_bot")
async def cb_about(callback: types.CallbackQuery):
    text = (
        "🌟 <b>Musiqa Bot haqida:</b>\n\n"
        "🇺🇿 <b>Uzhits</b> — o'zbekcha xitlar\n"
        "⚡ <b>Hitmos</b> — ruscha va jahon xitlari\n"
        "🎵 <b>Muzmo</b> — tezkor zaxira baza\n"
        "🛡️ DRM'siz va YouTube'siz — 24/7 barqaror!\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "👑 <b>Egasi:</b> Muhammadamin"
    )
    await callback.answer()
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔙 Orqaga", callback_data="back_start")]
    ])
    if callback.message.photo:
        await callback.message.edit_caption(caption=text, reply_markup=kb)
    else:
        await callback.message.edit_text(text=text, reply_markup=kb)


@dp.callback_query(F.data == "help_bot")
async def cb_help(callback: types.CallbackQuery):
    text = (
        "📖✨ <b>Botdan foydalanish qo'llanmasi:</b>\n\n"
        "1️⃣ Istalgan qo'shiq yoki xonanda nomini yozing ✍️\n"
        "2️⃣ Chiqqan 10 ta natijadan kerakli raqamni bosing 🔢\n"
        "3️⃣ Bot sizga sifatli <b>MP3</b> formatda darhol yuboradi! 🎵\n\n"
        "👑 <b>Bot egasi:</b> Muhammadamin"
    )
    await callback.answer()
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔙 Orqaga", callback_data="back_start")]
    ])
    if callback.message.photo:
        await callback.message.edit_caption(caption=text, reply_markup=kb)
    else:
        await callback.message.edit_text(text=text, reply_markup=kb)


@dp.callback_query(F.data == "back_start")
async def cb_back_start(callback: types.CallbackQuery):
    user_name = callback.from_user.first_name
    text = get_start_text(user_name)
    kb = get_start_keyboard()
    await callback.answer()
    if callback.message.photo:
        await callback.message.edit_caption(caption=text, reply_markup=kb)
    else:
        await callback.message.edit_text(text=text, reply_markup=kb)


@dp.message(F.text & ~F.text.startswith("/"))
async def handle_search(message: types.Message):
    query = message.text.strip()

    # Salomlashish so'zlariga qo'shiq qidirmaslik
    greetings = [
        "salom", "assalomu alaykum", "assalom", "privet",
        "hi", "hello", "qalay", "qalesiz", "qalaysiz",
    ]
    if query.lower() in greetings:
        await message.answer(
            "👋✨ <b>Va alaykum assalom!</b>\n\n"
            "Menga biror <b>qo'shiq nomi</b> yoki <b>xonanda ismini</b> yozing, "
            "darhol topib beraman! 🎧🚀"
        )
        return

    if len(query) < 2:
        await message.answer("⚠️ Iltimos, kamida 2 ta harf kiriting.")
        return

    status_msg = await message.answer(f"🔎 <b>«{query}»</b> bo'yicha qidirilmoqda... ⏳✨")

    # Uchta DRM'siz saytdan parallel qidirish
    uz_res, hm_res, mz_res = await asyncio.gather(
        search_uzhits(query, 6),
        search_hitmos(query, 6),
        search_muzmo(query, 4),
    )

    logger.info(
        f"Qidiruv: '{query}' | Uzhits: {len(uz_res)} | Hitmos: {len(hm_res)} | Muzmo: {len(mz_res)}"
    )

    combined = (uz_res[:5] + hm_res[:5] + mz_res[:3])[:10]

    if not combined:
        await status_msg.edit_text(
            f"😔 <b>«{query}»</b> bo'yicha hech qanday qo'shiq topilmadi.\n"
            f"Boshqa nom bilan (masalan, faqat xonanda ismini) urinib ko'ring! 🎶"
        )
        return

    search_id = uuid.uuid4().hex[:8]
    SEARCH_CACHE[search_id] = combined

    lines = [f"🎧 <b>«{query}»</b> bo'yicha topilgan qo'shiqlar:\n"]
    buttons_row1 = []
    buttons_row2 = []

    for idx, item in enumerate(combined, start=1):
        short_title = item["title"][:44] + ("..." if len(item["title"]) > 44 else "")
        badge = item.get("badge", "⚡")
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

    await status_msg.edit_text(
        "\n".join(lines),
        reply_markup=InlineKeyboardMarkup(inline_keyboard=kb_rows)
    )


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
        f"⬇️ <b>«{selected['title'][:45]}»</b> yuklanmoqda... 🎧✨"
    )

    try:
        bot_username = (await bot.get_me()).username
        mp3_bytes = await download_direct_mp3(selected["url"])
        title = selected["title"]
        uploader = selected["artist"]
        audio_file = BufferedInputFile(mp3_bytes, filename=f"{title[:50]}.mp3")

        caption = (
            f"🎵 <b>{title}</b>\n"
            f"🎤 <i>{uploader}</i>\n"
            f"━━━━━━━━━━━━━━━━━━\n"
            f"👑 <b>Bot egasi:</b> Muhammadamin\n"
            f"🤖 @{bot_username} ✨"
        )
        await callback.message.answer_audio(
            audio=audio_file,
            title=title,
            performer=uploader,
            caption=caption
        )
        await wait_msg.delete()
    except Exception as e:
        logger.error(f"Yuklash xatosi ({selected['url']}): {e}")
        await wait_msg.edit_text(
            "😔 Ushbu variantni yuklab bo'lmadi. Ro'yxatdan boshqa raqamni tanlab ko'ring!"
        )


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
