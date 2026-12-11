import tkinter as tk
from tkinter import ttk

from banpick_stats import (COUNTER_OPPONENT_SHARE, COUNTER_PLAN_LANES, HARD_COUNTER_WIN, MIN_CANDIDATE_SHARE, counter_plan,
                           counter_rows, lane_plan, plan_rows)
from bottom_blind import STYLE_LANES, phase_scores, style_pick_rows
from common import LANES
from pre_pick_tab import PRE_PICK_MIN_WIN_RATE, add_lane_lists, fill_lane_lists
from weight_settings_tab import LANE_DISPLAY_NAMES

FOOTER = (
    f"{'·'.join(LANE_DISPLAY_NAMES[lane] for lane in COUNTER_PLAN_LANES)}: 선픽은 최악의 상대 하나를 밴한 뒤 카운터(승률 {PRE_PICK_MIN_WIN_RATE:g}% 미만인 상대)가 "
    "가장 적은 챔피언입니다 (같으면 옆에 적은 '밴 뒤 남은 최저 승률'이 높은 쪽).\n"
    f"  후픽은 하드카운터(승률 {HARD_COUNTER_WIN:g}% 이상)로 가장 많은 상대를 가장 적은 카드로 잡는 조합입니다. "
    f"수집된 챔피언 전부에서 고릅니다. 상대는 점유율 {COUNTER_OPPONENT_SHARE:.0%} 이상을 봅니다.\n"
    f"그 밖의 라인: 유형별 선픽은 선픽 카드(최악의 상대 하나를 밴한 뒤 남은 최저 승률 {PRE_PICK_MIN_WIN_RATE:g}% 이상, 선픽 카드 탭의 ★) 중에서 고릅니다.\n"
    "15–25분과 30–40분은 그 시간에 끝난 경기의 라인 평균 대비 승률 차이입니다. 밴된 챔피언은 후보에서 뺍니다.\n"
    f"추천 제외 목록의 챔피언은 모든 칸의 후보에서 뺍니다 ('추천 제외 목록 포함'을 켜면 넣습니다). 종합 설계는 점유율 {MIN_CANDIDATE_SHARE:.0%} 이상을 봅니다. 선픽·대안 점수는 최악의 상대 하나를 밴한 뒤 남은 최저 승률입니다.\n"
    "AD·AP는 피해 유형별 선픽입니다. 후픽의 +값은 준비했을 때의 전체 승률 이득(%p), 들여 쓴 줄은 그 상황에서의 승률입니다."
)


