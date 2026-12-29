# -*- coding: utf-8 -*-
"""摸轴器交互层：读/写 xlsx 存档、组装请求、批量模拟。

环境变量：
    PCR_SIM_ENDPOINT  默认 http://127.0.0.1:8080/simulate
"""
from __future__ import annotations

import base64
import gzip
import json
import os
from copy import deepcopy
from pathlib import Path

import httpx
import openpyxl

ENDPOINT = os.environ.get("PCR_SIM_ENDPOINT", "http://127.0.0.1:8080/simulate")
BATTLE_TIME = 90
DEFAULT_SEED = 666


# --------------------------------------------------------------------- 存档读写
def decode_save(path: str | Path) -> tuple[str, dict]:
    """读 savePage：A1 是提示语，A2 是 base64(gzip(json))。"""
    wb = openpyxl.load_workbook(str(path), data_only=True)
    ws = wb["savePage"]
    header = ws["A1"].value
    raw = ws["A2"].value
    data = base64.b64decode(raw)
    try:
        data = gzip.decompress(data)
    except OSError:
        pass  # 有的存档没有压缩
    return header, json.loads(data.decode("utf-8"))


def encode_save(save: dict) -> str:
    raw = json.dumps(save, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return base64.b64encode(gzip.compress(raw, 9, mtime=0)).decode("ascii")


def write_save(src: str | Path, save: dict) -> None:
    """就地替换 savePage 的两处轴字段（其它页不动由调用方负责）。"""
    wb = openpyxl.load_workbook(str(src))
    ws = wb["savePage"]
    ws["A2"] = encode_save(save)
    wb.save(str(src))


# ------------------------------------------------------------------ 请求上下文
def context(save: dict, *, battle_time: int = BATTLE_TIME, seed: int = DEFAULT_SEED) -> dict:
    group = save["playerGroupData"]
    settings = dict(group.get("timeLineData", {}))
    is_talent = any(group.get(k, 0) for k in ("talentQuestMap", "talentQuestArea", "talentQuestIndex"))
    return {
        "PlayerList": deepcopy(group["playerData"]["playrCharacters"]),
        "EnemyList": [],
        "GuildEnemyList": list(group.get("selectedEnemyIDs", [])),
        "Settings": {**settings, "UseFixedRandomSeed": True, "RandomSeed": seed},
        "TalentSkillLevels": dict(group.get("talentLevel", {})),
        "TalentSkillNodeLevels": dict(group.get("talentSkill", {})),
        "MasterSkillNodeLevels": dict(group.get("teamSkill", {})),
        "RoleMastery": group.get("roleMastery", {}),
        "TalentFullInfo": True,
        "IsTalentQuest": bool(is_talent),
        "ToMaxUnitAttr": False,
        "IsGuildBattle": True,
        "BattleTime": battle_time,
        "WaveGroupId": group.get("waveGroupId", 0),
        "SetToggles": [],
        "NeedOnceResult": False,
    }


def axis_of(save: dict) -> list[list[float]]:
    return [list(map(float, row)) for row in save["UBExecTime"]]


def seed_of(save: dict, default: int = DEFAULT_SEED) -> int:
    """取轴内随机种子；口径：--seed > 轴内 RandomSeed > DEFAULT_SEED。

    校准前必须核对：种子不对会让基线伤害与表格标注值偏差 >1%。
    """
    cands = [save]
    group = save.get("playerGroupData")
    if isinstance(group, dict):
        cands.append(group)
        if isinstance(group.get("timeLineData"), dict):
            cands.append(group["timeLineData"])
    if isinstance(save.get("timeLineData"), dict):
        cands.append(save["timeLineData"])
    for src in cands:
        for k in ("RandomSeed", "randomSeed"):
            v = src.get(k)
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                return int(v)
    return default


def set_axis(save: dict, axis: list[list[float]]) -> None:
    """两处都要写，漏一处导入后会回到旧轴。"""
    rows = [list(map(float, row)) for row in axis]
    save["UBExecTime"] = rows
    save["playerGroupData"]["UBExecTimeData"] = rows


def fmt(row: list[float]) -> str:
    return ", ".join(f"{v:.3f}" if abs(v - round(v)) > 1e-9 else str(int(round(v))) for v in row)


def prune(axis_requests: list[list[float]], ub_time: list, n: int = 5) -> list[list[float]]:
    """把轴改写为实际落地帧：裁掉永不落地的请求，并保证与落地一致。"""
    return [[float(x) for x in ub_time[c]] for c in range(min(n, len(ub_time)))]


# ------------------------------------------------------------------- 模拟调用
def request(frames, seed: int, ctx: dict, calc_stats: int = 3) -> dict:
    return {
        **ctx,
        "CalcStats": calc_stats,
        "IsSkipping": True,
        "Settings": {**ctx["Settings"], "UseFixedRandomSeed": True, "RandomSeed": int(seed)},
        "UBExecTimeList": [list(map(float, row)) for row in frames],
        "SemanUBExecTimeList": [],
        "SemanUBSequenceData": [],
        "UseSequenceUB": False,
        "IsSemanMode": False,
        "IsAutoMode": False,
        "IsSetMode": False,
        "NeedOnceResult": True,
    }


class Sim:
    """批量模拟。CalcStats=3 拿落地帧；=4 拿 BuffDebuffEvents（两档互斥）。"""

    def __init__(self, ctx: dict, endpoint: str | None = None, calc_stats: int = 3, batch: int = 64):
        self.ctx = ctx
        self.endpoint = endpoint or ENDPOINT
        self.calc_stats = calc_stats
        self.batch = batch
        self.http = httpx.Client(timeout=httpx.Timeout(300.0, connect=20.0))
        self.battles = 0

    def close(self) -> None:
        self.http.close()

    def raw(self, cands, seed: int = DEFAULT_SEED) -> list[dict]:
        out = []
        for i in range(0, len(cands), self.batch):
            chunk = cands[i:i + self.batch]
            body = [request(c, seed, self.ctx, self.calc_stats) for c in chunk]
            resp = self.http.post(self.endpoint, json=body)
            resp.raise_for_status()
            payload = resp.json()
            if len(payload) != len(chunk):
                raise RuntimeError(f"回包数量不符 {len(payload)} != {len(chunk)}")
            self.battles += len(chunk)
            for r in payload:
                if r.get("Success") is not True:
                    raise RuntimeError(f"战斗失败: {r.get('Message')}")
            out.extend(payload)
        return out

    def evaluate(self, cands, seed: int = DEFAULT_SEED) -> list[dict]:
        """返回 damage=蓝字期望，total=黑字实际，frames=结束帧，raw=原始回包。"""
        out = []
        for r in self.raw(cands, seed):
            st = r.get("Stats") or {}
            once = r.get("OnceResult") or {}
            dmg = once.get("exceptDamage") or st.get("TotalDamage") or 0
            out.append({
                "damage": int(round(float(dmg))),
                "total": int(round(float(st.get("TotalDamage") or 0))),
                "frames": r.get("BattleFrames"),
                "result": r.get("Result"),
                "raw": r,
            })
        return out


if __name__ == "__main__":
    import sys
    h, s = decode_save(sys.argv[1])
    print(h)
    for i, row in enumerate(axis_of(s)):
        print(i, len(row), fmt(row))
