"""Relate itself works: in-process, persistent single-file, Cypher, params, no image-blob."""

import relate


def test_relate_version():
    assert relate.__version__ != ""


def test_persistent_single_file_and_params(tmp_path):
    store = str(tmp_path / "x.rl")
    with relate.connect(store, read_only=False) as conn:
        conn.execute("CREATE (c:Country {iso:'BR', name:$name})", {"name": "Brazil"})
        conn.flush()
    with relate.connect(store, read_only=True) as conn:
        rows = [dict(r) for r in conn.execute("MATCH (c:Country {iso:$iso}) RETURN c.name AS name", {"iso": "BR"}).fetchall()]
    assert rows == [{"name": "Brazil"}]


def test_raw_bytes_are_list_not_image_blob(tmp_path):
    """Relate stores a BINARY *result* type, but raw bytes params round-trip as LIST<INTEGER>;
    image binaries should live as files + `Image` links, not as graph properties."""
    store = str(tmp_path / "b.rl")
    with relate.connect(store, read_only=False) as conn:
        conn.execute("CREATE (n:Blob {id:'b', data:$d})", {"d": b"\x89PNG\x00\x01"})
        val = conn.execute("MATCH (n:Blob {id:'b'}) RETURN n.data AS data").fetchall()[0]["data"]
    assert isinstance(val, list)
    assert val == [0x89, 0x50, 0x4E, 0x47, 0x00, 0x01]
