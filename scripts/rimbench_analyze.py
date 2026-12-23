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
import re
import tarfile
import argparse
import statistics
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from collections import defaultdict

import numpy as np

try:
    from PIL import Image, ImageDraw, ImageFont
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


CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def has_cjk(s):
    return bool(s and CJK_RE.search(str(s)))


def pick_better_label(existing, candidate, def_name=""):
    cand = str(candidate or "").strip()
    if not cand or cand == def_name:
        return existing or ""
    ex = str(existing or "").strip()
    if not ex or ex == def_name:
        return cand
    if has_cjk(cand) and not has_cjk(ex):
        return cand
    if has_cjk(ex) and not has_cjk(cand):
        return ex
    return cand if len(cand) > len(ex) and not ex else ex


def def_with_label_text(def_name, label, max_len=None):
    dn = str(def_name or "")
    lbl = str(label or "").strip()
    if lbl and lbl.lower() != dn.lower() and lbl not in dn:
        out = f"{dn} ({lbl})"
    else:
        out = dn
    if max_len and len(out) > max_len:
        return out[: max_len - 1] + "…"
    return out


def def_with_label_html(def_name, label):
    dn = str(def_name or "")
    lbl = str(label or "").strip()
    if lbl and lbl.lower() != dn.lower():
        return f"<code>{html_lib.escape(dn)}</code> <span class='def-label'>{html_lib.escape(lbl)}</span>"
    return f"<code>{html_lib.escape(dn)}</code>"


def load_zh_definjected_labels():
    """Best-effort scan of ChineseSimplified DefInjected XMLs (for Vanilla/DLC/Mods) to fill any non-CJK labels."""
    out = {"FactionDef": {}, "ThingDef": {}, "PawnKindDef": {}}
    mods_cfg = os.path.expandvars(r"%USERPROFILE%\AppData\LocalLow\Ludeon Studios\RimWorld by Ludeon Studios\Config\ModsConfig.xml")
    script_parent = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    in_mod = os.path.isfile(os.path.join(script_parent, "About", "About.xml"))
    cand_rw = os.path.dirname(os.path.dirname(script_parent)) if (in_mod and os.path.basename(os.path.dirname(script_parent)).lower() == "mods") else ""
    rw_dir = cand_rw if (cand_rw and (os.path.isfile(os.path.join(cand_rw, "RimWorld.exe")) or os.path.isfile(os.path.join(cand_rw, "RimWorldWin64.exe")))) else r"e:\SteamLibrary\steamapps\common\RimWorld"
    steamapps = os.path.dirname(os.path.dirname(rw_dir))
    cand_ws = os.path.join(steamapps, "workshop", "content", "294100")
    ws_dir = cand_ws if os.path.isdir(cand_ws) else r"e:\SteamLibrary\steamapps\workshop\content\294100"
    search_roots = [
        os.path.join(rw_dir, "Data"),
        os.path.join(rw_dir, "Mods"),
        ws_dir,
    ]
    if not os.path.isfile(mods_cfg):
        return out
    try:
        active_pids = {
            li.text.strip().lower()
            for li in ET.parse(mods_cfg).getroot().findall("./activeMods/li")
            if li.text
        }
    except Exception:
        return out

    mod_dirs = []
    for root in search_roots:
        if not os.path.isdir(root):
            continue
        try:
            for d in os.listdir(root):
                mp = os.path.join(root, d)
                about = os.path.join(mp, "About", "About.xml")
                if not os.path.isfile(about):
                    continue
                try:
                    ar = ET.parse(about).getroot()
                    pid = (ar.findtext("packageId") or "").strip().lower()
                    if pid in active_pids:
                        mod_dirs.append(mp)
                except Exception:
                    continue
        except Exception:
            continue

    def parse_definjected_xml(xml_bytes, def_kind):
        try:
            zr = ET.fromstring(xml_bytes)
        except Exception:
            return
        bucket = out.get(def_kind)
        if bucket is None:
            return
        for el in zr:
            if not isinstance(el.tag, str) or not el.text:
                continue
            if el.tag.endswith(".label") and el.tag.count(".") == 1:
                dn = el.tag[:-6]
                bucket[dn] = pick_better_label(bucket.get(dn, ""), el.text.strip(), dn)

    for mp in mod_dirs:
        folders = [mp]
        for sub in ("1.7", "1.6", "1.5", "Common"):
            sp = os.path.join(mp, sub)
            if os.path.isdir(sp):
                folders.append(sp)
        for folder in folders:
            lang_root = os.path.join(folder, "Languages")
            if not os.path.isdir(lang_root):
                continue
            try:
                entries = os.listdir(lang_root)
            except Exception:
                continue
            for entry in entries:
                if not entry.startswith("ChineseSimplified"):
                    continue
                fe = os.path.join(lang_root, entry)
                if os.path.isdir(fe):
                    for def_kind in ("FactionDef", "ThingDef", "PawnKindDef"):
                        zdir = os.path.join(fe, "DefInjected", def_kind)
                        if os.path.isdir(zdir):
                            for dp, _, fns in os.walk(zdir):
                                for fn in fns:
                                    if fn.endswith(".xml"):
                                        try:
                                            with open(os.path.join(dp, fn), "rb") as f:
                                                parse_definjected_xml(f.read(), def_kind)
                                        except Exception:
                                            pass
                elif entry.endswith(".tar") and os.path.isfile(fe):
                    try:
                        with tarfile.open(fe) as tf:
                            for m in tf.getmembers():
                                if not m.name.endswith(".xml"):
                                    continue
                                for def_kind in ("FactionDef", "ThingDef", "PawnKindDef"):
                                    if f"DefInjected/{def_kind}/" in m.name:
                                        ef = tf.extractfile(m)
                                        if ef:
                                            parse_definjected_xml(ef.read(), def_kind)
                    except Exception:
                        pass
    return out


def build_zh_label_maps(manifest, static_data, range_rows):
    zh_disk = load_zh_definjected_labels()
    fac_labels = dict(zh_disk.get("FactionDef", {}))
    pk_labels = dict(zh_disk.get("PawnKindDef", {}))
    wep_labels = dict(zh_disk.get("ThingDef", {}))
    wep_pid_map = {}
    mod_names = {}

    for m in manifest.get("Mods", []):
        pid = (m.get("PackageId") or "").lower()
        if pid:
            mod_names[pid] = m.get("ModName") or pid

    for cf in manifest.get("CombatFactions", []):
        dn = cf.get("DefName", "")
        pid = (cf.get("PackageId") or "").lower()
        if pid and cf.get("ModName"):
            mod_names.setdefault(pid, cf.get("ModName"))
        if dn:
            fac_labels[dn] = pick_better_label(fac_labels.get(dn, ""), cf.get("Label", ""), dn)
        for pk in cf.get("PawnKinds", []):
            pk_dn = pk.get("DefName", "")
            if pk_dn:
                pk_labels[pk_dn] = pick_better_label(pk_labels.get(pk_dn, ""), pk.get("Label", ""), pk_dn)

    for w in static_data.get("weapons", []):
        dn = w.get("defName", "")
        if not dn:
            continue
        pid = (w.get("pid") or "").lower()
        if pid:
            wep_pid_map[dn] = pid
            if w.get("modName"):
                mod_names.setdefault(pid, w.get("modName"))
        wep_labels[dn] = pick_better_label(wep_labels.get(dn, ""), w.get("label", ""), dn)

    for r in range_rows:
        dn = r.get("weapon_def", "")
        if not dn:
            continue
        pid = (r.get("mod_package_id") or "").lower()
        if pid and dn not in wep_pid_map:
            wep_pid_map[dn] = pid
        wep_labels[dn] = pick_better_label(wep_labels.get(dn, ""), r.get("weapon_label", ""), dn)

    return fac_labels, pk_labels, wep_labels, wep_pid_map, mod_names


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


def reverse_solve_anomalies(static_map, range_rows, pk_summary, fidelity_rep, fac_to_mod=None, fac_labels=None, pk_labels=None, wep_labels=None, mod_names=None):
    anomalies = []
    fac_to_mod = fac_to_mod or {}
    fac_labels = fac_labels or {}
    pk_labels = pk_labels or {}
    wep_labels = wep_labels or {}
    mod_names = mod_names or {}

    if fidelity_rep and not fidelity_rep.get("Passed", True):
        anomalies.append({
            "severity": "CRITICAL",
            "category": "FastStepperFidelity",
            "subject": "FastStepper",
            "defName": "FastStepper",
            "label": "加速步进保真检查",
            "mode": "",
            "pid": "zyszhao.rimbench",
            "modName": "RimBench (系统框架)",
            "evidence": fidelity_rep.get("Summary", ""),
            "diagnosis": "1x 常规步进与 FastStepper 存在超过阈值的偏差，可能有模组在 Unity Update()/Time.deltaTime 中写了实时计时器。",
            "suggestion": "启用 --fallback-1x 降级步进，或排查日志中偏差最大的具体模组组件。"
        })

    by_wm = defaultdict(list)
    for r in range_rows:
        by_wm[(r["weapon_def"], r["mode"])].append(r)

    def w_meta(wdef, rows):
        st = static_map.get(wdef) or {}
        pid = (st.get("pid") or (rows[0].get("mod_package_id") if rows else "") or "unknown").lower()
        mname = st.get("modName") or mod_names.get(pid, pid)
        lbl = wep_labels.get(wdef) or st.get("label") or (rows[0].get("weapon_label") if rows else "") or ""
        return pid, mname, lbl

    for (wdef, mode), rows in by_wm.items():
        st = static_map.get(wdef)
        pid, mname, wlbl = w_meta(wdef, rows)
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
                    "defName": wdef,
                    "label": wlbl,
                    "mode": mode,
                    "pid": pid,
                    "modName": mname,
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
                    "defName": wdef,
                    "label": wlbl,
                    "mode": mode,
                    "pid": pid,
                    "modName": mname,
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
                    "defName": wdef,
                    "label": wlbl,
                    "mode": mode,
                    "pid": pid,
                    "modName": mname,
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
                    "defName": wdef,
                    "label": wlbl,
                    "mode": mode,
                    "pid": pid,
                    "modName": mname,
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
                    "defName": wdef,
                    "label": wlbl,
                    "mode": f"{mode} · {kr['scenario']}",
                    "pid": pid,
                    "modName": mname,
                    "evidence": f"友伤={ff:.1f} (占总输出 {ff_ratio*100:.1f}%), 建筑损毁={fval(kr,'building_dmg'):.1f}",
                    "diagnosis": "在标准 Killbox 阵型中极易误伤前排肉盾或拆毁己方掩体。",
                    "suggestion": "检查爆炸/电弧/破片是否缺少敌我过滤（HostileTo），或将其标注为野战专用。"
                })

    for (wdef, mode), rows in by_wm.items():
        if mode == "Normal":
            continue
        pid, mname, wlbl = w_meta(wdef, rows)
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
                    "defName": wdef,
                    "label": wlbl,
                    "mode": mode,
                    "pid": pid,
                    "modName": mname,
                    "evidence": f"常态DPS={nd:.2f} vs {mode} DPS={ad:.2f}",
                    "diagnosis": "多模式切换后在实机打靶中未产生可观测输出或伤害类型变化。",
                    "suggestion": "核查该武器的模式切换组件与弹药加载逻辑。"
                })

    for p in pk_summary:
        if p["samples"] < 3:
            continue
        if p["valueRatio"] > 1.55 or p["valueRatio"] < 0.55:
            fac_dn = p["faction"]
            pk_dn = p["pawnKind"]
            f_pid = fac_to_mod.get(fac_dn, "unknown")
            f_lbl = fac_labels.get(fac_dn, "")
            pk_lbl = pk_labels.get(pk_dn, "")
            comb_lbl = " / ".join([x for x in (f_lbl, pk_lbl) if x])
            anomalies.append({
                "severity": "HIGH" if p["valueRatio"] > 1.8 else "MEDIUM",
                "category": "CombatPowerMispricing",
                "subject": f"{fac_dn} / {pk_dn}",
                "defName": f"{fac_dn} / {pk_dn}",
                "label": comb_lbl,
                "mode": "",
                "pid": f_pid,
                "modName": mod_names.get(f_pid, f_pid),
                "evidence": f"当前 combatPower={p['combatPower']:.0f}, 实测每百点价值比={p['valueRatio']:.2f}x (均伤 {p['avgDmg']:.0f}, 存活率 {p['survRate']*100:.0f}%)",
                "diagnosis": "该兵种在同分斗蛐蛐中的实际战场价值严重偏离其 combatPower 标价。",
                "suggestion": f"反向推算建议 combatPower ≈ {p['suggestedCombatPower']}（当前 {p['combatPower']:.0f}）。"
            })

    return anomalies


def load_mod_lock_meta(outbox_dirs):
    best = None
    for d in outbox_dirs:
        if not os.path.isdir(d):
            continue
        ml = read_json(os.path.join(d, "mod_lock.json"))
        if not ml or not ml.get("lockedAtLocal"):
            continue
        if best is None or (ml.get("lockedAtUtc") or "") > (best.get("lockedAtUtc") or ""):
            best = ml
    if best is None:
        return None
    return {
        "lockedAtLocal": best.get("lockedAtLocal"),
        "lockedAtUtc": best.get("lockedAtUtc"),
        "lockTag": best.get("lockTag"),
        "lockShortHash": best.get("lockShortHash"),
        "activeModCount": best.get("activeModCount"),
        "machine": best.get("machine"),
    }


def build_matrix_payload(arena_matches, fac_records, matchups_list):
    """Build compact row x col Arena cross-matchup payload normalized by faction index."""
    arena_only = [m for m in arena_matches if m.get("mode", "Arena") == "Arena"]
    fac_sorted = sorted(fac_records, key=lambda fr: -float(fr.get("compositeElo", 0.0) or 0.0))
    factions_out = []
    for fr in fac_sorted:
        fid = fr["faction"]
        lbl = fr.get("label", "")
        mname = fr.get("modName", "")
        pid = fr.get("pid", "")
        factions_out.append({
            "id": fid,
            "label": lbl,
            "pid": pid,
            "modName": mname,
            "elo": round(float(fr.get("compositeElo", 0.0) or 0.0), 1),
            "elo1500": fr.get("elo1500"),
            "elo5500": fr.get("elo5500"),
            "elo10000": fr.get("elo10000"),
            "winRate": round(float(fr.get("winRate", 0.0) or 0.0) * 100.0, 1),
            "search": f"{fid} {lbl} {mname} {pid}".lower(),
        })
    fac_idx = {f["id"]: i for i, f in enumerate(factions_out)}
    tiers = sorted({ival(m, "points", 1500) for m in arena_only})
    by_tier = {str(t): [] for t in tiers}
    for m in arena_only:
        fa = m.get("faction_a", "")
        fb = m.get("faction_b", "")
        if fa not in fac_idx or fb not in fac_idx:
            continue
        tkey = str(ival(m, "points", 1500))
        w_str = m.get("winner", "")
        res = 1 if w_str == "TeamA" else (-1 if w_str == "TeamB" else 0)
        by_tier.setdefault(tkey, []).append([
            fac_idx[fa], fac_idx[fb], res,
            ival(m, "a_start", 0), ival(m, "b_start", 0),
            ival(m, "a_alive", 0), ival(m, "b_alive", 0),
            round(fval(m, "a_dmg_dealt", 0.0)), round(fval(m, "b_dmg_dealt", 0.0)),
            ival(m, "elapsed_ticks", 0),
            round(fval(m, "a_pts_start", 0.0)), round(fval(m, "b_pts_start", 0.0)),
        ])
    bt_pairs = {}
    for mu in (matchups_list or []):
        fa = mu.get("factionA", "")
        fb = mu.get("factionB", "")
        if fa not in fac_idx or fb not in fac_idx:
            continue
        ia, ib = fac_idx[fa], fac_idx[fb]
        lo, hi = (ia, ib) if ia < ib else (ib, ia)
        pred_a = float(mu.get("btPredA", 0.5) or 0.5)
        res_a = float(mu.get("residualA", 0.0) or 0.0)
        if ia < ib:
            bt_pairs[f"{lo}:{hi}"] = [round(pred_a, 3), round(res_a, 3)]
        else:
            bt_pairs[f"{lo}:{hi}"] = [round(1.0 - pred_a, 3), round(-res_a, 3)]
    return {
        "tiers": [str(t) for t in tiers],
        "factions": factions_out,
        "byTier": by_tier,
        "btPairs": bt_pairs,
    }


