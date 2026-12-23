# RimBench — RimWorld 1.7 自动化战斗数值评测套件

`RimBench`（`packageId: zyszhao.rimbench`）是一套面向 **RimWorld 1.7（`.NET 10 / CoreCLR`）** 的独立、无业务硬编码依赖的战斗数值评测 Mod、无人值守 CLI 调度器与 Bradley-Terry Elo / 武器遥测分析看板。Mod 本身仅依赖官方 `Harmony`（Workshop `2009463077`）。

- **在线交互看板（GitHub Pages）**：<https://zyszhao.github.io/RimBench/>
  - 顶部提供 **「⚔️ 派系评测 / 🔫 武器评测」** 双板块切换，右上角配备 **滑动式亮色 / 暗色模式开关**（SVG 图表同步换肤）。
  - 支持 **按模组筛选** 与 **`defName` / 中文译名关键词检索**（所有 `defName` 旁优先显示简体中文 `label`）。
  - 武器评测区底部提供 **6 标签页多模式总榜**（`白板 · 骑士装甲` / `极速夜战 · 机械蜈蚣` / `30格固定线` / `35格固定线` / `Killbox 守军防线` / `⚠️ 异常清单`）。

---

## 一、给远端 AI Agent 的必读要求（Remote AI Protocol）

> **远端 / 新环境接手本仓库的 AI 助手，请先通读本节与 [AGENTS.md](AGENTS.md)、[HANDOFF.md](HANDOFF.md)、[scripts/SKILL.md](scripts/SKILL.md)，并严格遵守以下约束。**

### 1. 硬性开发与编译红线
1. **严禁硬编码第三方 Mod DLL**：任何对异族/武器 Mod 特殊机制的适配（如活性物质模式切换、多模式武器、充能组件）必须走 [Source/RimBench/Adapters/WeaponModeAdapter.cs](Source/RimBench/Adapters/WeaponModeAdapter.cs) 的反射安全调用，禁止在 `RimBench.csproj` 中引用第三方 Mod 程序集。
2. **源码接口核对**：任何涉及 RimWorld 原版接口或补丁的 C# 改动，必须先对照 RimWorld 1.7 源码确认签名后再编写。
3. **编译零容错**：每次修改 C# 代码后，必须执行以下命令并保证 **0 错误、0 警告**：
   ```powershell
   dotnet build "Source\RimBench\RimBench.csproj" -c Release
   ```

### 2. 远端环境路径自检
在不同电脑或新路径部署时，开跑前请先检查以下 3 处路径是否与本机一致：
- [Source/RimBench/RimBench.csproj](Source/RimBench/RimBench.csproj)：`<RimWorldDir>` 与 `<WorkshopDir>`（用于编译引用 `Assembly-CSharp.dll` / `Waylith.dll` / `UnityStubs.dll` / `0Harmony.dll`）。
- [scripts/rimbench_cli.py](scripts/rimbench_cli.py)：`RIMWORLD_DIR`（默认 `e:\SteamLibrary\steamapps\common\RimWorld`）与 `MODS_CONFIG`。
- [scripts/rimbench_static.py](scripts/rimbench_static.py)：`SEARCH_ROOTS`（原版 `Data`、本地 `Mods`、创意工坊 `294100`）。

### 3. 数据存储与 Git 提交边界
- **运行期数据目录**：C# 端 [RimBenchPaths.cs](Source/RimBench/Core/RimBenchPaths.cs) 与 CLI [rimbench_cli.py](scripts/rimbench_cli.py) 默认将所有运行期数据写入 **本 Mod 目录下的 `BenchData/`**（`<ModRoot>\BenchData\{inbox, outbox, status.json}`），而非 `AppData\LocalLow\...\RimBench\`。如需自定义目录，可给 `rimbench_cli.py` 传 `--data-dir <路径>`（会自动透传 `-rimbench-data-dir=<路径>` 给游戏进程）。
- **Git 忽略边界**：`.gitignore` 已屏蔽 `BenchData/`、`Source/**/obj/`、`Source/**/bin/`、`1.7/Assemblies/*.pdb`、`__pycache__/`。**严禁将 `BenchData/` 原始 CSV/JSONL 大文件提交到 Git**；对外展示只更新 `docs/` 静态看板产物。

