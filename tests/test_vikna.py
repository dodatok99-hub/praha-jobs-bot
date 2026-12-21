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


MASTER = """Ім'я/назва: Олена Nails
Місто: Прага
Райони: Прага 2, Прага 10
Послуги: Манікюр, педикюр
Контакт: @olena"""


def test_parse_master_and_match():
    m = v.parse_master(MASTER)
    assert m["districts"] == ["#прага10", "#прага2"] and m["services"] == ["манікюр"]
    st = {"masters": {"1": m, "2": dict(m, districts=["#прага5"]), "3": dict(m, districts=["*"], services=["вії"])}}
    search = v.parse_form("Місто: Прага\nРайон: Прага 10\nПослуга: манікюр\nКоли: завтра\nКонтакт: @k")
    assert [uid for uid, _ in v.matching_masters(st, search)] == ["1"]


def test_master_whole_city():
    m = v.parse_master(MASTER.replace("Прага 2, Прага 10", "вся Прага"))
    assert m["districts"] == ["*"]
    st = {"masters": {"1": m}}
    search = v.parse_form("Місто: Прага\nРайон: Žižkov\nПослуга: манікюр гель\nКоли: завтра\nКонтакт: @k")
    assert len(v.matching_masters(st, search)) == 1


def test_master_needs_fields():
    assert v.parse_master("Місто: Прага\nКонтакт: @x") is None


def test_state_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(v, "STATE", tmp_path / "s.enc")
    monkeypatch.setattr(v, "TOKEN", "123:abc")
    v.save_state({"offset": 5, "users": {"7": {"mode": ""}}, "masters": {}})
    assert b"offset" not in (tmp_path / "s.enc").read_bytes()
    assert v.load_state()["offset"] == 5
