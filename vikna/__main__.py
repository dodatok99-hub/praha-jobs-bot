"""Бот заявок «Віконця та Події Чехія | Заявки».

Через /start людина обирає:
  1) гаряче «віконце» до майстра краси → бот публікує його в канал «Віконця Прага» або «Віконця Брно»;
  2) платне розміщення реклами / заходу / гуртка → бот пояснює умови і пересилає заявку адміну;
  3) «Шукаю майстра» → бот показує зареєстрованих майстрів району, надсилає їм запит в особисті
     і публікує запит у «Віконця» (безкоштовно, 1 раз на добу від людини);
  4) «Я майстер» → безкоштовна реєстрація в базі майстрів (місто, район(и), послуги, контакт).

Правила для віконець:
  • у каналі менше 100 підписників — безкоштовно, з хештегами, не частіше 1 разу на 5 днів від однієї людини,
    копія йде адміну;
  • 100 і більше — автоматично публікуються лише віконця від VIP_USERS, решта отримує повідомлення про оплату,
    а заявка йде адміну.

Працює на GitHub Actions: кожні 5 хвилин запускається, ~4,5 хв слухає Telegram (long polling) і зберігає
стан у state/vikna_state.enc (зашифровано ключем, похідним від BOT_TOKEN: репозиторій публічний,
а там ID людей і контакти майстрів). Окремий від «гейм бота» проєкт, свій токен BOT_TOKEN.
"""
from __future__ import annotations

import base64
import hashlib
import html
import json
import os
import re
import sys
import time
from pathlib import Path

import requests

TOKEN = os.environ.get("BOT_TOKEN", "")
ADMIN_ID = os.environ.get("ADMIN_ID", "").strip()
CHANNELS = {
    "vikna": {"Прага": os.environ.get("PRAHA_VIKNA_ID", "").strip(),
              "Брно": os.environ.get("BRNO_VIKNA_ID", "").strip()},
    "dity": {"Прага": os.environ.get("PRAHA_DITY_ID", "").strip(),
             "Брно": os.environ.get("BRNO_DITY_ID", "").strip()},
}
VIP_USERS = {x.strip().lstrip("@").lower() for x in re.split(r"[,\s]+", os.environ.get("VIP_USERS", "")) if x.strip()}
DRY_RUN = bool(os.environ.get("DRY_RUN"))
RUN_SECONDS = int(os.environ.get("RUN_SECONDS") or 270)

CONTACT = "@post_advertisement_admin"
FREE_LIMIT = 100                 # підписників: менше — безкоштовно
FREE_EVERY = 5 * 24 * 3600       # 1 безкоштовне віконце на 5 днів від однієї людини
STATE = Path(__file__).resolve().parent.parent / "state" / "vikna_state.enc"
SEARCH_EVERY = 24 * 3600         # запит «шукаю майстра» — 1 раз на добу від людини
MAX_MASTERS_SHOWN = 10
API = f"https://api.telegram.org/bot{TOKEN}/"

# ---------- тексти ----------
WELCOME = ("👋 Вітаємо! Через цього бота ви можете подати оголошення про «віконце» на послуги краси, "
           "знайти майстра у своєму районі, додатися в базу майстрів або розмістити захід чи гурток "
           "у каналах Праги та Брно.\n\nОберіть, що хочете зробити 👇")
BTN_VIKNO = "🔥 Гаряче віконце"
BTN_PAID = "📢 Реклама / захід / гурток"
BTN_SEARCH = "🔎 Шукаю майстра"
BTN_MASTER = "💅 Я майстер — у базу"
SEARCH_TEMPLATE = ("🔎 Скопіюйте шаблон, заповніть і надішліть одним повідомленням:\n\n"
                   "<code>Місто: Прага\n"
                   "Район: Прага 10\n"
                   "Послуга: Манікюр\n"
                   "Коли: Завтра після обіду\n"
                   "Контакт: @ваш_нік або телефон</code>\n\n"
                   "Я покажу майстрів вашого району, надішлю їм ваш запит і опублікую його в каналі «Віконця» — "
                   "майстри напишуть вам самі. Скасувати: /cancel")