### 4. 数值评测与报告输出口径
1. **双工况必报**：每次武器横向评测必须同时报告 **白板工况（`Baseline`, `Aim=1.0`, 骑士甲）** 与 **极速夜战打机械蜈蚣工况（`HyperSpeedDarkCentipede`, `-99%` 瞄准 + 暗黑战斗 `+0.25` 命中 + `2.0x` 体型 + `72%` 锐甲 / `200%` 火抗）**。
2. **实战方法论核对**：同步核对 **Normal (`×1.0`) vs Legendary (`×1.5`)**、**20 级射术下的 30 格 / 35 格固定交火线（射程不足计 `0`）**、**完整周期 / 0 瞄准周期 / 首轮爆发 / 前 3s~5s 启动窗口**，以及 **造价-科技阶-射程定位错配**。
3. **三档严格隔离的 BT Elo**：`1500pt` / `5500pt` / `10000pt` 必须分池拟合正则化 Bradley-Terry MLE（锚点锁定 `Empire = 1000`，输出 ± 95% CI），`R4-B KillboxEvP` 独立成榜不混入野战 Elo。
4. **新 Mod 列表先验保真**：更换或新增 Mod 列表后，必须先检查 `fidelity_check.json`（1x vs FastStepper 同种子对照）；若漂移超标，后续跑测必须加 `--fallback-1x`。
5. **名称展示规范**：任何派系、兵种或武器的报告/表格输出，均应在 `defName` 旁补全 **优先简体中文的 `label`**。

---

## 二、自动拉起 `watch_progress` 实时监控终端窗口

当远端 AI 启动长耗时实机跑测（如 `full`、`range-only`、`arena-only`、`--spec-file`）时，**禁止在对话里使用循环睡眠轮询进度**；应当在拉起后台跑测的同时，**自动为用户弹出一个独立的 `watch_progress` 本地零 Token 实时进度窗口**。

### 方式 1：PowerShell 自动弹窗（推荐，含防重复拉起检查）
适用于 AI 在执行命令时一键弹出独立终端窗口（优先使用 `pwsh`，不存在则回退 `powershell.exe`）：

```powershell
$repo = (Resolve-Path ".").Path
$ps1  = Join-Path $repo "watch_progress.ps1"
$already = Get-CimInstance Win32_Process | Where-Object {
    ($_.Name -match "pwsh|powershell") -and ($_.CommandLine -like "*watch_progress.ps1*") -and ($_.CommandLine -notlike "*-Once*")
}
if (-not $already) {
    $shell = if (Get-Command pwsh -ErrorAction SilentlyContinue) { "pwsh" } else { "powershell.exe" }
    Start-Process -FilePath $shell -ArgumentList @("-NoExit", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "`"$ps1`"") -WorkingDirectory $repo
}
```

### 方式 2：直接拉起 `watch_progress.bat`（独立 `cmd` 新窗口）
```powershell
Start-Process -FilePath "cmd.exe" -ArgumentList '/c start "RimBench Progress" cmd /k call ".\watch_progress.bat"' -WindowStyle Hidden
```
或直接双击根目录的 [watch_progress.bat](watch_progress.bat)。

### 方式 3：AI 自己做单次进度快照检查（不弹窗、不阻塞）
当 AI 在中途需要读取一次当前队列进度时，直接加 `-Once` 参数即可：
```powershell
pwsh -NoProfile -ExecutionPolicy Bypass -File ".\watch_progress.ps1" -Once
```
> **监控原理**：[watch_progress.ps1](watch_progress.ps1) 以共享只读模式（`FileShare.ReadWrite`，不锁 RimWorld 写入）每 2 秒读取 `BenchData\status.json` 与 `BenchData\outbox\*\*.csv` 行数（若 `BenchData\` 尚不存在则自动兼容回退旧 `LocalLow\...\RimBench\`），计算 60 秒滑动速率与 ETA，完全零 Token 消耗。

---

## 三、标准跑测与看板发布流程

### Step 0：编译 Mod
```powershell
dotnet build "Source\RimBench\RimBench.csproj" -c Release
```

### Step 1：Stage 1 离线四档静态快筛（~5 秒）
```powershell
py "scripts\rimbench_static.py"
```

### Step 2：Stage 2 FastStepper 加速保真验证（新 Mod 列表必跑）
```powershell
py "scripts\rimbench_cli.py" --preset fidelity --enable-mod
```
检查 `BenchData\outbox\<job_id>\fidelity_check.json`，若 `Passed == false`，后续跑测增加 `--fallback-1x`。

### Step 3：Stage 3 无头实机跑测（同时自动弹出 `watch_progress` 窗口）
```powershell
# 1) 冒烟全链路测试（~1-2 分钟）
py "scripts\rimbench_cli.py" --preset smoke --enable-mod

