#!/usr/bin/env python3
"""
RimBench CLI Launcher & Job Builder.
Supports:
  1. Generating standardized job JSONs (full / quick / fidelity / prescan-only / range-only / arena-only)
  2. Launching from external custom --spec-file JSONs (e.g. 1500/5500/10000 All-Pairs batches)
  3. Unattended CLI execution: RimWorld.exe -quicktest -rimbench-job="<job.json>" -rimbench-mute
  4. Hot inbox drop (when RimWorld is already open)
  5. Checking/enabling zyszhao.rimbench in ModsConfig.xml safely (with backup)
"""
import os
import sys
import json
import shutil
import argparse
import subprocess
import xml.etree.ElementTree as ET
from datetime import datetime

_SCRIPT_PARENT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_IN_MOD_DIR = os.path.isfile(os.path.join(_SCRIPT_PARENT, "About", "About.xml"))
MOD_ROOT = _SCRIPT_PARENT if _IN_MOD_DIR else r"e:\SteamLibrary\steamapps\common\RimWorld\Mods\RimBench"
_CANDIDATE_RW = os.path.dirname(os.path.dirname(_SCRIPT_PARENT)) if (_IN_MOD_DIR and os.path.basename(os.path.dirname(_SCRIPT_PARENT)).lower() == "mods") else ""
RIMWORLD_DIR = _CANDIDATE_RW if (_CANDIDATE_RW and (os.path.isfile(os.path.join(_CANDIDATE_RW, "RimWorld.exe")) or os.path.isfile(os.path.join(_CANDIDATE_RW, "RimWorldWin64.exe")))) else r"e:\SteamLibrary\steamapps\common\RimWorld"
RIMWORLD_EXE = os.path.join(RIMWORLD_DIR, "RimWorld.exe")
if not os.path.isfile(RIMWORLD_EXE):
    RIMWORLD_EXE = os.path.join(RIMWORLD_DIR, "RimWorldWin64.exe")
SAVE_ROOT = os.path.expandvars(r"%USERPROFILE%\AppData\LocalLow\Ludeon Studios\RimWorld by Ludeon Studios")
MODS_CONFIG = os.path.join(SAVE_ROOT, "Config", "ModsConfig.xml")
BENCH_ROOT = os.path.join(MOD_ROOT, "BenchData")
INBOX_DIR = os.path.join(BENCH_ROOT, "inbox")
OUTBOX_DIR = os.path.join(BENCH_ROOT, "outbox")
STATUS_FILE = os.path.join(BENCH_ROOT, "status.json")

def ensure_rimbench_enabled(auto_enable=False):
    tree = ET.parse(MODS_CONFIG)
    root = tree.getroot()
    am = root.find("activeMods")
    mods = [li.text.strip().lower() for li in am.findall("li") if li.text]
    if "zyszhao.rimbench" in mods:
        return True
    if not auto_enable:
        print("WARN: 'zyszhao.rimbench' is NOT enabled in ModsConfig.xml. Pass --enable-mod to add it safely.", file=sys.stderr)
        return False
    backup = MODS_CONFIG + ".rimbench.bak"
    if not os.path.exists(backup):
        shutil.copy2(MODS_CONFIG, backup)
    li = ET.SubElement(am, "li")
    li.text = "zyszhao.rimbench"
    ET.indent(tree, space="  ")
    tree.write(MODS_CONFIG, encoding="utf-8", xml_declaration=True)
    print("Added 'zyszhao.rimbench' to ModsConfig.xml (backup saved).")
    return True

