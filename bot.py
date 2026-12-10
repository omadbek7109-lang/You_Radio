"""Admin bot (aiogram 3). Faqat ADMIN_IDS dagi foydalanuvchilar boshqara oladi."""
import asyncio
import os

from aiogram import Bot, F, Router
from aiogram.filters import Command, CommandObject
from aiogram.types import Message

import db
import library
from config import CFG, LANGS, MODES

router = Router()
router.message.filter(F.from_user.id.in_(set(CFG.admin_ids)))

MAX_BOT_FILE = 20 * 1024 * 1024  # Bot API yuklab olish chegarasi

HELP = (
    "🎙 <b>Radio boshqaruvi</b>\n\n"
    "🎵 Qo'shiq yoki 🎬 klip yuboring — kutubxonaga qo'shiladi.\n"
    "   Izohga til yozing: <code>uz</code>, <code>ru</code>, <code>tr</code>, <code>en</code>\n\n"
    "/now — hozir efirda\n"
    "/play <i>nom yoki id</i> — darhol qo'yish\n"
    "/add <i>nom yoki id</i> — navbatga qo'shish\n"
    "/skip — keyingisiga o'tish\n"
    "/queue — navbat\n"
    "/list [sahifa] — kutubxona\n"
    "/find <i>so'z</i> — qidirish\n"
    "/mode uz|ru|tr|en|mix — efir rejimi\n"
    "/lang <i>id</i> <i>til</i> — qo'shiq tilini o'zgartirish\n"
    "/del <i>id</i> — o'chirish\n"
    "/scan — serverdagi music/ papkasini skanerlash\n"
    "/on, /off — efirni yoqish/o'chirish\n"
    "/stats — statistika"
)


def fmt_time(sec):
    sec = int(sec or 0)
    return f"{sec // 60}:{sec % 60:02d}"


def line(row):
    lang = f" [{row['lang']}]" if row["lang"] else ""
    icon = "🎬" if row["has_video"] else "🎵"
    return f"<code>{row['id']}</code>. {icon} {db.label(row)}{lang} · {fmt_time(row['duration'])}"


def resolve(arg: str):
    """id yoki nom bo'yicha qo'shiq topadi -> (row, variantlar)"""
    arg = (arg or "").strip()
    if not arg:
        return None, []
    if arg.isdigit():
        return db.get(int(arg)), []
    found = db.search(arg, 8)
    return (found[0] if len(found) == 1 else None), found


@router.message(Command("start", "help"))
async def cmd_help(m: Message):
    await m.answer(HELP)


@router.message(Command("now"))
async def cmd_now(m: Message, radio):
    if not radio.enabled:
        return await m.answer("⏸ Efir o'chirilgan. /on")
    cur = radio.current
    if not cur:
        return await m.answer("Hozir hech narsa yo'q (kutubxona bo'sh bo'lishi mumkin).")
    nxt = radio.upcoming()
    text = (f"▶️ {db.label(cur)}\n⏱ {fmt_time(radio.elapsed())} / {fmt_time(cur['duration'])}\n"
            f"🎚 Rejim: {radio.mode}")
    if nxt:
        text += f"\n⏭ Keyingi: {db.label(nxt[0])}"
    await m.answer(text)


async def _pick_or_list(m: Message, arg: str):
    row, options = resolve(arg)
    if row:
        return row
    if options:
        await m.answer("Bir nechta topildi, id bilan tanlang:\n" + "\n".join(line(r) for r in options))
    else:
        await m.answer("Topilmadi.")
    return None


@router.message(Command("play"))
async def cmd_play(m: Message, command: CommandObject, radio):
    row = await _pick_or_list(m, command.args)
    if row:
        radio.play_now(row["id"])
        await m.answer(f"▶️ Qo'yildi: {db.label(row)}")


@router.message(Command("add"))
async def cmd_add(m: Message, command: CommandObject, radio):
    row = await _pick_or_list(m, command.args)
    if row:
        radio.enqueue(row["id"])
        await m.answer(f"➕ Navbatga qo'shildi ({len(radio.queue)}-o'rin): {db.label(row)}")


@router.message(Command("skip"))
async def cmd_skip(m: Message, radio):
    radio.skip()
    await m.answer("⏭ O'tkazildi")


@router.message(Command("queue"))
async def cmd_queue(m: Message, radio):
    items = radio.upcoming()
    if not items:
        return await m.answer(f"Navbat bo'sh — «{radio.mode}» rejimida tasodifiy qo'shiqlar ketadi.")
    await m.answer("📋 Navbat:\n" + "\n".join(f"{i}. {db.label(r)}" for i, r in enumerate(items[:30], 1)))


@router.message(Command("list"))
async def cmd_list(m: Message, command: CommandObject):
    p = int(command.args) if (command.args or "").strip().isdigit() else 1
    rows = db.page((p - 1) * 20, 20)
    total = db.count()
    if not rows:
        return await m.answer("Kutubxona bo'sh." if total == 0 else "Bu sahifa bo'sh.")
    pages = (total + 19) // 20
    await m.answer(f"📚 Kutubxona ({total} ta) — {p}/{pages}\n" + "\n".join(line(r) for r in rows))


