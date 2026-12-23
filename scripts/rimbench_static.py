#!/usr/bin/env python3
"""
RimBench Stage 1: Offline 4-Profile Static Weapon Analyzer & Custom C# Risk Scanner.
Computes BOTH Normal (x1.0) & Legendary (x1.5) qualities, Baseline & Meta Endgame
(GunSpecialist -50%, HyperSpeed -99%, HyperSpeed + Darkness Combat vs Centipede),
30/35-tile fixed engagement lines (Skill 10/20/30), 3s/5s startup windows,
cooldown floors, material cost & tech-tier audit, AND melee weapons across all active mods.
"""
import os
import sys
import json
import copy
import math
import tarfile
import argparse
import xml.etree.ElementTree as ET
from collections import defaultdict

TARGET_VERSION = "1.7"
MODS_CONFIG = os.path.expandvars(r"%USERPROFILE%\AppData\LocalLow\Ludeon Studios\RimWorld by Ludeon Studios\Config\ModsConfig.xml")
_SCRIPT_PARENT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_IN_MOD_DIR = os.path.isfile(os.path.join(_SCRIPT_PARENT, "About", "About.xml"))
_CANDIDATE_RW = os.path.dirname(os.path.dirname(_SCRIPT_PARENT)) if (_IN_MOD_DIR and os.path.basename(os.path.dirname(_SCRIPT_PARENT)).lower() == "mods") else ""
RIMWORLD_DIR = _CANDIDATE_RW if (_CANDIDATE_RW and (os.path.isfile(os.path.join(_CANDIDATE_RW, "RimWorld.exe")) or os.path.isfile(os.path.join(_CANDIDATE_RW, "RimWorldWin64.exe")))) else r"e:\SteamLibrary\steamapps\common\RimWorld"
_STEAMAPPS = os.path.dirname(os.path.dirname(RIMWORLD_DIR))
_CANDIDATE_WS = os.path.join(_STEAMAPPS, "workshop", "content", "294100")
WORKSHOP_DIR = _CANDIDATE_WS if os.path.isdir(_CANDIDATE_WS) else r"e:\SteamLibrary\steamapps\workshop\content\294100"
SEARCH_ROOTS = [
    os.path.join(RIMWORLD_DIR, "Data"),
    os.path.join(RIMWORLD_DIR, "Mods"),
    WORKSHOP_DIR,
]

STANDARD_VERBS = {
    "Verb_Shoot", "Verb_LaunchProjectile", "Verb_ShootOneUse", "Verb_ShootBeam",
    "Verb_ArcSprayIncinerator", "Verb_ArcSprayProjectile", "Verb_SpewFire"
}
STANDARD_PROJS = {
    "Bullet", "Projectile_Explosive", "Projectile_DoomsdayRocket",
    "Projectile_Liquid", "FireArrow", "Beam", "Projectile_SpawnsThing"
}

ARMOR_BENCHMARKS = {
    "Unarmored":  {"Sharp": 0.00, "Blunt": 0.00, "Heat": 0.00, "None": 0.00},
    "Flak":       {"Sharp": 1.00, "Blunt": 0.36, "Heat": 0.27, "None": 0.00},
    "Marine":     {"Sharp": 1.06, "Blunt": 0.45, "Heat": 0.54, "None": 0.00},
    "Cataphract": {"Sharp": 1.20, "Blunt": 0.50, "Heat": 0.60, "None": 0.00},
    "Centipede":  {"Sharp": 0.72, "Blunt": 0.22, "Heat": 2.00, "None": 0.00},
}

MATERIAL_PRICES = {
    "WoodLog": 1.2,
    "Steel": 1.9,
    "Silver": 1.0,
    "Chemfuel": 2.3,
    "Cloth": 1.5,
    "Uranium": 6.0,
    "Plasteel": 9.0,
    "Gold": 10.0,
    "Jade": 5.0,
    "ComponentIndustrial": 32.0,
    "ComponentSpacer": 200.0,
    "Hyperweave": 9.0,
    "Synthread": 4.0,
    "DevilstrandCloth": 5.5,
}

# Approx vanilla benchmarks (Normal p1_realCata / Legendary fixed30_s20)
VANILLA_ROLE_BENCHMARKS = {
    "short":  {"ref": "Gun_ChainShotgun", "baseCata": 5.0, "cost": 350.0},
    "mid":    {"ref": "Gun_AssaultRifle", "baseCata": 4.4, "cost": 310.0},
    "spray":  {"ref": "Gun_Minigun",      "baseCata": 4.9, "cost": 800.0},
    "charge": {"ref": "Gun_ChargeRifle",  "baseCata": 6.8, "cost": 830.0},
    "sniper": {"ref": "Gun_ChargeLance",  "baseCata": 6.0, "cost": 940.0},
}

def armor_retention(armor_rating, ap):
    eff = max(min(armor_rating, 2.0) - ap, 0.0)
    if eff <= 0.0:
        return 1.0
    if eff <= 1.0:
        return 1.0 - 0.75 * eff
    if eff <= 2.0:
        return 0.5 - 0.25 * eff
    return 0.0

