#!/usr/bin/env python3
"""
RimBench Stage 4: Regularized Bradley-Terry Static Elo Engine (Empire = 1000, 3-Tier Pool Isolation + 95% CI),
Independent KillboxEvP Scorer, 4-Quadrant Threat/Player Audit, High-Variance/Gacha Detector,
Weapon DPS x Elo Cross-Diagnosis, Non-Transitive RPS Counter Matrix, 10000pt Load Proxy,
Decoupled JSON Exporter (data/*.json), and SVG/HTML + PNG Chart Generator.
Supports single --outbox OR multi-batch --outboxes merging.
"""
import os
import sys
import csv
import html as html_lib
import json
import math
import argparse
import statistics
from datetime import datetime, timezone
from collections import defaultdict

import numpy as np

try:
    from PIL import Image, ImageDraw
    HAS_PIL = True
except ImportError:
    HAS_PIL = False

ELO_SCALE = 400.0 / math.log(10.0)


def read_json(path, default=None):
    if not path or not os.path.isfile(path):
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def read_csv(path):
    if not path or not os.path.isfile(path):
        return []
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def fval(row, k, default=0.0):
    try:
        return float(row.get(k, default) or default)
    except Exception:
        return default


def ival(row, k, default=0):
    try:
        return int(float(row.get(k, default) or default))
    except Exception:
        return default


def sigmoid(x):
    if x >= 0:
        z = math.exp(-min(x, 60.0))
        return 1.0 / (1.0 + z)
    z = math.exp(max(x, -60.0))
    return z / (1.0 + z)


def load_merged_outboxes(outbox_dirs):
    static_data = None
    mech_turret_data = None
    manifest = None
    fidelity = None
    range_seen = set()
    range_rows = []
    match_seen = set()
    arena_matches = []
    arena_pks = []
    skipped_4000_matches = 0
    skipped_4000_pks = 0

    for d in outbox_dirs:
        if not os.path.isdir(d):
            continue
        if static_data is None:
            sd = read_json(os.path.join(d, "static_baseline.json"))
            if sd and sd.get("weapons"):
                static_data = sd
        if mech_turret_data is None:
            mt = read_json(os.path.join(d, "mech_turret_static.json"))
            if mt and mt.get("weapons"):
                mech_turret_data = mt
        if manifest is None:
            mf = read_json(os.path.join(d, "mod_mechanics_manifest.json"))
            if mf and (mf.get("Mods") or mf.get("CombatFactions")):
                manifest = mf
        if fidelity is None:
            fd = read_json(os.path.join(d, "fidelity_check.json"))
            if fd and fd.get("Pairs"):
                fidelity = fd

        for r in read_csv(os.path.join(d, "range_results.csv")):
            tid = r.get("trial_id", "")
            if tid and tid in range_seen:
                continue
            if tid:
                range_seen.add(tid)
            range_rows.append(r)

        local_new_matches = set()
        for m in read_csv(os.path.join(d, "arena_matches.csv")):
            if ival(m, "points", 0) == 4000:
                skipped_4000_matches += 1
                continue
            mid = m.get("match_id", "")
            if mid and mid in match_seen:
                continue
            if mid:
                match_seen.add(mid)
                local_new_matches.add(mid)
            arena_matches.append(m)

        for pk in read_csv(os.path.join(d, "arena_pawnkinds.csv")):
            if ival(pk, "points", 0) == 4000:
                skipped_4000_pks += 1
                continue
            mid = pk.get("match_id", "")
            if not mid or mid in local_new_matches:
                arena_pks.append(pk)

    if skipped_4000_matches > 0 or skipped_4000_pks > 0:
        print(f"[RimBench Analyze] Discarded {skipped_4000_matches} legacy 4000pt matches and {skipped_4000_pks} pawnkind rows (4000pt replaced by 5500pt).")

    return (
        static_data or {"weapons": []},
        mech_turret_data or {"weapons": []},
        manifest or {},
        fidelity,
        range_rows,
        arena_matches,
        arena_pks,
    )


def fit_bradley_terry_mle(matches, anchor="Empire", prior_draws=0.5):
    """
    Fit regularized Bradley-Terry MLE via damped Newton-Raphson.
    Anchor faction is locked at theta = 0 (Elo = 1000).
    Each non-anchor faction receives `prior_draws` virtual 50/50 draws against theta=0
    to prevent +/- inf divergence on 100%/0% win-rate or low-sample secondary factions.
    Returns (elos, ci95, stats_by_faction, theta_by_faction).
    """
    arena = [m for m in matches if m.get("mode", "Arena") == "Arena"]
    factions = sorted({m["faction_a"] for m in arena if m.get("faction_a")} | {m["faction_b"] for m in arena if m.get("faction_b")})
    if not factions:
        return {}, {}, {}, {}

    if anchor not in factions:
        anchor = factions[0]

    pair_wins = defaultdict(float)
    pair_games = defaultdict(int)
    f_stats = defaultdict(lambda: {"matches": 0, "wins": 0.0, "draws": 0, "losses": 0})

    for m in arena:
        fa, fb, w = m.get("faction_a", ""), m.get("faction_b", ""), m.get("winner", "")
        if not fa or not fb or fa == fb:
            continue
        pair_games[(fa, fb)] += 1
        pair_games[(fb, fa)] += 1
        f_stats[fa]["matches"] += 1
        f_stats[fb]["matches"] += 1
        if w == "TeamA":
            pair_wins[(fa, fb)] += 1.0
            f_stats[fa]["wins"] += 1.0
            f_stats[fb]["losses"] += 1
        elif w == "TeamB":
            pair_wins[(fb, fa)] += 1.0
            f_stats[fb]["wins"] += 1.0
            f_stats[fa]["losses"] += 1
        else:
            pair_wins[(fa, fb)] += 0.5
            pair_wins[(fb, fa)] += 0.5
            f_stats[fa]["wins"] += 0.5
            f_stats[fb]["wins"] += 0.5
            f_stats[fa]["draws"] += 1
            f_stats[fb]["draws"] += 1

    free = [f for f in factions if f != anchor]
    idx_map = {f: i for i, f in enumerate(free)}
    n = len(free)

    pair_list = []
    seen = set()
    for (fa, fb), g in pair_games.items():
        if (fb, fa) in seen or (fa, fb) in seen:
            continue
        seen.add((fa, fb))
        pair_list.append((fa, fb, g, pair_wins[(fa, fb)]))

    theta = np.zeros(n, dtype=np.float64)

    def eval_nll_grad_hess(th):
        nll = 0.0
        grad = np.zeros(n, dtype=np.float64)
        hess = np.zeros((n, n), dtype=np.float64)

        for fa, fb, g, wa in pair_list:
            ia = idx_map.get(fa, -1)
            ib = idx_map.get(fb, -1)
            ta = th[ia] if ia >= 0 else 0.0
            tb = th[ib] if ib >= 0 else 0.0
            diff = max(-30.0, min(30.0, ta - tb))
            p = sigmoid(diff)
            # nll += g * log(1 + exp(diff)) - wa * diff
            nll += g * math.log1p(math.exp(diff)) - wa * diff
            g_term = g * p - wa
            h_term = g * p * (1.0 - p)
            if ia >= 0:
                grad[ia] += g_term
                hess[ia, ia] += h_term
            if ib >= 0:
                grad[ib] -= g_term
                hess[ib, ib] += h_term
            if ia >= 0 and ib >= 0:
                hess[ia, ib] -= h_term
                hess[ib, ia] -= h_term

        # Weak symmetric tie prior vs anchor (theta = 0)
        if prior_draws > 0.0:
            w0 = 0.5 * prior_draws
            for i in range(n):
                ti = max(-30.0, min(30.0, th[i]))
                p0 = sigmoid(ti)
                nll += prior_draws * math.log1p(math.exp(ti)) - w0 * ti
                grad[i] += prior_draws * (p0 - 0.5)
                hess[i, i] += prior_draws * p0 * (1.0 - p0)

        return nll, grad, hess

    if n > 0:
        for _ in range(70):
            nll, grad, hess = eval_nll_grad_hess(theta)
            if float(np.max(np.abs(grad))) < 1e-9:
                break
            try:
                step = np.linalg.solve(hess + np.eye(n) * 1e-10, -grad)
            except np.linalg.LinAlgError:
                step = -np.linalg.pinv(hess) @ grad
            alpha = 1.0
            while alpha > 1e-4:
                cand = np.clip(theta + alpha * step, -12.0, 12.0)
                cand_nll, _, _ = eval_nll_grad_hess(cand)
                if cand_nll <= nll + 1e-9:
                    theta = cand
                    break
                alpha *= 0.5
            else:
                theta = np.clip(theta + 0.05 * step, -12.0, 12.0)

        _, _, hess = eval_nll_grad_hess(theta)
        try:
            cov = np.linalg.inv(hess + np.eye(n) * 1e-9)
        except np.linalg.LinAlgError:
            cov = np.linalg.pinv(hess)
    else:
        cov = np.zeros((0, 0), dtype=np.float64)

    elos = {anchor: 1000.0}
    ci95 = {anchor: 0.0}
    thetas = {anchor: 0.0}
    for f, i in idx_map.items():
        t = float(theta[i])
        se = math.sqrt(max(0.0, float(cov[i, i])))
        thetas[f] = t
        elos[f] = round(1000.0 + ELO_SCALE * t, 1)
        ci95[f] = round(1.96 * ELO_SCALE * se, 1)

    return elos, ci95, dict(f_stats), thetas


