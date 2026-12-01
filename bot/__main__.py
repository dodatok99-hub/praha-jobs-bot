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

from . import config, contacts, filters, sources

STATE = Path(__file__).resolve().parent.parent / "state" / "seen.json"
DRY = os.getenv("DRY_RUN") == "1"


PRG = ZoneInfo("Europe/Prague")


def is_today(item) -> bool:
    """Оголошення опубліковане сьогодні за празьким часом (без дати — не вважаємо сьогоднішнім)."""
    if item.date is None:
        return False
    if item.uid.startswith("bazos:"):  # у Bazoš лише дата без часу
        return item.date.date() == datetime.now(PRG).date()
    return item.date.astimezone(PRG).date() == datetime.now(PRG).date()


def load_state() -> dict:
    try:
        return json.loads(STATE.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return {"ids": {}, "prints": {}}


def save_state(st: dict) -> None:
    cutoff = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
    for k in ("ids", "prints"):
        st[k] = {i: t for i, t in st[k].items() if t >= cutoff}
    STATE.parent.mkdir(exist_ok=True)
    STATE.write_text(json.dumps(st, ensure_ascii=False, indent=0, sort_keys=True) + "\n")


def fmt(item, target: str, contact_list: list[str]) -> str:
    e = html.escape
    parts = [f"{'⚡️' if target == 'fushky' else '💼'} <b>{e(contacts.strip_noise(item.title))}</b>"]
    if item.pay_text:
        parts.append(f"💰 {e(item.pay_text)}")
    elif item.rate:
        parts.append(f"💰 ~{item.rate} Kč/год")
    if item.location:
        parts.append(f"📍 {e(item.location)}")
    body = contacts.strip_noise(item.text)
    if body:
        if len(body) > 700:
            body = body[:700].rsplit(" ", 1)[0] + "…"
        parts.append("\n" + e(body))
    parts.append("\n📞 Контакт: " + ", ".join(e(c) for c in contact_list))
    parts.append("\n" + config.FOOTER[target])
    return "\n".join(parts)


def send(chat: str, text: str) -> bool:
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    for _ in range(3):
        r = requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat, "text": text, "parse_mode": "HTML", "disable_web_page_preview": True},
            timeout=30,
        )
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


def main() -> int:
    now_prg = datetime.now(ZoneInfo("Europe/Prague"))
    if not DRY and not os.getenv("FORCE") and (now_prg.hour >= config.QUIET_FROM or now_prg.hour < config.QUIET_TO):
        print(f"Нічна тиша ({now_prg:%H:%M} Прага) — пропускаю.")
        return 0
    if not DRY and not os.getenv("TELEGRAM_BOT_TOKEN"):
        print("Немає TELEGRAM_BOT_TOKEN"); return 1

    st = load_state()
    stamp = datetime.now(timezone.utc).isoformat()
    queue = {"robota": [], "fushky": []}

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
            if target == "fushky" and not is_today(it):
                continue  # фушки — лише ті, що з'явились сьогодні
            st["prints"][fp] = stamp
            queue[target].append(it)
            taken += 1
        print(f"[{name}] знайдено {len(items)}, підходить нових {taken}")

    posted = 0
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
        limit = config.MAX_POSTS_PER_RUN[target]
        ready = []
        while mixed and len(ready) < limit:
            it = mixed.pop(0)
            sources.enrich(it)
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
        rest = mixed
        for it in rest:  # не встигли — опублікуємо наступного запуску
            st["ids"].pop(it.uid, None)
            st["prints"].pop(filters.fingerprint(it.title + it.text), None)
        if rest:
            print(f"{target}: ще {len(rest)} підходящих чекають наступного запуску")

    if not DRY:
        save_state(st)
    print(f"Опубліковано: {posted}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