def get_armor_factor(armor_cat, ap, target_key):
    cat = armor_cat if armor_cat in ("Sharp", "Blunt", "Heat") else "None"
    if cat == "None":
        return 1.0
    return armor_retention(ARMOR_BENCHMARKS[target_key][cat], ap)

def weapon_acc_at_dist(acc_t, acc_s, acc_m, acc_l, dist):
    """Exact Verse.VerbProperties.GetHitChanceFactor interpolation."""
    if dist <= 3.0:
        val = acc_t
    elif dist <= 12.0:
        val = acc_t + (acc_s - acc_t) * ((dist - 3.0) / 9.0)
    elif dist <= 25.0:
        val = acc_s + (acc_m - acc_s) * ((dist - 12.0) / 13.0)
    elif dist <= 40.0:
        val = acc_m + (acc_l - acc_m) * ((dist - 25.0) / 15.0)
    else:
        val = acc_l
    return min(max(val, 0.01), 1.0)

def shooter_hit_chance(acc_wep, dist, shooter_acc_per_tile, dark_offset=0.0, target_body_size=1.0):
    s_fac = max(0.0201, shooter_acc_per_tile ** dist)
    std = max(0.0201, s_fac * acc_wep + dark_offset)
    size_fac = min(max(target_body_size, 0.5), 2.0)
    return min(1.0, max(0.0201, std * size_fac))

def estimate_early_window_dmg(window_sec, warmup, cooldown, ticks_between, burst, volley_eff_dmg, aim_factor=1.0):
    """Estimate expected effective damage within first window_sec (e.g. 3s or 5s)."""
    w = warmup * max(0.01, aim_factor)
    burst_span = max(burst - 1, 0) * (ticks_between / 60.0)
    cyc = max(0.05, w + cooldown + burst_span)
    if window_sec < w:
        return 0.0
    rem = window_sec - w
    # First burst finishes across burst_span
    first_frac = 1.0 if burst_span <= 0.001 else min(1.0, rem / burst_span)
    total = volley_eff_dmg * first_frac
    # Subsequent full cycles
    t = w + cyc
    while t <= window_sec:
        rem2 = window_sec - t
        frac2 = 1.0 if burst_span <= 0.001 else min(1.0, rem2 / burst_span)
        total += volley_eff_dmg * frac2
        t += cyc
    return total

