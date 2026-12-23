#!/usr/bin/env python3
"""
RimBench Mod Update-Time Lock & Drift Verification Tool.

Supports:
  - lock: Snapshot all active mods (Workshop timeupdated from appworkshop_294100.acf,
          max content mtime, and deterministic XML/DLL SHA-256) into BenchData/mod_lock.json.
  - verify: Verify active mods match mod_lock.json (exit code 0 if clean, 2 if drifted).
  - diff: Print human-readable or JSON diff of added/removed/updated mods since lock.
  - freeze-acf / unfreeze-acf: Toggle read-only attribute on Steam appworkshop_294100.acf
          to prevent unscheduled Workshop updates on remote test machines.
"""
import argparse
import hashlib
import json
import os
import re
import socket
import stat
import subprocess
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

_SCRIPT_PARENT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_IN_MOD_DIR = os.path.isfile(os.path.join(_SCRIPT_PARENT, "About", "About.xml"))
MOD_ROOT = _SCRIPT_PARENT if _IN_MOD_DIR else r"e:\SteamLibrary\steamapps\common\RimWorld\Mods\RimBench"
_CANDIDATE_RW = os.path.dirname(os.path.dirname(_SCRIPT_PARENT)) if (_IN_MOD_DIR and os.path.basename(os.path.dirname(_SCRIPT_PARENT)).lower() == "mods") else ""
RIMWORLD_DIR = _CANDIDATE_RW if (_CANDIDATE_RW and (os.path.isfile(os.path.join(_CANDIDATE_RW, "RimWorld.exe")) or os.path.isfile(os.path.join(_CANDIDATE_RW, "RimWorldWin64.exe")))) else r"e:\SteamLibrary\steamapps\common\RimWorld"
_STEAMAPPS = os.path.dirname(os.path.dirname(RIMWORLD_DIR))
_CANDIDATE_WS = os.path.join(_STEAMAPPS, "workshop", "content", "294100")
_CANDIDATE_ACF = os.path.join(_STEAMAPPS, "workshop", "appworkshop_294100.acf")
WORKSHOP_DIR = _CANDIDATE_WS if os.path.isdir(_CANDIDATE_WS) else r"e:\SteamLibrary\steamapps\workshop\content\294100"
ACF_PATH = _CANDIDATE_ACF if os.path.isfile(_CANDIDATE_ACF) else r"e:\SteamLibrary\steamapps\workshop\appworkshop_294100.acf"
SAVE_ROOT = os.path.expandvars(r"%USERPROFILE%\AppData\LocalLow\Ludeon Studios\RimWorld by Ludeon Studios")
MODS_CONFIG = os.path.join(SAVE_ROOT, "Config", "ModsConfig.xml")
DEFAULT_LOCK_FILE = os.path.join(MOD_ROOT, "BenchData", "mod_lock.json")

SELF_PACKAGE_ID = "zyszhao.rimbench"
CONTENT_SUBDIRS = ("About", "Defs", "Patches", "Assemblies", "Common", "1.7", "1.6", "1.5")
SKIP_DIRS = {".git", "BenchData", "obj", "bin", "__pycache__", ".vs"}
HASH_EXTS = {".xml", ".dll"}


def _epoch_to_local_iso(epoch):
    if epoch is None or epoch <= 0:
        return None
    return datetime.fromtimestamp(epoch).astimezone().isoformat(timespec="seconds")


def parse_workshop_acf(acf_path=ACF_PATH):
    """Parse Steam VDF appworkshop_294100.acf -> {workshop_id: {size, timeupdated, manifest}}."""
    items = {}
    if not acf_path or not os.path.isfile(acf_path):
        return items

    with open(acf_path, "r", encoding="utf-8", errors="replace") as f:
        lines = f.readlines()

    in_installed = False
    installed_depth = 0
    depth = 0
    current_id = None
    current_depth = 0
    kv_re = re.compile(r'^\s*"([^"]+)"\s+"([^"]*)"\s*$')
    sec_re = re.compile(r'^\s*"([^"]+)"\s*$')

    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        if line == "{":
            depth += 1
            continue
        if line == "}":
            if current_id is not None and depth == current_depth:
                current_id = None
            depth -= 1
            if in_installed and depth < installed_depth:
                in_installed = False
            continue

        m_kv = kv_re.match(raw)
        if m_kv:
            k, v = m_kv.group(1), m_kv.group(2)
            if in_installed and current_id is not None and depth == current_depth:
                entry = items.setdefault(current_id, {})
                if k == "size":
                    try:
                        entry["size"] = int(v)
                    except ValueError:
                        entry["size"] = 0
                elif k == "timeupdated":
                    try:
                        entry["timeupdated"] = int(v)
                    except ValueError:
                        entry["timeupdated"] = 0
                elif k == "manifest":
                    entry["manifest"] = v
            continue

        m_sec = sec_re.match(raw)
        if m_sec:
            sec_name = m_sec.group(1)
            if not in_installed and sec_name == "WorkshopItemsInstalled":
                in_installed = True
                installed_depth = depth + 1
            elif in_installed and depth == installed_depth and sec_name.isdigit():
                current_id = sec_name
                current_depth = depth + 1
                items.setdefault(current_id, {"size": 0, "timeupdated": 0, "manifest": ""})

    return items


