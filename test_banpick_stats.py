"""통계 분석 탭의 계산(banpick_stats) 검증: 손으로 답을 알 수 있는 작은 데이터로 확인한다 (창을 띄우지 않는다)."""
from banpick_stats import counter_plan, counter_rows, duo_pairs, lane_plan, table_inflations, worst_matchups


def entry(win, games=100_000):
    return {"win_rate": f"{win:.2f}", "games": f"{games:,}"}


def test_solo_lane_plan_removes_inflation_and_bans_the_counter():
    # strong 은 counter 에게만 지고(40%) 나머지를 이긴다(56%). 파일의 승률은 모두 2.5 씩 부풀려 넣는다.
    truth = {("strong", "counter"): 40, ("strong", "other1"): 56, ("strong", "other2"): 56, ("strong", "other3"): 56,
             ("counter", "other1"): 44, ("counter", "other2"): 44, ("counter", "other3"): 44,
             ("other1", "other2"): 50, ("other1", "other3"): 50, ("other2", "other3"): 50}
    truth.update({(b, a): 100 - win for (a, b), win in list(truth.items())})
    names = sorted({a for a, _ in truth})
    data = {(a, "top"): {"counters": {"top": {b.title(): entry(truth[a, b] + 2.5) for b in names if b != a}}} for a in names}

    plan = lane_plan(data, "top")

    assert plan["first"] == "strong"
    assert plan["ban"] == "counter"  # 선픽이 가장 불리한 상대
    # 선픽 점수: counter 를 밴하고 남은 상대 중 최저 승률 56. 부풀린 2.5 는 빠져야 한다
    assert plan["pick"]["strong"][2] == "counter" and abs(plan["pick"]["strong"][0] - 56.0) < 0.2
    assert lane_plan(data, "top", ignored={"other1"})["second"] != "other1"
    assert abs(table_inflations(data)["counters", "top", "top"] - 2.5) < 1e-9
    assert worst_matchups(data, "top") == plan["pick"]  # 선픽 카드 탭과 통계 분석 탭은 같은 점수를 쓴다
    # 형식이 틀어진 파일·칸은 건너뛰고 나머지로 같은 결과를 낸다
    broken = {**data, ("list", "top"): [], ("note",): {}, ("other3", "top"): {"counters": {"top": {**data["other3", "top"]["counters"]["top"], "Bad": "N/A"}}}}
    assert lane_plan(broken, "top")["first"] == "strong" and table_inflations(broken) == table_inflations(data)
    # 종류별 선픽: AP 목록에 있는 챔피언 중 1위와 없는 챔피언 중 1위 (밴할 챔피언은 건너뛴다)
    assert lane_plan(data, "top", ap={"strong"})["by_damage"][0][1] != "counter"
    assert lane_plan(data, "top", ap={"counter", "other2"})["by_damage"] == [("AD", "strong"), ("AP", "other2")]


def test_duo_lane_plan_undoes_partner_skew():
    # paired 는 good 서포터와 90% 를 함께해서 맞라인 승률이 높아 보일 뿐이고, 평균적인 서포터 분포에서는 solid 가 더 낫다.
    fillers = ["filler1", "filler2", "filler3"]
    with_support = {"paired": {"good": (60, 90_000), "plain": (48, 10_000)},
                    "solid": {"good": (56, 50_000), "plain": (56, 50_000)},
                    **{filler: {"good": (50, 50_000), "plain": (50, 50_000)} for filler in fillers}}
    versus = {("paired", "solid"): 51, **{(adc, filler): 56 for adc in ("paired", "solid") for filler in fillers},
              **{(a, b): 50 for a in fillers for b in fillers if a < b}}
    versus.update({(b, a): 100 - win for (a, b), win in list(versus.items())})
    data = {}
    for adc, partners in with_support.items():
        data[adc, "bottom"] = {
            "counters": {"bottom": {b.title(): entry(win) for (a, b), win in versus.items() if a == adc},
                         "support": {support.title(): entry(50) for support in partners}},
            "synergy": {"support": {support.title(): entry(*stat) for support, stat in partners.items()}}}
    for support, other in (("good", "plain"), ("plain", "good")):
        data[support, "support"] = {
            "counters": {"support": {other.title(): entry(50)}, "bottom": {adc.title(): entry(50) for adc in with_support}},
            "synergy": {"bottom": {adc.title(): entry(*partners[support]) for adc, partners in with_support.items()}}}

    plan = lane_plan(data, "bottom")

    assert plan["first"] == "solid"  # 선픽 점수 56: paired 를 밴하고 남은 상대(filler) 에게 56
    # paired: solid 를 밴하고 남은 상대에게 56, 여기에 서포터 분포를 반반으로 되돌린 차이 (60 + 48) / 2 - (60 * 0.9 + 48 * 0.1) = -4.8 을 더한다
    assert abs(plan["pick"]["paired"][0] - 51.2) < 0.3