def compute_quality_metrics(dmg, extra_dmg, ap, armor_cat, burst, pellets, warmup, cooldown, ticks_between, rng, acc_t, acc_s, acc_m, acc_l, qual_mult=1.0):
    q_dmg = dmg * qual_mult
    q_extra = extra_dmg * qual_mult
    q_ap = ap * qual_mult
    q_t = min(1.0, acc_t * qual_mult)
    q_s = min(1.0, acc_s * qual_mult)
    q_m = min(1.0, acc_m * qual_mult)
    q_l = min(1.0, acc_l * qual_mult)

    burst_span = max(burst - 1, 0) * (ticks_between / 60.0)
    total_dmg = (q_dmg + q_extra) * burst * pellets
    cooldown_floor = max(0.05, cooldown + burst_span)

    def cycle_for(aim_factor):
        return max(0.05, warmup * max(0.01, aim_factor) + cooldown + burst_span)

    cyc_base = cycle_for(1.0)
    cyc_spec = cycle_for(0.50)
    cyc_hyper = cycle_for(0.01)

    raw_base = total_dmg / cyc_base
    raw_spec = total_dmg / cyc_spec
    raw_hyper = total_dmg / cyc_hyper

    acc_avg = (q_t + q_s + q_m + q_l) / 4.0
    bands = [(3.0, q_t), (12.0, q_s), (25.0, q_m), (40.0, q_l)]
    valid_accs = [a for d, a in bands if rng >= d - 0.5] or [q_t]
    peak_acc = max(valid_accs)

    d_std = min(22.0, max(3.0, rng * 0.80))
    acc_w_std = weapon_acc_at_dist(q_t, q_s, q_m, q_l, d_std)
    d_cent = min(20.0, max(3.0, rng * 0.85))
    acc_w_cent = weapon_acc_at_dist(q_t, q_s, q_m, q_l, d_cent)

    ret_marine = get_armor_factor(armor_cat, q_ap, "Marine")
    ret_cata = get_armor_factor(armor_cat, q_ap, "Cataphract")
    ret_cent = get_armor_factor(armor_cat, q_ap, "Centipede")

    hit_p1_cata = shooter_hit_chance(acc_w_std, d_std, 0.96, 0.0, 1.0)
    p1_dpsa_peak = raw_base * peak_acc
    p1_edpsa_marine = p1_dpsa_peak * ret_marine
    p1_edpsa_cata = p1_dpsa_peak * ret_cata
    p1_real_cata = raw_base * hit_p1_cata * ret_cata

    hit_p2_cata = shooter_hit_chance(acc_w_std, d_std, 0.985, 0.0, 1.0)
    hit_p2_cent = shooter_hit_chance(acc_w_cent, d_cent, 0.985, 0.0, 3.0)
    p2_real_cata = raw_spec * hit_p2_cata * ret_cata
    p2_real_cent = raw_spec * hit_p2_cent * ret_cent

    hit_p3_cata = shooter_hit_chance(acc_w_std, d_std, 0.968, 0.0, 1.0)
    hit_p3_cent = shooter_hit_chance(acc_w_cent, d_cent, 0.968, 0.0, 3.0)
    p3_real_cata = raw_hyper * hit_p3_cata * ret_cata
    p3_real_cent = raw_hyper * hit_p3_cent * ret_cent

    hit_p4_cent = shooter_hit_chance(acc_w_cent, d_cent, 0.968, 0.25, 3.0)
    p4_dark_cent_single = raw_hyper * hit_p4_cent * ret_cent
    can_stray = armor_cat != "None" and burst >= 3
    miss_frac = max(0.0, 1.0 - hit_p4_cent)
    p4_dark_cent_stray = raw_hyper * min(1.0, hit_p4_cent + (0.65 * miss_frac if can_stray else 0.0)) * ret_cent

    # Fixed 30 & 35 tile engagement lines (out-of-range = 0.0)
    def fixed_line_dps(dist, skill_acc, aim_factor):
        if rng < dist - 0.01:
            return 0.0
        wacc = weapon_acc_at_dist(q_t, q_s, q_m, q_l, dist)
        hc = shooter_hit_chance(wacc, dist, skill_acc, 0.0, 1.0)
        return (total_dmg / cycle_for(aim_factor)) * hc * ret_cata

    f30_s10 = fixed_line_dps(30.0, 0.96, 1.0)
    f30_s20 = fixed_line_dps(30.0, 0.992, 1.0)
    f30_s20_hyper = fixed_line_dps(30.0, 0.992, 0.01)
    f30_s30 = fixed_line_dps(30.0, 0.9965, 1.0)
    f35_s20 = fixed_line_dps(35.0, 0.992, 1.0)
    f35_s20_hyper = fixed_line_dps(35.0, 0.992, 0.01)
    f35_s30 = fixed_line_dps(35.0, 0.9965, 1.0)

    volley_eff_cata = total_dmg * hit_p1_cata * ret_cata
    early3s_base = estimate_early_window_dmg(3.0, warmup, cooldown, ticks_between, burst, volley_eff_cata, 1.0)
    early5s_base = estimate_early_window_dmg(5.0, warmup, cooldown, ticks_between, burst, volley_eff_cata, 1.0)

    meta_inflation = p4_dark_cent_single / max(0.1, p1_real_cata)
    warmup_share = (warmup / cyc_base) if cyc_base > 0 else 0.0

    return {
        "cycleBase": round(cyc_base, 3),
        "cycleSpec": round(cyc_spec, 3),
        "cycleHyper": round(cyc_hyper, 3),
        "cooldownFloorSec": round(cooldown_floor, 3),
        "warmupShare": round(warmup_share, 3),
        "rawBase": round(raw_base, 2),
        "rawHyper": round(raw_hyper, 2),
        "dpsCeiling100HitCata": round(raw_hyper * ret_cata, 2),
        "dpsCeiling100HitCent": round(raw_hyper * ret_cent, 2),
        "volleyAlphaCata": round(volley_eff_cata, 2),
        "early3sDmgCata": round(early3s_base, 2),
        "early5sDmgCata": round(early5s_base, 2),
        "p1_dpsaOfficial": round(raw_base * acc_avg, 2),
        "p1_dpsaPeak": round(p1_dpsa_peak, 2),
        "p1_eDpsaMarine": round(p1_edpsa_marine, 2),
        "p1_eDpsaCata": round(p1_edpsa_cata, 2),
        "p1_realCata": round(p1_real_cata, 2),
        "p2_specCata": round(p2_real_cata, 2),
        "p2_specCent": round(p2_real_cent, 2),
        "p3_hyperCata": round(p3_real_cata, 2),
        "p3_hyperCent": round(p3_real_cent, 2),
        "p4_darkCentSingle": round(p4_dark_cent_single, 2),
        "p4_darkCentWithStray": round(p4_dark_cent_stray, 2),
        "p4_hitChanceCent": round(hit_p4_cent, 3),
        "fixed30_s10": round(f30_s10, 2),
        "fixed30_s20": round(f30_s20, 2),
        "fixed30_s20_hyper": round(f30_s20_hyper, 2),
        "fixed30_s30": round(f30_s30, 2),
        "fixed35_s20": round(f35_s20, 2),
        "fixed35_s20_hyper": round(f35_s20_hyper, 2),
        "fixed35_s30": round(f35_s30, 2),
        "metaInflationRatio": round(meta_inflation, 2),
        "effAp": round(q_ap, 3),
        "retCata": round(ret_cata, 3),
        "retCent": round(ret_cent, 3),
    }