def is_acf_readonly(acf_path=ACF_PATH):
    if not acf_path or not os.path.isfile(acf_path):
        return None
    st = os.stat(acf_path)
    attrs = getattr(st, "st_file_attributes", None)
    if attrs is not None:
        return bool(attrs & stat.FILE_ATTRIBUTE_READONLY)
    return not os.access(acf_path, os.W_OK)


def set_acf_readonly(acf_path=ACF_PATH, readonly=True):
    if not acf_path or not os.path.isfile(acf_path):
        raise FileNotFoundError(f"ACF file not found: {acf_path}")
    if os.name == "nt":
        flag = "+R" if readonly else "-R"
        subprocess.run(["attrib", flag, acf_path], check=True)
    else:
        mode = os.stat(acf_path).st_mode
        if readonly:
            os.chmod(acf_path, mode & ~(stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH))
        else:
            os.chmod(acf_path, mode | stat.S_IWUSR)
    return is_acf_readonly(acf_path)


def _read_about_xml(about_path):
    pkg_id = None
    name = None
    try:
        root = ET.parse(about_path).getroot()
        pkg_el = root.find("packageId")
        if pkg_el is not None and pkg_el.text:
            pkg_id = pkg_el.text.strip().lower()
        name_el = root.find("name")
        if name_el is not None and name_el.text:
            name = name_el.text.strip()
    except Exception:
        with open(about_path, "r", encoding="utf-8", errors="replace") as f:
            txt = f.read()
        m_pkg = re.search(r"<packageId>\s*([^<]+?)\s*</packageId>", txt, re.IGNORECASE)
        if m_pkg:
            pkg_id = m_pkg.group(1).strip().lower()
        m_name = re.search(r"<name>\s*([^<]+?)\s*</name>", txt, re.IGNORECASE)
        if m_name:
            name = m_name.group(1).strip()
    return pkg_id, name


def index_installed_mods(rimworld_dir=RIMWORLD_DIR, workshop_dir=WORKSHOP_DIR):
    """Map lowercased packageId -> {packageId, name, source, workshopId, path}."""
    mods = {}

    def scan_parent(parent_dir, source, is_workshop=False):
        if not parent_dir or not os.path.isdir(parent_dir):
            return
        for entry in sorted(os.listdir(parent_dir)):
            mod_dir = os.path.join(parent_dir, entry)
            if not os.path.isdir(mod_dir):
                continue
            about_path = os.path.join(mod_dir, "About", "About.xml")
            if not os.path.isfile(about_path):
                continue
            pkg_id, name = _read_about_xml(about_path)
            if not pkg_id:
                continue
            mods[pkg_id] = {
                "packageId": pkg_id,
                "name": name or entry,
                "source": source,
                "workshopId": entry if (is_workshop and entry.isdigit()) else None,
                "path": mod_dir,
            }

    # Precedence: core < workshop < local Mods/ (local overrides workshop on duplicate packageId)
    scan_parent(os.path.join(rimworld_dir, "Data"), "core", is_workshop=False)
    scan_parent(workshop_dir, "workshop", is_workshop=True)
    scan_parent(os.path.join(rimworld_dir, "Mods"), "local", is_workshop=False)
    return mods


