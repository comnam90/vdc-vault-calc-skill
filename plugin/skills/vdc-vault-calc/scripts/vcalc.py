#!/usr/bin/env python3
"""vcalc - token-efficient CLI for Veeam calculator Vault sizing (VM/Agent, NAS/Object).

Calls https://calculator.veeam.com/vse/api (no auth). Python 3 stdlib only.
Exit codes: 0 ok, 2 usage/validation, 3 API/network error.
"""
import argparse
import json
import os
import sys
import urllib.error
import urllib.request

BASE_URL = os.environ.get("VCALC_BASE_URL", "https://calculator.veeam.com/vse/api")
BLOCK_GEN = {"azure": 10, "aws": 30}
DISK_ARCHIVE, DISK_CAPACITY = 4, 13
TB_PER_TIB = 1.099511627776  # 2**40 / 10**12
# Minimums VBR enforces for Vault (higher values are allowed)
VAULT_MIN_IMMUT = 30     # Vault Foundation/Advanced immutability, days
ARCHIVE_MIN_IMMUT = 180  # Vault Archive immutability, days
ARCHIVE_MIN_MOVE = 90    # SOBR archive tier move (offload) period, days

SCHEMA = """vcalc.py vm   --tb N [--change 1] [--reduction 50] [--days 30] [--weeks 0] [--months 0] [--years 0]
              [--immut 30] [--platform azure|aws]
              [--archive [--archive-days 90] [--archive-immut 180] [--standalone]]
              [--growth 0 --forecast-years 0] [--window 8]
vcalc.py nas  --tb N [--type nas|object] [--items-m =int(tb)] [--sources 1] [--change 0.5] [--reduction 10]
              [--days 30] [--weeks 0] [--months 0] [--years 0] [--immut 30] [--platform azure|aws]
              [--growth 0 --forecast-years 0] [--window 8]
common: --format text|json  --points (vm only; restore point list)  --raw  --dry-run
units: all *_tb outputs are TiB (Vault bills in TiB; the API is binary but labels it "TB").
  --tb is TiB by default (VBR reports binary). Add --source-unit tb for decimal TB
  (NAS arrays, vendor or cloud figures); the CLI converts to TiB (/1.0995). change/reduction/growth are %.
rules (VBR minimums; higher is allowed): immut>=30 (vm+nas); days>=30 and >=immut.
  --archive (Vault Archive): archive-days>=90, archive-immut>=180,
  AND (weeks>=26 OR months>=6 OR years>=1), AND --platform azure (Vault Archive
  needs an Azure-edition Vault performance tier).
  --platform sets block generation: azure=10d, aws=30d.
rules (nas): no archive tier in Vault NAS; GFS weeks/months/years add to Vault storage.
output vm:  vault_tb (Storage required), archive_tb (Vault Archive), immut_overhead_tb,
            puts_k_mo perf/arch (first month / steady state, thousands of PUTs)
output nas: vault_tb (final), vault_tb_m1 (month 1), gfs_tb, puts_mo (month1/final)"""


class UsageError(Exception):
    pass


def _r(x, n=1):
    return round(float(x or 0), n)


# ---------- VM / Agent ----------

def validate_vm(a):
    errs = []
    if a.tb <= 0:
        errs.append("--tb must be > 0")
    if a.immut < VAULT_MIN_IMMUT:
        errs.append(f"--immut must be >= {VAULT_MIN_IMMUT} days (Vault minimum)")
    if a.days < 30:
        errs.append("--days must be >= 30 for Vault")
    if a.days < a.immut:
        errs.append(f"--days ({a.days}) must be >= --immut ({a.immut})")
    if a.archive:
        if a.platform != "azure":
            errs.append("Vault Archive needs an Azure-edition Vault performance tier")
        if a.archive_days < ARCHIVE_MIN_MOVE:
            errs.append(f"--archive-days must be >= {ARCHIVE_MIN_MOVE} for Vault Archive")
        if a.archive_immut < ARCHIVE_MIN_IMMUT:
            errs.append(f"--archive-immut must be >= {ARCHIVE_MIN_IMMUT} days (Vault Archive minimum)")
        if not (a.weeks >= 26 or a.months >= 6 or a.years >= 1):
            errs.append("Vault Archive needs --weeks>=26 or --months>=6 or --years>=1")
    if errs:
        raise UsageError("; ".join(errs))


