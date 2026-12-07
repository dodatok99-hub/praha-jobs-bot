"""Free Games Hunter: безкоштовні ігри та великі знижки → @freegameshunter.

Окремо від вакансій: власний стан state/games_seen.json, власний розклад
(.github/workflows/games.yml). Публікує англійською для міжнародної аудиторії.
"""
from __future__ import annotations

import html
import json
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

CHAT = os.environ.get("GAMES_CHAT") or "@freegameshunter"
TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
DRY_RUN = bool(os.environ.get("DRY_RUN"))
POST_ALL = bool(os.environ.get("POST_ALL"))  # ручний запуск: усе одразу, без ліміту за запуск
STATE = Path(__file__).resolve().parent.parent / "state" / "games_seen.json"

UA = {"User-Agent": "FreeGamesHunterBot/1.0 (+https://github.com/dodatok99-hub/praha-jobs-bot)"}
GIVEAWAYS_URL = "https://www.gamerpower.com/api/giveaways?type=game"
DEALS_URL = ("https://www.cheapshark.com/api/1.0/deals?storeID=1&onSale=1"
             "&steamRating=80&sortBy=Deal%20Rating&pageSize=60")

MAX_POSTS_PER_RUN = 10         # роздачі, решта — наступного запуску
DEALS_PER_DAY = 3              # знижки на день
DEALS_HOURS_UTC = range(9, 21) # знижки лише вдень (Європа/Америка)
DEAL_MIN_SAVINGS = 75
DEAL_MIN_REVIEWS = 2000
EPIC_URL = "https://store-site-backend-static.ak.epicgames.com/freeGamesPromotions?locale=en-US&country=US"
EPIC_PAGE = "https://store.epicgames.com/en-US/free-games"
TEASER_HOURS_BEFORE = 10       # анонс уранці в день роздачі (~07:00–08:00 за Прагою)
DIGEST_WEEKDAY, DIGEST_HOUR_UTC = 6, 16  # неділя, ~17–18 за Європою
MOBILE = re.compile(r"\b(android|ios|iphone|ipad)\b", re.I)
FOOTER = '🔔 <a href="https://t.me/freegameshunter">@freegameshunter</a> — free games every day'


def now() -> datetime:
    return datetime.now(timezone.utc)


# ---------- стан ----------
def load_state() -> dict:
    try:
        st = json.loads(STATE.read_text())
    except (FileNotFoundError, ValueError):
        st = {}
    st.setdefault("giveaways", {})
    st.setdefault("deals", {})
    st.setdefault("deals_day", {"date": "", "count": 0})
    st.setdefault("digest", "")
    st.setdefault("teasers", {})
    st.setdefault("titles", {})   # нормалізовані назви — щоб Epic і GamerPower не дублювались
    return st


def save_state(st: dict) -> None:
    cut = (now() - timedelta(days=90)).date().isoformat()
    st["giveaways"] = {k: v for k, v in st["giveaways"].items() if v >= cut}
    cut = (now() - timedelta(days=60)).date().isoformat()
    st["deals"] = {k: v for k, v in st["deals"].items() if v >= cut}
    st["titles"] = {k: v for k, v in st["titles"].items() if v >= cut}
    st["teasers"] = {k: v for k, v in st["teasers"].items() if v >= cut}
    STATE.parent.mkdir(exist_ok=True)
    STATE.write_text(json.dumps(st, ensure_ascii=False, indent=1, sort_keys=True))


# ---------- Telegram ----------
def tg(method: str, **data) -> dict | None:
    if DRY_RUN:
        print(f"--- [{method}] ---")
        print(data.get("caption") or data.get("text"))
        if "reply_markup" in data:
            print("button:", data["reply_markup"])
        print()
        return {"ok": True}
    for attempt in range(4):
        try:
            r = requests.post(f"https://api.telegram.org/bot{TOKEN}/{method}", data=data, timeout=40)
            js = r.json()
        except (requests.RequestException, ValueError) as e:
            print("telegram error:", e)
            time.sleep(5 * (attempt + 1))
            continue
        if js.get("ok"):
            return js
        retry = js.get("parameters", {}).get("retry_after")
        if retry:
            time.sleep(retry + 1)
            continue
        print("telegram refused:", js.get("description"))
        return None
    return None


