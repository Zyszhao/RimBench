# RimBench 独立工作区交接文档（Handoff Guide）

> **工作区路径**：`e:\SteamLibrary\steamapps\common\RimWorld\Mods\RimBench`  
> **目标平台**：RimWorld 1.7（`.NET 10 / CoreCLR`），仅依赖官方 `Harmony`（Workshop `2009463077`）。  
> **配套全局 Skill**：`C:\Users\Zyszhao\.gemini\config\skills\rimbench\SKILL.md`（跨工作区自动发现，开新工作区无需重新配置）。

---

## 一、项目定位与已落地的全部模块

`RimBench` 是一套完全独立于业务 Mod（如 `Rukaya Race Dev Branch`）的**自动化战斗评测 Mod + 离线分析制图套件 + Agent 配套 Skill**，解决三大核心诉求：
1. **玩家使用平衡性 + 四档实战工况**：同时评测 **① 白板（Aim=1.0） ② 枪手专家（-50% 瞄准） ③ 极速构筑（-99% 瞄准） ④ 极速夜战打机械蜈蚣（-99% + 暗黑战斗 +0.25 加法命中 + 2.0x 体型 + 72% 锐甲 / 200% 火抗 + 集群流弹）**，彻底杜绝“白板看着平衡、进玩家后期构筑崩盘”。
2. **多场景实机打靶（含 Killbox 双端）**：
   - `R1_Standard`（多距离 × 多护甲单靶 + 15 级成长技能检查）；
   - `R2_Swarm`（3×3 集群靶，含 3×3 机械蜈蚣流弹实测）& `R2_LinePierce`（1×5 穿透纵队靶）；
   - `R3_ChargeTrack`（35 格冲锋赛道，量化射程/停滞力/减速/0 预热）；
   - `R4A_KillboxArc`（24 格标准弧形沙袋枪线 + 1 格入口通道，5 守军）& `R4A_KillboxChoke`（14 格 3v1 近战堵门盒），含**友军误伤率与掩体自毁伤**监控；
   - `R4B_KillboxEvP`（敌方 1500 / 5500 / 10000 点袭击队强攻标准玩家 Killbox 防线）。
3. **1500 / 5500 / 10000 三档同分斗蛐蛐 + WN8 + 反向异常解算器**：
   - 对原版基准派系（`Pirate` / `Empire` / `Mechanoid`）默认 **10 局/组**，对其他模组派系默认 **5 局/组**；
   - 测试前先跑 **`ModMechanicsScanner`** 扫清各模组特殊 `Comp` / `Ability` / `Verb` / `Projectile` / `DamageWorker` 并导出 `mod_mechanics_manifest.json`；
   - 正式测试前先跑 **`FidelityChecker`（1x 正常帧步进 vs FastStepper 加速步进同种子双跑对照）**，验证加速步进是否引入数据偏差（支持自动降级 1x）。

---

## 二、目录结构与核心文件索引

```text
e:\SteamLibrary\steamapps\common\RimWorld\Mods\RimBench\
├── About\About.xml                                  # Mod 元数据 (packageId: zyszhao.rimbench)
├── LoadFolders.xml                                  # v1.7 加载配置
├── 1.7\
│   ├── Assemblies\RimBench.dll                      # Release 编译产物 (net10.0)
│   └── Defs\HediffDefs\RimBench_Profiles.xml        # 四档工况 HediffDef（白板/枪专/极速/极速夜战）
├── Source\RimBench\
│   ├── RimBench.csproj                              # .NET 10 SDK 项目（零第三方依赖）
│   ├── Core\
│   │   ├── RimBenchPaths.cs                         # 文件队列 IPC（inbox/outbox/status.json）
│   │   ├── BenchJobSpec.cs                          # 任务单 JSON Schema 与默认参数
│   │   ├── ModMechanicsScanner.cs                   # 测试前全模组 Comp/Ability/Verb/Race 扫描
│   │   ├── BenchSandbox.cs                          # 96×96 隔离沙盒、暗室夜战、Killbox A/B、对称竞技场
│   │   ├── BenchPawnFactory.cs                      # 零噪音标准射手、四档工况施加、各阶护甲/蜈蚣靶
│   │   ├── FidelityChecker.cs                       # 1x vs FastStepper 加速偏差对比与报告
│   │   ├── BenchController.cs                       # 主状态机调度器 + FastStepper 帧预算步进
│   │   └── BenchGameComponent.cs                    # CLI (-rimbench-job) 与 inbox 热轮询入口
│   ├── Telemetry\
│   │   ├── BenchTelemetry.cs                        # 全链路伤害/要害/派生/友伤/实测周期/即死遥测
│   │   └── BenchHarmonyPatches.cs                   # TakeDamage/TryCastShot/Kill/HostileTo/Storyteller 补丁
│   ├── Adapters\
│   │   └── WeaponModeAdapter.cs                     # 反射式多模式武器适配器（Rukaya活性/Ancot切换等）
│   ├── Scenarios\
│   │   ├── IBenchTrial.cs                           # 统一试验状态机接口
│   │   ├── RangeTrial.cs                            # R1/R2/R3 实机打靶与流弹/穿透/冲锋赛道
│   │   ├── KillboxPlayerTrial.cs                    # R4A 双模板 Killbox 玩家端防线测试
│   │   └── ArenaTrial.cs                            # 1500/5500/10000 斗蛐蛐 + R4B KillboxEvP + 单兵种统计
│   └── UI\
│       └── RimBenchDebugActions.cs                  # 游戏内 DevMode 一键触发入口
└── HANDOFF.md                                       # 本文档
```