def load_active_mods():
    tree = ET.parse(MODS_CONFIG)
    root = tree.getroot()
    active = [li.text.strip().lower() for li in root.findall("./activeMods/li") if li.text]
    pkg_map = {}
    for base in SEARCH_ROOTS:
        if not os.path.isdir(base):
            continue
        for d in os.listdir(base):
            full = os.path.join(base, d)
            about = os.path.join(full, "About", "About.xml")
            if os.path.isfile(about):
                try:
                    ar = ET.parse(about).getroot()
                    pid = ar.findtext("packageId")
                    name = ar.findtext("name") or d
                    if pid:
                        pkg_map[pid.strip().lower()] = (name.strip(), full)
                except Exception:
                    pass
    resolved = [(pid, pkg_map[pid][0], pkg_map[pid][1]) for pid in active if pid in pkg_map]
    return resolved, set(active)

def check_mod_cond(elem, active_set):
    for attr, mode in (("IfModActive", "all"), ("IfModActiveAny", "any"), ("IfModNotActive", "none")):
        val = elem.attrib.get(attr)
        if not val:
            continue
        req = [x.strip().lower() for x in val.split(",") if x.strip()]
        if mode == "all" and not all(r in active_set for r in req): return False
        if mode == "any" and not any(r in active_set for r in req): return False
        if mode == "none" and any(r in active_set for r in req): return False
    return True

def get_load_folders(mod_path, active_set, target_ver="1.7"):
    lf = os.path.join(mod_path, "LoadFolders.xml")
    if os.path.isfile(lf):
        try:
            root = ET.parse(lf).getroot()
            node = root.find(f"v{target_ver}")
            if node is None:
                cands = []
                tt = tuple(int(x) for x in target_ver.split("."))
                for c in root:
                    if c.tag.startswith("v"):
                        try:
                            vt = tuple(int(x) for x in c.tag[1:].split("."))
                            if vt <= tt: cands.append((vt, c))
                        except Exception:
                            pass
                if cands:
                    cands.sort(key=lambda x: x[0], reverse=True)
                    node = cands[0][1]
            if node is not None:
                out = []
                for li in node.findall("li"):
                    if not check_mod_cond(li, active_set): continue
                    rel = (li.text or "").strip()
                    p = mod_path if rel in ("/", "", ".") else os.path.join(mod_path, rel.lstrip("/\\"))
                    if os.path.isdir(p): out.append(p)
                return out
        except Exception:
            pass
    out = [mod_path]
    common = os.path.join(mod_path, "Common")
    if os.path.isdir(common): out.append(common)
    tt = tuple(int(x) for x in target_ver.split("."))
    vcands = []
    for d in os.listdir(mod_path):
        full = os.path.join(mod_path, d)
        if os.path.isdir(full):
            parts = d.split(".")
            if len(parts) == 2 and all(p.isdigit() for p in parts):
                vt = (int(parts[0]), int(parts[1]))
                if vt <= tt: vcands.append((vt, full))
    if vcands:
        vcands.sort(key=lambda x: x[0], reverse=True)
        out.append(vcands[0][1])
    return out

def merge_xml(parent_elem, child_elem):
    result = copy.deepcopy(parent_elem)
    result.attrib = dict(child_elem.attrib)
    for child in child_elem:
        tag = child.tag
        inherit = child.attrib.get("Inherit", "True").lower() != "false"
        if tag == "li":
            result.append(copy.deepcopy(child))
            continue
        existing = result.find(tag)
        if existing is None or not inherit:
            if existing is not None: result.remove(existing)
            result.append(copy.deepcopy(child))
        else:
            if any(c.tag == "li" for c in child) or any(c.tag == "li" for c in existing):
                for c in child: existing.append(copy.deepcopy(c))
            elif len(child) > 0:
                merged = merge_xml(existing, child)
                idx = list(result).index(existing)
                result.remove(existing)
                result.insert(idx, merged)
            else:
                existing.text = child.text
                existing.attrib = dict(child.attrib)
                for sub in list(existing): existing.remove(sub)
    return result

def get_float(elem, path, default=0.0):
    if elem is None: return default
    t = elem.findtext(path)
    if t is None: return default
    try: return float(t.strip())
    except Exception: return default

def get_stat(td, name, default=0.0):
    return get_float(td.find("statBases"), name, default)

def estimate_silver_cost(td):
    total = 0.0
    cl = td.find("costList")
    has_spacer = False
    if cl is not None:
        for item in cl:
            try:
                cnt = float((item.text or "0").strip())
            except Exception:
                cnt = 0.0
            if item.tag == "ComponentSpacer" and cnt > 0:
                has_spacer = True
            unit = MATERIAL_PRICES.get(item.tag, 12.0)
            total += cnt * unit
    stuff_cnt = get_float(td, "costStuffCount", 0.0)
    if stuff_cnt > 0:
        total += stuff_cnt * 2.5
    return round(total, 1), has_spacer

def infer_tech_tier(td, silver_cost, has_spacer):
    tl = (td.findtext("techLevel") or "").strip()
    rm = td.find("recipeMaker")
    req = (rm.findtext("researchPrerequisite") or "") if rm is not None else ""
    req_l = req.lower()
    if tl in ("Archotech", "Ultra") or has_spacer or silver_cost >= 900 or "pulse" in req_l or "charge" in req_l or "ultra" in req_l:
        return "Endgame" if (silver_cost >= 1100 or tl in ("Archotech", "Ultra")) else "T3_Spacer"
    if tl == "Spacer" or silver_cost >= 450:
        return "T3_Spacer"
    if tl == "Industrial" or silver_cost >= 180:
        return "T2_Industrial"
    return "T1_Low"

