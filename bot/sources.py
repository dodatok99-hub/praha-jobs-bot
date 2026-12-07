"""Джерела оголошень. Кожне повертає список Item; помилка одного джерела не зупиняє інші."""
import json
import time
import os
import re
from pathlib import Path
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

import requests
from bs4 import BeautifulSoup

from . import config


@dataclass
class Item:
    uid: str                 # унікальний id: "<джерело>:<id>"
    source: str              # назва джерела для підпису
    title: str
    text: str = ""
    location: str = ""
    url: str = ""
    pay_text: str = ""
    rate: int | None = None  # Kč/год, якщо відомо
    kind: str | None = None  # 'fushky', якщо джерело точно про фушки
    date: datetime | None = None
    extra: dict = field(default_factory=dict)


def _get(url: str) -> BeautifulSoup:
    r = requests.get(url, headers=config.HTTP_HEADERS, timeout=30)
    r.raise_for_status()
    return BeautifulSoup(r.text, "lxml")


def _clean(s: str) -> str:
    return re.sub(r"[ \t ]+", " ", re.sub(r"\n{3,}", "\n\n", s or "")).strip()


def _fresh(d: datetime | None) -> bool:
    if d is None:
        return True
    return datetime.now(timezone.utc) - d <= timedelta(days=config.MAX_AGE_DAYS)


# ---------------------------------------------------------------- Bazoš
BAZOS_URLS = [
    ("https://prace.bazos.cz/?hledat=&rubriky=prace&hlokalita=11000&humkreis=25", None),
    ("https://prace.bazos.cz/20/?hledat=&rubriky=prace&hlokalita=11000&humkreis=25", None),
    ("https://www.bazos.cz/search.php?hledat=brig%C3%A1da&rubriky=prace&hlokalita=11000&humkreis=25", None),
]


def bazos() -> list[Item]:
    out = []
    for url, kind in BAZOS_URLS:
        try:
            s = _get(url)
        except Exception as e:  # noqa: BLE001
            print(f"  ! Bazoš {url}: {e}")
            continue
        for d in s.select("div.inzeraty"):
            a = d.select_one("h2.nadpis a")
            if not a:
                continue
            m = re.search(r"/inzerat/(\d+)/", a["href"])
            if not m:
                continue
            date = None
            dm = re.search(r"\[(\d{1,2})\.(\d{1,2})\.\s*(\d{4})\]", d.get_text())
            if dm:
                date = datetime(int(dm[3]), int(dm[2]), int(dm[1]), 12, tzinfo=timezone.utc)
            price = _clean(d.select_one(".inzeratycena").get_text(" ") if d.select_one(".inzeratycena") else "")
            loc = _clean(d.select_one(".inzeratylok").get_text(" ") if d.select_one(".inzeratylok") else "")
            out.append(Item(
                uid=f"bazos:{m[1]}",
                source="Bazoš",
                title=_clean(a.get_text()),
                text=_clean(d.select_one(".popis").get_text("\n") if d.select_one(".popis") else ""),
                location=re.sub(r"\s*\d{3} \d{2}$", "", loc),
                url="https://prace.bazos.cz" + a["href"] if a["href"].startswith("/") else a["href"],
                pay_text=price if re.search(r"\d", price) else "",
                kind=kind,
                date=date,
            ))
    return [i for i in out if _fresh(i.date)]


# ---------------------------------------------------------------- Prace.cz
PRACE_URLS = [
    ("https://www.prace.cz/nabidky/praha/", None),
    ("https://www.prace.cz/nabidky/brigady/praha/", None),
]