MASTER_TEMPLATE = ("💅 Реєстрація майстра — безкоштовно. Скопіюйте шаблон, заповніть і надішліть:\n\n"
                   "<code>Ім'я/назва: Олена Nails\n"
                   "Місто: Прага\n"
                   "Райони: Прага 2, Прага 10\n"
                   "Послуги: Манікюр, педикюр\n"
                   "Контакт: @ваш_нік, Instagram або телефон</code>\n\n"
                   "Райони — через кому, або «вся Прага» / «все Брно». Клієнти вашого району бачитимуть вас у списку, "
                   "а їхні запити приходитимуть вам сюди в особисті. Скасувати: /cancel")
MASTER_SAVED = ("✅ Вас додано в базу майстрів ({city}: {districts}). Запити клієнтів вашого району "
                "приходитимуть сюди.\nОновити дані — знову натисніть «{btn}» у /start. Видалитися з бази — /delete_master")
MASTER_DELETED = "Вас видалено з бази майстрів."
MASTER_BAD = ("🤔 Не вдалося прочитати реєстрацію. Потрібні поля «Ім'я/назва», «Місто» (Прага або Брно), «Райони», "
              "«Послуги» і «Контакт». Скопіюйте шаблон ще раз 👇")
SEARCH_BAD = ("🤔 Не вдалося прочитати запит. Потрібні поля «Місто» (Прага або Брно), «Послуга», «Коли» і «Контакт». "
              "Скопіюйте шаблон ще раз 👇")
SEARCH_TOO_SOON = "⏳ Безкоштовно можна подати один запит на добу. Наступний — після {date}."
SEARCH_POSTED = "📣 Ваш запит опубліковано в каналі «Віконця {city}»{sent}. Майстри напишуть вам на вказаний контакт."
NO_MASTERS = "Поки що в базі немає майстрів вашого району з цією послугою — але запит побачать усі майстри каналу."
TEMPLATE = ("🔥 Скопіюйте шаблон, заповніть і надішліть одним повідомленням:\n\n"
            "<code>Місто: Прага\n"
            "Район: Прага 2\n"
            "Послуга: Манікюр з покриттям\n"
            "Дата/час: Завтра о 14:30\n"
            "Ціна зі знижкою: 680 Kč замість 850 Kč\n"
            "Контакт: @ваш_нік або телефон</code>\n\n"
            "Місто — Прага або Брно. Скасувати: /cancel")
PAID_INFO = ("📢 Розміщення реклами, заходу, гуртка чи садочка в наших каналах «Віконця» та «Дитячий клуб» "
             "(Прага і Брно) — платне.\n\n"
             "Напишіть одним повідомленням, що хочете розмістити: що це, місто, дати, контакт "
             "(можна з фото). Адміністратор отримає заявку і напише вам з умовами та ціною.\n\n"
             f"Або пишіть одразу: {CONTACT}\n\nСкасувати: /cancel")
PAID_SENT = f"✅ Дякуємо! Заявку передано адміністратору, він скоро з вами зв'яжеться. Контакт: {CONTACT}"
OVER_100 = ("🎉 У каналі вже понад 100 живих підписників! Безкоштовний тестовий період завершено. "
            "Вартість розміщення віконця — 150 Kč (або безліміт на місяць — 1 200 Kč). "
            f"Для оплати напишіть {CONTACT}")
POSTED = "✅ Ваше віконце опубліковано в каналі «Віконця {city}». Дякуємо!"
TOO_SOON = ("⏳ Безкоштовно можна публікувати одне віконце раз на 5 днів. Наступне — після {date}.\n"
            f"Потрібно частіше? Напишіть {CONTACT}")
BAD_FORM = ("🤔 Не вдалося прочитати оголошення. Потрібні щонайменше поля «Місто» (Прага або Брно), «Послуга», "
            "«Дата/час» і «Контакт». Скопіюйте шаблон ще раз і заповніть його 👇")
