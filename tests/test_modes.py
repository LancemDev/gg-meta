from gg_meta import data


def test_map_country_and_region_unique(store):
    c = data.country("IN", path=store)
    assert c and c["name"] == "India"
    assert any(m["id"] == "in-driving-left" for m in data.country_metas("IN", path=store))
    assert any(r["name"] == "Karnataka" for r in data.country_regions("IN", path=store))
    uniq = data.region_unique_metas("IN-KA", "IN", path=store)
    assert any(m["id"] == "in-kn-karnataka" for m in uniq)


def test_language_view(store):
    it = data.language_view(iso="IT", path=store)
    assert it and it[0]["name"] == "Italian"
    assert "Spanish" in it[0]["similarTo"]
    kn = data.language_view(language="Kannada", path=store)
    assert kn and kn[0]["script"] == "Kannada"
    # India: not one national script
    in_langs = {l["name"] for l in data.language_view(iso="IN", path=store)}
    assert {"Hindi", "Kannada", "Tamil", "Bengali"} <= in_langs


def test_filter_modes(store):
    assert any(m["type"] == "language" for m in data.filter_metas(meta_type="language", path=store))
    assert all(m["reliability"] == "high" for m in data.filter_metas(reliability="high", path=store))
    assert data.filter_metas(country="IN", meta_type="language", path=store)
    assert data.filter_metas(region="IN-KA", path=store)
    assert data.filter_metas(query_text="LEFT", country="AU", path=store)
    assert data.filter_metas(verified=True, path=store) == []  # nothing verified yet
    assert data.filter_metas(min_confidence=0.95, path=store) == []


def test_filter_lat_long(store):
    # Karnataka centroid ~12.97, 77.59 ; Kannada meta applies there
    near = data.filter_metas(lat=12.97, long=77.59, radius_m=5000, path=store)
    assert any(m["id"] == "in-kn-karnataka" for m in near)
    far = data.filter_metas(lat=-33.87, long=151.21, radius_m=1000, meta_type="language", path=store)
    assert not any(m["id"] == "in-kn-karnataka" for m in far)


def test_autocomplete_prevents_misspelling(store):
    labels = [s["label"] for s in data.autocomplete("austr", kinds=("country",), path=store)]
    assert "Australia" in labels
    # accent + case + alias tolerant
    assert data.quiz_check("sao paulo", country_iso="BR", path=store)["correct"] is False  # region != country
    assert data.quiz_check("Brasil", country_iso="BR", path=store)["correct"] is True
    assert data.quiz_check("BRAZIL", country_iso="BR", path=store)["correct"] is True
    assert data.quiz_check("brazl", country_iso="BR", path=store)["correct"] is False


def test_quiz_truth_with_image(store):
    import relate

    with relate.connect(store, read_only=False) as conn:
        conn.execute(
            "MATCH (m:Meta {id:'br-driving-right'}),(c:Country {iso:'BR'}) "
            "CREATE (i:Image {id:'img1', kind:'road', path:'images/BR/x.webp', verified:true}) "
            "CREATE (i)-[:SHOWS_META]->(m), (i)-[:LOCATED_AT]->(c)"
        )
        conn.flush()
    qs = data.quiz_questions(path=store)
    assert qs and qs[0]["truthCountryIso"] == "BR"
    assert any(m["id"] == "br-driving-right" for m in qs[0]["metas"])
    assert qs[0]["image"]["path"] == "images/BR/x.webp"
    assert data.quiz_check("Brazil", country_iso="BR", path=store)["correct"] is True
