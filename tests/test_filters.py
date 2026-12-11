from bot import filters
from bot.sources import Item


def it(title, text="", pay="", loc="Praha", kind=None):
    return Item(uid="x", source="t", title=title, text=text, pay_text=pay, location=loc, kind=kind)


def test_hourly_rate():
    assert filters.hourly_rate("платимо 280 Kč/hod") == 280
    assert filters.hourly_rate("Прага 230/година") == 230
    assert filters.hourly_rate("mzda 50 000 Kč měsíčně") == round(50000 / 168)
    assert filters.hourly_rate("bez ceny") is None


def test_classify():
    assert filters.classify(it("Skladník", pay="300 Kč/hod")) == "robota"
    assert filters.classify(it("Skladník", pay="200 Kč/hod")) is None
    assert filters.classify(it("Brigáda stěhování zítra", pay="250 Kč/hod")) == "fushky"
    assert filters.classify(it("Фушка на день, Прага", loc="")) == "fushky"
    assert filters.classify(it("Řidič", pay="60 000 Kč", loc="Brno")) is None
    assert filters.classify(it("Práce", "Platí do", pay="135 861 Kč", loc="Zahraničí Praha")) is None
    assert filters.classify(it("Робота Прага", "потрібна передоплата 2000 крон за оформлення", pay="300 Kč/hod")) is None


def test_contacts():
    from bot import contacts
    t = "Звоніть +420731782070(Viber) або 777 056 647, пишіть @ivan_work, info@firma.cz. #job #byevsi id 227190690"
    assert contacts.extract(t, skip_users={"praga_rabota"}) == ["+420731782070", "+420777056647", "info@firma.cz"]
    assert contacts.extract("пишіть @ivan_work") == ["@ivan_work"]
    assert contacts.extract("тільки опис") == []
    assert contacts.extract("", links=["https://t.me/praga_rabota", "https://t.me/petro_cz"], skip_users={"praga_rabota"}) == ["@petro_cz"]
    assert "#" not in contacts.strip_noise("Робота\n#job\n#Czech")


def test_freshness():
    from datetime import datetime, timedelta, timezone
    from bot.__main__ import fresh_enough
    now = datetime.now(timezone.utc)
    f = lambda uid, d: Item(uid=uid, source="t", title="x", date=d)
    assert fresh_enough(f("tg:a/1", now - timedelta(hours=20)), "fushky")
    assert not fresh_enough(f("tg:a/1", now - timedelta(hours=30)), "fushky")
    assert fresh_enough(f("tg:a/1", now - timedelta(days=4)), "robota")
    assert not fresh_enough(f("tg:a/1", now - timedelta(days=7)), "robota")
    assert not fresh_enough(f("prace:x", None), "robota")


def test_regular_job_is_not_fushka():
    t = ("Do Odpady-Janeček s.r.o. hledáme zkušeného řidiče na brigádu podle potřeby. "
         "Směny domlouváme předem. Odměnu a podmínky brigády probereme po telefonu.")
    assert filters.classify(it("🚛 Řidič C+E na občasnou výpomoc | Praha a okolí", t)) is None
    assert filters.classify(it("Řidič C+E na občasnou výpomoc", t, pay="300 Kč/hod")) == "robota"
    assert filters.classify(it("Stěhování zítra, Praha 5", "4 hodiny, výplata ihned", pay="250 Kč/hod")) == "fushky"
    assert filters.classify(it("Фушка на завтра, переїзд", "Прага 4, оплата одразу", loc="")) == "fushky"


def test_telegram_junk_and_services():
    def tg(title, text):
        return Item(uid="tgg:g/1", source="t", title=title, text=text, location="")
    assert filters.classify(tg("Продам *THC VAPE* 💨🌿", "Прага, доставка, 300 Kč/год")) is None
    assert filters.classify(tg("🚚 ПЛАНИРУЕТЕ ПЕРЕЕЗД? Хотите, чтобы всё прошло быстро", "Прага, звоните")) is None
    assert filters.classify(tg("🚛 ВАНТАЖНЕ ТАКСІ ТА ПЕРЕВЕЗЕННЯ ПО ПРАЗІ ВІД 1 000 Kč!", "")) is None
    assert filters.classify(tg("Потрібно 2 людини завтра на переїзд, Прага 5", "Оплата одразу, 250 Kč/год, +420 777 111 222")) == "fushky"


def test_job_seekers_skipped():
    def tg(title, text=""):
        return Item(uid="tgg:g/1", source="t", title=title, text=text, location="")
    assert filters.classify(tg("Шукаю спокійний підробіток у Празі на 3–4 години на день 🙏")) is None
    assert filters.classify(tg("Потрібна фушка на 16-17 число, хлопець 20 років, пишіть розгляну всі варіанти Прага")) is None
    assert filters.classify(tg("🔥 ФУШКА В ПРАЗІ – ТЕРМІНОВО! 🔥", "Склад, завтра, оплата одразу, +420 777 406 571")) == "fushky"


def test_group_promo_and_permanent():
    def tg(title, text=""):
        return Item(uid="tgg:g/1", source="t", title=title, text=text, location="")
    assert filters.classify(tg("🌟 Увага, роботодавці та агенції!", "Розмістіть вакансію в Празі, оплата за пост")) is None
    assert filters.classify(tg("Нужна женщина в ресторан 170 кс/час. На постоянку. Ресторан в центре на Праге 1.")) is None


def test_paid_course_ad_rejected():
    from bot.sources import Item
    text = ("Реквалификационный курс «Парикмахер» в BC Academy (Прага)\nСтоимость курса — 24 750 Kč вместо 39 500 Kč\n"
            "150 часов практики. Работа после курса. Пишите +420 777 123 456")
    it = Item(uid="tgg:x/1", source="tg", title="Хотите быть парикмахером?", text=text, location="Praha",
              url="", pay_text="", rate=None, kind="", date=None, extra={})
    assert filters.classify(it) is None


def test_courier_job_not_course():
    assert not filters.SERVICE.search("Шукаємо кур'єра, курьер на авто, Прага, 300 Kč/год")


def test_catalog_spam_rejected():
    from bot.sources import Item
    it = Item(uid="tgg:x/2", source="tg",
              title="Если ищете хорошую компанию в Праге - заходите в наш каталог, тут действительно есть из кого выбрать.",
              text="1000 крон даром при регистрации @itsjackeb_6c", location="", url="", pay_text="",
              rate=None, kind="", date=None, extra={})
    assert filters.classify(it) is None
    assert filters.hourly_rate("1000 крон даром при регистрации") is None


def test_real_hourly_still_parsed():
    assert filters.hourly_rate("Plat prvního měsíce 250 Kč/hodinu") == 250
    assert filters.hourly_rate("оплата 300 крон, Прага") == 300


def test_news_rejected():
    from bot.sources import Item
    it = Item(uid="tgg:x/3", source="tg",
              title="З 13 грудня квитки на поїзди в Чехії подорожчають на 2,1 %, штраф зросте до 2500 крон",
              text="Чеські залізниці підвищують тарифи через інфляцію. Знижена сума 500 крон залишиться. "
                   "Leo Express візьме ділянку Прага — Пльзень. @news_CZ2025",
              location="", url="", pay_text="", rate=None, kind="", date=None, extra={})
    assert filters.classify(it) is None
    assert filters.hourly_rate("знижена сума 500 крон залишиться") is None
    assert not filters.HIRING.search("залізниці підвищують тарифи")