class StatsTab:
    def __init__(self, notebook, app):
        self.app = app
        self.plan_lines = {}
        tab = tk.Frame(notebook)
        notebook.add(tab, text="통계 분석")
        controls = tk.Frame(tab)
        controls.pack(side="bottom", fill="x", padx=10, pady=(0, 6))
        self.status = tk.Label(controls, anchor="w")
        self.status.pack(side="left")
        self.extra_ban = ttk.Combobox(controls, state="readonly", width=15)
        self.extra_ban.pack(side="right")
        tk.Label(controls, text="유형별 선픽에 추가할 밴").pack(side="right", padx=4)
        self.include_ignored = tk.BooleanVar(tab)
        self._compute()
        self.lane_lists = add_lane_lists(tab, self.plan_lines.get, FOOTER)
        # 목록이 만들어진 뒤에 붙인다: 누르면 목록을 다시 채운다
        self.include_box = tk.Checkbutton(controls, text="추천 제외 목록 포함", variable=self.include_ignored, command=self.refresh_ignored)
        self.include_box.pack(side="right", padx=8)
        self.extra_ban.bind("<<ComboboxSelected>>", lambda _: self.refresh_styles())
        tab.after_idle(self.refresh_styles)

    def _ignored(self, lane):
        """이 탭의 후보에서 뺄 챔피언: '추천 제외 목록 포함'을 켜면 아무도 빼지 않는다."""
        return () if self.include_ignored.get() else self.app.ignored_champions.get(lane, ())

    def _compute(self):
        app = self.app
        champions = {name for snapshot in app.blind_snapshots.values() for name in snapshot.get("profiles", {})}
        self.ban_names = {app.format_display_name(name): name for name in champions}
        self.extra_ban.configure(values=["없음", *sorted(self.ban_names)])
        if self.extra_ban.get() not in self.ban_names:  # 새 통계에도 있는 챔피언이면 고른 밴을 유지한다
            self.extra_ban.current(0)
        for lane in LANES:
            try:
                if lane in COUNTER_PLAN_LANES:
                    self.plan_lines[lane] = counter_rows(counter_plan(
                        app.lane_files, lane, PRE_PICK_MIN_WIN_RATE, self._ignored(lane), app.ap_champions,
                        getattr(app, "region", None)), app.format_display_name)
                    continue
                plan = lane_plan(app.lane_files, lane, self._ignored(lane), app.ap_champions, getattr(app, "region", None))
                profiles = app.blind_snapshots.get(lane, {}).get("profiles", {})
                phases = phase_scores(profiles) if lane in STYLE_LANES else None
                self.plan_lines[lane] = plan_rows(plan, LANE_DISPLAY_NAMES, app.format_display_name, phases)
            except Exception as error:
                self.plan_lines[lane] = [f"설계를 계산하지 못했습니다: {error!r}"]

    def refresh(self):
        """통계를 새로 받은 뒤 종합 설계와 유형별 선픽을 다시 계산한다."""
        self._compute()
        fill_lane_lists(self.lane_lists, self.plan_lines.get)
        self.refresh_styles()

    def refresh_ignored(self):
        """추천 제외 목록이 바뀌거나 '추천 제외 목록 포함'을 누르면 모든 칸을 바로 다시 계산한다. 보던 자리(스크롤)는 그대로 둔다."""
        # ponytail: 어느 라인이 바뀌었는지 몰라 전부 다시 계산한다 (약 0.4초). 느려지면 제외 목록이 바뀐 라인만
        positions = {lane: box.yview()[0] for lane, box in self.lane_lists.items()}
        self.refresh()
        for lane, box in self.lane_lists.items():
            box.yview_moveto(positions[lane])

    def refresh_styles(self):
        bans = set(self.app.banned_champions)
        extra = self.ban_names.get(self.extra_ban.get())
        if extra:
            bans.add(extra)
        for lane in set(STYLE_LANES) - set(COUNTER_PLAN_LANES):  # 카운터 설계 라인은 유형별 선픽을 붙이지 않는다
            profiles = self.app.blind_snapshots.get(lane, {}).get("profiles", {})
            pre_picks = {champion: pick for champion, pick in self.app.pre_pick_worst.get(lane, {}).items()
                         if pick[0] >= PRE_PICK_MIN_WIN_RATE and champion not in self._ignored(lane)}
            prefix = style_pick_rows(lane, profiles, pre_picks, bans, self.app.format_display_name)
            box = self.lane_lists[lane]
            # 종합 설계와 그 스크롤 위치는 유지하고 시간대별 선픽 문구만 갱신한다.
            position = box.yview()[0]
            old_count = box.size() - len(self.plan_lines[lane])
            if old_count:
                box.delete(0, old_count - 1)
            for row in reversed(prefix + [""]):
                box.insert(0, row)
            box.yview_moveto(position)
        labels = ", ".join(self.app.format_display_name(name) for name in sorted(bans)) or "없음"
        dates = sorted({s["collected_on"] for s in self.app.blind_snapshots.values() if s.get("collected_on")})
        region = getattr(self.app, "region", None)
        source = (f"상성 글로벌 30일 · 비중·챔피언 승률 한국 14일 ({region.get('collected_on', '?')})" if region
                  else "글로벌 마스터+ 최근 30일")
        self.status.configure(text=f"유형별 선픽 · {source} · 수집 {', '.join(dates) or '자료 없음'} · 적용 밴 {labels}")


def add_stats_tab(notebook, app):
    return StatsTab(notebook, app)
