"""라인별 선픽 카드의 종료 시간대별 상대 성적."""

import json
from dataclasses import dataclass
from pathlib import Path
from statistics import median


STYLE_LANES = ("top", "middle", "bottom", "support")
MIN_OPPONENT_POPULARITY = 1.5
PRIOR_GAMES = 500


def valid_profile(profile):
    if not isinstance(profile, dict):
        return False
    bins = profile.get("time")
    matchups = profile.get("matchups")
    if not isinstance(bins, list) or len(bins) != 7 or not isinstance(matchups, dict) or not matchups:
        return False
    for pair in bins:
        if not isinstance(pair, list) or len(pair) != 2:
            return False
        games, wins = pair
        if type(games) is not int or type(wins) is not int or not 0 <= wins <= games:
            return False
    return all(isinstance(row, dict) and type(row.get("games")) is int and row["games"] > 0
               and all(isinstance(row.get(key), (int, float)) and 0 <= row[key] <= 100
                       for key in ("win_rate", "popularity")) for row in matchups.values())


def snapshot_path(data_dir, lane):
    if lane not in STYLE_LANES:
        raise ValueError(f"Unsupported phase-analysis lane: {lane}")
    return Path(data_dir, "blind_pick", f"{lane}.json")


def load_lane_snapshot(data_dir, lane):
    try:
        with snapshot_path(data_dir, lane).open(encoding="utf-8") as handle:
            snapshot = json.load(handle)
        profiles = snapshot.get("profiles") if isinstance(snapshot, dict) else None
        if isinstance(profiles, dict) and profiles and all(map(valid_profile, profiles.values())):
            return snapshot
    except (OSError, ValueError):
        pass
    return {}


def load_bottom_snapshot(data_dir):
    return load_lane_snapshot(data_dir, "bottom")


@dataclass(frozen=True)
class LaneCard:
    champion: str
    early: float
    late: float

    @property
    def early_style(self):
        return self.early >= self.late


def common_opponent_weights(profiles):
    opponents = {name for profile in profiles.values() for name in profile["matchups"]}
    weights = {}
    for opponent in opponents:
        rates = [profile["matchups"].get(opponent, {}).get("popularity", 0)
                 for name, profile in profiles.items() if name != opponent]
        if rates:
            weight = median(rates)
            if weight > MIN_OPPONENT_POPULARITY:
                weights[opponent] = weight
    return weights


def phase_scores(profiles):
    """5분 구간별 라인 평균을 먼저 구한다. 밴과 후보 제한은 이 기준선을 바꾸지 않는다."""
    baselines = {}
    for index in (1, 2, 4, 5):
        pairs = [profile["time"][index] for profile in profiles.values()]
        total_games = sum(games for games, _ in pairs)
        if not total_games:
            return {}
        baselines[index] = sum(wins for _, wins in pairs) / total_games

    scores = {}
    for champion, profile in profiles.items():
        bins = profile["time"]
        if any(bins[index][0] == 0 for index in baselines):
            continue
        deltas = [100 * (bins[i][1] - bins[i][0] * baseline) / (bins[i][0] + PRIOR_GAMES)
                  for i, baseline in baselines.items()]
        early = (deltas[0] + deltas[1]) / 2
        late = (deltas[2] + deltas[3]) / 2
        scores[champion] = (early, late)
    return scores


def rank_lane_cards(profiles, lane, pre_picks, banned=frozenset()):
    """선픽 카드(pre_picks: 선픽 카드 탭의 ★, 추천 표의 태그와 같은 목록) 중 시간대 성적이 라인 평균을 웃도는 후보."""
    if lane not in STYLE_LANES:
        return []
    cards = [LaneCard(champion, early, late) for champion, (early, late) in phase_scores(profiles).items()
             if champion in pre_picks and champion not in banned and max(early, late) > 0]
    return sorted(cards, key=lambda card: (not card.early_style, -max(card.early, card.late),
                                           -pre_picks[card.champion][0], card.champion))


def style_pick_rows(lane, profiles, pre_picks, banned=(), name=str):
    """라인 칸에 표시할 유형별 1순위. pre_picks 는 {선픽 카드: (선픽 점수, 그 점수를 정한 상대, 밴할 상대)}. 없으면 해당 유형은 비워 둔다."""
    if lane not in STYLE_LANES:
        return []
    cards = rank_lane_cards(profiles, lane, pre_picks, banned)
    rows = []
    for early_style, label in ((True, "초중반형 선픽"), (False, "후반형 선픽")):
        card = next((c for c in cards if c.early_style == early_style), None)
        if card is None:
            rows.append(f"{label}  " + ("조건 충족 없음" if profiles else "시간대 자료 없음"))
            continue
        # ponytail: 선픽 점수는 선픽 카드 탭과 같은 값이라 적용 밴을 다시 계산하지 않는다 (밴된 후보만 뺀다)
        win, opponent, ban = pre_picks[card.champion]
        # 근거가 된 상대가 이미 밴됐으면 "그 챔피언을 밴하라"는 말이 틀리므로 점수만 보여 준다
        basis = "" if {ban, opponent} & set(banned) else f"  (밴 {name(ban)} → {name(opponent)})"
        rows.extend([f"{label}  {name(card.champion)}",
                     f"  15–25분 {card.early:+.2f}%p · 30–40분 {card.late:+.2f}%p",
                     f"  선픽 점수 {win:.2f}{basis}"])
    return rows
