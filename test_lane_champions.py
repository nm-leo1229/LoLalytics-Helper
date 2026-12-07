import json

from common import LANES
from my_champions_tab import load_lane_champions, save_lane_champions


def test_legacy_list_goes_to_every_lane_and_round_trips(tmp_path):
    path = tmp_path / "ignored.json"
    path.write_text(json.dumps(["Ezreal", "draven"]), encoding="utf-8")
    _, lanes = load_lane_champions(path)
    assert lanes == {lane: {"ezreal", "draven"} for lane in LANES}

    lanes["top"].discard("ezreal")
    save_lane_champions(path, lanes, enabled=True)
    data, reloaded = load_lane_champions(path)
    assert data["enabled"] is True and reloaded == lanes and reloaded["middle"] == {"ezreal", "draven"}
