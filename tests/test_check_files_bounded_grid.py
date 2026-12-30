import hashlib

from holosim import bounded_source_grid as grid


def test_check_files_detects_both_directions(tmp_path):
    (tmp_path / "preserved.py").write_bytes(b"x=1")
    (tmp_path / "changed.txt").write_bytes(b"original\r\n")
    (tmp_path / "missing.dat").write_bytes(bytes([0, 255]))
    before = grid.observe_file_grid(tmp_path)
    assert before["file_hashes"] == {
        "changed.txt": hashlib.sha256(b"original\r\n").hexdigest(),
        "missing.dat": hashlib.sha256(bytes([0, 255])).hexdigest(),
        "preserved.py": hashlib.sha256(b"x=1").hexdigest(),
    }
    (tmp_path / "changed.txt").write_bytes(b"original\n")
    (tmp_path / "missing.dat").unlink()
    (tmp_path / "added.bin").write_bytes(bytes([255, 0]))
    result = grid.verify_file_grid(tmp_path, before)
    assert result["missing_files"] == ["missing.dat"]
    assert result["added_files"] == ["added.bin"]
    assert result["changed_files"] == ["changed.txt"]
    assert result["preserved_files"] == ["preserved.py"]
    assert result["valid"] is False
    assert result["source_rechecked"] is True
    assert result["accepted"] is False
    assert result["truth_claimed"] is False
    assert result["write_authority"] == "NONE"
    assert result["execution_authority"] == "NONE"


def test_file_grid_reverse_comparison(tmp_path):
    (tmp_path / "old").write_bytes(b"old")
    (tmp_path / "changed").write_bytes(b"before")
    (tmp_path / "same").write_bytes(b"same")
    before = grid.observe_file_grid(tmp_path)
    (tmp_path / "old").unlink()
    (tmp_path / "new").write_bytes(b"new")
    (tmp_path / "changed").write_bytes(b"after")
    after = grid.observe_file_grid(tmp_path)
    forward = grid.compare_file_grids(before, after)
    reverse = grid.compare_file_grids(after, before)
    assert forward["missing_files"] == reverse["added_files"] == ["old"]
    assert forward["added_files"] == reverse["missing_files"] == ["new"]
    assert forward["changed_files"] == reverse["changed_files"] == ["changed"]
    assert forward["preserved_files"] == reverse["preserved_files"] == ["same"]
    assert forward["before_file_hashes"] == reverse["after_file_hashes"]
    assert forward["after_file_hashes"] == reverse["before_file_hashes"]
    assert forward["source_rechecked"] is False


def test_file_grid_observes_raw_bytes_without_parsing(tmp_path):
    nested = tmp_path / "nested"
    nested.mkdir()
    data = bytes([0, 255, 254, 13, 10])
    (nested / "invalid.py").write_bytes(data)
    (tmp_path / "no-extension").write_bytes(b"")
    observed = grid.observe_file_grid(tmp_path)
    assert observed["file_hashes"] == {
        "nested/invalid.py": hashlib.sha256(data).hexdigest(),
        "no-extension": hashlib.sha256(b"").hexdigest(),
    }
    assert (nested / "invalid.py").read_bytes() == data


def test_file_grid_rechecks_unchanged_files(tmp_path):
    import json
    (tmp_path / "data.bin").write_bytes(b"content")
    before = json.loads(json.dumps(grid.observe_file_grid(tmp_path)))
    result = grid.verify_file_grid(tmp_path, before)
    assert result["valid"] is True
    assert result["preserved_files"] == ["data.bin"]
    assert result["source_rechecked"] is True
    assert result["before_file_hashes"] == result["after_file_hashes"]


def test_file_grid_equal_bytes_different_path(tmp_path):
    (tmp_path / "before").write_bytes(b"same")
    before = grid.observe_file_grid(tmp_path)
    (tmp_path / "before").rename(tmp_path / "after")
    result = grid.verify_file_grid(tmp_path, before)
    assert result["missing_files"] == ["before"]
    assert result["added_files"] == ["after"]
    assert result["preserved_files"] == result["changed_files"] == []
    assert result["valid"] is False