def prace_cz() -> list[Item]:
    out = []
    for url, kind in PRACE_URLS:
        try:
            s = _get(url)
        except Exception as e:  # noqa: BLE001
            print(f"  ! Prace.cz {url}: {e}")
            continue
        for art in s.select("article"):
            a = art.select_one('a[data-testid="advert-link"]') or art.select_one("h2 a")
            if not a:
                continue
            m = re.search(r"/nabidka/([\w-]+)/", a["href"])
            if not m:
                continue
            for sv in art.select("svg, button"):
                sv.decompose()
            txt = _clean(art.get_text(" ", strip=True))
            loc = re.search(r"Lokalita\s*:\s*(.+?)(?= Název firmy| Typ úvazku| Plat|$)", txt)
            firm = re.search(r"Název firmy\s*:\s*(.+?)(?= Typ úvazku| Plat|$)", txt)
            pay = re.search(r"Plat\s*:\s*(.+?Kč(?:/\w+)?)", txt)
            out.append(Item(
                uid=f"prace:{m[1]}",
                source="Prace.cz",
                title=_clean(a.get_text()),
                text=f"Firma: {firm[1]}" if firm else "",
                location=loc[1] if loc else "",
                url="https://www.prace.cz" + a["href"].split("?")[0],
                pay_text=pay[1] if pay else "",
                kind=kind,
            ))
    return out


# ---------------------------------------------------------------- Telegram, публічні канали
def tg_channels() -> list[Item]:
    out = []
    for ch in config.TG_CHANNELS:
        if ch.lower() in config.OWN_CHATS:
            continue
        try:
            s = _get(f"https://t.me/s/{ch}")
        except Exception as e:  # noqa: BLE001
            print(f"  ! t.me/{ch}: {e}")
            continue
        for m in s.select(".tgme_widget_message")[-20:]:
            post = m.get("data-post")
            t = m.select_one(".tgme_widget_message_text")
            if not post or not t:
                continue
            text = _clean(t.get_text("\n"))
            if len(text) < 40:
                continue
            tm = m.select_one("time[datetime]")
            date = datetime.fromisoformat(tm["datetime"]) if tm else None
            lines = [ln for ln in text.split("\n") if re.search(r"\w{2,}", ln)]  # без рядків з одних емодзі
            links = [a.get("href", "") for a in t.select("a[href]")]
            out.append(Item(
                uid=f"tg:{post}",
                extra={"links": links, "skip_users": {ch, post.split("/")[0]}},
                source=f"Telegram @{ch}",
                title=lines[0][:120],
                text="\n".join(lines[1:]),
                url=f"https://t.me/{post}",
                date=date,
            ))
    return [i for i in out if _fresh(i.date)]


# ---------------------------------------------------------------- Telegram, групи (через акаунт)
TG_CHATS_FILE = Path(__file__).resolve().parent.parent / "state" / "tg_chats.json"


def _discover_chats(client) -> list[str]:
    """Раз на добу шукає публічні групи/канали з роботою в Празі. Нікуди не вступає."""
    from telethon import functions
    from telethon.errors import FloodWaitError

    try:
        cached = json.loads(TG_CHATS_FILE.read_text())
        age = datetime.now(timezone.utc) - datetime.fromisoformat(cached["updated"])
        if age < timedelta(hours=24) and cached.get("chats"):
            return cached["chats"]
    except (FileNotFoundError, json.JSONDecodeError, KeyError, ValueError):
        cached = {}

    place, topic = re.compile(config.TG_TITLE_PLACE, re.I), re.compile(config.TG_TITLE_TOPIC, re.I)
    found: dict[str, int] = {}
    for q in config.TG_SEARCH_QUERIES:
        try:
            res = client(functions.contacts.SearchRequest(q=q, limit=100))
        except FloodWaitError as e:
            print(f"  ! пошук чатів: Telegram просить зачекати {e.seconds} с — беру те, що вже знайшов")
            break
        except Exception as e:  # noqa: BLE001
            print(f"  ! пошук «{q}»: {e}")
            continue
        for ch in res.chats:
            uname = getattr(ch, "username", None)
            title = getattr(ch, "title", "") or ""
            if not uname or uname.lower() in config.OWN_CHATS:
                continue
            if place.search(title + " " + uname) and topic.search(title + " " + uname):
                found[uname] = max(found.get(uname, 0), getattr(ch, "participants_count", 0) or 0)
        time.sleep(2)

    chats = [u for u, _ in sorted(found.items(), key=lambda x: -x[1])]
    if not chats:
        return cached.get("chats", [])
    TG_CHATS_FILE.parent.mkdir(exist_ok=True)
    TG_CHATS_FILE.write_text(json.dumps(
        {"updated": datetime.now(timezone.utc).isoformat(), "chats": chats}, ensure_ascii=False, indent=1) + "\n")
    print(f"  знайдено чатів з роботою: {len(chats)}")
    return chats


