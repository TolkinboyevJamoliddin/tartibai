"""Tartib AI — shaxsiy Telegram reja va xarajat daftari."""
from concurrent.futures import ThreadPoolExecutor
from getpass import getpass
from functools import lru_cache
from io import BytesIO
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen
from zipfile import ZipFile

TZ = timezone(timedelta(hours=5))
HELP = """Salom! Men Tartib AI. Reja yoki xarajatni yozing yoki ovozli xabar yuboring.

⏰ Ertaga 09:00 da imtihon, 15:00 da dars
🔁 Har kuni soat yetti yarimda mashq
💳 Bugun 12:00 da tushlik 35 ming va taksi 15 ming
💳 09:00 metro 4 ming; 13:00 tushlik 35 ming

Eslatma va xarajatlarni yangi satr yoki nuqtali vergul bilan ham ajrata olasiz. Soat yetishmasa, so‘rayman. Vaqt Toshkent bo‘yicha.

/ochir 3 — 3-raqamli eslatmani o‘chirish
/oy — shu oyning xarajatlari"""

MENU_ROWS = (
    ("➕ Eslatma", "➕ Xarajat"),
    ("📋 Rejalar", "💳 Hamyon"),
    ("📊 Bugun", "📅 7 kun", "🗓 Shu oy"),
    ("ℹ️ Yordam", "✖️ Bekor"),
)
MENU_ACTIONS = dict(zip(
    (label for row in MENU_ROWS for label in row),
    ("/vazifa", "/xarajat", "/reja", "/hamyon", "/hisobot", "/hafta", "/oy", "/help", "/bekor"),
))
MENU = {
    "keyboard": [[{"text": label} for label in row] for row in MENU_ROWS],
    "resize_keyboard": True,
    "is_persistent": True,
    "input_field_placeholder": "Yozing yoki ovozli xabar yuboring",
}
MAX_BATCH = 20
MAX_VOICE_BYTES = 5_000_000
MAX_VOICE_SECONDS = 90
VOICE_MODEL = "vosk-model-small-uz-0.22"
VOICE_MODEL_DIR = Path(__file__).with_name(".voice-model") / VOICE_MODEL

CLOCK = re.compile(
    r"(?<![\d:-])(?:"
    r"(?:soat\s*)?(?P<hour>\d{1,2})\s*:\s*(?P<minute>\d{1,2})(?![\d:.])"
    r"|soat\s*(?P<stated>\d{1,2})(?![\d:])(?:\.(?P<clock_minute>\d{2})(?!\d)|(?!(?:\.\d)))"
    r"|(?P<suffix>\d{1,2})\s*-?\s*da\b"
    r")(?:\s*-?\s*da\b)?", re.I
)
MONEY = re.compile(
    r"(?<![\w.,-])(?P<number>(?:-\s*)?(?:[0-9]{1,3}(?:[ .][0-9]{3})+|[0-9]+(?:[.,][0-9]+)?))"
    r"(?![\d.,]|\s*[:.]\s*\d)\s*"
    r"(?P<scale>million|mln|ming|k)?(?:\s*(?P<currency>so'm|som|sum|uzs))?"
    r"(?:dan|ga|ni)?(?!\w)", re.I
)
SPENDING = re.compile(
    r"\b(?:sarfladi[mkg]|sarflandi|to'ladi[mkg]|ishlatdim|xarajat(?:im|larim)?|"
    r"harajat(?:im|larim)?|sotib\s+oldim)\b"
)
FUTURE_ACTION = re.compile(
    r"\b(?:to'la|to'lash|to'layman|olish|olaman|sotib ol|eslat\w*|sarflash|sarflayman|ajratish|berish)\b"
)
TODAY_OR_PAST = re.compile(r"\b(?:bugun|kecha)\b")
TIME_WORDS = re.compile(r"\b(?:har kuni|ertaga|bugun|kecha|ertalab|kechqurun|kunduzi|tunda)\b", re.I)
CATEGORIES = {
    "Ovqat": ("tushlik", "ovqat", "nonushta", "kechki ovqat", "kafe", "oshxona", "qahva"),
    "Transport": ("taksi", "taxi", "avtobus", "metro", "yo'lkira", "benzin"),
    "Oziq-ovqat": ("bozor", "market", "oziq", "do'kon"),
    "Sog‘liq": ("dori", "shifokor", "klinika"),
    "Ta’lim": ("kitob", "kurs", "ta'lim"),
}


APOSTROPHES = str.maketrans(dict.fromkeys("‘’ʻʼ" + chr(96), "'"))


def normalize(s):
    return s.translate(APOSTROPHES).lower().strip()


HOURS = [
    "nol", "bir", "ikki", "uch", "to'rt", "besh", "olti", "yetti", "sakkiz", "to'qqiz", "o'n",
    "o'n bir", "o'n ikki", "o'n uch", "o'n to'rt", "o'n besh", "o'n olti", "o'n yetti",
    "o'n sakkiz", "o'n to'qqiz", "yigirma", "yigirma bir", "yigirma ikki", "yigirma uch",
]
WORDS = "|".join(sorted(HOURS, key=len, reverse=True))
WRITTEN_CLOCK = re.compile(rf"\b(?:soat\s+(?P<stated>{WORDS})(?:\s*da)?|(?P<suffix>{WORDS})da)\b", re.I)


