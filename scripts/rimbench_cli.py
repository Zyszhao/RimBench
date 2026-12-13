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

RIMWORLD_DIR = r"e:\SteamLibrary\steamapps\common\RimWorld"
RIMWORLD_EXE = os.path.join(RIMWORLD_DIR, "RimWorld.exe")
if not os.path.isfile(RIMWORLD_EXE):
    RIMWORLD_EXE = os.path.join(RIMWORLD_DIR, "RimWorldWin64.exe")
SAVE_ROOT = os.path.expandvars(r"%USERPROFILE%\AppData\LocalLow\Ludeon Studios\RimWorld by Ludeon Studios")
MODS_CONFIG = os.path.join(SAVE_ROOT, "Config", "ModsConfig.xml")
_SCRIPT_PARENT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MOD_ROOT = _SCRIPT_PARENT if os.path.isfile(os.path.join(_SCRIPT_PARENT, "About", "About.xml")) else r"e:\SteamLibrary\steamapps\common\RimWorld\Mods\RimBench"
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
            "Enabled": args.preset in ("full", "arena-only"),
            "PointTiers": args.tiers or [1500, 5500, 10000],
            "Terrains": ["OpenField", "MidCover"],
            "RoundsVsModded": args.rounds_modded,
            "RoundsVsVanillaBaseline": args.rounds_vanilla,
            "MaxMatchTicks": args.max_match_ticks,
            "SubjectFactions": args.factions or [],
            "VanillaBaselineFactions": ["Pirate", "Empire", "Mechanoid"],
            "CompareFactions": args.compare_factions or [],
            "IncludeKillboxEvP": True,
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
        spec["ArenaSuite"]["IncludeKillboxEvP"] = True
        spec["ArenaSuite"]["KillboxEvPRounds"] = 1
    return spec

def main():
    ap = argparse.ArgumentParser(description="RimBench Unattended CLI / Hot-Inbox Runner")
    ap.add_argument("--preset", choices=["full", "quick", "fidelity", "prescan-only", "smoke", "range-only", "arena-only"], default="full")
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
    ap.add_argument("--no-custom-strategy-worker", action="store_true", help="Do not invoke RaidStrategyWorker MakeLords/SpawnThreats for explicit custom strategies")
    ap.add_argument("--no-events", action="store_true")
    ap.add_argument("--no-fixed-lines", action="store_true")
    ap.add_argument("--no-resume", action="store_true")
    ap.add_argument("--skip-fidelity", action="store_true")
    ap.add_argument("--skip-static", action="store_true")
    ap.add_argument("--skip-analyze", action="store_true")
    ap.add_argument("--fallback-1x", action="store_true")
    ap.add_argument("--no-auto-quit", action="store_true")
    ap.add_argument("--no-mute", action="store_true", help="Do not mute RimWorld audio during benchmark launch")
    ap.add_argument("--enable-mod", action="store_true", help="Automatically add zyszhao.rimbench to ModsConfig.xml if missing")
    ap.add_argument("--data-dir", default=None, help="Override RimBench BenchData root directory (defaults to <ModRoot>/BenchData)")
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
    else:
        spec = build_job_spec(args)

    job_id = spec["JobId"]
    out_dir = os.path.join(OUTBOX_DIR, job_id)
    os.makedirs(out_dir, exist_ok=True)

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
    print(f"[RimBench CLI] Launching unattended RimWorld (muted={not args.no_mute}): {' '.join(cmd)}")
    proc = subprocess.run(cmd)
    print(f"[RimBench CLI] RimWorld exited with code {proc.returncode}. Output dir: {out_dir}")

    if not args.skip_analyze:
        analyze_script = os.path.join(os.path.dirname(__file__), "rimbench_analyze.py")
        if os.path.isfile(analyze_script):
            print(f"[RimBench CLI] Running Stage 4 analysis, charts, and anomaly reverse-solver...")
            subprocess.run([sys.executable, analyze_script, "--outbox", out_dir], check=False)

if __name__ == "__main__":
    main()
