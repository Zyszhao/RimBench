# RimBench 三档同分全量单循环评测执行要求书（远端 Agent 专用）

> **用途**：远端测试机 Agent 只需阅读本文件即可完整、无歧义地执行新一轮 **1500 / 5500 / 10000** 三档战斗数值评测并产出标准记录。  
> **基准工作区**：`<RimWorld>/Mods/RimBench`（`packageId: zyszhao.rimbench`，RimWorld 1.7 / `.NET 10 CoreCLR`）。  
> **核心原则**：**全量模组锁定单循环（严禁卸载模组切片）、三档严格隔离、排除文化影响、启用整图压平与伪无头优化、每 250 场自动重启续跑。**

---

## 一、本轮核心要求与口径变更（相较上次中断测试）

| 项目 | 本轮硬性要求 | 说明 |
|---|---|---|
| **点数档位** | `1500`、`5500`、`10000` **分三批独立跑测** | 严禁混在同一输出目录；对应 `tri_tier_1500_midcover` / `tri_tier_5500_midcover` / `tri_tier_10000_midcover` |
| **赛制** | `AllPairs` 单循环（`ModdedPlusVanillaBaselinesOnly = true`） | 覆盖全部已启用第三方模组派系 + 原版三基准（`Pirate`、`Empire`、`Mechanoid`） |
| **地形与阵型** | 单地形 `MidCover` | `SquadSpawnSpacing = 3`（3 格交错散兵），`MidCoverHalfSeparation = 18`（36 格开战间距） |
| **轮次** | 每组对决 1 场 | `RoundsVsModded=1`、`RoundsVsVanillaBaseline=1`、`RoundsHighConfidenceVsVanilla=1` |
| **KillboxEvP** | **关闭**（`IncludeKillboxEvP = false`） | 不传 `--include-evp` |
| **单场超时上限** | `MaxMatchTicks = 4800` | 防止极少数拉扯局空耗时间 |
| **排除文化影响** | **`IgnoreIdeologyEffects = true`（默认开启）** | **严禁传 `--keep-ideo`**；已通过 Harmony 屏蔽 `PawnGenerator.GeneratePawn`、`Pawn_IdeoTracker.SetIdeo`、`PawnWeaponGenerator.GetWeaponCommonalityFromIdeo`、`Ideo.GetDispositionForWeapon`，杜绝随机文化 `Noble` 100× 刷枪偏差（如全员手枪/冲锋枪） |
| **随机事件拦截** | **自动全拦截（默认开启）** | 拦截 `StorytellerTick`、`IncidentWorker.TryExecute`、`GameConditionManager.RegisterCondition`、`FireWatcherTick`、`WeatherDeciderTick`（包括渡鸦天降鸦液 `Raven_Incident_AerialFireRelief`） |
| **长跑防泄漏优化** | **整图压平 + 销毁回收 + 自动重启** | `FlattenEntireMap = true`（禁止传 `--no-flatten-map`）；`--session-trials 250` 每 250 场干净重启并从 CSV 自动续跑（重启开销约 1%，根治 TPS 衰减） |
| **伪无头渲染加速** | **粒子抑制 + 角落锁镜头 + 小窗口** | `SuppressVisualEffects = true`（禁止传 `--keep-vfx`）；`--window-size 640x480`、`--budget-ms 250` |
| **模组列表策略** | **必须保持全量模组启用并锁定指纹** | 禁止“只加载前置+切片模组”——会破坏跨模组联动与全局 Bradley-Terry Elo 可比性 |

---

## 二、启动前整夹替换、清理与锁版清单（远端 Agent 第一步必做）