def compute_bt_and_extensions(matches, pk_rows, manifest, range_rows, static_map):
    """
    Strictly isolated per-tier BT Elo (1500/5500/10000) + Cross-tier Secondary BT Elo +
    independent KillboxEvP + Residuals + 4-Quadrant + Weapon x Elo + RPS Counters + 10000pt Load.
    """
    arena_matches = [m for m in matches if m.get("mode", "Arena") == "Arena"]
    evp_matches = [m for m in matches if m.get("mode") == "KillboxEvP"]
    tiers = sorted({ival(m, "points", 1500) for m in arena_matches})

    tier_bt = {}
    for pt in tiers:
        sub = [m for m in arena_matches if ival(m, "points", 1500) == pt]
        elos, ci95, stats, thetas = fit_bradley_terry_mle(sub, anchor="Empire", prior_draws=0.5)
        tier_bt[pt] = {"elos": elos, "ci95": ci95, "stats": stats, "thetas": thetas}

    pool_elos, pool_ci95, pool_stats, pool_thetas = fit_bradley_terry_mle(arena_matches, anchor="Empire", prior_draws=0.5)

    all_factions = sorted(pool_elos.keys())

    # Aggregate per-faction combat stats (points, damage, survival, pawn counts, ticks, residuals)
    fac_agg = defaultdict(lambda: {
        "matches": 0, "wins": 0.0, "pts_start": 0.0, "dmg": 0.0, "surv": 0.0,
        "pawns": 0, "instakills": 0, "limb_loss": 0, "bldg_dmg": 0.0, "ff_dmg": 0.0,
        "ticks": [], "log_loss_sum": 0.0, "brier_sum": 0.0, "upsets": 0,
        "matches_10000": 0, "pawns_10000": 0, "ticks_10000": 0,
    })

    pair_actual_wins = defaultdict(float)
    pair_games = defaultdict(int)
    pair_tier_wins = defaultdict(float)
    pair_tier_games = defaultdict(int)

    for m in arena_matches:
        pt = ival(m, "points", 1500)
        fa, fb, w = m.get("faction_a", ""), m.get("faction_b", ""), m.get("winner", "")
        if not fa or not fb or fa == fb:
            continue
        ticks = ival(m, "elapsed_ticks", 0)
        thetas = tier_bt[pt]["thetas"]
        pa = sigmoid(thetas.get(fa, 0.0) - thetas.get(fb, 0.0))
        pb = 1.0 - pa
        ya = 1.0 if w == "TeamA" else (0.0 if w == "TeamB" else 0.5)
        yb = 1.0 - ya

        pair_games[(fa, fb)] += 1
        pair_games[(fb, fa)] += 1
        pair_actual_wins[(fa, fb)] += ya
        pair_actual_wins[(fb, fa)] += yb
        pair_tier_games[(pt, fa, fb)] += 1
        pair_tier_games[(pt, fb, fa)] += 1
        pair_tier_wins[(pt, fa, fb)] += ya
        pair_tier_wins[(pt, fb, fa)] += yb

        for side, fdef, p_pred, y_obs in (("A", fa, pa, ya), ("B", fb, pb, yb)):
            st = fac_agg[fdef]
            st["matches"] += 1
            st["wins"] += y_obs
            st["pts_start"] += max(1.0, fval(m, "a_pts_start" if side == "A" else "b_pts_start", pt))
            st["dmg"] += fval(m, "a_dmg_dealt" if side == "A" else "b_dmg_dealt")
            st["surv"] += fval(m, "a_surv_ratio" if side == "A" else "b_surv_ratio")
            p_cnt = ival(m, "a_start" if side == "A" else "b_start")
            st["pawns"] += p_cnt
            st["instakills"] += ival(m, "a_instakills" if side == "A" else "b_instakills")
            st["limb_loss"] += ival(m, "b_limb_loss" if side == "A" else "a_limb_loss")
            st["bldg_dmg"] += fval(m, "a_bldg_dmg" if side == "A" else "b_bldg_dmg")
            st["ff_dmg"] += fval(m, "a_ff_dmg" if side == "A" else "b_ff_dmg")
            st["ticks"].append(ticks)
            p_clip = min(1.0 - 1e-6, max(1e-6, p_pred))
            st["log_loss_sum"] += -(y_obs * math.log(p_clip) + (1.0 - y_obs) * math.log(1.0 - p_clip))
            st["brier_sum"] += (y_obs - p_pred) ** 2
            if (y_obs == 1.0 and p_pred < 0.35) or (y_obs == 0.0 and p_pred > 0.65):
                st["upsets"] += 1
            if pt == 10000:
                st["matches_10000"] += 1
                st["pawns_10000"] += p_cnt
                st["ticks_10000"] += ticks

    # Per-faction PawnKind stats & weapon usage weighting from arena_pawnkinds.csv
    pk_agg = defaultdict(lambda: {
        "n": 0, "cp": 0.0, "faction": "", "race": "", "weapon": "",
        "dmg": 0.0, "derived": 0.0, "taken": 0.0, "downs": 0, "kills": 0,
        "instakills": 0, "surv": 0, "shots": 0, "hits": 0,
    })
    fac_cp_sum = defaultdict(float)
    fac_pk_cnt = defaultdict(int)
    fac_shots_10k = defaultdict(int)
    fac_wep_counts = defaultdict(lambda: defaultdict(int))

    for r in pk_rows:
        fdef = r.get("faction_def", "")
        pkdef = r.get("pawnkind_def", "")
        if not fdef or not pkdef:
            continue
        cp = fval(r, "combat_power", 100.0)
        wep = r.get("weapon_def", "") or ""
        pt = ival(r, "points", 1500)
        shots = ival(r, "shots_fired", 0)
        fac_cp_sum[fdef] += cp
        fac_pk_cnt[fdef] += 1
        if wep:
            fac_wep_counts[fdef][wep] += 1
        if pt == 10000 and not r.get("match_id", "").startswith("killbox_"):
            fac_shots_10k[fdef] += shots

        a = pk_agg[(fdef, pkdef)]
        a["n"] += 1
        a["cp"] = cp
        a["faction"] = fdef
        a["race"] = r.get("race_def", "")
        if wep and not a["weapon"]:
            a["weapon"] = wep
        a["dmg"] += fval(r, "direct_dmg") + fval(r, "derived_dmg")
        a["derived"] += fval(r, "derived_dmg")
        a["taken"] += fval(r, "dmg_taken")
        a["downs"] += ival(r, "downs_out")
        a["kills"] += ival(r, "kills_out")
        a["instakills"] += ival(r, "instakills_out")
        a["surv"] += ival(r, "survived")
        a["shots"] += shots
        a["hits"] += ival(r, "shots_hit")

    all_val_per_100 = []
    pk_summary = []
    for (fdef, pkdef), a in pk_agg.items():
        if a["n"] == 0 or a["cp"] <= 0:
            continue
        avg_dmg = a["dmg"] / a["n"]
        avg_ehp = a["taken"] / max(1, a["n"] - a["surv"]) if a["n"] > a["surv"] else a["taken"] / a["n"] * 1.5
        val_per_100 = (avg_dmg + 0.25 * avg_ehp + 40.0 * (a["downs"] / a["n"])) / (a["cp"] / 100.0)
        all_val_per_100.append(val_per_100)
        pk_summary.append({
            "faction": fdef,
            "pawnKind": pkdef,
            "race": a["race"],
            "sampleWeapon": a["weapon"],
            "samples": a["n"],
            "combatPower": a["cp"],
            "avgDmg": round(avg_dmg, 1),
            "avgTaken": round(a["taken"] / a["n"], 1),
            "derivedRatio": round(a["derived"] / max(1.0, a["dmg"]), 3),
            "avgDowns": round(a["downs"] / a["n"], 2),
            "avgKills": round(a["kills"] / a["n"], 2),
            "survRate": round(a["surv"] / a["n"], 3),
            "instakillsPerUnit": round(a["instakills"] / a["n"], 2),
            "valuePer100Pt": round(val_per_100, 1),
        })

    med_val = statistics.median(all_val_per_100) if all_val_per_100 else 100.0
    for p in pk_summary:
        ratio = p["valuePer100Pt"] / max(1.0, med_val)
        p["valueRatio"] = round(ratio, 2)
        p["suggestedCombatPower"] = int(round(p["combatPower"] * (ratio ** 0.7) / 5.0) * 5)

    # Live weapon DPS lookup (Normal R1_Standard Baseline Cataphract & HyperSpeedDarkCentipede Centipede)
    wep_live_base = {}
    wep_live_dark = {}
    for r in range_rows:
        dn = r.get("weapon_def", "")
        if not dn:
            continue
        dps = fval(r, "measured_dps")
        if r.get("scenario") == "R1_Standard" and r.get("profile") == "Baseline" and r.get("target_armor") == "Cataphract" and ival(r, "skill", 10) == 10 and ival(r, "target_cover", 0) == 0:
            if dps > wep_live_base.get(dn, -1.0):
                wep_live_base[dn] = dps
        elif r.get("scenario") == "R1_Standard" and r.get("profile") == "HyperSpeedDarkCentipede":
            if dps > wep_live_dark.get(dn, -1.0):
                wep_live_dark[dn] = dps

    # Build faction-to-mod metadata
    fac_to_mod = {}
    fac_labels = {}
    mod_names = {}
    for cf in manifest.get("CombatFactions", []):
        pid = (cf.get("PackageId") or "unknown").lower()
        fac_to_mod[cf["DefName"]] = pid
        fac_labels[cf["DefName"]] = cf.get("Label") or cf["DefName"]
        mod_names[pid] = cf.get("ModName") or pid
    for m in manifest.get("Mods", []):
        pid = (m.get("PackageId") or "").lower()
        if pid and pid not in mod_names:
            mod_names[pid] = m.get("ModName") or pid
    fac_to_mod.setdefault("Empire", "ludeon.rimworld.royalty")
    for vf in ("Pirate", "Mechanoid"):
        fac_to_mod.setdefault(vf, "ludeon.rimworld")

    # Independent KillboxEvP aggregation
    evp_agg = defaultdict(lambda: defaultdict(lambda: {"matches": 0, "breaches": 0, "def_loss_sum": 0.0, "instakills": 0, "bldg_dmg": 0.0, "ticks": 0}))
    evp_rows = []
    for m in evp_matches:
        fa = m.get("faction_a", "")
        pt = ival(m, "points", 1500)
        if not fa:
            continue
        e = evp_agg[fa][pt]
        e["matches"] += 1
        if m.get("winner") == "TeamA":
            e["breaches"] += 1
        e["def_loss_sum"] += max(0, ival(m, "b_start") - ival(m, "b_alive")) / max(1, ival(m, "b_start"))
        e["instakills"] += ival(m, "a_instakills")
        e["bldg_dmg"] += fval(m, "a_bldg_dmg")
        e["ticks"] += ival(m, "elapsed_ticks")

    evp_by_faction = {}
    for fa, tier_dict in sorted(evp_agg.items()):
        tot_m = sum(v["matches"] for v in tier_dict.values())
        tot_br = sum(v["breaches"] for v in tier_dict.values())
        avg_dl = sum(v["def_loss_sum"] for v in tier_dict.values()) / max(1, tot_m)
        avg_ik = sum(v["instakills"] for v in tier_dict.values()) / max(1, tot_m)
        avg_bd = sum(v["bldg_dmg"] for v in tier_dict.values()) / max(1, tot_m)
        avg_tk = sum(v["ticks"] for v in tier_dict.values()) / max(1, tot_m)
        tox = avg_ik + 0.5 * (avg_bd / 1000.0)
        br_rate = tot_br / max(1, tot_m)
        evp_idx = round(100.0 * (0.55 * (1.0 + br_rate) * max(0.2, avg_dl * 2.0) + 0.45 * min(3.5, avg_ik * 0.4 + avg_bd / 1500.0)), 1)
        row = {
            "faction": fa,
            "pid": fac_to_mod.get(fa, "unknown"),
            "modName": mod_names.get(fac_to_mod.get(fa, ""), fac_to_mod.get(fa, "")),
            "matches": tot_m,
            "breachRate": round(br_rate, 3),
            "avgDefLoss": round(avg_dl, 3),
            "avgInstakills": round(avg_ik, 2),
            "avgBldgDmg": round(avg_bd, 1),
            "avgTicks": round(avg_tk, 1),
            "evpToxicity": round(tox, 2),
            "evpRawScore": evp_idx,
            "byTier": {
                str(pt): {
                    "matches": v["matches"],
                    "breachRate": round(v["breaches"] / max(1, v["matches"]), 3),
                    "avgDefLoss": round(v["def_loss_sum"] / max(1, v["matches"]), 3),
                    "avgBldgDmg": round(v["bldg_dmg"] / max(1, v["matches"]), 1),
                } for pt, v in sorted(tier_dict.items())
            }
        }
        evp_rows.append(row)
        evp_by_faction[fa] = row

    emp_evp_raw = evp_by_faction.get("Empire", {}).get("evpRawScore", 100.0) or 100.0
    for row in evp_rows:
        row["evpEmpireIndex"] = 100.0 if row["faction"] == "Empire" else round(row["evpRawScore"] / emp_evp_raw * 100.0, 1)
    evp_rows.sort(key=lambda x: (-x["breachRate"], -x["evpEmpireIndex"], x["avgTicks"]))

    active_tiers = [pt for pt in (1500, 5500, 10000) if tier_bt.get(pt, {}).get("stats")]
    check_tiers = [pt for pt in (5500, 10000) if pt in active_tiers] or active_tiers

    # Assemble per-faction comprehensive BT Elo & Diagnostics
    faction_records = []
    for f in all_factions:
        st = fac_agg[f]
        m_cnt = max(1, st["matches"])
        t15 = tier_bt.get(1500, {})
        t55 = tier_bt.get(5500, {})
        t100 = tier_bt.get(10000, {})

        m15 = (t15.get("stats", {}).get(f) or {}).get("matches", 0)
        m55 = (t55.get("stats", {}).get(f) or {}).get("matches", 0)
        m100 = (t100.get("stats", {}).get(f) or {}).get("matches", 0)
        tier_m = {1500: m15, 5500: m55, 10000: m100}
        is_secondary = any(tier_m[pt] < 15 for pt in check_tiers) if check_tiers else True

        e15 = t15.get("elos", {}).get(f)
        c15 = t15.get("ci95", {}).get(f, 0.0)
        e55 = t55.get("elos", {}).get(f)
        c55 = t55.get("ci95", {}).get(f, 0.0)
        e100 = t100.get("elos", {}).get(f)
        c100 = t100.get("ci95", {}).get(f, 0.0)

        tier_vals = [(e, c) for e, c in ((e15, c15), (e55, c55), (e100, c100)) if e is not None]
        if not is_secondary and tier_vals:
            comp_elo = round(sum(e for e, _ in tier_vals) / len(tier_vals), 1)
            comp_ci95 = round(math.sqrt(sum(c ** 2 for _, c in tier_vals)) / len(tier_vals), 1)
        else:
            comp_elo = pool_elos.get(f, 1000.0)
            comp_ci95 = pool_ci95.get(f, 0.0)

        avg_cp = (fac_cp_sum[f] / fac_pk_cnt[f]) if fac_pk_cnt[f] > 0 else 100.0
        avg_pawns = st["pawns"] / m_cnt
        avg_dmg_pawn = st["dmg"] / max(1, st["pawns"])
        dmg_per_100 = st["dmg"] / max(0.01, st["pts_start"] / 100.0)
        surv_avg = st["surv"] / m_cnt
        win_rate = st["wins"] / m_cnt
        log_loss = st["log_loss_sum"] / m_cnt
        brier = st["brier_sum"] / m_cnt
        upset_rate = st["upsets"] / m_cnt
        ticks_list = st["ticks"] or [0]
        ticks_mean = statistics.mean(ticks_list)
        ticks_cv = (statistics.pstdev(ticks_list) / ticks_mean) if ticks_mean > 0 and len(ticks_list) > 1 else 0.0

        if upset_rate >= 0.20 or (log_loss >= 0.56 and ticks_cv >= 0.42):
            var_tag = "高波动/抽卡"
        elif upset_rate >= 0.13 or brier >= 0.20:
            var_tag = "偏科"
        else:
            var_tag = "稳健"

        # Equipped weapon DPS weighted by spawn count in arena_pawnkinds.csv
        wcounts = fac_wep_counts.get(f, {})
        tot_w = 0
        sum_wb = 0.0
        sum_wd = 0.0
        for wep, cnt in wcounts.items():
            wb = wep_live_base.get(wep)
            if wb is None and wep in static_map:
                wb = static_map[wep].get("p1_realCata")
            wd = wep_live_dark.get(wep)
            if wd is None and wep in static_map:
                wd = static_map[wep].get("p4_darkCentSingle")
            if wb is not None:
                sum_wb += wb * cnt
                sum_wd += (wd if wd is not None else wb) * cnt
                tot_w += cnt
        w_base_dps = round(sum_wb / tot_w, 2) if tot_w > 0 else 0.0
        w_dark_dps = round(sum_wd / tot_w, 2) if tot_w > 0 else 0.0

        m10k = max(1, st["matches_10000"])
        avg_pawns_10k = round(st["pawns_10000"] / m10k, 1) if st["matches_10000"] > 0 else 0.0
        avg_ticks_10k = round(st["ticks_10000"] / m10k, 1) if st["matches_10000"] > 0 else 0.0
        avg_shots_10k = round(fac_shots_10k[f] / m10k, 1) if st["matches_10000"] > 0 else 0.0

        tier_label = (
            "T0_严重超模" if comp_elo >= 1200 else
            "T1_明显偏强" if comp_elo >= 1080 else
            "T2_帝国基准带" if comp_elo >= 920 else
            "T3_偏弱受限" if comp_elo >= 800 else
            "T4_明显过弱"
        )

        pid = fac_to_mod.get(f, "unknown")
        faction_records.append({
            "faction": f,
            "label": fac_labels.get(f, f),
            "pid": pid,
            "modName": "原版帝国 (Empire基准)" if f == "Empire" else mod_names.get(pid, pid),
            "isSecondary": is_secondary,
            "matches": st["matches"],
            "matchesByTier": {"1500": m15, "5500": m55, "10000": m100},
            "winRate": round(win_rate, 3),
            "elo1500": e15, "ci1500": c15,
            "elo5500": e55, "ci5500": c55,
            "elo10000": e100, "ci10000": c100,
            "pooledElo": pool_elos.get(f, 1000.0), "pooledCi95": pool_ci95.get(f, 0.0),
            "compositeElo": comp_elo, "compositeCi95": comp_ci95,
            "tier": tier_label,
            "avgCombatPower": round(avg_cp, 1),
            "avgPawnsPerMatch": round(avg_pawns, 1),
            "avgDmgPerPawn": round(avg_dmg_pawn, 1),
            "dmgPer100Pt": round(dmg_per_100, 1),
            "survRatio": round(surv_avg, 3),
            "logLoss": round(log_loss, 3),
            "brierScore": round(brier, 3),
            "upsetRate": round(upset_rate, 3),
            "ticksMean": round(ticks_mean, 1),
            "ticksCv": round(ticks_cv, 3),
            "varianceTag": var_tag,
            "weightedWeaponBaseDps": w_base_dps,
            "weightedWeaponDarkDps": w_dark_dps,
            "avgPawns10000": avg_pawns_10k,
            "avgShots10000": avg_shots_10k,
            "avgTicks10000": avg_ticks_10k,
            "loadProxy10000": round(avg_pawns_10k * avg_ticks_10k / 1000.0, 1),
            "evpBreachRate": evp_by_faction.get(f, {}).get("breachRate"),
            "evpEmpireIndex": evp_by_faction.get(f, {}).get("evpEmpireIndex"),
        })

    # Assign 4-Quadrant & Weapon-vs-Elo tags using Primary faction medians
    prim = [r for r in faction_records if not r["isSecondary"]]
    med_cp = statistics.median([r["avgCombatPower"] for r in prim]) if prim else 100.0
    med_wb = statistics.median([r["weightedWeaponBaseDps"] for r in prim if r["weightedWeaponBaseDps"] > 0]) if any(r["weightedWeaponBaseDps"] > 0 for r in prim) else 5.0
    p75_wb = float(np.percentile([r["weightedWeaponBaseDps"] for r in prim if r["weightedWeaponBaseDps"] > 0], 75)) if any(r["weightedWeaponBaseDps"] > 0 for r in prim) else 8.0

    for r in faction_records:
        high_elo = r["compositeElo"] >= 1000.0
        high_cp = r["avgCombatPower"] >= med_cp
        if high_elo and high_cp:
            r["quadrant"] = "真·超模精英"
        elif high_elo and not high_cp:
            r["quadrant"] = "人海·低定价怪"
        elif not high_elo and high_cp:
            r["quadrant"] = "虚标精英·亏模贵族"
        else:
            r["quadrant"] = "纯杂鱼/偏弱群架"

        wb = r["weightedWeaponBaseDps"]
        if r["compositeElo"] >= 1080 and 0 < wb <= med_wb:
            r["weaponVsEloFlag"] = "机制/坦度/人海怪 (武器平庸但Elo极高)"
        elif r["compositeElo"] <= 950 and wb >= p75_wb:
            r["weaponVsEloFlag"] = "玻璃大炮/高定价/友伤怪 (武器强但Elo偏低)"
        else:
            r["weaponVsEloFlag"] = "常规匹配"

    faction_records.sort(key=lambda x: -x["compositeElo"])

    # Rock-Paper-Scissors non-transitive counter matrix (pooled across tiers with >= 3 games)
    rps_counters = []
    seen_rps = set()
    for (fa, fb), g in pair_games.items():
        if fa >= fb or g < 3:
            continue
        if (fa, fb) in seen_rps:
            continue
        seen_rps.add((fa, fb))
        actual_a = pair_actual_wins[(fa, fb)] / g
        pred_a = sigmoid(pool_thetas.get(fa, 0.0) - pool_thetas.get(fb, 0.0))
        res_a = actual_a - pred_a
        if abs(res_a) >= 0.30:
            if res_a > 0:
                winner_f, loser_f, act_w, pred_w, res = fa, fb, actual_a, pred_a, res_a
            else:
                winner_f, loser_f, act_w, pred_w, res = fb, fa, 1.0 - actual_a, 1.0 - pred_a, -res_a
            rps_counters.append({
                "counterFaction": winner_f,
                "targetFaction": loser_f,
                "games": g,
                "actualWinRate": round(act_w, 3),
                "btPredictedWinRate": round(pred_w, 3),
                "residual": round(res, 3),
            })
    rps_counters.sort(key=lambda x: (-x["residual"], -x["games"]))

    # Pairwise matchup summaries
    matchups = []
    seen_m = set()
    for (fa, fb), g in pair_games.items():
        if fa >= fb or (fa, fb) in seen_m:
            continue
        seen_m.add((fa, fb))
        act_a = pair_actual_wins[(fa, fb)] / g
        pred_a = sigmoid(pool_thetas.get(fa, 0.0) - pool_thetas.get(fb, 0.0))
        matchups.append({
            "factionA": fa,
            "factionB": fb,
            "games": g,
            "winsA": round(pair_actual_wins[(fa, fb)], 1),
            "winRateA": round(act_a, 3),
            "btPredA": round(pred_a, 3),
            "residualA": round(act_a - pred_a, 3),
        })
    matchups.sort(key=lambda x: (-x["games"], -abs(x["residualA"])))

    return {
        "factionRecords": faction_records,
        "tierBt": tier_bt,
        "pkSummary": pk_summary,
        "evpRows": evp_rows,
        "rpsCounters": rps_counters,
        "matchups": matchups,
        "medians": {"combatPower": round(med_cp, 1), "weaponBaseDps": round(med_wb, 2), "weaponP75BaseDps": round(p75_wb, 2)},
    }


