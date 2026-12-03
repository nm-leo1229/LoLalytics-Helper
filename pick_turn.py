"""픽창 세션(LCU /lol-champ-select/v1/session)에서 우리 팀의 픽 차례를 읽는다.

픽 순서·포지션은 스왑으로 바뀔 수 있어서 어디에도 저장해 두지 않는다. 부를 때마다
'끝나지 않은 우리 픽 액션 → 그 자리(cellId) → 지금 그 자리에 앉은 멤버 → 포지션'을 새로 따라간다.
"""
from common import LANES

SWAP_KEYS = ("pickOrderSwaps", "positionSwaps", "trades")


def _members(session):
    return {member.get("cellId"): member for member in session.get("myTeam") or [] if isinstance(member, dict)}


def _lane(member):
    position = str((member or {}).get("assignedPosition") or "").lower()
    return "support" if position == "utility" else position


def _ally_picks(session, members):
    """[(묶음 번호, 액션)]: 우리 팀 자리의 픽 액션을 드래프트 순서대로"""
    return [(index, action) for index, group in enumerate(session.get("actions") or []) if isinstance(group, list)
            for action in group
            if isinstance(action, dict) and action.get("type") == "pick" and action.get("actorCellId") in members]


def pick_turn(session):
    """{"state": "now" | "next", "lanes": [라인 1~2개]}: 우리 팀의 이번(고르는 중) 또는 다음 픽 차례.

    우리 픽이 모두 끝났거나, 차례의 포지션을 모르거나(포지션 없는 방), 한 번에 셋 이상 고르는 방식이면 None."""
    members = _members(session)
    pending = [(index, action) for index, action in _ally_picks(session, members) if not action.get("completed")]
    if not pending:
        return None
    # 고르는 중인 픽이 있으면 그것들이 차례다 (한 차례의 두 픽이 묶음 둘로 올 수도 있다). 없으면 다음 묶음
    turn = ([action for _, action in pending if action.get("isInProgress")]
            or [action for index, action in pending if index == pending[0][0]])
    lanes = list(dict.fromkeys(_lane(members[action["actorCellId"]]) for action in turn))
    if len(lanes) > 2 or any(lane not in LANES for lane in lanes):
        return None
    return {"state": "now" if any(action.get("isInProgress") for action in turn) else "next", "lanes": lanes}


def local_lane(session):
    """내 자리의 포지션 (모르면 None). 내가 아직 챔피언을 올리지 않았어도 읽는다."""
    lane = _lane(_members(session).get(session.get("localPlayerCellId")))
    return lane if lane in LANES else None


def turn_record(session):
    """차례 기록 한 건: 실제 판에서 스왑이 응답에 어떻게 나타났는지 나중에 확인하는 데 쓴다. 플레이어 이름·ID 는 넣지 않는다."""
    members = _members(session)
    record = {
        "turn": pick_turn(session),
        "members": [[cell, member.get("assignedPosition"), member.get("championId")] for cell, member in members.items()],
        # 챔피언 교환 뒤 끝난 액션의 챔피언이 고쳐지는지 보려고 멤버 값과 따로 남긴다
        "picks": [[index, action.get("actorCellId"), action.get("championId"),
                   bool(action.get("completed")), bool(action.get("isInProgress"))]
                  for index, action in _ally_picks(session, members)],
    }
    for key in SWAP_KEYS:
        if isinstance(session.get(key), list):
            record[key] = [{field: item.get(field) for field in ("id", "cellId", "state")}
                           for item in session[key] if isinstance(item, dict)]
    return record
