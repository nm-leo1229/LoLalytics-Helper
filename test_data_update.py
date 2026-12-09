import errno
import io
import stat
import sys
import threading
import zipfile
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

import data_update
import lobby_manager
from data_update import SHA_FILE, install_zip
from op_duos_tab import OpDuosTab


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


def new_data_is_stuck(really_rename):
    """백신이 data.new 를 잡고 있어 data.new → data 이름 바꾸기만 실패한다."""
    def rename(source, target):
        if source.name == "data.new":
            raise PermissionError("백신이 잡고 있다")
        really_rename(source, target)
    return rename


def test_failed_swap_changes_the_marker(tmp_path, monkeypatch):
    """바꿔 넣다 실패해 되돌려도 data/ 는 잠깐 없었다. 표식이 그대로면 그 사이 파일이 빠진 채 읽은 창이 다시 읽지 않는다."""
    data = tmp_path / "data"
    install_zip(repo_zip({"data/ahri_middle.json": "old"}), data, "old")
    monkeypatch.setattr(data_update, "_rename", new_data_is_stuck(data_update._rename))
    with pytest.raises(PermissionError):
        install_zip(repo_zip({"data/ahri_middle.json": "new"}), data, "new")
    assert (data / "ahri_middle.json").read_text() == "old"  # 되돌렸다
    assert (data / SHA_FILE).read_text() not in ("old", "new")


def test_lock_waits_for_another_window_instead_of_skipping(tmp_path):
    """다른 창이 받는 중이면 끝나길 기다린다. 건너뛰면 그 창이 바꿔 넣은 통계를 이 창이 모른 채 옛 통계로 남는다."""
    msvcrt = pytest.importorskip("msvcrt")
    data = tmp_path / "data"
    other_window = open(tmp_path / "data.lock", "a")
    msvcrt.locking(other_window.fileno(), msvcrt.LK_NBLCK, 1)

    def other_window_finishes():
        install_zip(repo_zip({"data/ahri_middle.json": "{}"}), data, "new")
        other_window.close()  # 잠금이 풀린다
    threading.Timer(0.3, other_window_finishes).start()
    with data_update.data_lock(data):
        assert (data / SHA_FILE).read_text() == "new"  # 다른 창이 다 바꿔 넣은 뒤에 들어왔다


def test_lock_does_not_wait_where_the_lock_file_cannot_be_locked(tmp_path, monkeypatch):
    """다른 창이 잡고 있을 때(PermissionError)만 기다린다. 잠글 수 없는 곳에서는 끝없이 기다리지 않고 실패로 알린다."""
    msvcrt = pytest.importorskip("msvcrt")

    def cannot_lock(*args):
        raise OSError(errno.EINVAL, "잠금을 지원하지 않는 곳")
    monkeypatch.setattr(msvcrt, "locking", cannot_lock)
    with pytest.raises(OSError), data_update.data_lock(tmp_path / "data"):
        pass


def lock_is_held(tmp_path):
    """지금 다른 창이 data/ 를 바꿔 넣을 수 없는가."""
    import msvcrt
    with open(tmp_path / "data.lock", "a") as other_window:
        try:
            msvcrt.locking(other_window.fileno(), msvcrt.LK_NBLCK, 1)
        except PermissionError:
            return True
    return False


def load_and_update(tmp_path, monkeypatch, check, while_reading=()):
    """배포 exe 의 읽기·업데이트 스레드를 창 없이 돌린다. while_reading 의 함수를 읽을 때마다 하나씩 부른다(그 사이 다른 창이 한 일).
    읽을 때마다 본 표식과 끝난 뒤의 결과를 돌려준다."""
    pytest.importorskip("msvcrt")
    data = tmp_path / "data"
    install_zip(repo_zip({"data/ahri_middle.json": "{}"}), data, "old")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "luluStaff.exe"))
    monkeypatch.setattr(lobby_manager, "update_data", check)
    interruptions, seen = list(while_reading), []

    def read():
        seen.append((data / SHA_FILE).read_text())
        if interruptions:
            interruptions.pop(0)()
    window = SimpleNamespace(preload_all_champion_data=read, _read_stats=read, data_update_result=None)
    try:
        lobby_manager.ChampionScraperApp._load_and_update_data(window)
    except ZeroDivisionError:  # 시험이 일부러 낸 읽기 실패
        seen.append("read failed")
    return seen, window.data_update_result


def other_window_installs(tmp_path, sha):
    return lambda: install_zip(repo_zip({"data/ahri_middle.json": "{}"}), tmp_path / "data", sha)


def already_latest(data_dir):
    return False


def rate_limited(data_dir):
    raise OSError("HTTP Error 403: rate limit exceeded")


