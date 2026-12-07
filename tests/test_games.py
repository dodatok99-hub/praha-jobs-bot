from datetime import datetime, timedelta, timezone

import games.__main__ as g


def test_clean_title():
    assert g.clean_title("Dwarven Realms (Steam) Key Giveaway") == "Dwarven Realms"
    assert g.clean_title("Strange Antiquities (Epic Games) Giveaway") == "Strange Antiquities"


def test_store_and_label():
    item = {"platforms": "PC, Epic Games Store", "title": "X (Epic Games) Giveaway", "description": ""}
    assert g.store_of(item) == "Epic Games Store"
    assert g.platform_label(item) == "PC · Epic Games Store"


def test_caption_has_price_and_end():
    item = {"title": "A & B (Steam) Giveaway", "platforms": "PC, Steam", "worth": "$9.99",
            "end_date": "2026-12-10 23:59:00", "description": "Nice game"}
    cap = g.giveaway_caption(item)
    assert "FREE: A &amp; B" in cap and "<s>$9.99</s>" in cap and "Until Dec 10, 23:59 UTC" in cap
    assert len(cap) <= 1024


def test_mobile_and_expired_filtered(monkeypatch):
    past = (datetime.now(timezone.utc) - timedelta(days=1)).strftime("%Y-%m-%d %H:%M:%S")
    data = [
        {"id": 1, "status": "Active", "type": "Game", "platforms": "Android", "end_date": "N/A"},
        {"id": 2, "status": "Active", "type": "Game", "platforms": "PC, Steam", "end_date": past},
        {"id": 3, "status": "Active", "type": "Game", "platforms": "PC, Steam", "end_date": "N/A", "worth": "$5"},
    ]

    class R:
        def raise_for_status(self): pass
        def json(self): return data

    monkeypatch.setattr(g.requests, "get", lambda *a, **k: R())
    assert [x["id"] for x in g.active_giveaways()] == [3]
