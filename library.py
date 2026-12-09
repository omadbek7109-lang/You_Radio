"""music/ papkasini skanerlab, yangi fayllarni kutubxonaga qo'shadi.
Papka nomi til bo'lsa (music/uz/..., music/ru/...), til avtomatik belgilanadi."""
import json
import os
import subprocess

import db
from config import CFG, LANGS

AUDIO_EXT = {".mp3", ".m4a", ".aac", ".ogg", ".opus", ".flac", ".wav", ".webm", ".mp4"}


def probe(path):
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", path],
            capture_output=True, text=True, timeout=20,
        ).stdout
        fmt = json.loads(out or "{}").get("format", {})
    except Exception:
        fmt = {}
    tags = {k.lower(): v for k, v in fmt.get("tags", {}).items()}
    name = os.path.splitext(os.path.basename(path))[0]
    title, artist = tags.get("title"), tags.get("artist", "")
    if not title:
        # "Ijrochi - Qo'shiq" ko'rinishidagi fayl nomi
        if " - " in name:
            artist, title = [p.strip() for p in name.split(" - ", 1)]
        else:
            title = name
    return title, artist, float(fmt.get("duration", 0) or 0)


def scan():
    added = 0
    for root, _, files in os.walk(CFG.music_dir):
        rel = os.path.relpath(root, CFG.music_dir).split(os.sep)[0]
        lang = rel if rel in LANGS else None
        for fn in files:
            path = os.path.join(root, fn)
            if os.path.splitext(fn)[1].lower() not in AUDIO_EXT or db.exists_path(path):
                continue
            title, artist, dur = probe(path)
            if dur <= 0:
                continue
            if db.add(title, artist, path, lang, dur):
                added += 1
    return added


if __name__ == "__main__":
    print(f"Qo'shildi: {scan()} ta")
