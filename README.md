# Telegram 24/7 Radio

Telegram kanal jonli efirida qo'shiqlarni to'xtovsiz qo'yib turadi. Boshqaruv admin bot orqali.

- Qo'shiqlar orasida efir uzilmaydi (bitta doimiy RTMP ulanish)
- Ekranda: radio nomi + "hozir efirda" qo'shiq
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

## 4. Qo'shiq qo'shish

- **Bot orqali:** audio faylni botga yuboring, izohiga tilni yozing (`uz`, `ru`, `tr`, `en`). Bot orqali 20 MB gacha fayl yuklanadi.
- **Ko'p fayl birdan:** fayllarni `music/uz/`, `music/ru/`... papkalariga tashlang (masalan, `scp` yoki `rsync` bilan), so'ng botga `/scan` yuboring. Papka nomiga qarab til avtomatik belgilanadi. Fayl nomi `Ijrochi - Qo'shiq.mp3` ko'rinishida bo'lsa, nomi to'g'ri o'qiladi.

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
- **Sifat:** `.env` da `VIDEO_BITRATE=700k`, `AUDIO_BITRATE=160k`, `FPS=15`. Radio uchun shu yetarli. Server taxminan 1 Mbit/s yuklaydi va CPU'ning bir qismini band qiladi.
- **Xatolar:** ffmpeg xabarlari `ffmpeg.log` faylida yoziladi.

## Muhim

Efir ommaviy bo'lgani uchun, qo'shiqlarni efirga qo'yish huquqi bo'lishi kerak. Litsenziyasiz musiqa kanalga shikoyat tushishiga olib kelishi mumkin.
