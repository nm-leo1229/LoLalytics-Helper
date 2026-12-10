"""시험이 화면을 가리거나 사용자 설정 파일을 덮어쓰지 않게 한다."""
import gc
import shutil
import tkinter as tk
from pathlib import Path
from tkinter import messagebox

import pytest

import lobby_manager
import my_champions_tab

USER_FILES = ((lobby_manager, "UI_SETTINGS_FILE"), (lobby_manager, "IGNORED_CHAMPIONS_FILE"),
              (my_champions_tab, "MY_CHAMPIONS_FILE"))


@pytest.fixture(scope="session", autouse=True)
def _keep_user_environment(tmp_path_factory):
    sandbox = tmp_path_factory.mktemp("user_files")
    with pytest.MonkeyPatch.context() as patch:
        # 앱은 시작할 때 창을 최대화한다: 시험에서는 숨긴 채로 둔다 (상태를 읽는 호출은 그대로 둔다)
        read_state = tk.Wm.wm_state
        patch.setattr(tk.Wm, "state", lambda window, newstate=None: read_state(window) if newstate is None else "")
        for name in ("showinfo", "showwarning", "showerror"):  # 알림 창도 띄우지 않는다
            patch.setattr(messagebox, name, lambda *args, **kwargs: None)
        # 켜져 있는 LoL 클라이언트를 찾지 않는다: 찾으면 시험이 그 클라이언트에 요청을 보내고 logs/ 에 응답을 적는다
        patch.setattr(lobby_manager, "build_lockfile_candidates", lambda: [])
        # 앱은 체크박스만 바꿔도 실행 폴더의 설정 파일에 바로 저장한다: 사본으로 돌린다
        for module, attribute in USER_FILES:
            source = Path(getattr(module, attribute))
            if source.exists():
                shutil.copy(source, sandbox)
            patch.setattr(module, attribute, str(sandbox / source.name))
        yield


@pytest.fixture(autouse=True)
def _collect_tk_garbage_on_main_thread():
    """앱은 데이터를 다른 스레드에서 읽는다. 그 스레드에서 쓰레기 수집이 돌다 지난 시험의 Tk 객체를 지우면
    Tcl 이 프로세스를 죽인다: 자동 수집을 끄고 시험마다 주 스레드에서 모은다."""
    gc.disable()
    yield
    gc.collect()


@pytest.fixture(scope="session")
def hidden_app(_keep_user_environment):
    """창을 띄우지 않고 만든 앱 하나를 시험들이 같이 쓴다."""
    root = tk.Tk()
    root.withdraw()
    app = lobby_manager.ChampionScraperApp(root)

    def wait_until_built():  # 화면은 데이터를 읽는 스레드가 만든다: 그 스레드는 이벤트 루프가 돌아야 Tk 를 부를 수 있다
        if hasattr(app, "stats_tab"):
            root.quit()
        else:
            root.after(50, wait_until_built)
    wait_until_built()
    root.mainloop()
    yield app
    root.destroy()


@pytest.fixture
def app(hidden_app):
    """앞 시험이 남긴 챔피언·라인·옵션을 지운 hidden_app."""
    app = hidden_app
    app.follow_pick_var.set(False)
    app.bottom_duo_var.set(False)
    app.my_champions_only_var.set(False)
    app.exclude_ap_var.set(False)
    for slots in app.banpick_slots.values():
        for slot in slots:
            app.clear_banpick_slot(slot, reset_lane=True, suppress_update=True)
            slot["client_last_champion"] = slot["client_last_lane"] = None
    app.banned_champions = set()
    app.pick_turn = None
    app._synced_local_lane = None
    app.my_lane_var.set("bottom")
    app.update_banpick_recommendations()
    return app
