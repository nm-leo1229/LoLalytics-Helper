from tkinter import messagebox

from common import WARNING_ICON
from my_champions_tab import LaneChampionsTab


class IgnoreTab(LaneChampionsTab):
    """라인별 추천 제외 목록. 넣어 둔 라인에서만 추천/표시에서 빠진다."""

    TITLE = "추천 제외 목록"
    HINT = "라인에 넣어 둔 챔피언은 그 라인의 추천/표시에서 제외됩니다."

    def __init__(self, notebook, app_context):
        super().__init__(notebook, app_context, app_context.ignored_champions)

    def _changed(self):
        self.app.persist_ignored_champions()
        self.app.on_ignore_list_updated()  # refresh 도 여기서 부른다

    def ignore_selected_recommendations(self, selection):
        """추천 표에서 고른 챔피언을 지금 내 라인의 제외 목록에 넣는다."""
        lane = self.app.my_lane_var.get()
        if lane not in self.champions:
            messagebox.showinfo(self.TITLE, "내 라인을 먼저 선택하세요.")
            return
        if not selection:
            messagebox.showinfo(self.TITLE, "추천 리스트에서 제외할 챔피언을 선택하세요.")
            return
        added, duplicates = [], []
        for item_id in selection:
            values = self.app.recommend_tree.item(item_id, "values")
            if not values:
                continue
            canonical = self.app.resolve_champion_name(str(values[0]).removeprefix(f"{WARNING_ICON} ").strip())
            if not canonical:
                continue
            normalized = canonical.lower()
            (duplicates if normalized in self.champions[lane] else added).append(self._display(normalized))
            self.champions[lane].add(normalized)
        if added:
            self._changed()
            messagebox.showinfo(self.TITLE, f"{', '.join(added)} 제외 리스트에 추가했습니다.")
        if duplicates:
            messagebox.showinfo(self.TITLE, f"{', '.join(duplicates)} 는 이미 제외 리스트에 있습니다.")