def compute_mod_fingerprint(mod_dir):
    """Compute deterministic SHA-256 and max mtime across About/Defs/Patches/Assemblies/version dirs."""
    if not mod_dir or not os.path.isdir(mod_dir):
        return None, 0, None, None

    files = []
    load_folders = os.path.join(mod_dir, "LoadFolders.xml")
    if os.path.isfile(load_folders):
        files.append(("LoadFolders.xml", load_folders))

    for sub in CONTENT_SUBDIRS:
        sub_dir = os.path.join(mod_dir, sub)
        if not os.path.isdir(sub_dir):
            continue
        for root, dirs, fnames in os.walk(sub_dir):
            dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
            for fn in sorted(fnames):
                ext = os.path.splitext(fn)[1].lower()
                if ext not in HASH_EXTS:
                    continue
                full = os.path.join(root, fn)
                rel = os.path.relpath(full, mod_dir).replace("\\", "/")
                files.append((rel, full))

    files.sort(key=lambda x: x[0])
    agg = hashlib.sha256()
    max_mtime = 0.0

    for rel, full in files:
        try:
            st = os.stat(full)
            if st.st_mtime > max_mtime:
                max_mtime = st.st_mtime
            fh = hashlib.sha256()
            with open(full, "rb") as fp:
                while True:
                    chunk = fp.read(65536)
                    if not chunk:
                        break
                    fh.update(chunk)
            agg.update(rel.encode("utf-8"))
            agg.update(b":")
            agg.update(fh.hexdigest().encode("ascii"))
            agg.update(b"\n")
        except OSError:
            continue

    max_mtime_int = int(max_mtime) if max_mtime > 0 else None
    return agg.hexdigest(), len(files), max_mtime_int, _epoch_to_local_iso(max_mtime_int)


def read_active_package_ids(mods_config=MODS_CONFIG):
    if not os.path.isfile(mods_config):
        raise FileNotFoundError(f"ModsConfig.xml not found: {mods_config}")
    root = ET.parse(mods_config).getroot()
    am = root.find("activeMods")
    if am is None:
        return []
    return [li.text.strip().lower() for li in am.findall("li") if li.text and li.text.strip()]


def _compute_lock_hash(mod_records, strict_self=False):
    agg = hashlib.sha256()
    for m in mod_records:
        if not strict_self and m.get("packageId") == SELF_PACKAGE_ID:
            continue
        line = "|".join([
            m.get("packageId") or "",
            m.get("source") or "",
            str(m.get("steamTimeUpdated") or ""),
            m.get("contentSha256") or "",
        ])
        agg.update(line.encode("utf-8"))
        agg.update(b"\n")
    return agg.hexdigest()


def build_lock_snapshot(
    tag=None,
    mods_config=MODS_CONFIG,
    rimworld_dir=RIMWORLD_DIR,
    workshop_dir=WORKSHOP_DIR,
    acf_path=ACF_PATH,
    strict_self=False,
):
    active_ids = read_active_package_ids(mods_config)
    installed = index_installed_mods(rimworld_dir, workshop_dir)
    acf_items = parse_workshop_acf(acf_path)

    mod_records = []
    for pkg_id in active_ids:
        info = installed.get(pkg_id)
        if info is None:
            mod_records.append({
                "packageId": pkg_id,
                "name": pkg_id,
                "source": "missing",
                "workshopId": None,
                "path": None,
                "steamTimeUpdated": None,
                "steamTimeUpdatedLocal": None,
                "steamManifest": None,
                "contentMtimeMax": None,
                "contentMtimeMaxLocal": None,
                "hashedFileCount": 0,
                "contentSha256": None,
            })
            continue

        digest, fcount, mtime_max, mtime_local = compute_mod_fingerprint(info["path"])
        wid = info.get("workshopId")
        acf_entry = acf_items.get(wid) if wid else None
        stu = acf_entry.get("timeupdated") if acf_entry else None
        mod_records.append({
            "packageId": pkg_id,
            "name": info["name"],
            "source": info["source"],
            "workshopId": wid,
            "path": info["path"],
            "steamTimeUpdated": stu,
            "steamTimeUpdatedLocal": _epoch_to_local_iso(stu),
            "steamManifest": acf_entry.get("manifest") if acf_entry else None,
            "contentMtimeMax": mtime_max,
            "contentMtimeMaxLocal": mtime_local,
            "hashedFileCount": fcount,
            "contentSha256": digest,
        })

    now_local = datetime.now().astimezone()
    now_utc = now_local.astimezone(timezone.utc)
    lock_hash = _compute_lock_hash(mod_records, strict_self=strict_self)

    return {
        "schemaVersion": "v1",
        "lockTag": tag or now_local.strftime("lock_%Y%m%d_%H%M%S"),
        "lockedAtLocal": now_local.isoformat(timespec="seconds"),
        "lockedAtUtc": now_utc.isoformat(timespec="seconds"),
        "machine": socket.gethostname(),
        "strictSelf": bool(strict_self),
        "activeModCount": len(mod_records),
        "acfPath": acf_path,
        "acfReadOnly": is_acf_readonly(acf_path),
        "lockHash": lock_hash,
        "lockShortHash": lock_hash[:8],
        "mods": mod_records,
    }


