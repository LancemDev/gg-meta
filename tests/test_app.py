from fastapi.testclient import TestClient

from gg_meta.app import app

client = TestClient(app)


def test_health():
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True and body["app"] == "gg-meta"
    assert body["relateVersion"]


def test_scope_and_countries():
    s = client.get("/api/scope").json()
    assert s["count"] == 5
    names = {c["name"] for c in s["featuredCountries"]}
    assert names == {"Brazil", "India", "Kenya", "Italy", "Australia"}
    assert len(client.get("/api/countries").json()) == 5


def test_map_endpoints():
    m = client.get("/api/map/country/IN").json()
    assert m["country"]["name"] == "India"
    assert m["regions"] and m["metas"] and m["languages"]
    r = client.get("/api/map/region/IN-KA").json()
    assert r["region"]["name"] == "Karnataka"
    assert r["uniqueMetas"]
    assert client.get("/api/map/country/XX").status_code == 404


def test_filter_endpoint():
    rows = client.get("/api/filter", params={"meta_type": "language"}).json()
    assert rows and all(m["type"] == "language" for m in rows)


def test_autocomplete_and_quiz_endpoints():
    sug = client.get("/api/autocomplete", params={"q": "ital", "kinds": "country"}).json()
    assert any(s["label"] == "Italy" for s in sug)
    assert client.get("/api/quiz").status_code == 200
    chk = client.post("/api/quiz/check", json={"answer": "Brazil", "country_iso": "BR"}).json()
    assert chk["correct"] is True


def test_chat_endpoint():
    r = client.post("/api/chat", json={"query": "left hand driving", "limit": 3}).json()
    assert r["usedRelate"] is True and r["answers"]


def test_serves_ui_and_images_dir():
    r = client.get("/")
    assert r.status_code == 200 and "gg-meta" in r.text
