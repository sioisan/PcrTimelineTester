# -*- coding: utf-8 -*-
"""导出成品轴：写回 savePage、重建轴模板时间表、生成改动说明页，并读盘复验。

用法：
    python export.py --src 基线.xlsx --axis best.json --out 成品.xlsx
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill

sys.path.insert(0, str(Path(__file__).parent))
from d5lib import Sim, axis_of, context, decode_save, encode_save, fmt, seed_of  # noqa: E402

CHARS = ["P1", "P2", "P3", "P4", "P5"]


def clock(frame: float, total: int) -> str:
    sec = math.ceil((total - frame) / 60.0)
    return f"{sec // 60}:{sec % 60:02d}"


def find_header(t) -> int:
    for r in range(1, min(t.max_row, 60) + 1):
        if str(t.cell(row=r, column=1).value).strip() == "帧数":
            return r
    raise SystemExit("轴模板里找不到以 '帧数' 开头的时间表表头")


def put(t, r, c, val):
    """写入单元格；若落在合并区域里，先拆合并再写到锚点，避免 MergedCell 只读报错。"""
    cell = t.cell(row=r, column=c)
    if cell.__class__.__name__ == "MergedCell":
        for rng in list(t.merged_cells.ranges):
            if rng.min_row <= r <= rng.max_row and rng.min_col <= c <= rng.max_col:
                anchor = rng.coord.split(":")[0]
                t.unmerge_cells(str(rng))
                t[anchor] = val
                return
        return
    cell.value = val


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--axis", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--names", help="逗号分隔的 5 个角色名；不给则尝试从存档读，再退回 P1..P5")
    ap.add_argument("--seed", type=int, default=None,
                    help="随机种子；不给则沿用轴内 RandomSeed，再回退 666")
    args = ap.parse_args()

    global CHARS
    if args.names:
        CHARS = [x.strip() for x in args.names.split(",")][:5]

    header, save = decode_save(args.src)
    seed = int(args.seed) if args.seed is not None else seed_of(save)
    if not args.names:
        try:
            cs = save["playerGroupData"]["playerData"]["playrCharacters"]
            got = [c.get("name") or c.get("unitName") for c in cs][:5]
            if all(got):
                CHARS = got
        except Exception:
            pass
    orig5 = axis_of(save)[:5]
    new5 = [[float(f) for f in r] for r in
            json.loads(Path(args.axis).read_text(encoding="utf-8"))["axis"]][:5]

    sim = Sim(context(save, seed=seed))
    r1 = sim.evaluate([new5], seed=seed)[0]
    ub = r1["raw"]["Stats"]["UBTime"]
    trimmed = [[float(f) for f in new5[c] if f <= ub[c][-1]] for c in range(5)]
    r2 = sim.evaluate([trimmed], seed=seed)[0]
    if r2["damage"] != r1["damage"]:
        trimmed, r2 = new5, r1
    st = r2["raw"]["Stats"]
    ub = st["UBTime"]
    total = int(r2["frames"] or 5399)

    print(f"蓝字 {r2['damage']:,}  黑字 {r2['total']:,}  帧 {total}  Result {r2['result']}")
    print("刀数", [len(x) for x in ub[:5]])

    # ---- 写 savePage
    wb = openpyxl.load_workbook(args.src)
    s2 = json.loads(json.dumps(save))
    rows = [list(r) for r in trimmed]
    while len(rows) < len(save["UBExecTime"]):
        rows.append([])
    s2["UBExecTime"] = rows
    s2["playerGroupData"]["UBExecTimeData"] = rows
    wb["savePage"]["A2"] = encode_save(s2)
    wb["savePage"]["A1"] = header

    # ---- 重建轴模板时间表
    t = wb["轴模板"]
    hr = find_header(t)
    notes = {c: {} for c in range(5)}
    for rr in range(hr + 1, t.max_row + 1):
        nm = t.cell(row=rr, column=3).value
        fr = t.cell(row=rr, column=1).value
        op = t.cell(row=rr, column=4).value
        if nm in CHARS and isinstance(fr, (int, float)):
            notes[CHARS.index(nm)][float(fr)] = op

    for rng in list(t.merged_cells.ranges):
        if rng.min_row > hr:
            t.unmerge_cells(str(rng))
    for row in range(hr + 1, max(t.max_row, hr + 120) + 1):
        for col in range(1, 10):
            put(t, row, col, None)

    events = []
    for c in range(5):
        for i, f in enumerate(trimmed[c]):
            events.append((f, c, int(ub[c][i]) if i < len(ub[c]) else None))
    events.sort(key=lambda x: (x[0], x[1]))

    for col in (6, 7, 8):  # 单刀伤害等列无法重算，清表头避免看起来是 0
        put(t, hr, col, None)
    head = {1: "帧数", 2: "秒数", 3: "角色", 4: "操作", 5: "落地帧", 9: "备注"}
    for col, h in head.items():
        put(t, hr, col, h)
        t.cell(row=hr, column=col).font = Font(bold=True)

    row = hr + 1
    for f, c, fire in events:
        note = notes[c].get(float(f))  # 只有帧号完全相同才复用备注
        put(t, row, 1, f"{f:g}")
        put(t, row, 2, clock(f, total))
        put(t, row, 3, CHARS[c])
        put(t, row, 4, note or "")
        put(t, row, 5, "" if fire is None else str(fire))
        put(t, row, 9, "" if note else "新时序，需重录操作")
        row += 1
    put(t, row, 2, "TIME UP" if r2["result"] != 1 else "团灭")

    # ---- 改动说明
    if "改动说明" in wb.sheetnames:
        del wb["改动说明"]
    d = wb.create_sheet("改动说明", 0)
    d["A1"] = "轴优化说明"
    d["A1"].font = Font(bold=True, size=14)
    lines = [
        ("蓝字期望伤害", f"{r2['damage']:,}"),
        ("黑字实际伤害", f"{r2['total']:,}"),
        ("结束帧 / 结果", f"{total} / {'TIME UP' if r2['result'] != 1 else '团灭'}"),
        ("刀数", "/".join(str(len(x)) for x in ub[:5])),
        ("各角色伤害", " / ".join(f"{v:,}" for v in st["PlayerDamageList"])),
        ("随机种子", str(seed)),
    ]
    for i, (k, v) in enumerate(lines, start=3):
        d.cell(row=i, column=1, value=k).font = Font(bold=True)
        d.cell(row=i, column=2, value=v)

    base = len(lines) + 5
    for j, h in enumerate(["角色", "原轴", "新轴", "差异"], start=1):
        c = d.cell(row=base, column=j, value=h)
        c.font = Font(bold=True)
        c.fill = PatternFill("solid", fgColor="DDEBF7")
    for c in range(5):
        old = [float(x) for x in orig5[c]]
        new = [float(x) for x in trimmed[c]]
        used, matched, shifts = set(), set(), []
        for i, o in enumerate(old):  # 贪心最近匹配，避免 ±1 位移被误判为新增+删除
            bj, bd = None, 1e9
            for j, n in enumerate(new):
                if j in used:
                    continue
                if abs(n - o) < bd:
                    bd, bj = abs(n - o), j
            if bj is not None and bd <= 90:
                used.add(bj)
                matched.add(i)
                shifts.append(int(new[bj] - o))
        added = [int(new[j]) for j in range(len(new)) if j not in used]
        removed = [int(old[i]) for i in range(len(old)) if i not in matched]
        parts = [f"刀数 {len(old)}→{len(new)}"]
        if added:
            parts.append("新增 " + ", ".join(map(str, added)))
        if removed:
            parts.append("删除 " + ", ".join(map(str, removed)))
        if shifts:
            parts.append(f"位移 {min(shifts):+d}~{max(shifts):+d} 帧")
        d.cell(row=base + 1 + c, column=1, value=CHARS[c])
        d.cell(row=base + 1 + c, column=2, value=fmt(orig5[c]))
        d.cell(row=base + 1 + c, column=3, value=fmt(trimmed[c]))
        d.cell(row=base + 1 + c, column=4, value="；".join(parts))
    for col, w in (("A", 16), ("B", 62), ("C", 62), ("D", 30)):
        d.column_dimensions[col].width = w
    for rr in range(base + 1, base + 6):
        for cc in range(2, 5):
            d.cell(row=rr, column=cc).alignment = Alignment(wrap_text=True, vertical="top")

    wb.save(args.out)
    print("写出", args.out)

    # ---- 读盘复验
    _, chk = decode_save(args.out)
    ax = axis_of(chk)[:5]
    seed2 = seed if args.seed is not None else seed_of(chk, default=seed)
    r3 = Sim(context(chk, seed=seed2)).evaluate([ax], seed=seed2)[0]
    ok = r3["damage"] == r2["damage"]
    print(f"复验 blue={r3['damage']:,} black={r3['total']:,} 一致={ok}")
    if not ok:
        raise SystemExit("复验不一致，不要交付：回到落地帧重写")
    for c in range(5):
        print(CHARS[c], fmt(trimmed[c]))


if __name__ == "__main__":
    main()
