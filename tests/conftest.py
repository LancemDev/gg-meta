import pytest

from gg_meta import seed


@pytest.fixture()
def store(tmp_path):
    p = tmp_path / "gg-meta.rl"
    seed.build(str(p))
    return str(p)
