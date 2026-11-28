from gg_meta import data
from gg_meta.db import scalar

FEATURED = {"Brazil", "India", "Kenya", "Italy", "Australia"}


def test_seed_counts(store):
    assert scalar("MATCH (n) RETURN count(n) AS n", read_only=True, path=store, default=0) > 0
    assert scalar("MATCH (c:Country) RETURN count(c) AS n", read_only=True, path=store) == 5
    assert scalar("MATCH (m:Meta) RETURN count(m) AS n", read_only=True, path=store) >= 1


def test_featured_countries(store):
    names = {c["name"] for c in data.featured_countries(path=store)}
    assert names == FEATURED


def test_honest_coverage_and_verification(store):
    for c in data.all_countries(path=store):
        assert c.get("featured") is True
        assert c.get("coverageVerified") is False  # not asserted complete
        assert c.get("coverageSource")
    for m in data.filter_metas(path=store):
        assert m.get("verified") is False
        assert m.get("source")


def test_driving_side_correct(store):
    side = {c["name"]: c.get("drivingSide") for c in data.all_countries(path=store)}
    assert side["Brazil"] == "right"
    assert side["Italy"] == "right"
    assert side["India"] == "left"
    assert side["Kenya"] == "left"
    assert side["Australia"] == "left"