def test_file_grid_rejects_malformed_claims(tmp_path):
    import pytest
    from copy import deepcopy
    (tmp_path / "data").write_bytes(b"x")
    observed = grid.observe_file_grid(tmp_path)
    for field, value in (("version", True), ("files_observed", True),
                         ("accepted", 0), ("truth_claimed", True),
                         ("write_authority", "GRANTED"), ("execution_authority", "GRANTED"),
                         ("files_observed", 2), ("file_hashes", {"../data": "0" * 64}),
                         ("file_hashes", {"data": "invalid"})):
        claim = deepcopy(observed)
        claim[field] = value
        with pytest.raises(grid.SourceGridError):
            grid.verify_file_grid(tmp_path, claim)


def test_file_grid_enforces_budgets(tmp_path):
    import pytest
    (tmp_path / "a.txt").write_bytes(b"ab")
    (tmp_path / "b.bin").write_bytes(b"cd")
    with pytest.raises(grid.SourceGridError, match="file budget exceeded"):
        grid.observe_file_grid(tmp_path, max_files=1)
    with pytest.raises(grid.SourceGridError, match="file byte budget exceeded|source unreadable or unsafe"):
        grid.observe_file_grid(tmp_path, max_file_bytes=1)
    with pytest.raises(grid.SourceGridError):
        grid.observe_file_grid(tmp_path, max_files=True)


def test_file_grid_rejects_unsafe_entries(tmp_path, monkeypatch):
    import pytest
    class Entry:
        name = "unsafe"
        path = str(tmp_path / name)
        def is_symlink(self):
            return True
    class Entries:
        def __enter__(self):
            return iter([Entry()])
        def __exit__(self, *args):
            return False
    monkeypatch.setattr(grid.os, "scandir", lambda _: Entries())
    with pytest.raises(grid.SourceGridError, match="symlink entry unsupported"):
        grid.observe_file_grid(tmp_path)


def test_file_grid_unreadable_file_fails_closed(tmp_path, monkeypatch):
    import os
    import pytest
    from pathlib import Path
    target = tmp_path / "data.bin"
    target.write_bytes(b"x")
    def denied(*args, **kwargs):
        raise OSError("controlled unreadable file")
    if os.name == "nt":
        monkeypatch.setattr(grid, "read_bounded_windows_source", denied)
    else:
        monkeypatch.setattr(Path, "open", denied)
    with pytest.raises(grid.SourceGridError, match="source unreadable or unsafe"):
        grid.observe_file_grid(tmp_path)


def test_file_grid_empty_scope(tmp_path):
    before = grid.observe_file_grid(tmp_path)
    assert before["files_observed"] == 0
    result = grid.verify_file_grid(tmp_path, before)
    assert result["valid"] is True
    assert result["preserved_files"] == []
    assert result["truth_claimed"] is False
    assert result["accepted"] is False


def test_file_grid_cold_process_recheck(tmp_path):
    import json
    import subprocess
    import sys
    target = tmp_path / "evidence.bin"
    target.write_bytes(b"original")
    claim = json.dumps(grid.observe_file_grid(tmp_path))
    code = ("import json, sys; from pathlib import Path; "
            "from holosim.bounded_source_grid import verify_file_grid; "
            "print(json.dumps(verify_file_grid(Path(sys.argv[1]), json.load(sys.stdin))))")
    def recheck():
        run = subprocess.run([sys.executable, "-c", code, str(tmp_path)],
                             input=claim, text=True, capture_output=True,
                             check=True, timeout=30)
        return json.loads(run.stdout)
    before = recheck()
    assert before["valid"] is True
    assert before["source_rechecked"] is True
    target.write_bytes(b"modified")
    after = recheck()
    assert after["valid"] is False
    assert after["changed_files"] == ["evidence.bin"]
    assert after["source_rechecked"] is True
    assert after["accepted"] is False
    assert after["write_authority"] == "NONE"


def test_file_grid_rejects_nonregular_entries(tmp_path, monkeypatch):
    import pytest
    target = tmp_path / "unsupported"
    target.write_bytes(b"x")
    class Entry:
        name = target.name
        path = str(target)
        def is_symlink(self):
            return False
        def is_junction(self):
            return False
        def stat(self, *, follow_symlinks=False):
            return target.stat(follow_symlinks=follow_symlinks)
        def is_dir(self, *, follow_symlinks=False):
            return False
        def is_file(self, *, follow_symlinks=False):
            return False
    class Entries:
        def __enter__(self):
            return iter([Entry()])
        def __exit__(self, *args):
            return False
    monkeypatch.setattr(grid.os, "scandir", lambda _: Entries())
    with pytest.raises(grid.SourceGridError, match="non-regular file unsupported"):
        grid.observe_file_grid(tmp_path)
