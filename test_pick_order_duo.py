"""픽 순서 따라가기·바텀 듀오 조합: 숨긴 앱으로 확인한다 (창을 띄우지 않고, 사용자 파일은 conftest 가 사본으로 돌린다)."""
from collections import Counter
from types import SimpleNamespace

import pytest

import lobby_manager


def ally(name, position, local=False):
    return {"name": name, "championId": 0, "assignedPosition": position, "isLocalPlayer": local}


def enemy(name):
    return {"name": name, "championId": 0, "assignedPosition": ""}


@pytest.fixture
def app(hidden_app):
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


def receive(app, allies=(), enemies=(), turn=None, **extra):
    """감시 스레드가 보낸 스냅샷을 화면에 적용한다."""
    app._apply_snapshot_and_status({"allies": list(allies), "enemies": list(enemies), "turn": turn, **extra})


def visible(app):
    """[(칸 제목, 줄들)]: 왼쪽부터 지금 보이는 추천 칸"""
    panels = [panel for panel in (*app.lane_panels, app.duo_panel) if panel["frame"].winfo_manager() == "grid"]
    panels.sort(key=lambda panel: int(panel["frame"].grid_info()["column"]))
    return [(app.panel_title(panel), [panel["tree"].item(item, "values") for item in panel["tree"].get_children()])
            for panel in panels]


def marks(app):
    return [slot["title_label"].cget("text") for slot in app.banpick_slots["allies"]]


def test_follow_shows_both_turn_lanes_in_pick_order_and_marks_their_slots(app):
    app.follow_pick_var.set(True)
    receive(app, enemies=[enemy("Orianna")], turn={"state": "now", "lanes": ["middle", "jungle"]})

    (left_title, left), (right_title, right) = visible(app)
    assert left_title.startswith("미드 · 지금 픽") and right_title.startswith("정글 · 지금 픽")
    assert left and right
    assert "(" in left[0][4] and len(left[0][4].split("(")[1].split(")")[0].split(".")[1]) == 1  # 좁은 칸은 소수 한 자리
    assert app.turn_status_label.cget("text") == "지금 픽: 미드 · 정글"
    # 기본 슬롯 라인: 정글, 바텀, 서포터, 미드, 탑
    assert marks(app) == ["▶ 픽 중", "슬롯 2", "슬롯 3", "▶ 픽 중", "슬롯 5"]

    receive(app, enemies=[enemy("Orianna")], turn={"state": "next", "lanes": ["support"]})
    [(title, rows)] = visible(app)
    assert title.startswith("서포터 · 다음 차례") and rows
    assert marks(app) == ["슬롯 1", "슬롯 2", "▷ 다음", "슬롯 4", "슬롯 5"]

    # 우리 픽이 끝나거나 픽창이 사라지면 나의 라인으로 돌아가고 표시를 지운다
    app.handle_client_snapshot(None)
    app.root.update()
    [(title, rows)] = visible(app)
    assert title == "추천 챔피언" and rows
    assert marks(app) == [f"슬롯 {index}" for index in range(1, 6)] and app.turn_status_label.cget("text") == ""


def test_turn_is_ignored_when_following_or_sync_is_off(app):
    receive(app, enemies=[enemy("Orianna")], turn={"state": "now", "lanes": ["middle", "jungle"]})
    assert [title for title, _ in visible(app)] == ["추천 챔피언"]
    app.follow_pick_var.set(True)
    assert len(visible(app)) == 2  # 켜면 바로 따라간다
    app.client_sync_var.set(False)
    try:
        receive(app, enemies=[enemy("Orianna")], turn={"state": "now", "lanes": ["middle", "jungle"]})
        assert [title for title, _ in visible(app)] == ["추천 챔피언"]
    finally:
        app.client_sync_var.set(True)


