"""Запуск: python -m bot   (DRY_RUN=1 — лише показати, що було б опубліковано)."""
import html
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

from . import config, contacts, filters, sources, translate

STATE = Path(__file__).resolve().parent.parent / "state" / "seen.json"
DRY = os.getenv("DRY_RUN") == "1"
POST_ALL = os.getenv("POST_ALL") == "1"  # опублікувати все, що є, без ліміту й нічної тиші


PRG = ZoneInfo("Europe/Prague")


def fushka_fresh(item) -> bool:
    """Фушка не старша за добу. У Bazoš лише дата без часу — тоді сьогодні або вчора (за Прагою)."""
    if item.date is None:
        return False
    if item.uid.startswith("bazos:"):
        return (datetime.now(PRG).date() - item.date.date()).days <= 1
    return datetime.now(timezone.utc) - item.date <= timedelta(hours=config.FUSHKA_MAX_AGE_HOURS)


def fresh_enough(item, target: str) -> bool:
    """Фушки — не старші за добу; робота — не старша за MAX_AGE_DAYS. Без дати — не публікуємо."""
    if item.date is None:
        return False
    if target == "fushky":
        return fushka_fresh(item)
    return datetime.now(timezone.utc) - item.date <= timedelta(days=config.MAX_AGE_DAYS, hours=12)


def _dump_item(it) -> dict:
    d = dict(it.__dict__)
    d["date"] = it.date.isoformat() if it.date else None
    d["extra"] = {k: (sorted(v) if isinstance(v, set) else v) for k, v in it.extra.items()}
    return d


def _load_item(d: dict):
    d = dict(d)
    d["date"] = datetime.fromisoformat(d["date"]) if d.get("date") else None
    extra = d.get("extra") or {}
    if "skip_users" in extra:
        extra["skip_users"] = set(extra["skip_users"])
    d["extra"] = extra
    return sources.Item(**d)