**配套全局 Skill 与 Python 工具链**：
- `C:\Users\Zyszhao\.gemini\config\skills\rimbench\SKILL.md`
- `C:\Users\Zyszhao\.gemini\config\skills\rimbench\scripts\rimbench_static.py`（Stage 1 四档 + Normal/Legendary 双品质 + 30/35格固定交火线 + 近战 + 造价审计静态快筛，支持 `--mech-turret-out` 单独导出机械族/炮塔/无人机武器 `mech_turret_static.json`）
- `C:\Users\Zyszhao\.gemini\config\skills\rimbench\scripts\rimbench_lock.py`（模组更新时间锁定与漂移校验：`lock` / `verify` / `diff` / `freeze-acf` / `unfreeze-acf`，生成 `BenchData\mod_lock.json` 记录工坊 `timeupdated` 与内容 SHA-256）
- `C:\Users\Zyszhao\.gemini\config\skills\rimbench\scripts\rimbench_cli.py`（无人值守 `-quicktest` 自动拉起 / 热投递 / `--spec-file` / `--preset prescan-only|arena-10k-rr` / `--raid-strategy` / `--raid-group` / `--include-evp` / `--terrains` / `--modded-plus-baselines` / `--auto-lock` / `--allow-drift` / `--no-events` / `--resume` CLI）
- `C:\Users\Zyszhao\.gemini\config\skills\rimbench\scripts\rimbench_analyze.py`（支持多 `--outboxes` 合并、三档点数池严格隔离的正则化 Bradley-Terry Elo（`Empire=1000` ± 95% 置信区间）、独立 KillboxEvP 榜、模组锁定时间徽章展示、四象限/抽卡波动/武器×Elo/剪刀石头布克制延伸分析、独立 `report/data/*.json` 静态导出与看板图表生成）

