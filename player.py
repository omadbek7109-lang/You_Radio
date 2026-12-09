"""Efir dvigateli.

Ikki qavatli sxema:
  1) ENCODER — doimiy ishlaydigan bitta ffmpeg. Fon rasmi + "Hozir efirda" yozuvi
     (video) va stdin'dan keladigan xom audio (PCM)ni Telegram RTMP'ga uzatadi.
     U qo'shiqlar orasida uzilmaydi, shuning uchun efir ham uzilmaydi.
  2) DECODER — har bir qo'shiq uchun alohida ffmpeg. Faylni real vaqt tezligida
     PCM'ga aylantirib beradi, Python uni encoder'ga uzatadi.
Navbat bo'sh bo'lsa, tanlangan rejim (uz/ru/tr/en/mix) bo'yicha tasodifiy qo'shiq
qo'yiladi. Kutubxona bo'sh bo'lsa, jimjitlik uzatiladi (efir o'chmaydi).
"""
import asyncio
import logging
import os
import random
import time
from collections import deque

import db
from config import CFG

log = logging.getLogger("radio")

SAMPLE_RATE = 44100
CHANNELS = 2
BYTES_PER_SEC = SAMPLE_RATE * CHANNELS * 2  # s16le
CHUNK = 16384


class Radio:
    def __init__(self):
        self.queue: deque[int] = deque()
        self.mode = CFG.default_mode
        self.enabled = True
        self.current = None          # sqlite Row
        self.started_at = 0.0
        self.recent: deque[int] = deque(maxlen=25)
        self._encoder: asyncio.subprocess.Process | None = None
        self._decoder: asyncio.subprocess.Process | None = None
        self._next_encoder_start = 0.0
        self._encoder_started = 0.0
        self._wake = asyncio.Event()
        self._log_fh = open(CFG.ffmpeg_log, "ab")

    # ------------------------------------------------------------ encoder
    def _encoder_cmd(self):
        cmd = ["ffmpeg", "-hide_banner", "-loglevel", "warning", "-y", "-nostdin"]
        if os.path.exists(CFG.background):
            cmd += ["-re", "-loop", "1", "-framerate", str(CFG.fps), "-i", CFG.background]
        else:
            cmd += ["-re", "-f", "lavfi", "-i", f"color=c=0x14142b:s={CFG.video_size}:r={CFG.fps}"]
        cmd += ["-thread_queue_size", "1024", "-f", "s16le", "-ar", str(SAMPLE_RATE), "-ac", str(CHANNELS), "-i", "pipe:0"]

        w, h = CFG.video_size.split("x")
        vf = (
            f"[0:v]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},"
            f"drawbox=x=0:y=ih*0.62:w=iw:h=ih*0.26:color=black@0.45:t=fill,"
            f"drawtext=fontfile='{CFG.font_file}':textfile='{CFG.nowplaying_file}':reload=1:"
            f"expansion=none:fontcolor=white:fontsize=h/18:line_spacing=14:"
            f"x=(w-text_w)/2:y=h*0.75-text_h/2,format=yuv420p[v]"
        )
        gop = CFG.fps * 2
        cmd += [
            "-filter_complex", vf, "-map", "[v]", "-map", "1:a",
            "-c:v", "libx264", "-preset", "veryfast", "-tune", "stillimage",
            "-r", str(CFG.fps), "-g", str(gop), "-keyint_min", str(gop),
            "-b:v", CFG.video_bitrate, "-maxrate", CFG.video_bitrate,
            "-bufsize", str(int(CFG.video_bitrate.rstrip("k")) * 2) + "k",
            "-c:a", "aac", "-b:a", CFG.audio_bitrate, "-ar", str(SAMPLE_RATE),
            "-f", "flv", CFG.rtmp_url,
        ]
        return cmd

    def _encoder_alive(self):
        return self._encoder is not None and self._encoder.returncode is None

    async def _ensure_encoder(self) -> bool:
        if self._encoder_alive():
            return True
        if self._encoder is not None:
            # Encoder o'lgan: tez-tez o'lsa (masalan kalit noto'g'ri), kutib turamiz
            quick_death = time.monotonic() - self._encoder_started < 10
            self._next_encoder_start = time.monotonic() + (15 if quick_death else 3)
            log.warning("Encoder to'xtadi (kod %s). Qayta ulanadi.", self._encoder.returncode)
            self._encoder = None
        if time.monotonic() < self._next_encoder_start:
            return False
        self._write_nowplaying()
        self._encoder = await asyncio.create_subprocess_exec(
            *self._encoder_cmd(), stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.DEVNULL, stderr=self._log_fh,
        )
        self._encoder_started = time.monotonic()
        log.info("Encoder ishga tushdi -> RTMP")
        return True

    async def _stop_encoder(self):
        if self._encoder_alive():
            try:
                self._encoder.stdin.close()
                self._encoder.terminate()  # ffmpeg chiroyli yakunlaydi
                await asyncio.wait_for(self._encoder.wait(), 5)
            except Exception:
                self._encoder.kill()
                await self._encoder.wait()
        self._encoder = None

    async def _send(self, pcm: bytes):
        """PCM bo'lagini encoder'ga beradi. Encoder yo'q bo'lsa bo'lak tashlanadi
        (vaqt baribir real tezlikda o'tadi, efir tiklangach davom etadi)."""
        if not await self._ensure_encoder():
            return
        try:
            self._encoder.stdin.write(pcm)
            await self._encoder.stdin.drain()
        except (BrokenPipeError, ConnectionResetError):
            await self._encoder.wait()

    # ------------------------------------------------------------ ekrandagi yozuv
    def _write_nowplaying(self):
        if self.current is not None:
            text = f"{CFG.station_name}\n{db.label(self.current)}"
        elif db.count() == 0:
            text = f"{CFG.station_name}\nTez orada..."
        else:
            text = CFG.station_name
        tmp = CFG.nowplaying_file + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, CFG.nowplaying_file)  # atomik: ffmpeg yarim faylni o'qimaydi

    # ------------------------------------------------------------ tanlash
    def _pick(self):
        while self.queue:
            row = db.get(self.queue.popleft())
            if row:
                return row
        ids = db.ids_for_mode(self.mode)
        if not ids:
            return None
        fresh = [i for i in ids if i not in self.recent] or ids
        return db.get(random.choice(fresh))

    def upcoming(self):
        return [r for r in (db.get(i) for i in self.queue) if r]

    # ------------------------------------------------------------ boshqaruv
    def skip(self):
        if self._decoder and self._decoder.returncode is None:
            self._decoder.kill()

    def play_now(self, track_id: int):
        self.queue.appendleft(track_id)
        self.skip()

    def enqueue(self, track_id: int):
        self.queue.append(track_id)

    def set_mode(self, mode: str):
        self.mode = mode

    def set_enabled(self, on: bool):
        self.enabled = on
        if not on:
            self.skip()
        self._wake.set()

    def elapsed(self):
        return int(time.monotonic() - self.started_at) if self.current else 0

    # ------------------------------------------------------------ asosiy sikl
    async def run(self):
        if not CFG.rtmp_url:
            # Bot ishlashda davom etadi (qo'shiq qo'shish mumkin), faqat efir yo'q
            log.error("RTMP_URL .env faylida ko'rsatilmagan — efir o'chiq. Kalitni qo'shib, qayta ishga tushiring.")
            return
        while True:
            if not self.enabled:
                self.current = None
                await self._stop_encoder()
                self._wake.clear()
                await self._wake.wait()
                continue

            track = self._pick()
            if track is None:
                self.current = None
                self._write_nowplaying()
                await self._send(bytes(BYTES_PER_SEC // 2))  # 0.5 s jimjitlik
                await asyncio.sleep(0.5)
                continue

            if not os.path.exists(track["path"]):
                log.warning("Fayl topilmadi, o'chirildi: %s", track["path"])
                db.delete(track["id"])
                continue

            await self._play(track)

    async def _play(self, track):
        self.current = track
        self.started_at = time.monotonic()
        self.recent.append(track["id"])
        self._write_nowplaying()
        log.info("Efirda: %s", db.label(track))

        self._decoder = await asyncio.create_subprocess_exec(
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-re", "-i", track["path"],
            "-vn", "-af", "aresample=async=1",
            "-f", "s16le", "-ar", str(SAMPLE_RATE), "-ac", str(CHANNELS), "pipe:1",
            stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE,
            stderr=self._log_fh,
        )
        try:
            while True:
                chunk = await self._decoder.stdout.read(CHUNK)
                if not chunk:
                    break
                await self._send(chunk)
        finally:
            if self._decoder.returncode is None:
                self._decoder.kill()
            await self._decoder.wait()
            db.inc_plays(track["id"])
            self.current = None