def test_turn_marks_do_not_change_slot_or_column_size(app):
    column = app.banpick_slots["allies"][0]["frame"].master
    app.update_banpick_recommendations()
    app.root.update_idletasks()
    plain = [(slot["frame"].winfo_reqwidth(), slot["frame"].winfo_reqheight()) for slot in app.banpick_slots["allies"]]
    width = column.winfo_reqwidth()
    for state in ("now", "next"):
        app.follow_pick_var.set(True)
        receive(app, turn={"state": state, "lanes": ["jungle", "bottom"]})
        app.root.update_idletasks()
        assert [(slot["frame"].winfo_reqwidth(), slot["frame"].winfo_reqheight()) for slot in app.banpick_slots["allies"]] == plain
        assert column.winfo_reqwidth() == width


def test_empty_board_shows_pre_pick_ranking_without_banned_champions(app):
    app.my_lane_var.set("top")
    [(title, rows)] = visible(app)
    assert "선픽 카드 순위" in title and rows
    scores = [float(row[2]) for row in rows]
    assert scores == sorted(scores, reverse=True) and rows[0][4].startswith("밴 ")
    best = rows[0][0]
    app.banned_champions = {app.resolve_champion_name(best).lower()}
    app.update_banpick_recommendations()
    assert best not in [row[0] for _, rows in visible(app) for row in rows]
    # 보드에 한 명이라도 올라오면 평소 추천 표로 바뀐다
    receive(app, enemies=[enemy("Darius")])
    [(title, rows)] = visible(app)
    assert title == "추천 챔피언" and rows and rows[0][4] != "-"


def test_bottom_duo_table_until_either_bottom_slot_is_filled(app):
    app.bottom_duo_var.set(True)
    receive(app, allies=[ally("Lee Sin", "jungle")], enemies=[enemy("Orianna"), enemy("Nautilus")])
    [(title, rows)] = visible(app)
    assert title == "바텀 듀오 조합" and 0 < len(rows) <= 20 and len(rows[0]) == 9
    totals = [float(row[3]) for row in rows]
    assert totals == sorted(totals, reverse=True)
    appearances = Counter(name for row in rows for name in row[:2])
    assert max(appearances.values()) <= 3
    picked = {"Lee Sin", "Orianna", "Nautilus"}
    assert not picked & set(appearances)
    assert all(abs(float(row[3]) - (float(row[5]) + float(row[7])) / 2) < 0.011 for row in rows)

    # 바텀과 다른 라인이 같이 고르는 차례: 조합 표(근거 열 숨김) + 다른 라인 표
    app.follow_pick_var.set(True)
    receive(app, allies=[ally("Lee Sin", "jungle")], enemies=[enemy("Orianna"), enemy("Nautilus")],
            turn={"state": "now", "lanes": ["top", "support"]})
    (left, _), (right, _) = visible(app)
    assert left.startswith("탑") and right.startswith("바텀 듀오 조합")
    assert "원딜 근거" not in app.duo_panel["tree"]["displaycolumns"]

    # 서포터가 챔피언을 올리면 한 라인 표로 돌아간다
    receive(app, allies=[ally("Lee Sin", "jungle"), ally("Thresh", "utility")], enemies=[enemy("Orianna"), enemy("Nautilus")],
            turn={"state": "now", "lanes": ["top", "bottom"]})
    titles = [title for title, _ in visible(app)]
    assert titles[0].startswith("탑") and titles[1].startswith("바텀")


def test_duo_table_on_empty_board_uses_duo_win_rate(app):
    app.bottom_duo_var.set(True)
    [(title, rows)] = visible(app)
    assert title == "바텀 듀오 조합" and rows
    assert all(abs(float(row[3]) - float(row[4].split("%")[0])) < 0.06 for row in rows)


def test_my_champions_only_applies_to_my_lane_panel(app):
    app.follow_pick_var.set(True)
    turn = {"state": "now", "lanes": ["middle", "top"]}
    receive(app, enemies=[enemy("Darius")], turn=turn)
    middle_rows = visible(app)[0][1]
    mine = {app.resolve_champion_name(row[0].replace("⚠", "").strip()).lower() for row in middle_rows[:2]}
    saved = app.my_champions["middle"]
    app.my_champions["middle"] = mine
    try:
        app.my_lane_var.set("middle")
        app.my_champions_only_var.set(True)
        (_, middle), (_, top) = visible(app)
        assert {app.resolve_champion_name(row[0].replace("⚠", "").strip()).lower() for row in middle} == mine
        assert len(top) > 2  # 친구 라인 칸에는 걸지 않는다
        app.my_champions["middle"] = set()
        app.update_banpick_recommendations()
        assert len(visible(app)[0][1]) > 2  # 그 라인에 넣어 둔 챔피언이 없으면 걸지 않는다
    finally:
        app.my_champions["middle"] = saved