@router.message(Command("find"))
async def cmd_find(m: Message, command: CommandObject):
    rows = db.search(command.args or "", 15) if command.args else []
    await m.answer("\n".join(line(r) for r in rows) if rows else "Topilmadi.")


@router.message(Command("mode"))
async def cmd_mode(m: Message, command: CommandObject, radio):
    mode = (command.args or "").strip().lower()
    if mode not in MODES:
        return await m.answer(f"Hozirgi rejim: {radio.mode}\nVariantlar: {', '.join(MODES)}")
    if mode != "mix" and db.count(mode) == 0:
        return await m.answer(f"«{mode}» tilida qo'shiq yo'q. Avval qo'shiq qo'shing.")
    radio.set_mode(mode)
    await m.answer(f"🎚 Rejim: {mode} (keyingi qo'shiqdan boshlab)")


@router.message(Command("lang"))
async def cmd_lang(m: Message, command: CommandObject):
    parts = (command.args or "").split()
    if len(parts) != 2 or not parts[0].isdigit() or parts[1] not in LANGS:
        return await m.answer("Misol: /lang 12 uz")
    db.set_lang(int(parts[0]), parts[1])
    await m.answer("✅ Til yangilandi")


@router.message(Command("del"))
async def cmd_del(m: Message, command: CommandObject, radio):
    arg = (command.args or "").strip()
    if not arg.isdigit():
        return await m.answer("Misol: /del 12")
    row = db.delete(int(arg))
    if not row:
        return await m.answer("Bunday id yo'q.")
    if radio.current and radio.current["id"] == row["id"]:
        radio.skip()
    try:
        os.remove(row["path"])
    except OSError:
        pass
    await m.answer(f"🗑 O'chirildi: {db.label(row)}")


@router.message(Command("scan"))
async def cmd_scan(m: Message):
    msg = await m.answer("🔎 Skanerlanmoqda...")
    added = await asyncio.to_thread(library.scan)
    await msg.edit_text(f"✅ Yangi qo'shiqlar: {added} ta. Jami: {db.count()}")


@router.message(Command("on"))
async def cmd_on(m: Message, radio):
    radio.set_enabled(True)
    await m.answer("▶️ Efir yoqildi. Telegram'da efir ochiq bo'lishi kerak.")


@router.message(Command("off"))
async def cmd_off(m: Message, radio):
    radio.set_enabled(False)
    await m.answer("⏸ Efir to'xtatildi.")


@router.message(Command("stats"))
async def cmd_stats(m: Message, radio):
    per_lang = ", ".join(f"{l}: {db.count(l)}" for l in LANGS)
    await m.answer(f"📊 Jami: {db.count()} ta (shundan klip: {db.count(clips=True)})\n{per_lang}\n"
                   f"Rejim: {radio.mode}\nEfir: {'yoqiq' if radio.enabled else 'o‘chiq'}")


MEDIA_FILTER = (
    F.audio | F.video
    | (F.document & (F.document.mime_type.startswith("audio/") | F.document.mime_type.startswith("video/")))
)


@router.message(MEDIA_FILTER)
async def on_media(m: Message, bot: Bot):
    media = m.audio or m.video or m.document
    if media.file_size and media.file_size > MAX_BOT_FILE:
        return await m.answer("❗ Fayl 20 MB dan katta — Telegram botga bundan kattasini yuklashga ruxsat bermaydi.\n"
                              "Termius → SFTP orqali serverdagi /opt/You_Radio/music/ papkasiga tashlab, /scan qiling.")
    lang = (m.caption or "").strip().lower().split(" ")[0] or None
    if lang not in LANGS:
        lang = None
    default_ext = ".mp4" if m.video else ".mp3"
    ext = os.path.splitext(getattr(media, "file_name", None) or "")[1] or default_ext
    folder = os.path.join(CFG.music_dir, lang or "other")
    os.makedirs(folder, exist_ok=True)
    dest = os.path.join(folder, f"{media.file_unique_id}{ext}")
    if db.exists_path(dest):
        return await m.answer("Bu fayl kutubxonada bor.")

    await bot.download(media, destination=dest)
    title, artist, dur, has_video, has_audio = await asyncio.to_thread(library.probe, dest)
    if m.audio:
        title = m.audio.title or title
        artist = m.audio.performer or artist
    if dur <= 0 or not (has_video or has_audio):
        os.remove(dest)
        return await m.answer("❗ Faylni o'qib bo'lmadi.")
    tid = db.add(title, artist, dest, lang, dur, has_video, has_audio)
    kind = "🎬 Klip" if has_video else "🎵 Qo'shiq"
    tip = "" if lang else f"\n💡 Til belgilanmadi: /lang {tid} uz"
    await m.answer(f"✅ {kind} qo'shildi: <code>{tid}</code>. {artist + ' — ' if artist else ''}{title}{tip}")