def compute_mod_empire_scores_bt(manifest, bt_bundle, static_map, range_rows):
    """Aggregate per-mod Empire=100 composite scorecard built strictly on BT Elo + isolated EvP."""
    fac_records = bt_bundle["factionRecords"]
    mod_names = {}
    for m in manifest.get("Mods", []):
        pid = (m.get("PackageId") or "").lower()
        if pid:
            mod_names[pid] = m.get("ModName") or pid

    mod_wep_base = defaultdict(list)
    mod_wep_dark = defaultdict(list)
    for r in range_rows:
        pid = (r.get("mod_package_id") or "").lower()
        if not pid:
            continue
        dps = fval(r, "measured_dps")
        if r.get("scenario") == "R1_Standard" and r.get("profile") == "Baseline" and r.get("target_armor") == "Cataphract" and ival(r, "skill", 10) == 10 and ival(r, "target_cover", 0) == 0:
            mod_wep_base[pid].append(dps)
        elif r.get("scenario") == "R1_Standard" and r.get("profile") == "HyperSpeedDarkCentipede":
            mod_wep_dark[pid].append(dps)

    van_pids = [p for p in mod_wep_base if p.startswith("ludeon.rimworld")]
    van_base_ref = statistics.mean([max(mod_wep_base[p]) for p in van_pids if mod_wep_base[p]]) if van_pids else 6.0
    van_dark_ref = statistics.mean([max(mod_wep_dark[p]) for p in van_pids if mod_wep_dark.get(p)]) if any(mod_wep_dark.get(p) for p in van_pids) else 15.0

    mod_race_score = {}
    for m in manifest.get("Mods", []):
        pid = (m.get("PackageId") or "").lower()
        races = m.get("HumanlikeRaces", [])
        if not pid or not races:
            continue
        best = 100.0
        for rc in races:
            dn_l = (rc.get("DefName") or "").lower()
            if dn_l.startswith("corpse_") or dn_l.startswith("unnaturalcorpse_") or "dummy" in dn_l:
                continue
            ms = rc.get("MoveSpeed", 4.6) / 4.6
            aim = 1.0 / max(0.25, rc.get("AimingDelayFactor", 1.0))
            hp = min(5.0, rc.get("BaseHealthScale", 1.0))
            arm = 1.0 + 0.35 * min(2.0, rc.get("ArmorSharp", 0.0))
            sc = 100.0 * (0.30 * ms + 0.30 * aim + 0.20 * hp + 0.20 * arm)
            best = max(best, sc)
        mod_race_score[pid] = round(best, 1)

    mod_facs = defaultdict(list)
    for fr in fac_records:
        mod_facs[fr["pid"]].append(fr)

    scorecard = []
    for pid, flist in mod_facs.items():
        best_fr = max(flist, key=lambda x: x["compositeElo"])
        best_elo = best_fr["compositeElo"]
        # Map BT Elo relative to Empire=1000 onto an intuitive Empire=100 strength scale (Elo +400 = 10x odds; 100 * 10^((Elo-1000)/800) keeps scale bounded and readable)
        arena_emp = 100.0 * (10.0 ** ((best_elo - 1000.0) / 800.0))
        evp_vals = [fr["evpEmpireIndex"] for fr in flist if fr.get("evpEmpireIndex") is not None]
        evp_emp = max(evp_vals) if evp_vals else arena_emp

        w_base = (max(mod_wep_base[pid]) / max(0.5, van_base_ref) * 100.0) if mod_wep_base.get(pid) else 100.0
        w_dark = (max(mod_wep_dark[pid]) / max(0.5, van_dark_ref) * 100.0) if mod_wep_dark.get(pid) else 100.0
        w_score = 0.5 * min(350.0, w_base) + 0.5 * min(350.0, w_dark)
        race_sc = mod_race_score.get(pid, 100.0)

        comp = 0.50 * arena_emp + 0.20 * evp_emp + 0.20 * w_score + 0.10 * race_sc
        if pid == "ludeon.rimworld.royalty" or [fr["faction"] for fr in flist] == ["Empire"]:
            comp = 100.0
            arena_emp = 100.0
            evp_emp = 100.0

        tier = "T0_严重超模" if comp >= 150 else ("T1_明显偏强" if comp >= 120 else ("T2_帝国基准带" if comp >= 85 else ("T3_偏弱受限" if comp >= 60 else "T4_明显过弱")))
        scorecard.append({
            "pid": pid,
            "modName": "原版帝国 (Empire基准)" if pid == "ludeon.rimworld.royalty" else mod_names.get(pid, pid),
            "factions": [fr["faction"] for fr in flist],
            "bestFaction": best_fr["faction"],
            "bestElo": round(best_elo, 1),
            "bestEloCi95": best_fr["compositeCi95"],
            "arenaEmpireScore": round(arena_emp, 1),
            "evpEmpireScore": round(evp_emp, 1),
            "weaponScore": round(w_score, 1),
            "raceScore": round(race_sc, 1),
            "empireComposite": round(comp, 1),
            "tier": tier,
        })

    scorecard.sort(key=lambda x: -x["empireComposite"])
    return scorecard


