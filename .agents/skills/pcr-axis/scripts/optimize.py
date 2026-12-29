# -*- coding: utf-8 -*-
"""轴搜索主程序：基线 → 消融 → 坐标下降 → 插入/删除 → 退火 → 盆地跳跃 → 全区间扫描。

用法：
    python optimize.py --src 基线.xlsx --axis start.json --out best.json --cut 0 --mode all

mode 取值：baseline | ablate | descend | hop | sweep | all
    baseline  只跑一次，打印蓝字/黑字/刀数
    ablate    逐刀删除 + 尾段截断，输出边际价值
    descend   坐标下降（含插入）
    hop       盆地跳跃（扰动后下降）
    sweep     全区间逐帧扫描（收敛判据）
    all       descend → (退火+下降) × N → hop

注意：本程序把"落地帧"作为轴本身（每次评估后重写），所以输出文件里的帧
      既是请求帧也是落地帧。
"""
from __future__ import annotations

import argparse
import json
import math
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from d5lib import Sim, axis_of, context, decode_save, fmt, seed_of  # noqa: E402

CHARS = ["P1", "P2", "P3", "P4", "P5"]
END = 5390.0  # 战斗末帧的安全上界，按实际 BattleTime 调整


# ------------------------------------------------------------------- 评估器
class Opt:
    def __init__(self, ctx, batch: int = 64, seed: int = 666):
        self.sim = Sim(ctx, batch=batch)
        self.seed = int(seed)
        self.cache: dict[str, tuple] = {}
        self.n = 0
        self.log_path: Path | None = None

    def log(self, msg: str) -> None:
        print(msg, flush=True)
        if self.log_path:
            with self.log_path.open("a", encoding="utf-8") as f:
                f.write(msg + "\n")

    @staticmethod
    def key(ax):
        return json.dumps([[round(float(x), 3) for x in r] for r in ax])

    def score_many(self, axes):
        """返回 (蓝字, 刀数元组, 结束帧, 黑字, Result, 落地帧轴)。结果剪枝后入缓存。"""
        res = [None] * len(axes)
        todo, idx = [], []
        for i, ax in enumerate(axes):
            k = self.key(ax)
            if k in self.cache:
                res[i] = self.cache[k]
            else:
                todo.append(ax)
                idx.append(i)
        if todo:
            for j, r in enumerate(self.sim.evaluate(todo, seed=self.seed)):
                ub = r["raw"]["Stats"]["UBTime"]
                pruned = [[float(x) for x in ub[c]] for c in range(5)]
                v = (r["damage"], tuple(len(x) for x in ub[:5]), r["frames"],
                     r["total"], r["result"], pruned)
                self.n += 1
                self.cache[self.key(todo[j])] = v
                res[idx[j]] = v
        return res


# ------------------------------------------------------------------- 搜索算子
def legal(ax, c, i, cut):
    lo = ax[c][i - 1] + 1.0 if i > 0 else cut + 1.0
    hi = ax[c][i + 1] - 1.0 if i + 1 < len(ax[c]) else END
    return lo, hi


def descend(opt, ax, best, cut=0.0, rounds=25, do_insert=True, do_delete=False, ins_step=12):
    deltas = (-120, -96, -64, -48, -32, -24, -16, -12, -8, -5, -3, -2, -1,
              1, 2, 3, 5, 8, 12, 16, 24, 32, 48, 64, 96, 120)
    for rnd in range(rounds):
        improved = 0
        order = [(c, i) for c in range(5) for i in range(len(ax[c]))]
        random.shuffle(order)
        for c, i in order:
            if i >= len(ax[c]):
                continue
            lo, hi = legal(ax, c, i, cut)
            cands = []
            for d in deltas:
                v = ax[c][i] + d
                if lo <= v <= hi:
                    a2 = [list(r) for r in ax]
                    a2[c][i] = float(v)
                    cands.append((v, a2))
            if not cands:
                continue
            vals = opt.score_many([x[1] for x in cands])
            bi = max(range(len(vals)), key=lambda k: vals[k][0])
            if vals[bi][0] > best[0]:
                ax, best = vals[bi][5], vals[bi]
                improved += 1
                opt.log(f"  shift {CHARS[c]}[{i}] -> {cands[bi][0]:g} blue={best[0]:,} UB={list(best[1])}")
        if do_insert:
            for c in range(5):
                cands = []
                for p in range(len(ax[c]) + 1):
                    lo = int(ax[c][p - 1]) + 4 if p > 0 else int(cut) + 4
                    hi = min(int(ax[c][p]) - 4, END) if p < len(ax[c]) else END
                    if hi - lo < 8:
                        continue  # 区间被 cut 与邻帧夹死，走分支 B3
                    for t in range(lo + ins_step, int(hi) + 1, ins_step):
                        a2 = [list(r) for r in ax]
                        a2[c] = a2[c][:p] + [float(t)] + a2[c][p:]
                        cands.append((t, a2))
                if not cands:
                    continue
                vals = opt.score_many([x[1] for x in cands])
                bi = max(range(len(vals)), key=lambda k: vals[k][0])
                if vals[bi][0] > best[0]:
                    ax, best = vals[bi][5], vals[bi]
                    improved += 1
                    opt.log(f"  insert {CHARS[c]} @{cands[bi][0]:g} blue={best[0]:,} UB={list(best[1])}")
        if do_delete:
            cands = []
            for c in range(5):
                for i in range(len(ax[c])):
                    a2 = [list(r) for r in ax]
                    del a2[c][i]
                    cands.append(a2)
            if cands:
                vals = opt.score_many(cands)
                bi = max(range(len(vals)), key=lambda k: vals[k][0])
                if vals[bi][0] > best[0]:
                    ax, best = vals[bi][5], vals[bi]
                    improved += 1
                    opt.log(f"  delete -> blue={best[0]:,} UB={list(best[1])}")
        opt.log(f"round {rnd}: blue={best[0]:,} UB={list(best[1])} improved={improved} sims={opt.n}")
        if improved == 0:
            break
    return ax, best


