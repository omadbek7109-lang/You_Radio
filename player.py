"""Efir dvigateli (kliplar + qo'shiqlar).

Sxema:
  DECODER (har bir trek uchun alohida ffmpeg)
      klip  -> o'z videosi (1280x720 ga moslab) + ovozi
      qo'shiq -> fon rasmi + ovozi
      ikkalasi ham XOM video kadr (yuv420p, 25 fps) va XOM audio (PCM) chiqaradi
        │  Python: har 1 kadr uchun aynan 1764 audio namuna (25 fps × 1764 = 44100 Hz),
        │  shuning uchun ovoz va video hech qachon bir-biridan qochmaydi
        ▼
  ENCODER (doimiy bitta ffmpeg) -> "hozir efirda" yozuvi -> H.264/AAC -> Telegram RTMP
Encoder treklar orasida uzilmaydi, shuning uchun efir ham uzilmaydi.
"""
import asyncio
import logging
import os
import random
import subprocess
import time
from collections import deque

import db
from config import CFG

log = logging.getLogger("radio")

FPS = 25
SAMPLE_RATE = 44100
AUDIO_PER_FRAME = SAMPLE_RATE // FPS * 4          # 1764 namuna × 2 kanal × 2 bayt
W, H = (int(x) for x in CFG.video_size.split("x"))
FRAME_SIZE = W * H * 3 // 2                        # yuv420p
SILENCE = bytes(AUDIO_PER_FRAME)


def _bg_input_args():
    if os.path.exists(CFG.background):
        return ["-re", "-loop", "1", "-framerate", str(FPS), "-i", CFG.background]
    return ["-re", "-f", "lavfi", "-i", f"color=c=0x14142b:s={W}x{H}:r={FPS}"]


FIT = (f"scale={W}:{H}:force_original_aspect_ratio=decrease,"
       f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:black,setsar=1,fps={FPS},format=yuv420p")
FILL = (f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
        f"setsar=1,fps={FPS},format=yuv420p")
AUDIO_FMT = f"aresample={SAMPLE_RATE},aformat=sample_fmts=s16:channel_layouts=stereo"


def _render_bg_frame() -> bytes:
    args = [a for a in _bg_input_args() if a != "-re"]
    out = subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", *args, "-vf", FILL,
         "-frames:v", "1", "-f", "rawvideo", "pipe:1"],
        capture_output=True, check=True,
    ).stdout
    return out[:FRAME_SIZE]


COVER_DIR = os.path.join(os.path.dirname(CFG.db_path), "covers")


def _cover_image(track) -> str | None:
    """Qo'shiq ichidagi albom rasmini covers/<id>.jpg ga bir marta chiqarib oladi."""
    os.makedirs(COVER_DIR, exist_ok=True)
    jpg = os.path.join(COVER_DIR, f"{track['id']}.jpg")
    none_mark = jpg + ".none"
    if os.path.exists(jpg):
        return jpg
    if os.path.exists(none_mark):
        return None
    try:
        subprocess.run(
            ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", track["path"],
             "-map", "0:v:0", "-frames:v", "1", "-q:v", "3", jpg],
            capture_output=True, timeout=20)
    except Exception:
        pass
    if os.path.exists(jpg) and os.path.getsize(jpg) > 0:
        return jpg
    open(none_mark, "w").close()
    return None


async def _pipe_reader(fd: int) -> tuple[asyncio.StreamReader, asyncio.BaseTransport]:
    loop = asyncio.get_running_loop()
    reader = asyncio.StreamReader(limit=4 * 1024 * 1024)
    transport, _ = await loop.connect_read_pipe(
        lambda: asyncio.StreamReaderProtocol(reader), os.fdopen(fd, "rb", buffering=0))
    return reader, transport


async def _pipe_writer(fd: int) -> asyncio.StreamWriter:
    loop = asyncio.get_running_loop()
    transport, protocol = await loop.connect_write_pipe(
        lambda: asyncio.streams.FlowControlMixin(loop=loop), os.fdopen(fd, "wb", buffering=0))
    return asyncio.StreamWriter(transport, protocol, None, loop)


async def _read_exact(reader, n):
    try:
        return await reader.readexactly(n)
    except asyncio.IncompleteReadError:
        return None