def post(caption: str, image: str | None, button: tuple[str, str] | None) -> bool:
    markup = {}
    if button:
        markup["reply_markup"] = json.dumps({"inline_keyboard": [[{"text": button[0], "url": button[1]}]]})
    if image:
        if tg("sendPhoto", chat_id=CHAT, photo=image, caption=caption, parse_mode="HTML", **markup):
            return True
    # без картинки або картинку не вдалося завантажити
    return bool(tg("sendMessage", chat_id=CHAT, text=caption, parse_mode="HTML",
                   disable_web_page_preview="true", **markup))


# ---------- роздачі (GamerPower) ----------
def clean_title(t: str) -> str:
    t = t.strip()
    for _ in range(3):  # "X (Steam) Key Giveaway" → "X"
        t = re.sub(r"\s*\bGiveaway\b\s*$", "", t, flags=re.I)
        t = re.sub(r"\s*\bKey\b\s*$", "", t, flags=re.I)
        t = re.sub(r"\s*\([^()]*\)\s*$", "", t)
    return t.strip() or "Free game"


STORES = [("Epic Games Store", r"epic games"), ("Steam", r"\bsteam\b"), ("GOG", r"\bgog\b"),
          ("Prime Gaming", r"prime gaming|amazon"), ("Ubisoft", r"ubisoft"), ("EA app", r"\bea app|origin"),
          ("Battle.net", r"battle\.net"), ("itch.io", r"itch\.io"), ("IndieGala", r"indiegala"),
          ("Stove", r"\bstove\b"), ("Xbox", r"\bxbox\b"), ("PlayStation", r"playstation|\bps[45]\b")]
STORE_RANK = {"Epic Games Store": 9, "Steam": 9, "GOG": 8, "Prime Gaming": 7, "Ubisoft": 7, "EA app": 6,
              "Battle.net": 6, "Xbox": 5, "PlayStation": 5, "itch.io": 3, "Stove": 3, "IndieGala": 2}


def store_of(g: dict) -> str:
    hay = f"{g.get('platforms', '')} {g.get('title', '')} {g.get('description', '')}".lower()
    for name, rx in STORES:
        if re.search(rx, hay):
            return name
    return ""


def platform_label(g: dict) -> str:
    plats = [p.strip() for p in g.get("platforms", "").split(",") if p.strip()]
    store = store_of(g)
    kinds = [p for p in plats if p in ("PC", "Xbox One", "Xbox Series X|S", "PS4", "PS5", "Nintendo Switch")]
    parts = kinds or ["PC"]
    if store and store not in parts:
        parts.append(store)
    if "DRM-Free" in plats:
        parts.append("DRM-free")
    return " · ".join(dict.fromkeys(parts))