def load_state() -> dict:
    try:
        st = json.loads(STATE.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        st = {}
    st.setdefault("ids", {})
    st.setdefault("prints", {})
    st.setdefault("pending", {"robota": [], "fushky": []})
    return st


def save_state(st: dict) -> None:
    cutoff = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
    for k in ("ids", "prints"):
        st[k] = {i: t for i, t in st[k].items() if t >= cutoff}
    STATE.parent.mkdir(exist_ok=True)
    STATE.write_text(json.dumps(st, ensure_ascii=False, indent=0, sort_keys=True) + "\n")


def _cut(text: str, n: int) -> str:
    return text if len(text) <= n else text[:n].rsplit(" ", 1)[0] + "…"


def fmt(item, target: str, contact_list: list[str]) -> str:
    """Один пост. Чеське оголошення — українською, оригінал у згорнутому блоці того ж повідомлення."""
    e = html.escape
    title = contacts.strip_noise(item.title)
    body = _cut(contacts.strip_noise(item.text), 700)

    title_uk = body_uk = None
    if config.TRANSLATE and translate.is_czech(f"{title}\n{body}"):
        title_uk = translate.to_ukrainian(title)
        body_uk = translate.to_ukrainian(body) if body else ""
        if title_uk is None or body_uk is None:
            title_uk = body_uk = None

    parts = [f"{'⚡️' if target == 'fushky' else '💼'} <b>{e(title_uk or title)}</b>"]
    if item.pay_text:
        parts.append(f"💰 {e(item.pay_text)}")
    elif item.rate:
        parts.append(f"💰 ~{item.rate} Kč/год")
    if item.location:
        parts.append(f"📍 {e(item.location)}")
    if title_uk is not None:
        if body_uk:
            parts.append("\n" + e(body_uk))
        parts.append("\n<i>🇺🇦 Автопереклад з чеської</i>")
    elif body:
        parts.append("\n" + e(body))
    parts.append("\n📞 Контакт: " + ", ".join(e(c) for c in contact_list))
    if title_uk is not None:
        orig = e(title) + ("\n" + e(body) if body else "")
        parts.append(f"\n<blockquote expandable>🇨🇿 Оригінал:\n{orig}</blockquote>")
    parts.append("\n" + config.FOOTER[target])
    return "\n".join(parts)


def send(chat: str, text: str) -> bool:
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    for _ in range(3):
        try:
            r = requests.post(
                f"https://api.telegram.org/bot{token}/sendMessage",
                json={"chat_id": chat, "text": text, "parse_mode": "HTML", "disable_web_page_preview": True},
                timeout=30,
            )
        except requests.RequestException as ex:  # обрив зʼєднання — пробуємо ще раз, а не падаємо
            print(f"  ! Telegram {chat}: {ex}")
            time.sleep(5)
            continue
        if r.ok:
            return True
        data = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
        wait = data.get("parameters", {}).get("retry_after")
        if wait:
            time.sleep(int(wait) + 1)
            continue
        print(f"  ! Telegram {chat}: {r.status_code} {data.get('description', r.text[:200])}")
        return False
    return False


def _save_pending(st: dict, queue: dict) -> None:
    """Зберігає чергу, відкидаючи вже несвіже. Без дати — лишаємо (перевіримо при публікації)."""
    for t, items in queue.items():
        keep = [i for i in items if i.date is None or fresh_enough(i, t)]
        seen, uniq = set(), []
        for i in keep:
            if i.uid not in seen:
                seen.add(i.uid)
                uniq.append(i)
        st["pending"][t] = [_dump_item(i) for i in uniq[:300]]


def main() -> int:
    now_prg = datetime.now(ZoneInfo("Europe/Prague"))
    night = (not DRY and not POST_ALL and not os.getenv("FORCE")
             and (now_prg.hour >= config.QUIET_FROM or now_prg.hour < config.QUIET_TO))
    if night:
        print(f"Нічна тиша ({now_prg:%H:%M} Прага) — лише збираю, опублікую зранку.")
    elif not DRY and not os.getenv("TELEGRAM_BOT_TOKEN"):
        print("Немає TELEGRAM_BOT_TOKEN"); return 1

    st = load_state()
    stamp = datetime.now(timezone.utc).isoformat()
    # спершу — те, що знайдено раніше й ще не опубліковано (нічні знахідки, залишки ліміту)
    queue = {t: [_load_item(d) for d in st["pending"].get(t, [])] for t in ("robota", "fushky")}
    if any(queue.values()):
        print(f"З черги: робота {len(queue['robota'])}, фушки {len(queue['fushky'])}")

    for name, fn in sources.ALL.items():
        try:
            items = fn()
        except Exception as e:  # noqa: BLE001
            print(f"[{name}] помилка: {e}")
            continue
        taken = 0
        for it in items:
            if it.uid in st["ids"]:
                continue
            st["ids"][it.uid] = stamp
            fp = filters.fingerprint(it.title + it.text)
            if fp in st["prints"]:
                continue
            target = filters.classify(it)
            if not target:
                continue
            if it.date is not None and not fresh_enough(it, target):
                continue  # дата вже відома й не підходить
            st["prints"][fp] = stamp
            queue[target].append(it)
            taken += 1
        print(f"[{name}] знайдено {len(items)}, підходить нових {taken}")

    if night:
        _save_pending(st, queue)
        save_state(st)
        print(f"У черзі на ранок: робота {len(st['pending']['robota'])}, фушки {len(st['pending']['fushky'])}")
        return 0

    posted = 0
    pending = {"robota": [], "fushky": []}
    for target, items in queue.items():
        chat = config.ROBOTA_CHAT if target == "robota" else config.FUSHKY_CHAT
        # чергуємо джерела, свіжіші — першими
        items.sort(key=lambda i: i.date or datetime.now(timezone.utc), reverse=True)
        by_src: dict[str, list] = {}
        for i in items:
            by_src.setdefault(i.source.split()[0], []).append(i)
        mixed = []
        while any(by_src.values()):
            for lst in by_src.values():
                if lst:
                    mixed.append(lst.pop(0))
        limit = 10_000 if POST_ALL else config.MAX_POSTS_PER_RUN[target]
        ready = []
        while mixed and len(ready) < limit:
            it = mixed.pop(0)
            sources.enrich(it)
            if not fresh_enough(it, target):
                print(f"  не свіже, пропущено: {it.title[:60]}")
                continue
            found = contacts.extract(
                f"{it.text}\n{it.extra.get('contact_block', '')}",
                links=it.extra.get("links"),
                skip_users=it.extra.get("skip_users"),
            )
            if not found:
                print(f"  без контакту, пропущено: {it.title[:60]}")
                continue
            key = filters.fingerprint(found[0] + contacts.strip_noise(it.title))
            if key in st["prints"]:
                print(f"  повтор (той самий контакт і назва), пропущено: {it.title[:60]}")
                continue
            st["prints"][key] = stamp
            ready.append((it, found))
        for it, found in ready:
            text = fmt(it, target, found)
            if DRY:
                print(f"\n===== → {chat}\n{text}")
                continue
            if send(chat, text):
                posted += 1
                time.sleep(3)
        pending[target] = mixed  # не встигли — опублікуємо наступного запуску
        if mixed:
            print(f"{target}: ще {len(mixed)} підходящих чекають наступного запуску")

    if not DRY:
        _save_pending(st, pending)
        save_state(st)
    print(f"Опубліковано: {posted}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
