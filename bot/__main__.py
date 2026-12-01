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

from . import config, filters, sources

STATE = Path(__file__).resolve().parent.parent / "state" / "seen.json"
DRY = os.getenv("DRY_RUN") == "1"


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


def fmt(item, target: str) -> str:
    e = html.escape
    parts = [f"{'⚡️' if target == 'fushky' else '💼'} <b>{e(item.title)}</b>"]
    if item.pay_text:
        parts.append(f"💰 {e(item.pay_text)}")
    elif item.rate:
        parts.append(f"💰 ~{item.rate} Kč/год")
    if item.location:
        parts.append(f"📍 {e(item.location)}")
    body = item.text.strip()
    if body:
        if len(body) > 600:
            body = body[:600].rsplit(" ", 1)[0] + "…"
        parts.append("\n" + e(body))
    parts.append(f'\n🔗 <a href="{e(item.url)}">Детальніше / контакт</a> · {e(item.source)}')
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
        for it in mixed[: config.MAX_POSTS_PER_RUN[target]]:
            text = fmt(it, target)
            if DRY:
                print(f"\n===== → {chat}\n{text}")
                continue
            if send(chat, text):
                posted += 1
                time.sleep(3)
        rest = mixed[config.MAX_POSTS_PER_RUN[target]:]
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
