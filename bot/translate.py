"""Безкоштовний офлайн-переклад чеська → українська (моделі Argos Translate, через англійську).

Моделі (~190 МБ) завантажуються один раз і кешуються в GitHub Actions. Якщо щось не так —
повертаємо None, і пост іде мовою оригіналу.
"""
import codecs
import io
import os
import re
import zipfile
from pathlib import Path

import requests

MODELS_DIR = Path(os.getenv("MODELS_DIR", Path(__file__).resolve().parent.parent / "models"))
MODELS = {
    "cs_en": "https://argos-net.com/v1/translate-cs_en-1_9_6.argosmodel",
    "en_uk": "https://argos-net.com/v1/translate-en_uk-1_4.argosmodel",
}

_CZECH_CHARS = re.compile(r"[ěščřžůťďňĚŠČŘŽŮŤĎŇ]")
_CZECH_WORDS = re.compile(r"\b(a|je|na|pro|se|ve|do|nebo|práce|hledáme|mzda|plat|nabízíme|brigáda|hodin)\b", re.I)

# Числа, час, телефони, ціни, e-mail, @нік — не перекладаємо, підставляємо назад.
_PROTECT = re.compile(
    r"(\d{1,2}:\d{2}\s*[–-]\s*\d{1,2}:\d{2}|\d{1,2}:\d{2}"
    r"|\d[\d \u00a0.,]*\d\s*[–-]\s*\d[\d \u00a0.,]*\d(?:,-)?(?:\s*(?:Kč|kč|CZK|Kc))?(?:/\w+)?"
    r"|\d+\s*[–-]\s*\d+"
    r"|\+?\d[\d  .,]*\d(?:,-)?(?:\s*(?:Kč|kč|CZK|Kc))?(?:/\w+)?"
    r"|[\w.+-]+@[\w-]+\.[\w.]+|@\w{4,})"
)

# Типові помилки моделі в темі вакансій.
_FIXES = [
    (r"мото-годин\w*", "Робочий час"), (r"\bДрайвер", "Водій"), (r"\bдрайвер", "водій"),
    (r"Виїзна бригада|Вихідна бригада", "Підробіток на вихідних"), (r"\bбригад\w*", "підробіток"),
    (r"\bБригад\w*", "Підробіток"), (r"\bАсамблея", "Монтаж"), (r"\bБартендер", "Бармен"),
    (r"\bДзвоните", "Телефонуйте"), (r"Що ти гонна\?|Що ви гонна\?", "Що робитимеш?"), (r"\bгонна\b", "будеш"),
    (r"\bITE\s*", ""), (r"\bчистий\b", "чистими"), (r"\s+/\s*ka\b", "/ка"),
]

# Чеські скорочення/слова, які модель не знає — розгортаємо до перекладу.
_PRE = [
    (r"\bbez ŘP\b", "bez řidičského průkazu"), (r"\bŘP\b", "řidičský průkaz"),
    (r"\bzávozník\w*", "pomocník řidiče"), (r"\bZávozník\w*", "Pomocník řidiče"),
    (r"\bHPP\b", "plný úvazek"), (r"\bRozvoz\b", "Doručování"), (r"\brozvoz\b", "doručování"),
    (r"\bbrigád[auy]?\b", "přivýdělek"), (r"\bBrigád[auy]?\b", "Přivýdělek"),
    (r"\bBRIGÁD[AUY]?\b", "PŘIVÝDĚLEK"),
]

_engine = None
_broken = False


def is_czech(text: str) -> bool:
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return False
    latin = sum(c < "Ѐ" for c in letters) / len(letters)
    return latin > 0.7 and bool(_CZECH_CHARS.search(text) or len(_CZECH_WORDS.findall(text)) >= 2)


def _ensure_models() -> None:
    for name, url in MODELS.items():
        target = MODELS_DIR / name
        if (target / "model" / "model.bin").exists():
            continue
        print(f"  завантажую модель перекладу {name}…")
        r = requests.get(url, timeout=600)
        r.raise_for_status()
        with zipfile.ZipFile(io.BytesIO(r.content)) as z:
            root = z.namelist()[0].split("/")[0]
            for member in z.namelist():
                rel = member[len(root) + 1:]
                if not rel or member.endswith("/"):
                    continue
                out = target / rel
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(z.read(member))


def _load():
    global _engine
    if _engine is None:
        import ctranslate2
        import sentencepiece as spm
        from sacremoses import MosesDetokenizer, MosesTokenizer
        from subword_nmt.apply_bpe import BPE

        _ensure_models()
        cs, uk = MODELS_DIR / "cs_en", MODELS_DIR / "en_uk"
        _engine = {
            "bpe": BPE(codecs.open(cs / "bpe.model", encoding="utf-8")),
            "tok": MosesTokenizer("cs"),
            "det": MosesDetokenizer("en"),
            "m1": ctranslate2.Translator(str(cs / "model"), device="cpu"),
            "m2": ctranslate2.Translator(str(uk / "model"), device="cpu"),
            "sp": spm.SentencePieceProcessor(model_file=str(uk / "sentencepiece.model")),
        }
    return _engine


def _translate_lines(lines: list[str]) -> list[str]:
    e = _load()
    src, protected = [], []
    for line in lines:
        ph: list[str] = []

        def keep(m, ph=ph):
            ph.append(m.group(0))
            return f"X{len(ph)}"

        for pat, rep in _PRE:
            line = re.sub(pat, rep, line, flags=re.I if pat.startswith("\\bbez") else 0)
        s = _PROTECT.sub(keep, line.replace(" | ", ", ").replace("|", ","))
        letters = [c for c in s if c.isalpha()]
        if letters and sum(c.isupper() for c in letters) / len(letters) > 0.7:
            s = s.lower().capitalize()  # КАПС модель перекладає погано
        src.append(s)
        protected.append(ph)

    toks = [e["bpe"].process_line(e["tok"].tokenize(s, return_str=True, escape=False)).split() for s in src]
    en = [e["det"].detokenize(" ".join(r.hypotheses[0]).replace("@@ ", "").split())
          for r in e["m1"].translate_batch(toks, beam_size=3, max_batch_size=16)]
    uk = [e["sp"].decode(r.hypotheses[0])
          for r in e["m2"].translate_batch([e["sp"].encode(x, out_type=str) for x in en], beam_size=3, max_batch_size=16)]

    out = []
    for text, ph in zip(uk, protected):
        for i, v in enumerate(ph, 1):
            text = re.sub(rf"X\s?{i}(?!\d)", lambda _m, v=v: v, text, count=1)
        for pat, rep in _FIXES:
            text = re.sub(pat, rep, text)
        out.append(text.strip())
    return out


def to_ukrainian(text: str) -> str | None:
    """Перекладає текст построково. None — якщо переклад недоступний."""
    global _broken
    if _broken:
        return None
    lines = text.split("\n")
    idx = [i for i, ln in enumerate(lines) if re.search(r"[^\W\d_]{2,}", ln)]
    if not idx:
        return text
    try:
        done = _translate_lines([lines[i] for i in idx])
    except Exception as ex:  # noqa: BLE001
        print(f"  ! переклад недоступний: {ex}")
        _broken = _engine is None  # не вдалося навіть завантажити — більше не пробуємо
        return None
    for i, t in zip(idx, done):
        lines[i] = t
    return "\n".join(lines)
