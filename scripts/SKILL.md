---
name: rimbench
description: >-
  Run reproducible RimWorld 1.7 combat balance benchmarks using the standalone RimBench Mod:
  pre-test Comp/Ability scanning, FastStepper 1x-vs-Fast fidelity verification, 4-profile
  shooting range & Killbox tests (Baseline / -50% GunSpecialist / -99% HyperSpeed /
  HyperSpeed Darkness vs Centipede), 1500/5500/10000 equal-points Arena WN8 duels,
  SVG/PNG chart dashboards, and Theory-vs-Live anomaly reverse-solving.
---

# RimBench Automated Combat Evaluation Skill

Use this skill whenever the user asks to benchmark RimWorld weapons, test Killbox defense, run equal-points AI-vs-AI faction arenas (斗蛐蛐), compute WN8 ratings, verify whether custom C# weapon/race mechanics behave as configured, or check balance across both Baseline and Endgame (`-50%` / `-99%` aiming delay + Darkness Combat vs Centipede) builds.

## Paths & Components
- **Standalone Mod**: `e:\SteamLibrary\steamapps\common\RimWorld\Mods\RimBench` (`packageId: zyszhao.rimbench`)
- **IPC & Output Root**: `e:\SteamLibrary\steamapps\common\RimWorld\Mods\RimBench\BenchData\` (`<ModRoot>\BenchData\`; legacy runs may still reside in `%USERPROFILE%\AppData\LocalLow\Ludeon Studios\RimWorld by Ludeon Studios\RimBench\`)
  - `inbox\<job_id>.json` (hot-dropped jobs when RimWorld is already open)
  - `status.json` (live heartbeat & progress)
  - `outbox\<job_id>\` (`static_baseline.json`, `mod_mechanics_manifest.json`, `fidelity_check.json`, `range_results.csv`, `range_events.jsonl`, `arena_matches.csv`, `arena_pawnkinds.csv`, `report\dashboard.html`, `report\diagnosis.md`, `report\charts\*.png`, `report\anomalies.json`)
- **CLI Scripts** (this skill's `scripts\` folder):
  - `rimbench_static.py`: ~5s offline 4-profile static scanner + custom C# risk flagger (supports `--mech-turret-out <path>` for separate mechanoid/turret/drone `mech_turret_static.json`)
  - `rimbench_lock.py`: mod update-time lock & drift verifier (`lock` / `verify` / `diff` / `freeze-acf` / `unfreeze-acf`), snapshots `appworkshop_294100.acf` `timeupdated` and XML/DLL SHA-256 into `BenchData/mod_lock.json`
  - `rimbench_cli.py`: builds job JSON, checks `mod_lock.json` drift gate, runs Stage 1 static scan, launches unattended muted `RimWorld.exe -quicktest -rimbench-job=... -rimbench-mute` (never mutates `Prefs.xml`; pass `--no-mute` to keep audio), or hot inbox drop, and triggers Stage 4 analysis upon exit
  - `rimbench_analyze.py`: computes 3-tier isolated regularized Bradley-Terry Elo (`Empire = 1000` ± 95% CI), independent KillboxEvP index (when enabled), `modLock` timestamp badge, 4-quadrant/RPS/variance/weapon×Elo diagnostics, decoupled `data/*.json` export, 5-class anomaly reverse-solver, HTML SVG dashboard, PNG charts, and Markdown diagnosis

## Standard Operating Runbook

### Step 1: Pre-Test Static & Custom-Mechanics Triage (~5s)
Always run the 4-profile static scanner first so you immediately see BOTH **白板骑士装甲榜** and **极速夜战蜈蚣榜** AND flag all weapons with custom C# `Verb` / `Projectile` / `Comp` / `Ability` classes:
```powershell
py "C:\Users\Zyszhao\.gemini\config\skills\rimbench\scripts\rimbench_static.py"
```

### Step 2: Run FastStepper Fidelity Verification (First Run in Any New Modpack)
Before trusting fast-stepped numbers in a new mod list, verify that `FastStepper` matches `1x Normal` Unity pacing within 2% drift:
```powershell
py "C:\Users\Zyszhao\.gemini\config\skills\rimbench\scripts\rimbench_cli.py" --preset fidelity --enable-mod
```
Inspect `outbox\<job_id>\fidelity_check.json`. If `Passed == false`, pass `--fallback-1x` on subsequent runs and inspect which mod uses `UnityEngine.Time.deltaTime` / `Update()` timers.

### Step 3: Execute Live Benchmark (Unattended CLI Default)
- **Mod Update-Time Lock (before starting a benchmark round on remote machine)**:
  ```powershell
  py "C:\Users\Zyszhao\.gemini\config\skills\rimbench\scripts\rimbench_lock.py" lock --tag "remote_YYYYMMDD" --freeze-acf
  ```
  `rimbench_cli.py` automatically verifies `BenchData/mod_lock.json` before launch (pass `--auto-lock` to refresh or `--allow-drift` to override) and copies the lock snapshot to `outbox\<job_id>\mod_lock.json` for dashboard display. Use `unfreeze-acf` + `diff` on the next scheduled monthly update window.
- **10,000pt Single-Terrain Single Round-Robin (All Mod Factions + Pirate/Empire/Mechanoid, KillboxEvP disabled)**:
  ```powershell
  py "C:\Users\Zyszhao\.gemini\config\skills\rimbench\scripts\rimbench_cli.py" --preset arena-10k-rr --enable-mod
  ```
- **Full Benchmark (all active mods, 4 meta profiles, R1~R4A Killbox + R1_Fixed30/35 Legendary Skill-20 checks, 1500/5500/10000 All-Pairs Arena; KillboxEvP is OFF by default — pass `--include-evp` to opt in)**:
  ```powershell
  py "C:\Users\Zyszhao\.gemini\config\skills\rimbench\scripts\rimbench_cli.py" --preset full --enable-mod
  ```
- **Prescan + Fidelity Only**:
  ```powershell
  py "C:\Users\Zyszhao\.gemini\config\skills\rimbench\scripts\rimbench_cli.py" --preset prescan-only --enable-mod
  ```
- **Custom Spec & Multi-Batch Merging**:
  Use `--spec-file <path.json> --skip-analyze` for split 1500/5500/10000 All-Pairs runs, then merge with `rimbench_analyze.py --outboxes <dir1> <dir2> ... --out-report <dir>`.
- **Arena Hostility, Spacing, Raid Strategy & Raid Sequence Selection**:
  Arena scopes hostility overrides across `GenHostility.HostileTo(Thing, Thing)`, `GenHostility.HostileTo(Thing, Faction)`, and `FactionUtility.HostileTo(Faction, Faction)`, plus `AttackTargetsCache` sync, so **neutral-vs-neutral** and **mirror matches** fight reliably without mutating global diplomacy or faction friendly-fire rules. Default Arena uses `--squad-spacing 3` (staggered skirmish formation), `OpenField` 56-tile separation (`--open-half-sep 28`), and `MidCover` 36-tile separation (`--mid-half-sep 18`) to prevent packed AOE inflation. To test a faction under a specific custom raid strategy, pass `--raid-strategy FactionDef=RaidStrategyDef` or `FactionDef@RaidStrategyDef` inside `--factions`. To pin a specific `Combat` `PawnGroupMaker` sequence (discover indices/options in `mod_mechanics_manifest.json` -> `CombatFactions[].CombatGroups`), pass `--raid-group FactionDef=Selector` (maps to `ArenaSuite.FactionPawnGroups`) or inline `FactionDef#Selector` in `--factions` (combinable with `@RaidStrategyDef` in either order, e.g. `Kiiro_Faction#2`, `Kiiro_Faction#Kiiro_SCS`, `Milira_Faction#Milian_Mechanoid_RookIV+Milian_Mechanoid_BishopII`, `Rukaya_BrokenStarCorps@Rukaya_ImmediateAttackAirSupport#Rukaya_SpetsnazAssault`). Selector accepts a 0-based `Combat` group index (optional `index:` prefix) or `+`-joined `PawnKindDef` names (exact match first, case-insensitive substring fallback).
- **Long-Run Leak Prevention, Event Blocking, Ideology Suppression, Pseudo-Headless VFX & Session Restarting**:
  In unattended CLI runs (`-quicktest` / `-rimbench-job`), RimBench defaults to flattening the entire map to Concrete once (`FlattenEntireMap: true`; opt out with `--no-flatten-map`), suppressing `BattleLog`/`PlayLog`/`TaleManager`/`WildAnimalSpawner`/`WildPlantSpawner`, blocking all non-bench incidents & weather/condition injections (`IncidentWorker.TryExecute`, `GameConditionManager.RegisterCondition`, `FireWatcher.FireWatcherTick`, `WeatherDecider.WeatherDeciderTick` — stops bypasses like Raven's fire-triggered aerial fire relief), **excluding faction Ideology weapon/apparel/meme bias** (`IgnoreIdeologyEffects: true`; opt out with `--keep-ideo` — patches `PawnGenerator.GeneratePawn`, `Pawn_IdeoTracker.SetIdeo`, `PawnWeaponGenerator.GetWeaponCommonalityFromIdeo`, and `Ideo.GetDispositionForWeapon` so randomized `Noble` 100x weapon preferences never skew spawns), suppressing pure-visual `FleckManager.CreateFleck` + parking the camera at `(12, 12)` (`SuppressVisualEffects: true`; opt out with `--keep-vfx`; optional `--window-size 640x480`), permanently discarding trial pawns and leaked world-pawn relatives (`RemoveAndDiscardPawnViaGC`) while preserving baseline world pawns and faction leaders, and sweeping the whole map after every trial (skipping darkroom perimeter walls when active). Health diagnostics (`mapThings`, `mapPawns`, `mapLords`, `worldAlive`, `worldDead`, `battles`, `managedMB`) are logged at trials 1–3, every 25 trials, and job end. For very large batches, pass `--session-trials <N>` (e.g. `250`) so RimBench exits cleanly with `paused_for_restart` after `N` trials and `rimbench_cli.py` automatically restarts a fresh process resuming from CSV.
- **Smoke End-to-End Check (~1–2 min)**:
  ```powershell
  py "C:\Users\Zyszhao\.gemini\config\skills\rimbench\scripts\rimbench_cli.py" --preset smoke --enable-mod
  ```
- **Hot-Drop (when user already has RimWorld open on a map)**:
  Add `--mode hot` (sets `AutoQuit: false` and drops into `inbox/`).
- **Important (Standalone Runner Rule)**: For long multi-hour benchmarks (e.g. tri-tier or 1,000+ matches), always launch a standalone `.cmd` runner script (such as `<RimBench>\run_tri_tier.cmd`, which opens `watch_progress.bat` in a separate window) rather than having the agent sit and monitor/poll in chat. `rimbench_cli.py` automatically sets `SteamAppId=294100`, `SteamGameId=294100`, and `cwd=RIMWORLD_DIR` so Steamworks never hijacks relaunches during `--session-trials` auto-restart loops. For short unattended CLI runs, execute asynchronously with `NotificationTimeoutSeconds` instead of polling in a busy loop.

### Step 4: Inspect Output & Reverse-Solve Anomalies
1. Read `outbox\<job_id>\report\diagnosis.md` and `report\anomalies.json`.
2. Always report BOTH **白板榜** and **极速夜战蜈蚣榜** so aiming-delay compression (`AimingDelayFactor=0.01`) and Darkness+Centipede (`+0.25` before `2.0x BodySize`, `72% Sharp / 200% Heat`) inflation are never overlooked.
3. For any weapon flagged `HiddenMechanicOverperform` or `SkillScalingInstantKill` in `anomalies.json`, inspect `mod_mechanics_manifest.json` and use the `decompiler` MCP server to verify the exact C# hook (e.g. heart-lock, turret multiplier, derived burst).
4. For `CombatPowerMispricing` anomalies in Arena results, compare `suggestedCombatPower` against the mod's `PawnKindDef` XML. Note that `rimbench_analyze.py` fits strictly isolated per-tier (`1500/5500/10000`) regularized Bradley-Terry Elo (`Empire = 1000` ± 95% CI) with `Pirate` and `Mechanoid` reference ticks, isolates `KillboxEvP` into an independent breach/toxicity board, computes 4-quadrant/variance/RPS/weapon×Elo extensions, and exports decoupled JSONs under `report/data/*.json` alongside `modScores` (`Empire = 100`) and `mismatchAudit`.
5. Present clickable links to `report\dashboard.html`, `report\diagnosis.md`, and `report\charts\*.png`.
6. **Mandatory Balance-Review Checklist (from Endgame Player Validation)**:
   - Compare **Normal (×1.0) vs Legendary (×1.5)** quality scaling (catches AP threshold jumps, AP overflow on 100%+ AP guns, and accuracy saturation at ≥67% long accuracy).
   - Check **Fixed Engagement Lines (30-tile standard & 35-tile anti-Minigun threshold, out-of-range = 0)** alongside optimal-range DPS, and evaluate high-skill shooters (20–30 skill) so short-range guns are not over-ranked.
   - Always inspect **cycle structure**: full cycle vs 0-aim cycle (`cooldown + burstSpan` floor — catches long-cooldown snipers), **first-volley Alpha**, **early 3s–5s ramp window** (catches slow-stacking weapons), **100%-hit ceiling DPS** (for spray/stray-bullet guns), and **single-hit armor penetration thresholds** (e.g., low-damage headshot-lock vs 120% Cataphract helmet).
   - Audit **Cost / Tech-Tier / Role Mismatches** against same-role vanilla benchmarks (`Gun_ChainShotgun`, `Gun_AssaultRifle`, `Gun_Minigun`, `Gun_SniperRifle`, `Gun_ChargeRifle`, `Gun_ChargeLance`) to catch expensive-but-underperforming sidearms/shotguns, endgame weapons reduced to toys, or team-buff guns becoming default mass-issue picks.
   - Evaluate non-combat support units (shield projectors, radar/aura units) via **1500/5500/10000 Arena WN8** and **R4-B KillboxEvP** rather than solo shooting range DPS.