CANCELLED = "Скасовано. Щоб почати знову — /start"
UNKNOWN = "Натисніть /start, щоб подати віконце, знайти майстра або подати заявку на рекламу."
ERROR = f"😔 Не вдалося опублікувати зараз. Заявку передано адміну, він з вами зв'яжеться ({CONTACT})."

FIELDS = {  # ключ у шаблоні → поле
    "місто": "city", "город": "city", "mesto": "city", "město": "city",
    "район": "district",
    "послуга": "service", "услуга": "service",
    "дата/час": "when", "дата": "when", "час": "when", "коли": "when", "дата/время": "when",
    "ціна зі знижкою": "price", "ціна": "price", "цена": "price",
    "контакт": "contact", "запис": "contact", "контакты": "contact",
    "райони": "district", "районы": "district",
    "послуги": "service", "услуги": "service",
    "імя/назва": "name", "імя": "name", "назва": "name", "имя": "name", "імя / назва": "name",
}
SERVICE_TAGS = [  # слово в послузі → хештег (як у закріпленому пості групи)
    (r"манік|маник|нігт|ногт|педик|гель", "манікюр"),
    (r"ві[ійї]|ресниц|lash", "вії"),
    (r"бров|брів|брови", "брови"),
    (r"волос|стриж|фарбув|окраш|укладк|перукар|парикмах|кератин|ботокс для волосся", "волосся"),
    (r"масаж|массаж", "масаж"),
    (r"космет|чистк|пілінг|пилинг|обличч|лица", "косметолог"),
    (r"депіл|депил|епіл|эпил|шугар|воск", "депіляція"),
]


# ---------- стан ----------
def _fernet():
    from cryptography.fernet import Fernet
    key = hashlib.sha256(("vikna-state:" + TOKEN).encode()).digest()
    return Fernet(base64.urlsafe_b64encode(key))


def load_state() -> dict:
    try:
        st = json.loads(_fernet().decrypt(STATE.read_bytes()))
    except FileNotFoundError:
        st = {}
    except Exception as e:  # noqa: BLE001 — інший токен або пошкоджений файл
        print("Стан не прочитано, починаю з нуля:", e)
        st = {}
    st.setdefault("offset", 0)
    st.setdefault("users", {})    # id → {"mode": ..., "last_free": ts, "last_search": ts}
    st.setdefault("masters", {})  # id → {"name","city","districts":[...],"services":[...],"service","contact"}
    return st


def save_state(st: dict) -> None:
    STATE.parent.mkdir(exist_ok=True)
    STATE.write_bytes(_fernet().encrypt(json.dumps(st, ensure_ascii=False, sort_keys=True).encode()))


# ---------- Telegram ----------
def tg(method: str, **params):
    if DRY_RUN and method not in ("getUpdates", "getChatMemberCount", "getMe"):
        print(f"[DRY] {method}: {json.dumps(params, ensure_ascii=False)[:500]}")
        return {}
    r = requests.post(API + method, json=params, timeout=40)
    data = r.json()
    if not data.get("ok"):
        raise RuntimeError(f"{method}: {data.get('description')}")
    return data["result"]


def send(chat_id, text: str, **extra):
    return tg("sendMessage", chat_id=chat_id, text=text, parse_mode="HTML",
              disable_web_page_preview=True, **extra)


def notify_admin(text: str) -> None:
    if ADMIN_ID:
        try:
            send(ADMIN_ID, text)
        except Exception as e:  # noqa: BLE001
            print("Адміну не надіслано:", e)


def member_count(chat_id: str) -> int:
    return int(tg("getChatMemberCount", chat_id=chat_id))


# ---------- розбір і текст поста ----------
def parse_fields(text: str) -> dict:
    form: dict[str, str] = {}
    for line in (text or "").splitlines():
        if ":" not in line:
            continue
        key, val = line.split(":", 1)
        key = re.sub(r"[^\w/ ]", "", key).strip().lower()
        field = FIELDS.get(key)
        val = val.strip()
        if field and val and field not in form:
            form[field] = val[:200]
    return form