@pytest.mark.parametrize("check, expected", [(already_latest, "updated"), (rate_limited, "reread")])
def test_window_rereads_data_another_window_replaced_while_it_was_reading(tmp_path, monkeypatch, check, expected):
    """읽는 사이 다른 창이 data/ 를 바꿔 넣으면 옛것과 새것이 섞여 읽힌다. 이 창이 받지 않았어도 다시 읽는다.
    이 창의 확인이 실패했으면 다시 읽되, 그것이 최신이라고 하지는 않는다."""
    seen, result = load_and_update(tmp_path, monkeypatch, check, [other_window_installs(tmp_path, "new")])
    assert seen == ["old", "new"]
    assert result == expected


def test_other_windows_cannot_replace_data_while_this_one_rereads(tmp_path, monkeypatch):
    """다시 읽는 동안에는 잠금을 쥐고 있다. 쥐지 않으면 그 사이 다른 창이 또 바꿔 넣어 다시 섞이거나,
    바꿔 넣는 틈(data/ 가 잠깐 없음)에 exe 에 든 통계를 읽고 끝난다."""
    held = []
    load_and_update(tmp_path, monkeypatch, already_latest,
                    [other_window_installs(tmp_path, "new"), lambda: held.append(lock_is_held(tmp_path))])
    assert held == [True]


def test_window_rereads_what_it_installed(tmp_path, monkeypatch):
    def installs_new(data_dir):
        install_zip(repo_zip({"data/ahri_middle.json": "{}"}), data_dir, "new")
        return True
    assert load_and_update(tmp_path, monkeypatch, installs_new) == (["old", "new"], "updated")


def test_window_keeps_what_it_read_when_its_own_swap_is_rolled_back(tmp_path, monkeypatch):
    """이 창이 바꿔 넣다 실패해 되돌리면 표식은 바뀌지만, 이 창이 읽어 둔 것은 온전하다. 다시 읽지 않는다."""
    def swap_fails(data_dir):
        monkeypatch.setattr(data_update, "_rename", new_data_is_stuck(data_update._rename))
        install_zip(repo_zip({"data/ahri_middle.json": "{}"}), data_dir, "new")
    assert load_and_update(tmp_path, monkeypatch, swap_fails) == (["old"], "failed")


def test_title_does_not_stay_checking_when_the_reread_fails(tmp_path, monkeypatch):
    """다시 읽다 실패해도 결과는 남긴다: 안 남기면 제목이 "통계 업데이트 확인 중" 에 머문다."""
    seen, result = load_and_update(tmp_path, monkeypatch, already_latest,
                                   [other_window_installs(tmp_path, "new"), lambda: 1 / 0])
    assert seen == ["old", "new", "read failed"]
    assert result == "latest"


@pytest.mark.parametrize("check, expected", [(already_latest, "latest"), (rate_limited, "failed")])
def test_window_reads_once_when_nothing_replaced_data(tmp_path, monkeypatch, check, expected):
    seen, result = load_and_update(tmp_path, monkeypatch, check)
    assert seen == ["old"]
    assert result == expected


@pytest.mark.parametrize("result, title, refreshed", [
    ("updated", "luluStaff · 최신 통계로 업데이트됨", True), ("reread", "luluStaff", True), ("failed", "luluStaff", False)])
def test_reread_stats_reach_the_tabs_but_only_a_checked_update_is_called_latest(result, title, refreshed):
    window = MagicMock(data_update_result=result, base_title="luluStaff", banpick_slots={})
    lobby_manager.ChampionScraperApp._poll_data_update(window)
    window.root.title.assert_called_once_with(title)
    assert window.stats_tab.refresh.called == refreshed


def test_op_duos_come_from_the_stats_the_window_holds():
    """OP 조합 탭이 data/ 를 따로 읽으면, 다른 창이 바꿔 넣는 틈(data/ 가 잠깐 없음)에 exe 에 든 통계를 읽고 그 경로에 머문다.
    창이 잠금을 쥐고 읽어 둔 통계를 쓴다."""
    stats = {"ahri_bottom.json": {"synergy": {"support": {"lulu": {"name": "Lulu", "win_rate": "60%", "pick_rate": "5", "games": 1000}}}},
             "ahri_middle.json": {"synergy": {"support": {"nami": {"name": "Nami", "win_rate": "70%", "pick_rate": "5", "games": 1000}}}}}
    app = MagicMock(champion_data_cache=stats, inflation={}, parse_float=float, parse_int=int, format_display_name=str.title)
    app.is_champion_ignored.return_value = False
    rows = OpDuosTab.load_synergy_highlights(SimpleNamespace(app=app), 0, 0)  # 라인 선택이 없으면 바텀 + 서포터
    assert [row["duo"] for row in rows] == ["Ahri + Lulu"]
