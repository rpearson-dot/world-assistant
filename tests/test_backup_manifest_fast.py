"""Listing backups reads only each archive's first entry (its manifest), never the whole file."""

from __future__ import annotations

import io
import json
import tarfile
from pathlib import Path

from app import backup


def _archive(p: Path, first: str = "manifest.json") -> None:
    with tarfile.open(p, "w:gz") as tar:
        for name, data in ((first, json.dumps({"format": 1, "app_version": "0.1.0"}).encode()), ("big.copy", b"x" * 200_000)):
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))


def test_the_manifest_is_read_from_the_first_entry_only(tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    p = tmp_path / "a.tar.gz"
    _archive(p)
    seen: list[str] = []
    real = tarfile.TarFile.next

    def counting(self: tarfile.TarFile) -> tarfile.TarInfo | None:
        m = real(self)
        if m is not None:
            seen.append(m.name)
        return m

    monkeypatch.setattr(tarfile.TarFile, "next", counting)
    assert backup.read_manifest(p) == {"format": 1, "app_version": "0.1.0"}
    assert "big.copy" not in seen  # the data entries are never read


def test_an_archive_without_a_manifest_first_is_not_a_backup(tmp_path: Path) -> None:
    p = tmp_path / "b.tar.gz"
    _archive(p, first="other.json")
    assert backup.read_manifest(p) is None
    (tmp_path / "c.tar.gz").write_bytes(b"not gzip")
    assert backup.read_manifest(tmp_path / "c.tar.gz") is None
