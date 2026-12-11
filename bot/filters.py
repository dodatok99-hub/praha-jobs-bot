"""Визначення оплати, міста, типу (робота/фушка) і відсів скаму."""
import hashlib
import re

from . import config

PRAGUE = re.compile(r"\b(prah|praz|prag|прага|празі|праге|праги|прагу|прагою)", re.I)

ABROAD = re.compile(
    r"(zahrani[čc]|n[ěe]mecko|n[ée]mecku|nizozem|holand|rakousk|polsko|slovensko|"
    r"німеччин|германи|польщ|польш|нідерланд|голланд|австрі|австри|словаччин|"
    r"germany|netherlands|poland|austria|hambur|mnichov|berl[íi]n|v[íi]de[ňn]|dr[áa]ž[ďd]an|"
    r"гамбург|мюнхен|берлін|берлин|відень|вена|варшав)",
    re.I,
)

SCAM = re.compile(
    r"(p[řr]edplat|z[áa]loh[au] (za|na) |poplat(ek|ky) za|zaplat[íi]te|"
    r"передоплат|предоплат|оплат\w* за (навчання|оформлення|документ|візу|вакансі)|"
    r"плат\w* за (оформлення|візу|документ)|віза за гроші|"
    r"crypto|krypto|крипт|invest|інвест|инвест|forex|onlyfans|eskort|escort|erotic|erotick|"
    r"webcam|вебкам|модел\w* для (фото|відео)|sex|секс|"
    r"pr[áa]ce z domova|робота з дому|работа из дома|пасивн\w* дохід|пассивн\w* доход|"
    r"telegram-?бот.*заробіт|казино|casino|ставк[иі] на спорт)",
    re.I,
)

# Фушка = разова коротка робота: на сьогодні/завтра, на кілька годин, переїзд, оплата одразу.
FUSHKA = re.compile(
    r"(jednor[áa]zov|\bdnes\b|z[íi]tra|na jeden den|na (p[áa]r|n[ěe]kolik) hodin|st[ěe]hov|"
    r"v[ýy]plat\w* (ihned|hned|hotov|denn|na ruku|po sm[ěe]n|v hotovosti)|pen[íi]ze (ihned|hned|na ruku)|"
    r"фушк|разов|на (один )?день|на пару (годин|часов)|на кілька годин|на несколько часов|"
    r"сьогодні|сегодня|завтра|переїзд|переезд|"
    r"оплат\w* (одразу|відразу|сразу|в кінці дня|в конце дня|щодня|каждый день|після зміни|после смены|на руки))",
    re.I,
)

# Ознаки звичайної (регулярної/довгострокової) роботи — це не фушка, навіть якщо є «brigáda».
REGULAR = re.compile(
    r"(dlouhodob|\bHPP\b|pln[ýy] [úu]vaz|zkr[áa]cen[ýy] [úu]vaz|podle pot[řr]eby|ob[čc]asn|pravideln|"
    r"trval|nástup|smlouv|постійн|довгостроков|долгосрочн|офіційн\w* працевлашт|официальн\w* трудоустр|"
    r"графік|график|на постоянк|на постійн|на постоянной)",
    re.I,
)

_NUM = r"(\d{1,3}(?:[  .,]\d{3})+|\d+)"
_CUR = r"(?:kč|kc|кс|czk|крон\w*|kron\w*|кч|,-)"
HOURLY = re.compile(
    _NUM + r"\s*(?:\+\s*)?" + _CUR + r"?\s*(?:/|за|na|per|в|за 1)\s*"
    r"(?:h\b|hod|hodin|год|час|hour|godz)",
    re.I,
)
MONTHLY = re.compile(_NUM + r"\s*(?:[–-]\s*" + _NUM + r"\s*)?" + _CUR, re.I)


def _to_int(s: str) -> int:
    return int(re.sub(r"[  .,]", "", s))


def _first_num(s: str) -> int:
    m = re.search(_NUM, s)
    return _to_int(m.group(1)) if m else 0


# Суми, що не є зарплатою: бонуси, подарунки, застава, ціна курсу/товару.
NOT_PAY = re.compile(r"(даром|подар|бонус|bonus|zdarma|z[áa]loh|депозит|кешбек|cashback|промокод|"
                     r"вместо|замість|místo|скидк|знижк|sleva)", re.I)


# Голе число біля «Kč» вважаємо ставкою, лише якщо поруч слово про оплату
# (інакше «штраф 500 крон» у новині ставав «~500 Kč/год»).
PAY_WORD = re.compile(r"(оплат|плат[аиуяієм]|платн|зп\b|з/п|зарплат|заробіт|заработ|ставк|mzd|\bplat\b|v[ýy]plat|"
                      r"odm[ěe]n|hodinov|hodinu|\bhod\b|за год|за час|в час|на руки|[čc]ist[ýé]ho|netto|brutto)", re.I)


