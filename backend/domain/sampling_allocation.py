"""Pure sampling rules: lot quota allocation with ink-family retention safeguards.

每次拟合取满 :data:`TARGET_SAMPLE` 斑（余样不足则全取），各寄修批入选占比与余样占比
之差不超过 :data:`TOLERANCE_PP` 个百分点，且每种墨类至少留一支；稀有墨类额外留样。
模块不接触数据库，输入为带 ``code``、``owner_lot``、``ink_family`` 的余样行，输出入选
编号与可落库的取舍说明。
"""
from collections import defaultdict

TARGET_SAMPLE = 300
TOLERANCE_PP = 5.0
MIN_FIT_OBSERVATIONS = 6
RARE_SHARE_PCT = 10.0


def _largest_remainder(weights, seats):
    """按权重用最大余数法分配整数席次，平局按键名稳定打散。"""
    total = sum(weights.values())
    raw = {key: seats * weight / total for key, weight in weights.items()}
    quota = {key: int(value) for key, value in raw.items()}
    remaining = seats - sum(quota.values())
    for key in sorted(weights, key=lambda item: (-(raw[item] - quota[item]), item))[:remaining]:
        quota[key] += 1
    return quota


def _family_retention(pool_family, pool_size):
    """每种墨类至少留一支；稀有墨类（占比低于 10%）保留半数（向上取整）。"""
    keep = {}
    for family, count in pool_family.items():
        share_pct = 100.0 * count / pool_size
        if count == 1:
            keep[family] = 1
        elif share_pct < RARE_SHARE_PCT:
            keep[family] = max(1, -(-count // 2))
        else:
            keep[family] = 1
    return keep


def plan_draw(rows, target=TARGET_SAMPLE):
    """返回 ``(selected_codes, decision)``，``decision`` 记录全部配额与取舍。"""
    pool_size = len(rows)
    if pool_size == 0:
        return [], {"target_size": target, "pool_size": 0, "selected_size": 0,
                    "tolerance_pp": TOLERANCE_PP, "max_lot_deviation_pp": 0.0,
                    "family_retention": [], "lots": [], "notes": ["册中没有可轮选的墨斑"]}

    lots = sorted({row["owner_lot"] for row in rows})
    families = sorted({row["ink_family"] for row in rows})
    pool_lot = defaultdict(int)
    pool_family = defaultdict(int)
    for row in rows:
        pool_lot[row["owner_lot"]] += 1
        pool_family[row["ink_family"]] += 1

    seats = min(target, pool_size)
    keep = _family_retention(dict(pool_family), pool_size)
    family_cap = {family: pool_family[family] - keep[family] for family in families}

    notes = []
    if pool_size < target:
        notes.append(f"在册余样仅 {pool_size} 斑，不足 {target}，按规则全取；受墨类保底限制的部分另行说明")
    for family in families:
        if family_cap[family] == 0:
            notes.append(
                f"墨类 {family} 仅余 {pool_family[family]} 斑，保留 {keep[family]} 斑，本次不取"
            )
        elif keep[family] > 1:
            notes.append(
                f"稀有墨类 {family} 余 {pool_family[family]} 斑，留样 {keep[family]} 斑，"
                f"至多入选 {family_cap[family]} 斑"
            )

    quota = _largest_remainder({lot: pool_lot[lot] for lot in lots}, seats)
    for lot in lots:
        if quota[lot] == 0:
            notes.append(f"寄修批 {lot} 仅占余样 {pool_lot[lot]} 斑，配额取整为 0，本次不入选、余样留册")

    # 同批同墨类内部按编号稳定排序，保证两班、两次提交取样可复现。
    ordered = sorted(rows, key=lambda row: (row["owner_lot"], row["ink_family"], row["code"]))
    selected = set()
    taken_lot = defaultdict(int)
    taken_family = defaultdict(int)

    def selectable(row):
        return row["code"] not in selected and taken_family[row["ink_family"]] < family_cap[row["ink_family"]]

    # 第一轮：按各寄修批配额、墨类上限逐批填席。
    for lot in lots:
        for row in ordered:
            if row["owner_lot"] != lot or not selectable(row) or taken_lot[lot] >= quota[lot]:
                continue
            selected.add(row["code"])
            taken_lot[lot] += 1
            taken_family[row["ink_family"]] += 1

    # 第二轮：保底/稀有规则造成的空席，优先补给欠配额的寄修批，再均摊给其余批。
    while len(selected) < seats:
        candidates = [row for row in ordered if selectable(row)]
        if not candidates:
            notes.append("墨类保底规则已无更多可取墨斑，实际入选少于目标席次")
            break
        candidates.sort(
            key=lambda row: (-(quota[row["owner_lot"]] - taken_lot[row["owner_lot"]]),
                             row["owner_lot"], row["ink_family"], row["code"])
        )
        row = candidates[0]
        selected.add(row["code"])
        taken_lot[row["owner_lot"]] += 1
        taken_family[row["ink_family"]] += 1

    lot_report = []
    for lot in lots:
        target_share = round(100.0 * pool_lot[lot] / pool_size, 2)
        actual_share = round(100.0 * taken_lot[lot] / len(selected), 2) if selected else 0.0
        lot_report.append({
            "owner_lot": lot, "pool": pool_lot[lot], "quota": quota[lot],
            "selected": taken_lot[lot], "pool_share_pct": target_share,
            "selected_share_pct": actual_share,
            "deviation_pp": round(actual_share - target_share, 2),
        })

    family_report = [
        {"ink_family": family, "pool": pool_family[family], "retained": keep[family],
         "selected": taken_family[family]}
        for family in families
    ]
    max_deviation = max((abs(item["deviation_pp"]) for item in lot_report), default=0.0)
    if max_deviation > TOLERANCE_PP:
        notes.append(
            f"寄修批占比最大偏差 {max_deviation:.2f} 个百分点超出 {TOLERANCE_PP:.0f}，"
            "系墨类保底留样约束所致，保底规则优先"
        )
    else:
        notes.append(f"各寄修批入选占比与余样占比最大偏差 {max_deviation:.2f} 个百分点，符合五个百分点容差")

    decision = {
        "target_size": target,
        "pool_size": pool_size,
        "selected_size": len(selected),
        "tolerance_pp": TOLERANCE_PP,
        "max_lot_deviation_pp": round(max_deviation, 2),
        "family_retention": family_report,
        "lots": lot_report,
        "notes": notes,
    }
    selected_codes = [row["code"] for row in ordered if row["code"] in selected]
    return selected_codes, decision
