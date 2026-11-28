from gg_meta.chatbot import chat


def test_chatbot_specific_ranked_answers(store):
    r = chat("kannada script signs", path=store, limit=5)
    assert r["usedRelate"] is True
    assert r["total"] >= 1
    top = r["answers"][0]
    assert "Karnataka" in top["label"] or "India" in top["label"]
    assert top["confidence"] > 0
    assert top["why"]
    assert r["scope"]["note"]
    assert r["llmSynthesis"] is None and r["llmNote"]  # honest retrieval-only


def test_chatbot_region_specific(store):
    r = chat("karnataka", path=store, limit=5)
    assert any(a.get("regionId") == "IN-KA" for a in r["answers"])


def test_chatbot_honest_out_of_scope(store):
    r = chat("north estonia around tallinn", path=store, limit=5)
    assert r["total"] == 0
    assert r["answers"] == []
    assert r["notCovered"]