def audit_design_mismatches(static_map):
    mismatches = []
    for dn, w in static_map.items():
        if w.get("isMelee"):
            continue
        cost = w.get("silverCostEst", 0.0)
        tier = w.get("techTier", "T2_Industrial")
        p1 = w.get("p1_realCata", 0.0)
        leg30 = (w.get("legendary") or {}).get("fixed30_s20", 0.0)
        rng = w.get("range", 0.0)

        if cost >= 700 and p1 < 4.0:
            mismatches.append({
                "type": "ExpensiveUnderperformer",
                "defName": dn,
                "label": w.get("label", dn),
                "modName": w.get("modName", ""),
                "detail": f"造价≈{cost:.0f}银 ({tier}), 但白板骑士DPS仅 {p1:.2f} (30格传奇={leg30:.2f}), 射程={rng:.0f}",
            })
        elif tier == "Endgame" and 0.0 < leg30 < 8.0 and p1 < 5.0:
            mismatches.append({
                "type": "EndgameToy",
                "defName": dn,
                "label": w.get("label", dn),
                "modName": w.get("modName", ""),
                "detail": f"终局阶位武器({cost:.0f}银), 30格传奇(20射术)DPS仅 {leg30:.2f} / 白板 {p1:.2f}",
            })
        elif 0 < cost <= 400 and (p1 >= 10.0 or w.get("p4_darkCentSingle", 0.0) >= 35.0):
            mismatches.append({
                "type": "CheapOverperformer",
                "defName": dn,
                "label": w.get("label", dn),
                "modName": w.get("modName", ""),
                "detail": f"低造价≈{cost:.0f}银 ({tier}), 白板DPS={p1:.2f}, 极速夜战蜈蚣={w.get('p4_darkCentSingle',0):.2f}",
            })
    return mismatches


def reverse_solve_anomalies(static_map, range_rows, pk_summary, fidelity_rep):
    anomalies = []

    if fidelity_rep and not fidelity_rep.get("Passed", True):
        anomalies.append({
            "severity": "CRITICAL",
            "category": "FastStepperFidelity",
            "subject": "FastStepper",
            "evidence": fidelity_rep.get("Summary", ""),
            "diagnosis": "1x 常规步进与 FastStepper 存在超过阈值的偏差，可能有模组在 Unity Update()/Time.deltaTime 中写了实时计时器。",
            "suggestion": "启用 --fallback-1x 降级步进，或排查日志中偏差最大的具体模组组件。"
        })

    by_wm = defaultdict(list)
    for r in range_rows:
        by_wm[(r["weapon_def"], r["mode"])].append(r)

    for (wdef, mode), rows in by_wm.items():
        st = static_map.get(wdef)
        r1_base_cata = [r for r in rows if r["scenario"] == "R1_Standard" and r["profile"] == "Baseline" and r["target_armor"] == "Cataphract" and ival(r, "skill", 10) == 10 and ival(r, "target_cover", 0) == 0]
        r1_base_s15 = [r for r in rows if r["scenario"] == "R1_Standard" and r["profile"] == "Baseline" and ival(r, "skill", 10) == 15]
        r1_dark_cent = [r for r in rows if r["scenario"] == "R1_Standard" and r["profile"] == "HyperSpeedDarkCentipede" and r["scenario"] == "R1_Standard"]
        r2_swarm_cent = [r for r in rows if r["scenario"] == "R2_Swarm" and r["profile"] == "HyperSpeedDarkCentipede"]
        kb_rows = [r for r in rows if r["scenario"].startswith("R4A_Killbox")]

        if r1_base_cata and st and mode == "Normal" and not st.get("isMelee"):
            r0 = r1_base_cata[0]
            live_dps = fval(r0, "measured_dps")
            theo_dps = max(0.1, float(st.get("p1_realCata", 1.0)))
            eta = live_dps / theo_dps
            vital_rate = fval(r0, "vital_hit_rate")
            total_d = max(1.0, fval(r0, "total_enemy_dmg"))
            derived_ratio = fval(r0, "derived_dmg") / total_d
            meas_cyc = fval(r0, "measured_cycle_sec")
            theo_cyc = float(st.get("cycleBase", 0.0))

            if eta > 1.35 or ival(r0, "instant_kills") >= 2:
                causes = []
                if vital_rate > 0.25 or ival(r0, "instant_kills") >= 2:
                    causes.append(f"要害/致命部位命中率异常高 ({vital_rate*100:.1f}%, 瞬间即死 {ival(r0,'instant_kills')} 次) -> 疑似隐藏锁头/锁心脏 C# 机制")
                if derived_ratio > 0.25:
                    causes.append(f"派生机制伤害占比达 {derived_ratio*100:.1f}% ({r0.get('top_damage_defs','')})")
                if meas_cyc > 0.1 and theo_cyc > 0.1 and (meas_cyc / theo_cyc) < 0.85:
                    causes.append(f"实测周期 {meas_cyc:.2f}s 明显短于 XML 理论 {theo_cyc:.2f}s -> 存在未建模的射速/冷却补丁")
                if not causes:
                    causes.append("实机输出显著高于纸面公式（可能为多弹丸/穿甲重写/暴击机制）")
                anomalies.append({
                    "severity": "HIGH",
                    "category": "HiddenMechanicOverperform",
                    "subject": f"{wdef}[{mode}]",
                    "evidence": f"实测DPS={live_dps:.2f} vs 静态理论={theo_dps:.2f} (兑现率 η={eta:.2f}x)",
                    "diagnosis": "；".join(causes),
                    "suggestion": "使用 decompiler MCP 核查该武器的自定义 Verb/Projectile/DamageWorker。"
                })
            elif eta < 0.65 and fval(r0, "shots_fired") > 0:
                causes = []
                if meas_cyc > 0.1 and theo_cyc > 0.1 and (meas_cyc / theo_cyc) > 1.20:
                    causes.append(f"实测周期 {meas_cyc:.2f}s 慢于理论 {theo_cyc:.2f}s")
                if fval(r0, "hit_rate") < 0.25:
                    causes.append(f"实测命中率仅 {fval(r0,'hit_rate')*100:.1f}%")
                if not causes:
                    causes.append("可能存在护甲穿透/自定义逻辑未生效或过量伤害浪费")
                anomalies.append({
                    "severity": "MEDIUM",
                    "category": "AssignmentUnderperform",
                    "subject": f"{wdef}[{mode}]",
                    "evidence": f"实测DPS={live_dps:.2f} vs 静态理论={theo_dps:.2f} (兑现率 η={eta:.2f}x)",
                    "diagnosis": "；".join(causes),
                    "suggestion": "检查该武器 XML 赋值、射程与自定义 C# 补丁是否按预期触发。"
                })

        if r1_base_s15 and r1_base_cata:
            s15 = r1_base_s15[0]
            s10 = r1_base_cata[0]
            if (ival(s15, "instant_kills") > ival(s10, "instant_kills") + 1) or (fval(s15, "vital_hit_rate") - fval(s10, "vital_hit_rate") > 0.20):
                anomalies.append({
                    "severity": "HIGH",
                    "category": "SkillScalingInstantKill",
                    "subject": f"{wdef}[{mode}]",
                    "evidence": f"10级要害率 {fval(s10,'vital_hit_rate')*100:.0f}%/即死{ival(s10,'instant_kills')} -> 15级要害率 {fval(s15,'vital_hit_rate')*100:.0f}%/即死{ival(s15,'instant_kills')}",
                    "diagnosis": "检测到随射击等级非线性暴涨的锁要害/即死机制。",
                    "suggestion": "不可仅凭 10 级 DPSA 评价，需按高射术实战 TTK 与 EvP 致死毒性单独限额。"
                })

        if r1_base_cata and r1_dark_cent:
            b_dps = max(0.1, fval(r1_base_cata[0], "measured_dps"))
            d_dps = fval(r1_dark_cent[0], "measured_dps")
            sw_dps = fval(r2_swarm_cent[0], "measured_dps") if r2_swarm_cent else d_dps
            ratio = d_dps / b_dps
            if ratio > 3.2 and d_dps > 14.0:
                anomalies.append({
                    "severity": "MEDIUM",
                    "category": "MetaEndgameInflation",
                    "subject": f"{wdef}[{mode}]",
                    "evidence": f"白板骑士DPS={b_dps:.2f} -> 极速夜战蜈蚣单靶={d_dps:.2f} (集群含流弹={sw_dps:.2f}, 膨胀 {ratio:.1f}x)",
                    "diagnosis": "预热占比高或基础精度偏低但在夜战+大体型下吃满命中，导致后期构筑输出暴涨。",
                    "suggestion": "如需防后期构筑崩盘，应将部分耗时从 warmupTime 转移至 RangedWeapon_Cooldown。"
                })

        for kr in kb_rows:
            tot = max(1.0, fval(kr, "total_enemy_dmg"))
            ff = fval(kr, "friendly_dmg")
            ff_ratio = ff / (tot + ff)
            if ff_ratio > 0.08 or ff > 80.0:
                anomalies.append({
                    "severity": "HIGH",
                    "category": "KillboxFriendlyFire",
                    "subject": f"{wdef}[{mode}] ({kr['scenario']})",
                    "evidence": f"友伤={ff:.1f} (占总输出 {ff_ratio*100:.1f}%), 建筑损毁={fval(kr,'building_dmg'):.1f}",
                    "diagnosis": "在标准 Killbox 阵型中极易误伤前排肉盾或拆毁己方掩体。",
                    "suggestion": "检查爆炸/电弧/破片是否缺少敌我过滤（HostileTo），或将其标注为野战专用。"
                })

    for (wdef, mode), rows in by_wm.items():
        if mode == "Normal":
            continue
        norm_rows = by_wm.get((wdef, "Normal"), [])
        a_r1 = [r for r in rows if r["scenario"] == "R1_Standard" and r["profile"] == "Baseline"]
        n_r1 = [r for r in norm_rows if r["scenario"] == "R1_Standard" and r["profile"] == "Baseline"]
        if a_r1 and n_r1:
            ad = fval(a_r1[0], "measured_dps")
            nd = fval(n_r1[0], "measured_dps")
            if abs(ad - nd) / max(0.5, nd) < 0.03 and a_r1[0].get("top_damage_defs") == n_r1[0].get("top_damage_defs"):
                anomalies.append({
                    "severity": "MEDIUM",
                    "category": "ActiveModeNoEffect",
                    "subject": f"{wdef}[{mode}]",
                    "evidence": f"常态DPS={nd:.2f} vs {mode} DPS={ad:.2f}",
                    "diagnosis": "多模式切换后在实机打靶中未产生可观测输出或伤害类型变化。",
                    "suggestion": "核查该武器的模式切换组件与弹药加载逻辑。"
                })

    for p in pk_summary:
        if p["samples"] < 3:
            continue
        if p["valueRatio"] > 1.55 or p["valueRatio"] < 0.55:
            anomalies.append({
                "severity": "HIGH" if p["valueRatio"] > 1.8 else "MEDIUM",
                "category": "CombatPowerMispricing",
                "subject": f"{p['faction']} / {p['pawnKind']}",
                "evidence": f"当前 combatPower={p['combatPower']:.0f}, 实测每百点价值比={p['valueRatio']:.2f}x (均伤 {p['avgDmg']:.0f}, 存活率 {p['survRate']*100:.0f}%)",
                "diagnosis": "该兵种在同分斗蛐蛐中的实际战场价值严重偏离其 combatPower 标价。",
                "suggestion": f"反向推算建议 combatPower ≈ {p['suggestedCombatPower']}（当前 {p['combatPower']:.0f}）。"
            })

    return anomalies