def build_job_spec(args):
    job_id = args.job_id or f"rimbench_{args.preset}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    spec = {
        "JobId": job_id,
        "Seed": args.seed,
        "AutoQuit": not args.no_auto_quit,
        "TicksPerFrameBudgetMs": args.budget_ms,
        "RunPreMechanicsScan": True,
        "RunFidelityCheck": not args.skip_fidelity,
        "ResumeFromExistingCsv": not args.no_resume,
        "FlattenEntireMap": not args.no_flatten_map,
        "MaxTrialsPerSession": max(0, int(args.session_trials or 0)),
        "SuppressVisualEffects": not args.keep_vfx,
        "IgnoreIdeologyEffects": not args.keep_ideo,
        "FidelitySpec": {
            "TestWeaponDef": "Gun_AssaultRifle",
            "SecondaryWeaponDef": "Rukaya_LaserRifle",
            "RangeTicks": 1800,
            "ArenaPoints": 1500,
            "ArenaMaxTicks": 4800,
            "MaxAcceptableDriftPercent": 2.0,
            "FallbackToNormalSpeedOnDrift": args.fallback_1x
        },
        "RangeSuite": {
            "Enabled": args.preset in ("full", "quick", "range-only"),
            "TargetModPackageIds": args.mods or ([] if args.preset != "quick" else ["ludeon.rimworld", "zyszhao.rukayarace.dev"]),
            "TargetWeaponDefs": args.weapons or [],
            "IncludeMelee": True,
            "IncludeRanged": True,
            "IncludeActiveModes": True,
            "ShooterSkill": args.shooter_skill,
            "ExtraShooterSkills": [15],
            "WeaponQuality": args.quality,
            "Profiles": ["Baseline", "GunSpecialist", "HyperSpeed", "HyperSpeedDarkCentipede"],
            "Scenarios": ["R1_Standard", "R2_Swarm", "R2_LinePierce", "R3_ChargeTrack", "R4A_KillboxArc", "R4A_KillboxChoke"],
            "TrialTicks": args.trial_ticks,
            "KillboxTrialTicks": args.killbox_ticks,
            "MaxTargetsPerTrial": 48,
            "MaxWeaponsToRun": args.max_weapons,
            "WriteEventsJsonl": not args.no_events,
            "IncludeFixedLineChecks": not args.no_fixed_lines,
            "FixedLineQuality": "Legendary",
            "FixedLineSkill": 20
        },
        "ArenaSuite": {
            "Enabled": args.preset in ("full", "arena-only", "arena-10k-rr"),
            "PointTiers": args.tiers or [1500, 5500, 10000],
            "Terrains": args.terrains or ["OpenField", "MidCover"],
            "RoundsVsModded": args.rounds_modded,
            "RoundsVsVanillaBaseline": args.rounds_vanilla,
            "MaxMatchTicks": args.max_match_ticks,
            "SubjectFactions": args.factions or [],
            "VanillaBaselineFactions": ["Pirate", "Empire", "Mechanoid"],
            "ModdedPlusVanillaBaselinesOnly": bool(args.modded_plus_baselines),
            "CompareFactions": args.compare_factions or [],
            "IncludeKillboxEvP": bool(args.include_evp),
            "KillboxEvPRounds": args.evp_rounds,
            "SchedulingMode": args.sched_mode,
            "SecondaryFactions": [],
            "AnchorFactions": ["Empire", "Mechanoid", "Pirate"],
            "RoundsSecondaryVsAnchor": 2,
            "ExtraHighConfidenceFactions": ["Rukaya_BrokenStarCorps", "Rukaya_DrifterAlliance"],
            "RoundsHighConfidenceVsVanilla": 10,
            "SquadSpawnSpacing": args.squad_spacing,
            "OpenFieldHalfSeparation": args.open_half_sep,
            "MidCoverHalfSeparation": args.mid_half_sep,
            "FactionRaidStrategies": {
                kv.split("=", 1)[0].strip(): kv.split("=", 1)[1].strip()
                for kv in (args.raid_strategy or [])
                if "=" in kv
            },
            "FactionPawnGroups": {
                kv.split("=", 1)[0].strip(): kv.split("=", 1)[1].strip()
                for kv in (args.raid_group or [])
                if "=" in kv
            },
            "ExecuteCustomRaidStrategyWorker": not args.no_custom_strategy_worker
        }
    }
    if args.preset in ("fidelity", "prescan-only"):
        spec["RunFidelityCheck"] = not args.skip_fidelity
        spec["FidelitySpec"]["RangeTicks"] = 900
        spec["FidelitySpec"]["ArenaMaxTicks"] = 2400
        spec["RangeSuite"]["Enabled"] = False
        spec["ArenaSuite"]["Enabled"] = False
    elif args.preset == "smoke":
        spec["RunFidelityCheck"] = True
        spec["FidelitySpec"]["RangeTicks"] = 900
        spec["FidelitySpec"]["ArenaMaxTicks"] = 2400
        spec["RangeSuite"]["Enabled"] = True
        spec["RangeSuite"]["TargetModPackageIds"] = []
        spec["RangeSuite"]["TargetWeaponDefs"] = [
            "Gun_AssaultRifle", "Gun_Minigun", "Gun_BeamRepeater",
            "Rukaya_AssaultRifle", "Rukaya_LaserRifle", "Rukaya_SmartRevolver",
            "Kiiro_PTWeapon_SniperRifle"
        ]
        spec["RangeSuite"]["Scenarios"] = ["R1_Standard", "R2_Swarm", "R4A_KillboxArc"]
        spec["RangeSuite"]["TrialTicks"] = 900
        spec["RangeSuite"]["KillboxTrialTicks"] = 2400
        spec["ArenaSuite"]["Enabled"] = True
        spec["ArenaSuite"]["PointTiers"] = [1500]
        spec["ArenaSuite"]["Terrains"] = ["OpenField"]
        spec["ArenaSuite"]["RoundsVsVanillaBaseline"] = 1
        spec["ArenaSuite"]["RoundsVsModded"] = 0
        spec["ArenaSuite"]["SubjectFactions"] = ["Rukaya_DrifterAlliance"]
        spec["ArenaSuite"]["VanillaBaselineFactions"] = ["Pirate"]
        spec["ArenaSuite"]["CompareFactions"] = []
        spec["ArenaSuite"]["IncludeKillboxEvP"] = bool(args.include_evp)
        spec["ArenaSuite"]["KillboxEvPRounds"] = 1
    elif args.preset == "arena-10k-rr":
        spec["RunPreMechanicsScan"] = True
        spec["RunFidelityCheck"] = False
        spec["RangeSuite"]["Enabled"] = False
        spec["ArenaSuite"]["Enabled"] = True
        spec["ArenaSuite"]["PointTiers"] = args.tiers or [10000]
        spec["ArenaSuite"]["Terrains"] = args.terrains or ["MidCover"]
        spec["ArenaSuite"]["SchedulingMode"] = "AllPairs"
        spec["ArenaSuite"]["ModdedPlusVanillaBaselinesOnly"] = True
        spec["ArenaSuite"]["SubjectFactions"] = args.factions or []
        spec["ArenaSuite"]["VanillaBaselineFactions"] = ["Pirate", "Empire", "Mechanoid"]
        spec["ArenaSuite"]["RoundsVsModded"] = 1
        spec["ArenaSuite"]["RoundsVsVanillaBaseline"] = 1
        spec["ArenaSuite"]["RoundsHighConfidenceVsVanilla"] = 1
        spec["ArenaSuite"]["ExtraHighConfidenceFactions"] = []
        spec["ArenaSuite"]["IncludeKillboxEvP"] = bool(args.include_evp)
    return spec

