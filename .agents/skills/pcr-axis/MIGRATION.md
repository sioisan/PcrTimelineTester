# 迁移说明：`pcr-axis-optimization` + `pcr-axis-optimizer` → `pcr-axis`

本文件记录合并来源、能力映射、重复项处理、冲突裁决与兼容性影响。日常使用只需读 `SKILL.md`。

现状补充：本文件第 2 节记录的是合并时旧技能内容映射，不表示其中每种算法都已实现于 PcrTimelineTester。当前程序各模式与搜索边界见 `references/pcr-timeline-tester.md`；程序搜索与 `scripts/optimize.py` 应分别按各自实现描述。

## 1. 合并概览

| | 原技能 A | 原技能 B | 新技能 |
|---|---|---|---|
| 目录 | `pcr-axis-optimization` | `pcr-axis-optimizer` | `pcr-axis` |
| 定位 | 从 Boss 起轴：读机制 → 组队 → 首刀 → 诊断 → SET/AUTO | 有轴提分：帧级搜索 → 收敛 → 导出 | 一条流水线 P0~P7，按现状路由 |
| 文件量 | 1 SKILL + 2 refs（约 13 KB） | 1 SKILL + 4 refs + 3 scripts（约 26 KB） | 1 SKILL + 6 refs + 3 scripts + 本文件 |
| 触发关系 | description 写"帧级提分请改用另一个" | description 写"组队断轴请改用另一个" | 单一入口，内部按状态路由（见 SKILL 第 1 节） |

合并原则：**保留 A 的"从零到能跑"链路，保留 B 的"从能跑到局部最优"算法与脚本，把两者之间原本靠对话交接的断点改成流程内的阶段跳转。**

## 2. 能力映射

### 原 A（`pcr-axis-optimization`）

| 原位置 | 内容 | 新位置 |
|---|---|---|
| SKILL「适用/不适用」 | 适用场景、交接边界、跨 Boss 只借鉴触发逻辑 | SKILL §1 路由表 + §8 已知限制 |
| SKILL「前置条件与输入」 | Boss/阵容/练度/录像轴/服务版本 | SKILL §2 输入表（合并了 B 的输入表） |
| SKILL 流程 1「确定起点」 | 四种起点、可核对指标 | SKILL **P0** |
| SKILL 流程 2「读机制」 | 阶段、双防、破甲窗、点名、受击回 TP | SKILL **P1** |
| SKILL 流程 3「组队首刀」 | 主输出→辅助、首刀减员倒查 | SKILL **P2** |
| SKILL 流程 4「固定基准」 | 固定条件、复跑记录 | SKILL **P3**（与 B 的 S0 合并且加深） |
| SKILL 流程 5「首个因果差异」 | 最早改变结果的事件、漏 UB 倒查 | SKILL **P4** |
| SKILL 流程 6「分段测试技能与 UB」 | 0 段到全段、单变量优先 | SKILL P4 判断点 + §6 坑 9/11/12 |
| SKILL 流程 7「局部放回全局」 | 群充、溢出、破甲覆盖、末发 UB | SKILL 开篇原则 4 + §7 验收「诊断路径」 |
| SKILL 流程 8「SET/AUTO 可操作」 | 三种组合、可见信号、验证标注 | SKILL **P6** |
| SKILL 流程 9「配对验证与导出」 | 同种子配对、多种子、读回复跑 | SKILL **P7** |
| SKILL「工具与参数」表 | 6 行工具 | 并入 SKILL §4 统一工具表（与 B 的 7 行去重合并） |
| SKILL「常见坑」6 条 | 少一发、整刀掉伤、多 UB 掉伤、多段全中、高星断轴、单种子 | SKILL §6 坑 3/11/12/9/13/10 |
| SKILL「验收清单」8 项 | | 拆入 SKILL §7「通用 / 组队·诊断」两组 |
| SKILL「已知限制」5 条 | | 并入 SKILL §8 |
| refs `mzq-workbook-and-simulator.md` | 存档、字段、请求、事件、失败处理 | refs **`mzq-io.md`**（与 B 的 `export-format` 存档段合并） |
| refs `causal-diagnosis-examples.md` | 充能链、破盾两案例 + 归因格式 | refs **`diagnosis-cases.md`**（新增第三案例：请求帧 vs 落地帧） |

### 原 B（`pcr-axis-optimizer`）

