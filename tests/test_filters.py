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
