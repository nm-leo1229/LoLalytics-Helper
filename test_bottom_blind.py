from types import SimpleNamespace

import pytest

from common import LANES
from lobby_manager import ChampionScraperApp


def profile(matchups, early=550, late=550):
    # Seven bins of 1,000 games. The two early and two late bins vary independently.
    return {"time": [[1000, wins] for wins in [550, early, early, 550, late, late, 550]],
            "matchups": {name: {"win_rate": wr, "popularity": pop, "games": games}
                         for name, wr, pop, games in matchups}}


PRE_PICKS = {"ezreal": (50.5, "zeri", "draven"), "zeri": (49.2, "ezreal", "draven")}  # 선픽 카드: (점수, 상대, 밴)


def test_cards_are_pre_pick_cards_ranked_by_time_baseline_and_live_bans():
    from bottom_blind import rank_lane_cards

    profiles = {
        "ezreal": profile([("zeri", 57, 50, 2000)], early=610, late=490),
        "zeri": profile([("ezreal", 53, 50, 500)], early=490, late=610),
        "draven": profile([("ezreal", 67, 50, 2000)]),
    }
    early, late = rank_lane_cards(profiles, "bottom", PRE_PICKS)
    assert (early.champion, early.early, early.late) == ("ezreal", 4, -4)
    assert (late.champion, late.early, late.late) == ("zeri", -4, 4)
    assert [card.champion for card in rank_lane_cards(profiles, "bottom", PRE_PICKS, {"ezreal"})] == ["zeri"]
    # 시간대 성적이 좋아도 선픽 카드가 아니면 뺀다
    assert [card.champion for card in rank_lane_cards(profiles, "bottom", {"zeri": PRE_PICKS["zeri"]})] == ["zeri"]
    assert rank_lane_cards(profiles, "jungle", PRE_PICKS) == []


@pytest.fixture
def stats_root():
    import gc
    import tkinter as tk

    root = tk.Tk()
    root.withdraw()
    yield root
    root.destroy()
    # Tk 객체의 마지막 참조는 다음 테스트의 데이터 수집 스레드가 아닌 UI 스레드에서 정리한다.
    gc.collect()


def test_stats_tab_compares_bans_without_changing_live_recommendations(stats_root):
    from tkinter import ttk
    from stats_tab import add_stats_tab

    app = ChampionScraperApp.__new__(ChampionScraperApp)
    profiles = {
        "ezreal": profile([("zeri", 57, 50, 2000), ("draven", 43, 50, 2000)], early=610, late=490),
        "zeri": profile([("ezreal", 53, 50, 500), ("draven", 55, 50, 500)], early=490, late=610),
        "draven": profile([("ezreal", 67, 50, 2000), ("zeri", 55, 50, 500)]),
    }
    app.blind_snapshots = {lane: {"profiles": profiles, "collected_on": "2026-11-24"}
                           for lane in ("top", "middle", "bottom", "support")}
    app.banned_champions = set()
    app.pre_pick_worst = dict.fromkeys(("top", "middle", "bottom"), PRE_PICKS)
    app.pre_pick_worst["support"] = {**PRE_PICKS, "zeri": (48.99, "ezreal", "draven")}  # 49% 미만은 선픽 카드가 아니다
    app.lane_files = {}
    app.ignored_champions = {lane: set() for lane in LANES}
    app.ap_champions = set()
    app.format_display_name = str.title
    app.ban_labels = {}
    app.client_watcher = SimpleNamespace(resolve_champion_id=lambda cid: "draven")
    app.resolve_champion_name = str.lower
    app._normalize_client_entries = lambda entries: []
    app._populate_side_from_client = lambda side, entries: False
    app.update_banpick_recommendations = lambda: None
    root = stats_root
    notebook = ttk.Notebook(root)
    stats = app.stats_tab = add_stats_tab(notebook, app)
    assert notebook.tab(0, "text") == "통계 분석"
    root.update()
    def lines(lane):
        return stats.lane_lists[lane].get(0, "end")

    for lane in ("top", "middle", "support"):
        assert any("초중반형" in row and "Ezreal" in row for row in lines(lane))
    assert "  선픽 점수 49.20  (밴 Draven → Ezreal)" in lines("top")
    assert "후반형 선픽  조건 충족 없음" in lines("support")
    stats.extra_ban.set("Draven")  # 밴할 상대가 이미 밴됐으면 다시 밴하라고 하지 않는다
    stats.extra_ban.event_generate("<<ComboboxSelected>>")
    root.update()
    assert "  선픽 점수 49.20" in lines("top")
    # 정글과, 카운터 수로 설계하는 바텀에는 유형별 선픽을 붙이지 않는다
    assert all("후반형" not in row and "초중반형" not in row for lane in ("jungle", "bottom") for row in lines(lane))
    stats.extra_ban.set("Ezreal")
    stats.extra_ban.event_generate("<<ComboboxSelected>>")
    root.update()
    assert "초중반형 선픽  조건 충족 없음" in lines("top")
    assert "  선픽 점수 49.20" in lines("top")  # 그다음 상대(Ezreal)가 밴돼도 근거를 빼고 점수만
    assert app.banned_champions == set()  # 추가 밴은 비교용이라 픽창 밴에 들어가지 않는다
    stats.extra_ban.current(0)
    stats.extra_ban.event_generate("<<ComboboxSelected>>")
    app.client_watcher = SimpleNamespace(resolve_champion_id=lambda cid: "zeri")
    app._apply_client_snapshot({"enemyBans": [119]})
    assert "후반형 선픽  조건 충족 없음" in lines("top")
    app._apply_client_snapshot({})
    assert any("후반형" in row and "Zeri" in row for row in lines("top"))

    app.ignored_champions = {lane: {"ezreal"} for lane in LANES}  # 추천 제외 목록의 챔피언은 유형별 선픽에서도 뺀다 (목록을 바꾸면 바로)
    app.counter_synergy_tab = app.op_duos_tab = app.ignore_tab = None
    app.on_ignore_list_updated()
    assert "초중반형 선픽  조건 충족 없음" in lines("top")
    stats.include_box.invoke()  # '추천 제외 목록 포함'을 켜면 제외 목록의 챔피언도 후보로 본다 (끄면 다시 뺀다)
    assert any("초중반형" in row and "Ezreal" in row for row in lines("top"))
    stats.include_box.invoke()
    assert "초중반형 선픽  조건 충족 없음" in lines("top")