| 原位置 | 内容 | 新位置 |
|---|---|---|
| SKILL「适用/不适用」+ 交接边界 | 只对"能跑通的轴"做帧级精修 | SKILL §1 路径 **B**（不再是独立技能，而是阶段组合） |
| SKILL「前置条件与输入」6 行表 | 地址、基线轴、口径、目标、前缀、种子 | SKILL §2 输入表（A/B 两组字段去重合并） |
| 「开工第一步单跑校准，偏差 >1% 停下」 | | SKILL §2 末尾（升为全流程 gate） |
| S0 建基线（savePage 解码、`baseline.json`） | | SKILL **P3** |
| S1 找瓶颈（占比、TP 差、消融、截断差分） | | SKILL **P4** |
| S2 锁前缀 | | SKILL **P5-1** |
| S3 坐标下降（全区间逐帧扫描） | | SKILL **P5-2** |
| S4 插入/删除扫描 | | SKILL **P5-3** |
| S5 退火 + 盆地跳跃（含温度与阈值数值） | | SKILL **P5-4**（数值原样保留） |
| S6 收敛判定（两条同时满足） | | SKILL **P5-5** |
| S7 复验与导出 | | SKILL **P7**（与 A 流程 9 合并） |
| SKILL「分支提示」B1~B5 | 口径、CUT、夹死、到顶、备注 | SKILL §5 **B1~B6**（新增 B6 角色池假设） |
| SKILL「工具与参数」表 7 行 | /simulate、CalcStats、savePage、脚本、并发、export | SKILL §4 统一工具表（补 `--seed`） |
| SKILL「常见坑」10 条 | 黑字、超时请求、最优被覆盖、非整数帧、档位互斥、TP 饱和、±delta、不复验、旧备注、推平模板 | SKILL §6 坑 1/4/5/6/8/7/15/16/17 |
| SKILL「验收清单」10 项 | | 拆入 SKILL §7「通用 / 搜索 / 导出」 |
| SKILL「已知限制」5 条 | | 并入 SKILL §8 |
| refs `team-mechanics.md` | 示例队伍（普白/银莲/灰狐/蜘蛛/爱梅斯） | refs `team-mechanics.md`（原文保留，补"复用这份档案的方法"5 步） |
| refs `ceiling-analysis.md` | 三把尺子、排除法模板、样例 | refs `ceiling-analysis.md`（补写法约束） |
| refs `export-format.md` | savePage + 轴模板 + 改动说明 + 差异算法 + 备注复用 | savePage 段 → `mzq-io.md`；其余 → refs `export-format.md`（补交付自检） |
| refs `multi-instance.md` | 倍率、最小改动、检查项 | refs `multi-instance.md`（补日志/产物分名提醒） |
| `scripts/d5lib.py` `optimize.py` `export.py` | IO / 搜索 / 导出 | `scripts/` 原样继承，仅做下述种子改造 |

## 3. 重复项处理（去重）

| 重复内容 | 原出现次数 | 处理 |
|---|---|---|
| `savePage` 的 base64+gzip 编解码 | 3（A refs、B S0、B export-format） | 收敛为 `mzq-io.md` 第 1 节，其余处只引用 |
| `/simulate` 请求参数 | 2（A refs、B 工具表） | `mzq-io.md` 第 3 节给全量字段，SKILL §4 只留要点 |
| 失败处理清单 | 2 | 合并为 `mzq-io.md` 第 7 节 |
| "固定种子复跑"表述 | A 流程 4/9 + B S0/S7 + 两份验收清单 | 升为 SKILL §1 原则 2，验收处只列检查项 |
| 验收清单 | 2 套共 18 项（重叠 6 项） | 合并为 4 组 18 项，按阶段归属 |
| 已知限制 | 2 套共 10 条 | 合并去重为 8 条，统一标注适用范围 |
| "常见坑" | 6 + 10 = 16 条 | 合并同类后 17 条，按口径/搜索/机制/导出四组 |
| 标题「公主连结优化轴」 | 2 处重名 | 新标题带全流程语义 |

## 4. 冲突与裁决

| 编号 | 冲突 | 原状态 | 新裁决 |
|---|---|---|---|
| C1 | **触发互斥** | 两份 description 互相写"改用另一个"，模型需先判断该不该加载，容易来回推 | 单一描述覆盖全部触发词，进入后由 §1 路由表按"现状"分路径；不再跨技能交接 |
| C2 | **技能重名** | 两者 H1 都是"公主连结优化轴"，日常指代混乱 | 新 H1 = "公主连结公会战摸轴（统一流程）" |
| C3 | **伤害口径并列** | A 侧"记录实际伤害、期望伤害"并列，未定主次；B 侧"目标函数固定蓝字" | 统一：优化目标 = 蓝字 `exceptDamage`；黑字 `TotalDamage` 恒为参考列；报告两者都给 |
| C4 | **种子口径与代码不一致** | A 侧说"沿用轴内种子"，B 侧代码 `d5lib.DEFAULT_SEED = 666` 硬编码且 `context()`/`evaluate()` 默认取 666，轴内种子实际被忽略 | **已修代码**：新增 `d5lib.seed_of(save)`，`optimize.py`/`export.py` 增加 `--seed`，优先级 `--seed` > 轴内 `RandomSeed` > 666。⚠️ 若某轴轴内种子 ≠ 666，旧脚本跑出的数值与新脚本不同——这是修正，不是回归 |
| C5 | **统计档位描述不一** | A 侧只说"基础低开销 / 归因用完整级别"；B 侧明确 `CalcStats` 3/4 互斥 | 统一为：3 = 落地帧（搜索）、4 = 事件（归因），要两者跑两次按帧号对齐；并保留"档位随版本变化"的告警 |
| C6 | **前缀约束无归属** | `CUT` 只存在于 B，A 侧流程无此概念 | 归属 P5 帧级搜索，默认 0（不锁）；组队/诊断路径不涉及 |
| C7 | **并发建议不一** | A 侧"报告过服务崩溃，需控并发"（无数值）；B 侧有 159/174/206 次/s 实测 | 合并：默认 2~4 路，附实测倍率与内存占用，超 4 路明确"收益为负" |
| C8 | **"第 6 行"处理** | 两处说法一致但分散 | 统一写"按不参与处理，写回留空"，并在 §8 保留"是否被模拟器采纳未验证" |
| C9 | **末帧上界** | 脚本 `END = 5390.0` 写死，文档只说"按 BattleTime 调整" | 保留写死常量但提升为参数表显式提醒，避免 5400 帧场次搜索越界 |
| C10 | **何时问用户** | A 侧只有零散"询问/标注假设"，B 侧有 B1~B5 决策表 | 决策表统一为 §5，并新增 **B6** 覆盖 A 侧"角色池/练度未知"的场景，默认"按假设继续但逐条列出" |