def anneal(opt, ax, best, cut=0.0, iters=5000, t0=2.5e6, t1=1.5e5):
    cur, curval = ax, best
    for it in range(iters):
        T = t0 * (t1 / t0) ** (it / max(1, iters - 1))
        c = random.randrange(5)
        mv = random.random()
        if mv < 0.78:
            if not cur[c]:
                continue
            i = random.randrange(len(cur[c]))
            lo, hi = legal(cur, c, i, cut)
            v = cur[c][i] + random.choice((-64, -40, -28, -20, -14, -9, -5, -2, 2, 5, 9, 14, 20, 28, 40, 64))
            if not (lo <= v <= hi):
                continue
            a2 = [list(r) for r in cur]
            a2[c][i] = float(v)
        elif mv < 0.93:
            p = random.randrange(len(cur[c]) + 1)
            lo = int(cur[c][p - 1]) + 4 if p > 0 else int(cut) + 4
            hi = min(int(cur[c][p]) - 4, END) if p < len(cur[c]) else END
            if hi - lo < 6:
                continue
            a2 = [list(r) for r in cur]
            a2[c] = a2[c][:p] + [float(random.randint(lo, int(hi)))] + a2[c][p:]
        else:
            if len(cur[c]) <= 1:
                continue
            a2 = [list(r) for r in cur]
            del a2[c][random.randrange(len(a2[c]))]
        val = opt.score_many([a2])[0]
        d = val[0] - curval[0]
        if d > 0 or random.random() < math.exp(d / max(T, 1.0)):
            cur, curval = val[5], val
            if val[0] > best[0]:
                best = val
                opt.log(f"  SA#{it} blue={best[0]:,} UB={list(best[1])}")
        if it % 1000 == 999:
            opt.log(f"  SA {it+1}/{iters} cur={curval[0]:,} best={best[0]:,}")
    return cur, best


def perturb(ax, k, cut=0.0):
    ax = [list(r) for r in ax]
    for _ in range(k):
        c = random.randrange(5)
        mv = random.random()
        if mv < 0.6 and ax[c]:
            i = random.randrange(len(ax[c]))
            lo, hi = legal(ax, c, i, cut)
            v = ax[c][i] + random.choice((-200, -140, -100, -72, -56, -40, -28, -18, 18, 28, 40, 56, 72, 100, 140, 200))
            if lo <= v <= hi:
                ax[c][i] = float(v)
        elif mv < 0.82:
            p = random.randrange(len(ax[c]) + 1)
            lo = int(ax[c][p - 1]) + 4 if p > 0 else int(cut) + 4
            hi = min(int(ax[c][p]) - 4, END) if p < len(ax[c]) else END
            if hi - lo > 8:
                ax[c] = ax[c][:p] + [float(random.randint(lo, int(hi)))] + ax[c][p:]
        else:
            if len(ax[c]) > 2:
                j = random.randrange(1, len(ax[c]) - 1)
                lo, hi = ax[c][j - 1] + 1, ax[c][j + 1] - 1
                if hi > lo:
                    ax[c][j] = float(random.randint(int(lo), int(hi)))
    return ax


def hop(opt, ax, best, out, cut=0.0, iters=300):
    for it in range(iters):
        cand = perturb(ax, random.choice((1, 1, 2, 2, 3, 4, 6)), cut)
        v = opt.score_many([cand])[0]
        if v[0] < best[0] - 4.0e6:
            continue
        c2, v2 = descend(opt, v[5], v, cut, rounds=4)
        if v2[0] > best[0]:
            ax, best = c2, v2
            save(out, ax, best, f"hop{it}")
            opt.log(f"HOP#{it} blue={best[0]:,} black={best[3]:,} UB={list(best[1])}")
        if it % 10 == 9:
            opt.log(f" hop {it+1}/{iters} best={best[0]:,} sims={opt.n}")
    return ax, best