### 新增核心实机能力（86 Mod 全量升级）
- `BenchSandbox` 增量地板/屋顶/暗室边界墙缓存（消除 10,000+ 场打靶重复刷新地图开销）；无人值守模式下启动时默认一次性**整图压平为 Concrete（`FlattenEntireMap=true`）**并清理全图实体、迷雾、积雪、屋顶、气体与残留 `Lord`；每场结束时**销毁并永久丢弃（`RemoveAndDiscardPawnViaGC`）**所有参战 Pawn 及生成期泄漏的亲属世界 Pawn（保留初始基线世界 Pawn 与派系领袖），并全图清扫残留物与清空 `BattleLog`/`PlayLog`；
- `BenchHarmonyPatches` 补齐 `Verb_ShootBeam.TryCastShot` 射速统计，并在评测期间抑制 `BattleLog.Add` / `PlayLog.Add` / `TaleManager.Add` / `IncidentWorker.TryExecute`（拦截绕过 `Storyteller` 的模组事件，含渡鸦 `Raven_Incident_AerialFireRelief`）以及无人值守模式下的 `WildAnimalSpawnerTick` / `WildPlantSpawnerTick` / `GameConditionManager.RegisterCondition` / `FireWatcherTick` / `WeatherDeciderTick` / `FleckManager.CreateFleck`（伪无头粒子抑制）；`BenchTelemetry` 新增前 3s / 5s 启动窗口与首轮爆发伤害遥测；
- `BenchController` + `rimbench_cli.py` 新增周期性运行期健康诊断日志（`mapThings`/`mapPawns`/`mapLords`/`worldAlive`/`worldDead`/`battles`/`managedMB`）、每 50 场非阻塞 GC、伪无头角落锁镜头（`SuppressVisualEffects` / `--keep-vfx` / `--window-size WxH`）、**文化影响排除开关（`IgnoreIdeologyEffects=true` 默认开启，`--keep-ideo` 可关闭，拦截 `PawnGenerator.GeneratePawn` / `Pawn_IdeoTracker.SetIdeo` / `PawnWeaponGenerator.GetWeaponCommonalityFromIdeo` / `Ideo.GetDispositionForWeapon` 消除随机文化 `Noble` 100× 刷枪偏差）**，以及 **`MaxTrialsPerSession` / `--session-trials <N>`** 分批自动重启续跑与 **`--no-flatten-map`** 开关（`paused_for_restart` 状态联动 CSV 续跑）；
- `RangeTrial` 支持 `R1_Fixed30` / `R1_Fixed35` 射程不足零开销秒记 0；
- `ModMechanicsScanner` 新增全量 `CombatFactions`、`PawnKinds` 权重及逐组 **`CombatGroups`（`GroupIndex` / `Commonality` / `MinPoints` / `MaxTotalPoints` / `DisallowedStrategies` / `Options`）** 袭击序列清单导出；
- `BenchTelemetry` + `BenchHarmonyPatches` 补齐 `GenHostility.HostileTo(Thing, Faction)` 与 `FactionUtility.HostileTo(Faction, Faction)` 作用域敌对补丁，并配合 `ArenaTrial` 的 spawn 前注册与 `AttackTargetsCache` 刷新/回清，彻底修复**中立 vs 中立不索敌发呆**与**镜像战**问题（且不篡改全局外交或触发同阵营友伤判定）；
- `BenchController` + `ArenaTrial` 支持 `ResumeFromExistingCsv` 断点续跑、`AllPairs / Anchor` 斗蛐蛐调度、暗室批分组与单 tick 异常隔离；支持显式 `RaidStrategyDef`（`FactionRaidStrategies` / `FactionDef@RaidStrategyDef`）以及**指定 `Combat` `PawnGroupMaker` 袭击序列（`FactionPawnGroups` / `--raid-group Faction=Selector` / 内联 `FactionDef#Selector`，支持 0 基序号如 `#2` 或 `index:2`，以及 `+` 组合兵种名如 `#Kiiro_SCS`、`#A+B`；可与 `@RaidStrategyDef` 任意顺序组合）**；
- `ArenaTrial` 默认采用 **3 格交错散兵阵型（`SquadSpawnSpacing=3`）** 及 **OpenField 56 格 / MidCover 36 格** 初始间距，避免 1×1 贴身方块导致 AOE 武器收益虚高。

**运行期数据目录**：
- `e:\SteamLibrary\steamapps\common\RimWorld\Mods\RimBench\BenchData\`（`<ModRoot>\BenchData\`；历史旧版测试记录仍可在 `%USERPROFILE%\AppData\LocalLow\Ludeon Studios\RimWorld by Ludeon Studios\RimBench\` 读取合并）

---

## 三、开新工作区后的快速上手命令

### 1. 编译 Mod（每次改完 C# 后）
```powershell
dotnet build "e:\SteamLibrary\steamapps\common\RimWorld\Mods\RimBench\Source\RimBench\RimBench.csproj" -c Release
```
（当前已通过 `dotnet build -c Release`，**0 警告 0 错误**。）

### 2. 第一步：先跑 5 秒离线四档静态快筛（白板 vs 极速夜战蜈蚣双榜）
```powershell
py "C:\Users\Zyszhao\.gemini\config\skills\rimbench\scripts\rimbench_static.py"
```

### 3. 第二步：先期必跑——加速步进（FastStepper）保真度实机验证
```powershell
py "C:\Users\Zyszhao\.gemini\config\skills\rimbench\scripts\rimbench_cli.py" --preset fidelity --enable-mod
```
- 会自动启用 `zyszhao.rimbench`（自动备份原 `ModsConfig.xml`）、以静音模式拉起 `RimWorld.exe -quicktest -rimbench-job=... -rimbench-mute`（不修改玩家 `Prefs.xml` 音量配置；如需保留声音可加 `--no-mute`）、在逐 tick 确定性 RNG 隔离下对照跑 1x 与 FastStepper、写出 `fidelity_check.json` 后自动退出并生成报告。

### 4. **10,000 分全量 Mod 派系 + 原版三基准单地形单循环（推荐常规赛制）**
```powershell
# 1) 远端更新模组后先锁定更新时间并冻结 Steam ACF（防止中途自动更新）
py "scripts\rimbench_lock.py" lock --tag "remote_20261215" --freeze-acf