def range_bucket(rng, is_melee):
    if is_melee or rng <= 2.0:
        return "Melee"
    if rng <= 25.0:
        return "<=25"
    if rng <= 34.0:
        return "26-34"
    if rng <= 40.0:
        return "35-40"
    return ">=41"

def parse_float_range_mid(text, default=0.0):
    if not text:
        return default
    t = text.strip()
    if "~" in t:
        parts = t.split("~", 1)
        try:
            return (float(parts[0]) + float(parts[1])) / 2.0
        except Exception:
            return default
    try:
        return float(t)
    except Exception:
        return default


def run_static_scan(out_json=None, filter_mods=None, mech_turret_out_json=None):
    active_mods, active_set = load_active_mods()
    named = {}
    all_defs = []
    zh_labels = {}

    for pid, mod_name, mod_path in active_mods:
        for folder in get_load_folders(mod_path, active_set, TARGET_VERSION):
            defs_dir = os.path.join(folder, "Defs")
            if os.path.isdir(defs_dir):
                for dp, _, fn in os.walk(defs_dir):
                    for f in fn:
                        if not f.endswith(".xml"): continue
                        try:
                            root = ET.parse(os.path.join(dp, f)).getroot()
                        except Exception:
                            continue
                        if root.tag != "Defs": continue
                        for elem in root:
                            if elem.tag in ("ThingDef", "DamageDef"):
                                nm = elem.attrib.get("Name")
                                if nm: named[nm] = elem
                                all_defs.append((elem.tag, elem, pid, mod_name, os.path.relpath(os.path.join(dp, f), mod_path)))
            lang_root = os.path.join(folder, "Languages")
            if os.path.isdir(lang_root):
                for entry in os.listdir(lang_root):
                    if not entry.startswith("ChineseSimplified"): continue
                    fe = os.path.join(lang_root, entry)
                    if os.path.isdir(fe):
                        zdir = os.path.join(fe, "DefInjected", "ThingDef")
                        if os.path.isdir(zdir):
                            for dp, _, fn in os.walk(zdir):
                                for f in fn:
                                    if not f.endswith(".xml"): continue
                                    try:
                                        zr = ET.parse(os.path.join(dp, f)).getroot()
                                        for c in zr:
                                            if c.tag.endswith(".label") and c.text:
                                                zh_labels[c.tag[:-6]] = c.text.strip()
                                    except Exception:
                                        pass
                    elif entry.endswith(".tar") and os.path.isfile(fe):
                        try:
                            with tarfile.open(fe) as tf:
                                for m in tf.getmembers():
                                    if "DefInjected/ThingDef/" in m.name and m.name.endswith(".xml"):
                                        try:
                                            zr = ET.fromstring(tf.extractfile(m).read())
                                            for c in zr:
                                                if c.tag.endswith(".label") and c.text:
                                                    zh_labels[c.tag[:-6]] = c.text.strip()
                                        except Exception:
                                            pass
                        except Exception:
                            pass

    res_named = {}
    def resolve(elem, seen=None):
        if seen is None: seen = set()
        pn = elem.attrib.get("ParentName")
        if not pn or pn not in named or pn in seen: return elem
        if pn in res_named: pe = res_named[pn]
        else:
            pe = resolve(named[pn], seen | {pn})
            res_named[pn] = pe
        return merge_xml(pe, elem)

    things = {}
    damages = {}
    for tag, elem, pid, mname, rp in all_defs:
        if elem.attrib.get("Abstract", "").lower() == "true": continue
        r = resolve(elem)
        dn = (r.findtext("defName") or "").strip()
        if not dn: continue
        if tag == "ThingDef": things[dn] = (r, pid, mname, rp)
        elif tag == "DamageDef": damages[dn] = r

    # Map turretGunDef -> host turret buildings (inherits cooldown/warmup override & silver cost/combatPower)
    turret_buildings = defaultdict(list)
    for dn, (td, pid, mname, rp) in things.items():
        bld = td.find("building")
        if bld is None:
            continue
        tgun = (bld.findtext("turretGunDef") or "").strip()
        if not tgun:
            continue
        scost, _ = estimate_silver_cost(td)
        turret_buildings[tgun].append({
            "buildingDef": dn,
            "buildingLabel": zh_labels.get(dn) or (td.findtext("label") or dn).strip(),
            "buildingPid": pid,
            "buildingModName": "原版 (含全部DLC)" if pid.startswith("ludeon.rimworld") else mname,
            "silverCostEst": scost,
            "combatPower": round(get_float(bld, "combatPower", 0.0), 1),
            "burstCooldownOverride": get_float(bld, "turretBurstCooldownTime", -1.0),
            "burstWarmupAvg": round(parse_float_range_mid(bld.findtext("turretBurstWarmupTime"), -1.0), 3),
        })

    def evaluate_weapon(dn, td, pid, mname, rp, bld_override=None, mount_cat="Primary"):
        verbs = td.findall("./verbs/li")
        v = verbs[0] if verbs else None
        vc = (v.findtext("verbClass") or "Verb_Shoot").strip() if v is not None else ""
        if "OneUse" in vc or "ArcSpray" in vc or "SpewFire" in vc or "Verb_Spawn" in vc:
            return None
        dp = (v.findtext("defaultProjectile") or "").strip() if v is not None else ""
        rng = get_float(v, "range", 0.0) if v is not None else 0.0
        is_ranged = (v is not None) and (bool(dp) or rng > 2.0)

        risk_flags = []
        for li in td.findall("./comps/li"):
            cls = li.attrib.get("Class") or li.findtext("compClass") or ""
            if any(k in cls for k in ("ActiveMatter", "WeaponCharge", "VerbSwitch", "Ability", "LotiQi", "ColdEssence", "Dogma", "Transformable", "EnergyWeapon", "SecondaryVerb", "BFRAmmo", "Steam", "ShieldProjector", "Turret")):
                risk_flags.append(f"Comp:{cls.split('.')[-1]}")

        silver_cost, has_spacer = estimate_silver_cost(td)
        if bld_override and bld_override.get("silverCostEst", 0.0) > silver_cost:
            silver_cost = bld_override["silverCostEst"]
        tech_tier = infer_tech_tier(td, silver_cost, has_spacer)

        if not is_ranged:
            tools = td.findall("./tools/li")
            if not tools:
                return None
            best_dps = 0.0
            best_pw = 0.0
            best_cd = 2.0
            best_ap = 0.0
            for t in tools:
                pw = get_float(t, "power", 0.0)
                cd = max(0.2, get_float(t, "cooldownTime", 2.0))
                ap = get_float(t, "armorPenetration", -1.0)
                if ap < 0: ap = pw * 0.015
                if pw / cd > best_dps:
                    best_dps = pw / cd
                    best_pw, best_cd, best_ap = pw, cd, ap
            if best_dps <= 0:
                return None
            ret_cata = armor_retention(ARMOR_BENCHMARKS["Cataphract"]["Sharp"], best_ap)
            ret_cent = armor_retention(ARMOR_BENCHMARKS["Centipede"]["Sharp"], best_ap)
            ret_cata_leg = armor_retention(ARMOR_BENCHMARKS["Cataphract"]["Sharp"], best_ap * 1.5)
            ret_cent_leg = armor_retention(ARMOR_BENCHMARKS["Centipede"]["Sharp"], best_ap * 1.5)
            rec = {
                "pid": pid,
                "modName": "原版 (含全部DLC)" if pid.startswith("ludeon.rimworld") else mname,
                "defName": dn,
                "label": zh_labels.get(dn) or (td.findtext("label") or dn).strip(),
                "mountCategory": mount_cat,
                "isMelee": True,
                "dmg": round(best_pw, 2),
                "ap": round(best_ap, 3),
                "armorCat": "Sharp",
                "burst": 1,
                "pellets": 1,
                "warmup": 0.0,
                "cooldown": round(best_cd, 2),
                "range": 1.4,
                "rangeBucket": "Melee",
                "silverCostEst": silver_cost,
                "techTier": tech_tier,
                "heatMechPenalty": False,
                "requiresLiveVerification": len(risk_flags) > 0,
                "riskFlags": risk_flags,
                "p1_realCata": round(best_dps * 0.85 * ret_cata, 2),
                "p4_darkCentSingle": round(best_dps * 0.90 * ret_cent, 2),
                "p4_darkCentWithStray": round(best_dps * 0.90 * ret_cent, 2),
                "legendary": {
                    "p1_realCata": round(best_dps * 1.5 * 0.92 * ret_cata_leg, 2),
                    "p4_darkCentSingle": round(best_dps * 1.5 * 0.95 * ret_cent_leg, 2),
                    "fixed30_s20": 0.0,
                    "fixed35_s20": 0.0,
                }
            }
            if bld_override:
                rec["turretBuilding"] = bld_override
            return rec

        warmup = get_float(v, "warmupTime", 0.0)
        if bld_override and bld_override.get("burstWarmupAvg", -1.0) >= 0.0:
            warmup = bld_override["burstWarmupAvg"]
        burst = int(get_float(v, "burstShotCount", 1))
        tbb = int(get_float(v, "ticksBetweenBurstShots", 15))
        if "Verb_ChargeShootSustained" in vc and burst > 200:
            mc = get_stat(td, "Ancot_WeaponMaxCharge", 0.0)
            if mc > 0: burst = int(mc)
        cd = get_stat(td, "RangedWeapon_Cooldown", 0.0)
        if cd <= 0.0:
            cd = get_float(v, "defaultCooldownTime", 0.0)
        if bld_override and bld_override.get("burstCooldownOverride", -1.0) >= 0.0:
            cd = bld_override["burstCooldownOverride"]
        dmult = get_stat(td, "RangedWeapon_DamageMultiplier", 1.0)
        acc_t = min(max(get_stat(td, "AccuracyTouch", 1.0), 0.01), 1.0)
        acc_s = min(max(get_stat(td, "AccuracyShort", 1.0), 0.01), 1.0)
        acc_m = min(max(get_stat(td, "AccuracyMedium", 1.0), 0.01), 1.0)
        acc_l = min(max(get_stat(td, "AccuracyLong", 1.0), 0.01), 1.0)

        pellets = 1
        for ptag in ("pelletCount", "bulletPerBurstShot", "burstCount", "projectilesPerShot", "scatterProjectileCount"):
            pv = get_float(v, ptag, 0.0)
            if pv >= 2.0:
                pellets = int(pv); break

        ptd = things[dp][0] if dp in things else None
        pc = (ptd.findtext("thingClass") or "Bullet").strip() if ptd is not None else ""
        if ptd is not None and pellets == 1:
            for e in ptd.iter():
                if e.tag in ("pelletCount", "bulletPerBurstShot", "projectilesPerShot"):
                    try:
                        pv = float((e.text or "").strip())
                        if pv >= 2.0: pellets = int(pv); break
                    except Exception: pass

        dmg, ap, extra_dmg, acat, ddef_name = 0.0, 0.0, 0.0, "Sharp", ""
        if ptd is not None and ptd.find("projectile") is not None:
            p = ptd.find("projectile")
            ddef_name = (p.findtext("damageDef") or "").strip()
            db = get_float(p, "damageAmountBase", -1.0)
            apb = get_float(p, "armorPenetrationBase", -1.0)
            for ed in p.findall("./extraDamages/li"):
                extra_dmg += get_float(ed, "amount", 0.0) * get_float(ed, "chance", 1.0)
            dde = damages.get(ddef_name)
            if db < 0 and dde is not None: db = get_float(dde, "defaultDamage", 0.0)
            dmg = round(db * dmult)
            if dde is not None: acat = (dde.findtext("armorCategory") or "None").strip()
            if acat == "None": ap = 0.0
            else:
                ap = apb if (db != -1 or apb >= 0) else (get_float(dde, "defaultArmorPenetration", -1.0) if dde is not None else -1.0)
                if ap < 0: ap = dmg * 0.015
        if dmg + extra_dmg <= 0.001: return None

        if vc not in STANDARD_VERBS: risk_flags.append(f"Verb:{vc.split('.')[-1]}")
        if pc and pc not in STANDARD_PROJS: risk_flags.append(f"Proj:{pc.split('.')[-1]}")

        m_norm = compute_quality_metrics(dmg, extra_dmg, ap, acat, burst, pellets, warmup, cd, tbb, rng, acc_t, acc_s, acc_m, acc_l, 1.0)
        m_leg = compute_quality_metrics(dmg, extra_dmg, ap, acat, burst, pellets, warmup, cd, tbb, rng, acc_t, acc_s, acc_m, acc_l, 1.5)

        rec = {
            "pid": pid,
            "modName": "原版 (含全部DLC)" if pid.startswith("ludeon.rimworld") else mname,
            "defName": dn,
            "label": zh_labels.get(dn) or (td.findtext("label") or dn).strip(),
            "mountCategory": mount_cat,
            "isMelee": False,
            "dmg": dmg,
            "ap": round(ap, 3),
            "armorCat": acat,
            "burst": burst,
            "pellets": pellets,
            "warmup": round(warmup, 3),
            "cooldown": round(cd, 3),
            "range": rng,
            "rangeBucket": range_bucket(rng, False),
            "silverCostEst": silver_cost,
            "techTier": tech_tier,
            "heatMechPenalty": (acat == "Heat"),
            "requiresLiveVerification": len(risk_flags) > 0,
            "riskFlags": risk_flags,
            "legendary": m_leg,
        }
        if bld_override:
            rec["turretBuilding"] = bld_override
        rec.update(m_norm)
        return rec

    results = []
    mech_turret_results = []
    for dn, (td, pid, mname, rp) in things.items():
        if filter_mods and not any(pid.startswith(fm.lower()) for fm in filter_mods): continue
        eq = td.findtext("equipmentType")
        tags = [li.text.strip() for li in td.findall("./weaponTags/li") if li.text]
        tags_l = [t.lower() for t in tags]
        dd = (td.findtext("destroyOnDrop") or "false").lower() == "true"
        dn_l, rp_l = dn.lower(), rp.lower()
        is_turret_bld = dn in turret_buildings
        is_excluded_tag = any("turret" in t or "mechanoid" in t or "battleship" in t for t in tags_l)
        is_excluded_path = ("turret" in dn_l or "turret" in rp_l or "mech" in rp_l or "drone" in dn_l or "drone" in rp_l or "building" in rp_l or dn_l.endswith("_unique"))
        is_excluded_dod = dd and not (pid == "asel.monolynrace" and "dogma" in tags_l and "mech" not in dn_l)

        if eq == "Primary" and not is_excluded_tag and not is_excluded_path and not is_excluded_dod and not is_turret_bld:
            rec = evaluate_weapon(dn, td, pid, mname, rp, None, "Primary")
            if rec: results.append(rec)
            continue

        # Collect mechanoid, turret, drone, and soulbound weapons separately
        if (eq == "Primary" or is_turret_bld or any(td.findall("./verbs/li"))) and not dn_l.endswith("_unique"):
            if not (is_turret_bld or is_excluded_tag or is_excluded_path or dd or ("mechweapon" in dn_l)):
                continue
            bld_ov = turret_buildings[dn][0] if is_turret_bld else None
            if is_turret_bld:
                cat = "Turret_Building"
            elif "mechweapon" in dn_l or ("mech" in dn_l and "turret" in dn_l):
                cat = "Mech_TurretMount"
            elif "turret" in dn_l or "turret" in rp_l or any("turret" in t for t in tags_l):
                cat = "Turret_Other"
            elif "drone" in dn_l or "drone" in rp_l:
                cat = "Drone_Weapon"
            elif any("mechanoid" in t or "battleship" in t for t in tags_l) or "mech" in dn_l or "mech" in rp_l:
                cat = "Mechanoid_Weapon"
            else:
                cat = "Soulbound_Or_Special"
            rec = evaluate_weapon(dn, td, pid, mname, rp, bld_ov, cat)
            if rec: mech_turret_results.append(rec)

    if out_json:
        os.makedirs(os.path.dirname(os.path.abspath(out_json)), exist_ok=True)
        with open(out_json, "w", encoding="utf-8") as f:
            json.dump({"weapons": results}, f, ensure_ascii=False, indent=2)

    if mech_turret_out_json:
        os.makedirs(os.path.dirname(os.path.abspath(mech_turret_out_json)), exist_ok=True)
        with open(mech_turret_out_json, "w", encoding="utf-8") as f:
            json.dump({"weapons": mech_turret_results}, f, ensure_ascii=False, indent=2)
        mt_cats = defaultdict(int)
        for w in mech_turret_results:
            mt_cats[w["mountCategory"]] += 1
        print(f"Scanned {len(mech_turret_results)} mechanoid/turret/drone weapons: {dict(mt_cats)}")

    ranged_res = [r for r in results if not r.get("isMelee")]
    melee_res = [r for r in results if r.get("isMelee")]
    print(f"Scanned {len(results)} primary weapons ({len(ranged_res)} ranged + {len(melee_res)} melee) across active mods ({sum(1 for r in results if r['requiresLiveVerification'])} flagged for live C# verification).")

    print("\n=== TOP 15: [白板工况] 对骑士装甲实战 eDPSA (Normal, Aim=1.0, Day) ===")
    for i, w in enumerate(sorted(ranged_res, key=lambda x: -x["p1_realCata"])[:15], 1):
        flag = " [C#]" if w["requiresLiveVerification"] else ""
        print(f" {i:2d}. {w['modName']:20s} | {w['label']:16s} | Base={w['p1_realCata']:5.2f} | Leg30m(S20)={w['legendary']['fixed30_s20']:5.2f} | DarkCent={w['p4_darkCentSingle']:6.2f}{flag}")

    print("\n=== TOP 15: [极速夜战打蜈蚣工况] (-99% Aim, Darkness +0.25, 2.0x Size, 72%S/200%H) ===")
    for i, w in enumerate(sorted(ranged_res, key=lambda x: -x["p4_darkCentSingle"])[:15], 1):
        flag = " [C#]" if w["requiresLiveVerification"] else ""
        heat = " [HEAT!]" if w["heatMechPenalty"] else ""
        print(f" {i:2d}. {w['modName']:20s} | {w['label']:16s} | DarkCent={w['p4_darkCentSingle']:6.2f} (含流弹 {w['p4_darkCentWithStray']:6.2f}) | Base={w['p1_realCata']:5.2f} | 膨胀={w['metaInflationRatio']:4.1f}x{heat}{flag}")

    print("\n=== TOP 15: [传奇品质 + 20射术 · 30格固定阵地线] (射程<30格计0) ===")
    for i, w in enumerate(sorted(ranged_res, key=lambda x: -x["legendary"]["fixed30_s20"])[:15], 1):
        flag = " [C#]" if w["requiresLiveVerification"] else ""
        print(f" {i:2d}. {w['modName']:20s} | {w['label']:16s} | Leg30m={w['legendary']['fixed30_s20']:5.2f} | Leg35m={w['legendary']['fixed35_s20']:5.2f} | 0瞄30m={w['legendary']['fixed30_s20_hyper']:5.2f} | 成本≈{w['silverCostEst']:.0f}{flag}")

    return results

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="RimBench 4-Profile Static Weapon Scanner")
    ap.add_argument("--out", default=None, help="Write static_baseline.json path")
    ap.add_argument("--mech-turret-out", default=None, help="Write mechanoid/turret/drone static JSON path")
    ap.add_argument("--mods", nargs="*", default=None, help="Filter packageId prefixes")
    args = ap.parse_args()
    run_static_scan(out_json=args.out, filter_mods=args.mods, mech_turret_out_json=args.mech_turret_out)
