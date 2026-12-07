"""픽 차례 판정 (창을 띄우지 않는다). 세션은 LCU 픽창 응답에서 판정에 쓰는 값만 남긴 모양이다."""
from pick_turn import local_lane, pick_turn, turn_record

POSITIONS = ["top", "jungle", "middle", "bottom", "utility"]  # 우리 팀 자리 0~4 의 포지션


def pick(cell, done=False, now=False, champion=0):
    return {"type": "pick", "actorCellId": cell, "championId": champion, "completed": done, "isInProgress": now}


def ban(cell, done=True):
    return {"type": "ban", "actorCellId": cell, "championId": 1, "completed": done, "isInProgress": not done}


def session(groups, positions=POSITIONS, cells=range(5)):
    """우리 팀이 블루(자리 0~4)인 판. 상대 자리는 5~9."""
    return {"localPlayerCellId": 3,
            "myTeam": [{"cellId": cell, "assignedPosition": position, "championId": 0} for cell, position in zip(cells, positions)],
            "actions": groups}


def draft(done=0, now=()):
    """1-2-2-2-2-1 순서의 픽 묶음. 앞에서부터 done 명이 확정했고 now 자리가 고르는 중이다."""
    order = [[0], [5, 6], [1, 2], [7, 8], [3, 4], [9]]
    flat = [cell for group in order for cell in group]
    return [[pick(cell, done=flat.index(cell) < done, now=cell in now) for cell in group] for group in order]


def test_single_pick_turn_in_progress():
    assert pick_turn(session(draft(now=[0]))) == {"state": "now", "lanes": ["top"]}


def test_two_allies_pick_together_in_action_order():
    assert pick_turn(session(draft(done=3, now=[1, 2]))) == {"state": "now", "lanes": ["jungle", "middle"]}


def test_one_of_two_locked_leaves_the_other_lane():
    groups = draft(done=3, now=[2])
    groups[2][0]["completed"] = True
    assert pick_turn(session(groups)) == {"state": "now", "lanes": ["middle"]}


def test_enemy_turn_shows_our_next_turn():
    assert pick_turn(session(draft(done=1, now=[5, 6]))) == {"state": "next", "lanes": ["jungle", "middle"]}


def test_ban_phase_shows_our_first_turn_as_next():
    bans = [[ban(cell, done=False) for cell in range(10)]]
    assert pick_turn(session(bans + draft())) == {"state": "next", "lanes": ["top"]}


def test_no_turn_when_our_picks_are_done_or_actions_are_missing():
    assert pick_turn(session(draft(done=9, now=[9]))) is None
    assert pick_turn(session([])) is None
    assert pick_turn({}) is None
    assert pick_turn({"myTeam": None, "actions": None}) is None


def test_no_turn_without_positions_or_when_everyone_picks_at_once():
    assert pick_turn(session(draft(now=[0]), positions=[""] * 5)) is None  # 포지션 없는 방
    assert pick_turn(session(draft(done=7, now=[3, 4]), positions=["top", "jungle", "middle", "bottom", ""])) is None
    assert pick_turn(session([[pick(cell, now=True) for cell in range(10)]])) is None  # 블라인드 픽


def test_pick_order_swap_shown_as_swapped_actor_cells():
    # 탑(자리 0)과 바텀(자리 3)이 픽 순서를 바꿨고, 클라이언트가 액션의 actorCellId 를 맞바꿔 내보낸 경우
    groups = draft(now=[0])
    groups[0][0]["actorCellId"], groups[4][0]["actorCellId"] = 3, 0
    assert pick_turn(session(groups)) == {"state": "now", "lanes": ["bottom"]}


def test_pick_order_swap_shown_as_swapped_member_cells():
    # 같은 스왑을 클라이언트가 두 멤버의 cellId 를 맞바꿔 내보낸 경우
    swapped = session(draft(now=[0]), cells=[3, 1, 2, 0, 4])
    assert pick_turn(swapped) == {"state": "now", "lanes": ["bottom"]}
    assert local_lane(swapped) == "top"  # 내 자리(3)에 지금 앉은 멤버의 포지션


def test_position_swap_changes_the_lane_of_the_turn():
    swapped = session(draft(now=[0]), positions=["utility", "jungle", "middle", "bottom", "top"])
    assert pick_turn(swapped) == {"state": "now", "lanes": ["support"]}


def test_local_lane_is_read_before_any_champion_is_picked():
    assert local_lane(session(draft())) == "bottom"
    assert local_lane(session(draft(), positions=[""] * 5)) is None
    assert local_lane({}) is None


def test_turn_record_keeps_both_champion_sources_and_no_player_identity():
    groups = draft(done=1, now=[5, 6])
    groups[0][0]["championId"] = 266
    raw = session(groups)
    raw["myTeam"][0].update(championId=103, summonerId=777, puuid="secret", gameName="친구")  # 챔피언 교환 뒤 멤버 값만 바뀐 경우
    raw["pickOrderSwaps"] = [{"id": 1, "cellId": 1, "state": "AVAILABLE", "puuid": "secret"}]
    record = turn_record(raw)
    assert record["turn"] == {"state": "next", "lanes": ["jungle", "middle"]}
    assert record["members"][0] == [0, "top", 103]
    assert record["picks"][0] == [0, 0, 266, True, False]
    assert record["pickOrderSwaps"] == [{"id": 1, "cellId": 1, "state": "AVAILABLE"}]
    assert "secret" not in str(record) and "친구" not in str(record) and "777" not in str(record)


def test_double_pick_sent_as_one_group_per_pick_keeps_both_lanes():
    groups = [[pick(0, done=True)], [pick(5, done=True)], [pick(6, done=True)], [pick(1, now=True)], [pick(2, now=True)]]
    assert pick_turn(session(groups)) == {"state": "now", "lanes": ["jungle", "middle"]}