def hourly_rate(text: str) -> int | None:
    """Найбільша погодинна ставка, яку вдалося знайти в тексті (Kč/год), або None."""
    best = None
    for m in HOURLY.finditer(text):
        v = _to_int(m.group(1))
        if 80 <= v <= 2000:
            best = max(best or 0, v)
    if best:
        return best
    for m in MONTHLY.finditer(text):
        vals = [_to_int(g) for g in m.groups() if g]
        v = max(vals)
        if 15000 <= v <= 300000:          # місячна зарплата
            best = max(best or 0, round(v / config.HOURS_PER_MONTH))
        elif 120 <= v <= 1500:  # число біля «Kč» без «/год» — найімовірніше ставка за годину
            near = text[max(0, m.start() - 40): m.end() + 40]
            if PAY_WORD.search(near) and not NOT_PAY.search(near):
                best = max(best or 0, v)
    return best


# Наркотики, продаж товарів, оренда — не робота.
JUNK = re.compile(
    r"(\bthc\b|\bcbd\b|вейп|vape|weed|канабі|канаби|марихуан|шишк|мефедрон|закладк|наркот|"
    r"продам|продаю|продається|продается|куплю|здам|сдам|оренд|аренд|pronaj[íi]m|prod[áa]m)",
    re.I,
)

# Пропозиції послуг («перевеземо», «вантажне таксі») — це реклама, а не вакансія.
SERVICE = re.compile(
    r"(роботодавці та агенці|работодатели и агентств|розмістити вакансі|разместить ваканси|реклам|"
    r"послуг|услуг|пропонуємо|предлагаем|звертайтесь|обращайтесь|вантажне таксі|грузов\w* такси|"
    r"перевезенн|перевозк|грузоперевоз|плануєте переїзд|планируете переезд|недорого|знижк|скидк|"
    r"nab[íi]z[íi]me (slu[žz]|st[ěe]hov)|st[ěe]hovac[íi] slu[žz]|"
    # платні курси й навчання («Хотите быть парикмахером? Курс… стоимость 24 750 Kč»)
    r"\bкурс(ы|и|ів|ов|у|а|ом|ах)?\b|\bkurz|\bkurs\b|rekvalifik|реквалиф|перекваліф|академ|akademi|academy|"
    r"экзамен|іспит|сертифікат|сертификат|свидетельств\w* о|стоимость обучен|вартість навчан|"
    r"стоимост\w* курс|вартість курс|"
    # спам і промо: каталоги, «1000 крон даром», казино, ставки, рефералки
    r"каталог|katalog|даром|промокод|казино|casino|ставк\w* на спорт|букмекер|реферал|"
    r"заходите в наш|"
    # новини, а не вакансії
    r"новин|новост|\bnews|подорожча|подорожа|інфляц|инфляц|набирає чинност|вступа\w* в силу|законопроект|"
    r"уряд\b|уряду|правительств|міністерств|министерств|zdra[žz]|zpr[áa]vy|"
    r"переходи\w* по ссылк|переходь\w* за посилан)",
    re.I,
)

# У Telegram-групах публікуємо лише те, де справді шукають людей.
HIRING = re.compile(
    r"(\bшука[юємо]|\bищ[уе]м?\b|потрібн|потрібен|потрібна|треба|нужн|требуется|вакансі|вакан|робот[аиу]|работ[аыу]|"
    r"фушк|підробіт|подработ|оплата|платим|платимо|зп\b|з/п|зарплат|hled[áa]m|hled[áa]me|p[řr]ijm|pot[řr]ebuj|brig[áa]d)",
    re.I,
)


# Люди, які самі шукають роботу, — це не пропозиція.
SEEKER = re.compile(
    r"((шукаю|ищу)\b[^.!?\n]{0,30}?(роботу|работу|підробіт|подработ|фушк|приробіт|будь-яку|любую)|"
    r"потрібна фушка|потрібен підробіток|потрібна робота|нужна (работа|подработка|фушка)|"
    r"розгляну (всі|будь-які) варіанти|рассмотрю (все|любые) варианты|"
    r"hled[áa]m (pr[áa]ci|brig[áa]d)|looking for (a )?job)",
    re.I,
)


def classify(item) -> str | None:
    """Повертає 'robota', 'fushky' або None (не публікувати)."""
    text = f"{item.title}\n{item.pay_text}\n{item.text}\n{item.location}"
    if not PRAGUE.search(text):
        return None
    if ABROAD.search(f"{item.title}\n{item.location}"):
        return None
    if SCAM.search(text) or JUNK.search(text):
        return None
    if item.uid.startswith(("tg:", "tgg:")):
        if SERVICE.search(text) or SEEKER.search(text) or not HIRING.search(text):
            return None
    rate = item.rate if item.rate is not None else hourly_rate(text)
    item.rate = rate
    monthly_pay = bool(re.search(r"(měsíc|mesic|/měs|на місяць|в місяць|в месяц|month)", item.pay_text + item.title, re.I)) \
        or (rate is not None and item.pay_text and _first_num(item.pay_text) >= 15000)
    is_fushka = bool(FUSHKA.search(text)) and not REGULAR.search(text) and not monthly_pay
    if is_fushka:
        if rate is not None and rate < config.MIN_HOURLY_FUSHKY:
            return None
        return "fushky"
    if rate is not None and rate >= config.MIN_HOURLY_ROBOTA:
        return "robota"
    return None


def fingerprint(text: str) -> str:
    """Відбиток тексту — щоб одне оголошення з різних каналів не йшло двічі."""
    norm = re.sub(r"[^\w]+", "", text.lower())[:160]
    return hashlib.sha1(norm.encode()).hexdigest()[:16]