def parse_end(s: str) -> datetime | None:
    try:
        return datetime.strptime(s, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def worth(g: dict) -> float:
    try:
        return float(str(g.get("worth", "")).replace("$", "").replace(",", ""))
    except ValueError:
        return 0.0


def active_giveaways() -> list[dict]:
    r = requests.get(GIVEAWAYS_URL, headers=UA, timeout=30)
    r.raise_for_status()
    data = r.json()
    if not isinstance(data, list):
        return []
    out = []
    for g in data:
        if str(g.get("status", "")).lower() != "active" or g.get("type") != "Game":
            continue
        if MOBILE.search(g.get("platforms", "")):
            continue
        end = parse_end(g.get("end_date"))
        if end and end < now():
            continue
        out.append(g)
    # спершу великі магазини, далі — за ціною
    out.sort(key=lambda g: (-STORE_RANK.get(store_of(g), 0), -worth(g)))
    return out


def short(text: str, n: int) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    return text if len(text) <= n else text[: n - 1].rsplit(" ", 1)[0] + "…"


def giveaway_caption(g: dict) -> str:
    title = html.escape(clean_title(g.get("title", "")))
    platforms = html.escape(platform_label(g))
    lines = [f"🎁 <b>FREE: {title}</b>", "", f"🖥 {platforms}"]
    w = g.get("worth", "")
    if w and w != "N/A":
        lines.append(f"💰 <s>{html.escape(w)}</s> → <b>FREE</b> — keep it forever")
    else:
        lines.append("💰 <b>FREE</b> — keep it forever")
    end = parse_end(g.get("end_date"))
    if end:
        lines.append(f"⏰ Until {end:%b} {end.day}, {end:%H:%M} UTC")
    desc = short(g.get("description", ""), 300)
    if desc:
        lines += ["", html.escape(desc)]
    lines += ["", FOOTER]
    return "\n".join(lines)


def norm(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", clean_title(title).lower())


def run_giveaways(st: dict, giveaways: list[dict]) -> int:
    sent = 0
    for g in giveaways:
        gid = str(g.get("id"))
        if gid in st["giveaways"]:
            st["titles"].setdefault(norm(g.get("title", "")), st["giveaways"][gid])
            continue
        if norm(g.get("title", "")) in st["titles"]:   # уже опубліковано з Epic напряму
            st["giveaways"][gid] = now().date().isoformat()
            continue
        if sent >= MAX_POSTS_PER_RUN and not POST_ALL:
            break
        url = g.get("open_giveaway_url") or g.get("gamerpower_url")
        if post(giveaway_caption(g), g.get("image") or g.get("thumbnail"), ("🎁 Claim now", url)):
            st["giveaways"][gid] = now().date().isoformat()
            st["titles"][norm(g.get("title", ""))] = now().date().isoformat()
            sent += 1
            time.sleep(3)
    return sent


# ---------- знижки (CheapShark, Steam) ----------
def good_deals() -> list[dict]:
    r = requests.get(DEALS_URL, headers=UA, timeout=30)
    r.raise_for_status()
    data = r.json()
    if not isinstance(data, list):
        print("cheapshark:", str(data)[:200])
        return []
    out = []
    for d in data:
        try:
            ok = (float(d["savings"]) >= DEAL_MIN_SAVINGS
                  and int(d.get("steamRatingPercent") or 0) >= 80
                  and int(d.get("steamRatingCount") or 0) >= DEAL_MIN_REVIEWS
                  and float(d["salePrice"]) > 0 and d.get("steamAppID"))
        except (KeyError, ValueError):
            ok = False
        if ok:
            out.append(d)
    return out


def deal_caption(d: dict) -> str:
    pct = round(float(d["savings"]))
    title = html.escape(d["title"])
    return "\n".join([
        f"🔥 <b>-{pct}%: {title}</b>",
        "",
        "🖥 PC · Steam",
        f"💰 <s>${d['normalPrice']}</s> → <b>${d['salePrice']}</b>",
        f"⭐ {html.escape(d.get('steamRatingText') or '')}: {d['steamRatingPercent']}% "
        f"of {int(d['steamRatingCount']):,} reviews",
        "",
        FOOTER,
    ])


def run_deals(st: dict) -> int:
    today = now().date().isoformat()
    if st["deals_day"].get("date") != today:
        st["deals_day"] = {"date": today, "count": 0}
    if st["deals_day"]["count"] >= DEALS_PER_DAY or (now().hour not in DEALS_HOURS_UTC and not POST_ALL):
        return 0
    # рівномірно протягом дня: не більше однієї знижки за запуск (POST_ALL — до денного ліміту)
    sent = 0
    for d in good_deals():
        if st["deals_day"]["count"] >= DEALS_PER_DAY:
            break
        if d["gameID"] in st["deals"]:
            continue
        app = d["steamAppID"]
        img = f"https://cdn.akamai.steamstatic.com/steam/apps/{app}/header.jpg"
        if post(deal_caption(d), img, ("🛒 Open on Steam", f"https://store.steampowered.com/app/{app}/")):
            st["deals"][d["gameID"]] = today
            st["deals_day"]["count"] += 1
            sent += 1
            time.sleep(3)
            if not POST_ALL:
                break
    return sent


# ---------- анонс Epic у день роздачі ----------
def _iso(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def epic_upcoming() -> list[dict]:
    """Майбутні безкоштовні ігри Epic: [{title, start, end, image, mystery}]."""
    r = requests.get(EPIC_URL, headers=UA, timeout=30)
    r.raise_for_status()
    out = []
    for e in r.json()["data"]["Catalog"]["searchStore"]["elements"]:
        for block in (e.get("promotions") or {}).get("upcomingPromotionalOffers") or []:
            for o in block.get("promotionalOffers") or []:
                if (o.get("discountSetting") or {}).get("discountPercentage") != 0:
                    continue  # знижка, а не безкоштовно
                imgs = {i["type"]: i["url"] for i in e.get("keyImages") or []}
                mystery = "mystery" in e["title"].lower()
                out.append({
                    "title": e["title"], "start": _iso(o["startDate"]), "end": _iso(o["endDate"]),
                    "mystery": mystery,
                    "worth": (((e.get("price") or {}).get("totalPrice") or {}).get("fmtPrice") or {}).get("originalPrice"),
                    "image": imgs.get("VaultClosed") or imgs.get("DieselStoreFrontWide") or imgs.get("OfferImageWide")
                             or imgs.get("Thumbnail"),
                })
    return out


def epic_current() -> list[dict]:
    """Ігри Epic, безкоштовні просто зараз (щоб викласти одразу після старту)."""
    r = requests.get(EPIC_URL, headers=UA, timeout=30)
    r.raise_for_status()
    out = []
    for e in r.json()["data"]["Catalog"]["searchStore"]["elements"]:
        for block in (e.get("promotions") or {}).get("promotionalOffers") or []:
            for o in block.get("promotionalOffers") or []:
                if (o.get("discountSetting") or {}).get("discountPercentage") != 0:
                    continue
                start, end = _iso(o["startDate"]), _iso(o["endDate"])
                if not start <= now() < end or "mystery" in e["title"].lower():
                    continue
                slug = e.get("productSlug") or next(
                    (m.get("pageSlug") for m in (e.get("catalogNs") or {}).get("mappings") or [] if m.get("pageSlug")), None)
                imgs = {i["type"]: i["url"] for i in e.get("keyImages") or []}
                price = ((e.get("price") or {}).get("totalPrice") or {}).get("fmtPrice") or {}
                out.append({
                    "title": e["title"], "end": end, "description": e.get("description") or "",
                    "worth": price.get("originalPrice"),
                    "url": f"https://store.epicgames.com/en-US/p/{slug}" if slug else EPIC_PAGE,
                    "image": imgs.get("OfferImageWide") or imgs.get("DieselStoreFrontWide") or imgs.get("Thumbnail"),
                })
    return out


def run_epic_now(st: dict) -> int:
    sent = 0
    for g in epic_current():
        key = norm(g["title"])
        if key in st["titles"]:
            continue
        w = g.get("worth")
        lines = [f"🎁 <b>FREE: {html.escape(g['title'])}</b>", "", "🖥 PC · Epic Games Store",
                 f"💰 <s>{html.escape(w)}</s> → <b>FREE</b> — keep it forever" if w and w not in ("0", "Free")
                 else "💰 <b>FREE</b> — keep it forever",
                 f"⏰ Until {g['end']:%b} {g['end'].day}, {drop_time(g['end'])}"]
        desc = short(g["description"], 300)
        if desc and desc.lower() != g["title"].lower():
            lines += ["", html.escape(desc)]
        lines += ["", FOOTER]
        if post("\n".join(lines), g["image"], ("🎁 Claim now", g["url"])):
            st["titles"][key] = now().date().isoformat()
            sent += 1
    return sent


def drop_time(t: datetime) -> str:
    eu = t.astimezone(ZoneInfo("Europe/Berlin"))
    us = t.astimezone(ZoneInfo("America/New_York"))
    return (f"{eu:%H:%M} {eu.tzname()} · {us:%-I %p} {us.tzname()} · {t:%H:%M} UTC")


def teaser_caption(games: list[dict]) -> str:
    start = games[0]["start"]
    if all(g["mystery"] for g in games):
        head = ["⏳ <b>Epic Games drops a new MYSTERY game today!</b>", "",
                "🎁 What is it? Nobody knows yet — it's free to keep forever."]
    else:
        head = ["⏳ <b>Today Epic Games gives away a new free game!</b>", ""]
        for g in games:
            name = "🎁 Mystery game" if g["mystery"] else f"🎁 <b>{html.escape(g['title'])}</b>"
            w = g.get("worth")
            if w and w not in ("0", "Free") and not g["mystery"]:
                name += f" — <s>{html.escape(w)}</s> → <b>FREE</b>"
            head.append(name)
    end = games[0]["end"]
    return "\n".join(head + [
        f"🕔 Unlocks at {drop_time(start)}",
        f"📅 Free until {end:%b} {end.day}",
        "",
        "We'll post the claim link here the moment it's live — stay tuned! 🔔",
        "",
        FOOTER,
    ])


def run_epic_teaser(st: dict) -> int:
    n = now()
    groups: dict[str, list[dict]] = {}
    for g in epic_upcoming():
        if g["start"] - timedelta(hours=TEASER_HOURS_BEFORE) <= n < g["start"]:
            groups.setdefault(g["start"].isoformat(), []).append(g)
    sent = 0
    for key, games in sorted(groups.items()):
        if key in st["teasers"]:
            continue
        img = next((g["image"] for g in games if not g["mystery"] and g["image"]), None) or games[0]["image"]
        if post(teaser_caption(games), img, ("🔔 Epic free games page", EPIC_PAGE)):
            st["teasers"][key] = n.date().isoformat()
            sent += 1
    return sent


# ---------- недільний дайджест ----------
def run_digest(st: dict, giveaways: list[dict]) -> int:
    n = now()
    today = n.date().isoformat()
    if n.weekday() != DIGEST_WEEKDAY or n.hour < DIGEST_HOUR_UTC or st["digest"] == today:
        return 0
    if not giveaways:
        return 0
    lines = ["🗓 <b>Free this week</b> — grab them before they're gone:", ""]
    for g in giveaways[:15]:
        title = html.escape(clean_title(g.get("title", "")))
        url = html.escape(g.get("open_giveaway_url") or g.get("gamerpower_url"), quote=True)
        store = html.escape(store_of(g) or "PC")
        end = parse_end(g.get("end_date"))
        until = f" — until {end:%b} {end.day}" if end else ""
        w = g.get("worth", "")
        price = f" <s>{html.escape(w)}</s>" if w and w != "N/A" else ""
        lines.append(f'• <a href="{url}">{title}</a>{price} · {store}{until}')
    lines += ["", FOOTER]
    if tg("sendMessage", chat_id=CHAT, text="\n".join(lines), parse_mode="HTML",
          disable_web_page_preview="true"):
        st["digest"] = today
        return 1
    return 0


def main() -> int:
    if not TOKEN and not DRY_RUN:
        print("TELEGRAM_BOT_TOKEN не задано")
        return 1
    st = load_state()
    total = 0
    try:
        giveaways = active_giveaways()
    except (requests.RequestException, ValueError) as e:
        print("gamerpower error:", e)
        giveaways = []
    print(f"active giveaways: {len(giveaways)}")
    # спершу запам'ятати назви вже опублікованого, потім Epic напряму, потім решта
    for g in giveaways:
        if str(g.get("id")) in st["giveaways"]:
            st["titles"].setdefault(norm(g.get("title", "")), st["giveaways"][str(g.get("id"))])
    for step in (run_epic_teaser, run_epic_now):
        try:
            total += step(st)
        except (requests.RequestException, ValueError, KeyError, TypeError) as e:
            print("epic error:", e)
    total += run_giveaways(st, giveaways)
    try:
        total += run_deals(st)
    except (requests.RequestException, ValueError) as e:
        print("cheapshark error:", e)
    total += run_digest(st, giveaways)
    print(f"posted: {total}")
    if not DRY_RUN:
        save_state(st)
    return 0


if __name__ == "__main__":
    sys.exit(main())
