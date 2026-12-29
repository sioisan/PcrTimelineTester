# MZQ 存档与模拟接口

MZQ / PcrTimelineTester 的 Excel 用 `savePage` 工作表保存可导入数据，模拟服务用 `POST /simulate` 出真值。这两件事是全流程唯一的 IO 面。

## 1. 存档读写

| 位置 | 内容 |
|---|---|
| `savePage!A1` | 固定提示语。**原样写回，不要改字** |
| `savePage!A2` | `base64( gzip( json ) )`；解析时先试 gunzip，失败则当作未压缩 |

标准流程：

1. 读 `savePage!A1` 标识与 `A2` 存档字符串。
2. `A2` 做 Base64 解码 → gzip 解压 → 按 UTF-8 JSON 解析。
3. 从源存档继承角色、Boss、属性、装备、EX、种子、操作模式。
4. 修改后按 UTF-8 JSON → gzip → Base64 写回 `A2`，保留有效工作簿结构。

`json` 里**两处都要改，缺一处导入后会回到旧轴**：

- `save["UBExecTime"]` = 每行一个角色的帧数组
- `save["playerGroupData"]["UBExecTimeData"]` = 同上

玩家占前 5 行；第 6 行若存在通常是 Boss 展示行，模拟器输出不返回对应数据，写回时留空即可。

布局可能随版本改变。导出后必须读回并由目标版本复跑。

## 2. UB 字段含义

| 字段 | 含义 | 用途 |
|---|---|---|
| `playerGroupData.UBExecTimeData` | 当前保存的 UB 输入 | 作为搜索输入，保留角色 lane 与帧序 |
| `UBExecTime` | 存档记录的上次结算 UB | 历史参考，不能代替本次复跑 |
| `Stats.UBTime` | 本次模拟实际释放的 UB | 核对顺序、次数、延后、漏发 |

同帧或接近帧的先后也要核对。输入帧与实际释放帧不符时，检查 TP、当前动作、排队与释放警告。

## 3. 模拟请求

候选请求沿用源存档的队伍与战斗环境，明确设置：

- `PlayerList` 与 `GuildEnemyList`（Boss）
- `BattleTime`
- `Settings.UseFixedRandomSeed = true` 与 `Settings.RandomSeed`
- `UBExecTimeList`，或对应 AUTO／SET 控制（`IsAutoMode` / `IsSetMode` / `SetToggles`）
- `NeedOnceResult = true`（要蓝字期望）
- `CalcStats`：见下表

### CalcStats 两档互斥

| 档位 | 拿得到 | 拿不到 | 用在 |
|---|---|---|---|
| `3` | `Stats.UBTime`（落地帧）、刀数、`PlayerDamageList`、`PlayerTpGained`、`TotalDamage` | `BuffDebuffEvents`、`TpChangeEvents`、`HitTraceEvents` 等事件流 | 搜索与评估（默认） |
| `4` | `BuffDebuffEvents` 等完整事件 | `UBTime` 为空 | 归因分析 |

要刀数又要事件，就**跑两次按帧号对齐**，不要指望一档全拿。

`CalcStats` 的取值与事件完整度随模拟器版本变化，不要把一个版本的数值照搬到另一个版本。

### 并发

通过 HTTP POST 调用，端口读本机配置或 `PCR_SIM_ENDPOINT`，不要把单次运行的端口写死。摸轴经验里出现过服务在过高并发时崩溃，必须控并发；失败后先检查服务再重跑基准。实测倍率见 `multi-instance.md`。

## 4. 脚本接口（`scripts/d5lib.py`）

| 函数 | 作用 | 注意 |
|---|---|---|
| `decode_save(path)` | 返回 `(header, save_dict)` | 先 gunzip，`OSError` 时按未压缩处理 |
| `encode_save(save)` | 返回 `A2` 字符串 | `gzip.compress(raw, 9, mtime=0)`，保证同内容同字节 |
| `write_save(src, save)` | 就地替换 `A2` | 只动 `savePage`，其它页由调用方负责 |
| `context(save, battle_time, seed)` | 组装请求上下文 | `UseFixedRandomSeed=True` 已固定；种子优先级见下 |
| `axis_of(save)` | 取 `UBExecTime` 前 N 行 | 第 6 行 Boss 行不参与 |
| `set_axis(save, axis)` | **两处同时写** | 漏一处导入回旧轴 |
| `seed_of(save)` | 取轴内 `RandomSeed`，取不到回退 `DEFAULT_SEED` | 校准前先核对，偏离会直接改变伤害 |
| `Sim(ctx, batch=64).evaluate(cands)` | 返回 `damage`(蓝字) / `total`(黑字) / `frames` / `result` / `raw` | 回包长度不符或 `Success!=true` 直接抛错 |

**种子优先级**：`--seed` 命令行参数 > 轴内 `RandomSeed` > `DEFAULT_SEED`。基线伤害与表格标注值偏差 >1% 时，第一嫌疑就是种子。

## 5. 工作顺序映射

| 目标 | 关键动作与工具 | 参数选择 | 结果 |
|---|---|---|---|
| 建立基准 | openpyxl 读存档，`/simulate` 复跑 | 保持原 Boss、阵容、配置、时长、固定种子 | 基准伤害、实际 UB、Boss UB、时长、警告 |
| 查找差距原因 | 看 `HitTrace`／TP／Buff-Debuff／Boss 防御／UB 事件 | 从首个差异点取窗口并向前追来源 | 可单变量验证的机制假设 |
| 优化轴 | `/simulate` 搜索逐帧或 SET/AUTO 候选 | 依次测技能命中节点、UB 时机、队友组合 | 候选实际与期望整刀伤害及释放记录 |
| 确认稳定性 | 固定同一组种子成对复跑 | 新旧轴相同种子集合与配置 | 提升范围、样本量、打满次数 |
| 导出交付 | 改源模板、回写存档页、重新读取复跑 | 保留目标工具版本可识别的工作簿结构 | 最终文件读回复跑一致 |

## 6. 事件日志与定位

按需检查：

- `Stats.SkillExecEvents`：动作与 UB 帧、技能 ID、角色
- `Stats.HitTraceEvents`：命中帧、目标、伤害、来源
- `Stats.TpChangeEvents`：TP 来源、目标、变化前后值、满 TP 状态
- `Stats.BuffDebuffEvents`：Buff／Debuff 时间与类型
- `Stats.BossDefEvents` / `BossMagicDefEvents`：Boss 双防变化

围绕首个偏差点取窗口，再往前追 TP、护盾、目标选择或上一轮技能。整刀总伤本身不足以证明任何机制原因。

## 7. 失败处理

- 服务连不上 → 查 MZQ 服务、端口、客户端版本。
- Excel 解析失败 → 查 `savePage`、`A2`、Base64/gzip、JSON 编码。
- 事件不全 → 确认 `CalcStats` 档位，按目标版本支持方式重跑。
- 请求失败 → **不要把零值记成真实伤害**；修好请求或服务后重跑基准。
- 回包数量不齐 → 立即抛错，不要继续搜索，否则后续比较全部无意义。