def clock_matches(raw):
    # Apostrophe normalization keeps character positions in sync with the original.
    normalized = raw.translate(APOSTROPHES)
    matches = [
        (m.start(), m.end(), int(m["hour"] or m["stated"] or m["suffix"]), int(m["minute"] or m["clock_minute"] or 0))
        for m in CLOCK.finditer(normalized)
    ]
    matches.extend(
        (m.start(), m.end(), HOURS.index((m["stated"] or m["suffix"]).lower()), 0)
        for m in WRITTEN_CLOCK.finditer(normalized)
    )
    return sorted(matches)


TENS = ("o'n", "yigirma", "o'ttiz", "qirq", "ellik", "oltmish", "yetmish", "sakson", "to'qson")
NUMBER_VALUES = {word: value for value, word in enumerate(HOURS[:10])}
NUMBER_VALUES.update({word: value * 10 for value, word in enumerate(TENS, start=1)})
NUMBER_VALUES.update(yuz=100, ming=1_000, million=1_000_000)
NUM_WORD = "|".join(NUMBER_VALUES)
SPOKEN_AMOUNT = re.compile(
    rf"\b(?:{NUM_WORD})(?:[ -]+(?:{NUM_WORD}))*(?:\s*(?:so'm|som|sum)(?:ga|ni|dan)?)?\b", re.I
)
MINUTES = {word: value for word, value in NUMBER_VALUES.items() if value < 60}
MINUTES.update({
    f"{word} {unit}": value + unit_value
    for word, value in NUMBER_VALUES.items() if 10 <= value < 60
    for unit, unit_value in NUMBER_VALUES.items() if 0 < unit_value < 10
})
MINUTES["yarim"] = 30
MINUTE_WORDS = "|".join(sorted(MINUTES, key=len, reverse=True))
SPOKEN_CLOCK = re.compile(
    rf"\bsoat\s+(?P<hour>\d{{1,2}}|{WORDS})\s+(?P<minute>{MINUTE_WORDS}|\d{{1,2}})"
    rf"(?:\s*-?\s*da\b|\s+daqiqa(?:da)?\b|\b(?![ -]+(?:{NUM_WORD}|so'm)\b))", re.I
)
CYRILLIC = dict(zip(
    "абвгдезийклмнопрстуфхчшъэюяўқғҳжёцщьы",
    ("a", "b", "v", "g", "d", "e", "z", "i", "y", "k", "l", "m", "n", "o", "p", "r", "s", "t",
     "u", "f", "x", "ch", "sh", "'", "e", "yu", "ya", "o'", "q", "g'", "h", "j", "yo", "ts", "sh", "", "i"),
))
CYRILLIC_TABLE = str.maketrans(CYRILLIC | {char.upper(): latin.capitalize() for char, latin in CYRILLIC.items()})


def number_from_words(words):
    total = group = 0
    for word in words:
        value = NUMBER_VALUES[word]
        if value >= 1_000:
            total += (group or 1) * value
            group = 0
        elif value == 100:
            group = (group or 1) * value
        else:
            group += value
    return total + group


def prepare_text(raw, *, standalone_amount=False):
    text = raw.translate(CYRILLIC_TABLE).translate(APOSTROPHES)
    def replace_clock(match):
        hour, minute = match["hour"].lower(), match["minute"].lower()
        hour = int(hour) if hour.isdecimal() else HOURS.index(hour)
        minute = int(minute) if minute.isdecimal() else MINUTES[minute]
        return f"{hour:02}:{minute:02}"

    text = SPOKEN_CLOCK.sub(replace_clock, text)
    # Leave the written hour intact when a sentence has a time without minutes.
    clocks = clock_matches(text)

    def replace_amount(match):
        if any(match.start() < end and start < match.end() for start, end, _, _ in clocks):
            return match[0]
        words = match[0].lower().replace("-", " ").split()
        has_currency = words[-1] not in NUMBER_VALUES
        if has_currency:
            words.pop()
        elif not ({"ming", "million"} & set(words)) and not standalone_amount:
            return match[0]
        if words and words[0] in ("ming", "million") and text[:match.start()].rstrip()[-1:].isdigit():
            return match[0]
        return f"{number_from_words(words)} so'm"

    return SPOKEN_AMOUNT.sub(replace_amount, text)


BATCH_BREAK = re.compile(r"[;\n]+")
SOFT_BREAK = re.compile(r",\s+|(?<!\d)[.!?]\s+|\s+(?:va|keyin|hamda)\s+", re.I)
DATE_WORD = re.compile(r"\b(?:bugun|kecha|ertaga)\b", re.I)
TRAILING_TIME_WORDS = re.compile(r"\b(?:(?:har kuni|bugun|ertaga|kecha|ertalab|kechqurun|kunduzi|tunda)\s*)+$", re.I)


