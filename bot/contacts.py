"""Витягування контактів (телефон, e-mail, Telegram/WhatsApp) з тексту оголошення."""
import re

from . import config

PHONE = re.compile(
    r"(?<![\d/])("
    r"\+?\s?(?:420|380|421|48)[\s .-]?\d{2,3}[\s .-]?\d{3}[\s .-]?\d{3,4}"  # з кодом країни
    r"|(?<!\d)[2-7]\d{2}[\s .-]?\d{3}[\s .-]?\d{3}"                         # чеський без коду
    r")(?![\d])"
)
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
TG_USER = re.compile(r"(?<![\w@/])@([A-Za-z]\w{4,31})\b")
LINK = re.compile(r"(?:https?://)?(?:t\.me|wa\.me|api\.whatsapp\.com/send\?phone=|viber://chat\?number=)/?([+\w]{5,32})", re.I)


def _norm_phone(p: str) -> str:
    d = re.sub(r"\D", "", p)
    if len(d) == 9:
        d = "420" + d
    return "+" + d


def extract(text: str, links: list[str] | None = None, skip_users: set[str] | None = None) -> list[str]:
    """Повертає список контактів у вигляді, придатному для поста (без дублів)."""
    skip = {u.lower() for u in (skip_users or set())} | config.OWN_CHATS
    out: list[str] = []

    def add(x: str):
        if x not in out:
            out.append(x)

    for m in PHONE.finditer(text):
        raw = m.group(1)
        digits = re.sub(r"\D", "", raw)
        if len(digits) == 9 and re.fullmatch(r"\d{9}", raw.strip()) and digits.startswith(("2", "3", "4", "5")):
            continue  # схоже на id/суму, а не на мобільний
        add(_norm_phone(raw))
    for m in EMAIL.finditer(text):
        add(m.group(0))
    for m in TG_USER.finditer(text):
        u = m.group(1)
        if u.lower() not in skip and not u.lower().endswith("bot"):
            add("@" + u)
    for src in [text, *(links or [])]:
        for m in LINK.finditer(src):
            v = m.group(1)
            if "t.me" in m.group(0).lower():
                if v.startswith("+") or v.lower() in skip or v.lower() in {"s", "joinchat", "share"} or v.lower().endswith("bot"):
                    continue
                add("@" + v)
            else:
                add(_norm_phone(v) if v.strip("+").isdigit() else v)
    return out[:3]


def strip_noise(text: str) -> str:
    """Прибирає хештеги, посилання на канали-джерела і порожні рядки."""
    text = re.sub(r"(?<!\w)#\w+", "", text)
    text = re.sub(r"https?://t\.me/\S+", "", text)
    lines = [ln.rstrip() for ln in text.split("\n")]
    lines = [ln for ln in lines if ln.strip() and not re.fullmatch(r"[\s.,;:|·-]*", ln)]
    return "\n".join(lines)
