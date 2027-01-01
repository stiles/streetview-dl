import json
import os
import stat

import pytest

from streetview_dl import auth


@pytest.mark.skipif(os.name == "nt", reason="POSIX permissions")
@pytest.mark.parametrize("already_exists", [False, True])
def test_saved_key_is_readable_only_by_owner(tmp_path, monkeypatch, already_exists):
    path = tmp_path / "config.json"
    if already_exists:
        path.write_text("{}")
        path.chmod(0o644)
    monkeypatch.setattr(auth, "get_config_path", lambda: path)

    auth.save_config({"api_key": "x"})

    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert json.loads(path.read_text()) == {"api_key": "x"}