def build_vm(a):
    gfs = a.weeks > 0 or a.months > 0 or a.years > 0
    return {
        "sourceTB": a.tb, "ChangeRate": a.change, "Reduction": a.reduction,
        "backupWindowHours": a.window,
        "GrowthRatePercent": a.growth, "GrowthRateScopeYears": a.forecast_years,
        "blockGenerationDays": BLOCK_GEN[a.platform],
        "retention": {"days": a.days, "isGfsDefined": gfs,
                      "gfs": {"isDefined": gfs, "weeks": a.weeks, "months": a.months, "years": a.years}},
        "useVDV": True, "days": a.days,
        "Weeklies": a.weeks, "Monthlies": a.months, "Yearlies": a.years,
        "Blockcloning": True, "ObjectStorage": True,
        "moveCapacityTierEnabled": False, "capacityTierDays": 35, "copyCapacityTierEnabled": False,
        "immutablePerf": True, "immutablePerfDays": a.immut,
        "immutableCap": True, "immutableCapDays": a.archive_immut if a.archive else a.immut,
        "archiveTierEnabled": a.archive, "archiveTierStandalone": a.standalone,
        "archiveTierDays": a.archive_days,
        "isCapTierVDCV": True, "enableEntropyScanning": False, "preferPhysicalProxySizing": False,
        "largeBlock": False, "hyperVisor": 0, "calculatorMode": 0, "productVersion": 0,
        "isCopy": False,
    }


def _vol_tb(data, purpose):
    vols = (((data.get("repoCompute") or {}).get("compute") or {}).get("volumes")) or []
    return sum(v.get("diskGB", 0) for v in vols if v.get("diskPurpose") == purpose) / 1024


def summarise_vm(data):
    t = data.get("transactions") or {}
    pt = t.get("performanceTierTransactions") or {}
    at = t.get("archiveTierTransactions") or {}
    out = {
        "vault_tb": _r(data.get("totalStorageTB")),
        "archive_tb": _r(_vol_tb(data, DISK_ARCHIVE)),
        "immut_overhead_tb": _r((data.get("performanceTierImmutabilityTaxGB") or 0) / 1024),
        "puts_k_mo_perf": [round(pt.get("firstMonthTransactions") or 0), round(pt.get("finalMonthTransactions") or 0)],
        "puts_k_mo_arch": [_r(at.get("firstMonthTransactions"), 2), _r(at.get("finalMonthTransactions"), 2)],
    }
    cap = _vol_tb(data, DISK_CAPACITY)
    if cap:
        out["capacity_tb"] = _r(cap)
    return out


def compact_points(points):
    """Group restore points per tier into runs of equal size: 'D1-D34x0.16 W1x0.16 ...'."""
    tiers = {}
    for p in sorted(points or [], key=lambda p: p.get("day", 0)):
        tiers.setdefault(p.get("pointType", "?").replace("Tier", ""), []).append(p)
    lines = []
    for tier, pts in tiers.items():
        runs = []  # [first_flag, last_flag, size, count, immutable]
        for p in pts:
            size = _r(p.get("backupCapacity"), 2)
            flag = (p.get("flags") or "?").replace(" ", "/")
            daily = flag.startswith("D") and "/" not in flag
            lock = bool(p.get("isImmutable"))
            if runs and daily and runs[-1][5] and runs[-1][2] == size and runs[-1][4] == lock:
                runs[-1][1] = flag
                runs[-1][3] += 1
            else:
                runs.append([flag, flag, size, 1, lock, daily])
        parts = []
        for first, last, size, n, lock, _ in runs:
            label = first if n == 1 else f"{first}-{last}"
            parts.append(f"{label}x{size}{'*' if lock else ''}")
        total = _r(sum(p.get("backupCapacity", 0) for p in pts), 2)
        lines.append(f"{tier}({len(pts)}pts,{total}TB): " + " ".join(parts))
    lines.append("(D1-D6x0.16 = six dailies of 0.16 TB each; W5/M1 = one point with both flags; * = immutable)")
    return lines


# ---------- NAS / Object ----------

def validate_nas(a):
    errs = []
    if a.tb <= 0:
        errs.append("--tb must be > 0")
    if a.immut < VAULT_MIN_IMMUT:
        errs.append(f"--immut must be >= {VAULT_MIN_IMMUT} days (Vault minimum)")
    if a.days < a.immut:
        errs.append(f"--days ({a.days}) must be >= --immut ({a.immut})")
    if a.points:
        errs.append("--points is only supported for vm")
    if errs:
        raise UsageError("; ".join(errs))


def build_nas(a):
    items = a.items_m if a.items_m is not None else max(1, int(a.tb))
    return {
        "calculatorMode": 1,
        "blockGenerationDays": BLOCK_GEN[a.platform],
        "useNativeCft": False,
        "sourceData": {
            "sourceType": 1 if a.type == "object" else 0,
            "sourceDataTB": a.tb, "itemsCountM": items, "sourcesCount": a.sources,
            "dataReductionPct": a.reduction, "dailyChangeRatePct": a.change,
            "yoYGrowthPct": a.growth, "projectionYears": a.forecast_years,
        },
        "primaryCopy": {
            "repo": {"repoMedia": 1, "immutability": True, "immutabilityDays": a.immut},
            "retentionDays": a.days, "retentionWeeks": a.weeks,
            "retentionMonths": a.months, "retentionYears": a.years,
            "incBackupWindowHours": a.window,
        },
        "archiveCopy": {"copyToArchive": False},
    }