def split_clock_entries(text):
    times = clock_matches(text)
    if len(times) < 2:
        return [text]
    first_start, _, _, _ = times[0]
    start_words = text[:first_start].strip()
    time_first = not start_words or not TRAILING_TIME_WORDS.sub("", start_words).strip()
    breaks = []
    for previous, current in zip(times, times[1:]):
        between = text[previous[1]:current[0]]
        modifiers = TRAILING_TIME_WORDS.search(between)
        if time_first or modifiers:
            breaks.append(previous[1] + modifiers.start() if modifiers else current[0])
        else:
            breaks.append(previous[1])
    chunks = [text[left:right].strip(" ,.!?") for left, right in zip([0, *breaks], [*breaks, len(text)])]
    return chunks if all(chunks) else [text]


def amount_value(amount):
    value = amount["number"].replace(" ", "")
    if re.fullmatch(r"-?[0-9]{1,3}(?:\.[0-9]{3})+", value):
        value = value.replace(".", "")
    scale = (amount["scale"] or "").lower()
    factor = {"k": 1_000, "ming": 1_000, "mln": 1_000_000, "million": 1_000_000}.get(scale, 1)
    return Decimal(value.replace(",", ".")) * factor


def category_for(text):
    return next((name for name, words in CATEGORIES.items() if any(word in text for word in words)), "Boshqa")


def expense_parts(text, *, explicit=False):
    times = clock_matches(text)
    if len(times) > 1 or (FUTURE_ACTION.search(normalize(text)) and not explicit):
        return [text]
    work = text
    time_prefix = date = ""
    if times:
        start, end, _, _ = times[0]
        time_prefix = work[start:end] + " "
        work = work[:start] + " " + work[end:]
    if match := DATE_WORD.search(work):
        date = match[0] + " "
        work = work[:match.start()] + " " + work[match.end():]
    amounts = list(MONEY.finditer(work))
    marked = [item for item in amounts if item["scale"] or item["currency"]]
    likely = [item for item in amounts if item in marked or abs(amount_value(item)) >= 1_000]
    normalized = normalize(work)
    if explicit or SPENDING.search(normalized):
        candidates = likely if len(likely) >= 2 else amounts
    elif marked or category_for(normalized) != "Boshqa":
        candidates = likely
    else:
        return [text]
    if len(candidates) < 2:
        return [text]

    parts = [part.strip(" ,.!?") for part in SOFT_BREAK.split(work) if part.strip(" ,.!?")]
    if len(parts) != len(candidates) or not all(MONEY.search(part) for part in parts):
        ends = [item.end() for item in candidates[:-1]]
        parts = [work[left:right].strip(" ,.!?") for left, right in zip([0, *ends], [*ends, len(work)])]
    return [f"/xarajat {date}{time_prefix}{part}" for part in parts]


def split_entries(raw):
    # An explicit entry mode applies to all lines in the same message.
    mode_match = re.match(r"(/vazifa|/xarajat)\b\s*", raw, re.I)
    mode = mode_match[1].lower() if mode_match else ""
    body = raw[mode_match.end():] if mode_match else raw
    entries = []
    for group in (part.strip() for part in BATCH_BREAK.split(body) if part.strip()):
        natural = [part.strip(" ,.!?") for part in SOFT_BREAK.split(group) if part.strip(" ,.!?")]
        clocks = [len(clock_matches(part)) for part in natural]
        if len(natural) > 1 and all(clocks):
            pieces = natural
        elif sum(clocks) > 1:
            pieces = split_clock_entries(group)
        else:
            pieces = [group]
        shared_date = None
        daily = bool(re.search(r"\bhar kuni\b", pieces[0], re.I))
        for piece in pieces:
            if explicit_date := DATE_WORD.search(piece):
                shared_date = explicit_date[0]
            elif shared_date:
                piece = f"{shared_date} {piece}"
            if daily and not explicit_date and not re.search(r"\bhar kuni\b", piece, re.I):
                piece = f"Har kuni {piece}"
            parts = expense_parts(piece, explicit=mode == "/xarajat") if mode != "/vazifa" else [piece]
            entries.extend(part if part.startswith("/") or not mode else f"{mode} {part}" for part in parts)
    return entries or [raw]


def save_draft(db, chat, body, wanted):
    db.execute("INSERT OR REPLACE INTO drafts(chat,body,wanted) VALUES(?,?,?)", (chat, body, wanted))


def get_draft(db, chat):
    return db.execute("SELECT body,wanted FROM drafts WHERE chat=?", (chat,)).fetchone()


def clear_draft(db, chat):
    db.execute("DELETE FROM drafts WHERE chat=?", (chat,))


def batch_result(results, pending):
    lines = [result[:165] for result in results]
    if pending:
        body, _, prompt = pending[0]
        preview = " ".join(body.removeprefix("/xarajat ").removeprefix("/vazifa ").split())[:110]
        lines.extend(("", f"📝 To‘ldirish kerak · {len(pending)} ta", f"«{preview}»", prompt))
    return "\n".join(lines).strip()


