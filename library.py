"""music/ papkasini skanerlab, yangi qo'shiq va kliplarni kutubxonaga qo'shadi.
Papka nomi til bo'lsa (music/uz/..., music/ru/...), til avtomatik belgilanadi."""
import json
import os
import subprocess

import db
from config import CFG, LANGS

MEDIA_EXT = {
    ".mp3", ".m4a", ".aac", ".ogg", ".opus", ".flac", ".wav",          # qo'shiqlar
    ".mp4", ".mkv", ".webm", ".mov", ".avi", ".m4v",                   # kliplar
}


def probe(path):
    """-> (title, artist, duration, has_video, has_audio)"""
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", "-show_streams", path],
            capture_output=True, text=True, timeout=30,
        ).stdout
        info = json.loads(out or "{}")
    except Exception:
        info = {}
    fmt = info.get("format", {})
    streams = info.get("streams", [])
    # mp3 ichidagi albom rasmi ham "video" bo'lib ko'rinadi — uni hisobga olmaymiz
    has_video = any(
        s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic")
        for s in streams
    )
    has_audio = any(s.get("codec_type") == "audio" for s in streams)

    tags = {k.lower(): v for k, v in fmt.get("tags", {}).items()}
    name = os.path.splitext(os.path.basename(path))[0]
    title, artist = tags.get("title"), tags.get("artist", "")
    if not title:
        if " - " in name:                      # "Ijrochi - Qo'shiq.mp4"
            artist, title = [p.strip() for p in name.split(" - ", 1)]
        else:
            title = name
    return title, artist, float(fmt.get("duration", 0) or 0), has_video, has_audio


def scan():
    added = 0
    for root, _, files in os.walk(CFG.music_dir):
        rel = os.path.relpath(root, CFG.music_dir).split(os.sep)[0]
        lang = rel if rel in LANGS else None
        for fn in sorted(files):
            path = os.path.join(root, fn)
            if os.path.splitext(fn)[1].lower() not in MEDIA_EXT or db.exists_path(path):
                continue
            title, artist, dur, has_video, has_audio = probe(path)
            if dur <= 0 or not (has_video or has_audio):
                continue
            if db.add(title, artist, path, lang, dur, has_video, has_audio):
                added += 1
    return added


if __name__ == "__main__":
    print(f"Qo'shildi: {scan()} ta")