def save_lock_snapshot(snapshot, lock_path=DEFAULT_LOCK_FILE):
    os.makedirs(os.path.dirname(os.path.abspath(lock_path)), exist_ok=True)
    with open(lock_path, "w", encoding="utf-8") as f:
        json.dump(snapshot, f, ensure_ascii=False, indent=2)
    return lock_path


def verify_against_lock(
    lock_path=DEFAULT_LOCK_FILE,
    strict_self=False,
    mods_config=MODS_CONFIG,
    rimworld_dir=RIMWORLD_DIR,
    workshop_dir=WORKSHOP_DIR,
    acf_path=ACF_PATH,
):
    with open(lock_path, "r", encoding="utf-8") as f:
        lock_data = json.load(f)

    current = build_lock_snapshot(
        tag="verify",
        mods_config=mods_config,
        rimworld_dir=rimworld_dir,
        workshop_dir=workshop_dir,
        acf_path=acf_path,
        strict_self=strict_self,
    )

    old_map = {
        m["packageId"]: m
        for m in lock_data.get("mods", [])
        if strict_self or m.get("packageId") != SELF_PACKAGE_ID
    }
    cur_map = {
        m["packageId"]: m
        for m in current.get("mods", [])
        if strict_self or m.get("packageId") != SELF_PACKAGE_ID
    }

    added = []
    removed = []
    updated = []

    for pid, cm in cur_map.items():
        if pid not in old_map:
            added.append({
                "packageId": pid,
                "name": cm.get("name"),
                "source": cm.get("source"),
                "newTimeUpdated": cm.get("steamTimeUpdated"),
                "newTimeUpdatedLocal": cm.get("steamTimeUpdatedLocal"),
                "newMtimeLocal": cm.get("contentMtimeMaxLocal"),
                "newHash": (cm.get("contentSha256") or "")[:12],
            })
            continue
        om = old_map[pid]
        stu_changed = om.get("steamTimeUpdated") != cm.get("steamTimeUpdated")
        hash_changed = om.get("contentSha256") != cm.get("contentSha256")
        src_changed = om.get("source") != cm.get("source")
        if stu_changed or hash_changed or src_changed:
            reasons = []
            if src_changed:
                reasons.append(f"source:{om.get('source')}->{cm.get('source')}")
            if stu_changed:
                reasons.append("steam_timeupdated")
            if hash_changed:
                reasons.append("content_sha256")
            updated.append({
                "packageId": pid,
                "name": cm.get("name") or om.get("name"),
                "reasons": reasons,
                "oldTimeUpdated": om.get("steamTimeUpdated"),
                "newTimeUpdated": cm.get("steamTimeUpdated"),
                "oldTimeUpdatedLocal": om.get("steamTimeUpdatedLocal"),
                "newTimeUpdatedLocal": cm.get("steamTimeUpdatedLocal"),
                "oldMtimeLocal": om.get("contentMtimeMaxLocal"),
                "newMtimeLocal": cm.get("contentMtimeMaxLocal"),
                "oldHash": (om.get("contentSha256") or "")[:12],
                "newHash": (cm.get("contentSha256") or "")[:12],
            })

    for pid, om in old_map.items():
        if pid not in cur_map:
            removed.append({
                "packageId": pid,
                "name": om.get("name"),
                "source": om.get("source"),
                "oldTimeUpdated": om.get("steamTimeUpdated"),
                "oldTimeUpdatedLocal": om.get("steamTimeUpdatedLocal"),
                "oldHash": (om.get("contentSha256") or "")[:12],
            })

    ok = (len(added) == 0 and len(removed) == 0 and len(updated) == 0)
    report = {
        "ok": ok,
        "lockMeta": {
            "lockTag": lock_data.get("lockTag"),
            "lockedAtLocal": lock_data.get("lockedAtLocal"),
            "lockedAtUtc": lock_data.get("lockedAtUtc"),
            "lockShortHash": lock_data.get("lockShortHash"),
            "activeModCount": lock_data.get("activeModCount"),
            "machine": lock_data.get("machine"),
        },
        "currentModCount": current.get("activeModCount"),
        "currentShortHash": current.get("lockShortHash"),
        "acfReadOnly": current.get("acfReadOnly"),
        "added": added,
        "removed": removed,
        "updated": updated,
    }
    return ok, report