def apply_entries(db, chat, entries, now):
    clear_draft(db, chat)
    results, pending = [], []
    for entry in entries:
        result = reply_one(db, chat, entry, now)
        if draft := get_draft(db, chat):
            pending.append([*draft, result])
            clear_draft(db, chat)
        else:
            results.append(result)
    if pending:
        save_draft(db, chat, json.dumps(pending, ensure_ascii=False), "batch")
    return batch_result(results, pending)


def reply(db, chat, raw, now):
    raw = MENU_ACTIONS.get(raw.strip(), raw.strip())
    if raw in ("/vazifa", "/xarajat"):
        save_draft(db, chat, raw, "entry")
        example = "Ertaga 09:00 imtihon, 15:00 dars" if raw == "/vazifa" else "12:00 tushlik 35 ming va taksi 15 ming"
        return f"Matn yozing yoki mikrofon orqali ayting.\nMasalan, {example}."
    if raw.startswith("/") and not re.match(r"/(?:vazifa|xarajat)\b", raw, re.I):
        return reply_one(db, chat, raw, now)
    if len(raw) > 3000:
        return "Xabar juda uzun. Uni qismlarga bo‘lib yuboring."
    draft = get_draft(db, chat)
    pending = None
    if draft and draft[1] == "batch" and not raw.startswith("/"):
        pending = json.loads(draft[0])
        draft = pending[0][:2]

    raw = prepare_text(raw, standalone_amount=bool(draft and draft[1] == "amount"))
    if draft and draft[1] == "entry" and not raw.startswith("/"):
        raw = f"{draft[0]} {raw}"
    if pending:
        shared_time = re.match(r"^(?:hammasi(?:ga)?|barchasi(?:ga)?)\s+(.+)$", raw, re.I)
        if shared_time and len(clock_matches(shared_time[1])) == 1 and all(item[1] == "time" for item in pending):
            time_text = shared_time[1]
            entries = [
                f"{DATE_WORD.sub('', body) if DATE_WORD.search(time_text) else body} {time_text}"
                for body, _, _ in pending
            ]
            return apply_entries(db, chat, entries, now)
        body, wanted, _ = pending.pop(0)
        save_draft(db, chat, body, wanted)
        result = reply_one(db, chat, raw, now)
        if remaining := get_draft(db, chat):
            pending.insert(0, [*remaining, result])
            result = ""
        if pending:
            save_draft(db, chat, json.dumps(pending, ensure_ascii=False), "batch")
        return batch_result([result] if result else [], pending)

    entries = split_entries(raw)
    if len(entries) > 1 and draft and draft[1] == "amount" and not raw.startswith("/"):
        entries = split_entries(f"{draft[0]} {raw}")
    if len(entries) > MAX_BATCH:
        return f"Bir xabarda {MAX_BATCH} tagacha yozuv yuboring."
    if len(entries) > 1:
        return apply_entries(db, chat, entries, now)
    return reply_one(db, chat, entries[0], now)


def connect(path):
    db = sqlite3.connect(path)
    db.executescript("""
    CREATE TABLE IF NOT EXISTS drafts(chat INTEGER PRIMARY KEY, body TEXT, wanted TEXT);
    CREATE TABLE IF NOT EXISTS jobs(id INTEGER PRIMARY KEY, chat INTEGER, body TEXT, due INTEGER, daily INTEGER);
    CREATE TABLE IF NOT EXISTS expenses(chat INTEGER, body TEXT, at INTEGER, amount INTEGER, category TEXT);
    CREATE INDEX IF NOT EXISTS expense_lookup ON expenses(chat, at);
    CREATE TABLE IF NOT EXISTS outbox(id INTEGER PRIMARY KEY, chat INTEGER, body TEXT, retry INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS voice_queue(
        update_id INTEGER PRIMARY KEY, chat INTEGER NOT NULL, file_id TEXT NOT NULL, received INTEGER NOT NULL, raw_text TEXT
    );
    CREATE TABLE IF NOT EXISTS cursor_state(id INTEGER PRIMARY KEY CHECK(id=1), offset INTEGER);
    INSERT OR IGNORE INTO cursor_state VALUES(1,0);
    """)
    with db:
        if "wanted" not in {column[1] for column in db.execute("PRAGMA table_info(drafts)")}:
            db.execute("ALTER TABLE drafts ADD COLUMN wanted TEXT")
        if "raw_text" not in {column[1] for column in db.execute("PRAGMA table_info(voice_queue)")}:
            db.execute("ALTER TABLE voice_queue ADD COLUMN raw_text TEXT")
        db.execute("CREATE INDEX IF NOT EXISTS voice_chat_lookup ON voice_queue(chat,update_id)")
    return db


def fmt(n):
    return f"{n:,}".replace(",", " ")