# 2) 运行 10,000 分单地形 (MidCover) 单循环（全量第三方 Mod 派系 + Pirate/Empire/Mechanoid；KillboxEvP 默认关闭）
py "scripts\rimbench_cli.py" --preset arena-10k-rr --enable-mod
```
- **其他常规预设**：
```powershell
# 冒烟测试（验证预检 + 加速保真 + 7把典型武器四档打靶/Killbox + 1500点斗蛐蛐 + 图表与反向解算）
py "C:\Users\Zyszhao\.gemini\config\skills\rimbench\scripts\rimbench_cli.py" --preset smoke --enable-mod

# 全量正式跑测（全部启用模组全武器 + 1500/5500/10000 斗蛐蛐；KillboxEvP 默认关闭，如需加跑请附带 --include-evp）
py "C:\Users\Zyszhao\.gemini\config\skills\rimbench\scripts\rimbench_cli.py" --preset full --enable-mod
```

> **长测启动规范（强制约定）**：以后凡是长耗时跑测（三档或千局级），一律**生成并拉起独立批处理脚本（如根目录 `run_tri_tier.cmd`）在独立窗口/后台运行**，同时自动拉起 `watch_progress.bat`；**不要让 Agent 在对话中持续轮询监听**。`rimbench_cli.py` 启动 `RimWorldWin64.exe` 时已默认注入 `SteamAppId=294100`、`SteamGameId=294100` 与 `cwd=RIMWORLD_DIR`，避免 Steamworks 重启劫持破坏 `--session-trials` 续跑。

### 5. 远期规划：月度特定周自动更新、整理与跑测
- **月度维护窗口计划**：每月的特定周数在远端测试机统一执行一次自动化流水线：
  1. 解除 ACF 冻结（`rimbench_lock.py unfreeze-acf`）并由远端更新模组；
  2. 运行 `py scripts\rimbench_lock.py diff --json` 自动比对并整理当月实际更新的模组清单（区分局部派系/武器更新与全局战斗框架更新）；
  3. 重新执行 `py scripts\rimbench_lock.py lock --tag "monthly_YYYYMM_wN" --freeze-acf` 锁定新版更新时间与指纹；
  4. 自动拉起对应跑测（如 `--preset arena-10k-rr` 或按 `diff` 清单增量补测）并刷新 `docs/` 看板发布。

---

## 四、后续在新工作区建议继续打磨的方向（Backlog）

1. **首轮实机 Fidelity + Smoke 实测已完成（`smoke_live_v2`，0 红字报错）**：
   - 已实机验证静音启动（`-rimbench-mute`）、纯种人类靶人隔离（`RimBench_StandardHuman` 防 HAR 异族替换）、`PawnFlyer` 空中单位存活判定与安全清理、Killbox EvP 炮塔自动供电。
   - **FastStepper 保真结论**：射速与 tick 周期无系统性偏差（`Gun_AssaultRifle` 1x vs Fast 为严格 `15 vs 15` 发 / `900 vs 900` tick；`Rukaya_LaserRifle[ActiveMatter]` 伤害差仅 `1.77%`）；单次短窗（15 发）伤害波动属于 `IsHashIntervalTick` 偏移带来的自然二项随机噪声。后续如需自动放行保真门禁，可将 `FidelityEvaluator` 改为**射速误差 + 多随机种子均值伤害误差**双判据。
   - 验证 `DarknessCombatUtility.IsIndoorsAndDark()` 在 `BenchSandbox.PrepareCleanArea(darkRoom: true)` 下是否 100% 稳定触发 `+0.25` 暗黑命中偏移（可在 `range_events.jsonl` 命中率中直接验算）。
2. **多模组特殊组件适配器扩展（`WeaponModeAdapter.cs`）**：
   - 目前已内置 `Rukaya` 活性物质模式（自动满装+给背包补瓶+切换 `SetActiveMode`）和 `AncotLibrary` 反射模式切换；
   - 跑完首轮 `mod_mechanics_manifest.json` 后，可按 manifest 清单逐个补充萌螈（`Axolotl` 螈气充能）、涅瓦莲（`Nivarian` 寒能/变形武器）、莫诺琳（`Monolyn` 刻印品质）、艾波娜（`Epona` 蒸汽充能）的专属适配器，以及让测试射手在实战测试中自动触发武器附带的 `CompEquippableAbility`（如步枪下挂榴弹/喷火/雷达）。
3. **Killbox 与 R4-B 炮塔供电完善**：
   - 当前 `R4B_KillboxEvP` 刷出了 2 座 `Turret_MiniTurret`，后续可顺手在炮塔旁刷一座 `VanometricPowerCell`（无源发电机）+ 导线，确保炮塔在实机中保持通电开火（更真实地检验敌方超视距反炮塔，如绮罗狙 4 倍反炮塔）。
4. **图表与交互增强**：
   - 在 `rimbench_analyze.py` 的 `dashboard.html` 中增加“按模组/工况/场景即时搜索筛选”、“各距离（10/22/35 格）实测衰减折线图”与“不同 Git Commit 历史跑测回归对比（Regression Diff）”。

---

## 五、玩家实战反馈与对表沉淀的评测方法论结论（后续迭代必合入）

以下结论来自高强度后期玩家（传奇列装 + 减瞄准 + 夜战 + 30 格固定阵地对表）与实机复盘，揭示了仅靠“白板普通品质 + 自适最优距离 + 长窗均值 DPS”会漏判的关键盲区，后续应逐步合入 `rimbench_static.py`、`BenchJobSpec.cs`、`RangeTrial.cs` 与 `rimbench_analyze.py`：

### 1. 品质双轨制：`Normal (×1.0)` 必须与 `Legendary (×1.5)` 并行评测
- 玩家后期列装横评默认按**传奇品质**（伤害 ×1.5、穿甲 ×1.5、武器精度 ×1.5 上限 100%）计算，**普通与传奇之间存在显著的排名反转**：
  - **穿甲阈值跳变**：普通品质 36%~40% AP 的中端枪在传奇后跳至 54%~60% AP，对 80% 护甲或`骑士装甲`（120%）收益巨大；而原本即 100%+ AP 的武器在面对 80% 护甲时传奇穿甲完全溢出（有效护甲已归 0），吃不到穿甲红利。
  - **精度饱和拉平**：基础远距精度 ≥67% 的武器在传奇 ×1.5 后全部顶满 100%，高精度卖点被拉平，命中率完全由射手精度 `f^d` 决定；而低精度速射类（如`速射机枪`、高连发航空机枪）即使传奇仍不饱和（30 格仅 ~30.6%），强依赖暗黑战斗 `+0.25` 命中或集群流弹。
- **落地建议**：`rimbench_static.py` 增加 `--quality Normal|Legendary`（默认双算对比）；`RangeSuiteSpec` 支持后期工况可选 `Legendary` 档位。

### 2. 固定交火线断档测试（30 格 / 35 格生死线）+ 高射术等级（20~30 级）
- **自适距离会虚高短手武器**：当前 `R1_Standard` 按每把枪各自射程的 `78%~85%` 摆靶，会让 22 格短枪在 17.6 格打满 DPS，彻底掩盖“会被 31 格`速射机枪`与`机械速射蜈蚣`白嫖拉扯”的实战短板。
- **必须并行输出两类距离指标**：
  1. **自适最优距离 DPS**（看武器在理想射程内的上限）；
  2. **固定交火线 DPS（30 格标准阵地线 & 35 格反速射/反机械族压制线）**：射程小于测试距离的武器直接计 **`0`**（不可接敌）。
- **射程分档同池对比**：报表按 `≤25 格（近战盒/堵门）`、`26~34 格（速射内圈）`、`35~40 格（中远压制）`、`≥41 格（超视距风筝）` 分桶对照，防止跨射程错比。
- **高射术等级补齐**：当前 10 级射手（`0.96^30 ≈ 29.4%`）在 30~40 格衰减过重，无法反映后期满配殖民者（20 级 + 仿生眼/枪专，或异族 30 级极限 `f=0.9965/格`，30 格 `0.9965^30 ≈ 90.0%`）。建议在后期工况中提供 `ShooterSkill = 20`（及可选 `30`）标尺。

### 3. 周期结构拆解：实战瞄准 / 0 瞄准极限 / 首轮爆发 / 必中上限 / 启动窗口
- 单一 30 秒稳态 DPS 会掩盖手感、爆发、减瞄收益与叠层慢启动，静态与实机报表均应输出以下 5 项核心拆解指标：
  1. **常规减瞄 DPS（如 `Aim=0.60` / `0.50`）与 `0 瞄准极限 DPS`（`Aim=0.01`）**，并列 **完整周期 vs 0 瞄准周期**。
  2. **后摇下限陷阱（`cooldownFloorSec = cooldown + burstSpan`）**：减瞄准无法压缩 `RangedWeapon_Cooldown`。这直接解释了为何长后摇狙击枪（如 2.8s 后摇）在后期极速构筑中被锁死周期，而原版`狙击步枪`（预热 3.5s、后摇仅 1.5s）在 0 瞄准下周期暴降、DPS 翻 2.4 倍。
  3. **首轮期望伤害（Volley / Alpha）**与 **前 3s / 5s 启动窗口累计伤害**：暴露“慢启动叠层武器”（在频繁转火/短交火中不如短周期即时出伤或团队光环枪）与“单发击穿阈值陷阱”（低单发伤+低穿甲即使高概率锁头，面对 120% 锐甲的`骑士头盔`也只能打钝伤、无法一枪秒 10 HP 大脑，不能简单按锁头倍率估算）。
  4. **DPS(必中)（剥离精度后的倾泻上限）**：直观量化`速射机枪`等低精度大弹幕武器在夜战/大体型/集群流弹下的真实上限。
  5. **实机 `AvgTTD` / `AvgTTK` / 过量伤害率**：核实高单发武器打人形部位时的溢出浪费与真实致倒效率。

### 4. 伤害类型与机械族抗性陷阱
- `机械冲击蜈蚣` / `机械速射蜈蚣` 具备 `72% 锐甲 / 22% 钝甲 / 200% 火焰护甲`，任何使用 `armorCategory=Heat` 的能量/激光/等离子武器在机械族面前会被严重腰斩；`Centipede` 必须长期作为固定靶标保留，且静态扫描须在报表里显式高亮 `Heat` 类武器对机械族的护甲衰减警告。

### 5. 造价-科技阶-定位“错配”审计（超越纯 DPS 的设计诊断）
- 玩家感知最强烈的平衡崩坏往往是**定位与成本错配**而非绝对数值差，后续在 `rimbench_analyze.py` 增设“设计错配审计表”：
  - **成本效价比对照**：按制作原料折算银币/高阶耗材（`玻璃钢`、`高级零部件`、模组专属耗材）与科技阶（T1 / T2 / T3 / 终局）分组，横向对标同定位原版基准（`自动手枪`、`链式霰弹枪`、`突击步枪`、`速射机枪`、`狙击步枪`、`电荷步枪`、`电荷标枪`），自动标出“成本跳级但效率未拉开（如高价霰弹 vs `链式霰弹枪`）”。
  - **科技阶倒挂与功能位反客为主检查**：自动检出“终局科技武器综合评分低于中期武器（沦为玩具）”以及“带团队增益的功能武器常态 DPS 过高导致成为全员毕业列装”。
  - **场景单一性标注**：将近战盒（`R4A_KillboxChoke`）、弧形枪线（`R4A_KillboxArc`）与 30/35 格野战线分栏计分，明确标出仅依赖流弹/固定阵地的特化武器。

### 6. 非直接输出支援单位（护盾/雷达/光环类）的 EvP 与 Arena 评测原则
- 无武器或纯支援型单位（如投射护盾机械体、雷达车、指挥官光环单位）无法在单兵打靶中体现价值，必须通过 **1500 / 5500 / 10000 同分斗蛐蛐（Arena WN8）** 与 **R4-B KillboxEvP** 评测其对整支队伍的边际存活率/输出增益、EMP 等反制窗口是否生效，以及 `combatPower` 与 `<maxPerGroup>` 限额是否合理。