def export_decoupled_jsons(report_dir, outbox_dirs, fidelity, bt_bundle, mod_scores, static_data, mech_turret_data, range_rows, arena_matches, mod_lock_meta=None):
    data_dir = os.path.join(report_dir, "data")
    os.makedirs(data_dir, exist_ok=True)

    meta = {
        "schemaVersion": "v1",
        "generatedUtc": datetime.now(timezone.utc).isoformat(),
        "anchorFaction": "Empire",
        "anchorElo": 1000,
        "scoringMethod": "Regularized Bradley-Terry MLE (0.5 virtual draws vs Empire=1000), strict 1500/5500/10000 tier pool isolation",
        "outboxDirs": outbox_dirs,
        "modLock": mod_lock_meta,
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

    matrix_payload = build_matrix_payload(arena_matches, bt_bundle["factionRecords"], bt_bundle["matchups"])
    with open(os.path.join(data_dir, "matrix.json"), "w", encoding="utf-8") as f:
        json.dump(matrix_payload, f, ensure_ascii=False, separators=(",", ":"))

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
    if live_by_w:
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
    elif static_map:
        for dn, st in static_map.items():
            lg = st.get("legendary") or {}
            weapons_out.append({
                "defName": dn,
                "mode": "Static",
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
                    "p4_darkCentWithStray": st.get("p4_darkCentWithStray"),
                    "leg_p1_realCata": lg.get("p1_realCata"),
                    "leg_p4_darkCentSingle": lg.get("p4_darkCentSingle"),
                    "leg_fixed30_s20": lg.get("fixed30_s20"),
                    "leg_fixed30_s20_hyper": lg.get("fixed30_s20_hyper"),
                    "leg_fixed35_s20": lg.get("fixed35_s20"),
                    "leg_fixed35_s20_hyper": lg.get("fixed35_s20_hyper"),
                },
                "live": None,
            })
    with open(os.path.join(data_dir, "weapons.json"), "w", encoding="utf-8") as f:
        json.dump({
            "primaryWeapons": weapons_out,
            "mechTurretStatic": mech_turret_data.get("weapons", []),
        }, f, ensure_ascii=False, indent=2)


def svg_bar_chart(title, items, val_label, color="#3b82f6", width=920, height=340, top_n=18):
    if not items:
        return f"<div class='empty'>暂无 {html_lib.escape(title)} 数据</div>"
    top = items[:top_n]
    max_v = max(0.1, max(v for _, v in top))
    row_h = 22
    h = max(height, 55 + len(top) * row_h)
    left_pad = 320
    right_pad = 72
    bar_max_w = width - left_pad - right_pad
    lines = [f'<svg viewBox="0 0 {width} {h}" width="100%" class="chart-svg" style="max-width:{width}px;">']
    lines.append(f'<text x="16" y="28" class="svg-title" font-size="15" font-weight="700">{html_lib.escape(title)} ({html_lib.escape(val_label)})</text>')
    for i, (lbl, val) in enumerate(top):
        y = 46 + i * row_h
        bw = (val / max_v) * bar_max_w
        short_lbl = lbl if len(lbl) <= 38 else lbl[:37] + "…"
        full_esc = html_lib.escape(f"{lbl}: {val:.1f}", quote=True)
        lines.append(f'<text x="{left_pad - 8}" y="{y + 14}" class="svg-label" font-size="11.5" text-anchor="end"><title>{full_esc}</title>{html_lib.escape(short_lbl)}</text>')
        lines.append(f'<rect x="{left_pad}" y="{y + 2}" width="{bw:.1f}" height="15" rx="3" fill="{color}"><title>{full_esc}</title></rect>')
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