def test_region_replaces_shares_and_shrinks_small_samples():
    from banpick_stats import _regional, region_shifts
    region = {"kr": {"bottom": {"Big": {"wr": 52.0, "games": 1_000_000}, "Small": {"wr": 52.0, "games": 100}}},
              "all": {"bottom": {"Big": {"wr": 50.0, "games": 9_000_000}, "Small": {"wr": 50.0, "games": 900}}}}
    shifts = region_shifts(region, "bottom")
    assert 1.99 < shifts["big"] <= 2.0 and shifts["small"] < 0.1  # 판수가 적으면 지역 차이를 거의 믿지 않는다
    mixed = _regional({"big": 0.5, "small": 0.3, "gone": 0.2}, region, "bottom")
    assert mixed["big"] > mixed["small"] and abs(sum(mixed.values()) - 1) < 1e-9  # 한국 목록에 없으면 전 지역 값
    assert _regional({"big": 1.0}, {}, "bottom") == {"big": 1.0}


def test_duo_pairs_need_both_files_and_pull_small_samples_toward_the_champions():
    # 원딜 a1·a2 와 서포터 s1·s2 는 모두 평범하다(50%). a1+s2 만 60% 인데 한쪽은 표본이 많고(20만 판) 한쪽은 적다(40판).
    def files(lucky_games):
        duo = {("a1", "s1"): (50, 200_000), ("a1", "s2"): (60, lucky_games), ("a2", "s1"): (50, 200_000), ("a2", "s2"): (50, 200_000)}
        data = {(a, "bottom"): {"synergy": {"support": {s.title(): {**entry(win, games), "pick_rate": "12.50"}
                                                        for (x, s), (win, games) in duo.items() if x == a}}} for a in ("a1", "a2")}
        data.update({(s, "support"): {"synergy": {"bottom": {a.title(): {**entry(win, games), "pick_rate": "7.25"}
                                                             for (a, x), (win, games) in duo.items() if x == s}}} for s in ("s1", "s2")})
        return data

    proven, lucky = duo_pairs(files(200_000)), duo_pairs(files(40))

    assert set(proven) == {("a1", "s1"), ("a1", "s2"), ("a2", "s1"), ("a2", "s2")}
    assert proven["a1", "s2"][1:] == ((200_000, 12.5), (200_000, 7.25))  # (원딜 파일의 판수·픽률, 서포터 파일의 판수·픽률)
    # 네 칸 평균이 52.5 라 부풀림 2.5 가 빠진다: 표본이 많으면 남은 57.5 를 거의 그대로 믿는다
    assert abs(proven["a1", "s2"][0] - 57.5) < 0.1
    assert lucky["a1", "s2"][0] < 54  # 40판짜리 60% 는 평범한 두 챔피언 쪽으로 당긴다
    # 한쪽 파일에만 있는 조합은 넣지 않는다
    one_sided = files(200_000)
    del one_sided["s2", "support"]["synergy"]["bottom"]["A1"]
    assert ("a1", "s2") not in duo_pairs(one_sided) and ("a2", "s2") in duo_pairs(one_sided)


