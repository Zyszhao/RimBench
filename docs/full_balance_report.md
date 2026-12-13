# RimWorld 1.7 全 86 Mod 实机数值评测与 Rukaya Race 深度平衡性报告

> **基准锚点**：原版破碎帝国（`Empire`）锁定为 `BT Elo = 1000` / `综合帝国指数 = 100`，辅助刻度为海盗（`Pirate` = `866.9`）与机械族（`Mechanoid` = `709.7`）。  
> **数据交付与交互产物**：[dashboard.html](file:///C:/Users/Zyszhao/AppData/LocalLow/Ludeon%20Studios/RimWorld%20by%20Ludeon%20Studios/RimBench/outbox/full86_final_report/report/dashboard.html) ｜ [diagnosis.md](file:///C:/Users/Zyszhao/AppData/LocalLow/Ludeon%20Studios/RimWorld%20by%20Ludeon%20Studios/RimBench/outbox/full86_final_report/report/diagnosis.md) ｜ [anomalies.json](file:///C:/Users/Zyszhao/AppData/LocalLow/Ludeon%20Studios/RimWorld%20by%20Ludeon%20Studios/RimBench/outbox/full86_final_report/report/anomalies.json) ｜ [解耦前端数据 data/](file:///C:/Users/Zyszhao/AppData/LocalLow/Ludeon%20Studios/RimWorld%20by%20Ludeon%20Studios/RimBench/outbox/full86_final_report/report/data/meta.json)

---

## 一、评测全景、方法论升级与可信度校验

### 1.1 全量实机测试规模
本报告合并了 Stage 0 ~ Stage 2 全部 6 批无人值守实机数据（零人工干预、静音隔离环境）：
- **活跃模组清单**：86 个启用 Mod（Core + 5 官方 DLC + 约 40 个内容/异族 Mod + 框架与汉化补丁）。
- **静态扫库**：`1,181` 把人类主武器（`774` 远程 + `407` 近战，其中 `289` 把带自定义 C# 组件/Verb 标记）+ `226` 把具象机械族/基地炮塔/无人机武器（[mech_turret_static.json](file:///C:/Users/Zyszhao/AppData/LocalLow/Ludeon%20Studios/RimWorld%20by%20Ludeon%20Studios/RimBench/outbox/full86_prescan/mech_turret_static.json)）。
- **实机打靶与 Killbox 玩家端**：去重合并 **`20,608`** 条（Stage 1A Normal 全武器 `18,909` 行 + Stage 1B Legendary Skill-20 深度 `2,171` 行，含 `472` 条 30/35 格固定阵地线测试与 `213,889` 行事件流）。*注：Stage 1A 原先暗房塌方 bug 已定位并回滚修复，当前全部 3,283 + 426 条暗房记录中 `0` 条塌方污染。*
- **同分斗蛐蛐与 KillboxEvP**：**`6,086`** 局（`5,666` 局 Arena 对抗 + `420` 局 KillboxEvP 破阵测试），产出 **`389,572`** 条单兵级 combat telemetry 记录（覆盖 `70` 个可战非玩家派系：`47` 主力全交叉 + `23` 副派系锚点对阵）。

### 1.2 评分体系纠偏（全面对齐 `反馈内容.md`）
根据你在 [反馈内容.md](file:///e:/SteamLibrary/steamapps/common/RimWorld/Mods/RimBench/参考资料/反馈内容.md) 中的工程建议，[rimbench_analyze.py](file:///C:/Users/Zyszhao/.gemini/config/skills/rimbench/scripts/rimbench_analyze.py) 已完成全部核心统计修正：
1. **废除斗蛐蛐 WN8 主评分，全面采用正则化 Bradley-Terry (BT) 静态 Elo（400 分制）+ 95% 置信区间**：锁定 `Empire = 1000`，为每个非锚点派系加入 `0.5` 局对阵 1000 分的虚拟平局先验（防止全胜/全败 Mod 发散至 $\pm\infty$），并通过观测 Fisher 信息矩阵逆给出精确 **95% 置信区间（±CI）**。
2. **三档点数池严格隔离**：`1500pt`（双地形 `2,698` 局）、`4000pt`（`1,484` 局）、`10000pt`（`1,484` 局）**完全分开拟合**，再按三档等权 `(Elo_1500 + Elo_4000 + Elo_10000) / 3` 计算 47 个主力派系的综合 BT Elo 与传播置信区间；23 个副派系则采用跨档 20 局合并拟合（标注为保守定级）。
3. **KillboxEvP 独立成榜**：420 局攻防战不混入野战 BT Elo，单独量化破阵率、守军战损、建筑拆毁与即死毒性。

### 1.3 先期保真度（FastStepper 1x vs 加速步进）与数据边缘情况诚实披露
| 校验项 | 结果与边界说明 |
| :--- | :--- |
| **FastStepper 保真**（[fidelity_check.json](file:///C:/Users/Zyszhao/AppData/LocalLow/Ludeon%20Studios/RimWorld%20by%20Ludeon%20Studios/RimBench/outbox/full86_prescan/fidelity_check.json)） | 周期步进无系统性漂移：`Gun_AssaultRifle` 3 个种子均为严格 `15 vs 15` 发（`0.00%` 射速漂移，3 种子总伤害 `82 vs 79` 仅差 `3.66%`）；`Arena:Pirate@1500` 为严格 `24 vs 24` 发（`0.00%` 射速漂移，伤害差 `7.25%`）。仅 `Rukaya_LaserRifle[ActiveMatter]` 因 900 tick 短窗内 2 次击倒重生边界产生 `28 vs 24` 发（`14.29%`）差异，触发系统 `DRIFT WARNING`；确认非 `Time.deltaTime` 加速失真。 |
| **沙盒刷兵零出兵异常（重要排雷）** | 统计 `arena_matches.csv` 出场人数后发现，有 3 个派系在沙盒同分刷兵时严重/完全刷不出单位：**`OA_RK_Faction`（202/202 局 0 出兵，100%）**、**`HYEmpire`（202/202 局 0 出兵，100%）**、**`CC_ChapchuCity`（191/202 局 0 出兵，94.6%）**。此外 `HawkiriaEmpire` 有 `29.2%`、`Moyo2_HavenFaction` 有 `19.8%` 对局触发 0 出兵。上述 3 个零出兵派系的低 Elo 仅反映刷兵接口受限（例如自定义 `PawnGroupMaker` 或世界前置条件限制），**不能代表其实际数值过弱**（例如 `[OA]Ratkin` 武器与炮塔数值其实相当强势）。 |

---

## 二、Rukaya Race 深度专题评测：超模还是过弱？

### 2.1 一句话定性结论
**`Rukaya Race` 既不是全面超模怪，也不是弱势 Mod，而是典型的「结构性两极分化」——即：**
1. **高阶武装派系 `Rukaya_BrokenStarCorps`（残星兵团）属于实锤的 T0 级超模袭击方（综合 BT Elo `1250.6 ± 70.9`，#15/47，胜率 `71.7%`）**；但这不是靠整体数值碾压，而是**由极少数严重低定价单位（75 点 `MilitiaSupport` 空爆火箭 + 400 点重机甲迫击炮/激光炮塔）带飞全队**；
2. **基础派系 `Rukaya_DrifterAlliance`（流浪者联盟）总体定位健康（综合 BT Elo `896.8 ± 60.8`，#28/47）**——强于海盗（`866.9`）和机械族（`709.7`），略弱于帝国（`1000.0`），但因袭击序列跨度极大（纯民兵 vs 带空爆/机甲序列），成为**全 47 个主力派系中爆冷率最高（`14.2%`）的“抽卡型派系”**；
3. **玩家端 32 把主武器呈现“常态工业步枪偏平庸 + 240 点 Spetsnaz 精锐性价比倒挂 + 个别活性物质（`PlasmaShotgun`）严重超模”的格局**。

---

### 2.2 双派系三档 BT Elo、胜率与 EvP 攻防表现

| 派系 | 1500pt Elo (±CI) | 4000pt Elo (±CI) | 10000pt Elo (±CI) | **综合 BT Elo ± 95%CI** | 总胜率 | 对帝国胜率 | 对海盗胜率 | 对机械族胜率 | EvP 破阵率 (指数) | 四象限 / 波动 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **`Rukaya_BrokenStarCorps`** | `1224.1 (±93)` | `1286.4 (±134)` | `1241.4 (±137)` | **`1250.6 ± 70.9`** (#15) | **71.7%** | **97.7%** (21.5/22) | **95.5%** (21/22) | **93.2%** (20.5/22) | 100% (`101.4`) | **人海·低定价怪** / 稳健 |
| **`Rukaya_DrifterAlliance`** | `863.1 (±83)` | `933.9 (±111)` | `893.3 (±119)` | **`896.8 ± 60.8`** (#28) | **42.9%** | **84.1%** (18.5/22) | **95.5%** (21/22) | **100.0%** (22/22) | 100% (`107.0`) | **偏弱群架** / **偏科(#1高波动)** |
| **`Empire` (原版基准)** | `1000.0` | `1000.0` | `1000.0` | **`1000.0`** (#23) | **50.3%** | — | — | — | 100% (`100.0`) | 基准锚点 / 稳健 |
| **`Pirate` (原版海盗)** | `947.9 (±77)` | `919.5 (±95)` | `733.4 (±105)` | **`866.9 ± 53.6`** (#30) | **40.6%** | — | — | — | 100% (`127.5`) | 偏弱群架 |
| **`Mechanoid` (原版机械族)** | `751.6 (±81)` | `773.6 (±100)` | `603.8 (±111)` | **`709.7 ± 56.6`** (#38) | **27.8%** | — | — | — | 100% (`97.0`) | 亏模贵族 |

> **关键发现 1（种族基础面板与夜战特征）**：`Alien_Rukaya` 拥有 **`MoveSpeed = 5.5`（+19.6%）**、基础体型/生命值略小（`0.90 / 0.90`）、全员夜猫子与飞行组件、以及 `CompProperties_RangeAttackDodge`，但无原生天生高护甲——因此单兵本体只比原版人类略灵活一点（模组种族分 `103.9` 仅比基准高 3.9%），**所有强度波澜均来自装备、`combatPower` 定价与特种弹药/机械体机制**。  
> **关键发现 2（全胜原版 vs 对外弱点）**：残星兵团在 1500/4000/10000 三档非常均衡（稳定在 `1224~1286`），**对原版帝国/海盗/机械族 66 场战绩高达 `63-3`（95.5%）**；但在 86 Mod 全交叉中却被 [Monolyn `RaphaelCult`](file:///C:/Users/Zyszhao/AppData/LocalLow/Ludeon%20Studios/RimWorld%20by%20Ludeon%20Studios/RimBench/outbox/full86_final_report/report/data/matchups.json)（`0-4`）、[Horan `ROH`](file:///C:/Users/Zyszhao/AppData/LocalLow/Ludeon%20Studios/RimWorld%20by%20Ludeon%20Studios/RimBench/outbox/full86_final_report/report/data/matchups.json)（`0-4`）、[Secretary Nexus `SEC`](file:///C:/Users/Zyszhao/AppData/LocalLow/Ludeon%20Studios/RimWorld%20by%20Ludeon%20Studios/RimBench/outbox/full86_final_report/report/data/matchups.json)（`0-4`）克制。

---

### 2.3 Rukaya 全兵种 `combatPower` 实战性价比拆解（揪出真正超模点与亏模点）
从 `389,572` 条实战单兵记录中提取 Rukaya 全部参战兵种（全 70 派系单兵百点价值中位数为 **`67.9`**，下面展示相对中位数的倍率 `ValRatio`）：

#### A. 残星兵团（`Rukaya_BrokenStarCorps`）核心兵种贡献表
| 兵种 (`PawnKindDef`) | 样本数 `n` | 当前 `CP` | 场均输出 | 场均承伤 | 存活率 | 百点价值 (倍率) | 反向建议 `CP` | 主要配枪 | 诊断 |
| :--- | ---: | ---: | ---: | ---: | ---: | :---: | ---: | :--- | :--- |
| **`Rukaya_MilitiaSupport`** | 145 | **75** | **1,101.6** | 33.2 | 65.5% | **1630.7 (`24.01x`)** | **695** | `Rukaya_AirburstRocket` | **全 mod 最离谱低定价火炮手**：75 点民兵成本打出 1100+ 均伤 |
| **`Rukaya_MechChassis_Mortar`** | 46 | **400** | **3,138.0** | 27.4 | **100%** | **823.4 (`12.13x`)** | **2,295** | `MechWeapon_Mortar` | 400 点超视距洗地机甲，几乎零战损 |
| **`Rukaya_MechChassis_Laser`** | 92 | **400** | 253.3 | 128.1 | 98.9% | **817.6 (`12.04x`)** | **2,285** | `MechWeapon_Laser` | 高频直瞄压制+近乎不死 |
| **`Rukaya_MechChassis_Rocket`** | 92 | **400** | **1,482.0** | 185.1 | 95.7% | **651.7 (`9.60x`)** | **1,950** | `MechWeapon_Rocket` | 400 点火箭车打出原版 3 倍百足虫输出 |
| **`Rukaya_RegularGrenadier`** | 628 | **110** | 231.4 | 33.0 | 65.8% | **262.5 (`3.87x`)** | **285** | `AssaultRifleGrenade` | 下挂榴弹在团战中效率极高 |
| `Rukaya_MechChassis_MineSweeper` | 54 | 400 | 350.7 | 88.1 | 96.3% | 242.0 (`3.56x`) | 975 | `MineSweeper` | 肉度+清场性价比偏高 |
| `Rukaya_MechChassis_MachineCannon` | 144 | 400 | 539.0 | 27.0 | 100% | 161.9 (`2.38x`) | 735 | `MachineCannon` | 同上 |
| `Rukaya_RegularRifleman` | 2,054 | 110 | 98.3 | 36.2 | 63.9% | 127.1 (`1.87x`) | 170 | `AssaultRifleGrenade` | 主力中坚，略强 |
| `Rukaya_MechShield` | 30 | 260 | 0.0 | **350.1** | 73.3% | 126.3 (`1.86x`) | 400 | 无武装 | **纯支援单位验证**：为全队提供显著 EHP |
| `Rukaya_Militia` | 4,527 | 60 | 31.6 | 27.5 | 71.2% | 105.5 (`1.55x`) | 80 | `Rukaya_AssaultRifle` | 略高于标准炮灰 |
| `Rukaya_SpetsnazAssault` | 138 | **240** | 74.3 | 30.2 | 67.4% | **47.3 (`0.70x`)** | **185** | `Rukaya_LaserRifle` | **精锐严重亏模**：贵过 3.2 个 MilitiaSupport，输出不到人家零头 |
| `Rukaya_SpetsnazAntiArmor` | 6 | **240** | 80.1 | 37.0 | 66.7% | **47.7 (`0.70x`)** | **185** | `Rukaya_ATGMLauncher` | 昂贵且收益一般 |
| `Rukaya_SpetsnazBlade` | 22 | **240** | 28.0 | 37.6 | 72.7% | **28.3 (`0.42x`)** | **130** | `Rukaya_PowerSword` | 纯送人头型高价近战 |
| `Rukaya_SpetsnazSupport` | 25 | **240** | 42.9 | 29.4 | 60.0% | **26.9 (`0.40x`)** | **125** | `AviationMachinegun` | 全族性价比最低单位 |

> **为什么 `MilitiaSupport` 才 `75` 点却能场均轰出 `1,101` 伤害（而在流浪者联盟中也高达 `337.6`，价值比 `7.65x`）？**  
> 查看源码 [Projectile_RukayaAirburstRocket.cs](file:///e:/SteamLibrary/steamapps/common/RimWorld/Mods/Rukaya%20Race%20Dev%20Branch/Source/RukayaRace/Projectiles/Projectile_RukayaAirburstRocket.cs#L112-L156) 可知：`SelectFragmentCells` 开启了 `preferPawnCells`，**空爆弹丸引爆后直接优先检索搜索半径内所有敌方 Pawn 的格位精准撒布破片**！在多对多团战中等于自导集束炸弹，而它在 `BrokenStarCorps` 的出场配置仅仅是 `CP = 75` 的“民兵支援手”。同时全系列 5 款 `Rukaya_MechChassis_*` 全部标价 `400 CP`（接近原版一个高阶人类狙击手/2个精锐步兵），却自带重装甲与高爆/激光炮塔，直接把机械化袭击波拉成“降维打击”。

---

### 2.4 Rukaya 全 32 把主武器 + 10 门机械/炮塔武器实机横向评测
*(指标说明：`N_Base` = Normal 白板对骑士装甲；`N_Dark` = Normal 极速夜战打蜈蚣；`L_Base` / `L_Dark` = 传奇+20射术对应工况；`L30m` / `L35m` = 传奇+20射术固定 30/35 格阵地线，射程不足计 `0`；`3s/5s` = 传奇前 3/5 秒启动伤害。)*

#### A. 同档原版基准对照（供对比参考）
| 原版武器 | 射程 | 成本≈银 | `N_Base` | `N_Dark` | `L_Base` (S20) | `L_Dark` (S20) | `L30m` | `L35m` |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `Gun_AssaultRifle`（突击步枪） | 30.9 | 310 | 1.35 | 11.10 | 6.00 | 15.60 | **2.40** | 0.00 |
| `Gun_ChargeRifle`（电荷步枪） | 25.9 | 850 | 0.40 | 17.20 | 13.80 | 28.60 | **0.00** | 0.00 |
| `Gun_Minigun`（速射机枪） | 30.9 | 800 | 2.75 | 32.90 | 6.85 | 68.00 | **2.90** | 0.00 |
| `Gun_SniperRifle`（狙击步枪） | 44.9 | 370 | 4.70 | 8.75 | 2.85 | 25.65 | **0.95** | **6.00** |
| `Gun_ChainShotgun`（链式霰弹枪） | 12.9 | 293 | 2.25 | 20.70 | 7.75 | 30.30 | 0.00 | 0.00 |
| `MeleeWeapon_MonoSword`（单分子剑） | 1.4 | — | 11.62 | 23.02 | 34.37 | 19.40 | 0.00 | 0.00 |

#### B. Rukaya 32 把主武器全量实测榜（重点覆盖双模式差异）
| 武器 [模式] | 中文名 | 射程 | 成本≈银 (阶) | `N_Base` | `N_Dark` | `L_Base` | `L_Dark` | `L30m` | `L35m` | 3s/5s | KB 友伤 | 评价 |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :--- |
| **`Rukaya_PlasmaShotgun`[Active]** | 等离子霰弹枪 | 17.9 | 1054 (T3) | **88.65** | **130.45** | **99.05** | **181.45** | 0.00 | 0.00 | 204/523 | 0.0 | **严重超模（电击减速地带机制）** |
| `Rukaya_PlasmaShotgun`[Normal] | 等离子霰弹枪 | 17.9 | 1054 (T3) | 5.10 | 36.05 | 22.45 | 68.15 | 0.00 | 0.00 | 55/158 | 0.0 | 常态强但射程受限于 17.9 格 |
| **`Rukaya_AviationMachinegun`[Active]** | 航空机枪 | 34.9 | 1687 (End) | 6.75 | **116.40** | 30.70 | **214.05** | 21.94 | 0.00 | 36/96 | 0.0 | **后期极速夜战大体型天花板之一** |
| `Rukaya_AviationMachinegun`[Normal] | 航空机枪 | 34.9 | 1687 (End) | 5.15 | 39.60 | 9.50 | 49.00 | 5.96 | 0.00 | 40/40 | 0.0 | 常态会卡壳，极度依赖活性模式 |
| **`Rukaya_PlasmaRailgun`[Active]** | 等离子狙击枪 | 44.9 | 1492 (End) | 11.30 | **123.20** | 25.85 | **181.75** | **38.63** | **19.41** | 37/136 | 33.0 | **真·全能终局神枪（全地形通吃）** |
| `Rukaya_PlasmaRailgun`[Normal] | 等离子狙击枪 | 44.9 | 1492 (End) | 3.35 | 38.15 | 9.25 | 48.95 | 3.00 | 7.81 | 0/0 | 0.0 | 常态偏重慢热 |
| **`Rukaya_LaserRifle`[Normal]** | 激光步枪 | 38.9 | 1168 (End) | 5.10 | 29.60 | 17.60 | 43.20 | **48.54** | **13.50** | 64/64 | 0.0 | **30 格阵地线大杀器** |
| `Rukaya_LaserRifle`[Active] | 激光步枪 | 38.9 | 1168 (End) | 4.08 | 56.15 | 24.28 | 69.64 | 15.99 | **19.49** | 147/177 | 0.0 | 前 3s 启动猛且能压 35 格 |
| **`Rukaya_Peacekeeper`** | 维和者 | 30.9 | 1413 (End) | 15.05 | 47.90 | **37.35** | 77.45 | 20.25 | 0.00 | 83/168 | 0.0 | 30 格以内的顶级强力突击武器 |
| **`Rukaya_Phantom`** | 魅影弓 | 36.9 | 1299 (End) | 4.25 | 31.85 | 11.40 | 41.30 | **28.38** | **26.71** | 30/85 | 0.0 | **35 格反速射最稳主力之一** |
| `Rukaya_Prototype` | 原型 | 34.9 | 1492 (End) | 8.00 | 40.65 | 14.60 | 73.95 | 18.89 | 0.00 | 25/55 | 0.0 | 强力终局枪，恰卡 34.9 射程不够 35 线 |
| `Rukaya_ATGMLauncher`[Active/Norm] | 肩扛导弹 | 33.9 | 1385 (End) | 20.85/9.37 | 25.8/11.3 | 24.35/21.6 | 27.5/15.9 | 18.98/6.16 | 0.00 | 0/0 | **253.0** | 严重友伤，野战高爆反甲、Killbox 禁区 |
| `Rukaya_AutoCannon`[Active/Norm] | 单兵机炮 | 37.9 | 1563 (End) | 5.95/7.10 | 15.4/38.3 | 13.38/9.05 | 29.9/53.0 | 6.49/13.11 | 10.4/5.8 | 61/61 | **265.0** | 活性高爆友伤大、直伤常态更稳 |
| `Rukaya_MarksmanRifle`[Active/Norm] | 精准射手步枪 | 40.9 | 511 (T3) | 6.60/2.65 | 27.2/13.1 | 14.13/5.60 | 42.5/25.4 | 13.30/0.65 | 4.20/0.70 | 49/49 | 0.0 | **Normal 常态 30 格仅 0.65，不开活性很刮** |
| `Rukaya_SmartRevolver`[Active/Norm] | 自瞄卡宾手枪 | 21.9 | 267 (T2) | 7.20/1.80 | 30.0/13.0 | **29.75**/8.5 | **51.6**/22.4 | 0.00 | 0.00 | 24/105 | 0.0 | **短手 T2 小怪兽**：活性后碾压电荷步枪，建议微调成本/强度 |
| `Rukaya_SubMachinegun`[Active/Norm] | 冲锋枪 | 21.9 | 329 (T2) | 6.00/2.10 | 28.2/16.9 | 18.40/8.50 | 48.15/23.1 | 0.00 | 0.00 | 81/99 | 0.0 | 合理强力近战盒副武器 |
| `Rukaya_Machinegun`[Active/Norm] | 轻机枪 | 28.9 | 498 (T3) | 3.35/2.35 | 26.6/25.6 | 9.60/6.40 | 51.1/59.9 | 0.00 | 0.00 | 10/38 | 0.0 | **28.9 射程略尴尬（差 1.1 格够 30 阵地线）** |
| `Rukaya_AssaultRifle` (全 4 改型) | 突击步枪系列 | 34.9 | 427~552 | 0.00~3.15 | 13.0~20.7 | 5.00~11.35 | 20.8~28.1 | 7.73~14.11 | 0.00 | 0~41 | 0.0 | 对标原版偏健康，略强于原版 AR |
| `Rukaya_GrenadeLauncher`[Active/N] | 榴弹发射器 | 35.0 | 413 (T2) | 10.50/1.38 | 2.25/5.35 | 10.14/2.35 | 2.25/7.22 | 12.72/1.25 | 10.71/2.55 | 0/45 | 119.0 | 活性模式破甲优秀，常态刮痧且炸墙 |
| `Rukaya_GrenadePistol`[Active/N] | 榴弹手枪 | 18.9 | 268 (T2) | **0.00**/5.22 | **0.00**/12.09 | **0.00**/7.75 | **0.00**/18.88 | 0.00 | 0.00 | 0/0 | 106.0 | **活性为 0 伤闪光 EMP 控场弹** |
| `Rukaya_RecoillessGun`[Active/N] | 无后坐力炮 | 31.9 | 573 (T3) | 1.82/0.00 | 12.4/5.0 | 3.37/0.00 | 19.8/12.9 | 12.30/0.00 | 0.00 | 0/0 | 38.0 | **573 银成本下单体太刮，对重甲疲软** |
| `Rukaya_Rifle` / `Pistol` / `Revolver` / `NailGun` | 制式基础枪 | 17~42 | 89~312 | 0.55~1.75 | 3.85~11.0 | 3.20~6.05 | 5.60~23.0 | 0~5.38 | 0~3.05 | 0~45 | 0.0 | **健康区间**（略弱于或持平原版同阶） |
| `Rukaya_AirburstRocket` | 三联空爆 | — | 不可制 | 2.50 | 6.30 | 2.60 | 10.12 | 2.65 | 0.00 | 0/0 | **144.0** | **打单靶仅 2.5，打 9 人 Swarm 飙到 86.6~192.7！** |
| **`Rukaya_PowerSword`**[Active/N] | 动力剑 | 1.4 | 1215 (End) | **30.25**/12.3 | 21.4/17.2 | **58.52**/32.3 | 34.5/29.1 | — | — | 215/228 | — | 传奇活性可达 `58.5`，超越原版单分子剑(`34.4`) 70% |
| **`Rukaya_SledgeHammer`**[Active/N] | 爆破锤 | 1.4 | 359 (T2) | 17.41/13.8 | 21.4/16.9 | **57.15/50.56** | 26.7/13.3 | — | — | 222/382 | — | **359 银造价出传奇 50+ DPS，T2 近战显超模** |
| `Rukaya_DivingKnife`[Active/N] | 潜水刀 | 1.4 | 171 (T2) | 15.58/6.02 | 16.5/9.6 | **39.35**/5.20 | 26.8/11.6 | — | — | 137/267 | — | 活性模式仅 171 银即超越单分子剑 |
| `Rukaya_StunBaton` / `Pickaxe` / `DuelSword` / `TrenchShowel` | 基础近战 | 1.4 | 137~246 | 4.2~10.1 | 6.9~19.0 | 6.6~26.8 | 11.2~35.2 | — | — | 27~181 | — | 十字镐略高，其余处于合理区间 |

#### C. Rukaya 10 门机械体/基地炮塔武器静态表现（Normal ×1.0）
- **基地固定炮塔（4 门，整体保守健康/略偏弱）**：`Rukaya_Gun_NavalArtillery`（55.9 格，Base `1.96` / DarkCent `15.17`，造价≈1905）、`Rukaya_Gun_RocketTurret`（33.9 格，Base `1.96` / DarkCent `15.48`）、`Rukaya_Gun_MachineCannonSentry`（34.9 格，Base `1.32` / DarkCent `12.46`）——对比原版/常见 Mod 基地炮塔属于**绝对不超模、甚至偏昂贵稳健**的防御工事。
- **机械体挂载炮塔（偏强重点）**：`Rukaya_MechWeapon_Laser`（27.9 格，Base **`38.01`** / DarkCent **`163.19`**）、`Rukaya_MechWeapon_MachineCannon`（34.9 格，Base `10.72` / DarkCent `127.47`）、`Rukaya_MechWeapon_Plasma`（45.9 格，Base `9.39` / DarkCent `47.28`）——配合 `400 CP` 低定价与防弹底盘，构成了机械体袭击过强的主因。

---

### 2.5 Rukaya Race 可执行调参建议（按优先级排序）
1. **【最高优先级】修复残星兵团的 `combatPower` 低价膨胀（让兵团回到 `1000~1080` 合理帝国线）**：
   - 将 `Rukaya_MilitiaSupport` 的 `combatPower` 从 `75` 上调至 **`180~240`**，并把 `Projectile_RukayaAirburstRocket` 的 `preferPawnCells` 锁敌范围/追踪权重降低（或限制残星兵团 Group1/2 中 `MilitiaSupport` 的 `<commonality>`/`weight` 权重，或增加 `maxPerGroup` 限额）；
   - 将 5 款 `Rukaya_MechChassis_*` 的 `combatPower` 从 `400` 分化上调（如 `Mortar` / `Laser` / `Rocket` 上调至 **`750~950`**，`MachineCannon` / `MineSweeper` 至 **`600~700`**），同步下调 Group 3 全机械化编制出现频率或提高 `minPoints` 门槛；
   - 将 `Rukaya_RegularGrenadier` 从 `110` 微调至 **`140~160`**。
2. **【平衡倒挂】重估 `240 CP` 的 `Spetsnaz` 特种兵**：
   - `Spetsnaz` 性价比目前仅中位数的 `0.40x~0.70x`（甚至打不过 `MilitiaSupport`）。建议把 `SpetsnazAssault` / `SpetsnazSupport` / `SpetsnazBlade` 的 `combatPower` 下调至 **`160~185`**，或为 `Spetsnaz` 补强原生护甲、武器品质锁定与自动切换活性模式逻辑。
3. **【武器微调】精准修剪 3 把超模点 & 2 把偏弱点**：
   - **必削**：`Rukaya_PlasmaShotgun[ActiveMatter]` 的 `RukayaShockZoneProjectileExtension` 感电地带跳伤频率或持续时间需砍半以上（使其稳定在 `25~35 DPS` 合理 T3 霰弹线，而不是当前 `88.65~525.31` 毁灭地带）；`Rukaya_SledgeHammer`（359 银）与 `Rukaya_DivingKnife[Active]`（171 银）下调单发基础威力或提高配方至 Spacer/Plasteel，解决“两三百银近战砍爆终局单分子剑”的倒挂；
   - **微修/定位明晰**：`Rukaya_SmartRevolver[Active]`（267 银、传奇 `29.75/51.6`）略调高造价或微降活性爆发；`Rukaya_RecoillessGun` 可适度增强单体穿甲或直击伤以匹配其 `573` 银 T3 定位；`Rukaya_Machinegun` 若定位野战阵地压制建议将射程从 `28.9` 微调至 `30.9` 越过 30 格生死线。

---

## 三、全 86 Mod / 70 派系原版帝国基准 BT Elo 榜单

### 3.1 模组综合帝国基准指数 Top 22（`Empire = 100`）
综合得分按 `50% Arena BT Elo 映射分 + 20% 独立 EvP 指数 + 20% 双工况实测武器分 + 10% 种族本体分`（已过滤虚拟假人与尸体 Def 污染）：

| # | 模组名称 | 代表主力派系 | Arena 分 | EvP 分 | 武器分 | 种族分 | **综合帝国分** | 代表 BT Elo | 梯队 |
|---:|---|---|---:|---:|---:|---:|---:|---:|---|
| 1 | Raven Race - Embers in Shadow | `Fusang_Hidden` | 2530.8 | 87.5 | 350.0 | 103.9 | **1363.3** | `2122.6` | **T0_严重超模** |
| 2 | SnowRabbit Race Beta | `SR_Faction` | 1223.9 | 76.2 | 313.8 | 108.2 | **700.8** | `1870.2` | **T0_严重超模** |
| 3 | Moosesian race | `MooseTribe` | 972.7 | 127.5 | 350.0 | 175.0 | **599.4** | `1790.4` | **T0_严重超模** |
| 4 | Epona Dynastic Rise | `EponicUnicornFaction` | 976.7 | 99.3 | 350.0 | 172.7 | **595.5** | `1791.8` | **T0_严重超模** |
| 5 | Haeyang Race | `HYCivil` *(注:`HYEmpire`零出兵)* | 976.7 | 105.5 | 229.3 | 143.6 | **569.7** | `1791.8` | **T0_严重超模** |
| 6 | tailin race1.2.3 | `Tailin_Faction` | 924.2 | 110.9 | 350.0 | 120.9 | **566.4** | `1772.6` | **T0_严重超模** |
| 7 | Mincho, The Mint Choco Slime | `Mincho_Faction` | 690.4 | 84.1 | 111.4 | 138.9 | **398.2** | `1671.3` | **T0_严重超模** |
| 8 | Astar Race Beta | `Astarer_Court` | 382.6 | 100.6 | 211.1 | 100.0 | **263.6** | `1466.2` | **T0_严重超模** |
| 9 | [ACS]Celestia Race | `Celes_BeaconFaction` | 391.0 | 116.9 | 166.6 | 107.3 | **262.9** | `1473.7` | **T0_严重超模** |
| 10 | 中式龙娘——冶龍 SMELTED LOONG | `NY_SmeltedLoongUnion` | 315.0 | 93.8 | 350.0 | 100.0 | **256.2** | `1398.6` | **T0_严重超模** |
| 11 | Secretary Nexus a clone race | `SEC_Faction_Local_Secretary_Nexus` | 288.7 | 127.5 | 350.0 | 129.1 | **252.7** | `1368.3` | **T0_严重超模** |
| 12 | Heyra the Horned (Revived) | `Heyra_TradFaction` | 396.4 | 98.5 | 122.1 | 103.3 | **252.6** | `1478.5` | **T0_严重超模** |
| **13** | **Rukaya Race** | **`Rukaya_BrokenStarCorps`** | **205.7** | **107.0** | **350.0** | **103.9** | **204.6** | **`1250.6`** | **T0_严重超模** |
| 14 | MoeLotl Race | `AxolotlWanderingDynasty` | 281.1 | 82.8 | 167.2 | 105.9 | **201.2** | `1359.1` | **T0_严重超模** |
| 15 | Lapin_Race | `LapinEmpire` | 270.6 | 106.8 | 84.2 | 101.6 | **183.7** | `1345.9` | **T0_严重超模** |
| 16 | Horan, The tiny tiger race | `ROH` | 225.4 | 112.1 | 134.2 | 139.8 | **175.9** | `1282.3` | **T0_严重超模** |
| 17 | Milira Race | `Milira_Faction` | 102.6 | 127.5 | 286.8 | 113.3 | **145.5** | `1008.9` | **T1_明显偏强** |
| 18 | Monolyn Race | `RaphaelCult` | 113.2 | 100.7 | 282.5 | 100.0 | **143.3** | `1043.2` | **T1_明显偏强** |
| 19 | Wolfein Race | `Wolfein_Faction_MegaCorp` | 83.8 | 106.9 | 350.0 | 100.3 | **143.3** | `938.6` | **T1_明显偏强** |
| 20 | Roren, The People of Roren | `Roren_RorensiaFactionReligion` | 81.0 | 115.3 | 329.0 | 136.8 | **143.0** | `926.8` | **T1_明显偏强** |
| **29** | **原版帝国 (Empire基准)** | **`Empire`** | **100.0** | **100.0** | **141.1** | **100.0** | **100.0** | **`1000.0`** | **T2_帝国基准带** |

### 3.2 全 47 主力派系三档独立 BT Elo 天梯（完整名单）
| # | 派系 | 模组 | 1500pt (±CI) | 4000pt (±CI) | 10000pt (±CI) | **综合 Elo ± 95%CI** | 胜率 | 平均CP | 四象限 / 波动 |
|---:|---|---|---:|---:|---:|---:|---:|---:|---|
| 1 | `Fusang_Hidden` | Raven Race | 1981.4 (±248) | 2482.5 (±806) | 1904.0 (±322) | **2122.6 ± 301.0** | 98.0% | 131.5 | 真·超模精英 / 稳健 |
| 2 | `SR_Faction` | SnowRabbit Race | 1507.4 (±141) | 2199.2 (±540) | 1904.0 (±322) | **1870.2 ± 214.7** | 90.6% | 71.4 | 人海·低定价怪 / 稳健 |
| 3 | `MooseTribe` | Moosesian race | 1897.2 (±218) | 1707.0 (±251) | 1767.0 (±264) | **1790.4 ± 141.5** | 94.1% | 139.1 | 真·超模精英 / 稳健 |
| 4 | `Tailin_Faction` | tailin race1.2.3 | 1770.1 (±184) | 1882.7 (±323) | 1664.9 (±233) | **1772.6 ± 146.2** | 92.8% | 202.1 | 真·超模精英 / 稳健 |
| 5 | `Mincho_Faction` | Mincho Slime | 1718.3 (±174) | 1785.2 (±279) | 1510.5 (±198) | **1671.3 ± 128.0** | 90.1% | 90.8 | 人海·低定价怪 / 稳健 |
| 6 | `Heyra_TradFaction` | Heyra the Horned | 1602.5 (±154) | 1425.0 (±184) | 1407.9 (±183) | **1478.5 ± 100.5** | 83.7% | 68.8 | 人海·低定价怪 / 稳健 |
| 7 | `Celes_BeaconFaction` | [ACS]Celestia Race | 1602.5 (±154) | 1466.0 (±191) | 1352.6 (±176) | **1473.7 ± 100.5** | 83.4% | 46.5 | 人海·低定价怪 / 稳健 |
| 8 | `Astarer_Court` | Astar Race Beta | 1465.1 (±136) | 1466.0 (±191) | 1467.5 (±191) | **1466.2 ± 100.8** | 81.9% | 98.9 | 人海·低定价怪 / 稳健 |
| 9 | `EponicKingdomFaction` | Epona Dynastic Rise | 1415.8 (±131) | 1445.2 (±187) | 1467.5 (±191) | **1442.8 ± 99.3** | 80.4% | 191.7 | 真·超模精英 / 稳健 |
| 10 | `NY_SmeltedLoongUnion` | 中式龙娘——冶龍 | 1343.7 (±124) | 1425.0 (±184) | 1427.2 (±185) | **1398.6 ± 96.3** | 77.7% | 130.3 | 真·超模精英 / 稳健 |
| 11 | `SEC_Faction_Local_Secretary_Nexus` | Secretary Nexus | 1232.5 (±115) | 1445.2 (±187) | 1427.2 (±185) | **1368.3 ± 95.8** | 74.5% | 91.5 | 人海·低定价怪 / 稳健 |
| 12 | `AxolotlWanderingDynasty` | MoeLotl Race | 1397.0 (±129) | 1445.2 (±187) | 1235.2 (±164) | **1359.1 ± 93.5** | 76.7% | 94.8 | 人海·低定价怪 / 稳健 |
| 13 | `LapinEmpire` | Lapin_Race | 1397.0 (±129) | 1405.4 (±181) | 1235.2 (±164) | **1345.9 ± 92.1** | 76.2% | 53.4 | 人海·低定价怪 / 稳健 |
| 14 | `ROH` | Horan, Tiny Tiger | 1387.8 (±128) | 1315.5 (±168) | 1143.5 (±157) | **1282.3 ± 87.9** | 73.3% | 120.1 | 人海·低定价怪 / 稳健 |
| **15** | **`Rukaya_BrokenStarCorps`** | **Rukaya Race** | **1224.1 (±93)** | **1286.4 (±134)** | **1241.4 (±137)** | **1250.6 ± 70.9** | **71.7%** | **94.3** | **人海·低定价怪 / 稳健** |
| 16 | `AR_Faction_NPC` | Aliaile Race | 1175.6 (±111) | 1124.4 (±147) | 1114.3 (±156) | **1138.1 ± 80.3** | 62.9% | 148.6 | 真·超模精英 / 稳健 |
| 17 | `RaphaelCult` | Monolyn Race | 1035.6 (±104) | 1050.3 (±141) | 1043.8 (±152) | **1043.2 ± 77.4** | 54.7% | 147.4 | 真·超模精英 / 稳健 |
| 18 | `Cinder_OutlanderCivil` | Cinders of Embergarden | 1053.7 (±105) | 799.5 (±143) | 1235.2 (±164) | **1029.5 ± 80.6** | 53.2% | 207.7 | 真·超模精英 / 稳健 |
| 19 | `Venarium_Wanderer` | Venarium Race | 1103.2 (±107) | 1050.3 (±141) | 923.9 (±148) | **1025.8 ± 77.1** | 55.2% | 66.1 | 人海·低定价怪 / 稳健 |
| 20 | `YuranNPC` | Yuran race | 1035.6 (±104) | 981.0 (±138) | 1057.6 (±152) | **1024.7 ± 77.0** | 53.5% | 114.8 | 人海·低定价怪 / 稳健 |
| 21 | `Milira_Faction` | Milira Race | 752.9 (±108) | 1038.5 (±141) | 1235.2 (±164) | **1008.9 ± 80.7** | 45.8% | 208.4 | 真·超模精英 / 稳健 |
| 22 | `Cinder_ESDSP` | Cinders of Embergarden | 641.3 (±118) | 880.3 (±139) | 1488.6 (±195) | **1003.4 ± 88.8** | 41.8% | 240.9 | 真·超模精英 / 稳健 |
| **23** | **`Empire`** | **原版帝国 (基准)** | **1000.0 (±0)** | **1000.0 (±0)** | **1000.0 (±0)** | **1000.0 ± 0.0** | **50.3%** | **102.1** | **人海·低定价怪 / 稳健** |
| 24 | `Wolfein_Faction_MegaCorp` | Wolfein Race | 953.9 (±103) | 925.0 (±138) | 936.9 (±149) | **938.6 ± 75.8** | 46.5% | 178.7 | 虚标精英·亏模贵族 |
| 25 | `BoriFaction` | Bori race | 936.7 (±103) | 925.0 (±138) | 859.9 (±148) | **907.2 ± 75.7** | 44.3% | 147.4 | 虚标精英·亏模贵族 |
| 26 | `MRF_Hyperborea` | Maru Race | 913.7 (±103) | 1124.4 (±147) | 666.7 (±155) | **901.6 ± 79.1** | 43.8% | 145.7 | 虚标精英·亏模贵族 |
| 27 | `Korossa_Dominion` | Korossa | 1196.5 (±112) | 787.5 (±144) | 706.7 (±153) | **896.9 ± 79.4** | 48.8% | 207.4 | 虚标精英·亏模贵族 |
| **28** | **`Rukaya_DrifterAlliance`** | **Rukaya Race** | **863.1 (±83)** | **933.9 (±111)** | **893.3 (±119)** | **896.8 ± 60.8** | **42.9%** | **104.7** | **纯杂鱼/偏弱群架 / 偏科** |
| 29 | `Rakinia` | NewRatkinPlus | 1059.8 (±105) | 891.5 (±138) | 693.5 (±154) | **881.6 ± 77.3** | 45.5% | 117.2 | 纯杂鱼 / 玻璃大炮 |
| 30 | `Pirate` | Core | 947.9 (±77) | 919.5 (±95) | 733.4 (±105) | **866.9 ± 53.6** | 40.6% | 114.0 | 纯杂鱼 / 稳健 |
| 31 | `Moyo2_HavenFaction` | Moyo2.0 | 867.7 (±104) | 913.9 (±138) | 771.2 (±150) | **850.9 ± 76.2** | 39.4% | 133.0 | 亏模贵族 *(20%零出兵)* |
| 32 | `Milira_AngelismChurch` | Milira Race | 838.5 (±104) | 846.3 (±140) | 859.9 (±148) | **848.2 ± 76.4** | 38.4% | 140.0 | 虚标精英·亏模贵族 |
| 33 | `NivarianSurvivorTeam` | Nivarian Race | 838.5 (±104) | 958.5 (±138) | 680.2 (±154) | **825.7 ± 77.3** | 37.4% | 120.0 | 纯杂鱼 / 稳健 |
| 34 | `Roren_RorensiaFaction` | Roren | 850.2 (±104) | 891.5 (±138) | 732.7 (±151) | **824.8 ± 76.7** | 37.4% | 285.2 | 虚标精英·亏模贵族 |
| 35 | `VV_ViviFederation` | Vivi Race | 908.0 (±103) | 775.2 (±145) | 653.0 (±157) | **778.7 ± 79.0** | 35.9% | 96.6 | 纯杂鱼 / 稳健 |
| 36 | `Rabbitish` | Rabbie Moonrabbit | 838.5 (±104) | 710.5 (±152) | 653.0 (±157) | **734.0 ± 80.7** | 31.7% | 152.6 | 虚标精英·亏模贵族 |
| 37 | `Bori_WC_Faction` | Bori race | 814.7 (±105) | 775.2 (±145) | 595.8 (±162) | **728.6 ± 80.6** | 30.9% | 499.7 | 虚标精英 / 玻璃大炮 |
| 38 | `Mechanoid` | Core | 751.6 (±81) | 773.6 (±100) | 603.8 (±111) | **709.7 ± 56.6** | 27.8% | 131.6 | 虚标精英·亏模贵族 |
| 39 | `AntyHive` | Anty the war ant | 678.6 (±114) | 696.6 (±154) | 745.6 (±151) | **706.9 ± 81.3** | 27.0% | 150.9 | 虚标精英·亏模贵族 |
| 40 | `Kiiro_Faction` | Kiiro Race | 746.5 (±109) | 652.6 (±161) | 666.7 (±155) | **688.6 ± 82.9** | 27.2% | 125.1 | 纯杂鱼 / 稳健 |
| 41 | `PAS_Faction_FukurouExpress` | Passer Race | 609.2 (±122) | 483.2 (±198) | 420.5 (±193) | **504.3 ± 100.7** | 16.6% | 93.9 | 纯杂鱼 / 稳健 |
| 42 | `Miho_Faction_Megacorp` | Miho celestial fox | 600.8 (±123) | 374.2 (±232) | 398.3 (±198) | **457.8 ± 109.5** | 15.1% | 263.2 | 虚标精英·亏模贵族 |
| 43 | `HawkiriaEmpire` | Hawkia Race Mod | 600.8 (±123) | 374.2 (±232) | 293.8 (±228) | **422.9 ± 115.9** | 14.1% | 287.3 | 亏模 *(29%零出兵)* |
| 44 | `Mugirl_GiantCorporation` | Mugirl Race | 902.3 (±103) | 127.5 (±324) | 55.6 (±319) | **361.8 ± 155.3** | 22.5% | 276.5 | 虚标精英·亏模贵族 |
| 45 | `CC_ChapchuCity` *(异常)* | ChapChu | 556.1 (±129) | 13.6 (±369) | -118.8 (±389) | **150.3 ± 183.8** | 8.7% | 46.2 | *94.6%沙盒零出兵* |
| 46 | `OA_RK_Faction` *(异常)* | [OA]Ratkin | 254.5 (±207) | -124.3 (±430) | -118.8 (±389) | **3.8 ± 205.2** | 3.0% | — | *100%沙盒零出兵* |
| 47 | `HYEmpire` *(异常)* | Haeyang Race | 254.5 (±207) | -124.3 (±430) | -189.9 (±422) | **-19.9 ± 212.2** | 2.7% | — | *100%沙盒零出兵* |

> **副派系跨档保守榜亮点（20 局合并拟合）**：`EponicUnicornFaction`（**20/20 全胜**，`1791.8 ± 691`）、`HYCivil`（**20/20 全胜**，`1791.8 ± 691`，证明海妍自身本体极其强大，`HYEmpire` 只是沙盒刷兵配置限制）、`SR_ClanFaction`（`1494.0 ± 327`）、`Heyra_RenoFaction`（`1426.3 ± 283`）、`SR_SophoditeFaction`（`1290.4 ± 223`）、`SEC_Faction_AlfausUnion`（`1224.5 ± 203`）；而 `Lapin_Turncoat` 仅 0/20（`130.0 ± 689`）。

### 3.3 独立 R4-B KillboxEvP 攻防破阵榜（Top 12 + 基准对照）
在 24 格弧形阵地 + 双机枪炮塔的 KillboxEvP 中，`1500/4000/10000` 多数现代 Mod 均能达成 100% 破阵，**真正拉开差距的是建筑拆毁力、守军瞬间即死毒性与破阵速度**：
| # | 袭击派系 | 局数 | 破阵率 | 守军战损 | 场均拆毁建筑 | 场均即死 | **EvP 帝国指数** |
|---:|---|---:|---:|---:|---:|---:|---:|
| 1 | `SEC_Faction_Local_Secretary_Nexus` | 6 | 100% | 100% | `7,611` | **15.00** | **127.5** |
| 2 | `SEC_Faction_AlfausUnion` | 6 | 100% | 100% | `5,459` | **9.00** | **127.5** |
| 3 | `Pirate`（海盗基准·工兵炸墙） | 6 | 100% | 100% | **`14,152`** | 5.17 | **127.5** |
| 4 | `Milira_AngelismChurch` | 6 | 100% | 100% | `9,376` | 1.50 | **127.5** |
| 5 | `Venarium_Wanderer` | 6 | 100% | 100% | `8,032` | 1.17 | **127.5** |
| 6 | `MooseTribe` | 6 | 100% | 100% | `8,013` | 3.83 | **127.5** |
| 15 | **`Rukaya_DrifterAlliance`** | 6 | 100% | 100% | `3,125` | 0.17 | **107.0** |
| 24 | **`Rukaya_BrokenStarCorps`** | 6 | 100% | 100% | `2,573` | 0.17 | **101.4** |
| 27 | **`Empire`（帝国基准）** | 6 | 100% | 93.3% | `2,921` | 0.17 | **100.0** |
| 30 | `Mechanoid`（机械族基准） | 6 | 96.7% | 96.7% | `2,079` | 0.67 | **97.0** |

---

## 四、深度设计诊断（落地 `反馈内容.md` 五大延伸分析）

1. **「袭击威胁度 vs 玩家上手体验」四象限（中位数 `CP = 130.3`）**：
   - **真·超模精英（10 派系，强袭击 + 高单兵强度）**：`Fusang_Hidden` (`2122.6`, 顶级单兵 250CP 皇室卫队场均 `569.3` 伤害、95% 存活)、`MooseTribe` (`1790.4`)、`Tailin_Faction` (`1772.6`, `380CP` 大剑卫士场均 **`2,633.6` 伤**) 、`EponicKingdomFaction`、`NY_SmeltedLoongUnion`、`AR_Faction_NPC`、`Milira_Faction`（注意 Milira 在 `1500pt` 仅 `752.9` 但 `10000pt` 暴涨至 `1235.2`，`Cinder_ESDSP` 同样从 `641.3` 暴涨至 `1488.6`——典型后期高点数机械/精英发力派系！）。
   - **人海·低定价怪（13 派系，高胜率靠堆人数/廉价单位）**：`SR_Faction` (`1870.2`, 平均 `71.4 CP`、`10000pt` 均值 `139.4` 人)、`Mincho_Faction`、`Heyra_TradFaction` (`68.8 CP` / `144.2` 人)、`Celes_BeaconFaction` (**`46.5 CP` / `198.6` 人**)、`LapinEmpire` (**`53.4 CP` / `188.7` 人**)、`Rukaya_BrokenStarCorps` (`94.3 CP`)。玩家自玩这些单位若受制于殖民地人口软上限，体验反而不及 AI 袭击压迫感强烈（Rukaya 例外在于其自身拥有极强力的高阶活性武器）。
   - **虚标精英·亏模贵族（14 派系）**：最极端是 `Bori_WC_Faction`（平均 **`499.7 CP`** 仅打出 `728.6 Elo`）、`Roren_RorensiaFaction`（`285.2 CP` / `824.8 Elo`）、`Miho_Faction_Megacorp`（`263.2 CP` / `457.8 Elo`）、`Mugirl_GiantCorporation`（`276.5 CP` / `361.8 Elo`）——这些高定价精英在同分袭击中被低定价人海打得很惨，但玩家单兵召来/开局自用时，其实面板远强于袭击得分所显示。

2. **「武器打桩 DPS × 实战 Elo」交叉诊断（拆穿“数值来源”）**：
   - **左上角机制/坦度/人海怪（武器平均白板 DPS 低于中位数 `4.15`，却打出 `>1080` Elo）**：
     - **`Celes_BeaconFaction`**（加权武器仅 `0.70 DPS`，Elo 高达 **`1473.7`**）：`CelesFeature.dll` 的 `Celes_Comp_MultiFunctionalShield` 为 `40 CP` 单位内置可同时挡近战与远程的全向护盾，肉度性价比超标；
     - **`LapinEmpire`**（加权武器 `0.60 DPS`，Elo **`1345.9`**）：`50 CP` 兵员以近 `189` 人海堆满 10000 点战场；
     - **`Astarer_Court`**（加权武器 `4.09 DPS`，Elo **`1466.2`**）：`Astarer_Court_Alchemist` 仅 `65 CP` 却借助法杖/技能均伤 **`749.4`**（`18.2x` 价值比）+ 女王 `1,521` 均伤；
     - **`ROH`（Horan）**（`3.25 DPS` / `1282.3 Elo`）与 **`AR_Faction_NPC`**（`1.84 DPS` / `1138.1 Elo`）。
   - **右下角玻璃大炮/高定价/友伤怪（武器 DPS ≥ P75 `5.74`，却打出 `<=950` Elo）**：
     - **`Bori_WC_Faction`**（加权武器高达 **`9.99 DPS`**，Elo 仅 `728.6`——`499.7 CP` 标价过高、人数过少被集火）；
     - **`Moyo2_HavenFaction`**（`6.81 DPS` / `850.9 Elo`，另叠加 `19.8%` 零出兵拉低）；
     - **`Rakinia`（Ratkin）**（`5.74 DPS` / `881.6 Elo`）。

3. **「抽卡 / 高波动」与「剪刀石头布」非传递性克制**：
   - **高波动 Top 5**：`Rukaya_DrifterAlliance`（`Upset=14.2%`, `LogLoss=0.538`）、`RaphaelCult`（`12.9%`）、`Moyo2_HavenFaction`（`11.9%`）、`Milira_Faction`（`11.9%`）、`Rukaya_BrokenStarCorps`（`11.5%`, `TicksCV=0.648`——抽到重机甲速胜 `720 ticks` vs 纯步兵慢打）。
   - **典型反克制案例**（实际胜率 vs BT 预测胜率）：
     - `RaphaelCult` 对阵 `Rukaya_BrokenStarCorps` **`4/4` 全胜（`100%` vs BT `24.9%`，残差 `+75.1%`**）；
     - `Kiiro_Faction` 对阵 `Rukaya_DrifterAlliance` **`4/4` 全胜（`100%` vs BT `27.2%`，残差 `+72.8%`**，Kiiro 高穿甲锁头远程克制中低甲集群）；
     - `Rukaya_DrifterAlliance` 对阵 `NY_SmeltedLoongUnion` **`3/4` 胜（`75%` vs BT `6.5%`，残差 `+68.5%`**）且对 `Milira_Faction` **`3/4` 胜（`75%` vs BT `44.1%`）**；
     - `AntyHive_B` 对阵原版 `Mechanoid` **`4/4` 全胜（`100%` vs BT `61.8%`，残差 `+38.2%`**）。

4. **10000pt 实体与弹幕负载代理（TPS 杀手排雷榜）**：
   *(注：本轮 `arena_matches.csv` 尚未采集 `wall_clock_sec`，此处以 10000pt 场均同场人数、总发弹量与滞留时长精确代理)*  
   - **实体人海 Top 5（10000pt 单边出场人数）**：`Celes_BeaconFaction`（**`198.6`** 人）、`LapinEmpire`（**`188.7`** 人）、`Heyra_TradFaction`（`144.2` 人）、`SR_Faction`（`139.4` 人）、`Venarium_Wanderer`（`136.7` 人，且单边场均狂泻 **`1,938.6`** 发弹丸，全场弹幕密度之最！）。

---

## 五、全武器双工况、30/35 格阵地线、炮塔与 C# 反编译异常审计

### 5.1 白板工况 vs 极速夜战打机械蜈蚣（Normal 实测 Top 12）
| # | 白板骑士装甲 Top 12 (Aim=1.0, Day) | 所属 Mod | 实测 DPS | 静态 | 造价≈银 | 极速夜战打蜈蚣 Top 12 (-99% Aim + Dark) | 实测 DPS | 3×3 集群(含流弹) |
|---:|---|---|---:|---:|---:|---|---:|---:|
| 1 | **`NY_LoongCannonFire`** | 冶龍 | **650.96** | 4.07 | 1920 | **`SEC_Weapon_PAW_Autocannon_Killa`** | **844.85** | 606.70 |
| 2 | **`Tailin_Gunpowder_Greatsword`** | Tailin | **174.89** | 17.08 | 3012 | **`Tailin_Semi_Automatic_Shotgun`** | **401.85** | 343.83 |
| 3 | **`Tailin_Lucerne_hammer`** | Tailin | **166.88** | 15.07 | 3000 | **`SEC_Weapon_Recoilless_Gun`** | **313.20** | 185.30 |
| 4 | **`NY_PlumBlossomSword`** | 冶龍 | **148.84** | 109.79 | 2498 | **`SEC_Weapon_Coil_Cannon`** | **287.35** | 268.76 |
| 5 | **`Raven_Weapon_GoheiMelee`** | Raven | **120.96** | 45.93 | 704 | **`Astarer_Light_Machine_Gun`** | **221.95** | 203.40 |
| 6 | **`Raven_Weapon_AyayaFan`** | Raven | **116.72** | 114.84 | 98 | **`WFF_Firefly`** | **210.15** | 198.90 |
| 7 | `Tailin_Electrostaff` | Tailin | **105.14** | 14.17 | 3894 | `WFF_Antrifle` | **209.45** | 180.65 |
| 8 | `Tailin_Concussion_Maker` | Tailin | **90.87** | 13.87 | 4512 | `SEC_Weapon_PAW_Autocannon` | **206.80** | 181.95 |
| 9 | **`Rukaya_PlasmaShotgun`[Active]** | **Rukaya** | **88.65** | 3.08 | 1054 | `NY_PlumBlossomSword` | **174.78** | 107.44 |
| 10 | `SEC_Weapon_PAW_Autocannon_Killa` | SEC | **85.50** | 60.36 | 1915 | `Tailin_Maschinenpistole` | **168.40** | 146.40 |
| 11 | `Raven_Weapon_ImperialGreatsword` | Raven | **83.56** | 42.50 | 3082 | `SEC_Weapon_Coil_AssaultCannon` | **158.30** | 154.30 |
| 12 | `SEC_Weapon_Thunder_Spear` | SEC | **83.40** | 6.73 | 614 | `Roren_SoL` | **157.71** | 287.13 |

### 5.2 传奇品质 + 20 射术 · 30 格 / 35 格固定阵地线 Top 10（`Aim=1.0` & `0 瞄准极限`）
| # | 武器 [模式] | 模组 | 成本≈银 | **传奇 30m (S20)** | **传奇 35m (S20)** | **0 瞄准 30m** | 前 3s 启动伤害 |
|---:|---|---|---:|---:|---:|---:|---:|
| 1 | `SEC_Weapon_Coil_AssaultRifle` | SEC | 1755 | **97.81** | 34.20 | 118.00 | 119.0 |
| 2 | `SEC_Weapon_Coil_AssaultCannon` | SEC | 1977 | **86.84** | 41.77 | 115.38 | 55.0 |
| 3 | `SEC_Weapon_Laser_LMG` | SEC | 779 | **80.00** | 32.16 | 121.62 | 48.0 |
| 4 | `Legacy_Sniper` | Monolyn | 60 | **74.12** | 10.00 | 23.66 | 105.0 |
| 5 | `SEC_Weapon_Laser_AssaultRifle` | SEC | 690 | **70.53** | **52.21** | 126.92 | 67.0 |
| 6 | `Milira_PlasmaPulseSniperRifle`[Alt] | Milira | 2378 | **65.62** | 0.00 *(差1格)* | 260.00 | 140.0 |
| 7 | `SEC_Weapon_PAW_Laser_HMG` | SEC | 2838 | **61.05** | **82.67** | 333.75 | 58.0 |
| 8 | `Tailin_Marksman_rifle` | Tailin | 4848 | **48.59** | 31.82 | 18.40 | 115.0 |
| 9 | **`Rukaya_LaserRifle`[Normal]** | **Rukaya** | 1168 | **48.54** | 13.50 | **960.00** | 72.0 |
| 10 | `Milira_PlasmaPulseSniperRifle`[Norm] | Milira | 2378 | **45.45** | 0.00 | 109.76 | 25.0 |

### 5.3 机械族与基地炮塔专项静态 Top 6（全 226 把中，Normal ×1.0）
1. **`Talin_Catapult_top`**（Tailin 投石车炮塔）：射程 `35.0`，白板骑士 **`576.43`** / 极速夜战 **`3,828.00`**，建筑成本竟仅约 **`464`** 银；
2. **`OA_RK_TurretGun_B`**（[OA]Ratkin EMP 火箭阵列）：射程 `50.9`，白板 **`128.56`** / 夜战 **`468.35`**（`2,767` 银）；
3. **`Horan_Cyclone_Turret`**（Horan 旋风炮塔）：射程 **`160.0`**，白板 **`95.63`** / 夜战 **`371.66`**（`4,310` 银）；
4. **`HYGun_RIM`**（海妍旋转导弹发射器）：射程 `44.9`，白板 **`60.96`** / 夜战 **`427.96`**（`3,380` 银）；
5. **`SEC_MW_Autocannon`**（SEC 双联速射机炮）：射程 **`90.0`**，白板 **`43.22`** / 夜战 **`567.06`**（成本仅 `324` 银）；
6. **`Rukaya_MechWeapon_Laser`**（Rukaya 机甲激光炮塔）：射程 `27.9`，白板 **`38.01`** / 夜战 **`163.19`**。

### 5.4 六大超模异常值 C# / XML 反编译实证
1. **`NY_LoongCannonFire`（`Live=650.96`, `124 hits/shot`）**：[BlackbirdWeapon.xml](file:///e:/SteamLibrary/steamapps/workshop/content/294100/3578170180/1.6/Defs/ThingDefs_Weapon/BlackbirdWeapon.xml#L611-L706) 与 `SmeltedLoong.Verb_DamageSelf` 显示：其弹丸引爆 `4.9` 格 `AP=1.0` `Flame` 爆炸并 `75%` 概率生成 `Filth_Fuel`，一发直接让骑士甲目标连续吃满燃烧 + 多部位跳伤 124 次直到烧死；但打 `200%` 火抗 Centipede 时不仅 `0` 伤害，还会把射手自己 `7 tick` 烧死。
2. **`SR_Faction` (`Comp_SR_Shield` in `SnowRabbit.dll`)**：护盾上限与每 tick 回充直接叠加持有者**全技能总等级**（`EnergyGainPerTick += totalSkillLevels * 0.005`），且 `PostPreApplyDamage` **无条件吸收包括近战与 EMP 在内的全部伤害类型**，不禁止远程武器射击，使 `60 CP` 民兵几乎打不穿。
3. **`Tailin` 近战技能自动劫持（`Patch_ForceMeleeSkill` in `CXCore.dll`）**：通过 `[HarmonyPatch(typeof(Pawn_MeleeVerbs), "ChooseMeleeVerb")]` 在满足条件时每 `6.67s` 强制让 AI 释放半径 `2.9` 格 `1.5x DPS Explosion + 0.8x DPS Cut` 技能 AoE，令 `Tailin_Gunpowder_Greatsword` 从 XML `17.08` 飙至实测 **`174.89 DPS`**，`Tailin_Superior_Melee_Guard` 团战均伤高达 `2,633.6`。
4. **`Fusang_Hidden`（`Raven_Weapon_GoheiMelee` & `Raven_Weapon_AyayaFan`）**：`GoheiMelee` 直接给出 `power=65 / cooldown=1.0` 无制作门槛钝器面板（`120.96 DPS`），`AyayaFan` 使用 `Verb_ShootDanmaku` 每次连射喷 9 发弹幕 × 5 连发（`116.72 DPS`）。
5. **`SEC_Weapon_PAW_Autocannon_Killa`（`SEC_Verb_Shoot_ChooseAmmo` in `SEC_Assemblies.dll`）**：`TryCastShot()` 在单发连射循环内额外按 `projectileProps.bulletCount` 循环生成多发弹丸，绕过原版 XML `burstShotCount` 纸面预估，极速夜战打蜈蚣实测 **`844.85 DPS`**。
6. **`Kiiro` 锁心脏 + 4 倍反炮塔（`SniperBullet` in `Kiiro.dll` + 实机佐证）**：`Kiiro_LongBow` 10 级射术要害率 `0%` → 15 级跳至 `50%`（触发即死），而高穿甲高精准机制使其成为实战克制 `Rukaya_DrifterAlliance`（4/4 胜）的关键。

---

## 六、对 `反馈内容.md` 的落地核对与后续迭代建议

| 建议项 | 本次执行状态 | 说明 / 下一步 |
| :--- | :---: | :--- |
| BT 静态 Elo + 0.5 局正则 + 95% CI | **已落地** | 全部输出至 [factions.json](file:///C:/Users/Zyszhao/AppData/LocalLow/Ludeon%20Studios/RimWorld%20by%20Ludeon%20Studios/RimBench/outbox/full86_final_report/report/data/factions.json) 与本报告 |
| 三档池严格隔离 + KillboxEvP 隔离 + 副派系保守定级 | **已落地** | `1500 / 4000 / 10000` 独立 MLE 求解 |
| 四象限 / 高波动 / 武器×Elo / 剪刀石头布 / 负载代理 | **已落地** | 全量复用 6,086 局 + 38.9 万条明细免费产出 |
| 解耦 JSON 导出 (`data/*.json` + `schemaVersion: v1`) | **已落地** | 可直接托管至 GitHub Pages 静态看板仓库 |
| 日志补齐 `wall_clock_sec`、`mod_version`、与 `PawnGroupMaker` 标签 | **待下一版 C# 小更新** | 仅影响未来增量复测（在 `ArenaTrial.cs` 增加 `Stopwatch` 字段与版本后缀即可） |
| 沙盒零出兵派系兼容修复（`OA_RK_Faction`/`HYEmpire`/`CC_ChapchuCity`） | **建议排查** | 在 `BenchSandbox` / `ArenaTrial` 检查这些派系的 `PawnGroupMakerParms`（如派系地图敌意/人口池要求）以补测这 3 家 |
