import asyncio
import logging
import os
import uuid
import aiohttp  # ✅ YANGILANDI: Cobalt API ga so'rov yuborish uchun qo'shildi
from aiogram import Bot, Dispatcher, F, types
from aiogram.filters import CommandStart, Command
from aiogram.types import (
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    FSInputFile,
    BufferedInputFile,  # ✅ YANGILANDI: MP3 ni diskka saqlamasdan to'g'ridan-to'g'ri yuborish uchun
)
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiohttp import web
import yt_dlp

# ==================== SOZLAMALAR ====================
BOT_TOKEN = os.getenv("BOT_TOKEN", "SIZNING_BOT_TOKENINGIZ")
PORT = int(os.getenv("PORT", 8080))
BANNER_PATH = "banner.png"
COOKIES_PATH = "cookies.txt"

# ✅ YANGILANDI: Ochiq Cobalt API serverlari ro'yxati (biri ishlamasa, keyingisiga o'tadi)
COBALT_INSTANCES = [
    "https://api.cobalt.tools",
    "https://cobalt-api.kwiatekmini.com",
    "https://api.cobalt.canine.tools",
]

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
        f"⚡ <i>O'zbek, rus va jahon xitlari • Cobalt API • 24/7 ishlaydi</i>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"👑 <b>Bot egasi:</b> Muhammadamin\n"
        f"💎 <i>Musiqa olamidan zavq oling!</i>"
    )


def search_youtube(query: str, limit: int = 10) -> list[dict]:
    """YouTube'dan qo'shiqlarni tezkor qidirish (qidiruv yt-dlp da qoldi)."""
    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "extract_flat": True,
        "skip_download": True,
        "default_search": f"ytsearch{limit}",
        "extractor_args": {
            "youtube": {
                "player_client": ["tv_embedded", "web_safari", "web"]
            }
        },
    }
    if os.path.exists(COOKIES_PATH):
        ydl_opts["cookiefile"] = COOKIES_PATH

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


# ✅ YANGILANDI: Eski yt-dlp download_audio() o'rniga Cobalt API orqali yuklash funksiyasi
async def download_audio_cobalt(video_id: str) -> bytes:
    """YouTube videosini Cobalt API orqali MP3 formatida yuklab olish."""
    youtube_url = f"https://www.youtube.com/watch?v={video_id}"
    payload = {
        "url": youtube_url,
        "downloadMode": "audio",
        "audioFormat": "mp3",
        "audioBitrate": "192",
    }
    headers = {
        "Accept": "application/json",
        "Content-Type": "application/json",
    }

    timeout = aiohttp.ClientTimeout(total=30)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        last_error = None
        for base_url in COBALT_INSTANCES:
            try:
                logger.info(f"Cobalt orqali yuklanmoqda: {base_url}")
                async with session.post(f"{base_url}/", json=payload, headers=headers) as resp:
                    if resp.status != 200:
                        last_error = f"{base_url} status {resp.status}"
                        logger.warning(last_error)
                        continue
                    data = await resp.json()
                    dl_url = data.get("url")
                    if not dl_url:
                        last_error = f"{base_url} javobida url yo'q: {data}"
                        logger.warning(last_error)
                        continue

                # Tayyor MP3 faylni yuklab olish
                async with session.get(dl_url) as file_resp:
                    file_resp.raise_for_status()
                    mp3_bytes = await file_resp.read()
                    if len(mp3_bytes) > 5000:
                        logger.info(f"✅ Cobalt muvaffaqiyatli yukladi ({len(mp3_bytes)} bayt)")
                        return mp3_bytes
            except Exception as e:
                last_error = str(e)
                logger.warning(f"Cobalt xatosi ({base_url}): {e}")
                continue

    raise RuntimeError(f"Barcha Cobalt serverlari band yoki xato berdi: {last_error}")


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
    cookies_status = "✅ Ulangan" if os.path.exists(COOKIES_PATH) else "⚠️ Ulanmagan"
    text = (
        "🌟 <b>Musiqa Bot haqida:</b>\n\n"
        "⚡ Qidiruv: YouTube (yt-dlp)\n"
        "🚀 Yuklash: <b>Cobalt API (192kbps MP3)</b>\n"  # ✅ YANGILANDI: Ma'lumot matni yangilandi
        f"🔐 Cookies holati: <b>{cookies_status}</b>\n"
        "🔥 24/7 uzluksiz ishlash\n"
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

    search_id = uuid.uuid4().hex[:8]
    SEARCH_CACHE[search_id] = results

    lines = [f"🎧 <b>«{query}»</b> bo'yicha topilgan qo'shiqlar:\n"]
    buttons_row1 = []
    buttons_row2 = []

    for idx, item in enumerate(results, start=1):
        short_title = item["title"][:44] + ("..." if len(item["title"]) > 44 else "")
        lines.append(f"<b>{idx}.</b> 🎵 {short_title}  <code>[{item['duration']}]</code>")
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
    video_id = selected["id"]

    await callback.answer("⏳ Yuklanmoqda...")
    wait_msg = await callback.message.answer(
        f"⬇️ <b>«{selected['title'][:45]}»</b> yuklanmoqda... 🎧✨"
    )

    # ✅ YANGILANDI: Endi faylni Cobalt API yuklab, BufferedInputFile orqali yuboradi
    try:
        mp3_bytes = await download_audio_cobalt(video_id)
        bot_username = (await bot.get_me()).username
        title = selected["title"]
        audio_file = BufferedInputFile(mp3_bytes, filename=f"{title[:50]}.mp3")
        caption = (
            f"🎵 <b>{title}</b>\n"
            f"━━━━━━━━━━━━━━━━━━\n"
            f"👑 <b>Bot egasi:</b> Muhammadamin\n"
            f"🤖 @{bot_username} ✨"
        )
        await callback.message.answer_audio(
            audio=audio_file,
            title=title,
            caption=caption
        )
        await wait_msg.delete()
    except Exception as e:
        logger.error(f"Yuklash xatosi (Cobalt): {e}")
        await wait_msg.edit_text(
            "😔 Ushbu qo'shiqni yuklab bo'lmadi. Birozdan so'ng qayta urinib ko'ring!"
        )


# ==================== RENDER.COM WEB SERVER ====================
async def health_check(request):
    status = "Cobalt API + cookies OK" if os.path.exists(COOKIES_PATH) else "Cobalt API (NO cookies)"
    return web.Response(text=f"Bot is running 24/7! Owner: Muhammadamin ({status})")


async def start_web_server():
    app = web.Application()
    app.router.add_get("/", health_check)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", PORT)
    await site.start()
    logger.info(f"Web server {PORT} portda ishga tushdi.")


async def main():
    if os.path.exists(COOKIES_PATH):
        logger.info("✅ cookies.txt topildi va ulandi!")
    else:
        logger.warning("⚠️ cookies.txt topilmadi!")
    await start_web_server()
    await bot.delete_webhook(drop_pending_updates=True)
    logger.info("Bot polling rejimida ishga tushdi (Cobalt API rejimi)...")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