def test_ap_count_excludes_each_panels_own_lane(app):
    receive(app, allies=[ally("Ahri", "middle"), ally("Kennen", "top"), ally("Amumu", "jungle")])
    assert sorted(app._ally_ap_names("middle")) == ["Amumu", "Kennen"]
    assert sorted(app._ally_ap_names("bottom")) == ["Ahri", "Amumu", "Kennen"]


def test_position_swap_moves_slot_lane_even_when_champion_is_unchanged(app):
    receive(app, allies=[ally("Lee Sin", "jungle")])
    holder = next(slot for slot in app.banpick_slots["allies"] if slot.get("canonical_name"))
    assert holder["lane"].get() == "jungle"
    receive(app, allies=[ally("Lee Sin", "top")])
    assert holder["canonical_name"] and holder["lane"].get() == "top"
    # 손으로 바꾼 라인은 클라이언트 값이 그대로인 동안 둔다
    holder["lane"].set("middle")
    app.on_banpick_lane_changed(holder)
    receive(app, allies=[ally("Lee Sin", "top")])
    assert holder["lane"].get() == "middle"


def test_my_lane_follows_client_position_once_per_game(app):
    receive(app, gameId=1, localLane="support")
    assert app.my_lane_var.get() == "support"
    app.my_lane_var.set("top")
    receive(app, gameId=1, localLane="support")
    assert app.my_lane_var.get() == "top"
    receive(app, gameId=2, localLane="support")
    assert app.my_lane_var.get() == "support"


def test_ignore_button_reads_any_lane_panel(app, monkeypatch):
    app.follow_pick_var.set(True)
    receive(app, enemies=[enemy("Orianna")], turn={"state": "now", "lanes": ["middle", "jungle"]})
    tree = app.lane_panels[1]["tree"]
    tree.selection_set(tree.get_children()[0])
    got = []
    monkeypatch.setattr(app.ignore_tab, "ignore_selected_recommendations", got.extend)
    app.ignore_selected_recommendations()
    assert got == [("jungle", tree.item(tree.get_children()[0], "values")[0])]  # 그 칸의 라인 제외 목록에 넣는다



def test_ignore_goes_to_the_panel_lane(app):
    ignored = app.ignored_champions
    before = {lane: set(names) for lane, names in ignored.items()}
    try:
        app.ignore_tab.ignore_selected_recommendations([("jungle", "Ahri"), (None, "Zeri")])
        assert "ahri" in ignored["jungle"] and "ahri" not in ignored["middle"]
        assert "zeri" in ignored["bottom"]  # 라인을 모르는 칸은 내 라인 (bottom)
    finally:
        for lane, names in before.items():
            ignored[lane].clear()
            ignored[lane].update(names)


# ---- 감시 스레드

def watcher():
    w = lobby_manager.LeagueClientWatcher(poll_interval=0)
    w._champion_cache = {64: "LeeSin", 103: "Ahri", 266: "Aatrox"}
    return w


def ally_session(champion=0, action_champion=0, cell_position="jungle"):
    return {"gameId": 9, "localPlayerCellId": 0,
            "myTeam": [{"cellId": 0, "championId": champion, "assignedPosition": cell_position}],
            "theirTeam": [],
            "actions": [[{"type": "pick", "actorCellId": 0, "championId": action_champion, "completed": bool(action_champion),
                          "isInProgress": not action_champion, "isAllyAction": True}]]}


def test_member_champion_wins_over_stale_action_champion():
    snapshot = watcher()._session_to_snapshot(ally_session(champion=103, action_champion=266))
    assert [entry["championId"] for entry in snapshot["allies"]] == [103]
    snapshot = watcher()._session_to_snapshot(ally_session(champion=0, action_champion=266))
    assert [entry["championId"] for entry in snapshot["allies"]] == [266]