### 1. 用当前工作区文件夹彻底替换远端 Mod 文件夹
- **直接整夹覆盖替换**远端 `<RimWorld>\Mods\RimBench`（删除远端旧目录后整夹复制本机当前 `RimBench` 目录）。整夹已包含最新编译的 `1.7\Assemblies\RimBench.dll`、本要求书与全部路径自适应的 `scripts\*.py`，**无需在远端重新 `dotnet build`**。
- 若远端同时测试卢卡娅开发版，同样**整夹彻底替换**远端 `<RimWorld>\Mods\Rukaya Race Dev Branch`（已包含对齐米莉拉的点数/品质/空袭改动、`RukayaRace.dll` 及翅膀并行渲染线程安全修复）。
- **盘符/安装路径自适应**：`scripts\*.py` 已支持按自身所在 `<RimWorld>\Mods\RimBench\scripts\` 自动探测 `RimWorld.exe`、`Data`、`Mods` 与 `steamapps\workshop`，即使远端 RimWorld 不在 `E:\` 盘也可即拷即跑。**本要求书所有命令一律调用工作区内的 `scripts\*.py`**，避免误调用远端旧全局 Skill 目录脚本。

### 2. 替换后清理旧残留并重新锁版冻结
整夹替换后可能会带入本机的运行态文件，务必先清理再锁版（防止沿用旧机 `mod_lock.json` 或误触发断点续跑）：
1. 清理残留运行态文件：`BenchData\status.json`、`BenchData\mod_lock.json`、`BenchData\inbox\*.json`。
2. （可选）清理随整夹带过去的旧历史测试目录（如 `BenchData\outbox\verify_*`、`BenchData\outbox\rukaya_*`、`BenchData\newmods_arena_10000`），释放远端磁盘空间并保持 `outbox` 干净。
3. 核对 `%USERPROFILE%\AppData\LocalLow\Ludeon Studios\RimWorld by Ludeon Studios\Config\ModsConfig.xml` 已启用全部目标评测模组及 `zyszhao.rimbench`。
4. 在远端重新生成锁文件并冻结 Steam ACF（防止评测中途工坊自动更新破坏口径）：
   ```powershell
   cd "<RimWorld>\Mods\RimBench"
   Remove-Item BenchData\status.json, BenchData\mod_lock.json, BenchData\inbox\*.json -ErrorAction SilentlyContinue
   py scripts\rimbench_lock.py lock --tag "tri_tier_v2_YYYYMMDD" --freeze-acf
   ```
   > **禁止**在正式三档跑测中使用 `--allow-drift` 混跑不同版本模组。

---

## 三、分阶段执行命令（按顺序直接复制执行）

> 下面命令均默认在 `<RimWorld>\Mods\RimBench` 目录下执行；如远端 Python 不是 `py`，替换为 `python`。

### Stage 0：离线四档静态扫描（约 5 秒）
同时产出白板骑士装甲榜、极速夜战打机械蜈蚣榜、Normal vs Legendary 品质对比与 30/35 格固定交火线数据：
```powershell
py scripts\rimbench_static.py --out BenchData\outbox\tri_tier_static\static_baseline.json
```

### Stage 1：实机保真与健康门禁（约 2 分钟，必跑）
```powershell
py scripts\rimbench_cli.py --preset fidelity --enable-mod --window-size 640x480 --budget-ms 250
```
**验收门禁（全部满足才可进入 Stage 2）**：
1. 打开本次生成的 `BenchData\outbox\<fidelity_job_id>\fidelity_check.json`，确认校验通过。
2. 检查 `%USERPROFILE%\AppData\LocalLow\Ludeon Studios\RimWorld by Ludeon Studios\Logs\Player.log`：
   - 出现 `ignoreIdeo=True, suppressVfx=True, flattenMap=True`；
   - **0 条** `[RimBench]` 红色 ERROR；
   - **0 条** `PawnRenderNodeWorker_RukayaWing` / `ParallelPreRenderPawnAt` / `InvalidOperationException`；
   - **0 条** `Raven_AerialFireRelief` 或随机事件触发记录。

### Stage 2：三档同分单循环主测试（严格按 1500 → 5500 → 10000 依次运行）

#### 第 1 档：`1500pt`（MidCover 单循环）
```powershell
py scripts\rimbench_cli.py --preset arena-10k-rr --tiers 1500 --terrains MidCover --job-id tri_tier_1500_midcover --seed 20261221 --budget-ms 250 --max-match-ticks 4800 --session-trials 250 --window-size 640x480 --skip-static --skip-analyze --enable-mod
```

#### 第 2 档：`5500pt`（MidCover 单循环）
```powershell
py scripts\rimbench_cli.py --preset arena-10k-rr --tiers 5500 --terrains MidCover --job-id tri_tier_5500_midcover --seed 20261222 --budget-ms 250 --max-match-ticks 4800 --session-trials 250 --window-size 640x480 --skip-static --skip-analyze --enable-mod
```

#### 第 3 档：`10000pt`（MidCover 单循环）
```powershell
py scripts\rimbench_cli.py --preset arena-10k-rr --tiers 10000 --terrains MidCover --job-id tri_tier_10000_midcover --seed 20261223 --budget-ms 250 --max-match-ticks 4800 --session-trials 250 --window-size 640x480 --skip-static --skip-analyze --enable-mod
```

> **断点续跑规则**：若任一档位因断电/异常退出中断，**直接重跑完全相同的命令即可**（默认 `ResumeFromExistingCsv = true`，会自动读取已有 `arena_matches.csv` 跳过已完成场次）。**严禁**在续跑时添加 `--no-resume`。

### Stage 3（可选专项补充，非主流程必跑）
- 若主流程完成后需额外验证 `OpenField` 开阔地形或 `Rukaya` 空袭变体，请使用**独立新 `--job-id`** 单独跑测，禁止写入 `tri_tier_*_midcover` 目录。

### Stage 4：合并三档生成报告并解冻 ACF
三档全部退出码为 `0` 后执行：
```powershell
py scripts\rimbench_analyze.py --outboxes BenchData\outbox\<fidelity_job_id> BenchData\outbox\tri_tier_1500_midcover BenchData\outbox\tri_tier_5500_midcover BenchData\outbox\tri_tier_10000_midcover --out-report BenchData\outbox\tri_tier_merged_report\report
py scripts\rimbench_lock.py unfreeze-acf
```

> **一键独立启动模板**：根目录已提供 [`run_tri_tier.cmd`](run_tri_tier.cmd)（内部自动启动 `watch_progress.bat` 实时面板、依次执行 Stage 0~4 并在合并报告中纳入 `fidelity` 以保留静态武器榜与保真门禁）。**以后凡是长跑测试一律拉起独立 `.cmd` 脚本，不要让 Agent 持续轮询监听；`scripts\rimbench_cli.py` 已内置 `SteamAppId=294100` / `SteamGameId=294100` / `cwd=RIMWORLD_DIR` 以防 Steamworks 劫持破坏 `--session-trials` 续跑。**

---

## 四、运行期监控与异常处置

1. **禁止使用 `sleep` 死循环或高频轮询脚本**；后台启动后等待进程退出通知即可，仅在需要排障时查看一次：
   - 实时进度：`BenchData\status.json`（关注 `State`、`Phase`、`CompletedSteps`、`TotalSteps`）
   - 健康指标：`Player.log` 中搜索 `[RimBench] Health @ trial`
     - 正常预期：`mapThings=0, mapPawns=0, mapLords=0, battles=0`；`worldAlive` 基本恒定（仅包含初始世界 Pawn 与派系领袖），不随场次线性增长。
2. **需要人工中断 / 上报的情形**：
   - 某档位连续 2 次启动崩溃且非已知 `--session-trials` 重启（`paused_for_restart` 为正常重启）；
   - `Player.log` 出现大量 `InvalidOperationException` / `NullReferenceException` 来自第三方模组或 `[RimBench]` 自身；
   - `mod_lock.json` 报告漂移报错（说明工坊模组被意外更新，严禁直接加 `--allow-drift` 继续）。
3. **绝对禁止**：
   - 中途更改任何模组配置、XML、DLL 或重新运行 `rimbench_lock.py lock`；
   - 在已跑出一部分 CSV 后修改 `--seed` 或 `--tiers` 却沿用旧 `--job-id`。

---

## 五、回传与交付清单

完成后请打包/回传以下全部产物：
- `BenchData\outbox\tri_tier_static\static_baseline.json`
- `BenchData\outbox\<fidelity_job_id>\fidelity_check.json`
- `BenchData\outbox\tri_tier_1500_midcover\`（`arena_matches.csv`、`arena_pawnkinds.csv`、`mod_lock.json`、`mod_mechanics_manifest.json`、`job_spec.json`、`meta.json`）
- `BenchData\outbox\tri_tier_5500_midcover\`（同上）
- `BenchData\outbox\tri_tier_10000_midcover\`（同上）
- `BenchData\outbox\tri_tier_merged_report\`（`dashboard.html`、`diagnosis.md`、`anomalies.json`、`data\*.json`、`charts\*.png`）
- 附注一份简短运行摘要：各档实际总场次、总耗时、是否发生过中断续跑、`Player.log` 中 `[RimBench]` 与 `InvalidOperationException` 报错计数，以及若出现偶发第三方空刷行（`a_pts_start == 0` 或 `b_pts_start == 0`，如米莉拉个别 5500pt 空刷）请注明行号/场次。
