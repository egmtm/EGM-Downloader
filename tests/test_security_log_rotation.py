"""The Windows security log goes on recording however often it has rotated.

Windows refuses a rename onto a file that exists (os.replace takes its place). From the fourth
rotation on security.log.3 is there, so the rotation failed, and with it every later line. The
Windows rule is imitated here, so the test means the same on every system.
"""
import pathlib

import pytest


@pytest.fixture
def log(app_module, tmp_path, monkeypatch):
    monkeypatch.setattr(app_module, "get_data_dir", lambda: tmp_path)
    real = pathlib.Path.rename

    def windows_rename(self, target):
        if pathlib.Path(target).exists():
            raise FileExistsError(183, "Cannot create a file when that file already exists", str(target))
        return real(self, target)
    monkeypatch.setattr(pathlib.Path, "rename", windows_rename)
    (tmp_path / "logs").mkdir()
    return tmp_path / "logs" / "security.log"


def test_every_event_is_written_after_any_number_of_rotations(app_module, log):
    for n in range(6):
        with log.open("a", encoding="utf-8") as f:
            f.write(f"round {n} " + "x" * (5 * 1024 * 1024) + "\n")
        app_module._sec_event(f"event {n}")
        assert log.read_text(encoding="utf-8").endswith(f"[SECURITY] event {n}\n")
        assert log.stat().st_size < 1000, "the full log was not rotated away"
    kept = sorted(p.name for p in log.parent.iterdir())
    assert kept == ["security.log", "security.log.1", "security.log.2", "security.log.3"]
    first = [(log.parent / f"security.log.{i}").read_text(encoding="utf-8") for i in (1, 2, 3)]
    assert [f"round {n} " in t for n, t in zip((5, 4, 3), first)] == [True] * 3, "newest first, oldest dropped"
