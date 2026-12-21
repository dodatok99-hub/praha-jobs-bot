import vikna.__main__ as v

FORM = """Місто: Прага
Район: Прага 2
Послуга: Комбі-манікюр + покриття гель-лаком
Дата/час: Завтра о 14:30
Ціна зі знижкою: 680 Kč замість 850 Kč
Контакт: @master_nails"""


def test_parse_form():
    f = v.parse_form(FORM)
    assert f["city"] == "Прага" and f["district"] == "Прага 2"
    assert f["contact"] == "@master_nails"


def test_parse_form_needs_city_and_fields():
    assert v.parse_form("Послуга: манікюр") is None
    assert v.parse_form(FORM.replace("Прага\n", "Відень\n", 1)) is None


def test_hashtags():
    assert v.hashtags(v.parse_form(FORM)) == "#Прага #Прага2 #манікюр"
    brno = v.parse_form(FORM.replace("Місто: Прага", "Місто: Brno").replace("Прага 2", "Брно-центр")
                        .replace("Комбі-манікюр + покриття гель-лаком", "Ламінування вій + корекція брів"))
    assert v.hashtags(brno) == "#Брно #БрноЦентр #вії #брови"


def test_district_without_city_prefix():
    f = v.parse_form(FORM.replace("Район: Прага 2", "Район: Žižkov"))
    assert "#ПрагаŽižkov" in v.hashtags(f)


def test_post_text_escapes_html():
    f = v.parse_form(FORM.replace("@master_nails", "<b>x</b>"))
    assert "&lt;b&gt;x&lt;/b&gt;" in v.post_text(f)