def _print_diff_report(report):
    lm = report["lockMeta"]
    print(
        f"[RimBench Lock] Locked @ {lm.get('lockedAtLocal')} | "
        f"tag={lm.get('lockTag')} | hash=#{lm.get('lockShortHash')} | "
        f"mods={lm.get('activeModCount')} -> now={report['currentModCount']} | "
        f"acfReadOnly={report['acfReadOnly']}"
    )
    if report["ok"]:
        print("[RimBench Lock] OK: All active mods match the locked snapshot (0 drifted).")
        return
    if report["added"]:
        print(f"  + Added ({len(report['added'])}):")
        for item in report["added"]:
            print(f"    - {item['packageId']} ({item.get('name')}) [{item.get('source')}]")
    if report["removed"]:
        print(f"  - Removed ({len(report['removed'])}):")
        for item in report["removed"]:
            print(f"    - {item['packageId']} ({item.get('name')})")
    if report["updated"]:
        print(f"  * Updated ({len(report['updated'])}):")
        for item in report["updated"]:
            t_old = item.get("oldTimeUpdatedLocal") or item.get("oldMtimeLocal") or "-"
            t_new = item.get("newTimeUpdatedLocal") or item.get("newMtimeLocal") or "-"
            print(
                f"    - {item['packageId']} ({item.get('name')}) "
                f"[{','.join(item['reasons'])}] {t_old} -> {t_new} "
                f"({item['oldHash']} -> {item['newHash']})"
            )


def main():
    ap = argparse.ArgumentParser(description="RimBench Mod Update-Time Lock & Drift Verifier")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_lock = sub.add_parser("lock", help="Create/refresh BenchData/mod_lock.json from current active mods")
    p_lock.add_argument("--tag", default=None, help="Human-readable lock tag (e.g. remote_20261215)")
    p_lock.add_argument("--freeze-acf", action="store_true", help="Also set appworkshop_294100.acf to read-only")
    p_lock.add_argument("--strict-self", action="store_true", help="Include zyszhao.rimbench in lock hash")
    p_lock.add_argument("--lock-file", default=DEFAULT_LOCK_FILE)

    p_ver = sub.add_parser("verify", help="Verify current active mods match mod_lock.json (exit 2 on drift)")
    p_ver.add_argument("--strict-self", action="store_true")
    p_ver.add_argument("--lock-file", default=DEFAULT_LOCK_FILE)

    p_diff = sub.add_parser("diff", help="Show mod differences against mod_lock.json")
    p_diff.add_argument("--json", action="store_true", help="Print JSON output")
    p_diff.add_argument("--strict-self", action="store_true")
    p_diff.add_argument("--lock-file", default=DEFAULT_LOCK_FILE)

    sub.add_parser("freeze-acf", help="Set appworkshop_294100.acf read-only (+R)")
    sub.add_parser("unfreeze-acf", help="Clear read-only on appworkshop_294100.acf (-R)")

    args = ap.parse_args()

    if args.cmd == "freeze-acf":
        ro = set_acf_readonly(ACF_PATH, True)
        print(f"[RimBench Lock] {ACF_PATH} readonly={ro}")
        return
    if args.cmd == "unfreeze-acf":
        ro = set_acf_readonly(ACF_PATH, False)
        print(f"[RimBench Lock] {ACF_PATH} readonly={ro}")
        return

    if args.cmd == "lock":
        if args.freeze_acf:
            set_acf_readonly(ACF_PATH, True)
        snap = build_lock_snapshot(tag=args.tag, strict_self=args.strict_self)
        out = save_lock_snapshot(snap, args.lock_file)
        print(
            f"[RimBench Lock] Saved lock -> {out}\n"
            f"  lockedAtLocal : {snap['lockedAtLocal']}\n"
            f"  lockTag       : {snap['lockTag']}\n"
            f"  lockShortHash : #{snap['lockShortHash']}\n"
            f"  activeModCount: {snap['activeModCount']}\n"
            f"  acfReadOnly   : {snap['acfReadOnly']}"
        )
        return

    if not os.path.isfile(args.lock_file):
        print(f"[RimBench Lock] ERROR: lock file not found: {args.lock_file}", file=sys.stderr)
        sys.exit(1)

    ok, report = verify_against_lock(args.lock_file, strict_self=args.strict_self)
    if args.cmd == "diff":
        if args.json:
            print(json.dumps(report, ensure_ascii=False, indent=2))
        else:
            _print_diff_report(report)
        return

    _print_diff_report(report)
    if not ok:
        sys.exit(2)


if __name__ == "__main__":
    main()