def parse_form(text: str) -> dict | None:
    form = parse_fields(text)
    city = normalize_city(form.get("city", ""))
    if not city or not all(form.get(k) for k in ("service", "when", "contact")):
        return None
    form["city"] = city
    return form


def normalize_city(raw: str) -> str:
    s = raw.lower()
    if re.search(r"праг|prah|prag", s):
        return "Прага"
    if re.search(r"брн|brn", s):
        return "Брно"
    return ""


def tag(text: str) -> str:
    """«Прага 2» → «#Прага2», «Брно-центр» → «#БрноЦентр»."""
    parts = re.findall(r"\w+", text)
    return "#" + "".join(p[:1].upper() + p[1:] for p in parts) if parts else ""


def hashtags(form: dict) -> str:
    tags = [tag(form["city"])]
    district = form.get("district", "")
    if district:
        d = district if normalize_city(district) else f"{form['city']} {district}"
        dt = tag(d)
        if dt and dt not in tags:
            tags.append(dt)
    service = form["service"].lower()
    for pattern, t in SERVICE_TAGS:
        if re.search(pattern, service) and f"#{t}" not in tags:
            tags.append(f"#{t}")
    return " ".join(tags)


def service_tags(text: str) -> list[str]:
    s = text.lower()
    return [t for pattern, t in SERVICE_TAGS if re.search(pattern, s)]


ALL_CITY = re.compile(r"\b(вся|все|всі|усі|уся|будь|celá|cela|any|all)\b", re.I)


def district_tag(city: str, district: str) -> str:
    d = district.strip()
    if not d:
        return ""
    return tag(d if normalize_city(d) else f"{city} {d}").lower()


def parse_master(text: str) -> dict | None:
    f = parse_fields(text)
    city = normalize_city(f.get("city", ""))
    if not city or not all(f.get(k) for k in ("name", "district", "service", "contact")):
        return None
    raw = f["district"]
    if ALL_CITY.search(raw):
        districts = ["*"]
    else:
        districts = sorted({district_tag(city, d) for d in re.split(r"[,;]", raw) if d.strip()})
    if not districts:
        return None
    return {"name": f["name"], "city": city, "districts": districts, "district_text": raw,
            "services": service_tags(f["service"]), "service": f["service"], "contact": f["contact"]}


def matching_masters(st: dict, form: dict) -> list[tuple[str, dict]]:
    want_d = district_tag(form["city"], form.get("district", ""))
    want_s = set(service_tags(form["service"]))
    out = []
    for uid, m in st["masters"].items():
        if m["city"] != form["city"]:
            continue
        if want_d and "*" not in m["districts"] and want_d not in m["districts"]:
            continue
        if want_s and m["services"] and not want_s & set(m["services"]):
            continue
        out.append((uid, m))
    # спершу майстри саме цього району, потім «уся Прага»
    out.sort(key=lambda x: "*" in x[1]["districts"])
    return out


def masters_list_text(found: list[tuple[str, dict]]) -> str:
    e = html.escape
    lines = ["👩‍🎨 <b>Майстри вашого району:</b>"]
    for _, m in found[:MAX_MASTERS_SHOWN]:
        lines.append(f"• <b>{e(m['name'])}</b> — {e(m['service'])} ({e(m['district_text'])})\n  📲 {e(m['contact'])}")
    if len(found) > MAX_MASTERS_SHOWN:
        lines.append(f"…і ще {len(found) - MAX_MASTERS_SHOWN}. Вони також отримали ваш запит.")
    return "\n".join(lines)