## 5. 兼容性

### 触发词

原两技能 description 中的触发短语全部保留在新 description 内，旧说法仍能命中：
摸轴 / 优化轴 / 公会战 / 组队 / 首刀 / 断轴 / 掉伤 / 这条轴还能不能提升 / 改开 UB 时间 / 蓝字多少 / 伤害上限 / SET/AUTO 轴 / MZQ / PcrTimelineTester / 复现文字视频轴 / 上限在哪 / 前 N 刀锁死。

### 路径映射

| 旧路径 | 新路径 |
|---|---|
| `skills/pcr-axis-optimization/SKILL.md` | `skills/pcr-axis/SKILL.md` §1~§3 |
| `skills/pcr-axis-optimization/references/mzq-workbook-and-simulator.md` | `skills/pcr-axis/references/mzq-io.md` |
| `skills/pcr-axis-optimization/references/causal-diagnosis-examples.md` | `skills/pcr-axis/references/diagnosis-cases.md` |
| `skills/pcr-axis-optimizer/SKILL.md` | `skills/pcr-axis/SKILL.md` §2~§7 |
| `skills/pcr-axis-optimizer/references/team-mechanics.md` | `skills/pcr-axis/references/team-mechanics.md`（同名） |
| `skills/pcr-axis-optimizer/references/ceiling-analysis.md` | `skills/pcr-axis/references/ceiling-analysis.md`（同名） |
| `skills/pcr-axis-optimizer/references/export-format.md` | `skills/pcr-axis/references/export-format.md` + 存档段移至 `mzq-io.md` |
| `skills/pcr-axis-optimizer/references/multi-instance.md` | `skills/pcr-axis/references/multi-instance.md`（同名） |
| `skills/pcr-axis-optimizer/scripts/*.py` | `skills/pcr-axis/scripts/*.py` |

### 命令兼容

- 原命令 `python scripts/optimize.py --src ... --axis ... --out ... --cut ... --mode ...` **完全可用**，参数语义未变。
- 原命令 `python scripts/export.py --src ... --axis ... --out ... --names ...` **完全可用**。
- 新增可选参数 `--seed`。不传时行为 = 沿用轴内种子（旧文档口径）；旧脚本实际固定 666（见 C4），若两者不同则数值会有差异，以校准 gate（偏差 >1% 停下核对）判断哪边对。
- `d5lib` 原有函数签名未变，`Sim.evaluate(cands, seed=...)` 的 `seed` 仍是可选参数，旧调用不受影响。

### 回滚

原两个技能未删除，已整体归档到：

```
C:/Users/Kuro_Kawa/.workbuddy/skill-archive/2026-11-29-merge/
├── pcr-axis-optimization/
└── pcr-axis-optimizer/
```

回滚方式（把归档目录移回 `skills/`，并移走新技能即可）：

```bash
mv ~/.workbuddy/skill-archive/2026-11-29-merge/pcr-axis-* ~/.workbuddy/skills/
mv ~/.workbuddy/skills/pcr-axis ~/.workbuddy/skill-archive/2026-11-29-merge/
```

注意：三个技能同时存在会造成触发冲突，回滚时不要只做一半。

## 6. 未合并内容

- B 的 `scripts/best.json` 与 `scripts/optimize.log` 是某次真实跑批的**运行产物**（种子/队伍相关），不作为技能内容继承；需要样例时从归档目录取。
- A 的「一次指定收益目标的后续搜索被中止」这条历史记录，只保留为 §8 的措辞约束（不得声称已找到提分轴），不保留具体上下文。