def _load_zh_font(size, bold=False):
    if not HAS_PIL:
        return None
    candidates = (
        [r"C:\Windows\Fonts\msyhbd.ttc", r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\simhei.ttf"]
        if bold else
        [r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\simhei.ttf", r"C:\Windows\Fonts\msyhbd.ttc"]
    )
    for fp in candidates:
        if os.path.isfile(fp):
            try:
                return ImageFont.truetype(fp, size)
            except Exception:
                continue
    return ImageFont.load_default()


def render_killbox_diagrams(charts_dir):
    """Render 1:1 coordinate-accurate RimBench Killbox tactical schematics (from BenchSandbox.cs & ArenaTrial.cs)."""
    if not HAS_PIL:
        return
    os.makedirs(charts_dir, exist_ok=True)
    f_title = _load_zh_font(20, bold=True)
    f_sub = _load_zh_font(13, bold=False)
    f_leg = _load_zh_font(14, bold=False)
    f_lbl = _load_zh_font(12, bold=True)
    f_tiny = _load_zh_font(11, bold=False)

    COL_BG = (11, 18, 32)
    COL_FLOOR = (30, 41, 59)
    COL_GRID = (45, 58, 79)
    COL_WALL = (100, 116, 139)
    COL_WALL_EDGE = (148, 163, 184)
    COL_SANDBAG = (217, 119, 6)
    COL_DEF_PRIMARY = (56, 189, 248)
    COL_DEF_EXTRA = (14, 165, 233)
    COL_MELEE = (34, 197, 94)
    COL_TURRET = (168, 85, 247)
    COL_POWER = (250, 204, 21)
    COL_ENEMY = (239, 68, 68)
    COL_TEXT = (241, 245, 249)
    COL_MUTED = (148, 163, 184)

    def draw_tile_box(draw, gx, gy, tile, fill, outline=None, inset=1):
        x0 = gx + inset
        y0 = gy + inset
        x1 = gx + tile - inset
        y1 = gy + tile - inset
        draw.rectangle([x0, y0, x1, y1], fill=fill, outline=outline)

    def draw_legend_item(draw, x, y, color, text, shape="square"):
        if shape == "circle":
            draw.ellipse([x, y + 2, x + 16, y + 18], fill=color, outline=(255, 255, 255))
        elif shape == "diamond":
            cx, cy = x + 8, y + 10
            draw.polygon([(cx, cy - 8), (cx + 8, cy), (cx, cy + 8), (cx - 8, cy)], fill=color, outline=(255, 255, 255))
        else:
            draw.rectangle([x, y + 2, x + 16, y + 18], fill=color, outline=(226, 232, 240))
        draw.text((x + 24, y + 1), text, fill=COL_TEXT, font=f_leg)

    # 1) R4-A KillboxArc & R4-B KillboxEvP (24-tile firing gallery: dx in [-11..11], dz in [-16..19])
    tile = 22
    dx_min, dx_max = -11, 11
    dz_min, dz_max = -16, 19
    cols = dx_max - dx_min + 1
    rows = dz_max - dz_min + 1
    ox, oy = 32, 74
    legend_w = 365
    w = ox + cols * tile + legend_w + 24
    h = oy + rows * tile + 30
    img = Image.new("RGB", (w, h), COL_BG)
    draw = ImageDraw.Draw(img)

    draw.text((ox, 16), "RimBench 标准阵地示意图 1：R4-A 弧形枪线 & R4-B KillboxEvP（24 格射距）", fill=COL_TEXT, font=f_title)
    draw.text((ox, 44), "对应源码 BenchSandbox.BuildKillboxArc() 与 ArenaTrial KillboxEvP：混凝土防滑地面 · 1 格北向入口通道 + 减速沙袋廊", fill=COL_MUTED, font=f_sub)

    def cell_xy_arc(dx, dz):
        return ox + (dx - dx_min) * tile, oy + (dz_max - dz) * tile

    for dx in range(dx_min, dx_max + 1):
        for dz in range(dz_min, dz_max + 1):
            gx, gy = cell_xy_arc(dx, dz)
            draw.rectangle([gx, gy, gx + tile, gy + tile], fill=COL_FLOOR, outline=COL_GRID)

    for dz in range(-15, 19):
        for wx in (-10, 10):
            gx, gy = cell_xy_arc(wx, dz)
            draw_tile_box(draw, gx, gy, tile, COL_WALL, COL_WALL_EDGE)
    for dx in range(-10, 11):
        gx, gy = cell_xy_arc(dx, -15)
        draw_tile_box(draw, gx, gy, tile, COL_WALL, COL_WALL_EDGE)
        if dx != 0:
            gx2, gy2 = cell_xy_arc(dx, 12)
            draw_tile_box(draw, gx2, gy2, tile, COL_WALL, COL_WALL_EDGE)

    for dz in range(13, 17):
        gx, gy = cell_xy_arc(0, dz)
        draw_tile_box(draw, gx, gy, tile, COL_SANDBAG, (253, 224, 71), inset=3)
        for wx in (-1, 1):
            gxw, gyw = cell_xy_arc(wx, dz)
            draw_tile_box(draw, gxw, gyw, tile, COL_WALL, COL_WALL_EDGE)

    for dx in range(-4, 5):
        gx, gy = cell_xy_arc(dx, -11)
        if abs(dx) % 2 == 1:
            draw_tile_box(draw, gx, gy, tile, COL_WALL, COL_WALL_EDGE)
        else:
            draw_tile_box(draw, gx, gy, tile, COL_SANDBAG, (253, 224, 71), inset=3)

    slot_offsets = [0, -2, 2, -4, 4, -1, 1, -3, 3, -5]
    for idx, dx in enumerate(slot_offsets, 1):
        gx, gy = cell_xy_arc(dx, -12)
        col_d = COL_DEF_PRIMARY if idx <= 5 else COL_DEF_EXTRA
        draw.ellipse([gx + 3, gy + 3, gx + tile - 3, gy + tile - 3], fill=col_d, outline=(255, 255, 255))
        draw.text((gx + (6 if idx < 10 else 3), gy + 4), str(idx), fill=(2, 6, 23), font=f_tiny)

    for tx in (-6, 6):
        gx, gy = cell_xy_arc(tx, -9)
        cx, cy = gx + tile // 2, gy + tile // 2
        draw.polygon([(cx, gy + 2), (gx + tile - 2, cy), (cx, gy + tile - 2), (gx + 2, cy)], fill=COL_TURRET, outline=(255, 255, 255))
        px, py = cell_xy_arc(tx, -11)
        draw_tile_box(draw, px, py, tile, COL_POWER, (255, 255, 255), inset=3)
        draw.text((px + 5, py + 4), "电", fill=(15, 23, 42), font=f_tiny)

    for dx in range(-2, 3):
        gx, gy = cell_xy_arc(dx, 18)
        draw.ellipse([gx + 4, gy + 4, gx + tile - 4, gy + tile - 4], fill=COL_ENEMY, outline=(254, 202, 202))

    mx = cell_xy_arc(-7, 0)[0] + tile // 2
    my_top = cell_xy_arc(-7, 12)[1] + tile // 2
    my_bot = cell_xy_arc(-7, -12)[1] + tile // 2
    draw.line([(mx, my_top), (mx, my_bot)], fill=(56, 189, 248), width=2)
    draw.line([(mx - 6, my_top), (mx + 6, my_top)], fill=(56, 189, 248), width=2)
    draw.line([(mx - 6, my_bot), (mx + 6, my_bot)], fill=(56, 189, 248), width=2)
    draw.rectangle([mx - 34, (my_top + my_bot) // 2 - 11, mx + 34, (my_top + my_bot) // 2 + 11], fill=(15, 23, 42), outline=(56, 189, 248))
    draw.text((mx - 26, (my_top + my_bot) // 2 - 8), "24 格射距", fill=(125, 211, 252), font=f_tiny)

    lx = ox + cols * tile + 22
    ly = oy + 8
    draw.rectangle([lx - 10, ly - 8, w - 16, h - 24], fill=(15, 23, 42), outline=(51, 65, 85))
    draw.text((lx, ly), "图例与实机参数说明", fill=(248, 250, 252), font=f_lbl)
    ly += 30
    draw_legend_item(draw, lx, ly, COL_WALL, "花岗岩墙体（75% 掩体 / 入口隔墙）")
    ly += 26
    draw_legend_item(draw, lx, ly, COL_SANDBAG, "布制沙袋（50% 掩体 / 入口减速廊）")
    ly += 26
    draw_legend_item(draw, lx, ly, COL_DEF_PRIMARY, "守军主枪位 1~5（R4-A & 1500pt EvP）", "circle")
    ly += 26
    draw_legend_item(draw, lx, ly, COL_DEF_EXTRA, "守军扩展位 6~10（5500pt 8人 / 10000pt 10人）", "circle")
    ly += 26
    draw_legend_item(draw, lx, ly, COL_TURRET, "R4-B 侧翼迷你机枪塔 (Turret_MiniTurret x2)", "diamond")
    ly += 26
    draw_legend_item(draw, lx, ly, COL_POWER, "无限能源电池供电 (VanometricPowerCell x2)")
    ly += 26
    draw_legend_item(draw, lx, ly, COL_ENEMY, "袭击队刷出与 1 格门洞漏斗入口", "circle")
    ly += 36
    notes_arc = [
        "【R4-A 玩家端武器防线】(R4A_KillboxArc)",
        "• 5 名 10 级枪手穿海军甲持待测武器，",
        "  迎战 15 人防弹甲/海甲 或 6 只机械蜈蚣。",
        "• 重点监控：流弹收益、友军误伤、拆墙率。",
        "",
        "【R4-B 敌方袭击破阵】(KillboxEvP)",
        "• 1500pt: 5 突击步枪手(防弹甲) + 2 机枪塔",
        "• 5500pt: 8 电荷步枪手(海军甲) + 2 机枪塔",
        "• 10000pt: 10 电荷步枪手(海军甲) + 2 机枪塔",
        "• 独立计算破阵率、守军损失与反炮塔毒性。",
    ]
    for line in notes_arc:
        if line:
            c = (250, 204, 21) if line.startswith("【") else COL_MUTED
            draw.text((lx, ly), line, fill=c, font=f_sub)
        ly += 22
    img.save(os.path.join(charts_dir, "killbox_arc_evp.png"))

    # 2) R4-A KillboxChoke (14-tile 3v1 melee-block shotgun box: dx in [-7..7], dz in [-10..10])
    tile2 = 28
    dx2_min, dx2_max = -7, 7
    dz2_min, dz2_max = -10, 10
    cols2 = dx2_max - dx2_min + 1
    rows2 = dz2_max - dz2_min + 1
    ox2, oy2 = 32, 74
    legend_w2 = 375
    w2 = ox2 + cols2 * tile2 + legend_w2 + 24
    h2 = oy2 + rows2 * tile2 + 30
    img2 = Image.new("RGB", (w2, h2), COL_BG)
    d2 = ImageDraw.Draw(img2)

    d2.text((ox2, 16), "RimBench 标准阵地示意图 2：R4-A 近战堵门盒 KillboxChoke（14 格纵深）", fill=COL_TEXT, font=f_title)
    d2.text((ox2, 44), "对应源码 BenchSandbox.BuildKillboxChoke()：经典 3v1 堵门位 + 零友伤区（4 格内后排倾泻）", fill=COL_MUTED, font=f_sub)

    def cell_xy_choke(dx, dz):
        return ox2 + (dx - dx2_min) * tile2, oy2 + (dz2_max - dz) * tile2

    for dx in range(dx2_min, dx2_max + 1):
        for dz in range(dz2_min, dz2_max + 1):
            gx, gy = cell_xy_choke(dx, dz)
            d2.rectangle([gx, gy, gx + tile2, gy + tile2], fill=COL_FLOOR, outline=COL_GRID)

    for dz in range(-9, 10):
        for wx in (-6, 6):
            gx, gy = cell_xy_choke(wx, dz)
            draw_tile_box(d2, gx, gy, tile2, COL_WALL, COL_WALL_EDGE)
    for dx in range(-6, 7):
        gx, gy = cell_xy_choke(dx, -9)
        draw_tile_box(d2, gx, gy, tile2, COL_WALL, COL_WALL_EDGE)
        if dx != 0:
            gx2, gy2 = cell_xy_choke(dx, 5)
            draw_tile_box(d2, gx2, gy2, tile2, COL_WALL, COL_WALL_EDGE)

    cdx, cdy = cell_xy_choke(0, 5)
    d2.rectangle([cdx + 2, cdy + 2, cdx + tile2 - 2, cdy + tile2 - 2], outline=(250, 204, 21), width=2)
    d2.text((cdx + 4, cdy + 7), "门洞", fill=(250, 204, 21), font=f_tiny)

    for idx, dx in enumerate((-1, 0, 1), 1):
        gx, gy = cell_xy_choke(dx, 4)
        d2.ellipse([gx + 4, gy + 4, gx + tile2 - 4, gy + tile2 - 4], fill=COL_MELEE, outline=(255, 255, 255))
        d2.text((gx + 8, gy + 6), f"M{idx}", fill=(2, 6, 23), font=f_tiny)

    for idx, dx in enumerate((-2, -1, 0, 1, 2), 1):
        gx, gy = cell_xy_choke(dx, 2)
        col_s = COL_DEF_PRIMARY if idx <= 4 else (71, 85, 105)
        d2.ellipse([gx + 4, gy + 4, gx + tile2 - 4, gy + tile2 - 4], fill=col_s, outline=(255, 255, 255))
        d2.text((gx + 8, gy + 6), f"S{idx}" if idx <= 4 else "备", fill=(2, 6, 23) if idx <= 4 else COL_TEXT, font=f_tiny)

    for dx in range(-2, 3):
        gx, gy = cell_xy_choke(dx, 8)
        d2.ellipse([gx + 5, gy + 5, gx + tile2 - 5, gy + tile2 - 5], fill=COL_ENEMY, outline=(254, 202, 202))

    mx2 = cell_xy_choke(-4, 0)[0] + tile2 // 2
    my2_top = cell_xy_choke(-4, 5)[1] + tile2 // 2
    my2_bot = cell_xy_choke(-4, -9)[1] + tile2 // 2
    d2.line([(mx2, my2_top), (mx2, my2_bot)], fill=(34, 197, 94), width=2)
    d2.line([(mx2 - 6, my2_top), (mx2 + 6, my2_top)], fill=(34, 197, 94), width=2)
    d2.line([(mx2 - 6, my2_bot), (mx2 + 6, my2_bot)], fill=(34, 197, 94), width=2)
    d2.rectangle([mx2 - 36, (my2_top + my2_bot) // 2 - 11, mx2 + 36, (my2_top + my2_bot) // 2 + 11], fill=(15, 23, 42), outline=(34, 197, 94))
    d2.text((mx2 - 28, (my2_top + my2_bot) // 2 - 8), "14 格纵深", fill=(134, 239, 172), font=f_tiny)

    lx2 = ox2 + cols2 * tile2 + 22
    ly2 = oy2 + 8
    d2.rectangle([lx2 - 10, ly2 - 8, w2 - 16, h2 - 24], fill=(15, 23, 42), outline=(51, 65, 85))
    d2.text((lx2, ly2), "图例与堵门盒规则", fill=(248, 250, 252), font=f_lbl)
    ly2 += 30
    draw_legend_item(d2, lx2, ly2, COL_WALL, "花岗岩封闭盒壁（6×14 短兵接触盒）")
    ly2 += 28
    draw_legend_item(d2, lx2, ly2, COL_MELEE, "3v1 前排肉盾（海军甲 + 长剑 / 待测近战）", "circle")
    ly2 += 28
    draw_legend_item(d2, lx2, ly2, COL_DEF_PRIMARY, "4 名后排射手（距门洞 3 格，原版零友伤区）", "circle")
    ly2 += 28
    draw_legend_item(d2, lx2, ly2, COL_ENEMY, "15 名海军甲敌兵从北口逐批涌入 1 格门洞", "circle")
    ly2 += 40
    notes_choke = [
        "【为什么单独设 R4A_KillboxChoke？】",
        "• 专门检验链式霰弹枪、冲锋枪、近战武器与",
        "  爆炸/电弧武器在极短距贴脸环境下的真实表现。",
        "• 原版机制：射手距前排 ≤4 格无枪弹误伤；",
        "  但若武器带 AOE/溅射/反伤，会直接炸伤",
        "  前排肉盾与自毁门框（在异常清单中标红）。",
    ]
    for line in notes_choke:
        if line:
            c = (134, 239, 172) if line.startswith("【") else COL_MUTED
            d2.text((lx2, ly2), line, fill=c, font=f_sub)
        ly2 += 24
    img2.save(os.path.join(charts_dir, "killbox_choke.png"))


def build_weapon_tabs_payload(range_rows, static_map, wep_labels, mod_names, weapon_anomalies):
    """Build per-mode weapon leaderboard datasets + weapon anomalies (last tab)."""
    grouped = defaultdict(list)
    for r in range_rows:
        dn = r.get("weapon_def", "")
        if not dn:
            continue
        grouped[(dn, r.get("mode", "Normal"))].append(r)

    def meta_for(dn, rows):
        st = static_map.get(dn) or {}
        pid = (st.get("pid") or (rows[0].get("mod_package_id") if rows else "") or "unknown").lower()
        mname = st.get("modName") or mod_names.get(pid, pid)
        lbl = wep_labels.get(dn) or st.get("label") or (rows[0].get("weapon_label") if rows else "") or ""
        return st, pid, mname, lbl

    def pick_best(rows, **conds):
        best = None
        best_dps = -1.0
        for r in rows:
            ok = True
            for k, v in conds.items():
                if k in ("skill", "target_cover"):
                    if ival(r, k, 0) != v:
                        ok = False
                        break
                else:
                    if r.get(k) != v:
                        ok = False
                        break
            if ok:
                d = fval(r, "measured_dps")
                if best is None or d > best_dps:
                    best = r
                    best_dps = d
        return best

    t_base, t_dark, t_f30, t_f35, t_kb = [], [], [], [], []
    if not grouped and static_map:
        for dn, st in static_map.items():
            pid = (st.get("pid") or "unknown").lower()
            mname = st.get("modName") or mod_names.get(pid, pid)
            lbl = wep_labels.get(dn) or st.get("label") or dn
            rng = float(st.get("range", 0) or 0)
            cost = float(st.get("silverCostEst", 0) or 0)
            tech = st.get("techTier", "")
            search_txt = f"{dn} {lbl} Static {mname} {pid}".lower()
            p1 = round(float(st.get("p1_realCata", 0.0) or 0.0), 2)
            p4 = round(float(st.get("p4_darkCentSingle", 0.0) or 0.0), 2)
            t_base.append({
                "defName": dn, "label": lbl, "mode": "Static", "pid": pid, "modName": mname, "search": search_txt,
                "dps": p1, "theo": p1, "eta": None,
                "hitRate": None, "vitalRate": None,
                "dmg3s": round(float(st.get("early3sDmgCata", 0.0) or 0.0), 1),
                "volley": round(float(st.get("volleyAlphaCata", 0.0) or 0.0), 1),
                "cyc": round(float(st.get("cycleBase", 0.0) or 0.0), 2),
                "range": round(rng, 1), "cost": round(cost, 0), "techTier": tech,
            })
            t_dark.append({
                "defName": dn, "label": lbl, "mode": "Static", "pid": pid, "modName": mname, "search": search_txt,
                "dps": p4,
                "swarmDps": round(float(st.get("p4_darkCentWithStray", 0.0) or 0.0), 2),
                "theoDark": p4,
                "ratio": round(float(st.get("metaInflationRatio", 0.0) or 0.0), 2),
                "hitRate": round(float(st.get("p4_hitChanceCent", 0.0) or 0.0) * 100, 1),
                "dmg3s": round(float(st.get("early3sDmgCata", 0.0) or 0.0), 1),
                "volley": round(float(st.get("volleyAlphaCata", 0.0) or 0.0), 1),
                "cyc": round(float(st.get("cycleHyper", 0.0) or 0.0), 2),
                "range": round(rng, 1),
            })
            if not st.get("isMelee"):
                lg = st.get("legendary") or {}
                t_f30.append({
                    "defName": dn, "label": lbl, "mode": "Static", "pid": pid, "modName": mname, "search": search_txt,
                    "dpsBase": round(float(lg.get("fixed30_s20", 0.0) or 0.0), 2),
                    "dpsHyper": round(float(lg.get("fixed30_s20_hyper", 0.0) or 0.0), 2),
                    "range": round(rng, 1),
                    "hitRate": None,
                    "dmg5s": round(float(lg.get("early5sDmgCata", 0.0) or 0.0), 1),
                    "volley": round(float(lg.get("volleyAlphaCata", 0.0) or 0.0), 1),
                    "cost": round(cost, 0),
                })
                t_f35.append({
                    "defName": dn, "label": lbl, "mode": "Static", "pid": pid, "modName": mname, "search": search_txt,
                    "dpsBase": round(float(lg.get("fixed35_s20", 0.0) or 0.0), 2),
                    "dpsHyper": round(float(lg.get("fixed35_s20_hyper", 0.0) or 0.0), 2),
                    "range": round(rng, 1),
                    "hitRate": None,
                    "dmg5s": round(float(lg.get("early5sDmgCata", 0.0) or 0.0), 1),
                    "volley": round(float(lg.get("volleyAlphaCata", 0.0) or 0.0), 1),
                    "cost": round(cost, 0),
                })
    for (dn, mode), rows in grouped.items():
        st, pid, mname, lbl = meta_for(dn, rows)
        rng = float(st.get("range", 0) or 0)
        cost = float(st.get("silverCostEst", 0) or 0)
        tech = st.get("techTier", "")
        search_txt = f"{dn} {lbl} {mode} {mname} {pid}".lower()

        r_base = pick_best(rows, scenario="R1_Standard", profile="Baseline", target_armor="Cataphract", skill=10, target_cover=0)
        if r_base:
            theo = float(st.get("p1_realCata", 0.0) or 0.0)
            dps = round(fval(r_base, "measured_dps"), 2)
            eta = round(dps / theo, 2) if (theo > 0.05 and mode == "Normal" and not st.get("isMelee")) else None
            t_base.append({
                "defName": dn, "label": lbl, "mode": mode, "pid": pid, "modName": mname, "search": search_txt,
                "dps": dps, "theo": round(theo, 2) if theo > 0 else None, "eta": eta,
                "hitRate": round(fval(r_base, "hit_rate") * 100, 1),
                "vitalRate": round(fval(r_base, "vital_hit_rate") * 100, 1),
                "dmg3s": round(fval(r_base, "dmg_first_3s"), 1),
                "volley": round(fval(r_base, "first_volley_dmg"), 1),
                "cyc": round(fval(r_base, "measured_cycle_sec"), 2),
                "range": round(rng, 1), "cost": round(cost, 0), "techTier": tech,
            })

        r_dark = pick_best(rows, scenario="R1_Standard", profile="HyperSpeedDarkCentipede")
        if r_dark:
            r_sw = pick_best(rows, scenario="R2_Swarm", profile="HyperSpeedDarkCentipede")
            d_dps = round(fval(r_dark, "measured_dps"), 2)
            b_ref = max(0.1, fval(r_base, "measured_dps")) if r_base else None
            t_dark.append({
                "defName": dn, "label": lbl, "mode": mode, "pid": pid, "modName": mname, "search": search_txt,
                "dps": d_dps,
                "swarmDps": round(fval(r_sw, "measured_dps"), 2) if r_sw else None,
                "theoDark": round(float(st.get("p4_darkCentSingle", 0.0) or 0.0), 2) if st.get("p4_darkCentSingle") else None,
                "ratio": round(d_dps / b_ref, 2) if b_ref else None,
                "hitRate": round(fval(r_dark, "hit_rate") * 100, 1),
                "dmg3s": round(fval(r_dark, "dmg_first_3s"), 1),
                "volley": round(fval(r_dark, "first_volley_dmg"), 1),
                "cyc": round(fval(r_dark, "measured_cycle_sec"), 2),
                "range": round(rng, 1),
            })

        r_f30_b = pick_best(rows, scenario="R1_Fixed30", profile="Baseline")
        r_f30_h = pick_best(rows, scenario="R1_Fixed30", profile="HyperSpeed")
        if r_f30_b or r_f30_h:
            ref30 = r_f30_h or r_f30_b
            t_f30.append({
                "defName": dn, "label": lbl, "mode": mode, "pid": pid, "modName": mname, "search": search_txt,
                "dpsBase": round(fval(r_f30_b, "measured_dps"), 2) if r_f30_b else 0.0,
                "dpsHyper": round(fval(r_f30_h, "measured_dps"), 2) if r_f30_h else 0.0,
                "range": round(rng, 1),
                "hitRate": round(fval(ref30, "hit_rate") * 100, 1),
                "dmg5s": round(fval(ref30, "dmg_first_5s"), 1),
                "volley": round(fval(ref30, "first_volley_dmg"), 1),
                "cost": round(cost, 0),
            })

        r_f35_b = pick_best(rows, scenario="R1_Fixed35", profile="Baseline")
        r_f35_h = pick_best(rows, scenario="R1_Fixed35", profile="HyperSpeed")
        if r_f35_b or r_f35_h:
            ref35 = r_f35_h or r_f35_b
            t_f35.append({
                "defName": dn, "label": lbl, "mode": mode, "pid": pid, "modName": mname, "search": search_txt,
                "dpsBase": round(fval(r_f35_b, "measured_dps"), 2) if r_f35_b else 0.0,
                "dpsHyper": round(fval(r_f35_h, "measured_dps"), 2) if r_f35_h else 0.0,
                "range": round(rng, 1),
                "hitRate": round(fval(ref35, "hit_rate") * 100, 1),
                "dmg5s": round(fval(ref35, "dmg_first_5s"), 1),
                "volley": round(fval(ref35, "first_volley_dmg"), 1),
                "cost": round(cost, 0),
            })

        r_arc_b = pick_best(rows, scenario="R4A_KillboxArc", profile="Baseline")
        r_arc_d = pick_best(rows, scenario="R4A_KillboxArc", profile="HyperSpeedDarkCentipede")
        r_chk = pick_best(rows, scenario="R4A_KillboxChoke", profile="Baseline")
        if r_arc_b or r_arc_d or r_chk:
            kb_list = [x for x in (r_arc_b, r_arc_d, r_chk) if x]
            ff_max = max(fval(x, "friendly_dmg") for x in kb_list)
            bldg_max = max(fval(x, "building_dmg") for x in kb_list)
            t_kb.append({
                "defName": dn, "label": lbl, "mode": mode, "pid": pid, "modName": mname, "search": search_txt,
                "arcBaseDps": round(fval(r_arc_b, "measured_dps"), 2) if r_arc_b else None,
                "arcDarkDps": round(fval(r_arc_d, "measured_dps"), 2) if r_arc_d else None,
                "chokeDps": round(fval(r_chk, "measured_dps"), 2) if r_chk else None,
                "ffDmg": round(ff_max, 1),
                "bldgDmg": round(bldg_max, 1),
                "range": round(rng, 1),
            })

    t_base.sort(key=lambda x: -x["dps"])
    t_dark.sort(key=lambda x: -x["dps"])
    t_f30.sort(key=lambda x: (-x["dpsHyper"], -x["dpsBase"]))
    t_f35.sort(key=lambda x: (-x["dpsHyper"], -x["dpsBase"]))
    t_kb.sort(key=lambda x: -(x["arcDarkDps"] or x["arcBaseDps"] or x["chokeDps"] or 0.0))

    anom_rows = []
    for a in weapon_anomalies:
        dn = a.get("defName") or a.get("subject", "")
        lbl = a.get("label") or wep_labels.get(dn, "")
        pid = a.get("pid", "unknown")
        mname = a.get("modName") or mod_names.get(pid, pid)
        anom_rows.append({
            "severity": a.get("severity", "MEDIUM"),
            "category": a.get("category", ""),
            "defName": dn,
            "label": lbl,
            "mode": a.get("mode", ""),
            "pid": pid,
            "modName": mname,
            "evidence": a.get("evidence", ""),
            "diagnosis": a.get("diagnosis", ""),
            "suggestion": a.get("suggestion", ""),
            "search": f"{dn} {lbl} {a.get('mode','')} {a.get('category','')} {mname} {pid}".lower(),
        })

    return {
        "baseline_cata": t_base,
        "dark_centipede": t_dark,
        "fixed30_leg": t_f30,
        "fixed35_leg": t_f35,
        "killbox_r4a": t_kb,
        "anomalies": anom_rows,
    }


def render_png_bar(path, title, items, color=(59, 130, 246), top_n=25):
    if not HAS_PIL or not items:
        return
    top = items[:top_n]
    w, row_h = 1040, 28
    h = 70 + len(top) * row_h
    img = Image.new("RGB", (w, h), (15, 23, 42))
    draw = ImageDraw.Draw(img)
    f_t = _load_zh_font(16, bold=True)
    f_r = _load_zh_font(12, bold=False)
    draw.text((20, 16), title, fill=(248, 250, 252), font=f_t)
    max_v = max(0.1, max(v for _, v in top))
    left_pad, right_pad = 380, 95
    for i, (lbl, val) in enumerate(top):
        y = 55 + i * row_h
        bw = int((val / max_v) * (w - left_pad - right_pad))
        draw.text((16, y + 5), (lbl[:40] + ".." if len(lbl) > 42 else lbl), fill=(203, 213, 225), font=f_r)
        draw.rectangle([left_pad, y + 4, left_pad + max(2, bw), y + 19], fill=color)
        draw.text((left_pad + bw + 8, y + 5), f"{val:.1f}", fill=(241, 245, 249), font=f_r)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    img.save(path)


def generate_report(outbox_dirs, report_out_dir=None):
    base_dir = report_out_dir or os.path.join(outbox_dirs[0], "report")
    report_dir = base_dir if os.path.basename(base_dir) == "report" else os.path.join(base_dir, "report")
    charts_dir = os.path.join(report_dir, "charts")
    os.makedirs(charts_dir, exist_ok=True)

    static_data, mech_turret_data, manifest, fidelity, range_rows, arena_matches, arena_pks = load_merged_outboxes(outbox_dirs)
    mod_lock_meta = load_mod_lock_meta(outbox_dirs)
    static_map = {w["defName"]: w for w in static_data.get("weapons", [])}
    fac_labels_zh, pk_labels_zh, wep_labels_zh, _, mod_names_zh = build_zh_label_maps(manifest, static_data, range_rows)

    bt_bundle = compute_bt_and_extensions(arena_matches, arena_pks, manifest, range_rows, static_map)
    for fr in bt_bundle["factionRecords"]:
        fr["label"] = pick_better_label(fr.get("label", ""), fac_labels_zh.get(fr["faction"], ""), fr["faction"])
    for ev in bt_bundle["evpRows"]:
        ev["label"] = pick_better_label(ev.get("label", ""), fac_labels_zh.get(ev["faction"], ""), ev["faction"])
    for pk in bt_bundle["pkSummary"]:
        pk["factionLabel"] = fac_labels_zh.get(pk["faction"], "")
        pk["pawnKindLabel"] = pk_labels_zh.get(pk["pawnKind"], "")

    fac_to_mod = {fr["faction"]: fr["pid"] for fr in bt_bundle["factionRecords"]}
    mod_scores = compute_mod_empire_scores_bt(manifest, bt_bundle, static_map, range_rows)
    mismatch_audit = audit_design_mismatches(static_map)
    anomalies = reverse_solve_anomalies(
        static_map, range_rows, bt_bundle["pkSummary"], fidelity,
        fac_to_mod=fac_to_mod, fac_labels=fac_labels_zh, pk_labels=pk_labels_zh,
        wep_labels=wep_labels_zh, mod_names=mod_names_zh,
    )

    export_decoupled_jsons(report_dir, outbox_dirs, fidelity, bt_bundle, mod_scores, static_data, mech_turret_data, range_rows, arena_matches, mod_lock_meta=mod_lock_meta)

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

    def fmt_wep_chart_lbl(dn, mode="", suffix=""):
        base = def_with_label_text(dn, wep_labels_zh.get(dn, ""))
        m_tag = f"[{mode}]" if mode and mode != "Normal" else ""
        return f"{base}{m_tag}{suffix}"

    base_board, dark_board, fixed30_board, scatter_pts = [], [], [], []
    for r in range_rows:
        dn = r["weapon_def"]
        mode = r["mode"]
        lbl = fmt_wep_chart_lbl(dn, mode)
        dps = fval(r, "measured_dps")
        if r["scenario"] == "R1_Standard" and r["profile"] == "Baseline" and r["target_armor"] == "Cataphract" and ival(r, "skill", 10) == 10 and ival(r, "target_cover", 0) == 0:
            base_board.append((lbl, dps))
            st = static_map.get(dn)
            if st and mode == "Normal" and not st.get("isMelee"):
                th = float(st.get("p1_realCata", 0.0))
                is_anom = (dps / max(0.1, th) > 1.35) or (dps / max(0.1, th) < 0.65)
                scatter_pts.append((def_with_label_text(dn, wep_labels_zh.get(dn, "")), th, dps, is_anom))
        elif r["scenario"] == "R1_Standard" and r["profile"] == "HyperSpeedDarkCentipede":
            dark_board.append((lbl, dps))
        elif r["scenario"] == "R1_Fixed30" and r["profile"] == "Baseline":
            fixed30_board.append((fmt_wep_chart_lbl(dn, mode, f"({r['quality']})"), dps))

    if not base_board and static_map:
        base_board = [(fmt_wep_chart_lbl(w["defName"]), w["p1_realCata"]) for w in static_map.values()]
    if not dark_board and static_map:
        dark_board = [(fmt_wep_chart_lbl(w["defName"]), w["p4_darkCentSingle"]) for w in static_map.values()]
    if not fixed30_board and static_map:
        fixed30_board = [(fmt_wep_chart_lbl(w["defName"]), (w.get("legendary") or {}).get("fixed30_s20", 0.0)) for w in static_map.values() if not w.get("isMelee")]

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
            [(def_with_label_text(fr["faction"], fr.get("label", "")), fr[key]) for fr in prim_facs if fr.get(key) is not None],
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

    mod_chart_items = [(f"{m['modName'][:32]}", m["empireComposite"]) for m in mod_scores]

    render_killbox_diagrams(charts_dir)
    render_png_bar(os.path.join(charts_dir, "baseline_cataphract_dps.png"), "Baseline vs Cataphract DPS (Aim=1.0, Day)", base_board, (56, 189, 248))
    render_png_bar(os.path.join(charts_dir, "hyperspeed_dark_centipede_dps.png"), "HyperSpeed (-99%) + Darkness vs Centipede DPS", dark_board, (249, 115, 22))
    render_png_bar(os.path.join(charts_dir, "legendary_fixed30_dps.png"), "Fixed 30-Tile Engagement Line DPS (Skill 20)", fixed30_board, (34, 197, 94))
    default_bt_png = sorted(
        [(def_with_label_text(fr["faction"], fr.get("label", "")), fr[default_key]) for fr in prim_facs if fr.get(default_key) is not None],
        key=lambda x: -x[1],
    )
    render_png_bar(os.path.join(charts_dir, "arena_bt_elo.png"), f"{default_tier}pt Regularized Bradley-Terry Elo (Empire = 1000)", default_bt_png, (168, 85, 247), top_n=max(25, len(default_bt_png)))
    render_png_bar(os.path.join(charts_dir, "mod_empire_index.png"), "Mod Composite Strength Index (Empire = 100)", mod_chart_items, (234, 179, 8), top_n=45)

    prim_rows_html = "".join(
        f"<tr data-pid='{html_lib.escape(fr['pid'], quote=True)}' "
        f"data-search='{html_lib.escape((fr['faction'] + ' ' + fr.get('label', '') + ' ' + fr['modName'] + ' ' + fr['pid']).lower(), quote=True)}' "
        f"data-elo1500='{'' if fr['elo1500'] is None else fr['elo1500']}' "
        f"data-elo5500='{'' if fr['elo5500'] is None else fr['elo5500']}' "
        f"data-elo10000='{'' if fr['elo10000'] is None else fr['elo10000']}'>"
        f"<td class='rank-col'>{i}</td><td>{def_with_label_html(fr['faction'], fr.get('label', ''))}</td><td>{html_lib.escape(fr['modName'])}</td>"
        f"<td>{fmt_elo_cell(fr['elo1500'], fr['ci1500'])}</td>"
        f"<td>{fmt_elo_cell(fr['elo5500'], fr['ci5500'])}</td>"
        f"<td>{fmt_elo_cell(fr['elo10000'], fr['ci10000'])}</td>"
        f"<td>{html_lib.escape(fr['quadrant'])}</td><td>{html_lib.escape(fr['varianceTag'])}</td></tr>"
        for i, fr in enumerate(prim_sorted, 1)
    )
    evp_rows_html = "".join(
        f"<tr data-pid='{html_lib.escape(e['pid'], quote=True)}' "
        f"data-search='{html_lib.escape((e['faction'] + ' ' + e.get('label', '') + ' ' + e['modName'] + ' ' + e['pid']).lower(), quote=True)}'>"
        f"<td>{i}</td><td>{def_with_label_html(e['faction'], e.get('label', ''))}</td><td>{html_lib.escape(e['modName'])}</td>"
        f"<td>{e['matches']}</td><td>{e['breachRate']*100:.1f}%</td><td>{e['avgDefLoss']*100:.1f}%</td>"
        f"<td>{e['avgBldgDmg']:.0f}</td><td>{e['avgInstakills']:.2f}</td><td><b>{e['evpEmpireIndex']:.1f}</b></td></tr>"
        for i, e in enumerate(bt_bundle["evpRows"][:60], 1)
    )

    faction_anomalies = [a for a in anomalies if a.get("category") in ("CombatPowerMispricing", "FastStepperFidelity")]
    weapon_anomalies = [a for a in anomalies if a.get("category") not in ("CombatPowerMispricing", "FastStepperFidelity")]

    def render_faction_anom_rows(items):
        if not items:
            return "<tr class='empty-row'><td colspan='7'>未检出显著异常。</td></tr>"
        return "".join(
            f"<tr data-pid='{html_lib.escape(a.get('pid','unknown'), quote=True)}' "
            f"data-search='{html_lib.escape((a.get('defName','') + ' ' + a.get('label','') + ' ' + a.get('modName','') + ' ' + a.get('pid','') + ' ' + a.get('category','')).lower(), quote=True)}'>"
            f"<td><span class='badge-{html_lib.escape(a['severity'])}'>{html_lib.escape(a['severity'])}</span></td>"
            f"<td>{html_lib.escape(a['category'])}</td>"
            f"<td>{def_with_label_html(a.get('defName') or a['subject'], a.get('label', ''))}</td>"
            f"<td>{html_lib.escape(a.get('modName',''))}</td>"
            f"<td>{html_lib.escape(a['evidence'])}</td>"
            f"<td>{html_lib.escape(a['diagnosis'])}</td>"
            f"<td>{html_lib.escape(a['suggestion'])}</td></tr>"
            for a in items[:200]
        )

    faction_anom_rows_html = render_faction_anom_rows(faction_anomalies)
    has_live_range = len(range_rows) > 0
    weapon_src_tag = "实测" if has_live_range else "静态理论（本轮未跑实机打靶）"
    wtab_base_desc = (
        "工况：Baseline (Aim=1.0, 白天, 普通品质, 10级射术, 目标全身骑士甲, 无掩体)。支持点击表头数值列排序。"
        if has_live_range else
        "工况：Baseline (Aim=1.0, 白天, 普通品质, 10级射术, 目标全身骑士甲, 无掩体)｜当前数据为静态理论（本轮未跑实机打靶）。支持点击表头数值列排序。"
    )
    wtab_dark_desc = (
        "工况：HyperSpeedDarkCentipede (-99% 瞄准 + 暗黑战斗 +0.25 命中偏移 + 机械蜈蚣 2.0x 体型 / 72%锐 / 200%火抗)。"
        if has_live_range else
        "工况：HyperSpeedDarkCentipede (-99% 瞄准 + 暗黑战斗 +0.25 命中偏移 + 机械蜈蚣 2.0x 体型 / 72%锐 / 200%火抗)｜当前数据为静态理论（本轮未跑实机打靶）。"
    )
    wtab_f30_desc = (
        "工况：R1_Fixed30（30 格固定阵地线，传奇品质 ×1.5，20 级射术，骑士甲）。射程 <30 格无法接敌记 0。"
        if has_live_range else
        "工况：R1_Fixed30（30 格固定阵地线，传奇品质 ×1.5，20 级射术，骑士甲）｜当前数据为静态理论（本轮未跑实机打靶）。射程 <30 格无法接敌记 0。"
    )
    wtab_f35_desc = (
        "工况：R1_Fixed35（35 格反速射/反机械族压制线，传奇品质 ×1.5，20 级射术，骑士甲）。射程 <35 格记 0。"
        if has_live_range else
        "工况：R1_Fixed35（35 格反速射/反机械族压制线，传奇品质 ×1.5，20 级射术，骑士甲）｜当前数据为静态理论（本轮未跑实机打靶）。射程 <35 格记 0。"
    )
    wtab_base_dps_lbl = "实测 DPS" if has_live_range else "静态理论 DPS"
    wtab_dark_dps_lbl = "单靶实测 DPS" if has_live_range else "单靶静态 DPS"
    weapon_tabs_payload = build_weapon_tabs_payload(range_rows, static_map, wep_labels_zh, mod_names_zh, weapon_anomalies)
    weapon_tabs_json = json.dumps(weapon_tabs_payload, ensure_ascii=False).replace("</", "<\\/")
    matrix_payload = build_matrix_payload(arena_matches, bt_bundle["factionRecords"], bt_bundle["matchups"])
    matrix_json = json.dumps(matrix_payload, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    matrix_n = len(matrix_payload["factions"])
    matrix_tier_btns_html = (
        '<button type="button" class="tab-btn active" data-mtier="all" onclick="switchMatrixTier(\'all\', this)">全三档汇总</button>'
        + "".join(
            f'<button type="button" class="tab-btn" data-mtier="{t}" onclick="switchMatrixTier(\'{t}\', this)">{t}pt</button>'
            for t in matrix_payload["tiers"]
        )
    )

    mod_options_map = {}
    for fr in prim_facs:
        mod_options_map[fr["pid"]] = fr["modName"]
    for ev in bt_bundle["evpRows"]:
        mod_options_map.setdefault(ev["pid"], ev["modName"])
    for key in ("baseline_cata", "dark_centipede", "fixed30_leg", "fixed35_leg", "killbox_r4a", "anomalies"):
        for row in weapon_tabs_payload.get(key, []):
            pid = row.get("pid") or "unknown"
            mod_options_map.setdefault(pid, row.get("modName") or pid)
    sorted_mods = sorted(
        mod_options_map.items(),
        key=lambda kv: (0 if kv[0].startswith("ludeon.rimworld") else 1, (kv[1] or kv[0]).lower())
    )
    mod_options_html = "".join(
        f"<option value='{html_lib.escape(pid, quote=True)}'>{html_lib.escape(mname)} ({html_lib.escape(pid)})</option>"
        for pid, mname in sorted_mods if pid
    )

    elo_tabs_html = "".join(
        f"<button type='button' class='tab-btn{' active' if pt == default_tier else ''}' onclick=\"switchEloChart({pt}, this)\">{pt}pt 独立 Elo</button>"
        for pt, _ in tier_defs
    )
    elo_panels_html = "".join(
        f"<div id='elo-panel-{pt}' class='elo-panel' style='display:{'block' if pt == default_tier else 'none'}'>{tier_chart_svgs[pt]}</div>"
        for pt, _ in tier_defs
    )

    mod_count_val = mod_lock_meta.get("activeModCount") if mod_lock_meta else None
    mod_count_label = f"{mod_count_val}-Mod" if mod_count_val else "全模组"
    lock_badge_html = (
        f"🔒 模组锁定：<code>{html_lib.escape(str(mod_lock_meta.get('lockedAtLocal')))}</code> "
        f"({mod_lock_meta.get('activeModCount', '?')} Mods · <code>#{html_lib.escape(str(mod_lock_meta.get('lockShortHash') or ''))}</code>)"
        if mod_lock_meta
        else "🔓 模组锁定：未记录"
    )
    html = f"""<!DOCTYPE html><html lang="zh-CN" data-theme="dark"><head><meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>RimBench {mod_count_label} 三档独立 BT Elo 与武器评测看板</title>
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
  --bg-input: #0b1220;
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
  --switch-track: #1e293b;
  --switch-knob: #f8fafc;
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
  --bg-input: #ffffff;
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
  --switch-track: #cbd5e1;
  --switch-knob: #ffffff;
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
body{{font-family:-apple-system,BlinkMacSystemFont,'Segoe UI','Microsoft YaHei',sans-serif;background:var(--bg-page);color:var(--text-body);margin:0;padding:18px 24px 36px;line-height:1.5;transition:background .2s ease,color .2s ease;}}
h1,h2,h3{{color:var(--text-primary);margin-top:20px;}}
code{{background:var(--code-bg);color:var(--code-text);padding:1px 5px;border-radius:4px;font-size:0.90em;}}
.def-label{{color:var(--text-secondary);font-size:0.93em;margin-left:4px;}}
.top-nav{{position:sticky;top:10px;z-index:200;display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:12px;background:var(--bg-header);backdrop-filter:blur(10px);border:1px solid var(--border-strong);border-radius:12px;padding:10px 14px;margin-bottom:14px;box-shadow:0 4px 16px rgba(0,0,0,0.12);}}
.view-switcher{{display:flex;flex-wrap:wrap;gap:8px;align-items:center;}}
.view-btn{{display:inline-flex;align-items:center;gap:6px;background:var(--bg-surface);color:var(--text-secondary);border:1px solid var(--border-strong);border-radius:8px;padding:7px 14px;font-size:13.5px;font-weight:600;cursor:pointer;transition:all .15s ease;}}
.view-btn:hover{{background:var(--bg-surface-hover);color:var(--text-primary);}}
.view-btn.active{{background:var(--accent);border-color:var(--accent-border);color:#fff;}}
.view-count{{background:rgba(15,23,42,0.22);padding:1px 7px;border-radius:999px;font-size:11.5px;font-weight:600;}}
[data-theme="light"] .view-btn:not(.active) .view-count{{background:rgba(15,23,42,0.08);}}
.theme-switch-wrap{{display:inline-flex;align-items:center;gap:8px;}}
.theme-switch-text{{font-size:12.5px;color:var(--text-secondary);font-weight:600;user-select:none;}}
.theme-switch{{position:relative;display:inline-block;width:60px;height:30px;cursor:pointer;}}
.theme-switch input{{opacity:0;width:0;height:0;position:absolute;}}
.switch-track{{position:absolute;inset:0;background:var(--switch-track);border:1px solid var(--border-strong);border-radius:999px;display:flex;align-items:center;justify-content:space-between;padding:0 7px;transition:background .22s ease,border-color .22s ease;box-sizing:border-box;}}
.switch-icon{{font-size:13px;line-height:1;user-select:none;z-index:1;}}
.switch-knob{{position:absolute;top:3px;left:3px;width:22px;height:22px;border-radius:50%;background:var(--switch-knob);box-shadow:0 2px 5px rgba(0,0,0,0.28);transition:transform .22s cubic-bezier(.4,0,.2,1);z-index:2;}}
.theme-switch input:checked + .switch-track{{background:#fef08a;border-color:#eab308;}}
.theme-switch input:checked + .switch-track .switch-knob{{transform:translateX(30px);background:#ffffff;}}
.filter-bar{{display:flex;flex-wrap:wrap;gap:10px;align-items:center;background:var(--bg-card);border:1px solid var(--border);border-radius:10px;padding:10px 14px;margin-bottom:16px;}}
.filter-label{{font-size:12.5px;color:var(--text-muted);font-weight:600;}}
.filter-select,.filter-input{{background:var(--bg-input);color:var(--text-body);border:1px solid var(--border-strong);border-radius:7px;padding:6px 10px;font-size:13px;outline:none;}}
.filter-select{{min-width:240px;max-width:380px;}}
.filter-input{{min-width:220px;flex:1;max-width:340px;}}
.filter-select:focus,.filter-input:focus{{border-color:var(--accent-border);}}
.filter-summary{{margin-left:auto;font-size:12.5px;color:var(--text-muted);}}
.subtitle{{color:var(--text-secondary);margin-top:-6px;}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(440px,1fr));gap:18px;margin:18px 0;}}
.card{{background:var(--bg-card);border:1px solid var(--border);border-radius:12px;padding:16px;overflow-x:auto;}}
.badge-HIGH,.badge-CRITICAL{{background:var(--badge-high-bg);color:var(--badge-high-text);padding:2px 8px;border-radius:6px;font-size:12px;font-weight:600;white-space:nowrap;}}
.badge-MEDIUM{{background:var(--badge-med-bg);color:var(--badge-med-text);padding:2px 8px;border-radius:6px;font-size:12px;font-weight:600;white-space:nowrap;}}
table{{width:100%;border-collapse:collapse;font-size:13px;}} th,td{{border-bottom:1px solid var(--border);padding:6px 8px;text-align:left;vertical-align:top;}}
tbody tr:hover{{background:var(--row-hover);}}
th{{color:var(--text-muted);white-space:nowrap;}} .empty{{color:var(--text-empty);padding:24px;text-align:center;}}
.ci{{color:var(--text-muted);font-size:11.5px;}}
.tab-bar,.sort-bar{{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:10px;align-items:center;}}
.sort-label{{color:var(--text-muted);font-size:12.5px;}}
.tab-btn,.sort-btn{{background:var(--bg-surface);color:var(--text-secondary);border:1px solid var(--border-strong);border-radius:6px;padding:5px 11px;font-size:12.5px;cursor:pointer;transition:all .15s ease;}}
.tab-btn:hover,.sort-btn:hover{{background:var(--bg-surface-hover);color:var(--text-primary);}}
.tab-btn.active,.sort-btn.active{{background:var(--accent);border-color:var(--accent-border);color:#fff;font-weight:600;}}
.tab-count{{opacity:0.85;font-size:11px;margin-left:3px;}}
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
.kb-gallery{{display:grid;grid-template-columns:repeat(auto-fit,minmax(420px,1fr));gap:16px;margin-top:14px;}}
.kb-fig{{background:var(--bg-surface);border:1px solid var(--border-strong);border-radius:10px;padding:10px;text-align:center;margin:0;}}
.kb-fig img{{width:100%;height:auto;border-radius:6px;cursor:zoom-in;display:block;}}
.kb-fig figcaption{{margin-top:8px;font-size:12.5px;color:var(--text-secondary);}}
.more-bar{{display:flex;justify-content:space-between;align-items:center;margin-top:10px;font-size:12.5px;color:var(--text-muted);}}
.matrix-controls{{display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin-bottom:12px;}}
.matrix-legend{{display:flex;flex-wrap:wrap;gap:10px;align-items:center;font-size:12px;color:var(--text-muted);margin-left:auto;}}
.mx-swatch{{display:inline-flex;align-items:center;gap:4px;}}
.mx-dot{{width:12px;height:12px;border-radius:3px;display:inline-block;border:1px solid var(--border-strong);}}
.mx-detail{{background:var(--bg-surface);border:1px solid var(--border-strong);border-radius:10px;padding:12px 14px;margin-bottom:12px;font-size:13px;}}
.mx-detail-head{{display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin-bottom:8px;}}
.mx-detail-title{{font-weight:700;color:var(--text-primary);font-size:14px;}}
.mx-detail-hint{{color:var(--text-muted);}}
.mx-badge-win{{background:#166534;color:#dcfce7;padding:2px 7px;border-radius:5px;font-size:11.5px;font-weight:700;white-space:nowrap;}}
.mx-badge-loss{{background:#991b1b;color:#fee2e2;padding:2px 7px;border-radius:5px;font-size:11.5px;font-weight:700;white-space:nowrap;}}
.mx-badge-draw{{background:#854d0e;color:#fef9c3;padding:2px 7px;border-radius:5px;font-size:11.5px;font-weight:700;white-space:nowrap;}}
.mx-badge-zero{{background:#b45309;color:#fef3c7;padding:1px 6px;border-radius:5px;font-size:11px;font-weight:600;margin-left:5px;white-space:nowrap;}}
[data-theme="light"] .mx-badge-win{{background:#dcfce7;color:#166534;}}
[data-theme="light"] .mx-badge-loss{{background:#fee2e2;color:#991b1b;}}
[data-theme="light"] .mx-badge-draw{{background:#fef9c3;color:#854d0e;}}
[data-theme="light"] .mx-badge-zero{{background:#fef3c7;color:#92400e;}}
.matrix-wrap{{max-height:70vh;overflow:auto;border:1px solid var(--border-strong);border-radius:10px;position:relative;background:var(--bg-card);}}
.matrix-table{{border-collapse:separate;border-spacing:0;font-size:11.5px;width:max-content;min-width:100%;}}
.matrix-table th,.matrix-table td{{padding:0;vertical-align:middle;}}
.matrix-table thead th.mx-corner{{position:sticky;top:0;left:0;z-index:30;background:var(--bg-card);border-right:1px solid var(--border-strong);border-bottom:1px solid var(--border-strong);padding:6px 8px;color:var(--text-muted);font-weight:600;text-align:left;min-width:210px;}}
.matrix-table thead th.mx-col-hdr{{position:sticky;top:0;z-index:20;background:var(--bg-card);border-right:1px solid var(--border);border-bottom:1px solid var(--border-strong);padding:5px 2px 6px;cursor:pointer;color:var(--text-secondary);font-weight:500;text-align:center;vertical-align:bottom;min-width:32px;max-width:36px;}}
.matrix-table thead th.mx-col-hdr .mx-col-inner{{display:inline-flex;flex-direction:column;align-items:center;gap:3px;}}
.matrix-table thead th.mx-col-hdr .mx-col-rank{{font-size:10px;color:var(--text-muted);line-height:1;font-variant-numeric:tabular-nums;}}
.matrix-table thead th.mx-col-hdr .mx-vlabel{{writing-mode:vertical-rl;text-orientation:mixed;display:inline-block;max-height:132px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;line-height:1.15;letter-spacing:0.5px;}}
.matrix-table tbody th.mx-row-hdr{{position:sticky;left:0;z-index:10;background:var(--bg-card);border-right:1px solid var(--border-strong);border-bottom:1px solid var(--border);padding:3px 8px;min-width:210px;max-width:255px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;cursor:pointer;font-weight:500;color:var(--text-body);text-align:left;}}
.matrix-table tbody th.mx-row-hdr .mx-rank{{color:var(--text-muted);font-size:10.5px;margin-right:4px;display:inline-block;min-width:20px;}}
.matrix-table td.mx-cell{{min-width:32px;max-width:36px;height:25px;padding:2px 2px;text-align:center;cursor:pointer;font-weight:600;border-right:1px solid var(--border);border-bottom:1px solid var(--border);position:relative;user-select:none;font-variant-numeric:tabular-nums;}}
.mx-win-strong{{background:rgba(22,163,74,0.48);color:#ecfdf5;}}
.mx-win{{background:rgba(22,163,74,0.25);color:#bbf7d0;}}
.mx-even{{background:rgba(234,179,8,0.26);color:#fef08a;}}
.mx-loss{{background:rgba(220,38,38,0.24);color:#fecaca;}}
.mx-loss-strong{{background:rgba(220,38,38,0.46);color:#fef2f2;}}
.mx-diag{{background:var(--bg-surface);color:var(--text-empty);cursor:default!important;}}
.mx-none{{background:transparent;color:var(--text-empty);}}
[data-theme="light"] .mx-win-strong{{background:#86efac;color:#14532d;}}
[data-theme="light"] .mx-win{{background:#dcfce7;color:#166534;}}
[data-theme="light"] .mx-even{{background:#fef9c3;color:#854d0e;}}
[data-theme="light"] .mx-loss{{background:#fee2e2;color:#991b1b;}}
[data-theme="light"] .mx-loss-strong{{background:#fca5a5;color:#7f1d1d;}}
.mx-zero::after{{content:'';position:absolute;top:2px;right:2px;width:5px;height:5px;border-radius:50%;background:#f59e0b;box-shadow:0 0 0 1px rgba(0,0,0,0.35);}}
.mx-row-hl td.mx-cell{{box-shadow:inset 0 1px 0 rgba(129,140,248,0.55),inset 0 -1px 0 rgba(129,140,248,0.55);background-image:linear-gradient(rgba(129,140,248,0.14),rgba(129,140,248,0.14));}}
td.mx-cell.mx-col-hl{{box-shadow:inset 1px 0 0 rgba(129,140,248,0.55),inset -1px 0 0 rgba(129,140,248,0.55);background-image:linear-gradient(rgba(129,140,248,0.14),rgba(129,140,248,0.14));}}
.mx-row-hl td.mx-cell.mx-col-hl{{box-shadow:inset 0 0 0 2px #a5b4fc;background-image:linear-gradient(rgba(129,140,248,0.22),rgba(129,140,248,0.22));z-index:3;}}
.mx-row-hl th.mx-row-hdr,.mx-hdr-hl{{background:var(--bg-surface-hover)!important;color:var(--text-primary)!important;}}
tr.mx-row-locked th.mx-row-hdr,th.mx-col-hdr.mx-col-locked{{background:var(--accent)!important;color:#ffffff!important;font-weight:700;}}
tr.mx-row-locked th.mx-row-hdr .mx-rank,th.mx-col-hdr.mx-col-locked .mx-col-rank{{color:rgba(255,255,255,0.88)!important;}}
tr.mx-row-locked td.mx-cell{{box-shadow:inset 0 2px 0 #818cf8,inset 0 -2px 0 #818cf8;background-image:linear-gradient(rgba(99,102,241,0.22),rgba(99,102,241,0.22));}}
td.mx-cell.mx-col-locked{{box-shadow:inset 2px 0 0 #f59e0b,inset -2px 0 0 #f59e0b;background-image:linear-gradient(rgba(245,158,11,0.20),rgba(245,158,11,0.20));}}
tr.mx-row-locked td.mx-cell.mx-col-locked{{box-shadow:inset 0 0 0 2.5px #fbbf24;background-image:linear-gradient(rgba(251,191,36,0.28),rgba(251,191,36,0.28));z-index:4;}}
[data-theme="light"] .mx-row-hl td.mx-cell{{box-shadow:inset 0 1px 0 rgba(79,70,229,0.45),inset 0 -1px 0 rgba(79,70,229,0.45);background-image:linear-gradient(rgba(79,70,229,0.10),rgba(79,70,229,0.10));}}
[data-theme="light"] td.mx-cell.mx-col-hl{{box-shadow:inset 1px 0 0 rgba(79,70,229,0.45),inset -1px 0 0 rgba(79,70,229,0.45);background-image:linear-gradient(rgba(79,70,229,0.10),rgba(79,70,229,0.10));}}
[data-theme="light"] .mx-row-hl td.mx-cell.mx-col-hl{{box-shadow:inset 0 0 0 2px #4f46e5;}}
[data-theme="light"] tr.mx-row-locked td.mx-cell{{box-shadow:inset 0 2px 0 #4f46e5,inset 0 -2px 0 #4f46e5;background-image:linear-gradient(rgba(79,70,229,0.16),rgba(79,70,229,0.16));}}
[data-theme="light"] td.mx-cell.mx-col-locked{{box-shadow:inset 2px 0 0 #d97706,inset -2px 0 0 #d97706;background-image:linear-gradient(rgba(245,158,11,0.18),rgba(245,158,11,0.18));}}
[data-theme="light"] tr.mx-row-locked td.mx-cell.mx-col-locked{{box-shadow:inset 0 0 0 2.5px #d97706;background-image:linear-gradient(rgba(251,191,36,0.28),rgba(251,191,36,0.28));}}
.mx-selected{{outline:2px solid var(--accent-border);outline-offset:-2px;z-index:5;}}
.mx-check{{display:inline-flex;align-items:center;gap:5px;font-size:12.5px;color:var(--text-secondary);cursor:pointer;user-select:none;}}
.mx-summary-chips{{display:flex;flex-wrap:wrap;gap:6px;margin-top:6px;}}
.mx-chip{{background:var(--bg-card);border:1px solid var(--border-chip);border-radius:6px;padding:2px 8px;font-size:12px;color:var(--text-body);cursor:pointer;}}
.mx-chip:hover{{border-color:var(--accent-border);color:var(--text-primary);}}
</style></head><body>
<div id="sc-tooltip"></div>
<header class="top-nav">
  <div class="view-switcher" role="tablist" aria-label="评测板块切换">
    <button type="button" class="view-btn active" data-view="factions" onclick="switchMainView('factions', true)">⚔️ 派系评测 <span class="view-count">{len(prim_facs)}</span></button>
    <button type="button" class="view-btn" data-view="matrix" onclick="switchMainView('matrix', true)">📊 交叉对阵表 <span class="view-count">{matrix_n}×{matrix_n}</span></button>
    <button type="button" class="view-btn" data-view="weapons" onclick="switchMainView('weapons', true)">🔫 武器评测 <span class="view-count">{len(weapon_tabs_payload['baseline_cata'])}</span></button>
  </div>
  <div class="theme-switch-wrap">
    <span class="theme-switch-text" id="theme-status-label">暗色模式</span>
    <label class="theme-switch" title="切换亮色 / 暗色模式">
      <input type="checkbox" id="theme-toggle" aria-label="切换亮色或暗色模式" onchange="toggleTheme(this.checked)"/>
      <span class="switch-track">
        <span class="switch-icon">🌙</span>
        <span class="switch-icon">☀️</span>
        <span class="switch-knob"></span>
      </span>
    </label>
  </div>
</header>
<h1>RimBench {mod_count_label} 三档独立 Bradley-Terry Elo 与武器评测看板 (Empire = 1000)</h1>
<p class="subtitle">合并目录数：<code>{len(outbox_dirs)}</code> ｜ 加速保真：<b>{html_lib.escape(str((fidelity or {}).get('Summary', '未运行')))}</b> ｜ {lock_badge_html} ｜ 独立 JSON：<code>data/*.json</code></p>

<div class="filter-bar">
  <span class="filter-label">模组筛选：</span>
  <select id="mod-filter" class="filter-select" onchange="applyFilters()">
    <option value="">全部模组 ({len(sorted_mods)} 个)</option>
    {mod_options_html}
  </select>
  <input id="search-filter" class="filter-input" type="search" placeholder="搜索 defName / 中文名 / 模组名..." oninput="applyFilters()"/>
  <button type="button" class="tab-btn" onclick="resetFilters()">重置筛选</button>
  <span id="filter-summary" class="filter-summary"></span>
</div>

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
      <button type="button" class="sort-btn" data-tier="1500" onclick="sortFactionTable('1500', true)">1500pt Elo <span class="s-ind">⇅</span></button>
      <button type="button" class="sort-btn" data-tier="5500" onclick="sortFactionTable('5500', true)">5500pt Elo <span class="s-ind">⇅</span></button>
      <button type="button" class="sort-btn" data-tier="10000" onclick="sortFactionTable('10000', true)">10000pt Elo <span class="s-ind">⇅</span></button>
    </div>
    <table id="prim-elo-table">
      <thead><tr>
        <th>#</th><th>派系 (defName + 译名)</th><th>所属模组</th>
        <th class="sortable" data-tier="1500" onclick="sortFactionTable('1500', true)">1500pt (±CI) <span class="h-ind">⇅</span></th>
        <th class="sortable" data-tier="5500" onclick="sortFactionTable('5500', true)">5500pt (±CI) <span class="h-ind">⇅</span></th>
        <th class="sortable" data-tier="10000" onclick="sortFactionTable('10000', true)">10000pt (±CI) <span class="h-ind">⇅</span></th>
        <th>四象限</th><th>波动标签</th>
      </tr></thead>
      <tbody>{prim_rows_html}</tbody>
    </table>
  </div>
  <h2>独立 R4-B KillboxEvP 攻防破阵榜 (Top {min(60, len(bt_bundle['evpRows']))})</h2>
  <div class="card">
    <table id="evp-table">
      <thead><tr><th>#</th><th>袭击派系 (defName + 译名)</th><th>所属模组</th><th>局数</th><th>破阵率</th><th>守军损失率</th><th>建筑损毁</th><th>场均即死</th><th>EvP 帝国指数</th></tr></thead>
      <tbody>{evp_rows_html}</tbody>
    </table>
    <div class="kb-gallery">
      <figure class="kb-fig">
        <a href="charts/killbox_arc_evp.png" target="_blank"><img src="charts/killbox_arc_evp.png" alt="R4-A 弧形枪线与 R4-B KillboxEvP 实机标准阵地示意图"/></a>
        <figcaption>R4-A 弧形枪线 &amp; R4-B KillboxEvP 标准阵地（24 格射距 · 1 格漏斗入口 + 2 门机枪塔 + 无限电池供电）</figcaption>
      </figure>
      <figure class="kb-fig">
        <a href="charts/killbox_choke.png" target="_blank"><img src="charts/killbox_choke.png" alt="R4-A 近战堵门盒 KillboxChoke 示意图"/></a>
        <figcaption>R4-A 近战堵门盒 KillboxChoke（14 格纵深 · 3v1 近战堵门 + 后排 4 射手 3 格零友伤区）</figcaption>
      </figure>
    </div>
  </div>
  <h2>派系与系统反向异常解算清单 ({len(faction_anomalies)} 项)</h2>
  <div class="card"><table id="faction-anom-table"><thead><tr><th>级别</th><th>类型</th><th>对象 (defName + 译名)</th><th>模组</th><th>实测证据</th><th>反向归因</th><th>建议</th></tr></thead><tbody>{faction_anom_rows_html}</tbody></table></div>
</section>

<section id="view-matrix" class="view-section" style="display:none">
  <h2>派系交叉对阵实际结果表 ({matrix_n} × {matrix_n}，行视角)</h2>
  <div class="card">
    <div class="matrix-controls">
      <div class="tab-bar" id="matrix-tier-tabs" style="margin-bottom:0;">
        {matrix_tier_btns_html}
      </div>
      <label class="filter-label" for="matrix-sort">排序：</label>
      <select id="matrix-sort" class="filter-select" style="min-width:150px;max-width:180px;" onchange="onMatrixControlChange()">
        <option value="elo">按综合 Elo</option>
        <option value="elo10000">按 10000pt Elo</option>
        <option value="elo5500">按 5500pt Elo</option>
        <option value="elo1500">按 1500pt Elo</option>
        <option value="name">按名称 A→Z</option>
      </select>
      <label class="filter-label" for="matrix-focus">聚焦派系：</label>
      <select id="matrix-focus" class="filter-select" style="min-width:200px;max-width:260px;" onchange="onMatrixFocusChange()">
        <option value="">（无 / 显示全部行）</option>
      </select>
      <label class="mx-check"><input type="checkbox" id="matrix-filter-cols" onchange="onMatrixControlChange()"/> 仅显示匹配列</label>
      <button type="button" class="tab-btn" id="matrix-clear-lock" style="display:none;" onclick="clearMatrixLocks()">清除锁定</button>
      <div class="matrix-legend">
        <span class="mx-swatch"><span class="mx-dot mx-win-strong"></span>强优/全胜</span>
        <span class="mx-swatch"><span class="mx-dot mx-win"></span>优势</span>
        <span class="mx-swatch"><span class="mx-dot mx-even"></span>均势/平</span>
        <span class="mx-swatch"><span class="mx-dot mx-loss"></span>劣势</span>
        <span class="mx-swatch"><span class="mx-dot mx-loss-strong"></span>惨败/全负</span>
        <span class="mx-swatch"><span class="mx-dot" style="background:#f59e0b;border-radius:50%;"></span>含空刷(0人)</span>
      </div>
    </div>
    <div id="matrix-detail-card" class="mx-detail">
      <div class="mx-detail-hint">点击任意单元格查看「行派系 vs 列派系」各档位逐场实测结果（胜负、人数、存活、实投点数、输出伤害与时长）；<b>点击行/列标题可锁定/取消高亮整行或整列</b>（同时锁定一行与一列将自动展开交点对阵详情）。顶部「模组筛选 / 搜索」可快速过滤行（勾选「仅显示匹配列」可同步过滤列）。</div>
    </div>
    <div class="matrix-wrap" id="matrix-wrap">
      <table id="cross-matrix-table" class="matrix-table">
        <thead></thead>
        <tbody></tbody>
      </table>
    </div>
  </div>
</section>

<section id="view-weapons" class="view-section" style="display:none">
  <div class="grid">
    <div class="card">{svg_bar_chart(f"白板工况 · 对骑士装甲{weapon_src_tag} DPS 榜", base_board, "DPS", "#38bdf8")}</div>
    <div class="card">{svg_bar_chart(f"极速(-99%)+夜战 · 打机械蜈蚣{weapon_src_tag} DPS 榜", dark_board, "DPS", "#f97316")}</div>
  </div>
  <div class="grid">
    <div class="card">{svg_bar_chart(f"30格固定阵地线{weapon_src_tag} DPS 榜", fixed30_board, "DPS", "#22c55e")}</div>
    <div class="card">{svg_scatter_residual(scatter_pts)}</div>
  </div>
  <h2>武器多模式评测总榜 &amp; 异常清单</h2>
  <div class="card" id="weapon-master-card">
    <div class="tab-bar" id="weapon-mode-tabs">
      <button type="button" class="tab-btn active" data-wtab="baseline_cata" onclick="switchWeaponTab('baseline_cata')">白板 · 骑士装甲 <span class="tab-count" id="wcnt-baseline_cata"></span></button>
      <button type="button" class="tab-btn" data-wtab="dark_centipede" onclick="switchWeaponTab('dark_centipede')">极速夜战 · 机械蜈蚣 <span class="tab-count" id="wcnt-dark_centipede"></span></button>
      <button type="button" class="tab-btn" data-wtab="fixed30_leg" onclick="switchWeaponTab('fixed30_leg')">30格固定线 (传奇20射) <span class="tab-count" id="wcnt-fixed30_leg"></span></button>
      <button type="button" class="tab-btn" data-wtab="fixed35_leg" onclick="switchWeaponTab('fixed35_leg')">35格固定线 (传奇20射) <span class="tab-count" id="wcnt-fixed35_leg"></span></button>
      <button type="button" class="tab-btn" data-wtab="killbox_r4a" onclick="switchWeaponTab('killbox_r4a')">Killbox 守军防线 (R4A) <span class="tab-count" id="wcnt-killbox_r4a"></span></button>
      <button type="button" class="tab-btn" data-wtab="anomalies" onclick="switchWeaponTab('anomalies')">⚠️ 异常清单 <span class="tab-count" id="wcnt-anomalies"></span></button>
    </div>
    <div id="weapon-tab-desc" class="sort-label" style="margin-bottom:8px;"></div>
    <div style="overflow-x:auto;">
      <table id="weapon-master-table">
        <thead id="weapon-master-thead"></thead>
        <tbody id="weapon-master-tbody"></tbody>
      </table>
    </div>
    <div id="weapon-more-bar" class="more-bar"></div>
    <div id="weapon-kb-preview" class="kb-gallery" style="display:none;">
      <figure class="kb-fig">
        <a href="charts/killbox_arc_evp.png" target="_blank"><img src="charts/killbox_arc_evp.png" alt="R4A_KillboxArc 弧形枪线示意图"/></a>
        <figcaption>R4A_KillboxArc：24 格射距标准沙袋枪线（5 名海军甲射手迎战 15 防弹甲/海甲或 6 机械蜈蚣）</figcaption>
      </figure>
      <figure class="kb-fig">
        <a href="charts/killbox_choke.png" target="_blank"><img src="charts/killbox_choke.png" alt="R4A_KillboxChoke 堵门盒示意图"/></a>
        <figcaption>R4A_KillboxChoke：14 格近战 3v1 堵门盒（3 名肉盾 + 4 名后排射手，严格检查友伤与自毁）</figcaption>
      </figure>
    </div>
  </div>
</section>

<script>
const WEAPON_TABS_DATA = {weapon_tabs_json};
const MATRIX_DATA = {matrix_json};
let currentView = 'factions';
let currentSortTier = '{default_tier}';
let currentSortDir = 'desc';
let currentWTab = 'baseline_cata';
let currentWSortKey = 'dps';
let currentWSortDir = 'desc';
let showAllWeaponRows = false;
let matrixInited = false;
let matrixDirty = true;
let matrixTier = 'all';
let matrixSortKey = 'elo';
let matrixFocusId = '';
let matrixLookup = null;
let matrixSelectedCell = null;
let matrixHlRow = null;
let matrixHlCol = null;
let matrixLockedRow = null;
let matrixLockedCol = null;
let matrixRowMap = Object.create(null);
let matrixColHdrMap = Object.create(null);
let matrixColCellMap = Object.create(null);

const WTAB_META = {{
  baseline_cata: {{
    desc: {json.dumps(wtab_base_desc, ensure_ascii=False)},
    defaultSort: 'dps',
    cols: [
      {{ key: 'rank', label: '#' }},
      {{ key: 'weapon', label: '武器 (defName + 中文名)' }},
      {{ key: 'modName', label: '模组' }},
      {{ key: 'dps', label: {json.dumps(wtab_base_dps_lbl, ensure_ascii=False)}, num: true }},
      {{ key: 'theo', label: '静态理论', num: true }},
      {{ key: 'eta', label: '兑现率 η', num: true }},
      {{ key: 'hitRate', label: '命中率%', num: true }},
      {{ key: 'vitalRate', label: '要害率%', num: true }},
      {{ key: 'dmg3s', label: '前3s伤', num: true }},
      {{ key: 'volley', label: '首轮爆发', num: true }},
      {{ key: 'cyc', label: '周期s', num: true }},
      {{ key: 'range', label: '射程', num: true }},
      {{ key: 'cost', label: '造价(银)', num: true }},
    ]
  }},
  dark_centipede: {{
    desc: {json.dumps(wtab_dark_desc, ensure_ascii=False)},
    defaultSort: 'dps',
    cols: [
      {{ key: 'rank', label: '#' }},
      {{ key: 'weapon', label: '武器 (defName + 中文名)' }},
      {{ key: 'modName', label: '模组' }},
      {{ key: 'dps', label: {json.dumps(wtab_dark_dps_lbl, ensure_ascii=False)}, num: true }},
      {{ key: 'swarmDps', label: '3×3集群流弹 DPS', num: true }},
      {{ key: 'theoDark', label: '静态夜战理论', num: true }},
      {{ key: 'ratio', label: '相比白板膨胀', num: true }},
      {{ key: 'hitRate', label: '命中率%', num: true }},
      {{ key: 'dmg3s', label: '前3s伤', num: true }},
      {{ key: 'volley', label: '首轮爆发', num: true }},
      {{ key: 'cyc', label: '周期s', num: true }},
      {{ key: 'range', label: '射程', num: true }},
    ]
  }},
  fixed30_leg: {{
    desc: {json.dumps(wtab_f30_desc, ensure_ascii=False)},
    defaultSort: 'dpsHyper',
    cols: [
      {{ key: 'rank', label: '#' }},
      {{ key: 'weapon', label: '武器 (defName + 中文名)' }},
      {{ key: 'modName', label: '模组' }},
      {{ key: 'dpsBase', label: '30格常规 DPS', num: true }},
      {{ key: 'dpsHyper', label: '30格极速(-99%) DPS', num: true }},
      {{ key: 'range', label: '射程', num: true }},
      {{ key: 'hitRate', label: '命中率%', num: true }},
      {{ key: 'dmg5s', label: '前5s伤', num: true }},
      {{ key: 'volley', label: '首轮爆发', num: true }},
      {{ key: 'cost', label: '造价(银)', num: true }},
    ]
  }},
  fixed35_leg: {{
    desc: {json.dumps(wtab_f35_desc, ensure_ascii=False)},
    defaultSort: 'dpsHyper',
    cols: [
      {{ key: 'rank', label: '#' }},
      {{ key: 'weapon', label: '武器 (defName + 中文名)' }},
      {{ key: 'modName', label: '模组' }},
      {{ key: 'dpsBase', label: '35格常规 DPS', num: true }},
      {{ key: 'dpsHyper', label: '35格极速(-99%) DPS', num: true }},
      {{ key: 'range', label: '射程', num: true }},
      {{ key: 'hitRate', label: '命中率%', num: true }},
      {{ key: 'dmg5s', label: '前5s伤', num: true }},
      {{ key: 'volley', label: '首轮爆发', num: true }},
      {{ key: 'cost', label: '造价(银)', num: true }},
    ]
  }},
  killbox_r4a: {{
    desc: '工况：R4A_KillboxArc（24格5守军防线）& R4A_KillboxChoke（14格3v1堵门盒），重点核查实机人均 DPS 与友伤/拆墙风险。',
    defaultSort: 'arcDarkDps',
    cols: [
      {{ key: 'rank', label: '#' }},
      {{ key: 'weapon', label: '武器 (defName + 中文名)' }},
      {{ key: 'modName', label: '模组' }},
      {{ key: 'arcBaseDps', label: '弧形枪线(白板) DPS', num: true }},
      {{ key: 'arcDarkDps', label: '弧形枪线(夜战蜈蚣) DPS', num: true }},
      {{ key: 'chokeDps', label: '3v1堵门盒 DPS', num: true }},
      {{ key: 'ffDmg', label: '最高友伤', num: true }},
      {{ key: 'bldgDmg', label: '最高拆墙', num: true }},
      {{ key: 'range', label: '射程', num: true }},
    ]
  }},
  anomalies: {{
    desc: '武器反向异常解算清单：自动识别隐藏高收益机制、实际未生效模式、技能非线性秒杀、后期膨胀及 Killbox 友伤/拆墙风险。',
    defaultSort: 'severity',
    cols: [
      {{ key: 'severity', label: '级别' }},
      {{ key: 'category', label: '类型' }},
      {{ key: 'weapon', label: '对象 (defName + 中文名)' }},
      {{ key: 'modName', label: '模组' }},
      {{ key: 'evidence', label: '实测证据' }},
      {{ key: 'diagnosis', label: '反向归因' }},
      {{ key: 'suggestion', label: '建议' }},
    ]
  }}
}};

function escHtml(s) {{
  return String(s == null ? '' : s)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}}

function fmtDefLabel(dn, lbl, mode) {{
  let html = '<code>' + escHtml(dn) + '</code>';
  if (mode && mode !== 'Normal') html += ' <span class="ci">[' + escHtml(mode) + ']</span>';
  if (lbl && lbl.toLowerCase() !== String(dn).toLowerCase()) {{
    html += ' <span class="def-label">' + escHtml(lbl) + '</span>';
  }}
  return html;
}}

function fmtNum(v, suffix) {{
  if (v === null || v === undefined || v === '') return '<span class="ci">-</span>';
  const n = Number(v);
  if (Number.isNaN(n)) return '-';
  return n.toFixed(Math.abs(n - Math.round(n)) < 1e-6 ? 0 : 2).replace(/\\.00$/, '') + (suffix || '');
}}

function getFilterState() {{
  const sel = document.getElementById('mod-filter');
  const inp = document.getElementById('search-filter');
  return {{
    pid: sel ? (sel.value || '').toLowerCase() : '',
    q: inp ? (inp.value || '').trim().toLowerCase() : ''
  }};
}}

function matchesFilter(rowPid, rowSearch, f) {{
  if (f.pid && (rowPid || '').toLowerCase() !== f.pid) return false;
  if (f.q && (rowSearch || '').toLowerCase().indexOf(f.q) === -1) return false;
  return true;
}}

function switchMainView(view, updateHash) {{
  const valid = (view === 'weapons' || view === 'matrix') ? view : 'factions';
  currentView = valid;
  const secF = document.getElementById('view-factions');
  const secM = document.getElementById('view-matrix');
  const secW = document.getElementById('view-weapons');
  if (secF) secF.style.display = (valid === 'factions') ? 'block' : 'none';
  if (secM) secM.style.display = (valid === 'matrix') ? 'block' : 'none';
  if (secW) secW.style.display = (valid === 'weapons') ? 'block' : 'none';
  document.querySelectorAll('.view-btn').forEach(btn => {{
    btn.classList.toggle('active', btn.getAttribute('data-view') === valid);
  }});
  if (valid === 'matrix') {{
    initCrossMatrix();
    if (matrixDirty) {{
      renderCrossMatrix();
      matrixDirty = false;
    }}
  }}
  if (updateHash && window.history && window.history.replaceState) {{
    try {{ window.history.replaceState(null, '', '#' + valid); }} catch (e) {{}}
  }}
  updateFilterSummary();
}}

function initCrossMatrix() {{
  if (matrixInited) return;
  matrixInited = true;
  matrixLookup = {{}};
  const n = MATRIX_DATA.factions.length;
  (MATRIX_DATA.tiers || []).forEach(t => {{
    const map = Object.create(null);
    const list = (MATRIX_DATA.byTier && MATRIX_DATA.byTier[t]) || [];
    for (let k = 0; k < list.length; k++) {{
      const m = list[k];
      // m = [iA, iB, res, aS, bS, aAl, bAl, aD, bD, tk, aPS, bPS]
      const iA = m[0], iB = m[1], res = m[2];
      const kAB = iA + ':' + iB;
      const kBA = iB + ':' + iA;
      if (!map[kAB]) map[kAB] = [];
      map[kAB].push([res, m[3], m[4], m[5], m[6], m[7], m[8], m[9], m[10], m[11]]);
      if (!map[kBA]) map[kBA] = [];
      map[kBA].push([-res, m[4], m[3], m[6], m[5], m[8], m[7], m[9], m[11], m[10]]);
    }}
    matrixLookup[t] = map;
  }});

  const fSel = document.getElementById('matrix-focus');
  if (fSel) {{
    const opts = ['<option value="">（无 / 显示全部行）</option>'];
    for (let i = 0; i < n; i++) {{
      const fc = MATRIX_DATA.factions[i];
      const txt = '#' + (i + 1) + ' ' + fc.id + (fc.label && fc.label !== fc.id ? ' (' + fc.label + ')' : '');
      opts.push('<option value="' + escHtml(fc.id) + '">' + escHtml(txt) + '</option>');
    }}
    fSel.innerHTML = opts.join('');
  }}

  const tbl = document.getElementById('cross-matrix-table');
  if (tbl) {{
    tbl.addEventListener('mouseover', onMatrixMouseOver);
    tbl.addEventListener('mouseout', onMatrixMouseOut);
    tbl.addEventListener('click', onMatrixClick);
  }}
}}

function switchMatrixTier(tier, btn) {{
  matrixTier = tier;
  document.querySelectorAll('#matrix-tier-tabs .tab-btn').forEach(b => b.classList.remove('active'));
  if (btn) btn.classList.add('active');
  renderCrossMatrix();
  updateFilterSummary();
}}

function onMatrixControlChange() {{
  const sEl = document.getElementById('matrix-sort');
  if (sEl) matrixSortKey = sEl.value || 'elo';
  renderCrossMatrix();
  updateFilterSummary();
}}

function onMatrixFocusChange() {{
  const fSel = document.getElementById('matrix-focus');
  matrixFocusId = fSel ? (fSel.value || '') : '';
  if (matrixFocusId) {{
    const idx = MATRIX_DATA.factions.findIndex(x => x.id === matrixFocusId);
    if (idx >= 0) showMatrixFactionSummary(idx);
  }}
  renderCrossMatrix();
  updateFilterSummary();
}}

function getMatrixSortedIndices() {{
  const idxs = MATRIX_DATA.factions.map((_, i) => i);
  const facs = MATRIX_DATA.factions;
  idxs.sort((a, b) => {{
    const fa = facs[a], fb = facs[b];
    if (matrixSortKey === 'name') return fa.id.localeCompare(fb.id);
    const va = (fa[matrixSortKey] === null || fa[matrixSortKey] === undefined) ? -99999 : Number(fa[matrixSortKey]);
    const vb = (fb[matrixSortKey] === null || fb[matrixSortKey] === undefined) ? -99999 : Number(fb[matrixSortKey]);
    if (vb !== va) return vb - va;
    return fa.id.localeCompare(fb.id);
  }});
  return idxs;
}}

function getCellMatches(rowIdx, colIdx, tierFilter) {{
  const out = [];
  const tiers = (tierFilter === 'all') ? (MATRIX_DATA.tiers || []) : [tierFilter];
  const key = rowIdx + ':' + colIdx;
  for (let i = 0; i < tiers.length; i++) {{
    const t = tiers[i];
    const arr = matrixLookup && matrixLookup[t] ? matrixLookup[t][key] : null;
    if (arr) {{
      for (let j = 0; j < arr.length; j++) out.push({{ tier: t, m: arr[j] }});
    }}
  }}
  return out;
}}

function renderCrossMatrix() {{
  if (!matrixInited) initCrossMatrix();
  const tbl = document.getElementById('cross-matrix-table');
  if (!tbl) return;
  const f = getFilterState();
  const sorted = getMatrixSortedIndices();
  const rankMap = Object.create(null);
  sorted.forEach((fi, r) => {{ rankMap[fi] = r + 1; }});

  const facs = MATRIX_DATA.factions;
  const matched = sorted.filter(fi => matchesFilter(facs[fi].pid, facs[fi].search, f));
  const rowIdxs = matrixFocusId
    ? sorted.filter(fi => facs[fi].id === matrixFocusId)
    : matched;
  const filterCols = Boolean((document.getElementById('matrix-filter-cols') || {{}}).checked);
  const colIdxs = filterCols ? matched : sorted;

  const thead = tbl.querySelector('thead');
  const tbody = tbl.querySelector('tbody');
  if (!thead || !tbody) return;

  if (rowIdxs.length === 0 || colIdxs.length === 0) {{
    thead.innerHTML = '';
    tbody.innerHTML = '<tr><td class="empty" style="padding:24px;">当前模组或关键词下暂无匹配派系。</td></tr>';
    return;
  }}

  const hdrCells = ['<th class="mx-corner">行 ＼ 列（' + (matrixTier === 'all' ? '全三档' : matrixTier + 'pt') + ' · ' + rowIdxs.length + '×' + colIdxs.length + '）</th>'];
  for (let c = 0; c < colIdxs.length; c++) {{
    const fi = colIdxs[c];
    const fc = facs[fi];
    const shortName = (fc.label && fc.label !== fc.id) ? fc.label : fc.id;
    const tip = '#' + rankMap[fi] + ' ' + fc.id + (fc.label ? ' (' + fc.label + ')' : '') + ' | Elo ' + fc.elo;
    hdrCells.push('<th class="mx-col-hdr" data-col="' + fi + '" title="' + escHtml(tip) + '"><span class="mx-col-inner"><span class="mx-col-rank">#' + rankMap[fi] + '</span><span class="mx-vlabel">' + escHtml(shortName) + '</span></span></th>');
  }}
  thead.innerHTML = '<tr>' + hdrCells.join('') + '</tr>';

  const bodyRows = [];
  let totalMatchesShown = 0;
  for (let r = 0; r < rowIdxs.length; r++) {{
    const ri = rowIdxs[r];
    const fr = facs[ri];
    const rLabel = fr.id + (fr.label && fr.label !== fr.id ? ' (' + fr.label + ')' : '');
    const rTip = '#' + rankMap[ri] + ' ' + rLabel + ' | Elo ' + fr.elo + ' | 胜率 ' + fr.winRate + '%';
    const cells = ['<th class="mx-row-hdr" data-row="' + ri + '" title="' + escHtml(rTip) + '"><span class="mx-rank">#' + rankMap[ri] + '</span>' + escHtml(rLabel) + '</th>'];
    for (let c = 0; c < colIdxs.length; c++) {{
      const ci = colIdxs[c];
      if (ri === ci) {{
        cells.push('<td class="mx-cell mx-diag" data-row="' + ri + '" data-col="' + ci + '">—</td>');
        continue;
      }}
      const games = getCellMatches(ri, ci, matrixTier);
      if (games.length === 0) {{
        cells.push('<td class="mx-cell mx-none" data-row="' + ri + '" data-col="' + ci + '">·</td>');
        continue;
      }}
      totalMatchesShown += games.length;
      let w = 0, d = 0, l = 0, hasZero = false;
      for (let g = 0; g < games.length; g++) {{
        const gm = games[g].m;
        if (gm[0] > 0) w++;
        else if (gm[0] < 0) l++;
        else d++;
        if (gm[1] === 0 || gm[2] === 0) hasZero = true;
      }}
      const rate = (w + 0.5 * d) / games.length;
      let cls = 'mx-even';
      if (rate >= 0.75) cls = 'mx-win-strong';
      else if (rate > 0.5) cls = 'mx-win';
      else if (rate <= 0.25) cls = 'mx-loss-strong';
      else if (rate < 0.5) cls = 'mx-loss';
      if (hasZero) cls += ' mx-zero';
      if (matrixSelectedCell && matrixSelectedCell.r === ri && matrixSelectedCell.c === ci) cls += ' mx-selected';
      let text = '';
      if (games.length === 1) {{
        text = w === 1 ? '胜' : (l === 1 ? '负' : '平');
      }} else {{
        text = d > 0 ? (w + '-' + d + '-' + l) : (w + '-' + l);
      }}
      cells.push('<td class="mx-cell ' + cls + '" data-row="' + ri + '" data-col="' + ci + '">' + text + '</td>');
    }}
    bodyRows.push('<tr data-row="' + ri + '">' + cells.join('') + '</tr>');
  }}
  tbody.innerHTML = bodyRows.join('');
  matrixRowMap = Object.create(null);
  matrixColHdrMap = Object.create(null);
  matrixColCellMap = Object.create(null);
  matrixHlRow = null;
  matrixHlCol = null;
  thead.querySelectorAll('th.mx-col-hdr[data-col]').forEach(th => {{
    matrixColHdrMap[th.getAttribute('data-col')] = th;
    matrixColCellMap[th.getAttribute('data-col')] = [];
  }});
  tbody.querySelectorAll('tr[data-row]').forEach(tr => {{
    matrixRowMap[tr.getAttribute('data-row')] = tr;
  }});
  tbody.querySelectorAll('td.mx-cell[data-col]').forEach(td => {{
    const ck = td.getAttribute('data-col');
    if (matrixColCellMap[ck]) matrixColCellMap[ck].push(td);
  }});
  applyMatrixLockedStyles();
  tbl.setAttribute('data-visible-rows', String(rowIdxs.length));
  tbl.setAttribute('data-visible-cols', String(colIdxs.length));
  tbl.setAttribute('data-visible-games', String(totalMatchesShown));
}}

function applyMatrixLockedStyles() {{
  document.querySelectorAll('#cross-matrix-table .mx-row-locked').forEach(el => el.classList.remove('mx-row-locked'));
  document.querySelectorAll('#cross-matrix-table .mx-col-locked').forEach(el => el.classList.remove('mx-col-locked'));
  if (matrixLockedRow !== null && matrixRowMap[matrixLockedRow]) {{
    matrixRowMap[matrixLockedRow].classList.add('mx-row-locked');
  }}
  if (matrixLockedCol !== null) {{
    if (matrixColHdrMap[matrixLockedCol]) matrixColHdrMap[matrixLockedCol].classList.add('mx-col-locked');
    const colCells = matrixColCellMap[matrixLockedCol] || [];
    for (let i = 0; i < colCells.length; i++) colCells[i].classList.add('mx-col-locked');
  }}
  const clrBtn = document.getElementById('matrix-clear-lock');
  if (clrBtn) {{
    const hasLock = (matrixLockedRow !== null || matrixLockedCol !== null);
    clrBtn.style.display = hasLock ? 'inline-block' : 'none';
    clrBtn.classList.toggle('active', hasLock);
  }}
}}

function clearMatrixLocks() {{
  matrixLockedRow = null;
  matrixLockedCol = null;
  applyMatrixLockedStyles();
}}

function clearMatrixHighlight() {{
  if (matrixHlRow !== null && matrixRowMap[matrixHlRow]) {{
    matrixRowMap[matrixHlRow].classList.remove('mx-row-hl');
  }}
  matrixHlRow = null;
  if (matrixHlCol !== null) {{
    if (matrixColHdrMap[matrixHlCol]) matrixColHdrMap[matrixHlCol].classList.remove('mx-hdr-hl');
    const colCells = matrixColCellMap[matrixHlCol] || [];
    for (let i = 0; i < colCells.length; i++) colCells[i].classList.remove('mx-col-hl');
  }}
  matrixHlCol = null;
}}

function onMatrixMouseOver(e) {{
  const td = e.target.closest('td.mx-cell');
  const rh = !td ? e.target.closest('th.mx-row-hdr') : null;
  const ch = (!td && !rh) ? e.target.closest('th.mx-col-hdr') : null;
  const tip = document.getElementById('sc-tooltip');

  let ri = null, ci = null;
  if (td) {{
    ri = parseInt(td.getAttribute('data-row'), 10);
    ci = parseInt(td.getAttribute('data-col'), 10);
    if (Number.isNaN(ri)) ri = null;
    if (Number.isNaN(ci)) ci = null;
  }} else if (rh) {{
    ri = parseInt(rh.getAttribute('data-row'), 10);
    if (Number.isNaN(ri)) ri = null;
  }} else if (ch) {{
    ci = parseInt(ch.getAttribute('data-col'), 10);
    if (Number.isNaN(ci)) ci = null;
  }}

  if (ri === null && ci === null) {{
    clearMatrixHighlight();
    if (tip) tip.style.display = 'none';
    return;
  }}

  if (matrixHlRow !== ri || matrixHlCol !== ci) {{
    clearMatrixHighlight();
    if (ri !== null && matrixRowMap[ri]) {{
      matrixRowMap[ri].classList.add('mx-row-hl');
      matrixHlRow = ri;
    }}
    if (ci !== null) {{
      if (matrixColHdrMap[ci]) matrixColHdrMap[ci].classList.add('mx-hdr-hl');
      const colCells = matrixColCellMap[ci] || [];
      for (let i = 0; i < colCells.length; i++) colCells[i].classList.add('mx-col-hl');
      matrixHlCol = ci;
    }}
  }}

  if (tip && td && ri !== null && ci !== null && ri !== ci) {{
    const fr = MATRIX_DATA.factions[ri];
    const fc = MATRIX_DATA.factions[ci];
    const allGames = getCellMatches(ri, ci, 'all');
    const parts = [fr.id + (fr.label ? '(' + fr.label + ')' : '') + ' vs ' + fc.id + (fc.label ? '(' + fc.label + ')' : '')];
    for (let i = 0; i < allGames.length; i++) {{
      const g = allGames[i];
      const gm = g.m;
      const resTxt = gm[0] > 0 ? '胜' : (gm[0] < 0 ? '负' : '平');
      const zeroTxt = (gm[1] === 0 || gm[2] === 0) ? '[空刷]' : '';
      parts.push(g.tier + ': ' + resTxt + zeroTxt + ' (' + gm[1] + 'v' + gm[2] + ', 伤' + gm[5] + ':' + gm[6] + ')');
    }}
    tip.textContent = parts.join(' ｜ ');
    tip.style.display = 'block';
    tip.style.left = (e.clientX + 14) + 'px';
    tip.style.top = (e.clientY + 14) + 'px';
  }} else if (tip) {{
    tip.style.display = 'none';
  }}
}}

function onMatrixMouseOut(e) {{
  const tbl = document.getElementById('cross-matrix-table');
  if (tbl && !tbl.contains(e.relatedTarget)) {{
    clearMatrixHighlight();
    const tip = document.getElementById('sc-tooltip');
    if (tip) tip.style.display = 'none';
  }}
}}

function onMatrixClick(e) {{
  const td = e.target.closest('td.mx-cell');
  if (td) {{
    const ri = parseInt(td.getAttribute('data-row'), 10);
    const ci = parseInt(td.getAttribute('data-col'), 10);
    if (!Number.isNaN(ri) && !Number.isNaN(ci) && ri !== ci) {{
      document.querySelectorAll('#cross-matrix-table td.mx-selected').forEach(el => el.classList.remove('mx-selected'));
      td.classList.add('mx-selected');
      matrixSelectedCell = {{ r: ri, c: ci }};
      showMatrixPairDetail(ri, ci);
    }}
    return;
  }}
  const rh = e.target.closest('th.mx-row-hdr');
  if (rh) {{
    const ri = parseInt(rh.getAttribute('data-row'), 10);
    if (!Number.isNaN(ri)) {{
      matrixLockedRow = (matrixLockedRow === ri) ? null : ri;
      applyMatrixLockedStyles();
      if (matrixLockedRow !== null && matrixLockedCol !== null && matrixLockedRow !== matrixLockedCol) {{
        showMatrixPairDetail(matrixLockedRow, matrixLockedCol);
      }} else if (matrixLockedRow !== null) {{
        showMatrixFactionSummary(matrixLockedRow);
      }} else if (matrixLockedCol !== null) {{
        showMatrixFactionSummary(matrixLockedCol);
      }}
    }}
    return;
  }}
  const ch = e.target.closest('th.mx-col-hdr');
  if (ch) {{
    const ci = parseInt(ch.getAttribute('data-col'), 10);
    if (!Number.isNaN(ci)) {{
      matrixLockedCol = (matrixLockedCol === ci) ? null : ci;
      applyMatrixLockedStyles();
      if (matrixLockedRow !== null && matrixLockedCol !== null && matrixLockedRow !== matrixLockedCol) {{
        showMatrixPairDetail(matrixLockedRow, matrixLockedCol);
      }} else if (matrixLockedCol !== null) {{
        showMatrixFactionSummary(matrixLockedCol);
      }} else if (matrixLockedRow !== null) {{
        showMatrixFactionSummary(matrixLockedRow);
      }}
    }}
  }}
}}

function showMatrixPairDetail(ri, ci) {{
  const box = document.getElementById('matrix-detail-card');
  if (!box) return;
  const fr = MATRIX_DATA.factions[ri];
  const fc = MATRIX_DATA.factions[ci];
  const allGames = getCellMatches(ri, ci, 'all');
  let w = 0, d = 0, l = 0;
  allGames.forEach(g => {{ if (g.m[0] > 0) w++; else if (g.m[0] < 0) l++; else d++; }});
  const lo = Math.min(ri, ci), hi = Math.max(ri, ci);
  const btPair = MATRIX_DATA.btPairs ? MATRIX_DATA.btPairs[lo + ':' + hi] : null;
  let btHtml = '';
  if (btPair) {{
    const predR = (ri < ci) ? btPair[0] : (1 - btPair[0]);
    const actR = allGames.length > 0 ? ((w + 0.5 * d) / allGames.length) : 0;
    const res = actR - predR;
    btHtml = '<span class="ci">BT 预测胜率：' + (predR * 100).toFixed(1) + '% ｜ 实际残差：' + (res >= 0 ? '+' : '') + (res * 100).toFixed(1) + '%</span>';
  }}

  const rowsHtml = allGames.map(g => {{
    const gm = g.m;
    const badge = gm[0] > 0 ? '<span class="mx-badge-win">行方胜</span>' : (gm[0] < 0 ? '<span class="mx-badge-loss">行方负</span>' : '<span class="mx-badge-draw">平局</span>');
    const zeroTag = (gm[1] === 0 || gm[2] === 0) ? '<span class="mx-badge-zero">含空刷(0人)</span>' : '';
    return '<tr>'
      + '<td><b>' + escHtml(g.tier) + 'pt</b></td>'
      + '<td>' + badge + zeroTag + '</td>'
      + '<td>' + gm[3] + ' / ' + gm[1] + '</td>'
      + '<td>' + gm[4] + ' / ' + gm[2] + '</td>'
      + '<td>' + gm[8] + ' vs ' + gm[9] + '</td>'
      + '<td>' + gm[5] + ' vs ' + gm[6] + '</td>'
      + '<td>' + gm[7] + ' ticks</td>'
      + '</tr>';
  }}).join('');

  const tblHtml = allGames.length > 0
    ? '<table><thead><tr><th>档位</th><th>结果（行方视角）</th><th>行方 存活/出场</th><th>列方 存活/出场</th><th>实投点数（行 vs 列）</th><th>总伤（行 vs 列）</th><th>耗时</th></tr></thead><tbody>' + rowsHtml + '</tbody></table>'
    : '<div class="empty">该组派系无对局记录。</div>';

  box.innerHTML = '<div class="mx-detail-head">'
    + '<span class="mx-detail-title">' + fmtDefLabel(fr.id, fr.label) + ' <span class="ci">vs</span> ' + fmtDefLabel(fc.id, fc.label) + '</span>'
    + '<span class="ci">总战绩：<b>' + w + '胜 ' + d + '平 ' + l + '负</b>（' + allGames.length + ' 局）</span>'
    + btHtml
    + '</div>'
    + tblHtml;
}}

function showMatrixFactionSummary(fi) {{
  const box = document.getElementById('matrix-detail-card');
  if (!box) return;
  const fc = MATRIX_DATA.factions[fi];
  const n = MATRIX_DATA.factions.length;
  let w = 0, d = 0, l = 0;
  const tierStats = {{}};
  const upsets = [];
  const empties = [];
  (MATRIX_DATA.tiers || []).forEach(t => {{ tierStats[t] = [0, 0, 0]; }});
  for (let oj = 0; oj < n; oj++) {{
    if (oj === fi) continue;
    const games = getCellMatches(fi, oj, 'all');
    let gw = 0, gd = 0, gl = 0;
    for (let k = 0; k < games.length; k++) {{
      const g = games[k];
      const gm = g.m;
      if (gm[0] > 0) {{ w++; gw++; tierStats[g.tier][0]++; }}
      else if (gm[0] < 0) {{ l++; gl++; tierStats[g.tier][2]++; }}
      else {{ d++; gd++; tierStats[g.tier][1]++; }}
      if (gm[1] === 0 || gm[2] === 0) empties.push({{ oj: oj, tier: g.tier, selfZero: gm[1] === 0 }});
    }}
    const lo = Math.min(fi, oj), hi = Math.max(fi, oj);
    const btPair = MATRIX_DATA.btPairs ? MATRIX_DATA.btPairs[lo + ':' + hi] : null;
    if (btPair && games.length > 0) {{
      const pred = (fi < oj) ? btPair[0] : (1 - btPair[0]);
      const act = (gw + 0.5 * gd) / games.length;
      const diff = act - pred;
      if (Math.abs(diff) >= 0.45) upsets.push({{ oj: oj, w: gw, d: gd, l: gl, diff: diff }});
    }}
  }}
  upsets.sort((a, b) => Math.abs(b.diff) - Math.abs(a.diff));
  const tSummary = (MATRIX_DATA.tiers || []).map(t => t + 'pt: ' + tierStats[t][0] + '-' + tierStats[t][1] + '-' + tierStats[t][2]).join(' ｜ ');
  const chipHtml = upsets.slice(0, 10).map(u => {{
    const opp = MATRIX_DATA.factions[u.oj];
    const sign = u.diff >= 0 ? '+' : '';
    return '<span class="mx-chip" onclick="selectMatrixPair(' + fi + ',' + u.oj + ')">vs ' + escHtml(opp.label || opp.id) + ' (' + u.w + '-' + u.l + ', ' + sign + (u.diff * 100).toFixed(0) + '%)</span>';
  }}).join('');
  const emptySelf = empties.filter(x => x.selfZero).length;
  box.innerHTML = '<div class="mx-detail-head">'
    + '<span class="mx-detail-title">' + fmtDefLabel(fc.id, fc.label) + '</span>'
    + '<span class="ci">综合 Elo：<b>' + fc.elo + '</b> ｜ 总战绩：<b>' + w + '胜 ' + d + '平 ' + l + '负</b> (' + ((w + 0.5 * d) / Math.max(1, w + d + l) * 100).toFixed(1) + '%) ｜ ' + tSummary + '</span>'
    + (emptySelf > 0 ? '<span class="mx-badge-zero">自身空刷 ' + emptySelf + ' 次</span>' : '')
    + '</div>'
    + (chipHtml ? '<div class="mx-summary-chips"><span class="ci">显著反差对手（点击展开逐场）：</span>' + chipHtml + '</div>' : '<div class="mx-detail-hint">点击任意单元格展开与具体对手的逐场实测记录。</div>');
}}

function selectMatrixPair(ri, ci) {{
  matrixSelectedCell = {{ r: ri, c: ci }};
  document.querySelectorAll('#cross-matrix-table td.mx-selected').forEach(el => el.classList.remove('mx-selected'));
  const td = document.querySelector('#cross-matrix-table td.mx-cell[data-row="' + ri + '"][data-col="' + ci + '"]');
  if (td) td.classList.add('mx-selected');
  showMatrixPairDetail(ri, ci);
}}

function applyTheme(theme, persist) {{
  const t = (theme === 'light') ? 'light' : 'dark';
  document.documentElement.setAttribute('data-theme', t);
  const cb = document.getElementById('theme-toggle');
  if (cb) cb.checked = (t === 'light');
  const lbl = document.getElementById('theme-status-label');
  if (lbl) lbl.textContent = (t === 'light') ? '亮色模式' : '暗色模式';
  if (persist) {{
    try {{ localStorage.setItem('rimbench-theme', t); }} catch (e) {{}}
  }}
}}

function toggleTheme(isLight) {{
  applyTheme(isLight ? 'light' : 'dark', true);
}}

function filterDomTable(tableId, f) {{
  const tbody = document.querySelector('#' + tableId + ' tbody');
  if (!tbody) return {{ visible: 0, total: 0 }};
  const oldEmpty = tbody.querySelector('.filter-empty-row');
  if (oldEmpty) oldEmpty.remove();
  const rows = Array.from(tbody.querySelectorAll('tr:not(.empty-row)'));
  let visible = 0;
  rows.forEach(r => {{
    const ok = matchesFilter(r.getAttribute('data-pid'), r.getAttribute('data-search'), f);
    r.style.display = ok ? '' : 'none';
    if (ok) visible++;
  }});
  if (rows.length > 0 && visible === 0) {{
    const colCnt = (document.querySelector('#' + tableId + ' thead tr')?.children?.length) || 6;
    const tr = document.createElement('tr');
    tr.className = 'filter-empty-row';
    tr.innerHTML = '<td colspan="' + colCnt + '" class="empty">当前模组或关键词下暂无匹配条目。</td>';
    tbody.appendChild(tr);
  }}
  return {{ visible, total: rows.length }};
}}

function switchWeaponTab(tabKey) {{
  if (!WTAB_META[tabKey]) return;
  currentWTab = tabKey;
  currentWSortKey = WTAB_META[tabKey].defaultSort;
  currentWSortDir = 'desc';
  showAllWeaponRows = false;
  document.querySelectorAll('#weapon-mode-tabs .tab-btn').forEach(b => {{
    b.classList.toggle('active', b.getAttribute('data-wtab') === tabKey);
  }});
  renderWeaponMasterTable();
  updateFilterSummary();
}}

function sortWeaponTab(colKey) {{
  if (currentWSortKey === colKey) {{
    currentWSortDir = (currentWSortDir === 'desc') ? 'asc' : 'desc';
  }} else {{
    currentWSortKey = colKey;
    currentWSortDir = 'desc';
  }}
  renderWeaponMasterTable();
}}

function renderWeaponMasterTable() {{
  const f = getFilterState();
  const meta = WTAB_META[currentWTab];
  const descEl = document.getElementById('weapon-tab-desc');
  if (descEl) descEl.textContent = meta.desc;
  const kbPrev = document.getElementById('weapon-kb-preview');
  if (kbPrev) kbPrev.style.display = (currentWTab === 'killbox_r4a') ? 'grid' : 'none';

  Object.keys(WTAB_META).forEach(k => {{
    const list = WEAPON_TABS_DATA[k] || [];
    let cnt = 0;
    for (let i = 0; i < list.length; i++) {{
      if (matchesFilter(list[i].pid, list[i].search, f)) cnt++;
    }}
    const badge = document.getElementById('wcnt-' + k);
    if (badge) badge.textContent = '(' + cnt + ')';
  }});

  const thead = document.getElementById('weapon-master-thead');
  const tbody = document.getElementById('weapon-master-tbody');
  const moreBar = document.getElementById('weapon-more-bar');
  if (!thead || !tbody) return;

  const arrow = currentWSortDir === 'desc' ? ' ▼' : ' ▲';
  thead.innerHTML = '<tr>' + meta.cols.map(c => {{
    if (c.num) {{
      const act = (c.key === currentWSortKey);
      return '<th class="sortable' + (act ? ' active-sort' : '') + '" onclick="sortWeaponTab(\\'' + c.key + '\\')">' + escHtml(c.label) + (act ? arrow : ' ⇅') + '</th>';
    }}
    return '<th>' + escHtml(c.label) + '</th>';
  }}).join('') + '</tr>';

  let rows = (WEAPON_TABS_DATA[currentWTab] || []).filter(r => matchesFilter(r.pid, r.search, f));
  if (currentWTab !== 'anomalies' && currentWSortKey) {{
    rows.sort((a, b) => {{
      const va = a[currentWSortKey];
      const vb = b[currentWSortKey];
      const ha = (va !== null && va !== undefined);
      const hb = (vb !== null && vb !== undefined);
      if (!ha && !hb) return 0;
      if (!ha) return 1;
      if (!hb) return -1;
      return currentWSortDir === 'desc' ? (vb - va) : (va - vb);
    }});
  }}

  const forceAll = showAllWeaponRows || Boolean(f.pid || f.q);
  const limit = forceAll ? rows.length : Math.min(100, rows.length);
  if (rows.length === 0) {{
    tbody.innerHTML = '<tr><td colspan="' + meta.cols.length + '" class="empty">当前模组或关键词下暂无武器数据。</td></tr>';
    if (moreBar) moreBar.innerHTML = '';
    return;
  }}

  let htmlRows = '';
  for (let i = 0; i < limit; i++) {{
    const r = rows[i];
    if (currentWTab === 'anomalies') {{
      htmlRows += '<tr>'
        + '<td><span class="badge-' + escHtml(r.severity) + '">' + escHtml(r.severity) + '</span></td>'
        + '<td>' + escHtml(r.category) + '</td>'
        + '<td>' + fmtDefLabel(r.defName, r.label, r.mode) + '</td>'
        + '<td>' + escHtml(r.modName) + '</td>'
        + '<td>' + escHtml(r.evidence) + '</td>'
        + '<td>' + escHtml(r.diagnosis) + '</td>'
        + '<td>' + escHtml(r.suggestion) + '</td>'
        + '</tr>';
    }} else if (currentWTab === 'baseline_cata') {{
      htmlRows += '<tr><td>' + (i + 1) + '</td><td>' + fmtDefLabel(r.defName, r.label, r.mode) + '</td><td>' + escHtml(r.modName) + '</td>'
        + '<td><b>' + fmtNum(r.dps) + '</b></td><td>' + fmtNum(r.theo) + '</td><td>' + fmtNum(r.eta, 'x') + '</td>'
        + '<td>' + fmtNum(r.hitRate, '%') + '</td><td>' + fmtNum(r.vitalRate, '%') + '</td>'
        + '<td>' + fmtNum(r.dmg3s) + '</td><td>' + fmtNum(r.volley) + '</td><td>' + fmtNum(r.cyc) + '</td>'
        + '<td>' + fmtNum(r.range) + '</td><td>' + fmtNum(r.cost) + '</td></tr>';
    }} else if (currentWTab === 'dark_centipede') {{
      htmlRows += '<tr><td>' + (i + 1) + '</td><td>' + fmtDefLabel(r.defName, r.label, r.mode) + '</td><td>' + escHtml(r.modName) + '</td>'
        + '<td><b>' + fmtNum(r.dps) + '</b></td><td>' + fmtNum(r.swarmDps) + '</td><td>' + fmtNum(r.theoDark) + '</td>'
        + '<td>' + fmtNum(r.ratio, 'x') + '</td><td>' + fmtNum(r.hitRate, '%') + '</td>'
        + '<td>' + fmtNum(r.dmg3s) + '</td><td>' + fmtNum(r.volley) + '</td><td>' + fmtNum(r.cyc) + '</td><td>' + fmtNum(r.range) + '</td></tr>';
    }} else if (currentWTab === 'fixed30_leg' || currentWTab === 'fixed35_leg') {{
      htmlRows += '<tr><td>' + (i + 1) + '</td><td>' + fmtDefLabel(r.defName, r.label, r.mode) + '</td><td>' + escHtml(r.modName) + '</td>'
        + '<td>' + fmtNum(r.dpsBase) + '</td><td><b>' + fmtNum(r.dpsHyper) + '</b></td><td>' + fmtNum(r.range) + '</td>'
        + '<td>' + fmtNum(r.hitRate, '%') + '</td><td>' + fmtNum(r.dmg5s) + '</td><td>' + fmtNum(r.volley) + '</td><td>' + fmtNum(r.cost) + '</td></tr>';
    }} else if (currentWTab === 'killbox_r4a') {{
      htmlRows += '<tr><td>' + (i + 1) + '</td><td>' + fmtDefLabel(r.defName, r.label, r.mode) + '</td><td>' + escHtml(r.modName) + '</td>'
        + '<td>' + fmtNum(r.arcBaseDps) + '</td><td><b>' + fmtNum(r.arcDarkDps) + '</b></td><td>' + fmtNum(r.chokeDps) + '</td>'
        + '<td>' + fmtNum(r.ffDmg) + '</td><td>' + fmtNum(r.bldgDmg) + '</td><td>' + fmtNum(r.range) + '</td></tr>';
    }}
  }}
  tbody.innerHTML = htmlRows;

  if (moreBar) {{
    if (rows.length > limit) {{
      moreBar.innerHTML = '<span>当前显示前 ' + limit + ' 条（共 ' + rows.length + ' 条）</span>'
        + '<button type="button" class="tab-btn" onclick="showAllWeaponRows=true;renderWeaponMasterTable();">展开全部 ' + rows.length + ' 条</button>';
    }} else {{
      moreBar.innerHTML = '<span>共显示 ' + rows.length + ' 条匹配记录</span>';
    }}
  }}
}}

function applyFilters() {{
  const f = getFilterState();
  filterDomTable('prim-elo-table', f);
  filterDomTable('evp-table', f);
  filterDomTable('faction-anom-table', f);
  renderWeaponMasterTable();
  if (currentView === 'matrix' && matrixInited) {{
    renderCrossMatrix();
    matrixDirty = false;
  }} else {{
    matrixDirty = true;
  }}
  updateFilterSummary();
}}

function resetFilters() {{
  const sel = document.getElementById('mod-filter');
  const inp = document.getElementById('search-filter');
  if (sel) sel.value = '';
  if (inp) inp.value = '';
  showAllWeaponRows = false;
  matrixFocusId = '';
  matrixLockedRow = null;
  matrixLockedCol = null;
  const mf = document.getElementById('matrix-focus');
  if (mf) mf.value = '';
  applyFilters();
}}

function updateFilterSummary() {{
  const el = document.getElementById('filter-summary');
  if (!el) return;
  const f = getFilterState();
  if (currentView === 'factions') {{
    const pRows = Array.from(document.querySelectorAll('#prim-elo-table tbody tr:not(.empty-row):not(.filter-empty-row)'));
    const vis = pRows.filter(r => r.style.display !== 'none').length;
    el.textContent = '主力派系：' + vis + ' / ' + pRows.length + (f.pid || f.q ? '（已筛选）' : '');
  }} else if (currentView === 'matrix') {{
    const tbl = document.getElementById('cross-matrix-table');
    const vr = tbl ? (tbl.getAttribute('data-visible-rows') || '0') : '0';
    const vc = tbl ? (tbl.getAttribute('data-visible-cols') || '0') : '0';
    const vg = tbl ? (tbl.getAttribute('data-visible-games') || '0') : '0';
    el.textContent = '交叉对阵：' + vr + ' 行 × ' + vc + ' 列（' + vg + ' 场记录）';
  }} else {{
    const list = WEAPON_TABS_DATA[currentWTab] || [];
    const vis = list.filter(r => matchesFilter(r.pid, r.search, f)).length;
    el.textContent = '当前武器榜：' + vis + ' / ' + list.length + (f.pid || f.q ? '（已筛选）' : '');
  }}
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
  const rows = Array.from(tbody.querySelectorAll('tr:not(.filter-empty-row)'));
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
  applyFilters();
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
  const initView = (hashView === 'weapons' || hashView === 'matrix') ? hashView : 'factions';
  switchMainView(initView, false);
  sortFactionTable('{default_tier}', false);
  switchWeaponTab('baseline_cata');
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
    if mod_lock_meta:
        md.append(f"- **模组更新时间锁定**：`{mod_lock_meta.get('lockedAtLocal')}`（Tag: `{mod_lock_meta.get('lockTag')}` · `{mod_lock_meta.get('activeModCount')} Mods` · `#{mod_lock_meta.get('lockShortHash')}`）")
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
        md.append(f"| {i} | `{def_with_label_text(fr['faction'], fr.get('label',''))}` | {fr['modName']} | {c15_str} | {c55_str} | {c100_str} | **{fr['compositeElo']:.1f} ± {fr['compositeCi95']:.1f}** | {fr['winRate']*100:.1f}% | {fr['quadrant']} | {fr['varianceTag']} |")

    if sec_facs:
        md.append(f"\n### 2.1 {len(sec_facs)} 副派系跨档保守 BT Elo 榜\n")
        md.append("| # | 派系 | 模组 | 局数 | **跨档 Elo ± 95%CI** | 胜率 | 四象限 |")
        md.append("|---:|---|---|---:|---:|---:|---|")
        for i, fr in enumerate(sec_facs, 1):
            md.append(f"| {i} | `{def_with_label_text(fr['faction'], fr.get('label',''))}` | {fr['modName']} | {fr['matches']} | **{fr['compositeElo']:.1f} ± {fr['compositeCi95']:.1f}** | {fr['winRate']*100:.1f}% | {fr['quadrant']} |")

    md.append("\n## 三、独立 R4-B KillboxEvP 攻防破阵榜（Top 30）\n")
    md.append("| # | 袭击派系 | 局数 | 破阵率 | 守军损失 | 建筑损毁 | 场均即死 | EvP 帝国指数 |")
    md.append("|---:|---|---:|---:|---:|---:|---:|---:|")
    for i, e in enumerate(bt_bundle["evpRows"][:30], 1):
        md.append(f"| {i} | `{def_with_label_text(e['faction'], e.get('label',''))}` | {e['matches']} | {e['breachRate']*100:.1f}% | {e['avgDefLoss']*100:.1f}% | {e['avgBldgDmg']:.0f} | {e['avgInstakills']:.2f} | **{e['evpEmpireIndex']:.1f}** |")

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