def search_text(form: dict) -> str:
    e = html.escape
    place = form["city"] + (f", {form['district']}" if form.get("district") else "")
    return "\n".join([
        "🔎 <b>ШУКАЮ МАЙСТРА</b>",
        f"💅 Послуга: {e(form['service'])}",
        f"🗓 Коли: {e(form['when'])}",
        f"📍 Район: {e(place)}",
        f"📲 Контакт: {e(form['contact'])}",
        "",
        hashtags(form) + " #шукаюмайстра",
        "",
        "💅 Майстри, пишіть напряму! Щоб отримувати такі запити в особисті — зареєструйтесь у боті заявок.",
    ])


def post_text(form: dict) -> str:
    e = html.escape
    place = form["city"] + (f", {form['district']}" if form.get("district") else "")
    lines = ["🔥 <b>ВІЛЬНЕ ВІКОНЦЕ</b>",
             f"🗓 Коли: {e(form['when'])}",
             f"💅 Послуга: {e(form['service'])}"]
    if form.get("price"):
        lines.append(f"💰 Ціна: {e(form['price'])}")
    lines += [f"📍 Район: {e(place)}",
              f"📲 Запис: {e(form['contact'])}",
              "",
              hashtags(form),
              "",
              "📩 Своє віконце можна подати через бота заявок."]
    return "\n".join(lines)


def who(user: dict) -> str:
    name = html.escape(" ".join(x for x in (user.get("first_name"), user.get("last_name")) if x) or "без імені")
    uname = f" @{user['username']}" if user.get("username") else ""
    return f'{name}{uname} (id <a href="tg://user?id={user["id"]}">{user["id"]}</a>)'


def is_vip(user: dict) -> bool:
    return str(user["id"]) in VIP_USERS or (user.get("username") or "").lower() in VIP_USERS


# ---------- логіка ----------
def menu(chat_id) -> None:
    send(chat_id, WELCOME, reply_markup={"inline_keyboard": [
        [{"text": BTN_VIKNO, "callback_data": "vikno"}],
        [{"text": BTN_SEARCH, "callback_data": "search"}],
        [{"text": BTN_MASTER, "callback_data": "master"}],
        [{"text": BTN_PAID, "callback_data": "paid"}],
    ]})


def handle_vikno(st: dict, user: dict, chat_id, text: str) -> None:
    form = parse_form(text)
    if not form:
        send(chat_id, BAD_FORM)
        send(chat_id, TEMPLATE)
        return
    u = st["users"].setdefault(str(user["id"]), {})
    city = form["city"]
    channel = CHANNELS["vikna"][city]
    body = post_text(form)
    if not channel:
        notify_admin(f"⚠️ Не задано ID каналу «Віконця {city}». Заявка від {who(user)}:\n\n{body}")
        send(chat_id, ERROR)
        u["mode"] = ""
        return
    try:
        count = member_count(channel)
    except Exception as e:  # noqa: BLE001
        notify_admin(f"⚠️ Не вдалося дізнатися кількість підписників «Віконця {city}»: {html.escape(str(e))}\n"
                     f"Заявка від {who(user)}:\n\n{body}")
        send(chat_id, ERROR)
        u["mode"] = ""
        return

    vip = is_vip(user)
    if count >= FREE_LIMIT and not vip:
        send(chat_id, OVER_100)
        notify_admin(f"💰 Заявка на платне віконце ({city}, у каналі {count} підписників) від {who(user)}:\n\n{body}")
        u["mode"] = ""
        return
    now = time.time()
    if not vip and now - u.get("last_free", 0) < FREE_EVERY:
        nxt = time.strftime("%d.%m.%Y %H:%M", time.localtime(u["last_free"] + FREE_EVERY))
        send(chat_id, TOO_SOON.format(date=nxt))
        u["mode"] = ""
        return
    try:
        tg("sendMessage", chat_id=channel, text=body, parse_mode="HTML", disable_web_page_preview=True)
    except Exception as e:  # noqa: BLE001
        notify_admin(f"⚠️ Не вдалося опублікувати у «Віконця {city}»: {html.escape(str(e))}\n"
                     f"Заявка від {who(user)}:\n\n{body}")
        send(chat_id, ERROR)
        u["mode"] = ""
        return
    if not vip:
        u["last_free"] = now
    u["mode"] = ""
    send(chat_id, POSTED.format(city=city))
    kind = "VIP" if vip else f"безкоштовно, у каналі {count} підписників"
    notify_admin(f"✅ Опубліковано у «Віконця {city}» ({kind}) від {who(user)}:\n\n{body}")


