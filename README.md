# Tartib AI

Telegram orqali shaxsiy reja va sarf-xarajatlarni yozib boring. Bot o‘zbekcha matn va ovozli xabarlarni qabul qiladi. Ovoz kompyuterda matnga aylantiriladi. Alohida AI kaliti kerak emas.

## Ishga tushirish

### Windows

1. GitHub’da **Code → Download ZIP** ni tanlab arxivni oching yoki Git orqali repozitoriyni klonlang.
2. Python 3.11 yoki yangiroq x64 versiyasini o‘rnating. Ovoz funksiyasi Windows va Python 3.14 bilan tekshirilgan.
3. Loyiha papkasida PowerShell ochib, quyidagi buyruqlarni bir marta bajaring. Oxirgi buyruq o‘zbekcha ovoz modelini yuklaydi (taxminan 49 MB).

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-voice.txt
.\.venv\Scripts\python.exe -X utf8 bot.py --prepare-voice
```

4. Telegramda [@BotFather](https://t.me/BotFather) orqali /newbot bilan token oling yoki mavjud bot tokenidan foydalaning.
5. **Start Tartib AI.cmd** faylini oching, tokenni alohida oynaga joylang va **Ishga tushirish** tugmasini bosing.
6. Telegramda botingizga /start yuboring. Tekshirish uchun bir-ikki daqiqa keyingi vaqtga eslatma yozing.

Faqat matnli rejim uchun virtual muhit va modelni o‘rnatish bosqichini o‘tkazib yuborishingiz mumkin. Python x64 o‘rnatilgan bo‘lsa, ishga tushirgich uni topishga urinadi.

### Linux yoki server

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-voice.txt
.venv/bin/python bot.py --prepare-voice
.venv/bin/python bot.py
```

Token terminalda yashirin kiritiladi. Serverda dastur uni BOT_TOKEN muhit o‘zgaruvchisidan ham oladi.

Bot vaqti kelgan eslatmalarni yuborishi uchun internetga ulangan kompyuter yoki serverda jarayon ishlab turishi kerak. Bitta token bilan bir vaqtda bitta nusxani ishlating. Rejalar va xarajatlar mahalliy tartib.sqlite3 bazasiga yoziladi. Qayta ishga tushirilganda shu bazadan tiklanadi.

## Qanday ishlaydi

Telegramdagi menyudan **Eslatma**, **Xarajat**, **Rejalar**, **Hamyon** yoki hisobot davrini tanlang. Matn yoki ovozli xabardan vaqt, summa va tafsilotlar ajratiladi. Kerakli ma’lumot yetishmasa, bot yozuvni vaqtincha saqlaydi va keyingi xabarda so‘raydi. Ovozli xabarlar kompyuterda [Vosk’ning o‘zbekcha modeli](https://alphacephei.com/vosk/models.html) bilan matnga aylantiriladi. Hamyon xarajatlarni toifalarga ajratib, jami va ulushlarini hisoblaydi.

## Telegramdagi ko‘rinishi

| Ovozli xabar va menyu | Hamyon hisoboti |
| --- | --- |
| ![Tartib AI ovozli xabarni matnga aylantiryapti](docs/screenshots/ovoz-va-menyu.png) | ![Tartib AI hamyonda jami va toifalarni ko‘rsatyapti](docs/screenshots/hamyon.png) |

## Kundalik foydalanish

| Siz yozasiz | Bot bajaradi |
|---|---|
| Ertaga onamga qo‘ng‘iroq qilish | Soatni so‘raydi. Keyingi xabarda 10:30 deb yozsangiz, ertaga shu paytda eslatadi. |
| Har kuni soat sakkizda mashq qilish | Har kuni 08:00 da xabar yuboradi. |
| Kecha 13:00 da tushlikka 35 ming sarfladim | Kechagi ovqat xarajatiga 35 000 so‘m qo‘shadi. |
| /xarajat 09:00 metro | Summani so‘raydi. |
| /vazifa 19:00 internet uchun 80 ming to‘lash | To‘lov uchun eslatma yaratadi. |
| /hisobot, /hafta, /oy | Tanlangan davr uchun jami summa, yozuvlar soni, toifalar va foizlar. |
| /hamyon | Bugungi jami xarajat va oxirgi 10 ta yozuv. |
| /reja | Yaqin 20 ta eslatma, vaqti va raqami. |
| /ochir 3 | Shaxsiy ro‘yxatdagi 3-raqamli eslatmani o‘chiradi. |
| /bekor | Tugallanmagan yozuvni yopadi. |

Bir xabarda 20 tagacha yozuv yuborish mumkin. Har bir yozuvni yangi satr yoki nuqtali vergul bilan ajrating. Soat Toshkent bo‘yicha (UTC+5). Sana berilmagan eslatmaning vaqti o‘tgan bo‘lsa, bot uni ertaga belgilab, tasdiqda sanani ko‘rsatadi. Sana uchun bugun, ertaga, kecha, takrorlash uchun har kuni ishlating. Aniq vaqtni 24 soatlik HH:MM formatida yozish eng ishonchli usul. Summalar so‘mda, masalan 35000, 35 000 so‘m yoki 35 ming. Xarajat turini nomdagi kalit so‘zlardan aniqlaydi, tanilmaganlarini “Boshqa”ga kiritadi.

Soat yoki summa yetishmasa, bot shu ma’lumotni keyingi xabarda so‘raydi. Masalan, “Metroga pul sarfladim” → “08:30” → “4 ming”. Yangi yozuvni darhol boshlash uchun /vazifa yoki /xarajat bilan boshlang.

## Bir xabarda ko‘p yozuv va ovoz

- “Bugun 12:00 tushlik 35 ming va taksi 15 ming” ikkita xarajat bo‘lib yoziladi.
- “Ertaga 09:00 imtihon, 15:00 dars” ikkita eslatma yaratadi.
- Telegram mikrofonidan “Soat o‘n ikkida tushlikka o‘ttiz besh ming, taksiga o‘n besh ming sarfladim” deb aytishingiz mumkin. Bot eshitgan matnni va saqlangan yozuvlarni javobda ko‘rsatadi.
- Ovozli xabar 90 soniya va 5 MB gacha. Soat aytilmasa bot navbati bilan so‘raydi. Barcha qolgan yozuvlar bir vaqtda bo‘lsa, “Hammasi 18:30” deb javob bering.
