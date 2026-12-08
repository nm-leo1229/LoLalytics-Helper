import io
import stat
import zipfile

import pytest

from data_update import SHA_FILE, install_zip


def repo_zip(files):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zipped:
        for name, text in files.items():
            zipped.writestr(f"LoLalytics-Helper-abc/{name}", text)
    return buffer.getvalue()


def test_install_replaces_data_with_zip_data_only(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    (data / "gone_top.json").write_text("{}")
    install_zip(repo_zip({"data/ahri_middle.json": "{}", "data/blind_pick/bottom.json": "{}", "lobby_manager.py": ""}),
                data, "sha1")
    assert sorted(p.relative_to(data).as_posix() for p in data.rglob("*")) == \
        [SHA_FILE, "ahri_middle.json", "blind_pick", "blind_pick/bottom.json"]
    assert (data / SHA_FILE).read_text() == "sha1"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["data"]  # .new / .old 가 남지 않는다


def test_zip_without_stats_keeps_existing_data(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    (data / "ahri_middle.json").write_text("old")
    with pytest.raises(ValueError):
        install_zip(repo_zip({"README.md": ""}), data, "sha2")
    assert (data / "ahri_middle.json").read_text() == "old"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["data"]


def test_read_only_old_data_does_not_block_next_update(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    (data / "ahri_middle.json").write_text("old")
    (data / "ahri_middle.json").chmod(stat.S_IREAD)
    for sha in ("sha1", "sha2"):  # 읽기 전용 파일 때문에 data.old 가 남으면 두 번째가 실패한다
        install_zip(repo_zip({"data/ahri_middle.json": "{}"}), data, sha)
    assert (data / SHA_FILE).read_text() == "sha2"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["data"]