def sweep(opt, ax, best, out, cut=0.0, step=2, rounds=8):
    """全区间逐帧扫描：收敛判据之一。"""
    for rnd in range(rounds):
        improved = 0
        for c in range(5):
            for i in [k for k, f in enumerate(ax[c]) if f > cut]:
                if i >= len(ax[c]):
                    continue
                lo, hi = legal(ax, c, i, cut)
                cands = []
                for v in range(int(lo), int(min(hi, END)) + 1, step):
                    if v == ax[c][i]:
                        continue
                    a2 = [list(r) for r in ax]
                    a2[c][i] = float(v)
                    cands.append((v, a2))
                if not cands:
                    continue
                vals = opt.score_many([x[1] for x in cands])
                bi = max(range(len(vals)), key=lambda k: vals[k][0])
                if vals[bi][0] > best[0]:
                    ax, best = vals[bi][5], vals[bi]
                    improved += 1
                    opt.log(f"  sweep {CHARS[c]}[{i}] -> {cands[bi][0]:g} blue={best[0]:,}")
        opt.log(f"sweep round {rnd}: blue={best[0]:,} improved={improved}")
        if improved == 0:
            break
    return ax, best


def ablate(opt, ax, best):
    opt.log(f"base blue={best[0]:,} UB={list(best[1])}")
    cands, tags = [], []
    for c in range(5):
        for i in range(len(ax[c])):
            a2 = [list(r) for r in ax]
            del a2[c][i]
            cands.append(a2)
            tags.append((c, i, ax[c][i]))
    for (c, i, f), v in zip(tags, opt.score_many(cands)):
        opt.log(f"  删 {CHARS[c]}[{i}]@{f:g} -> {v[0]:,} ({v[0]-best[0]:+,})")
    prev = best[0]
    for k in range(1, min(7, len(ax[1]))):
        a2 = [list(r) for r in ax]
        a2[1] = a2[1][:len(a2[1]) - k]
        v = opt.score_many([a2])[0]
        opt.log(f"  去掉末{k}刀 -> {v[0]:,}  第{len(ax[1])-k+1}刀价值约 {prev-v[0]:,}")
        prev = v[0]


def save(path: Path, ax, best, tag=""):
    path.write_text(json.dumps({"axis": ax, "blue": best[0], "ub": list(best[1]),
                                "frames": best[2], "black": best[3], "tag": tag},
                               ensure_ascii=False), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True, help="基线轴 xlsx（提供队伍/装备/设置）")
    ap.add_argument("--axis", help="起点 json；不给则用 --src 里的轴")
    ap.add_argument("--out", default="best.json")
    ap.add_argument("--cut", type=float, default=0.0, help="前缀锁定的最后一帧；0 表示不锁")
    ap.add_argument("--seed", type=int, default=None,
                    help="随机种子；不给则沿用轴内 RandomSeed，再回退 666")
    ap.add_argument("--mode", default="all",
                    choices=["baseline", "ablate", "descend", "hop", "sweep", "all"])
    ap.add_argument("--log", default="optimize.log")
    args = ap.parse_args()

    _, sv = decode_save(args.src)
    if args.axis:
        ax = [[float(f) for f in r] for r in json.loads(Path(args.axis).read_text(encoding="utf-8"))["axis"]][:5]
    else:
        ax = axis_of(sv)[:5]
    out = Path(args.out)
    seed = int(args.seed) if args.seed is not None else seed_of(sv)
    opt = Opt(context(sv, seed=seed), seed=seed)
    opt.log_path = Path(args.log)
    t0 = time.time()

    best = opt.score_many([ax])[0]
    ax = best[5]
    opt.log(f"起点 seed={seed} blue={best[0]:,} black={best[3]:,} UB={list(best[1])} frames={best[2]}")
    save(out, ax, best, "start")

    if args.mode == "baseline":
        for c in range(5):
            opt.log(f"  {CHARS[c]} {fmt(ax[c])}")
        return
    if args.mode == "ablate":
        ablate(opt, ax, best)
        return

    if args.mode in ("descend", "all"):
        ax, best = descend(opt, ax, best, args.cut, rounds=25)
        save(out, ax, best, "descend")
    if args.mode == "all":
        for cyc in range(6):
            ax, best = anneal(opt, ax, best, args.cut, iters=5000)
            ax, best = descend(opt, ax, best, args.cut, rounds=12)
            opt.log(f"=== 第{cyc+1}轮 blue={best[0]:,} {time.time()-t0:.0f}s")
            save(out, ax, best, f"cycle{cyc}")
    if args.mode in ("hop", "all"):
        ax, best = hop(opt, ax, best, out, args.cut)
    if args.mode in ("sweep", "all"):
        ax, best = sweep(opt, ax, best, out, args.cut)

    save(out, ax, best, "final")
    opt.log(f"最终 blue={best[0]:,} black={best[3]:,} UB={list(best[1])} frames={best[2]} sims={opt.n}")
    for c in range(5):
        opt.log(f"  {CHARS[c]} {fmt(ax[c])}")


if __name__ == "__main__":
    main()