def test_counter_plan_picks_fewest_counters_and_fewest_cards():
    # 흔한 챔피언 여섯(상대로 센다)과 점유율 1% 미만인 niche. 파일의 승률은 모두 2.5 씩 부풀려 넣는다.
    truth = {("safe", "spiky"): 50, ("safe", "f1"): 51.5, ("safe", "f2"): 51.5, ("safe", "f3"): 51.5, ("safe", "burst"): 47,
             ("spiky", "f1"): 56, ("spiky", "f2"): 56, ("spiky", "f3"): 46, ("spiky", "burst"): 44,
             ("f1", "f2"): 50, ("f1", "f3"): 50, ("f1", "burst"): 50, ("f2", "f3"): 50, ("f2", "burst"): 50, ("f3", "burst"): 47,
             **{("niche", common): 54 for common in ("safe", "spiky", "f1", "f2", "f3", "burst")}}
    truth.update({(b, a): 100 - win for (a, b), win in list(truth.items())})
    names = sorted({a for a, _ in truth})

    def files(niche_games):
        return {(a, "top"): {"counters": {"top": {b.title(): entry(truth[a, b] + 2.5, niche_games if "niche" in (a, b) else 1_000_000)
                                                  for b in names if b != a}}} for a in names}

    data = files(50_000)
    plan = counter_plan(data, "top", 49.0, ap={"burst", "niche"})

    assert plan["opponents"] == 6  # niche 는 점유율이 낮아 상대로는 세지 않는다
    (ad, ad_first, ad_cards), (ap, ap_first, ap_cards) = plan["types"]
    assert (ad, ap) == ("AD", "AP")
    # 선픽: burst(47) 를 밴하면 safe 에게는 49% 미만인 상대가 남지 않는다. spiky 는 burst 를 밴해도 f3(46) 가 남는다
    assert ad_first[0] == "safe" and abs(ad_first[1] - 50.0) < 0.2 and ad_first[2:] == ("burst", [])
    # 남는 카운터가 똑같이 없으면 밴 뒤 최저 승률이 높은 쪽: 점유율 1% 미만인 niche(54) 도 후보다
    assert ap_first[0] == "niche" and ap_first[3] == []
    # 후픽: 52% 이상으로 잡는 상대가 많은 카드부터. spiky 가 f1·f2 를, f3 가 spiky 를 잡고 나머지는 잡을 AD 가 없다
    assert [(card, sorted(b for b, _ in beaten)) for card, beaten in ad_cards] == [("spiky", ["f1", "f2"]), ("f3", ["spiky"])]
    # niche 한 장이 여섯을 모두 잡으므로 burst(safe·spiky·f3) 는 더 넣지 않는다
    assert [(card, len(beaten)) for card, beaten in ap_cards] == [("niche", 6)]
    assert all(win >= 52.0 for _, beaten in ad_cards + ap_cards for _, win in beaten)

    rows = counter_rows(plan, str.title)
    assert rows[:2] == ["AD 선픽  Safe  50.0", "  밴 Burst · 남는 카운터 없음"]
    assert "AD 후픽  상대 6명 중 3명" in rows and "AP 후픽  상대 6명 중 6명" in rows
    assert rows[rows.index("  F3") + 1].startswith("    Spiky  54.")
    # 추천 제외 목록의 챔피언은 후보에서만 빠지고 상대로는 남는다: spiky 만 남은 AD 선픽에는 f3 가 카운터로 남는다
    alone = counter_plan(data, "top", 49.0, ignored={"safe", "f1", "f2", "f3"}, ap={"burst", "niche"})
    assert alone["types"][0][1][0] == "spiky" and alone["types"][0][1][2:] == ("burst", ["f3"])
    assert "  밴 Burst · 남는 카운터 F3" in counter_rows(alone, str.title)
    # 상대는 점유율 1% 이상: niche 가 1.2% 면 선픽 카드 탭(1.5%)에서는 상대가 아니지만 여기서는 safe 의 밴 대상이 되고 burst 가 카운터로 남는다
    often = files(62_000)
    assert worst_matchups(often, "top")["safe"][2] == "burst"
    wide = counter_plan(often, "top", 49.0, ap={"burst", "niche"})
    assert wide["opponents"] == 7 and wide["types"][0][1][0] == "safe" and wide["types"][0][1][2:] == ("niche", ["burst"])