def report(db, chat, now, cmd):
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if cmd == "/hafta":
        start -= timedelta(days=6)
    if cmd == "/oy":
        start = start.replace(day=1)
    rows = db.execute("""SELECT category,sum(amount),count(*) FROM expenses
        WHERE chat=? AND at BETWEEN ? AND ? GROUP BY category ORDER BY sum(amount) DESC,category""",
        (chat, int(start.timestamp()), int(now.timestamp()))).fetchall()
    if not rows:
        return "Bu davrda xarajat yozilmagan."
    total = sum(r[1] for r in rows)
    return "\n".join([f"💳 {start:%d.%m}–{now:%d.%m} · {sum(r[2] for r in rows)} ta xarajat",
        f"Jami {fmt(total)} so‘m", *[f"{cat} · {fmt(n)} so‘m ({n/total:.0%})" for cat,n,_ in rows]])


def wallet(db, chat, now):
    summary = report(db, chat, now, "/hisobot")
    rows = db.execute(
        """SELECT body, at, amount, category FROM expenses
           WHERE chat=? AND at<=? ORDER BY at DESC, rowid DESC LIMIT 10""",
        (chat, int(now.timestamp())),
    )
    entries = [
        f"{datetime.fromtimestamp(at, TZ):%d.%m %H:%M} · {fmt(amount)} so‘m · {category}"
        + (f" · {' '.join(body.split())[:100]}" if body else "")
        for body, at, amount, category in rows
    ]
    return "\n".join([summary, "", "Oxirgi xarajatlar", *entries]) if entries else summary


def reply_one(db, chat, raw, now):
    raw = raw.strip()
    s = normalize(raw)
    cmd = s.split(maxsplit=1)[0] if s else ""
    if cmd in ("/start", "/help"):
        return HELP
    if cmd == "/bekor":
        db.execute("DELETE FROM drafts WHERE chat=?", (chat,))
        return "Tugallanmagan yozuv bekor qilindi."
    if cmd in ("/hisobot", "/hafta", "/oy"):
        return report(db, chat, now, cmd)
    if cmd == "/hamyon":
        return wallet(db, chat, now)
    if cmd == "/reja":
        rows = db.execute(
            "SELECT id,body,due,daily FROM jobs WHERE chat=? ORDER BY due,id LIMIT 20", (chat,)
        )
        return "\n".join(
            f"#{idx} · {datetime.fromtimestamp(due, TZ):%d.%m %H:%M} · {body[:100]}"
            + (" 🔁" if daily else "")
            for idx, body, due, daily in rows
        ) or "Hozircha rejangiz bo‘sh."
    if cmd == "/ochir":
        parts = s.split()
        if len(parts) != 2 or not re.fullmatch(r"[0-9]{1,16}", parts[1]):
            return "Masalan, /ochir 3"
        count = db.execute("DELETE FROM jobs WHERE id=? AND chat=?", (parts[1], chat)).rowcount
        return "Eslatma o‘chirildi." if count else "Bunday eslatma topilmadi."
    if cmd.startswith("/") and cmd not in ("/vazifa", "/xarajat"):
        return HELP
    if not raw:
        return "Reja yoki xarajatingizni matn bilan yozing."

    def ask(prompt, keep, wanted):
        save_draft(db, chat, keep, wanted)
        return prompt

    draft = get_draft(db, chat)
    if draft and not cmd.startswith("/"):
        previous, wanted = draft
        times = clock_matches(raw)
        if (wanted == "time" or (wanted is None and not clock_matches(previous))) and s in HOURS:
            raw = f"soat {s}"
            times = clock_matches(raw)
        if (wanted == "time" or (wanted is None and not clock_matches(previous))) and re.fullmatch(r"[0-9]{1,2}", s):
            raw = f"soat {s}"
            times = clock_matches(raw)
        if wanted == "time" and not times:
            return "Soatni ham yozing. Masalan, 14:30."
        if wanted == "time":
            if re.search(r"\b(?:bugun|ertaga|kecha)\b", s):
                previous = re.sub(r"\b(?:bugun|ertaga|kecha)\b", "", previous, flags=re.I)
            raw = f"{previous} {raw}".strip()
        elif wanted == "amount":
            if not MONEY.search(s) or times:
                return "Summani yozing. Masalan, 35 ming."
            raw = f"{previous} {raw}"
        elif wanted == "body" and times:
            raw = f"/vazifa {raw}"
        else:
            raw = f"{previous} {raw}"
    if len(raw) > 3000:
        return "Yozuv juda uzun. /bekor bosing va qisqaroq yozing."

    s = normalize(raw)
    times = clock_matches(raw)
    if not times:
        return ask("Soat nechada? Masalan, 14:30 deb yozing.", raw, "time")
    if len(times) > 1:
        if not draft or cmd.startswith("/"):
            db.execute("DELETE FROM drafts WHERE chat=?", (chat,))
        return "Bir nechta vaqt topildi. Har bir yozuvni o‘z vaqti bilan alohida yuboring."
    start, end, hour, minute = times[0]
    without_clock = (raw[:start] + " " + raw[end:]).strip()
    if hour > 23 or minute > 59:
        return ask("Vaqtni 00:00–23:59 oralig‘ida yozing.", without_clock, "time")
    if re.search(r"\b(?:kechqurun|kunduzi)\b", s) and 1 <= hour < 12:
        hour += 12

    body = TIME_WORDS.sub(" ", without_clock)
    body = re.sub(r"^\s*/(?:vazifa|xarajat)\b", "", body, flags=re.I)
    body = " ".join(body.split()).strip(" ,.")
    normalized_body = normalize(body)
    amounts = list(MONEY.finditer(body.translate(APOSTROPHES)))
    marked = [amount for amount in amounts if amount["scale"] or amount["currency"]]
    category = category_for(normalized_body)
    numeric_expense = category != "Boshqa" and any(abs(amount_value(amount)) >= 1_000 for amount in amounts)
    spending = bool(re.match(r"/xarajat\b", s)) or (
        not re.match(r"/vazifa\b", s)
        and (SPENDING.search(normalized_body)
             or ((marked or numeric_expense or (amounts and re.search(r"\b(?:oldim|ketdi)\b", normalized_body)))
                 and not FUTURE_ACTION.search(normalized_body)))
    )

    due = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    day = re.search(r"\b(?:ertaga|kecha|bugun)\b", s)
    if day:
        due += timedelta(days={"ertaga": 1, "kecha": -1, "bugun": 0}[day[0]])

    if spending:
        if due > now:
            return ask(
                "Bu vaqt kelajakda. Xarajat qachon bo‘ldi? Masalan, kecha 19:30.",
                f"/xarajat {body}", "time",
            )
        candidates = marked or amounts
        prefix = f"/xarajat {'kecha ' if day and day[0] == 'kecha' else ''}{hour:02}:{minute:02}"
        if not candidates:
            return ask("Necha so‘m sarfladingiz? Masalan, 35 ming.", f"{prefix} {body}", "amount")
        if len(candidates) > 1:
            return "Bir nechta summa topildi. Har bir xarajatni alohida yuboring."
        amount = candidates[0]
        total = amount_value(amount)
        if total <= 0 or total > 10**12 or total != int(total):
            description = body[:amount.start()] + " " + body[amount.end():]
            return ask("Butun so‘mda musbat summa yozing.", f"{prefix} {description}", "amount")
        db.execute("INSERT INTO expenses VALUES(?,?,?,?,?)", (chat, body, int(due.timestamp()), int(total), category))
        result = f"✅ {due:%d.%m %H:%M} · {category} · {fmt(int(total))} so‘m yozildi."
    else:
        daily = bool(re.search(r"\bhar kuni\b", s))
        if due < now.replace(second=0, microsecond=0):
            if TODAY_OR_PAST.search(s):
                keep = f"/vazifa {'har kuni ' if daily else ''}{body}"
                return ask("Bu vaqt o‘tgan. Kelgusi vaqtni yozing.", keep, "time")
            due += timedelta(days=1)
        if not body:
            keep = re.sub(r"^/vazifa\b\s*", "", raw, flags=re.I)
            return ask("Bu vaqtda nimani eslatay?", f"/vazifa {keep}", "body")
        idx = db.execute(
            "INSERT INTO jobs(chat,body,due,daily) VALUES(?,?,?,?)",
            (chat, body, int(due.timestamp()), int(daily)),
        ).lastrowid
        result = f"⏰ #{idx} · {due:%d.%m %H:%M} · {body}" + (" · har kuni" if daily else "")
    db.execute("DELETE FROM drafts WHERE chat=?", (chat,))
    return result


