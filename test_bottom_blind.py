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

    for lane in ("top", "middle", "bottom", "support"):
        assert any("초중반형" in row and "Ezreal" in row for row in lines(lane))
    assert "  선픽 점수 49.20  (밴 Draven → Ezreal)" in lines("bottom")
    assert "후반형 선픽  조건 충족 없음" in lines("support")
    stats.extra_ban.set("Draven")  # 밴할 상대가 이미 밴됐으면 다시 밴하라고 하지 않는다
    stats.extra_ban.event_generate("<<ComboboxSelected>>")
    root.update()
    assert "  선픽 점수 49.20" in lines("bottom")
    assert all("후반형" not in row and "초중반형" not in row for row in lines("jungle"))
    stats.extra_ban.set("Ezreal")
    stats.extra_ban.event_generate("<<ComboboxSelected>>")
    root.update()
    assert "초중반형 선픽  조건 충족 없음" in lines("bottom")
    assert "  선픽 점수 49.20" in lines("bottom")  # 그다음 상대(Ezreal)가 밴돼도 근거를 빼고 점수만
    assert app.banned_champions == set()  # 추가 밴은 비교용이라 픽창 밴에 들어가지 않는다
    stats.extra_ban.current(0)
    stats.extra_ban.event_generate("<<ComboboxSelected>>")
    app.client_watcher = SimpleNamespace(resolve_champion_id=lambda cid: "zeri")
    app._apply_client_snapshot({"enemyBans": [119]})
    assert "후반형 선픽  조건 충족 없음" in lines("bottom")
    app._apply_client_snapshot({})
    assert any("후반형" in row and "Zeri" in row for row in lines("bottom"))

    app.ignored_champions = {lane: {"ezreal"} for lane in LANES}  # 추천 제외 목록의 챔피언은 유형별 선픽에서도 뺀다 (목록을 바꾸면 바로)
    app.counter_synergy_tab = app.op_duos_tab = app.ignore_tab = None
    app.on_ignore_list_updated()
    assert "초중반형 선픽  조건 충족 없음" in lines("bottom")