def tg_groups() -> list[Item]:
    api_id, api_hash, session = (os.getenv(k) for k in ("TG_API_ID", "TG_API_HASH", "TG_SESSION"))
    if not (api_id and api_hash and session):
        print("  (групи Telegram пропущено: немає TG_API_ID / TG_API_HASH / TG_SESSION)")
        return []
    from telethon.sync import TelegramClient
    from telethon.sessions import StringSession

    out = []
    since = datetime.now(timezone.utc) - timedelta(days=config.MAX_AGE_DAYS)
    with TelegramClient(StringSession(session), int(api_id), api_hash) as client:
        chats = list(dict.fromkeys(config.TG_GROUPS + _discover_chats(client)))
        chats = [c for c in chats if c.lower() not in config.OWN_CHATS][: config.TG_MAX_CHATS]
        print(f"  читаю Telegram-чатів: {len(chats)}")
        for g in chats:
            try:
                for msg in client.iter_messages(g, limit=config.TG_MESSAGES_PER_CHAT):
                    if msg.date < since:
                        break
                    text = _clean(msg.message or "")
                    if len(text) < 40:
                        continue
                    lines = [ln for ln in text.split("\n") if re.search(r"\w{2,}", ln)]  # без рядків з одних емодзі
                    if not lines:
                        continue
                    links = [getattr(e, "url", "") or "" for e, _ in (msg.get_entities_text() or [])]
                    sender = getattr(msg.sender, "username", None) if msg.sender else None
                    if sender:
                        links.append(f"https://t.me/{sender}")
                    out.append(Item(
                        uid=f"tgg:{g}/{msg.id}",
                        extra={"links": links, "skip_users": {g}},
                        source=f"Telegram @{g}",
                        title=lines[0][:120],
                        text="\n".join(lines[1:]),
                        url=f"https://t.me/{g}/{msg.id}",
                        date=msg.date,
                    ))
            except Exception as e:  # noqa: BLE001
                print(f"  ! чат {g}: {e}")
            time.sleep(1)
    return out


# ---------------------------------------------------------------- деталі (контакти)
def enrich(item: Item) -> None:
    """Догружає сторінку оголошення, щоб дістати повний текст і контакти."""
    try:
        if item.uid.startswith("bazos:"):
            s = _get(item.url)
            d = s.select_one(".popisdetail")
            if d:
                item.text = _clean(d.get_text("\n"))
        elif item.uid.startswith("prace:"):
            s = _get(item.url)
            dm = re.search(r'"datePosted"\s*:\s*"([^"]+)"', str(s))
            for x in s(["script", "style", "svg"]):
                x.decompose()
            t = s.get_text("\n", strip=True)
            if dm:
                item.date = datetime.fromisoformat(dm.group(1))
            m = re.search(r"Kontaktní údaje\n(.+?)\nOdpovědět", t, re.S)
            if m:
                item.extra["contact_block"] = m.group(1)
    except Exception as e:  # noqa: BLE001
        print(f"  ! деталі {item.url}: {e}")


ALL = {
    "bazos": bazos,
    "prace_cz": prace_cz,
    "tg_channels": tg_channels,
    "tg_groups": tg_groups,
}