def schedule(db, now):
    with db:
        for idx,chat,body,due,daily in db.execute("SELECT * FROM jobs WHERE due<=? ORDER BY due",(now,)).fetchall():
            db.execute("INSERT INTO outbox(chat,body) VALUES(?,?)",(chat,"⏰ Eslatma: "+body))
            if daily:
                db.execute("UPDATE jobs SET due=? WHERE id=?", (due+86400*((now-due)//86400+1),idx))
            else:
                db.execute("DELETE FROM jobs WHERE id=?", (idx,))


TOKEN_FORMAT = re.compile(r"[0-9]+:[A-Za-z0-9_-]+")
TOKEN_DIALOG = r'''
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName PresentationFramework
[xml]$layout = @"
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
        Title="Tartib AI" Width="440" SizeToContent="Height" ResizeMode="NoResize"
        WindowStartupLocation="CenterScreen" Topmost="True">
  <StackPanel Margin="20">
    <TextBlock FontSize="16" FontWeight="SemiBold" Text="BotFather tokenini kiriting"/>
    <TextBlock Margin="0,8,0,12" Text="Tokenni Ctrl+V bilan joylang. Belgilar yashirin ko'rinadi."/>
    <PasswordBox Name="TokenField" Padding="7" FontSize="15"/>
    <TextBlock Name="StatusText" Foreground="Firebrick" Margin="0,6,0,4"/>
    <StackPanel Orientation="Horizontal" HorizontalAlignment="Right">
      <Button Name="StartButton" Content="Ishga tushirish" IsDefault="True" Padding="12,6"/>
      <Button Content="Bekor qilish" IsCancel="True" Margin="8,0,0,0" Padding="12,6"/>
    </StackPanel>
  </StackPanel>
</Window>
"@
$window = [Windows.Markup.XamlReader]::Load([System.Xml.XmlNodeReader]::new($layout))
$field = $window.FindName('TokenField')
$status = $window.FindName('StatusText')
$window.Add_ContentRendered({ [void]$field.Focus() })
$window.FindName('StartButton').Add_Click({
    if ($field.Password.Trim() -cnotmatch '^[0-9]+:[A-Za-z0-9_-]+$') {
        $status.Text = "Token formati xato. BotFather'dan olingan tokenni to'liq joylang."
        [void]$field.Focus()
        return
    }
    $window.DialogResult = $true
})
if ($window.ShowDialog()) { [Console]::Write($field.Password.Trim()) }
'''


def read_token(*, dialog=False):
    token = os.environ.get("BOT_TOKEN", "").strip()
    if token:
        return token
    if dialog:
        launcher = Path(os.environ["SystemRoot"]) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
        result = subprocess.run(
            [str(launcher), "-NoProfile", "-NonInteractive", "-STA", "-Command", TOKEN_DIALOG],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            encoding="ascii",
            errors="replace",
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        if result.returncode == 0:
            return result.stdout.strip() or None
        print("Token oynasi ochilmadi. Tokenni shu terminalda kiriting.", flush=True)
    return getpass("BotFather tokenini kiriting (yozuv yashirin): ").strip()


def prepare_voice_model():
    if not (VOICE_MODEL_DIR / "am" / "final.mdl").is_file():
        VOICE_MODEL_DIR.parent.mkdir(exist_ok=True)
        with TemporaryDirectory(dir=VOICE_MODEL_DIR.parent) as folder:
            stage = Path(folder)
            archive = stage / "model.zip"
            url = f"https://alphacephei.com/vosk/models/{VOICE_MODEL}.zip"
            print("O‘zbekcha ovoz modeli yuklanmoqda (49 MB)…", flush=True)
            with urlopen(url, timeout=60) as response, archive.open("wb") as target:
                shutil.copyfileobj(response, target)
            with ZipFile(archive) as model_zip:
                model_zip.extractall(stage)
            (stage / VOICE_MODEL).rename(VOICE_MODEL_DIR)
    load_voice_model()


@lru_cache(maxsize=1)
def load_voice_model():
    from vosk import Model, SetLogLevel

    SetLogLevel(-1)
    return Model(model_path=str(VOICE_MODEL_DIR))


def transcribe(audio):
    import av
    from vosk import KaldiRecognizer

    recognizer = KaldiRecognizer(load_voice_model(), 16_000)
    resampler = av.AudioResampler(format="s16", layout="mono", rate=16_000)
    words = []

    def accept(frame):
        for mono in resampler.resample(frame):
            pcm = bytes(mono.planes[0])[:mono.samples * 2]
            if recognizer.AcceptWaveform(pcm):
                words.append(json.loads(recognizer.Result())["text"])

    with av.open(BytesIO(audio)) as container:
        for frame in container.decode(audio=0):
            accept(frame)
        accept(None)
    words.append(json.loads(recognizer.FinalResult())["text"])
    return " ".join(part for part in words if part)


class Telegram:
    def __init__(self, token):
        self._token = token

    def call(self, method, **data):
        url = f"https://api.telegram.org/bot{self._token}/{method}"
        request = Request(url, json.dumps(data).encode(), {"Content-Type": "application/json"})
        with urlopen(request, timeout=15) as response:
            return json.load(response)["result"]

    def voice_bytes(self, file_id):
        info = self.call("getFile", file_id=file_id)
        path = info.get("file_path", "")
        if not path or path.startswith("/") or ".." in path.split("/"):
            raise ValueError("Invalid Telegram voice path")
        url = f"https://api.telegram.org/file/bot{self._token}/{quote(path, safe='/')}"
        with urlopen(url, timeout=25) as response:
            audio = response.read(MAX_VOICE_BYTES + 1)
        if len(audio) > MAX_VOICE_BYTES:
            raise ValueError("Telegram voice is too large")
        return audio


def queue_answer(db, chat, answer):
    # Leave room for UTF-16 surrogate pairs and split on line boundaries when possible.
    while len(answer) > 2000:
        split_at = answer.rfind("\n", 0, 2000)
        split_at = split_at if split_at > 0 else 2000
        db.execute("INSERT INTO outbox(chat,body) VALUES(?,?)", (chat, answer[:split_at]))
        answer = answer[split_at:].lstrip("\n")
    if answer:
        db.execute("INSERT INTO outbox(chat,body) VALUES(?,?)", (chat, answer))


def accept_update(db, update, now):
    message = update.get("message", {})
    chat = message.get("chat", {})
    update_id = update["update_id"]
    with db:
        if chat.get("type") == "private":
            chat_id = chat["id"]
            voice = message.get("voice") or message.get("audio")
            if "text" in message:
                if db.execute("SELECT 1 FROM voice_queue WHERE chat=? LIMIT 1", (chat_id,)).fetchone():
                    db.execute(
                        "INSERT OR IGNORE INTO voice_queue VALUES(?,?,?,?,?)",
                        (update_id, chat_id, "", int(now.timestamp()), message["text"]),
                    )
                    answer = ""
                else:
                    answer = reply(db, chat_id, message["text"], now)
            elif voice:
                if voice.get("duration", 0) > MAX_VOICE_SECONDS or voice.get("file_size", 0) > MAX_VOICE_BYTES:
                    answer = "Ovozli xabar 90 soniya va 5 MB gacha bo‘lsin. Uzun xabarni qismlarga ajrating."
                else:
                    db.execute(
                        "INSERT OR IGNORE INTO voice_queue VALUES(?,?,?,?,NULL)",
                        (update_id, chat_id, voice["file_id"], int(now.timestamp())),
                    )
                    answer = "🎙 Ovozli xabaringizni matnga aylantiryapman…"
            else:
                answer = "Matn yozing yoki mikrofon orqali ovozli xabar yuboring."
            queue_answer(db, chat_id, answer)
        db.execute("UPDATE cursor_state SET offset=? WHERE id=1", (update_id + 1,))


def decode_voice(telegram, file_id):
    return transcribe(telegram.voice_bytes(file_id))


def finish_voice(db, job, future):
    update_id, chat, _, received, *_ = job
    try:
        text = future.result()
    except Exception as err:
        # Exception details from urllib may include the Telegram token in the URL.
        print(f"Ovozli xabar xatosi ({type(err).__name__}).", flush=True)
        text = None

    with db:
        if text is None:
            answer = "Ovozni o‘qishda xato bo‘ldi. Yana yuboring yoki matn qilib yozing."
        elif not text:
            answer = "Ovozdagi gap tushunilmadi. Aniqroq ayting yoki matn yozing."
        else:
            text = text.strip()
            now = datetime.fromtimestamp(received, TZ)
            answer = f"🎙 Eshitdim: {text[:600]}\n\n" + reply(db, chat, text, now)
        queue_answer(db, chat, answer)
        db.execute("DELETE FROM voice_queue WHERE update_id=?", (update_id,))


def next_voice_job(db):
    while job := db.execute(
        "SELECT update_id,chat,file_id,received,raw_text FROM voice_queue ORDER BY update_id LIMIT 1",
    ).fetchone():
        update_id, chat, _, received, raw_text = job
        if raw_text is None:
            return job
        with db:
            answer = reply(db, chat, raw_text, datetime.fromtimestamp(received, TZ))
            queue_answer(db, chat, answer)
            db.execute("DELETE FROM voice_queue WHERE update_id=?", (update_id,))
    return None


def deliver_answers(db, telegram, now):
    rows = db.execute(
        "SELECT id,chat,body FROM outbox WHERE retry<=? ORDER BY id LIMIT 30", (now,),
    ).fetchall()
    for idx, chat, body in rows:
        try:
            telegram.call("sendMessage", chat_id=chat, text=body, reply_markup=MENU)
        except HTTPError as err:
            if err.code == 429:
                delay = json.load(err).get("parameters", {}).get("retry_after", 30)
                with db:
                    db.execute("UPDATE outbox SET retry=max(retry,?)", (now + delay,))
                return
            if err.code not in (400, 403):
                raise
        with db:
            db.execute("DELETE FROM outbox WHERE id=?", (idx,))


def run(*, dialog=False):
    token = read_token(dialog=dialog)
    if token is None:
        return
    if not TOKEN_FORMAT.fullmatch(token):
        raise SystemExit("Token formati xato.")
    telegram = Telegram(token)
    db = connect(Path(__file__).with_name("tartib.sqlite3"))
    print("Tartib AI ishlayapti. To‘xtatish uchun Ctrl+C bosing.", flush=True)
    voice_job = voice_future = None
    try:
        with ThreadPoolExecutor(max_workers=1, thread_name_prefix="tartib-voice") as worker:
            while True:
                try:
                    now = int(time.time())
                    schedule(db, now)
                    if voice_future is not None and voice_future.done():
                        finish_voice(db, voice_job, voice_future)
                        voice_job = voice_future = None
                    if voice_future is None:
                        voice_job = next_voice_job(db)
                        if voice_job:
                            voice_future = worker.submit(decode_voice, telegram, voice_job[2])
                    deliver_answers(db, telegram, now)
                    offset = db.execute("SELECT offset FROM cursor_state WHERE id=1").fetchone()[0]
                    for update in telegram.call("getUpdates", offset=offset, timeout=3, allowed_updates=["message"]):
                        accept_update(db, update, datetime.now(TZ))
                except HTTPError as err:
                    if err.code in (401, 404, 409):
                        raise SystemExit(f"Telegram xatosi {err.code}. Token va boshqa faol bot nusxasini tekshiring.") from None
                    time.sleep(4)
                except OSError:
                    time.sleep(4)
    finally:
        db.close()


if __name__ == "__main__":
    try:
        if "--prepare-voice" in sys.argv[1:]:
            prepare_voice_model()
            print("Ovoz modeli tayyor.")
        else:
            run(dialog="--token-dialog" in sys.argv[1:] and os.name == "nt")
    except KeyboardInterrupt:
        print("Tartib AI to‘xtatildi.")
