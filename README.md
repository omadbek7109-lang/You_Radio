# Telegram 24/7 Radio

Telegram kanal jonli efirida qo'shiq va kliplarni to'xtovsiz qo'yib turadi. Boshqaruv admin bot orqali.

- **Kliplar** (mp4, mkv, webm...) o'z videosi bilan chiqadi; vertikal kliplar o'rtaga joylanadi
- **Qo'shiqlar** (mp3, m4a...) fon rasmi ustida, ichida albom rasmi bo'lsa — o'rtada albom rasmi
- Pastki qatorda doim: radio nomi | hozir efirda
- Treklar orasida efir uzilmaydi (bitta doimiy RTMP ulanish), ovoz va video sinxron
- Rejimlar: `uz`, `ru`, `tr`, `en`, `mix`
- Navbat bo'sh bo'lsa, rejim bo'yicha tasodifiy qo'shiq (oxirgi 25 tasi takrorlanmaydi)
- RTMP uzilsa, o'zi qayta ulanadi

## 1. Serverga o'rnatish (Ubuntu / Contabo)

```bash
apt update && apt install -y ffmpeg fonts-dejavu-core python3-venv
cd /opt && git clone https://github.com/omadbek7109-lang/You_Radio.git && cd You_Radio
python3 -m venv venv
venv/bin/pip install -r requirements.txt
cp .env.example .env && nano .env
```

Repo private bo'lgani uchun `git clone` login so'raydi. Username o'rniga GitHub login'ingizni, parol o'rniga **Personal access token**ni kiriting. Tokenni GitHub → Settings → Developer settings → Fine-grained tokens bo'limida ochasiz: faqat shu repo uchun, *Contents: Read-only* ruxsati yetarli.

### Yangilash

```bash
cd /opt/You_Radio && git pull && systemctl restart radio
```

## 2. Telegram'da RTMP kalitini olish

1. Kanal → ⋮ → **Jonli efir** → **Boshqa dastur orqali efir (Stream with…)**
2. **Server URL** va **Stream key** ni nusxalang
3. `.env` dagi `RTMP_URL` ga ikkalasini birga yozing:
   `rtmps://dc4-1.rtmp.t.me/s/` + `kalit`
4. Radioni ishga tushiring (3-qadam), so'ng Telegram'da **Efirni boshlash** tugmasini bosing.

Kalitni hech kimga bermang. Agar u tarqalib ketsa, Telegram'da kalitni bekor qilib (Revoke), yangisini oling.

## 3. Ishga tushirish

Sinov uchun:
```bash
venv/bin/python main.py
```

Doimiy ishlashi uchun (server qayta yonsa ham o'zi ishga tushadi):
```bash
cp radio.service /etc/systemd/system/
systemctl daemon-reload && systemctl enable --now radio
journalctl -u radio -f        # loglar
```

## 4. Qo'shiq va klip qo'shish

- **Bot orqali (20 MB gacha):** qo'shiq yoki klipni botga yuboring, izohiga tilni yozing (`uz`, `ru`, `tr`, `en`).
- **Katta kliplar (20 MB dan ortiq):** Telegram botlarga bundan kattasini yuklashga ruxsat bermaydi. Termius'da **SFTP** bo'limini oching, serverga ulaning va fayllarni `/opt/You_Radio/music/uz/` (yoki `ru`, `tr`, `en`) papkasiga yuklang. So'ng botga `/scan` yuboring. Papka nomiga qarab til avtomatik belgilanadi.
- Fayl nomi `Ijrochi - Qo'shiq.mp4` ko'rinishida bo'lsa, ekranda nomi chiroyli chiqadi.

## Bot buyruqlari

| Buyruq | Vazifasi |
|---|---|
| `/now` | Hozir efirda nima ketyapti |
| `/play nom` yoki `/play 12` | Darhol qo'yish |
| `/add nom` | Navbatga qo'shish |
| `/skip` | Keyingisiga o'tish |
| `/queue` | Navbatni ko'rish |
| `/list 2` | Kutubxona (sahifalab) |
| `/find so'z` | Qidirish |
| `/mode uz` | Rejimni almashtirish |
| `/lang 12 ru` | Qo'shiq tilini o'zgartirish |
| `/del 12` | O'chirish |
| `/scan` | `music/` papkasini skanerlash |
| `/on`, `/off` | Efirni yoqish / o'chirish |
| `/stats` | Statistika |

## Sozlash

- **Fon rasmi:** loyiha papkasiga `background.png` (1280x720) qo'ying. Ekrandagi yozuv uning pastki qismiga chiqadi.
- **Sifat:** `.env` da `VIDEO_BITRATE=1500k` (kliplar uchun), `AUDIO_BITRATE=160k`, `VIDEO_SIZE=1280x720`. Server taxminan 2 Mbit/s yuklaydi va bitta CPU yadrosining uchdan bir qismini band qiladi. Server sekinlashsa, `VIDEO_SIZE=854x480` va `VIDEO_BITRATE=900k` qiling.
- **Xatolar:** ffmpeg xabarlari `ffmpeg.log` faylida yoziladi.

## Muhim

Efir ommaviy bo'lgani uchun, qo'shiqlarni efirga qo'yish huquqi bo'lishi kerak. Litsenziyasiz musiqa kanalga shikoyat tushishiga olib kelishi mumkin.
