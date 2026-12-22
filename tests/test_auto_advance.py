import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import auto_advance as aa  # noqa: E402

FIX = Path(__file__).parent / "fixtures"


def fx(name):
    return (FIX / name).read_text(encoding="utf-8")


BUSY, EMPTY, TYPED = fx("pane_busy.txt"), fx("pane_idle_empty.txt"), fx("pane_idle_typed.txt")


class Env:
    """Fakes: simulated clock (sleep advances it), recorded sends/notifies."""

    def __init__(self, frames=None, capture_fn=None):
        self.t = 0.0
        self.sent = []
        self.notes = []
        self.frames = list(frames or [])
        self.i = 0
        self.capture_fn = capture_fn
        self.demoted = []

    def clock(self):
        return self.t

    def sleep(self, s):
        self.t += s

    def capture(self, pane):
        if self.capture_fn:
            return self.capture_fn(self)
        f = self.frames[min(self.i, len(self.frames) - 1)]
        self.i += 1
        return f

    def send(self, pane, text):
        self.sent.append((pane, text))

    def notify(self, msg):
        self.notes.append(msg)

    def demote(self, sid):
        self.demoted.append(sid)
        return 1

    def run(self, tmp_path, pane="%5"):
        return aa.run(pane, "sid", capture=self.capture, send=self.send, notify=self.notify,
                      sleep=self.sleep, clock=self.clock, lock_dir=tmp_path,
                      demote=self.demote)


def test_classify_busy():
    assert aa.classify(BUSY) == "busy"


def test_classify_empty():
    assert aa.classify(EMPTY) == "empty"


def test_classify_typed():
    assert aa.classify(TYPED) == "typed"


def test_classify_placeholder_is_empty():
    assert aa.classify(fx("pane_idle_placeholder.txt")) == "empty"


def test_classify_after_clear_is_empty():
    assert aa.classify(fx("pane_after_clear.txt")) == "empty"


def test_busy_only_counted_in_footer():
    assert aa.classify("esc to interrupt\n" + EMPTY) == "empty"


def test_typed_after_clear_notifies(tmp_path):
    e = Env(capture_fn=lambda env: TYPED if env.sent else EMPTY)
    assert e.run(tmp_path) == "aborted"
    assert e.sent == [("%5", "/clear")]
    assert len(e.notes) == 1 and "abgebrochen" in e.notes[0]


def test_classify_unknown():
    assert aa.classify("") == "unknown"


def test_waits_until_idle(tmp_path):
    e = Env([BUSY, BUSY] + [EMPTY] * 6)
    assert e.run(tmp_path) == "done"
    assert e.sent == [("%5", "/clear"), ("%5", "k")]
    assert e.i > 2  # kein Send vor den busy-Frames


def test_abort_when_user_typed(tmp_path):
    e = Env([TYPED])
    assert e.run(tmp_path) == "aborted"
    assert e.sent == []


def test_timeout_notifies_and_sends_nothing(tmp_path):
    e = Env(capture_fn=lambda env: BUSY if env.sent else EMPTY)
    assert e.run(tmp_path) == "timeout"
    assert e.sent == [("%5", "/clear")]
    assert len(e.notes) == 1 and "Auto-Weiter hängt" in e.notes[0]


def test_initial_timeout_sends_nothing(tmp_path):
    e = Env([BUSY])
    assert e.run(tmp_path) == "timeout"
    assert e.sent == [] and len(e.notes) == 1


def test_lock_prevents_second_run(tmp_path):
    (tmp_path / "auto_advance_5.lock").write_text("x")
    e = Env([EMPTY])
    assert e.run(tmp_path) == "locked"
    assert e.sent == []


def test_stale_lock_ignored(tmp_path):
    lock = tmp_path / "auto_advance_5.lock"
    lock.write_text("x")
    old = time.time() - 200
    os.utime(lock, (old, old))
    e = Env([EMPTY])
    assert e.run(tmp_path) == "done"
    assert not lock.exists()


def test_lock_removed_after_run(tmp_path):
    e = Env([EMPTY])
    e.run(tmp_path)
    assert not (tmp_path / "auto_advance_5.lock").exists()


def test_aborted_demotes_auto_entry(tmp_path):
    e = Env([TYPED])
    assert e.run(tmp_path) == "aborted"
    assert e.demoted == ["sid"]


def test_aborted_after_clear_demotes(tmp_path):
    e = Env(capture_fn=lambda env: TYPED if env.sent else EMPTY)
    assert e.run(tmp_path) == "aborted"
    assert e.demoted == ["sid"]


def test_timeout_demotes_auto_entry(tmp_path):
    e = Env([BUSY])
    assert e.run(tmp_path) == "timeout"
    assert e.demoted == ["sid"]


def test_done_does_not_demote(tmp_path):
    e = Env([EMPTY])
    assert e.run(tmp_path) == "done"
    assert e.demoted == []


def test_locked_does_not_demote(tmp_path):
    (tmp_path / "auto_advance_5.lock").write_text("x")
    e = Env([EMPTY])
    assert e.run(tmp_path) == "locked"
    assert e.demoted == []