def handle_search(st: dict, user: dict, chat_id, text: str) -> None:
    form = parse_form(text)
    if not form:
        send(chat_id, SEARCH_BAD)
        send(chat_id, SEARCH_TEMPLATE)
        return
    u = st["users"].setdefault(str(user["id"]), {})
    u["mode"] = ""
    now = time.time()
    if not is_vip(user) and now - u.get("last_search", 0) < SEARCH_EVERY:
        nxt = time.strftime("%d.%m.%Y %H:%M", time.localtime(u["last_search"] + SEARCH_EVERY))
        send(chat_id, SEARCH_TOO_SOON.format(date=nxt))
        return
    body = search_text(form)
    found = [x for x in matching_masters(st, form) if x[0] != str(user["id"])]
    send(chat_id, masters_list_text(found) if found else NO_MASTERS)
    sent = 0
    for uid, _ in found:
        try:
            send(uid, "🔔 <b>Новий запит клієнта у вашому районі</b>\n\n" + body)
            sent += 1
        except Exception as e:  # noqa: BLE001 — майстер міг заблокувати бота
            print("Майстру не надіслано:", e)
    city = form["city"]
    channel = CHANNELS["vikna"][city]
    posted = False
    if channel:
        try:
            tg("sendMessage", chat_id=channel, text=body, parse_mode="HTML", disable_web_page_preview=True)
            posted = True
        except Exception as e:  # noqa: BLE001
            notify_admin(f"⚠️ Не вдалося опублікувати запит у «Віконця {city}»: {html.escape(str(e))}")
    u["last_search"] = now
    if posted:
        send(chat_id, SEARCH_POSTED.format(city=city, sent=f" і надіслано {sent} майстрам" if sent else ""))
    elif sent:
        send(chat_id, f"✅ Запит надіслано {sent} майстрам вашого району.")
    notify_admin(f"🔎 Запит «шукаю майстра» від {who(user)} (майстрам: {sent}, у канал: {'так' if posted else 'ні'}):\n\n{body}")


def handle_master(st: dict, user: dict, chat_id, text: str) -> None:
    m = parse_master(text)
    if not m:
        send(chat_id, MASTER_BAD)
        send(chat_id, MASTER_TEMPLATE)
        return
    uid = str(user["id"])
    new = uid not in st["masters"]
    st["masters"][uid] = m
    st["users"].setdefault(uid, {})["mode"] = ""
    send(chat_id, MASTER_SAVED.format(city=m["city"], districts=html.escape(m["district_text"]), btn=BTN_MASTER))
    e = html.escape
    notify_admin(f"💅 {'Новий майстер' if new else 'Майстер оновив дані'}: {who(user)}\n"
                 f"{e(m['name'])} — {e(m['service'])}, {m['city']}: {e(m['district_text'])}, {e(m['contact'])}")


def handle_paid(st: dict, user: dict, msg: dict) -> None:
    chat_id = msg["chat"]["id"]
    notify_admin(f"📢 Нова заявка на рекламу / захід / гурток від {who(user)} 👇")
    if ADMIN_ID:
        try:
            tg("forwardMessage", chat_id=ADMIN_ID, from_chat_id=chat_id, message_id=msg["message_id"])
        except Exception as e:  # noqa: BLE001
            notify_admin(f"Не вдалося переслати повідомлення: {html.escape(str(e))}\n"
                         f"Текст: {html.escape(msg.get('text') or msg.get('caption') or '(без тексту)')}")
    st["users"].setdefault(str(user["id"]), {})["mode"] = ""
    send(chat_id, PAID_SENT)


