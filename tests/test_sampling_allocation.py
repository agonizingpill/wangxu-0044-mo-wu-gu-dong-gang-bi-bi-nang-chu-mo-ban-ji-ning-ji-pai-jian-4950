"""取样配额纯函数测试：300 上限、批次五个百分点容差、墨类保底与稀有留样。"""
import sys

sys.path.insert(0, "/workspace/backend")

from domain.sampling_allocation import (  # noqa: E402
    MIN_FIT_OBSERVATIONS,
    TARGET_SAMPLE,
    TOLERANCE_PP,
    plan_draw,
)


def make(rows_spec):
    rows = []
    for idx, (lot, family) in enumerate(rows_spec):
        rows.append({"code": f"SPOT-{idx:04}", "owner_lot": lot, "ink_family": family,
                     "density": 0.3, "tint_angle": 30.0, "spread_mm": 2.0, "edge_mm": 9.0})
    return rows


def equal_pools(spec):
    rows = []
    idx = 0
    for lot, families in spec.items():
        for family, count in families.items():
            for _ in range(count):
                rows.append({"code": f"SPOT-{idx:04}", "owner_lot": lot, "ink_family": family,
                             "density": 0.3, "tint_angle": 30.0, "spread_mm": 2.0, "edge_mm": 9.0})
                idx += 1
    return rows


def test_pools_over_300_take_exactly_target():
    rows = make([("LOT-A", "water_dye")] * 400 + [("LOT-B", "iron_gall")] * 200)
    selected, decision = plan_draw(rows)
    assert len(selected) == TARGET_SAMPLE
    assert decision["selected_size"] == TARGET_SAMPLE
    assert len(set(selected)) == TARGET_SAMPLE


def test_pool_under_300_takes_all_when_families_have_spare():
    rows = make([("LOT-A", "water_dye")] * 40 + [("LOT-B", "iron_gall")] * 30)
    selected, decision = plan_draw(rows)
    # 两类各有多余，每种留一支 => 取 68 支
    assert len(selected) == 68
    assert any("全取" in note for note in decision["notes"])


def test_lot_share_within_five_points_balanced_pool():
    spec = {"LOT-A": {"water_dye": 300, "iron_gall": 100},
            "LOT-B": {"water_dye": 200, "iron_gall": 200}}
    selected, decision = plan_draw(equal_pools(spec))
    assert len(selected) == TARGET_SAMPLE
    assert decision["max_lot_deviation_pp"] <= TOLERANCE_PP
    for lot in decision["lots"]:
        assert abs(lot["deviation_pp"]) <= TOLERANCE_PP


def test_three_skewed_lots_stay_within_tolerance():
    spec = {"LOT-A": {"water_dye": 500}, "LOT-B": {"iron_gall": 80},
            "LOT-C": {"water_dye": 20, "unknown": 10}}
    selected, decision = plan_draw(equal_pools(spec))
    assert len(selected) == TARGET_SAMPLE
    assert decision["max_lot_deviation_pp"] <= TOLERANCE_PP


def test_every_family_keeps_at_least_one():
    rows = make([("LOT-A", "water_dye")] * 250
                + [("LOT-B", "iron_gall")] * 40
                + [("LOT-C", "unknown")] * 30)
    selected, decision = plan_draw(rows)
    chosen_families = {rows_by_code(rows, code) for code in selected}
    pool_counts = {"water_dye": 250, "iron_gall": 40, "unknown": 30}
    selected_counts = {family: 0 for family in pool_counts}
    for code in selected:
        selected_counts[rows_by_code(rows, code)] += 1
    for family, pool in pool_counts.items():
        assert pool - selected_counts[family] >= 1
    assert set(chosen_families) == set(pool_counts)


def rows_by_code(rows, code):
    return next(row["ink_family"] for row in rows if row["code"] == code)


def test_singleton_family_never_taken():
    rows = make([("LOT-A", "water_dye")] * 100 + [("LOT-B", "iron_gall")] * 1)
    selected, decision = plan_draw(rows)
    assert "SPOT-0100" not in selected
    assert any("本次不取" in note for note in decision["notes"])
    report = next(item for item in decision["family_retention"] if item["ink_family"] == "iron_gall")
    assert report["selected"] == 0 and report["retained"] == 1


def test_rare_family_retains_half():
    rows = make([("LOT-A", "water_dye")] * 190 + [("LOT-B", "iron_gall")] * 10)
    selected, decision = plan_draw(rows)
    rare = next(item for item in decision["family_retention"] if item["ink_family"] == "iron_gall")
    # 占比 5% < 10%，保留 ceil(10/2)=5 支
    assert rare["retained"] == 5
    assert rare["selected"] == 5


def test_decision_is_deterministic():
    rows = make([("LOT-A", "water_dye")] * 180 + [("LOT-B", "iron_gall")] * 160)
    first, _ = plan_draw(rows)
    second, _ = plan_draw(rows)
    assert first == second


def test_empty_pool():
    selected, decision = plan_draw([])
    assert selected == []
    assert decision["selected_size"] == 0


def test_min_fit_constant_matches_cluster_rule():
    assert MIN_FIT_OBSERVATIONS == 6
