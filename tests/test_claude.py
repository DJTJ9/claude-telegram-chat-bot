import subprocess
from unittest.mock import MagicMock, patch

def test_run_claude_timeout():
    from core.claude import run_claude
    with patch("subprocess.run", side_effect=subprocess.TimeoutExpired("claude", 1200)):
        result = run_claude("test")
    assert "Timeout" in result

def test_run_claude_parse_returns_empty_on_timeout():
    from core.claude import run_claude_parse
    with patch("subprocess.run", side_effect=subprocess.TimeoutExpired("claude", 30)):
        result = run_claude_parse("test", "sys")
    assert result == "{}"

def test_run_claude_with_history_builds_context():
    from core.claude import run_claude_with_history
    history = {
        123: [
            {"role": "user", "content": "Hallo"},
            {"role": "assistant", "content": "Hi"},
        ]
    }
    with patch("core.claude.run_claude", return_value="Antwort") as mock:
        result, new_history = run_claude_with_history(123, "neue Frage", history)
    call_prompt = mock.call_args[0][0]
    assert "Hallo" in call_prompt
    assert result == "Antwort"
    assert len(new_history[123]) == 4


def test_run_claude_sets_dev_pending_skip():
    from core.claude import run_claude
    with patch("core.claude.subprocess.run") as mock_run:
        mock_run.return_value = MagicMock(stdout="ok", stderr="")
        run_claude("test")
        run_claude("test", automated=True)
    plain, automated = (c.kwargs["env"] for c in mock_run.call_args_list)
    assert plain["DEV_PENDING_SKIP"] == "1"
    assert automated["DEV_PENDING_SKIP"] == "1" and automated["CLAUDE_AUTOMATED"] == "1"


def test_run_claude_parse_sets_dev_pending_skip(tmp_path):
    from core.claude import run_claude_parse
    with patch("core.claude.subprocess.run") as mock_run:
        mock_run.return_value = MagicMock(stdout="{}", stderr="")
        run_claude_parse("p", "s", work_dir=str(tmp_path))
    assert mock_run.call_args.kwargs["env"]["DEV_PENDING_SKIP"] == "1"


def test_teach_spawn_sets_dev_pending_skip():
    from pathlib import Path
    src = (Path(__file__).parent.parent / "bots" / "teach.py").read_text(encoding="utf-8")
    assert '"CLAUDE_AUTOMATED": "1", "DEV_PENDING_SKIP": "1"' in src
