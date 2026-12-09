"""Sozlamalar .env faylidan o'qiladi (qo'shimcha kutubxonasiz)."""
import os
from dataclasses import dataclass, field

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def _load_env(path: str) -> None:
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_env(os.path.join(BASE_DIR, ".env"))


def _path(name: str, default: str) -> str:
    value = os.getenv(name, default)
    return value if os.path.isabs(value) else os.path.join(BASE_DIR, value)


@dataclass
class Config:
    bot_token: str = os.getenv("BOT_TOKEN", "")
    admin_ids: list = field(default_factory=lambda: [
        int(x) for x in os.getenv("ADMIN_IDS", "").replace(" ", "").split(",") if x
    ])
    # Telegram bergan "Server URL" + "Stream key" birga, masalan:
    # rtmps://dc4-1.rtmp.t.me/s/1234567890:AbCdEf...
    rtmp_url: str = os.getenv("RTMP_URL", "")
    station_name: str = os.getenv("STATION_NAME", "24/7 RADIO")
    default_mode: str = os.getenv("DEFAULT_MODE", "mix")  # uz | ru | tr | en | mix
    music_dir: str = _path("MUSIC_DIR", "music")
    db_path: str = _path("DB_PATH", "radio.db")
    background: str = _path("BACKGROUND", "background.png")  # bo'lmasa rangli fon
    font_file: str = os.getenv("FONT_FILE", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")
    nowplaying_file: str = _path("NOWPLAYING_FILE", "nowplaying.txt")
    ffmpeg_log: str = _path("FFMPEG_LOG", "ffmpeg.log")
    video_size: str = os.getenv("VIDEO_SIZE", "1280x720")
    fps: int = int(os.getenv("FPS", "15"))
    video_bitrate: str = os.getenv("VIDEO_BITRATE", "700k")
    audio_bitrate: str = os.getenv("AUDIO_BITRATE", "160k")


CFG = Config()
LANGS = ("uz", "ru", "tr", "en")
MODES = LANGS + ("mix",)
os.makedirs(CFG.music_dir, exist_ok=True)
