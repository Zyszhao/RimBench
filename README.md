# RimBench — RimWorld 1.7 Automated Combat Benchmark

`RimBench` (`packageId: zyszhao.rimbench`) is a standalone, reusable RimWorld 1.7 (`.NET 10 / CoreCLR`) combat balance benchmark mod, headless CLI runner, and Bradley-Terry Elo / weapon telemetry analyzer. It depends only on official `Harmony` (`2009463077`) and does not hardcode any third-party mod DLLs.

- **Online Interactive Dashboard (GitHub Pages)**: <https://zyszhao.github.io/RimBench/>
  - Supports top-bar switching between **派系评测 (Factions)**, **武器评测 (Weapons)**, and **全部总览 (All)**, plus **Light / Dark mode** with theme-aware SVG charts.

## Key Capabilities

1. **4-Profile Shooting Range & Killbox Benchmarks**
   - `Baseline` (`Aim = 1.0`, Cataphract/Marine/Flak/Unarmored)
   - `GunSpecialist` (`-50%` aiming delay)
   - `HyperSpeed` (`-99%` aiming delay)
   - `HyperSpeedDarkCentipede` (`-99%` aiming delay + Darkness Combat `+0.25` hit offset vs `Centipede` `2.0x` body size & `72% Sharp / 200% Heat` armor)
   - Scenarios: `R1_Standard`, `R1_Fixed30`, `R1_Fixed35` (Normal & Legendary Skill-20), `R2_Swarm`, `R2_LinePierce`, `R3_ChargeTrack`, `R4A_KillboxArc`, `R4A_KillboxChoke`.
2. **3-Tier Isolated Equal-Points Arena & Killbox EvP**
   - Strictly isolated `1500pt` / `5500pt` / `10000pt` Regularized Bradley-Terry MLE (`Empire = 1000` ± 95% CI).
   - Independent `R4-B KillboxEvP` breach/toxicity leaderboard.
   - Per-pawnkind telemetry (`arena_pawnkinds.csv`), 4-quadrant (Elite vs Swarm), non-transitive Rock-Paper-Scissors counters, and `FastStepper` 1x-vs-Fast fidelity verification (`FidelityChecker`).
3. **Zero-Hardcoding Adapter & Pre-Scan**
   - `ModMechanicsScanner` exports `mod_mechanics_manifest.json` (`Verb`, `Projectile`, `Comp`, `Ability`, `CombatFactions`).
   - `Adapters/WeaponModeAdapter.cs` handles multi-mode weapons via reflection.

## Repository Structure

```text
RimBench/
├── About/                  # Mod metadata (packageId: zyszhao.rimbench)
├── LoadFolders.xml         # RimWorld 1.7 load order
├── 1.7/
│   ├── Assemblies/         # Compiled RimBench.dll (net10.0 Release)
│   └── Defs/               # Benchmark Hediff profiles & pure-human PawnKindDef
├── Source/RimBench/        # C# Mod source (.NET 10, zero 3rd-party assembly refs beyond RimWorld + Harmony)
├── scripts/                # Offline static scanner, unattended CLI launcher, BT-Elo analyzer & SKILL.md
├── docs/                   # GitHub Pages static dashboard (index.html, data/*.json, charts/*.png, diagnosis.md)
├── BenchData/              # Runtime IPC & benchmark outputs (gitignored; inbox/, outbox/, status.json)
├── watch_progress.ps1      # Zero-token local progress monitor for long-running benchmarks
├── HANDOFF.md              # Architecture & methodology notes
└── AGENTS.md               # Workspace rules
```

## Quickstart

### 1. Build Mod (Release)
```powershell
dotnet build "Source\RimBench\RimBench.csproj" -c Release
```

### 2. Stage 1: ~5s Offline Static 4-Profile Scan
```powershell
py "scripts\rimbench_static.py"
```

### 3. Stage 2: FastStepper 1x-vs-Fast Fidelity Check
```powershell
py "scripts\rimbench_cli.py" --preset fidelity --enable-mod
```

### 4. Stage 3: Unattended Smoke or Full Benchmark
```powershell
# Smoke (~1-2 min)
py "scripts\rimbench_cli.py" --preset smoke --enable-mod

# Full benchmark (all active mods)
py "scripts\rimbench_cli.py" --preset full --enable-mod
```

### 5. Stage 4: Analyze & Regenerate Dashboard
```powershell
py "scripts\rimbench_analyze.py" --outboxes <outbox_dir1> <outbox_dir2> ... --out-report "docs"
```

## Incremental Testing Workflow When Mods Update

When a benchmark is already running or a subset of mods updates mid-test:

1. **Freeze the Running Baseline Snapshot**: Do not overwrite active mod files mid-run; let the offline batch finish as a clean historical snapshot (e.g., `v1`).
2. **Diff Updated Mods**: Compare `Defs/` and `Assemblies/` timestamps/hashes against the prior run to identify whether only specific weapon/faction mods changed or a shared combat framework updated.
3. **Incremental Re-Run (Minutes Instead of 15 Hours)**:
   - **Weapons (`Range`)**: Re-run `rimbench_static.py` and `rimbench_cli.py --preset range-only --mods <updated_packageIds> --job-id <new_job_id>` (always use a new `JobId` so `ResumeFromExistingCsv` does not skip updated weapons).
   - **Factions (`Arena`)**:
     - *Quick check (~10–15 min)*: Run updated factions against tiered anchors (`--sched-mode Anchor`).
     - *Full precision (~30–60 min)*: Run updated factions (`--factions ...`) cross-matched against existing primary factions, then either append as `@v2` (`FactionDef@v2`) on the same `Empire = 1000` BT Elo scale to measure exact `+ΔElo`, or strip stale rows for the updated factions from the old CSVs and re-fit.
   - **Killbox EvP**: Re-run `R4B_KillboxEvP` only for the updated factions and replace their rows.
   - **Framework / Core Combat Mod Update**: Re-run `--preset fidelity` and spot-check vanilla anchors (`Empire` / `Pirate` / `Mechanoid`) before deciding if a full re-benchmark is needed.