def export_decoupled_jsons(report_dir, outbox_dirs, fidelity, bt_bundle, mod_scores, static_data, mech_turret_data, range_rows, arena_matches):
    data_dir = os.path.join(report_dir, "data")
    os.makedirs(data_dir, exist_ok=True)

    meta = {
        "schemaVersion": "v1",
        "generatedUtc": datetime.now(timezone.utc).isoformat(),
        "anchorFaction": "Empire",
        "anchorElo": 1000,
        "scoringMethod": "Regularized Bradley-Terry MLE (0.5 virtual draws vs Empire=1000), strict 1500/5500/10000 tier pool isolation",
        "outboxDirs": outbox_dirs,
        "counts": {
            "rangeRows": len(range_rows),
            "arenaMatches": sum(1 for m in arena_matches if m.get("mode", "Arena") == "Arena"),
            "evpMatches": sum(1 for m in arena_matches if m.get("mode") == "KillboxEvP"),
            "primaryFactions": sum(1 for r in bt_bundle["factionRecords"] if not r["isSecondary"]),
            "secondaryFactions": sum(1 for r in bt_bundle["factionRecords"] if r["isSecondary"]),
            "staticPrimaryWeapons": len(static_data.get("weapons", [])),
            "staticMechTurretWeapons": len(mech_turret_data.get("weapons", [])),
        },
        "fidelity": fidelity,
        "medians": bt_bundle["medians"],
    }
    with open(os.path.join(data_dir, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)

    with open(os.path.join(data_dir, "factions.json"), "w", encoding="utf-8") as f:
        json.dump({"factions": bt_bundle["factionRecords"], "modScores": mod_scores}, f, ensure_ascii=False, indent=2)

    with open(os.path.join(data_dir, "matchups.json"), "w", encoding="utf-8") as f:
        json.dump({"matchups": bt_bundle["matchups"], "rpsCounters": bt_bundle["rpsCounters"]}, f, ensure_ascii=False, indent=2)

    with open(os.path.join(data_dir, "evp.json"), "w", encoding="utf-8") as f:
        json.dump({"evp": bt_bundle["evpRows"]}, f, ensure_ascii=False, indent=2)

    with open(os.path.join(data_dir, "pawnkinds_summary.json"), "w", encoding="utf-8") as f:
        json.dump({"pawnKinds": bt_bundle["pkSummary"]}, f, ensure_ascii=False, indent=2)

    # Compact per-weapon summary merging static + live profiles
    live_by_w = defaultdict(dict)
    for r in range_rows:
        dn = r.get("weapon_def", "")
        if not dn:
            continue
        key = f"{r.get('quality','Normal')}|{r.get('profile')}|{r.get('scenario')}|{r.get('target_armor')}|s{r.get('skill','10')}|c{r.get('target_cover','0')}"
        dps = fval(r, "measured_dps")
        mode = r.get("mode", "Normal")
        cur = live_by_w[(dn, mode)]
        if key not in cur or dps > cur[key]["dps"]:
            cur[key] = {
                "dps": round(dps, 2),
                "hitRate": round(fval(r, "hit_rate"), 3),
                "vitalRate": round(fval(r, "vital_hit_rate"), 3),
                "instakills": ival(r, "instant_kills"),
                "dmg3s": round(fval(r, "dmg_first_3s"), 1),
                "dmg5s": round(fval(r, "dmg_first_5s"), 1),
                "volley": round(fval(r, "first_volley_dmg"), 1),
                "cyc": round(fval(r, "measured_cycle_sec"), 2),
            }

    static_map = {w["defName"]: w for w in static_data.get("weapons", [])}
    weapons_out = []
    for (dn, mode), live_metrics in live_by_w.items():
        st = static_map.get(dn, {})
        weapons_out.append({
            "defName": dn,
            "mode": mode,
            "pid": st.get("pid", ""),
            "modName": st.get("modName", ""),
            "label": st.get("label", dn),
            "isMelee": st.get("isMelee", False),
            "range": st.get("range", 0),
            "silverCostEst": st.get("silverCostEst", 0),
            "techTier": st.get("techTier", ""),
            "static": {
                "p1_realCata": st.get("p1_realCata"),
                "p4_darkCentSingle": st.get("p4_darkCentSingle"),
                "leg_fixed30_s20": (st.get("legendary") or {}).get("fixed30_s20"),
            } if st else None,
            "live": live_metrics,
        })
    with open(os.path.join(data_dir, "weapons.json"), "w", encoding="utf-8") as f:
        json.dump({
            "primaryWeapons": weapons_out,
            "mechTurretStatic": mech_turret_data.get("weapons", []),
        }, f, ensure_ascii=False, indent=2)


def svg_bar_chart(title, items, val_label, color="#3b82f6", width=820, height=340, top_n=18):
    if not items:
        return f"<div class='empty'>暂无 {html_lib.escape(title)} 数据</div>"
    top = items[:top_n]
    max_v = max(0.1, max(v for _, v in top))
    row_h = 22
    h = max(height, 55 + len(top) * row_h)
    left_pad = 240
    right_pad = 75
    bar_max_w = width - left_pad - right_pad
    lines = [f'<svg viewBox="0 0 {width} {h}" width="100%" class="chart-svg" style="max-width:{width}px;">']
    lines.append(f'<text x="16" y="28" class="svg-title" font-size="15" font-weight="700">{html_lib.escape(title)} ({html_lib.escape(val_label)})</text>')
    for i, (lbl, val) in enumerate(top):
        y = 46 + i * row_h
        bw = (val / max_v) * bar_max_w
        short_lbl = lbl if len(lbl) <= 28 else lbl[:27] + "…"
        lines.append(f'<text x="{left_pad - 8}" y="{y + 14}" class="svg-label" font-size="11.5" text-anchor="end">{html_lib.escape(short_lbl)}</text>')
        lines.append(f'<rect x="{left_pad}" y="{y + 2}" width="{bw:.1f}" height="15" rx="3" fill="{color}"/>')
        lines.append(f'<text x="{left_pad + bw + 6:.1f}" y="{y + 14}" class="svg-val" font-size="11.5">{val:.1f}</text>')
    lines.append("</svg>")
    return "\n".join(lines)


def _nice_ceil(val):
    if val <= 10.0:
        return 10.0
    if val <= 30.0:
        return float(math.ceil(val / 5.0) * 5)
    if val <= 120.0:
        return float(math.ceil(val / 10.0) * 10)
    return float(math.ceil(val / 25.0) * 25)


def _fmt_tick(v):
    if v >= 100 or abs(v - round(v)) < 1e-6:
        return f"{int(round(v))}"
    return f"{v:.1f}"


def _place_non_overlapping_labels(candidates, pad_l, pad_t, pw, ph, max_labels=12):
    placed_boxes = []
    svg_labels = []
    for cx, cy, lbl, col in candidates:
        short_lbl = lbl[:18]
        bw = len(short_lbl) * 6.0 + 6.0
        bh = 13.0
        # Try right, left, top-right, bottom-right offsets
        offsets = [
            (7.0, 4.0),
            (-bw - 5.0, 4.0),
            (7.0, -7.0),
            (7.0, 14.0),
        ]
        chosen = None
        for dx, dy in offsets:
            tx = cx + dx
            ty = cy + dy
            bx0 = tx
            by0 = ty - 10.0
            bx1 = bx0 + bw
            by1 = by0 + bh
            if bx0 < pad_l + 2 or bx1 > pad_l + pw - 2 or by0 < pad_t + 2 or by1 > pad_t + ph - 2:
                continue
            overlap = any(not (bx1 < ox0 or bx0 > ox1 or by1 < oy0 or by0 > oy1) for ox0, oy0, ox1, oy1 in placed_boxes)
            if not overlap:
                chosen = (tx, ty, bx0, by0, bx1, by1)
                break
        if chosen:
            tx, ty, bx0, by0, bx1, by1 = chosen
            placed_boxes.append((bx0, by0, bx1, by1))
            svg_labels.append(f'<text x="{tx:.1f}" y="{ty:.1f}" class="svg-anom-label" font-size="10" pointer-events="none">{html_lib.escape(short_lbl)}</text>')
            if len(svg_labels) >= max_labels:
                break
    return svg_labels


def svg_scatter_residual(points, width=820, height=400):
    if not points:
        return "<div class='empty'>暂无静态-实机散点对比数据</div>"
    xs = [max(0.0, float(x)) for _, x, _, _ in points]
    ys = [max(0.0, float(y)) for _, _, y, _ in points]
    p98_cap = _nice_ceil(max(float(np.percentile(xs, 98)), float(np.percentile(ys, 98))) * 1.15)
    raw_cap = _nice_ceil(max(1.0, max(max(xs), max(ys)) * 1.08))

    pad_l, pad_r, pad_t, pad_b = 64, 32, 42, 46
    pw, ph = width - pad_l - pad_r, height - pad_t - pad_b

    outliers = sorted(
        [(lbl, x, y, anom) for lbl, x, y, anom in points if x > p98_cap or y > p98_cap],
        key=lambda t: -max(t[1], t[2]),
    )

    def build_linear_svg(mode_title, cap, clamp_outliers):
        def sx(v): return pad_l + (min(cap, max(0.0, v)) / cap) * pw
        def sy(v): return pad_t + ph - (min(cap, max(0.0, v)) / cap) * ph
        lines = [f'<svg viewBox="0 0 {width} {height}" width="100%" class="chart-svg" style="max-width:{width}px;">']
        lines.append(f'<text x="16" y="25" class="svg-title" font-size="14" font-weight="700">{html_lib.escape(mode_title)}</text>')
        for i in range(5):
            tv = cap * i / 4.0
            gx, gy = sx(tv), sy(tv)
            if i > 0:
                lines.append(f'<line x1="{pad_l}" y1="{gy:.1f}" x2="{pad_l+pw}" y2="{gy:.1f}" class="svg-grid" stroke-width="1"/>')
                lines.append(f'<line x1="{gx:.1f}" y1="{pad_t}" x2="{gx:.1f}" y2="{pad_t+ph}" class="svg-grid" stroke-width="1"/>')
            lines.append(f'<text x="{gx:.1f}" y="{pad_t+ph+16}" class="svg-axis-text" font-size="10.5" text-anchor="middle">{_fmt_tick(tv)}</text>')
            lines.append(f'<text x="{pad_l-8}" y="{gy+3.5:.1f}" class="svg-axis-text" font-size="10.5" text-anchor="end">{_fmt_tick(tv)}</text>')
        lines.append(f'<line x1="{pad_l}" y1="{pad_t+ph}" x2="{pad_l+pw}" y2="{pad_t+ph}" class="svg-axis"/>')
        lines.append(f'<line x1="{pad_l}" y1="{pad_t}" x2="{pad_l}" y2="{pad_t+ph}" class="svg-axis"/>')
        # Reference lines: y = x and 0.65x / 1.35x tolerance band
        lines.append(f'<line x1="{sx(0):.1f}" y1="{sy(0):.1f}" x2="{sx(cap):.1f}" y2="{sy(cap):.1f}" class="svg-ref" stroke-dasharray="5,5"/>')
        x_hi_end = min(cap, cap / 1.35)
        lines.append(f'<line x1="{sx(0):.1f}" y1="{sy(0):.1f}" x2="{sx(x_hi_end):.1f}" y2="{sy(x_hi_end * 1.35):.1f}" class="svg-band" stroke-dasharray="3,4"/>')
        lines.append(f'<line x1="{sx(0):.1f}" y1="{sy(0):.1f}" x2="{sx(cap):.1f}" y2="{sy(cap * 0.65):.1f}" class="svg-band" stroke-dasharray="3,4"/>')

        label_candidates = []
        for lbl, x, y, anom in points:
            eta = y / max(0.1, x)
            tip = f"{lbl} | 理论={x:.2f} DPSA | 实测={y:.2f} DPS | η={eta:.2f}x"
            tip_esc = html_lib.escape(tip, quote=True)
            is_out = clamp_outliers and (x > cap or y > cap)
            cx, cy = sx(x), sy(y)
            if is_out:
                pts_poly = f"{cx:.1f},{cy-5.5:.1f} {cx+5.5:.1f},{cy:.1f} {cx:.1f},{cy+5.5:.1f} {cx-5.5:.1f},{cy:.1f}"
                lines.append(f'<polygon class="sc-pt sc-out" data-tip="{tip_esc}" points="{pts_poly}" fill="#f59e0b" stroke-width="1" opacity="0.95"><title>{tip_esc}</title></polygon>')
            else:
                col = "#ef4444" if anom else "#38bdf8"
                lines.append(f'<circle class="sc-pt" data-tip="{tip_esc}" cx="{cx:.1f}" cy="{cy:.1f}" r="4" fill="{col}" opacity="0.82"><title>{tip_esc}</title></circle>')
                if anom:
                    score = abs(y - x) + (8.0 if y > x else 0.0)
                    label_candidates.append((score, cx, cy, lbl, "#fca5a5"))

        label_candidates.sort(key=lambda t: -t[0])
        lines.extend(_place_non_overlapping_labels([(cx, cy, lbl, col) for _, cx, cy, lbl, col in label_candidates], pad_l, pad_t, pw, ph, max_labels=12))
        lines.append(f'<text x="{pad_l+pw/2:.1f}" y="{height-10}" class="svg-axis-text" font-size="11.5" text-anchor="middle">静态理论有效 DPSA</text>')
        lines.append(f'<text x="16" y="{pad_t+ph/2:.1f}" class="svg-axis-text" font-size="11.5" transform="rotate(-90 16 {pad_t+ph/2:.1f})" text-anchor="middle">实机实测 DPS</text>')
        lines.append("</svg>")
        return "\n".join(lines)

    def build_log_svg():
        max_real = max(10.0, max(max(xs), max(ys)))
        max_t = math.log1p(max_real) * 1.06
        def sx(v): return pad_l + (math.log1p(max(0.0, v)) / max_t) * pw
        def sy(v): return pad_t + ph - (math.log1p(max(0.0, v)) / max_t) * ph
        ticks = [t for t in (0, 1, 3, 10, 30, 100, 300, 1000) if math.log1p(t) <= max_t * 1.001]
        lines = [f'<svg viewBox="0 0 {width} {height}" width="100%" class="chart-svg" style="max-width:{width}px;">']
        lines.append('<text x="16" y="25" class="svg-title" font-size="14" font-weight="700">静态理论 eDPSA vs 实机实测 DPS 残差图（对数坐标 Log1p · 全量无遮挡）</text>')
        for tv in ticks:
            gx, gy = sx(tv), sy(tv)
            if tv > 0:
                lines.append(f'<line x1="{pad_l}" y1="{gy:.1f}" x2="{pad_l+pw}" y2="{gy:.1f}" class="svg-grid" stroke-width="1"/>')
                lines.append(f'<line x1="{gx:.1f}" y1="{pad_t}" x2="{gx:.1f}" y2="{pad_t+ph}" class="svg-grid" stroke-width="1"/>')
            lines.append(f'<text x="{gx:.1f}" y="{pad_t+ph+16}" class="svg-axis-text" font-size="10.5" text-anchor="middle">{tv}</text>')
            lines.append(f'<text x="{pad_l-8}" y="{gy+3.5:.1f}" class="svg-axis-text" font-size="10.5" text-anchor="end">{tv}</text>')
        lines.append(f'<line x1="{pad_l}" y1="{pad_t+ph}" x2="{pad_l+pw}" y2="{pad_t+ph}" class="svg-axis"/>')
        lines.append(f'<line x1="{pad_l}" y1="{pad_t}" x2="{pad_l}" y2="{pad_t+ph}" class="svg-axis"/>')
        lines.append(f'<line x1="{sx(0):.1f}" y1="{sy(0):.1f}" x2="{pad_l+pw:.1f}" y2="{pad_t:.1f}" class="svg-ref" stroke-dasharray="5,5"/>')

        # Tolerance curves y=1.35x & y=0.65x in log1p space
        hi_pts, lo_pts = [], []
        for k in range(25):
            tx = max_t * k / 24.0
            xv = math.expm1(tx)
            if math.log1p(xv * 1.35) <= max_t:
                hi_pts.append(f"{sx(xv):.1f},{sy(xv * 1.35):.1f}")
            lo_pts.append(f"{sx(xv):.1f},{sy(xv * 0.65):.1f}")
        if len(hi_pts) >= 2:
            lines.append(f'<polyline fill="none" class="svg-band" stroke-dasharray="3,4" points="{" ".join(hi_pts)}"/>')
        if len(lo_pts) >= 2:
            lines.append(f'<polyline fill="none" class="svg-band" stroke-dasharray="3,4" points="{" ".join(lo_pts)}"/>')

        label_candidates = []
        for lbl, x, y, anom in points:
            eta = y / max(0.1, x)
            tip = f"{lbl} | 理论={x:.2f} DPSA | 实测={y:.2f} DPS | η={eta:.2f}x"
            tip_esc = html_lib.escape(tip, quote=True)
            cx, cy = sx(x), sy(y)
            col = "#ef4444" if anom else "#38bdf8"
            lines.append(f'<circle class="sc-pt" data-tip="{tip_esc}" cx="{cx:.1f}" cy="{cy:.1f}" r="4" fill="{col}" opacity="0.82"><title>{tip_esc}</title></circle>')
            if anom:
                log_res = abs(math.log1p(y) - math.log1p(x))
                label_candidates.append((log_res, cx, cy, lbl, "#fca5a5"))

        label_candidates.sort(key=lambda t: -t[0])
        lines.extend(_place_non_overlapping_labels([(cx, cy, lbl, col) for _, cx, cy, lbl, col in label_candidates], pad_l, pad_t, pw, ph, max_labels=12))
        lines.append(f'<text x="{pad_l+pw/2:.1f}" y="{height-10}" class="svg-axis-text" font-size="11.5" text-anchor="middle">静态理论有效 DPSA (Log1p)</text>')
        lines.append(f'<text x="16" y="{pad_t+ph/2:.1f}" class="svg-axis-text" font-size="11.5" transform="rotate(-90 16 {pad_t+ph/2:.1f})" text-anchor="middle">实机实测 DPS (Log1p)</text>')
        lines.append("</svg>")
        return "\n".join(lines)

    focus_svg = build_linear_svg(f"静态理论 eDPSA vs 实机实测 DPS 残差图（聚焦主区间 0~{_fmt_tick(p98_cap)}，菱形=极值截断）", p98_cap, True)
    log_svg = build_log_svg()
    raw_svg = build_linear_svg(f"静态理论 eDPSA vs 实机实测 DPS 残差图（全量线性 0~{_fmt_tick(raw_cap)}）", raw_cap, False)

    outlier_chips = "".join(
        f"<span class='chip-out'><code>{html_lib.escape(lbl)}</code>: 理论 {x:.1f} → 实测 <b>{y:.1f}</b></span>"
        for lbl, x, y, _ in outliers[:16]
    )
    outlier_strip = (
        f"<div class='outlier-strip'><span class='outlier-title'>超出主区间极值点 ({len(outliers)} 项，已截断贴边为◆)：</span>{outlier_chips}</div>"
        if outliers else ""
    )

    return f"""
<div class="tab-bar">
  <button class="tab-btn active" onclick="switchScatter('focus', this)">聚焦主区间 (P98: 0~{_fmt_tick(p98_cap)})</button>
  <button class="tab-btn" onclick="switchScatter('log', this)">对数坐标 (Log1p)</button>
  <button class="tab-btn" onclick="switchScatter('raw', this)">全量线性 (0~{_fmt_tick(raw_cap)})</button>
</div>
<div id="sc-panel-focus" class="sc-panel">{focus_svg}{outlier_strip}</div>
<div id="sc-panel-log" class="sc-panel" style="display:none">{log_svg}</div>
<div id="sc-panel-raw" class="sc-panel" style="display:none">{raw_svg}</div>"""


def render_png_bar(path, title, items, color=(59, 130, 246), top_n=25):
    if not HAS_PIL or not items:
        return
    top = items[:top_n]
    w, row_h = 980, 28
    h = 70 + len(top) * row_h
    img = Image.new("RGB", (w, h), (15, 23, 42))
    draw = ImageDraw.Draw(img)
    draw.text((20, 18), title, fill=(248, 250, 252))
    max_v = max(0.1, max(v for _, v in top))
    left_pad, right_pad = 320, 95
    for i, (lbl, val) in enumerate(top):
        y = 55 + i * row_h
        bw = int((val / max_v) * (w - left_pad - right_pad))
        draw.text((16, y + 5), (lbl[:36] + ".." if len(lbl) > 38 else lbl), fill=(203, 213, 225))
        draw.rectangle([left_pad, y + 4, left_pad + max(2, bw), y + 19], fill=color)
        draw.text((left_pad + bw + 8, y + 5), f"{val:.1f}", fill=(241, 245, 249))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    img.save(path)


def generate_report(outbox_dirs, report_out_dir=None):
    base_dir = report_out_dir or os.path.join(outbox_dirs[0], "report")
    report_dir = base_dir if os.path.basename(base_dir) == "report" else os.path.join(base_dir, "report")
    charts_dir = os.path.join(report_dir, "charts")
    os.makedirs(charts_dir, exist_ok=True)

    static_data, mech_turret_data, manifest, fidelity, range_rows, arena_matches, arena_pks = load_merged_outboxes(outbox_dirs)
    static_map = {w["defName"]: w for w in static_data.get("weapons", [])}

    bt_bundle = compute_bt_and_extensions(arena_matches, arena_pks, manifest, range_rows, static_map)
    mod_scores = compute_mod_empire_scores_bt(manifest, bt_bundle, static_map, range_rows)
    mismatch_audit = audit_design_mismatches(static_map)
    anomalies = reverse_solve_anomalies(static_map, range_rows, bt_bundle["pkSummary"], fidelity)

    export_decoupled_jsons(report_dir, outbox_dirs, fidelity, bt_bundle, mod_scores, static_data, mech_turret_data, range_rows, arena_matches)

    with open(os.path.join(report_dir, "anomalies.json"), "w", encoding="utf-8") as f:
        json.dump({
            "anomalies": anomalies,
            "factions": bt_bundle["factionRecords"],
            "modScores": mod_scores,
            "evpSummary": bt_bundle["evpRows"],
            "pawnKinds": bt_bundle["pkSummary"],
            "rpsCounters": bt_bundle["rpsCounters"],
            "mismatchAudit": mismatch_audit,
        }, f, ensure_ascii=False, indent=2)

    base_board, dark_board, fixed30_board, scatter_pts = [], [], [], []
    for r in range_rows:
        lbl = f"{r['weapon_def']}[{r['mode']}]"
        dps = fval(r, "measured_dps")
        if r["scenario"] == "R1_Standard" and r["profile"] == "Baseline" and r["target_armor"] == "Cataphract" and ival(r, "skill", 10) == 10 and ival(r, "target_cover", 0) == 0:
            base_board.append((lbl, dps))
            st = static_map.get(r["weapon_def"])
            if st and r["mode"] == "Normal" and not st.get("isMelee"):
                th = float(st.get("p1_realCata", 0.0))
                is_anom = (dps / max(0.1, th) > 1.35) or (dps / max(0.1, th) < 0.65)
                scatter_pts.append((r["weapon_def"], th, dps, is_anom))
        elif r["scenario"] == "R1_Standard" and r["profile"] == "HyperSpeedDarkCentipede":
            dark_board.append((lbl, dps))
        elif r["scenario"] == "R1_Fixed30" and r["profile"] == "Baseline":
            fixed30_board.append((f"{lbl}({r['quality']})", dps))

    if not base_board and static_map:
        base_board = [(w["defName"], w["p1_realCata"]) for w in static_map.values()]
    if not dark_board and static_map:
        dark_board = [(w["defName"], w["p4_darkCentSingle"]) for w in static_map.values()]
    if not fixed30_board and static_map:
        fixed30_board = [(w["defName"], (w.get("legendary") or {}).get("fixed30_s20", 0.0)) for w in static_map.values() if not w.get("isMelee")]

    base_board.sort(key=lambda x: -x[1])
    dark_board.sort(key=lambda x: -x[1])
    fixed30_board.sort(key=lambda x: -x[1])

    prim_facs = [fr for fr in bt_bundle["factionRecords"] if not fr["isSecondary"]]
    sec_facs = [fr for fr in bt_bundle["factionRecords"] if fr["isSecondary"]]

    tier_defs = [(1500, "elo1500"), (5500, "elo5500"), (10000, "elo10000")]
    tier_chart_svgs = {}
    default_tier = 1500
    for pt, key in tier_defs:
        t_items = sorted(
            [(fr["faction"], fr[key]) for fr in prim_facs if fr.get(key) is not None],
            key=lambda x: -x[1],
        )
        if t_items:
            default_tier = pt
        tier_chart_svgs[pt] = svg_bar_chart(f"主力派系 {pt}pt 独立 BT Elo (Empire=1000)", t_items, "Elo", "#a855f7", top_n=25)

    def fmt_elo_cell(elo, ci):
        if elo is None:
            return "-"
        return f"<b>{elo:.1f}</b> <span class='ci'>(±{ci:.0f})</span>"

    default_key = f"elo{default_tier}"
    prim_sorted = sorted(
        prim_facs,
        key=lambda fr: (fr.get(default_key) is None, -(fr.get(default_key) or 0.0)),
    )

    mod_chart_items = [(f"{m['modName'][:24]}", m["empireComposite"]) for m in mod_scores]

    render_png_bar(os.path.join(charts_dir, "baseline_cataphract_dps.png"), "Baseline vs Cataphract DPS (Aim=1.0, Day)", base_board, (56, 189, 248))
    render_png_bar(os.path.join(charts_dir, "hyperspeed_dark_centipede_dps.png"), "HyperSpeed (-99%) + Darkness vs Centipede DPS", dark_board, (249, 115, 22))
    render_png_bar(os.path.join(charts_dir, "legendary_fixed30_dps.png"), "Fixed 30-Tile Engagement Line DPS (Skill 20)", fixed30_board, (34, 197, 94))
    default_bt_png = sorted(
        [(fr["faction"], fr[default_key]) for fr in prim_facs if fr.get(default_key) is not None],
        key=lambda x: -x[1],
    )
    render_png_bar(os.path.join(charts_dir, "arena_bt_elo.png"), f"{default_tier}pt Regularized Bradley-Terry Elo (Empire = 1000)", default_bt_png, (168, 85, 247), top_n=max(25, len(default_bt_png)))
    render_png_bar(os.path.join(charts_dir, "mod_empire_index.png"), "Mod Composite Strength Index (Empire = 100)", mod_chart_items, (234, 179, 8), top_n=45)

    prim_rows_html = "".join(
        f"<tr data-elo1500='{'' if fr['elo1500'] is None else fr['elo1500']}' "
        f"data-elo5500='{'' if fr['elo5500'] is None else fr['elo5500']}' "
        f"data-elo10000='{'' if fr['elo10000'] is None else fr['elo10000']}'>"
        f"<td class='rank-col'>{i}</td><td><code>{html_lib.escape(fr['faction'])}</code></td><td>{html_lib.escape(fr['modName'])}</td>"
        f"<td>{fmt_elo_cell(fr['elo1500'], fr['ci1500'])}</td>"
        f"<td>{fmt_elo_cell(fr['elo5500'], fr['ci5500'])}</td>"
        f"<td>{fmt_elo_cell(fr['elo10000'], fr['ci10000'])}</td>"
        f"<td>{fr['quadrant']}</td><td>{fr['varianceTag']}</td></tr>"
        for i, fr in enumerate(prim_sorted, 1)
    )
    evp_rows_html = "".join(
        f"<tr><td>{i}</td><td><code>{html_lib.escape(e['faction'])}</code></td><td>{e['matches']}</td><td>{e['breachRate']*100:.1f}%</td><td>{e['avgDefLoss']*100:.1f}%</td><td>{e['avgBldgDmg']:.0f}</td><td>{e['avgInstakills']:.2f}</td><td><b>{e['evpEmpireIndex']:.1f}</b></td></tr>"
        for i, e in enumerate(bt_bundle["evpRows"][:40], 1)
    )

    faction_anomalies = [a for a in anomalies if a.get("category") in ("CombatPowerMispricing", "FastStepperFidelity")]
    weapon_anomalies = [a for a in anomalies if a.get("category") not in ("CombatPowerMispricing", "FastStepperFidelity")]

    def render_anomaly_rows(items):
        if not items:
            return "<tr><td colspan='6'>未检出显著异常。</td></tr>"
        return "".join(
            f"<tr><td><span class='badge-{html_lib.escape(a['severity'])}'>{html_lib.escape(a['severity'])}</span></td>"
            f"<td>{html_lib.escape(a['category'])}</td>"
            f"<td><code>{html_lib.escape(a['subject'])}</code></td>"
            f"<td>{html_lib.escape(a['evidence'])}</td>"
            f"<td>{html_lib.escape(a['diagnosis'])}</td>"
            f"<td>{html_lib.escape(a['suggestion'])}</td></tr>"
            for a in items[:120]
        )

    faction_anom_rows_html = render_anomaly_rows(faction_anomalies)
    weapon_anom_rows_html = render_anomaly_rows(weapon_anomalies)

    elo_tabs_html = "".join(
        f"<button class='tab-btn{' active' if pt == default_tier else ''}' onclick=\"switchEloChart({pt}, this)\">{pt}pt 独立 Elo</button>"
        for pt, _ in tier_defs
    )
    elo_panels_html = "".join(
        f"<div id='elo-panel-{pt}' class='elo-panel' style='display:{'block' if pt == default_tier else 'none'}'>{tier_chart_svgs[pt]}</div>"
        for pt, _ in tier_defs
    )

    html = f"""<!DOCTYPE html><html lang="zh-CN" data-theme="dark"><head><meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>RimBench 86-Mod 三档独立 BT Elo 与武器评测看板</title>
<script>
(function() {{
  try {{
    var saved = localStorage.getItem('rimbench-theme');
    if (saved === 'light' || saved === 'dark') {{
      document.documentElement.setAttribute('data-theme', saved);
    }}
  }} catch (e) {{}}
}})();
</script>
<style>
:root, [data-theme="dark"] {{
  --bg-page: #020617;
  --bg-card: #0f172a;
  --bg-surface: #1e293b;
  --bg-surface-hover: #334155;
  --bg-header: rgba(15, 23, 42, 0.92);
  --border: #1e293b;
  --border-strong: #334155;
  --border-chip: #475569;
  --text-primary: #f8fafc;
  --text-body: #e2e8f0;
  --text-secondary: #cbd5e1;
  --text-muted: #94a3b8;
  --text-empty: #64748b;
  --accent: #6366f1;
  --accent-border: #818cf8;
  --accent-text: #a5b4fc;
  --code-bg: #1e293b;
  --code-text: #e2e8f0;
  --row-hover: rgba(30, 41, 59, 0.55);
  --badge-high-bg: #991b1b;
  --badge-high-text: #fecaca;
  --badge-med-bg: #92400e;
  --badge-med-text: #fde68a;
  --outlier-title: #fbbf24;
  --tooltip-bg: #020617;
  --tooltip-border: #475569;
  --tooltip-text: #f8fafc;
  --tooltip-shadow: 0 4px 12px rgba(0, 0, 0, 0.5);
  --svg-bg: #0f172a;
  --svg-title: #f8fafc;
  --svg-label: #cbd5e1;
  --svg-val: #f1f5f9;
  --svg-axis-text: #94a3b8;
  --svg-grid: #1e293b;
  --svg-axis: #475569;
  --svg-ref: #94a3b8;
  --svg-band: #334155;
  --svg-anom-label: #fca5a5;
  --svg-out-stroke: #fef3c7;
}}
[data-theme="light"] {{
  --bg-page: #f1f5f9;
  --bg-card: #ffffff;
  --bg-surface: #e2e8f0;
  --bg-surface-hover: #cbd5e1;
  --bg-header: rgba(255, 255, 255, 0.92);
  --border: #e2e8f0;
  --border-strong: #cbd5e1;
  --border-chip: #94a3b8;
  --text-primary: #0f172a;
  --text-body: #1e293b;
  --text-secondary: #334155;
  --text-muted: #64748b;
  --text-empty: #94a3b8;
  --accent: #4f46e5;
  --accent-border: #6366f1;
  --accent-text: #4338ca;
  --code-bg: #f1f5f9;
  --code-text: #0f172a;
  --row-hover: #f8fafc;
  --badge-high-bg: #fee2e2;
  --badge-high-text: #991b1b;
  --badge-med-bg: #fef3c7;
  --badge-med-text: #92400e;
  --outlier-title: #b45309;
  --tooltip-bg: #ffffff;
  --tooltip-border: #cbd5e1;
  --tooltip-text: #0f172a;
  --tooltip-shadow: 0 4px 16px rgba(15, 23, 42, 0.14);
  --svg-bg: #f8fafc;
  --svg-title: #0f172a;
  --svg-label: #334155;
  --svg-val: #0f172a;
  --svg-axis-text: #475569;
  --svg-grid: #e2e8f0;
  --svg-axis: #94a3b8;
  --svg-ref: #64748b;
  --svg-band: #cbd5e1;
  --svg-anom-label: #dc2626;
  --svg-out-stroke: #78350f;
}}
body{{font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;background:var(--bg-page);color:var(--text-body);margin:0;padding:18px 24px 32px;line-height:1.5;transition:background .2s ease,color .2s ease;}}
h1,h2{{color:var(--text-primary);margin-top:20px;}}
code{{background:var(--code-bg);color:var(--code-text);padding:1px 5px;border-radius:4px;font-size:0.92em;}}
.top-nav{{position:sticky;top:10px;z-index:200;display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:12px;background:var(--bg-header);backdrop-filter:blur(10px);border:1px solid var(--border-strong);border-radius:12px;padding:10px 14px;margin-bottom:18px;box-shadow:0 4px 16px rgba(0,0,0,0.12);}}
.view-switcher{{display:flex;flex-wrap:wrap;gap:8px;align-items:center;}}
.view-btn{{display:inline-flex;align-items:center;gap:6px;background:var(--bg-surface);color:var(--text-secondary);border:1px solid var(--border-strong);border-radius:8px;padding:7px 14px;font-size:13.5px;font-weight:600;cursor:pointer;transition:all .15s ease;}}
.view-btn:hover{{background:var(--bg-surface-hover);color:var(--text-primary);}}
.view-btn.active{{background:var(--accent);border-color:var(--accent-border);color:#fff;}}
.view-count{{background:rgba(15,23,42,0.22);padding:1px 7px;border-radius:999px;font-size:11.5px;font-weight:600;}}
[data-theme="light"] .view-btn:not(.active) .view-count{{background:rgba(15,23,42,0.08);}}
.theme-btn{{display:inline-flex;align-items:center;gap:6px;background:var(--bg-surface);color:var(--text-primary);border:1px solid var(--border-strong);border-radius:8px;padding:7px 14px;font-size:13px;font-weight:600;cursor:pointer;transition:all .15s ease;}}
.theme-btn:hover{{background:var(--bg-surface-hover);}}
.subtitle{{color:var(--text-secondary);margin-top:-6px;}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(420px,1fr));gap:18px;margin:18px 0;}}
.card{{background:var(--bg-card);border:1px solid var(--border);border-radius:12px;padding:16px;overflow-x:auto;}}
.badge-HIGH,.badge-CRITICAL{{background:var(--badge-high-bg);color:var(--badge-high-text);padding:2px 8px;border-radius:6px;font-size:12px;font-weight:600;}}
.badge-MEDIUM{{background:var(--badge-med-bg);color:var(--badge-med-text);padding:2px 8px;border-radius:6px;font-size:12px;font-weight:600;}}
table{{width:100%;border-collapse:collapse;font-size:13px;}} th,td{{border-bottom:1px solid var(--border);padding:6px 8px;text-align:left;}}
tbody tr:hover{{background:var(--row-hover);}}
th{{color:var(--text-muted);}} .empty{{color:var(--text-empty);padding:24px;text-align:center;}}
.ci{{color:var(--text-muted);font-size:11.5px;}}
.tab-bar,.sort-bar{{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:10px;align-items:center;}}
.sort-label{{color:var(--text-muted);font-size:12.5px;}}
.tab-btn,.sort-btn{{background:var(--bg-surface);color:var(--text-secondary);border:1px solid var(--border-strong);border-radius:6px;padding:4px 10px;font-size:12px;cursor:pointer;}}
.tab-btn:hover,.sort-btn:hover{{background:var(--bg-surface-hover);color:var(--text-primary);}}
.tab-btn.active,.sort-btn.active{{background:var(--accent);border-color:var(--accent-border);color:#fff;font-weight:600;}}
th.sortable{{cursor:pointer;user-select:none;}} th.sortable:hover{{color:var(--text-primary);}}
th.sortable.active-sort{{color:var(--accent-text);}}
.outlier-strip{{margin-top:10px;padding:8px 10px;background:var(--bg-surface);border-radius:8px;font-size:11.5px;display:flex;flex-wrap:wrap;gap:6px;align-items:center;}}
.outlier-title{{color:var(--outlier-title);font-weight:600;}}
.chip-out{{background:var(--bg-card);border:1px solid var(--border-chip);border-radius:5px;padding:2px 6px;color:var(--text-body);}}
#sc-tooltip{{position:fixed;display:none;pointer-events:none;background:var(--tooltip-bg);border:1px solid var(--tooltip-border);color:var(--tooltip-text);padding:6px 10px;border-radius:6px;font-size:12px;z-index:9999;box-shadow:var(--tooltip-shadow);}}
.chart-svg{{background:var(--svg-bg);border-radius:10px;display:block;}}
.svg-title{{fill:var(--svg-title);}}
.svg-label{{fill:var(--svg-label);}}
.svg-val{{fill:var(--svg-val);}}
.svg-axis-text{{fill:var(--svg-axis-text);}}
.svg-grid{{stroke:var(--svg-grid);}}
.svg-axis{{stroke:var(--svg-axis);}}
.svg-ref{{stroke:var(--svg-ref);}}
.svg-band{{stroke:var(--svg-band);}}
.svg-anom-label{{fill:var(--svg-anom-label);}}
.sc-out{{stroke:var(--svg-out-stroke);}}
</style></head><body>
<div id="sc-tooltip"></div>
<header class="top-nav">
  <div class="view-switcher" role="tablist" aria-label="评测板块切换">
    <button type="button" class="view-btn active" data-view="factions" onclick="switchMainView('factions', true)">⚔️ 派系评测 <span class="view-count">{len(prim_facs)}</span></button>
    <button type="button" class="view-btn" data-view="weapons" onclick="switchMainView('weapons', true)">🔫 武器评测 <span class="view-count">{len(base_board)}</span></button>
    <button type="button" class="view-btn" data-view="all" onclick="switchMainView('all', true)">📊 全部总览</button>
  </div>
  <div>
    <button type="button" id="theme-toggle" class="theme-btn" onclick="toggleTheme()">☀️ 亮色模式</button>
  </div>
</header>
<h1>RimBench 86-Mod 三档独立 Bradley-Terry Elo 与武器评测看板 (Empire = 1000)</h1>
<p class="subtitle">合并目录数：<code>{len(outbox_dirs)}</code> ｜ 加速保真：<b>{html_lib.escape(str((fidelity or {}).get('Summary', '未运行')))}</b> ｜ 独立 JSON：<code>data/*.json</code></p>

<section id="view-factions" class="view-section">
  <div class="grid">
    <div class="card">
      <div class="tab-bar">{elo_tabs_html}</div>
      {elo_panels_html}
    </div>
    <div class="card">{svg_bar_chart("模组综合帝国基准指数 (Empire=100)", mod_chart_items, "Index", "#eab308", top_n=25)}</div>
  </div>
  <h2>主力派系三档独立 BT Elo 榜 ({len(prim_facs)} 派系)</h2>
  <div class="card">
    <div class="sort-bar">
      <span class="sort-label">独立 Elo 排序：</span>
      <button class="sort-btn" data-tier="1500" onclick="sortFactionTable('1500', true)">1500pt Elo <span class="s-ind">⇅</span></button>
      <button class="sort-btn" data-tier="5500" onclick="sortFactionTable('5500', true)">5500pt Elo <span class="s-ind">⇅</span></button>
      <button class="sort-btn" data-tier="10000" onclick="sortFactionTable('10000', true)">10000pt Elo <span class="s-ind">⇅</span></button>
    </div>
    <table id="prim-elo-table">
      <thead><tr>
        <th>#</th><th>派系</th><th>模组</th>
        <th class="sortable" data-tier="1500" onclick="sortFactionTable('1500', true)">1500pt (±CI) <span class="h-ind">⇅</span></th>
        <th class="sortable" data-tier="5500" onclick="sortFactionTable('5500', true)">5500pt (±CI) <span class="h-ind">⇅</span></th>
        <th class="sortable" data-tier="10000" onclick="sortFactionTable('10000', true)">10000pt (±CI) <span class="h-ind">⇅</span></th>
        <th>四象限</th><th>波动标签</th>
      </tr></thead>
      <tbody>{prim_rows_html}</tbody>
    </table>
  </div>
  <h2>独立 R4-B KillboxEvP 攻防破阵榜 (Top 40)</h2>
  <div class="card"><table><thead><tr><th>#</th><th>袭击派系</th><th>局数</th><th>破阵率</th><th>守军损失率</th><th>建筑损毁</th><th>场均即死</th><th>EvP 帝国指数</th></tr></thead><tbody>{evp_rows_html}</tbody></table></div>
  <h2>派系与系统反向异常解算清单 ({len(faction_anomalies)} 项)</h2>
  <div class="card"><table><thead><tr><th>级别</th><th>类型</th><th>对象</th><th>实测证据</th><th>反向归因</th><th>建议</th></tr></thead><tbody>{faction_anom_rows_html}</tbody></table></div>
</section>

<section id="view-weapons" class="view-section" style="display:none">
  <div class="grid">
    <div class="card">{svg_bar_chart("白板工况 · 对骑士装甲实测 DPS 榜", base_board, "DPS", "#38bdf8")}</div>
    <div class="card">{svg_bar_chart("极速(-99%)+夜战 · 打机械蜈蚣实测 DPS 榜", dark_board, "DPS", "#f97316")}</div>
  </div>
  <div class="grid">
    <div class="card">{svg_bar_chart("30格固定阵地线实测 DPS 榜", fixed30_board, "DPS", "#22c55e")}</div>
    <div class="card">{svg_scatter_residual(scatter_pts)}</div>
  </div>
  <h2>武器反向异常解算清单 ({len(weapon_anomalies)} 项)</h2>
  <div class="card"><table><thead><tr><th>级别</th><th>类型</th><th>对象</th><th>实测证据</th><th>反向归因</th><th>建议</th></tr></thead><tbody>{weapon_anom_rows_html}</tbody></table></div>
</section>

<script>
let currentSortTier = '{default_tier}';
let currentSortDir = 'desc';

function switchMainView(view, updateHash) {{
  const valid = (view === 'weapons' || view === 'all') ? view : 'factions';
  const secF = document.getElementById('view-factions');
  const secW = document.getElementById('view-weapons');
  if (secF) secF.style.display = (valid === 'factions' || valid === 'all') ? 'block' : 'none';
  if (secW) secW.style.display = (valid === 'weapons' || valid === 'all') ? 'block' : 'none';
  document.querySelectorAll('.view-btn').forEach(btn => {{
    btn.classList.toggle('active', btn.getAttribute('data-view') === valid);
  }});
  if (updateHash && window.history && window.history.replaceState) {{
    try {{ window.history.replaceState(null, '', '#' + valid); }} catch (e) {{}}
  }}
}}

function applyTheme(theme, persist) {{
  const t = (theme === 'light') ? 'light' : 'dark';
  document.documentElement.setAttribute('data-theme', t);
  const btn = document.getElementById('theme-toggle');
  if (btn) {{
    btn.textContent = (t === 'dark') ? '☀️ 亮色模式' : '🌙 暗色模式';
  }}
  if (persist) {{
    try {{ localStorage.setItem('rimbench-theme', t); }} catch (e) {{}}
  }}
}}

function toggleTheme() {{
  const cur = document.documentElement.getAttribute('data-theme') === 'light' ? 'light' : 'dark';
  applyTheme(cur === 'dark' ? 'light' : 'dark', true);
}}

function sortFactionTable(tier, toggle) {{
  if (toggle) {{
    if (currentSortTier === tier) {{
      currentSortDir = (currentSortDir === 'desc') ? 'asc' : 'desc';
    }} else {{
      currentSortTier = tier;
      currentSortDir = 'desc';
    }}
  }}
  const tbody = document.querySelector('#prim-elo-table tbody');
  if (!tbody) return;
  const rows = Array.from(tbody.querySelectorAll('tr'));
  const attr = 'data-elo' + tier;
  rows.sort((a, b) => {{
    const vaStr = a.getAttribute(attr);
    const vbStr = b.getAttribute(attr);
    const hasA = vaStr !== null && vaStr !== '';
    const hasB = vbStr !== null && vbStr !== '';
    if (!hasA && !hasB) return 0;
    if (!hasA) return 1;
    if (!hasB) return -1;
    const va = parseFloat(vaStr);
    const vb = parseFloat(vbStr);
    return currentSortDir === 'desc' ? (vb - va) : (va - vb);
  }});
  rows.forEach((r, idx) => {{
    const rankCell = r.querySelector('.rank-col');
    if (rankCell) rankCell.textContent = String(idx + 1);
    tbody.appendChild(r);
  }});
  const arrow = currentSortDir === 'desc' ? '▼' : '▲';
  document.querySelectorAll('.sort-btn').forEach(btn => {{
    const isAct = btn.getAttribute('data-tier') === tier;
    btn.classList.toggle('active', isAct);
    const ind = btn.querySelector('.s-ind');
    if (ind) ind.textContent = isAct ? arrow : '⇅';
  }});
  document.querySelectorAll('#prim-elo-table th.sortable').forEach(th => {{
    const isAct = th.getAttribute('data-tier') === tier;
    th.classList.toggle('active-sort', isAct);
    const ind = th.querySelector('.h-ind');
    if (ind) ind.textContent = isAct ? arrow : '⇅';
  }});
}}

function switchEloChart(tier, btn) {{
  document.querySelectorAll('.elo-panel').forEach(p => p.style.display = 'none');
  const target = document.getElementById('elo-panel-' + tier);
  if (target) target.style.display = 'block';
  btn.parentElement.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');
}}

function switchScatter(mode, btn) {{
  document.querySelectorAll('.sc-panel').forEach(p => p.style.display = 'none');
  const target = document.getElementById('sc-panel-' + mode);
  if (target) target.style.display = 'block';
  btn.parentElement.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');
}}

(function() {{
  const curTheme = document.documentElement.getAttribute('data-theme') || 'dark';
  applyTheme(curTheme, false);
  const hashView = (window.location.hash || '').replace('#', '').toLowerCase();
  if (hashView === 'weapons' || hashView === 'all' || hashView === 'factions') {{
    switchMainView(hashView, false);
  }} else {{
    switchMainView('factions', false);
  }}
  sortFactionTable('{default_tier}', false);
  const tip = document.getElementById('sc-tooltip');
  document.addEventListener('mousemove', e => {{
    const pt = e.target && e.target.closest ? e.target.closest('.sc-pt') : null;
    if (pt && tip) {{
      tip.textContent = pt.getAttribute('data-tip') || '';
      tip.style.display = 'block';
      tip.style.left = (e.clientX + 12) + 'px';
      tip.style.top = (e.clientY + 12) + 'px';
    }} else if (tip) {{
      tip.style.display = 'none';
    }}
  }});
}})();
</script>
</body></html>"""
    with open(os.path.join(report_dir, "dashboard.html"), "w", encoding="utf-8") as f:
        f.write(html)

    md = ["# RimBench 实机数值与三档独立 BT Elo 异常解算报告\n"]
    md.append(f"- **合并数据目录**：`{', '.join(outbox_dirs)}`")
    md.append(f"- **实机打靶记录**：`{len(range_rows)}` 条 ｜ **Arena 斗蛐蛐**：`{sum(1 for m in arena_matches if m.get('mode','Arena')=='Arena')}` 局 ｜ **KillboxEvP**：`{sum(1 for m in arena_matches if m.get('mode')=='KillboxEvP')}` 局 ｜ **检出异常**：`{len(anomalies)}` 项\n")

    md.append("## 一、先期自检：加速步进（FastStepper）保真度验证\n")
    if fidelity:
        md.append(f"- 结论：**{fidelity.get('Summary')}**")
        md.append("| 用例 | 种子 | 1x 耗时(tick) | Fast 耗时(tick) | 1x 伤害 | Fast 伤害 | 伤害偏差% | 严格一致 |")
        md.append("|---|---:|---:|---:|---:|---:|---:|---|")
        for p in fidelity.get("Pairs", []):
            md.append(f"| {p['CaseName']} | {p['Seed']} | {p['Normal1xTicks']} | {p['FastStepTicks']} | {p['Normal1xDamage']:.1f} | {p['FastStepDamage']:.1f} | {p['DamageDriftPercent']:.2f}% | {'✅' if p['ExactDeterministicMatch'] else '⚠️'} |")

    md.append(f"\n## 二、{len(prim_facs)} 主力派系三档独立 Bradley-Terry Elo 榜（Empire = 1000）\n")
    md.append("| # | 派系 | 模组 | 1500pt | 5500pt | 10000pt | **综合 Elo ± 95%CI** | 胜率 | 四象限 | 波动 |")
    md.append("|---:|---|---|---:|---:|---:|---:|---:|---|---|")
    for i, fr in enumerate(prim_facs, 1):
        c15_str = f"{fr['elo1500']} (±{fr['ci1500']:.0f})" if fr['elo1500'] is not None else "-"
        c55_str = f"{fr['elo5500']} (±{fr['ci5500']:.0f})" if fr['elo5500'] is not None else "-"
        c100_str = f"{fr['elo10000']} (±{fr['ci10000']:.0f})" if fr['elo10000'] is not None else "-"
        md.append(f"| {i} | `{fr['faction']}` | {fr['modName']} | {c15_str} | {c55_str} | {c100_str} | **{fr['compositeElo']:.1f} ± {fr['compositeCi95']:.1f}** | {fr['winRate']*100:.1f}% | {fr['quadrant']} | {fr['varianceTag']} |")

    if sec_facs:
        md.append(f"\n### 2.1 {len(sec_facs)} 副派系跨档保守 BT Elo 榜\n")
        md.append("| # | 派系 | 模组 | 局数 | **跨档 Elo ± 95%CI** | 胜率 | 四象限 |")
        md.append("|---:|---|---|---:|---:|---:|---|")
        for i, fr in enumerate(sec_facs, 1):
            md.append(f"| {i} | `{fr['faction']}` | {fr['modName']} | {fr['matches']} | **{fr['compositeElo']:.1f} ± {fr['compositeCi95']:.1f}** | {fr['winRate']*100:.1f}% | {fr['quadrant']} |")

    md.append("\n## 三、独立 R4-B KillboxEvP 攻防破阵榜（Top 30）\n")
    md.append("| # | 袭击派系 | 局数 | 破阵率 | 守军损失 | 建筑损毁 | 场均即死 | EvP 帝国指数 |")
    md.append("|---:|---|---:|---:|---:|---:|---:|---:|")
    for i, e in enumerate(bt_bundle["evpRows"][:30], 1):
        md.append(f"| {i} | `{e['faction']}` | {e['matches']} | {e['breachRate']*100:.1f}% | {e['avgDefLoss']*100:.1f}% | {e['avgBldgDmg']:.0f} | {e['avgInstakills']:.2f} | **{e['evpEmpireIndex']:.1f}** |")

    md.append("\n## 四、双工况武器 Top 20\n### 4.1 白板工况（Aim=1.0，骑士装甲）\n")
    for i, (lbl, v) in enumerate(base_board[:20], 1):
        md.append(f"{i}. `{lbl}`: **{v:.2f} DPS**")
    md.append("\n### 4.2 极速夜战打蜈蚣工况（-99% 瞄准 + 暗黑战斗）\n")
    for i, (lbl, v) in enumerate(dark_board[:20], 1):
        md.append(f"{i}. `{lbl}`: **{v:.2f} DPS**")

    with open(os.path.join(report_dir, "diagnosis.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(md))

    print(f"[RimBench Analyze] Generated BT-Elo dashboard.html, diagnosis.md, anomalies.json, data/*.json, and PNG charts -> {report_dir}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="RimBench Stage 4 BT-Elo Analyzer & Reverse-Solver")
    ap.add_argument("--outbox", default=None, help="Path to single RimBench/outbox/<job_id>")
    ap.add_argument("--outboxes", nargs="+", default=None, help="Multiple outbox directories to merge")
    ap.add_argument("--out-report", default=None, help="Output report directory (defaults to first outbox/report)")
    args = ap.parse_args()
    dirs = args.outboxes if args.outboxes else ([args.outbox] if args.outbox else [])
    if not dirs:
        ap.error("Specify --outbox or --outboxes")
    generate_report(dirs, args.out_report)