class Radio:
    def __init__(self):
        self.queue: deque[int] = deque()
        self.mode = CFG.default_mode
        self.enabled = True
        self.current = None
        self.started_at = 0.0
        self.recent: deque[int] = deque(maxlen=25)
        self._enc: asyncio.subprocess.Process | None = None
        self._enc_audio: asyncio.StreamWriter | None = None
        self._enc_started = 0.0
        self._next_enc_start = 0.0
        self._dec: asyncio.subprocess.Process | None = None
        self._wake = asyncio.Event()
        self._log_fh = open(CFG.ffmpeg_log, "ab")
        self._bg_frame = _render_bg_frame()
        self._last_frame = self._bg_frame

    # ================================================================ encoder
    def _encoder_cmd(self, audio_fd: int):
        bar_h = H // 9
        vf = (
            f"[0:v]drawbox=x=0:y=ih-{bar_h}:w=iw:h={bar_h}:color=black@0.55:t=fill,"
            f"drawtext=fontfile='{CFG.font_file}':textfile='{CFG.nowplaying_file}':reload=1:"
            f"expansion=none:fontcolor=white:fontsize={bar_h // 2 - 4}:"
            f"x={W // 40}:y=h-{bar_h}+({bar_h}-text_h)/2[v]"
        )
        vb = int(CFG.video_bitrate.rstrip("k"))
        return [
            "ffmpeg", "-hide_banner", "-loglevel", "warning", "-y",
            # raw kirishlar: formati aniq, probing kerak emas (aks holda kirishlar bir-birini kutib qotadi)
            "-probesize", "32", "-analyzeduration", "0",
            "-thread_queue_size", "64", "-f", "rawvideo", "-pix_fmt", "yuv420p",
            "-s", f"{W}x{H}", "-framerate", str(FPS), "-i", "pipe:0",
            "-probesize", "32", "-analyzeduration", "0",
            "-thread_queue_size", "1024", "-f", "s16le", "-ar", str(SAMPLE_RATE), "-ac", "2",
            "-i", f"pipe:{audio_fd}",
            "-filter_complex", vf, "-map", "[v]", "-map", "1:a",
            "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
            "-r", str(FPS), "-g", str(FPS * 2), "-keyint_min", str(FPS * 2),
            "-b:v", f"{vb}k", "-maxrate", f"{vb}k", "-bufsize", f"{vb * 2}k",
            "-c:a", "aac", "-b:a", CFG.audio_bitrate, "-ar", str(SAMPLE_RATE),
            "-f", "flv", CFG.rtmp_url,
        ]

    def _enc_alive(self):
        return self._enc is not None and self._enc.returncode is None

    async def _ensure_encoder(self) -> bool:
        if self._enc_alive():
            return True
        if self._enc is not None:
            quick = time.monotonic() - self._enc_started < 10
            self._next_enc_start = time.monotonic() + (15 if quick else 3)
            log.warning("Encoder to'xtadi (kod %s), qayta ulanadi.", self._enc.returncode)
            await self._close_encoder_pipes()
            self._enc = None
        if time.monotonic() < self._next_enc_start:
            return False
        self._write_nowplaying()
        a_r, a_w = os.pipe()
        self._enc = await asyncio.create_subprocess_exec(
            *self._encoder_cmd(a_r), stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.DEVNULL, stderr=self._log_fh, pass_fds=(a_r,),
        )
        os.close(a_r)
        self._enc_audio = await _pipe_writer(a_w)
        self._enc_started = time.monotonic()
        log.info("Encoder ishga tushdi -> RTMP")
        return True

    async def _close_encoder_pipes(self):
        for w in (self._enc_audio, self._enc.stdin if self._enc else None):
            if w is not None:
                try:
                    w.close()
                except Exception:
                    pass
        self._enc_audio = None

    async def _stop_encoder(self):
        if self._enc_alive():
            await self._close_encoder_pipes()
            try:
                self._enc.terminate()
                await asyncio.wait_for(self._enc.wait(), 5)
            except Exception:
                self._enc.kill()
                await self._enc.wait()
        self._enc = None
        self._enc_audio = None

    async def _send(self, frame: bytes, audio: bytes):
        """1 video kadr + unga mos audio. Encoder yo'q bo'lsa tashlab yuboriladi
        (vaqt baribir real tezlikda o'tadi, efir tiklangach davom etadi)."""
        if not await self._ensure_encoder():
            return
        try:
            self._enc.stdin.write(frame)
            self._enc_audio.write(audio)
            await self._enc.stdin.drain()
            await self._enc_audio.drain()
        except (BrokenPipeError, ConnectionResetError, AttributeError):
            await self._enc.wait()

    # ================================================================ ekrandagi yozuv
    def _write_nowplaying(self):
        if self.current is not None:
            name = db.label(self.current)
            if len(name) > 60:
                name = name[:57] + "..."
            text = f"{CFG.station_name}   |   {name}"
        elif db.count() == 0:
            text = f"{CFG.station_name}   |   Tez orada..."
        else:
            text = CFG.station_name
        tmp = CFG.nowplaying_file + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, CFG.nowplaying_file)

    # ================================================================ tanlash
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

    # ================================================================ boshqaruv
    def skip(self):
        if self._dec and self._dec.returncode is None:
            self._dec.kill()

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

    # ================================================================ asosiy sikl
    async def run(self):
        if not CFG.rtmp_url:
            log.error("RTMP_URL .env faylida yo'q — efir o'chiq. Kalitni qo'shib, qayta ishga tushiring.")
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
                await self._idle(1.0)
                continue
            if not os.path.exists(track["path"]):
                log.warning("Fayl topilmadi, o'chirildi: %s", track["path"])
                db.delete(track["id"])
                continue
            await self._play(track)

    async def _idle(self, seconds: float):
        """Fon + jimjitlik, real vaqt tezligida."""
        start = time.monotonic()
        for i in range(int(seconds * FPS)):
            await self._send(self._bg_frame, SILENCE)
            delay = start + (i + 1) / FPS - time.monotonic()
            if delay > 0:
                await asyncio.sleep(delay)

    def _decoder_cmd(self, track, audio_fd: int | None):
        is_clip = bool(track["has_video"])
        has_audio = bool(track["has_audio"])
        cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-re", "-i", track["path"]]
        if is_clip:
            graph = f"[0:v:0]{FIT}[v]"
        else:
            cmd += _bg_input_args()
            cover = _cover_image(track)
            if cover:
                # fon + o'rtada albom rasmi
                cmd += ["-re", "-loop", "1", "-framerate", str(FPS), "-i", cover]
                ch = int(H * 0.62) // 2 * 2
                graph = (f"[1:v]{FILL}[bg];[2:v]scale=-2:{ch},setsar=1,fps={FPS}[c];"
                         f"[bg][c]overlay=(W-w)/2:(H-h)/2-{H // 18},format=yuv420p[v]")
            else:
                graph = f"[1:v]{FILL}[v]"
        if has_audio:
            graph += f";[0:a:0]{AUDIO_FMT}[a]"
        cmd += ["-filter_complex", graph, "-map", "[v]", "-f", "rawvideo", "pipe:1"]
        if has_audio:
            cmd += ["-map", "[a]", "-f", "s16le", f"pipe:{audio_fd}"]
        return cmd

    async def _play(self, track):
        self.current = track
        self.started_at = time.monotonic()
        self.recent.append(track["id"])
        self._write_nowplaying()
        log.info("Efirda: %s%s", db.label(track), " [klip]" if track["has_video"] else "")

        is_clip = bool(track["has_video"])
        a_reader = a_transport = None
        a_r = a_w = None
        if track["has_audio"]:
            a_r, a_w = os.pipe()
        self._dec = await asyncio.create_subprocess_exec(
            *self._decoder_cmd(track, a_w), stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE, stderr=self._log_fh,
            pass_fds=(a_w,) if a_w is not None else (),
        )
        if a_w is not None:
            os.close(a_w)
            a_reader, a_transport = await _pipe_reader(a_r)

        v_reader = self._dec.stdout
        v_done = a_done = False
        try:
            while True:
                frame = None if v_done else await _read_exact(v_reader, FRAME_SIZE)
                if frame is None:
                    v_done = True
                audio = None if (a_done or a_reader is None) else await _read_exact(a_reader, AUDIO_PER_FRAME)
                if audio is None:
                    a_done = True
                # Trek tugashi: klipda video, qo'shiqda audio tugaganda
                if (is_clip and v_done) or (not is_clip and a_done) or (v_done and a_done):
                    break
                if frame is not None:
                    self._last_frame = frame
                await self._send(frame or self._last_frame, audio or SILENCE)
        finally:
            if self._dec.returncode is None:
                self._dec.kill()
            await self._dec.wait()
            if a_transport is not None:
                a_transport.close()
            db.inc_plays(track["id"])
            self.current = None