def handle_update(st: dict, upd: dict) -> None:
    if cq := upd.get("callback_query"):
        user = cq["from"]
        chat_id = cq["message"]["chat"]["id"]
        try:
            tg("answerCallbackQuery", callback_query_id=cq["id"])
        except Exception:  # noqa: BLE001
            pass
        u = st["users"].setdefault(str(user["id"]), {})
        if cq.get("data") == "vikno":
            u["mode"] = "vikno"
            send(chat_id, TEMPLATE)
        elif cq.get("data") == "paid":
            u["mode"] = "paid"
            send(chat_id, PAID_INFO)
        elif cq.get("data") == "search":
            u["mode"] = "search"
            send(chat_id, SEARCH_TEMPLATE)
        elif cq.get("data") == "master":
            u["mode"] = "master"
            m = st["masters"].get(str(user["id"]))
            if m:
                send(chat_id, f"Ви вже в базі: <b>{html.escape(m['name'])}</b> — {html.escape(m['service'])}, "
                              f"{m['city']}: {html.escape(m['district_text'])}. Надішліть шаблон ще раз, щоб оновити, "
                              "або /delete_master, щоб видалитися.")
            send(chat_id, MASTER_TEMPLATE)
        return

    msg = upd.get("message")
    if not msg or msg.get("chat", {}).get("type") != "private" or "from" not in msg:
        return
    user, chat_id = msg["from"], msg["chat"]["id"]
    text = (msg.get("text") or "").strip()
    u = st["users"].setdefault(str(user["id"]), {})
    cmd = text.split()[0].split("@")[0].lower() if text.startswith("/") else ""
    if cmd == "/start":
        u["mode"] = ""
        menu(chat_id)
    elif cmd == "/cancel":
        u["mode"] = ""
        send(chat_id, CANCELLED)
    elif cmd == "/delete_master":
        u["mode"] = ""
        st["masters"].pop(str(user["id"]), None)
        send(chat_id, MASTER_DELETED)
    elif u.get("mode") == "search":
        handle_search(st, user, chat_id, text)
    elif u.get("mode") == "master":
        handle_master(st, user, chat_id, text)
    elif u.get("mode") == "vikno":
        handle_vikno(st, user, chat_id, text or msg.get("caption", ""))
    elif u.get("mode") == "paid":
        handle_paid(st, user, msg)
    elif text and parse_form(text):  # прислали заповнений шаблон без кнопки
        handle_vikno(st, user, chat_id, text)
    else:
        send(chat_id, UNKNOWN)


def main() -> int:
    if not TOKEN:
        print("BOT_TOKEN не задано (Settings → Secrets → Actions) — бот чекає на токен")
        return 0  # не «червоний» запуск кожні 5 хв, поки токен не додано
    if not ADMIN_ID:
        print("Увага: ADMIN_ID не задано — копії й заявки адміну не надсилатимуться")
    for kind, cities in CHANNELS.items():  # самоперевірка: чи бачить бот канали (лише в журнал)
        for city, cid in cities.items():
            try:
                print(f"Канал {kind}/{city}: {member_count(cid) if cid else 'ID не задано'} підписників")
            except Exception as e:  # noqa: BLE001
                print(f"Канал {kind}/{city}: помилка — {e}")
    st = load_state()
    deadline = time.time() + RUN_SECONDS
    handled = 0
    while True:
        left = deadline - time.time()
        if left < 3:
            break
        try:
            updates = tg("getUpdates", offset=st["offset"], timeout=int(min(25, left - 2)),
                         allowed_updates=["message", "callback_query"])
        except Exception as e:  # noqa: BLE001
            print("getUpdates:", e)
            time.sleep(5)
            continue
        for upd in updates:
            st["offset"] = upd["update_id"] + 1
            try:
                handle_update(st, upd)
            except Exception as e:  # noqa: BLE001 — одна погана заявка не має зупиняти бота
                print("Помилка обробки:", e)
            handled += 1
        if updates:
            save_state(st)
        if DRY_RUN:
            break
    save_state(st)
    print(f"Оброблено оновлень: {handled}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