# 2) 全量正式基准或 10,000 分单地形单循环（先弹窗监控，再后台启动跑测）
$shell = if (Get-Command pwsh -ErrorAction SilentlyContinue) { "pwsh" } else { "powershell.exe" }
Start-Process $shell -ArgumentList @("-NoExit", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "`"$PWD\watch_progress.ps1`"")

# 推荐：全量 Mod 派系 + 原版三基准 (Pirate/Empire/Mechanoid)，10000pt 单地形 MidCover 单循环（KillboxEvP 默认关闭）
py "scripts\rimbench_cli.py" --preset arena-10k-rr --enable-mod

# 或：全量多档跑测（如需开启 KillboxEvP，显式加 --include-evp）
# py "scripts\rimbench_cli.py" --preset full --enable-mod
```

### Step 4：Stage 4 分析生成报告并更新 GitHub Pages（`docs/`）
```powershell
# 1) 合并一个或多个 outbox 目录生成 report/
$rep = "BenchData\outbox\final_report\report"
py "scripts\rimbench_analyze.py" --outboxes "BenchData\outbox\<job1>" "BenchData\outbox\<job2>" --out-report $rep

# 2) 同步至 docs/（GitHub Pages 根目录要求 index.html、charts/、data/ 直接位于 docs/ 下）
Copy-Item "$rep\dashboard.html" "docs\index.html" -Force
Copy-Item "$rep\diagnosis.md"   "docs\diagnosis.md" -Force
Copy-Item "$rep\anomalies.json" "docs\anomalies.json" -Force
Copy-Item "$rep\charts\*"       "docs\charts\" -Force
Copy-Item "$rep\data\*"         "docs\data\" -Force
```
提交并推送 `docs/` 到 `main` 分支后，GitHub Pages 会自动刷新。

---

## 四、Killbox 实机评测阵地示意（1:1 源码坐标还原）

> 以下两套阵地由 [Source/RimBench/Core/BenchSandbox.cs](Source/RimBench/Core/BenchSandbox.cs) 与 [Source/RimBench/Scenarios/ArenaTrial.cs](Source/RimBench/Scenarios/ArenaTrial.cs) 自动构建：

| R4-A 弧形枪线 & R4-B KillboxEvP（24 格射距） | R4-A 近战堵门盒 KillboxChoke（14 格纵深） |
|---|---|
| ![R4-A 弧形枪线与 R4-B KillboxEvP](docs/charts/killbox_arc_evp.png) | ![R4-A 近战堵门盒](docs/charts/killbox_choke.png) |

---

## 五、模组更新时间锁定、防偷更新与月度远期规划

本套件支持**「只在远端测试机准备开测前统一更新模组，其余时间完全锁定并带明确时间标记」**：

1. **开测前锁定更新时间戳与指纹**：
   ```powershell
   # 在远端完成本轮模组更新后，写入 BenchData/mod_lock.json 并将 appworkshop_294100.acf 设为只读
   py "scripts\rimbench_lock.py" lock --tag "remote_20261215" --freeze-acf
   ```
   - 会记录 `lockedAtLocal`、8 位总指纹 `lockShortHash`、每个启用 Mod 的 Steam 工坊 `timeupdated` 以及 `Defs/Assemblies/Patches` 内容 SHA-256。
   - `rimbench_cli.py` 启动前会自动校验 `mod_lock.json`（若发生漂移默认直接中止并列出变动 Mod，可用 `--allow-drift` 或 `--auto-lock` 覆盖），同时将该锁文件随任务复制到 `outbox/<job_id>/mod_lock.json`，并在 `docs/data/meta.json`、`diagnosis.md` 与看板顶部展示 **`🔒 模组锁定时间`** 徽章。
2. **跑测期间保持环境冻结**：切勿在跑测途中覆盖本地/工坊 Mod 文件；待当前轮次结束后封存为干净的 `v1` 历史快照。
3. **下一次远端更新前解冻并比对增量**：
   ```powershell
   py "scripts\rimbench_lock.py" unfreeze-acf
   # （在 Steam 更新模组后）查看自上次锁定以来实际变动的模组清单：
   py "scripts\rimbench_lock.py" diff
   ```
4. **三线增量补测（务必使用新的 `--job-id`，避免被 `ResumeFromExistingCsv` 跳过）**：
   - **武器端（Range）**：重跑 `rimbench_static.py` + `rimbench_cli.py --preset range-only --mods <更新的packageId> --job-id incr_range_v2 --skip-analyze`；合并时将新目录排在 `--outboxes` 最前（或按 `weapon_def` 替换旧行）。
   - **派系端（Arena）**：
     - *快速定分（~10–15 分钟）*：使用 `--sched-mode Anchor` 仅对阵分层锚点；
     - *正式精测（~30–60 分钟）*：用 `--factions <更新派系>` 对阵其余未变派系。若需对比加强/削弱幅度，可将增量 CSV 中的派系改名为 `FactionDef@v2` 与旧库全量一起拟合 BT Elo（同尺量化 `ΔElo`）；若仅刷新主榜，则从旧 CSV 剔除涉及更新派系的对局后合并再拟合。
   - **全局框架类更新**：若更新的是公共战斗/护甲/AI 框架，先重跑 `--preset fidelity` 与原版三基准抽检回归，出现系统性偏移再开启全量重跑。
5. **远期规划（月度定期自动更新与跑测）**：
   - 后续将在**每月的特定周数**触发月度自动化维护流程：远端统一解冻并更新订阅模组 → 通过 `rimbench_lock.py diff --json` 自动整理当月更新的模组清单 → 刷新 `mod_lock.json` 锁定本月时间戳与指纹并重新冻结 `appworkshop_294100.acf` → 自动拉起当月基准跑测（如 `--preset arena-10k-rr` 或增量补测）并推送更新 `docs/` 看板。

---

## 六、仓库目录结构

```text
RimBench/
├── About/About.xml              # Mod 元数据 (packageId: zyszhao.rimbench)
├── LoadFolders.xml              # RimWorld 1.7 加载配置
├── 1.7/
│   ├── Assemblies/RimBench.dll  # Release 编译产物 (.NET 10)
│   └── Defs/                    # 四档工况 HediffDef 与纯种人类测试 PawnKindDef
├── Source/RimBench/             # C# Mod 源码（零第三方 Mod DLL 依赖）
├── scripts/                     # 离线静态扫描、无头 CLI、BT Elo 分析器与 SKILL.md
├── docs/                        # GitHub Pages 静态看板 (index.html, data/*.json, charts/*.png, diagnosis.md)
├── BenchData/                   # [Git 忽略] 本 Mod 目录内的运行期 IPC 与跑测输出 (inbox/, outbox/, status.json)
├── watch_progress.ps1           # 零 Token 本地实时进度监控脚本
├── watch_progress.bat           # 一键独立窗口拉起 watch_progress.ps1
├── AGENTS.md                    # 工作区开发与评测红线
└── HANDOFF.md                   # 完整技术架构与方法论交接文档
```