def test_bottom_column_shows_the_counter_plan(hidden_app):
    def lines():
        return hidden_app.stats_tab.lane_lists["bottom"].get(0, "end")

    hidden_app.on_ignore_list_updated()  # 앞 시험이 앱에 알리지 않고 제외 목록을 되돌렸을 수 있다: 지금 목록으로 맞춘다
    rows = lines()
    assert rows[0].startswith("AD 선픽  ") and rows[1].startswith("  밴 ")
    assert sum(row.startswith(("AD 후픽  상대 ", "AP 후픽  상대 ")) for row in rows) == 2
    assert all("초중반형" not in row and "종합" not in row for row in rows)
    # 추천 제외 목록에 넣은 챔피언은 바로 선픽·후픽 카드에서 빠진다 (목록에서 빼면 되돌아온다)
    first = rows[0].split("  ")[1]
    ignored = hidden_app.ignored_champions["bottom"]
    ignored.add(hidden_app.resolve_champion_name(first))
    try:
        hidden_app.on_ignore_list_updated()
        assert not lines()[0].startswith(f"AD 선픽  {first}  ") and f"  {first}" not in lines()  # 카드 줄은 '  이름'
    finally:
        ignored.discard(hidden_app.resolve_champion_name(first))
        hidden_app.on_ignore_list_updated()
    assert lines() == rows
    box = hidden_app.stats_tab.lane_lists["bottom"]
    box.yview_moveto(0.5)  # 다시 계산해도 보던 자리(스크롤)는 그대로 둔다
    hidden_app.on_ignore_list_updated()
    assert abs(box.yview()[0] - 0.5) < 0.05 and lines() == rows
    box.yview_moveto(0)


def test_ignore_list_and_include_checkbox_update_every_lane_at_once(hidden_app):
    stats, ignored = hidden_app.stats_tab, hidden_app.ignored_champions
    lanes = ("top", "bottom")  # 종합 설계(탑)와 카운터 설계(바텀)

    def firsts():  # 첫 줄 '종합 선픽  이름  점수 …', 'AD 선픽  이름  점수' 의 이름
        return {lane: stats.plan_lines[lane][0].split("  ")[1] for lane in lanes}

    hidden_app.on_ignore_list_updated()
    picks = firsts()
    names = {lane: hidden_app.resolve_champion_name(pick) for lane, pick in picks.items()}
    box = stats.lane_lists["top"]
    box.yview_moveto(0.5)
    try:
        for lane in lanes:
            ignored[lane].add(names[lane])
        hidden_app.on_ignore_list_updated()  # 제외 목록에 넣으면 다시 실행하지 않아도 모든 칸에서 바로 빠진다 (보던 자리는 그대로)
        assert all(firsts()[lane] != picks[lane] for lane in lanes)
        excluded = dict(stats.plan_lines)
        assert box.get(0, "end")[-len(excluded["top"]):] == tuple(excluded["top"]) and abs(box.yview()[0] - 0.5) < 0.05
        stats.include_box.invoke()  # '추천 제외 목록 포함'을 켜면 제외 목록이 무엇이든 같은 설계가 나온다 (보던 자리는 그대로)
        included = dict(stats.plan_lines)
        assert all(included[lane] != excluded[lane] for lane in lanes) and abs(box.yview()[0] - 0.5) < 0.05
        for lane in lanes:
            ignored[lane].discard(names[lane])
        hidden_app.on_ignore_list_updated()
        assert stats.plan_lines == included
        stats.include_box.invoke()  # 끄면 지금의 제외 목록으로 돌아간다
        assert firsts() == picks
    finally:
        stats.include_ignored.set(False)
        for lane in lanes:
            ignored[lane].discard(names[lane])
        hidden_app.on_ignore_list_updated()
        box.yview_moveto(0)