def test_session_without_champions_is_a_valid_snapshot_with_turn():
    w = watcher()
    w._fetch_session = lambda: ally_session()
    snapshot, _ = w.fetch_snapshot()
    assert snapshot and snapshot["allies"] == [] and snapshot["turn"] == {"state": "now", "lanes": ["jungle"]}
    assert snapshot["localLane"] == "jungle"


def test_poll_loop_reports_turn_and_position_changes_and_session_loss(monkeypatch):
    for name in ("reset_lcu_log", "agent_debug_log", "save_game_snapshot"):
        monkeypatch.setattr(lobby_manager, name, lambda *args, **kwargs: None)
    sessions = [ally_session(), ally_session(), ally_session(cell_position="top"), None, ally_session()]
    w = watcher()
    w._fill_game_results = lambda: None

    def fetch():
        session = sessions.pop(0)
        if not sessions:
            w._stop_event.set()
        if session is None:
            raise lobby_manager.LeagueClientError("현재 픽창 단계가 아닙니다.", temporary=True)
        return session
    w._fetch_session = fetch
    got = []
    w._callback = lambda snapshot, message: got.append(snapshot and snapshot["turn"])
    w._poll_loop()
    # 같은 응답은 한 번만, 챔피언이 없어도 포지션이 바뀌면 다시, 픽창이 사라지면 None, 다음 픽창의 첫 응답은 반드시
    assert got == [{"state": "now", "lanes": ["jungle"]}, {"state": "now", "lanes": ["top"]}, None,
                   {"state": "now", "lanes": ["jungle"]}]
    # 응답이 한 번 끊겨도 같은 판(gameId)의 차례 기록은 이어진다
    assert len(w._turn_log) == 3 and "turnRecord" not in str(got)
    w._stop_event.clear()
    sessions.append({**ally_session(), "gameId": 10})
    w._poll_loop()
    assert len(w._turn_log) == 1  # 다음 판은 새로 시작한다
    # gameId 가 없으면 판을 구분할 수 없으니 픽창이 새로 나타날 때 새로 시작한다
    w._stop_event.clear()
    w._had_session = False
    sessions.append({**ally_session(), "gameId": None})
    w._poll_loop()
    w._stop_event.clear()
    w._had_session = False
    sessions.append({**ally_session(cell_position="top"), "gameId": None})
    w._poll_loop()
    assert [entry["record"]["turn"]["lanes"] for entry in w._turn_log] == [["top"]]


def test_ally_slot_lanes_stay_distinct_after_a_position_swap_among_picked_allies(app):
    app.follow_pick_var.set(True)
    picked = [ally("Pantheon", "jungle"), ally("Swain", "bottom")]
    receive(app, allies=picked + [ally("Lux", "middle")])
    receive(app, allies=picked + [ally("Lux", "utility")], turn={"state": "next", "lanes": ["middle"]})

    assert sorted(slot["lane"].get() for slot in app.banpick_slots["allies"]) == sorted(lobby_manager.LANES)
    [(title, rows)] = visible(app)
    assert title.startswith("미드 · 다음 차례") and rows
    assert "▷ 다음" in marks(app)


def test_hovered_ban_is_not_a_ban():
    watcher = lobby_manager.LeagueClientWatcher.__new__(lobby_manager.LeagueClientWatcher)
    session = {"bans": {"myTeamBans": [1]}, "actions": [[
        {"type": "ban", "isAllyAction": True, "championId": 266, "completed": False},
        {"type": "ban", "isAllyAction": True, "championId": 103, "completed": True}]]}
    assert watcher._collect_ban_champions(session, True) == [1, 103]


def test_client_name_of_wukong_resolves_and_keeps_its_display_name(app):
    w = lobby_manager.LeagueClientWatcher(poll_interval=0)
    w._ensure_connection = lambda: None
    w._fetch_champion_grid_payload = lambda: [{"id": 62, "alias": "MonkeyKing", "name": "오공"}]
    name = app.resolve_champion_name(w.resolve_champion_id(62))
    assert name.lower() == "wukong" and app.format_display_name(name) == "Wukong"
