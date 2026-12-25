"""Recap-Aufräumen: nocodb_sync --delete-feature / --rename (gemockt)."""
import json
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
os.environ.setdefault("NOCODB_API_URL", "http://localhost:8090")
os.environ.setdefault("NOCODB_API_TOKEN", "test_token")
os.environ.setdefault("NOCODB_BASE_ID", "test_base")

from scripts.nocodb_sync import delete_feature, rename_feature  # noqa: E402

ROWS = [
    {"Id": 1, "Name": "Feature A", "Status": "idea"},
    {"Id": 2, "Name": "Bug: X (nicht erst am Flow-Ende)", "Status": "done"},
    {"Id": 3, "Name": "Feature A", "Status": "idea"},
    {"Id": 4, "Name": "Feature A plus", "Status": "idea"},
]


@patch("scripts.nocodb_sync.requests.delete")
@patch("scripts.nocodb_sync._get_all_rows", return_value=ROWS)
def test_delete_removes_all_rows_with_exact_name(mock_rows, mock_delete):
    assert delete_feature("tbl", "Feature A") == 2
    mock_delete.assert_called_once()
    assert mock_delete.call_args[1]["json"] == [{"Id": 1}, {"Id": 3}]
    assert mock_delete.call_args[0][0].endswith("/api/v2/tables/tbl/records")


@patch("scripts.nocodb_sync.requests.delete")
@patch("scripts.nocodb_sync._get_all_rows", return_value=ROWS)
def test_delete_matches_name_with_brackets_and_commas(mock_rows, mock_delete):
    assert delete_feature("tbl", "Bug: X (nicht erst am Flow-Ende)") == 1
    assert mock_delete.call_args[1]["json"] == [{"Id": 2}]


@patch("scripts.nocodb_sync.requests.delete")
@patch("scripts.nocodb_sync._get_all_rows", return_value=ROWS)
def test_delete_unknown_name_sends_nothing(mock_rows, mock_delete):
    assert delete_feature("tbl", "Feature") == 0
    mock_delete.assert_not_called()


@patch("scripts.nocodb_sync.requests.delete")
@patch("scripts.nocodb_sync._get_all_rows", return_value=ROWS)
def test_delete_raises_on_http_error(mock_rows, mock_delete):
    mock_delete.return_value.raise_for_status.side_effect = RuntimeError("404")
    with pytest.raises(RuntimeError):
        delete_feature("tbl", "Feature A plus")


@patch("scripts.nocodb_sync.requests.patch")
@patch("scripts.nocodb_sync._get_all_rows", return_value=ROWS)
def test_rename_patches_only_name(mock_rows, mock_patch):
    assert rename_feature("tbl", "Feature A plus", "Feature A+") == 1
    assert mock_patch.call_args[1]["json"] == [{"Id": 4, "Name": "Feature A+"}]


@patch("scripts.nocodb_sync.requests.patch")
@patch("scripts.nocodb_sync._get_all_rows", return_value=ROWS)
def test_rename_unknown_name_sends_nothing(mock_rows, mock_patch):
    assert rename_feature("tbl", "gibt es nicht", "neu") == 0
    mock_patch.assert_not_called()


SCRIPT = Path(__file__).parent.parent / "scripts" / "nocodb_sync.py"


def _cli(*args):
    env = {**os.environ, "NOCODB_API_URL": "http://localhost:8090"}
    return subprocess.run([sys.executable, str(SCRIPT), *args],
                          capture_output=True, text=True, env=env, timeout=10)


def test_cli_rename_requires_to():
    r = _cli("--slug", "x", "--rename", "Alt")
    assert r.returncode == 2
    assert "--rename requires --to" in r.stderr


def test_cli_delete_requires_slug():
    r = _cli("--delete-feature", "Alt")
    assert r.returncode == 2
    assert "require --slug" in r.stderr


@patch("scripts.nocodb_sync.requests.delete")
@patch("scripts.nocodb_sync._get_all_rows",
       return_value=[{"Id": 7, "Name": "Feature A ", "Status": "idea"}])
def test_delete_ignores_surrounding_whitespace(mock_rows, mock_delete):
    assert delete_feature("tbl", "Feature A") == 1
    assert mock_delete.call_args[1]["json"] == [{"Id": 7}]


@patch("scripts.nocodb_sync.requests.get")
def test_get_all_rows_raises_on_http_error(mock_get):
    from scripts.nocodb_sync import _get_all_rows
    mock_get.return_value.raise_for_status.side_effect = RuntimeError("401")
    mock_get.return_value.json.return_value = {"list": []}
    with pytest.raises(RuntimeError):
        _get_all_rows("tbl")