def summarise_nas(data):
    pr = data.get("primaryRepo") or {}
    oc = pr.get("objectCapacityTB") or {}
    ar = pr.get("arraySizing") or {}
    puts = pr.get("objPuts") or {}
    return {
        "vault_tb": _r(oc.get("objCapacityFinalTB")),
        "vault_tb_m1": _r(oc.get("objCapacityMonth1TB")),
        "gfs_tb": _r(ar.get("capacityGfsTB")),
        "puts_mo": [puts.get("objPutsMonth1", 0), puts.get("objPutsFinal", 0)],
    }


# ---------- HTTP / output ----------

def post(path, payload, base=None):
    req = urllib.request.Request(
        (base or BASE_URL).rstrip("/") + path,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", "User-Agent": "vcalc/0.1"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            body = json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"HTTP {e.code}: {_flatten_err(e.read())}")
    except (urllib.error.URLError, TimeoutError) as e:
        raise RuntimeError(f"network: {e}")
    if not body.get("success", True):
        raise RuntimeError("API: " + "; ".join(map(str, body.get("messages") or ["unknown error"])))
    return body


def _flatten_err(raw):
    try:
        b = json.loads(raw)
    except Exception:
        return raw[:300].decode(errors="replace") if isinstance(raw, bytes) else str(raw)[:300]
    if isinstance(b, dict) and isinstance(b.get("errors"), dict):
        return "; ".join(f"{k}: {' '.join(v)}" for k, v in b["errors"].items())
    if isinstance(b, dict) and b.get("messages"):
        return "; ".join(map(str, b["messages"]))
    return json.dumps(b)[:300]


def fmt_text(summary):
    parts = []
    for k, v in summary.items():
        parts.append(f"{k}={'/'.join(map(str, v)) if isinstance(v, list) else v}")
    return " ".join(parts)


def _add_common(p):
    p.add_argument("--tb", type=float, required=True, help="source data size (TiB unless --source-unit tb)")
    p.add_argument("--source-unit", choices=["tib", "tb"], default="tib",
                   help="unit of --tb; tb (decimal) is converted to TiB before sizing")
    p.add_argument("--days", type=int, default=30)
    p.add_argument("--weeks", type=int, default=0)
    p.add_argument("--months", type=int, default=0)
    p.add_argument("--years", type=int, default=0)
    p.add_argument("--immut", type=int, default=30, help="immutability days")
    p.add_argument("--platform", choices=list(BLOCK_GEN), default="azure")
    p.add_argument("--growth", type=float, default=0, help="annual growth %%")
    p.add_argument("--forecast-years", type=int, default=0)
    p.add_argument("--window", type=float, default=8, help="backup window hours")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--points", action="store_true")
    p.add_argument("--raw", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--base-url")


def parser():
    ap = argparse.ArgumentParser(prog="vcalc.py", description="Veeam Vault sizing (token-efficient).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    vm = sub.add_parser("vm", help="VM/Agent -> Vault (+ Vault Archive)")
    _add_common(vm)
    vm.add_argument("--change", type=float, default=1, help="daily change %%")
    vm.add_argument("--reduction", type=float, default=50, help="compress by %%")
    vm.add_argument("--archive", action="store_true", help="enable Vault Archive tier")
    vm.add_argument("--archive-days", type=int, default=90, help="move to archive after N days (>=90)")
    vm.add_argument("--archive-immut", type=int, default=180, help="Vault Archive immutability days (>=180)")
    vm.add_argument("--standalone", action="store_true", help="standalone (full) archives")
    nas = sub.add_parser("nas", help="NAS/Object -> Vault")
    _add_common(nas)
    nas.add_argument("--type", choices=["nas", "object"], default="nas")
    nas.add_argument("--items-m", type=int, help="items in millions (default int(tb), like the UI)")
    nas.add_argument("--sources", type=int, default=1)
    nas.add_argument("--change", type=float, default=0.5, help="daily change %%")
    nas.add_argument("--reduction", type=float, default=10, help="compress by %%")
    sub.add_parser("schema", help="print compact flag/rule reference")
    return ap


def main(argv=None):
    a = parser().parse_args(argv)
    if getattr(a, "source_unit", "tib") == "tb":
        a.tb = round(a.tb / TB_PER_TIB, 4)
    if a.cmd == "schema":
        print(SCHEMA)
        return 0
    validate, build, path, summarise = {
        "vm": (validate_vm, build_vm, "/VmAgent", summarise_vm),
        "nas": (validate_nas, build_nas, "/Unstructured", summarise_nas),
    }[a.cmd]
    try:
        validate(a)
    except UsageError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    payload = build(a)
    if a.dry_run:
        print(json.dumps(payload, separators=(",", ":")))
        return 0
    try:
        body = post(path, payload, a.base_url)
    except RuntimeError as e:
        print(f"error: {e}", file=sys.stderr)
        return 3
    if a.raw:
        print(json.dumps(body, separators=(",", ":")))
        return 0
    data = body.get("data") or {}
    s = summarise(data)
    if a.format == "json":
        if a.points:
            s["points"] = compact_points(data.get("restorePoints"))[:-1]
        print(json.dumps(s, separators=(",", ":")))
    else:
        print(fmt_text(s))
        if a.points:
            print("\n".join(compact_points(data.get("restorePoints"))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
