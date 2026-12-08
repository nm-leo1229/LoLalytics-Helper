"""배포 프로그램이 켜질 때 GitHub main 의 최신 통계(data/)를 받아 exe 옆 data/ 로 바꿔 넣는다."""
import io
import json
import os
import shutil
import stat
import time
import urllib.request
import zipfile
from pathlib import Path

REPO = "nm-leo1229/LoLalytics-Helper"
SHA_FILE = ".sha"  # 받은 data/ 가 어느 커밋의 것인지. *.json 이 아니라 데이터 읽기에 섞이지 않는다


def _get(url, timeout):
    request = urllib.request.Request(url, headers={"User-Agent": "luluStaff"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def _rename(source, target):
    """막 쓴 파일을 백신·색인기가 잠깐 잡고 있으면 Windows 가 폴더 이름 바꾸기를 거부한다(WinError 5). 잠시 뒤 다시 한다."""
    for attempt in range(20):
        try:
            return source.rename(target)
        except PermissionError:
            if attempt == 19:
                raise
            time.sleep(0.25)


def _remove(path):
    """읽기 전용 파일이 있어도 지운다. 못 지운 data.old 가 남으면 다음 업데이트의 이름 바꾸기가 계속 실패한다."""
    shutil.rmtree(path, onexc=lambda func, target, _: (os.chmod(target, stat.S_IWRITE), func(target)))


def install_zip(archive, data_dir, sha):
    """저장소 zip 에서 data/ 만 꺼내 data_dir 를 통째로 바꾼다. 다 풀린 뒤에만 바꾸므로 실패해도 기존 data/ 는 그대로다."""
    data_dir = Path(data_dir)
    staging = data_dir.with_name(data_dir.name + ".new")
    old = data_dir.with_name(data_dir.name + ".old")
    for leftover in (staging, old):
        if leftover.exists():
            _remove(leftover)
    with zipfile.ZipFile(io.BytesIO(archive)) as zipped:
        for info in zipped.infolist():
            parts = info.filename.split("/")  # "<저장소>-<sha>/data/..."
            if len(parts) < 3 or parts[1] != "data" or info.is_dir() or any(part == ".." or ":" in part for part in parts):
                continue
            target = staging.joinpath(*parts[2:])
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(zipped.read(info))
    if not any(staging.glob("*_*.json")):
        if staging.exists():
            _remove(staging)
        raise ValueError("받은 zip 에 통계 파일이 없습니다")
    (staging / SHA_FILE).write_text(sha, encoding="utf-8")
    if data_dir.exists():
        _rename(data_dir, old)  # 읽는 중인 파일이 있으면 여기서 실패하고 기존 data/ 가 남는다
    try:
        _rename(staging, data_dir)
    except OSError:
        if old.exists():
            _rename(old, data_dir)
        raise
    try:
        _remove(old)
    except OSError:  # 새 통계는 이미 들어갔다. 남은 data.old 는 다음 업데이트가 처음에 지운다
        pass


def update_data(data_dir):
    """새 통계를 받아 넣었으면 True, 이미 최신이거나 다른 창이 업데이트 중이면 False. 네트워크·디스크 오류는 호출한 쪽이 잡는다."""
    import msvcrt  # 배포 exe(Windows)에서만 불린다. 맨 위에 두면 Windows 밖에서 이 모듈을 import 하지 못한다
    data_dir = Path(data_dir)
    # 프로그램을 두 개 띄우면 서로의 data.new 를 지워 data/ 에 파일이 빠진 채 최신 표시가 붙는다. 한 번에 하나만 바꾼다.
    # 잠금은 프로세스가 끝나면 OS 가 풀어 주므로 남는 잠금 파일이 업데이트를 막지 않는다
    with open(data_dir.with_name(data_dir.name + ".lock"), "a") as lock:
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            return False
        sha = json.loads(_get(f"https://api.github.com/repos/{REPO}/commits?sha=main&path=data&per_page=1", 10))[0]["sha"]
        try:
            if (data_dir / SHA_FILE).read_text(encoding="utf-8").strip() == sha:
                return False
        except OSError:
            pass
        install_zip(_get(f"https://codeload.github.com/{REPO}/zip/{sha}", 60), data_dir, sha)
        return True