def main():
    ap = argparse.ArgumentParser(description="RimBench Unattended CLI / Hot-Inbox Runner")
    ap.add_argument("--preset", choices=["full", "quick", "fidelity", "prescan-only", "smoke", "range-only", "arena-only", "arena-10k-rr"], default="full")
    ap.add_argument("--mode", choices=["cli", "hot", "write-only"], default="cli", help="cli=auto-launch RimWorld -quicktest; hot=drop into inbox; write-only=save JSON only")
    ap.add_argument("--spec-file", default=None, help="Load custom job spec JSON instead of building from flags")
    ap.add_argument("--job-id", default=None)
    ap.add_argument("--seed", type=int, default=20261208)
    ap.add_argument("--budget-ms", type=int, default=150)
    ap.add_argument("--mods", nargs="*", default=None)
    ap.add_argument("--weapons", nargs="*", default=None)
    ap.add_argument("--factions", nargs="*", default=None)
    ap.add_argument("--compare-factions", nargs="*", default=None)
    ap.add_argument("--tiers", nargs="*", type=int, default=None)
    ap.add_argument("--terrains", nargs="*", default=None, help="Override ArenaSuite Terrains (e.g. MidCover)")
    ap.add_argument("--modded-plus-baselines", action="store_true", help="Restrict auto SubjectFactions to all third-party mod factions + Pirate/Empire/Mechanoid")
    ap.add_argument("--include-evp", action="store_true", help="Enable R4-B KillboxEvP breach tests (disabled by default)")
    ap.add_argument("--sched-mode", default="AllPairs", choices=["AllPairs", "Anchor", "Legacy"])
    ap.add_argument("--quality", default="Normal")
    ap.add_argument("--shooter-skill", type=int, default=10)
    ap.add_argument("--trial-ticks", type=int, default=1200)
    ap.add_argument("--killbox-ticks", type=int, default=2700)
    ap.add_argument("--max-match-ticks", type=int, default=6000)
    ap.add_argument("--max-weapons", type=int, default=0)
    ap.add_argument("--rounds-modded", type=int, default=1)
    ap.add_argument("--rounds-vanilla", type=int, default=3)
    ap.add_argument("--evp-rounds", type=int, default=2)
    ap.add_argument("--squad-spacing", type=int, default=3, help="Tile spacing between pawns in Arena spawn grid (default: 3)")
    ap.add_argument("--open-half-sep", type=int, default=28, help="OpenField half-separation from center (default: 28 -> 56 tiles)")
    ap.add_argument("--mid-half-sep", type=int, default=18, help="MidCover half-separation from center (default: 18 -> 36 tiles)")
    ap.add_argument("--raid-strategy", nargs="*", default=None, help="Explicit faction=RaidStrategyDef pairs (e.g. Rukaya_BrokenStarCorps=Rukaya_ImmediateAttackAirSupport)")
    ap.add_argument("--raid-group", nargs="*", default=None, help="Explicit faction=GroupSelector pairs to lock a Combat PawnGroupMaker (e.g. Kiiro_Faction=2, Kiiro_Faction=Kiiro_SCS, Milira_Faction=Milian_Mechanoid_RookIV+Milian_Mechanoid_BishopII; also supports inline FactionDef#Selector in --factions)")
    ap.add_argument("--no-custom-strategy-worker", action="store_true", help="Do not invoke RaidStrategyWorker MakeLords/SpawnThreats for explicit custom strategies")
    ap.add_argument("--no-events", action="store_true")
    ap.add_argument("--no-fixed-lines", action="store_true")
    ap.add_argument("--no-resume", action="store_true")
    ap.add_argument("--session-trials", type=int, default=0, help="Auto-restart RimWorld cleanly after N completed trials per session and resume from CSV (0 = unlimited)")
    ap.add_argument("--no-flatten-map", action="store_true", help="Do not flatten the entire map to Concrete at unattended job start")
    ap.add_argument("--keep-vfx", action="store_true", help="Keep Fleck visual particles and default camera position instead of pseudo-headless suppression")
    ap.add_argument("--keep-ideo", action="store_true", help="Keep faction Ideology weapon/apparel/meme effects instead of suppressing them during benchmarks")
    ap.add_argument("--window-size", default=None, help="Optional RimWorld window size WxH (e.g. 640x480) to minimize rendering overhead")
    ap.add_argument("--skip-fidelity", action="store_true")
    ap.add_argument("--skip-static", action="store_true")
    ap.add_argument("--skip-analyze", action="store_true")
    ap.add_argument("--fallback-1x", action="store_true")
    ap.add_argument("--no-auto-quit", action="store_true")
    ap.add_argument("--no-mute", action="store_true", help="Do not mute RimWorld audio during benchmark launch")
    ap.add_argument("--enable-mod", action="store_true", help="Automatically add zyszhao.rimbench to ModsConfig.xml if missing")
    ap.add_argument("--data-dir", default=None, help="Override RimBench BenchData root directory (defaults to <ModRoot>/BenchData)")
    ap.add_argument("--lock-file", default=None, help="Path to mod_lock.json (defaults to <BENCH_ROOT>/mod_lock.json)")
    ap.add_argument("--auto-lock", action="store_true", help="Create/refresh mod_lock.json before launching")
    ap.add_argument("--allow-drift", action="store_true", help="Allow running even if active mods drifted from mod_lock.json")
    args = ap.parse_args()

    global BENCH_ROOT, INBOX_DIR, OUTBOX_DIR, STATUS_FILE
    if args.data_dir:
        BENCH_ROOT = os.path.abspath(args.data_dir)
        INBOX_DIR = os.path.join(BENCH_ROOT, "inbox")
        OUTBOX_DIR = os.path.join(BENCH_ROOT, "outbox")
        STATUS_FILE = os.path.join(BENCH_ROOT, "status.json")

    os.makedirs(INBOX_DIR, exist_ok=True)
    os.makedirs(OUTBOX_DIR, exist_ok=True)

    if args.spec_file:
        with open(args.spec_file, encoding="utf-8") as f:
            spec = json.load(f)
        if args.job_id:
            spec["JobId"] = args.job_id
        if args.session_trials and args.session_trials > 0:
            spec["MaxTrialsPerSession"] = int(args.session_trials)
        if args.no_flatten_map:
            spec["FlattenEntireMap"] = False
        if args.keep_vfx:
            spec["SuppressVisualEffects"] = False
        elif "SuppressVisualEffects" not in spec:
            spec["SuppressVisualEffects"] = True
        if args.keep_ideo:
            spec["IgnoreIdeologyEffects"] = False
        elif "IgnoreIdeologyEffects" not in spec:
            spec["IgnoreIdeologyEffects"] = True
    else:
        spec = build_job_spec(args)

    job_id = spec["JobId"]
    out_dir = os.path.join(OUTBOX_DIR, job_id)
    os.makedirs(out_dir, exist_ok=True)

    # Mod update-time lock gate
    import rimbench_lock
    lock_path = args.lock_file or os.path.join(BENCH_ROOT, "mod_lock.json")
    if args.auto_lock:
        snap = rimbench_lock.build_lock_snapshot(tag=job_id)
        rimbench_lock.save_lock_snapshot(snap, lock_path)
        print(f"[RimBench CLI] Auto-locked mods @ {snap['lockedAtLocal']} (#{snap['lockShortHash']}) -> {lock_path}")
    if os.path.isfile(lock_path):
        ok, report = rimbench_lock.verify_against_lock(lock_path)
        if not ok:
            rimbench_lock._print_diff_report(report)
            if not args.allow_drift:
                print("[RimBench CLI] ERROR: Active mods drifted from mod_lock.json. Pass --allow-drift or refresh lock with rimbench_lock.py lock.", file=sys.stderr)
                sys.exit(2)
            print("[RimBench CLI] WARN: Proceeding despite mod drift (--allow-drift).", file=sys.stderr)
        else:
            lm = report["lockMeta"]
            print(f"[RimBench CLI] Mod lock verified: {lm.get('lockedAtLocal')} (#{lm.get('lockShortHash')}, {lm.get('activeModCount')} mods)")
        shutil.copy2(lock_path, os.path.join(out_dir, "mod_lock.json"))

    if not args.skip_static:
        static_script = os.path.join(os.path.dirname(__file__), "rimbench_static.py")
        static_out = os.path.join(out_dir, "static_baseline.json")
        if not os.path.isfile(static_out):
            print(f"[RimBench CLI] Running Stage 1 static 4-profile scan -> {static_out}")
            subprocess.run([sys.executable, static_script, "--out", static_out], check=False)

    if args.mode == "hot":
        spec["AutoQuit"] = False
        job_path = os.path.join(INBOX_DIR, f"{job_id}.json")
    else:
        job_path = os.path.join(out_dir, "job_spec.json")

    with open(job_path, "w", encoding="utf-8") as f:
        json.dump(spec, f, ensure_ascii=False, indent=2)
    print(f"[RimBench CLI] Job spec written: {job_path}")

    if args.mode == "write-only":
        return

    ensure_rimbench_enabled(auto_enable=args.enable_mod)

    if args.mode == "hot":
        print(f"[RimBench CLI] Hot-dropped job into {job_path}. Open RimWorld map will pick it up within 1s.")
        return

    if not os.path.isfile(RIMWORLD_EXE):
        print(f"ERROR: RimWorld executable not found at {RIMWORLD_EXE}", file=sys.stderr)
        sys.exit(1)

    cmd = [RIMWORLD_EXE, "-quicktest", f"-rimbench-job={job_path}"]
    if args.data_dir:
        cmd.append(f"-rimbench-data-dir={BENCH_ROOT}")
    if not args.no_mute:
        cmd.append("-rimbench-mute")
    if args.window_size and "x" in args.window_size.lower():
        w_str, h_str = args.window_size.lower().split("x", 1)
        if w_str.isdigit() and h_str.isdigit():
            cmd.extend(["-screen-width", w_str, "-screen-height", h_str])

    launch_env = os.environ.copy()
    launch_env.setdefault("SteamAppId", "294100")
    launch_env.setdefault("SteamGameId", "294100")

    session_limit = int(spec.get("MaxTrialsPerSession") or 0)
    session_idx = 0
    while True:
        session_idx += 1
        tag = f" [session {session_idx}, limit={session_limit}]" if session_limit > 0 else ""
        print(f"[RimBench CLI] Launching unattended RimWorld{tag} (muted={not args.no_mute}): {' '.join(cmd)}")
        proc = subprocess.run(cmd, cwd=RIMWORLD_DIR, env=launch_env)
        print(f"[RimBench CLI] RimWorld exited with code {proc.returncode}. Output dir: {out_dir}")
        if proc.returncode != 0 or session_limit <= 0:
            break
        status_state = ""
        status_completed = 0
        try:
            with open(STATUS_FILE, encoding="utf-8") as sf:
                st = json.load(sf)
            status_state = str(st.get("State") or st.get("state") or "")
            status_completed = int(st.get("CompletedSteps") or st.get("completedSteps") or st.get("CompletedTrials") or st.get("Completed") or 0)
        except Exception as e:
            print(f"[RimBench CLI] WARN: Failed to read status.json after exit: {e}", file=sys.stderr)
            break
        if status_state != "paused_for_restart":
            break
        if status_completed <= 0:
            print("[RimBench CLI] WARN: paused_for_restart reported with 0 completed trials; stopping to prevent loop.", file=sys.stderr)
            break
        spec["ResumeFromExistingCsv"] = True
        with open(job_path, "w", encoding="utf-8") as f:
            json.dump(spec, f, ensure_ascii=False, indent=2)
        print(f"[RimBench CLI] Session {session_idx} completed {status_completed} trial(s); resuming next clean session...")

    if not args.skip_analyze:
        analyze_script = os.path.join(os.path.dirname(__file__), "rimbench_analyze.py")
        if os.path.isfile(analyze_script):
            print(f"[RimBench CLI] Running Stage 4 analysis, charts, and anomaly reverse-solver...")
            subprocess.run([sys.executable, analyze_script, "--outbox", out_dir], check=False)

if __name__ == "__main__":
    main()
