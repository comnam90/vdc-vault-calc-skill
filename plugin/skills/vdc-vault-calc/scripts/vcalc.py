#!/usr/bin/env python3
"""vcalc - token-efficient CLI for Veeam calculator Vault sizing (VM/Agent, NAS/Object, VB for Azure/AWS).

Calls https://calculator.veeam.com/vse/api (no auth). Python 3 stdlib only.
Exit codes: 0 ok, 2 usage/validation, 3 API/network error.
"""
import argparse
from dataclasses import dataclass
import json
import os
import sys
import urllib.error
import urllib.request

VERSION = "0.5.1"  # keep in step with plugin/.claude-plugin/plugin.json
BASE_URL = os.environ.get("VCALC_BASE_URL", "https://calculator.veeam.com/vse/api")
BLOCK_GEN = {"azure": 10, "aws": 30}
DISK_ARCHIVE, DISK_CAPACITY = 4, 13
TB_PER_TIB = 1.099511627776  # 2**40 / 10**12
# Minimums VBR enforces for Vault (higher values are allowed)
VAULT_MIN_DAYS = 30      # Vault retention, days
VAULT_MIN_IMMUT = 30     # Vault Foundation/Advanced immutability, days
ARCHIVE_MIN_IMMUT = 180  # Vault Archive immutability, days
ARCHIVE_MIN_MOVE = 90    # SOBR archive tier move (offload) period, days
# Vault Archive needs a GFS period that keeps a point 180 days: any one of these
ARCHIVE_GFS_MIN_WEEKS, ARCHIVE_GFS_MIN_MONTHS, ARCHIVE_GFS_MIN_YEARS = 26, 6, 1
# Hardened repository immutability range (VBR: "a value between 7 and 9999 days";
# 7 is the PowerShell default). The local target has no Vault minimums.
HARDENED_MIN_IMMUT = 7
HARDENED_MAX_IMMUT = 9999
# Sent on a hardened repository request, where block generation has no effect
# (it applies to object storage only); 10 is the web UI's value.
HARDENED_BLOCK_GEN = 10
# A Vault capacity tier behind a hardened repository (a SOBR). Vault immutability
# is 30-999 days (Help Center: Veeam Data Cloud Vault Considerations and
# Limitations). The default move (operational restore) window is the calculator's
# own floor: it keeps at least 14 local points, so windows up to 14 size the same
# (observed live, 2026-12-02).
CAPACITY_MIN_IMMUT = VAULT_MIN_IMMUT
CAPACITY_MAX_IMMUT = 999
DEFAULT_MOVE_DAYS = 14
# /VmAgent and /PublicCloud read daily change 0 as 1%, and below this they scale
# the whole result down (vm and cloud only; /Unstructured doesn't)
MIN_CHANGE = 0.1         # daily change, %
# --forecast-years is the sizing period (docs/adr/0001): one row per year. The limit
# is the CLI's own scope (issue #54: a sizing period of 1-10 years), not a VBR rule.
# Each year caps GFS at the points kept by then (per year: 52 weeklies, 12 monthlies,
# 1 yearly).
MAX_FORECAST_YEARS = 10
WEEKS_PER_YEAR, MONTHS_PER_YEAR = 52, 12

SCHEMA = """vcalc.py vm   --tb N [--repo vault|hardened] [--change 1] [--reduction 50] [--days 30] [--weeks 0]
              [--months 0] [--years 0] [--immut 30 (hardened: 7)] [--platform azure|aws]
              [--archive [--archive-days 90] [--archive-immut 180] [--standalone]]
              [--growth 0 --forecast-years 0 [--migrated-years 0]] [--window 8] [--copy "k=v,..."]...
              [--capacity copy|move|both [--move-days 14] [--capacity-immut 30]] (--repo hardened only)
vcalc.py nas  --tb N [--type nas|object] [--items-m =int(tb)] [--sources 1] [--change 0.5] [--reduction 10]
              [--days 30] [--weeks 0] [--months 0] [--years 0] [--immut 30] [--platform azure|aws]
              [--growth 0 --forecast-years 0 [--migrated-years 0]] [--window 8] [--copy "k=v,..."]...
vcalc.py cloud --platform azure|aws --tb N [--change 1] [--reduction 50] [--days 30] [--weeks 0]
              [--months 0] [--years 0] [--growth 0 --forecast-years 0 [--migrated-years 0]]
              [--copy "k=v,..."]...
              (VB for Azure / VB for AWS VM backups straight to Vault; --platform required)
common: --format text|json  --points (vm, cloud; restore point list)  --raw  --dry-run
units: all *_tb outputs are TiB (Vault bills in TiB; the API is binary but labels it "TB").
  --tb is TiB by default (VBR reports binary). Add --source-unit tb for decimal TB
  (NAS arrays, vendor or cloud figures); the CLI converts to TiB (/1.0995). change/reduction/growth are %.
rules (every target): tb>0; weeks, months, years, reduction>=0; growth>-100; window>0 (vm, nas);
  nas also change>=0, items-m>=1, sources>=1.
rules (VBR minimums; higher is allowed): immut>=30 (vm+nas); days>=30 and >=immut, except
  nas: days>=1 (no Vault retention minimum), and immut may exceed days (unstructured
  immutability starts when retention marks old versions for deletion, so the lock adds to retention).
  change>=0.1 (vm+cloud: the calculator reads 0 as 1% and scales the result down below 0.1%).
  --archive (Vault Archive): archive-days>=90, archive-immut>=180,
  AND (weeks>=26 OR months>=6 OR years>=1), AND --platform azure (Vault Archive
  needs an Azure-edition Vault performance tier, or capacity tier in a SOBR).
  --platform sets block generation: azure=10d, aws=30d.
rules (vm --repo hardened: a local hardened repository on its own, no Vault): immut 7-9999
  (default 7); days>=immut (the calculator adds nothing for the lock); no Vault 30-day minimums;
  change>=0.1. --platform, --archive, --archive-days, --archive-immut and --standalone
  exit 2 (even at their default values; Vault Archive needs --capacity). --copy adds Vault copies as for vm (copies are always Vault).
rules (vm --repo hardened --capacity: a SOBR, hardened repository performance tier + Vault capacity
  tier): the hardened rules above, plus days>=30 and days>=capacity-immut; --capacity-immut 30-999
  (default 30; the Vault capacity tier's lock, separate from --immut). --move-days >=0 (default 14),
  only with move|both. A window shorter than --immut sends two requests (one target, one line):
  local_tb/workspace_tb from window max(move-days, immut), the rest from the real window, plus a
  stderr "warning: <target>: ..." line (exit 0; pass it on). --platform sets the capacity
  tier's block generation (azure=10d default, aws=30d). --archive adds Vault Archive behind the
  capacity tier, with the --archive rules above (azure only); --standalone works. --archive-immut is
  checked but never sent: the capacity tier's immutability is always --capacity-immut.
  --capacity, --move-days and --capacity-immut exit 2 without --repo hardened --capacity.
rules (nas): no archive tier in Vault NAS; GFS weeks/months/years add to Vault storage.
rules (cloud): immutability is the appliance's (retention plus block generation, no separate
  setting; --immut exits 2), days>=30, change>=0.1.
  No --archive: use a VBR copy job.
  Block generation is the appliance's, applied by the calculator: azure=10d, aws=25d.
--forecast-years N (vm, nas, cloud): the sizing period, 0-10. 0 (default): full retention on today's
  source (--growth unused). N>=1: one request and one line per year y=1..N, the source grown y years
  at --growth, GFS capped at the points kept by year y: weeks=min(W,52(y+H)) months=min(M,12(y+H))
  years=min(Y,y+H), H = --migrated-years; days, immutability and archive unchanged. Not the web UI's
  projection years: a year-y line equals the UI at projection y with GFS set to its gfs= values.
  A SOBR (--capacity) is sized per year like any target: a split sends both its requests each year, and warns once.
  output: year=<y> gfs=<w>w/<m>m/<y>y <usual keys>, one line per year; json [{"year":1,"gfs":...,...},...];
  --dry-run/--raw lines: year=<y> <json> (year=<y> tier=<t> <json> on a split SOBR).
  --points: the final year's restore points only, after its line (json: "points" on the final row only);
  cloud --points sends its /VmAgent request every year, and any year's line can carry points_drift_tb.
  With --copy: each copy caps its own spec's GFS the same way. Per year, in declaration order, one
  target=<name> year=<y> gfs=<w>w/<m>m/<y>y [platform=<p>] <usual keys> line per target, then
  total year=<y> vault_tb (+archive_tb); json [{"year":1,"targets":[{"target":...,"gfs":...,...}],
  "total":{...}},...]; --dry-run/--raw lines: target=<name> year=<y> path=<endpoint> <json>.
  --points: the final year only, each target's tier lines after its line, then its total, then the legend.
--migrated-years H (vm, nas, cloud; needs --forecast-years 1-10, else exit 2; integer >=0, default 0):
  years of existing backups brought into Vault at the start of the sizing period; they count as
  already kept in every cap (growth still runs y=1..N). H >= the GFS retention years (with W<=52H,
  M<=12H) sizes full retention every year, the web UI's behaviour: use it to reproduce a UI figure.
output vm:  vault_tb (Storage required), archive_tb (Vault Archive), immut_overhead_tb,
            puts_k_mo perf/arch (first month / steady state, thousands of PUTs)
output vm --repo hardened: repo=hardened local_tb (local storage, not Vault) workspace_tb
            (working space, already in local_tb); no PUT, overhead or platform keys.
            --points adds workspace=<x>TB to the performance line.
            With --copy: target=primary repo=hardened local_tb=... workspace_tb=... (no platform=).
output vm --repo hardened --capacity: repo=hardened capacity=<policy> platform=<p> local_tb
            workspace_tb vault_tb (Vault capacity tier, overhead included) immut_overhead_tb
            (increment x (capacity-immut + block gen), pre-13.2); no capacity tier PUTs.
            --archive adds archive_tb puts_k_mo_arch (as for vm).
            --points: performance (+workspace), capacity, then archive line. With --copy:
            target=primary repo=hardened capacity=... platform=... ...; total adds its vault_tb
            (and archive_tb).
output nas: vault_tb (final), vault_tb_m1 (month 1), gfs_tb, puts_mo (month1/final)
output cloud: vault_tb (VB for Azure/AWS calculator object tier, incl. immutability), platform
  --points: a second /VmAgent request (same policy, block gen 10/25) supplies the points;
  adds points_drift_tb=<VM total - vault_tb> only when they differ by > 0.05 TiB.
--copy (vm, nas, cloud; repeatable): one backup copy job target each, named copy1, copy2, ...;
  each is its own run (vm, nas: the source's engine; cloud: vm), checked with that engine's rules.
  A cloud copy is a VBR job, so it uses VBR block gen (azure=10d, aws=30d, not 25), the vm rules
  and immut default 30. Keys: days weeks months years immut platform reduction; vm and cloud
  also archive archive-days archive-immut standalone
  (archive/standalone take no value; nas has no Vault Archive, so archive keys exit 2).
  Inherited from the source: tb (after --source-unit), change, growth, forecast-years,
  migrated-years (nas also
  type, items-m, sources), and reduction unless set. Omitted keys use CLI defaults, NOT the
  primary's (days 30, no GFS, immut 30, platform azure, archive off, 90/180). Source-data or
  unknown keys: exit 2.
  output: target=<name> platform=<p> <usual keys> per target (platform not repeated: a cloud
  primary line is target=primary platform=<p> vault_tb=...; a hardened primary has no platform=,
  a SOBR primary carries platform= after capacity=),
  then total vault_tb (+archive_tb), which sums Vault targets only (never local_tb);
  json {"targets":[...],"total":{...}}; --dry-run/--raw lines: target=<name> path=<endpoint> <json>
  (cloud --points: the primary's /VmAgent points request gets its own line; copies add none).
--dry-run/--raw on a split SOBR: one line per request, tier=capacity (real window) then
  tier=performance (local window), after target=<name> with --copy and year=<y> with
  --forecast-years, before path=."""


class UsageError(Exception):
    pass


def _r(x, n=1):
    return round(float(x or 0), n)


def _r2(x):
    return _r(x, 2)


def _keep(x):
    return x


def round_figures(figures, rules):
    """Round unrounded figures for output. rules maps key -> rounding function (default 1 dp)."""
    out = {}
    for k, v in figures.items():
        fn = rules.get(k, _r)
        out[k] = [fn(x) for x in v] if isinstance(v, list) else fn(v)
    return out


def cli_flag(key):
    """Rule errors name a setting by its CLI flag; copy targets use the spec key."""
    return f"--{key}"


def raise_problems(errs):
    if errs:
        raise UsageError("; ".join(errs))


def platform_block_gen(a):
    """Block generation days for a VBR backup on --platform (Azure 10, AWS 30)."""
    return BLOCK_GEN[a.platform]


# ---------- VM / Agent ----------

def source_problems(a):
    """The source-data checks shared by vm, a hardened repository and cloud."""
    return source_floor_problems(a) + change_problems(a)


def source_floor_problems(a):
    """Floors on source data every workload shares: a size, growth that leaves some
    data, and a backup window of some length (cloud has no --window)."""
    errs = ["--tb must be > 0"] if a.tb <= 0 else []
    if a.growth <= -100:
        errs.append("--growth must be > -100 (% per year; -100 would leave no data)")
    if "window" in vars(a) and a.window <= 0:
        errs.append("--window must be > 0 (backup window hours)")
    return errs


def policy_floor_problems(a, key=cli_flag):
    """GFS point counts and compression can't be negative. Every target checks them
    (a copy too), naming settings with key()."""
    return [f"{key(k)} must be >= 0" for k in ("weeks", "months", "years", "reduction")
            if getattr(a, k) < 0]


def change_problems(a):
    """The calculator's daily change floor, shared by vm and cloud."""
    if a.change < MIN_CHANGE:
        return [f"--change must be >= {MIN_CHANGE}: the calculator reads 0 as 1% and "
                f"scales the whole result down below {MIN_CHANGE}%"]
    return []


def problems_vm(a, key=cli_flag):
    """VBR's Vault rules for a VM/Agent target, naming settings with key()."""
    errs = source_problems(a) + policy_floor_problems(a, key)
    if a.immut < VAULT_MIN_IMMUT:
        errs.append(f"{key('immut')} must be >= {VAULT_MIN_IMMUT} days (Vault minimum)")
    if a.days < VAULT_MIN_DAYS:
        errs.append(f"{key('days')} must be >= {VAULT_MIN_DAYS} for Vault")
    if a.days < a.immut:
        errs.append(f"{key('days')} ({a.days}) must be >= {key('immut')} ({a.immut})")
    return errs + archive_problems(a, "performance", key)


def archive_problems(a, tier, key=cli_flag):
    """VBR's Vault Archive rules, when --archive is on. tier names the Vault tier
    in front of the archive (performance, or a SOBR's capacity tier)."""
    if not a.archive:
        return []
    errs = []
    if a.platform != "azure":
        errs.append(f"Vault Archive needs an Azure-edition Vault {tier} tier ({key('platform')} azure)")
    if a.archive_days < ARCHIVE_MIN_MOVE:
        errs.append(f"{key('archive-days')} must be >= {ARCHIVE_MIN_MOVE} for Vault Archive")
    if a.archive_immut < ARCHIVE_MIN_IMMUT:
        errs.append(f"{key('archive-immut')} must be >= {ARCHIVE_MIN_IMMUT} days (Vault Archive minimum)")
    if not (a.weeks >= ARCHIVE_GFS_MIN_WEEKS or a.months >= ARCHIVE_GFS_MIN_MONTHS
            or a.years >= ARCHIVE_GFS_MIN_YEARS):
        errs.append(f"Vault Archive needs {key('weeks')}>={ARCHIVE_GFS_MIN_WEEKS} or "
                    f"{key('months')}>={ARCHIVE_GFS_MIN_MONTHS} or {key('years')}>={ARCHIVE_GFS_MIN_YEARS}")
    return errs


def validate_vm(a):
    raise_problems(problems_vm(a) + capacity_flag_problems(a))


def forecast_problems(a):
    """Sizing period rules (--forecast-years, --migrated-years). sized_targets reports them as the primary's problems."""
    if not 0 <= a.forecast_years <= MAX_FORECAST_YEARS:
        return [f"--forecast-years must be 0-{MAX_FORECAST_YEARS} (0: full retention on today's source)"]
    if "migrated_years" not in typed_flags(a):
        return []
    if a.migrated_years < 0:
        return ["--migrated-years must be >= 0"]
    if not a.forecast_years:
        return [f"--migrated-years needs --forecast-years 1-{MAX_FORECAST_YEARS} (migrated history only "
                "counts in a sizing period)"]
    return []


class RecordTyped(argparse.Action):
    """Store a flag's value and record in args.typed that it was typed, since a
    default can't otherwise be told apart from the same value typed."""
    def __call__(self, parser, ns, values, option_string=None):
        setattr(ns, self.dest, values)
        ns.typed = getattr(ns, "typed", frozenset()) | {self.dest}


def typed_flags(a):
    """Every flag typed on the command line: the RecordTyped ones, plus switches that are on."""
    return set(getattr(a, "typed", ())) | {k for k in ("archive", "standalone") if getattr(a, k, False)}


def resolve_vm(cli):
    """vm settings for --repo; the CLI args stay as given. A hardened repository's
    --immut defaults to its own minimum, not Vault's."""
    a = argparse.Namespace(**vars(cli))
    if a.repo == "hardened" and "immut" not in typed_flags(a):
        a.immut = HARDENED_MIN_IMMUT
    return a


def build_vm(a, block_gen=None):
    """VM/Agent payload. block_gen is set by the target; None means the --platform default."""
    if block_gen is None:
        block_gen = platform_block_gen(a)
    gfs = a.weeks > 0 or a.months > 0 or a.years > 0
    return {
        "sourceTB": a.tb, "ChangeRate": a.change, "Reduction": a.reduction,
        "backupWindowHours": a.window,
        "GrowthRatePercent": a.growth, "GrowthRateScopeYears": a.forecast_years,
        "blockGenerationDays": block_gen,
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


ARCHIVE_ROUNDING = {"puts_k_mo_arch": _r2}
VM_ROUNDING = {"puts_k_mo_perf": round, **ARCHIVE_ROUNDING}


def _puts(data, tier):
    t = ((data.get("transactions") or {}).get(f"{tier}TierTransactions")) or {}
    return [t.get("firstMonthTransactions") or 0, t.get("finalMonthTransactions") or 0]


def figures_archive(data):
    """Unrounded Vault Archive figures: its disk entries and its PUTs."""
    return {"archive_tb": _vol_tb(data, DISK_ARCHIVE), "puts_k_mo_arch": _puts(data, "archive")}


def figures_vm(data, a):
    """Unrounded VM/Agent figures from an API response's data."""
    arch = figures_archive(data)
    out = {
        "vault_tb": float(data.get("totalStorageTB") or 0),
        "archive_tb": arch["archive_tb"],
        "immut_overhead_tb": (data.get("performanceTierImmutabilityTaxGB") or 0) / 1024,
        "puts_k_mo_perf": _puts(data, "performance"),
        "puts_k_mo_arch": arch["puts_k_mo_arch"],
    }
    cap = _vol_tb(data, DISK_CAPACITY)
    if cap:
        out["capacity_tb"] = cap
    return out


TIER_ORDER = ("performance", "capacity", "archive")  # --points line order


def point_tier(p):
    """The tier a restore point is on, as TIER_ORDER names it (the API's pointType
    is e.g. "capacityTier"); "?" when the point has none."""
    return (p.get("pointType") or "?").replace("Tier", "")


def compact_points(points):
    """Group restore points per tier into runs of equal size: 'D1-D34x0.16 W1x0.16 ...'."""
    tiers = {}
    for p in sorted(points or [], key=lambda p: p.get("day", 0)):
        tiers.setdefault(point_tier(p), []).append(p)
    lines = []
    for tier in sorted(tiers, key=lambda t: TIER_ORDER.index(t) if t in TIER_ORDER else len(TIER_ORDER)):
        pts = tiers[tier]
        runs = []  # [first_flag, last_flag, size, count, immutable]
        for p in pts:
            size = _r(p.get("backupCapacity"), 2)
            flags = p.get("flags")
            if flags == "":
                # The calculator returns some capacity tier points with no flags
                # (a copy of a weekly, in copy mode); print them as a mutable daily.
                flag, lock = f"D{p.get('day', '?')}", False
            else:
                flag, lock = (flags or "?").replace(" ", "/"), bool(p.get("isImmutable"))
            daily = flag.startswith("D") and "/" not in flag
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


# ---------- hardened repository (a local block repository, no Vault) ----------

def hardened_tier_problems(a):
    """VBR's rules for a hardened repository, on its own or as a SOBR performance tier."""
    errs = source_problems(a) + policy_floor_problems(a)
    if not HARDENED_MIN_IMMUT <= a.immut <= HARDENED_MAX_IMMUT:
        errs.append(f"--immut must be {HARDENED_MIN_IMMUT}-{HARDENED_MAX_IMMUT} days on a hardened repository")
    if a.days < a.immut:
        # The calculator adds nothing for a hardened lock, but VBR keeps locked
        # files past retention, so the figure would be silently too low.
        errs.append(f"--days ({a.days}) must be >= --immut ({a.immut}): VBR keeps locked backups "
                    "past retention, which the calculator doesn't size")
    return errs


def typed_among(a, dests):
    """The flags among dests (argparse names) typed on the command line, as --flag names."""
    typed = typed_flags(a)
    return [f"--{k.replace('_', '-')}" for k in dests if k in typed]


def archive_flags_typed(a):
    return typed_among(a, ("archive", "archive_days", "archive_immut", "standalone"))


def capacity_flag_problems(a):
    """--capacity and its options anywhere but a SOBR (vm --repo hardened --capacity)."""
    errs = []
    if a.capacity and a.repo != "hardened":
        errs.append("--capacity needs --repo hardened (a SOBR with a hardened repository performance tier)")
    if not a.capacity:
        errs += [f"{flag} needs --capacity" for flag in typed_among(a, ("move_days", "capacity_immut"))]
    return errs


def problems_hardened(a):
    """VBR's rules for a local hardened repository primary on its own."""
    errs = hardened_tier_problems(a)
    if "platform" in typed_flags(a):
        errs.append("--platform has no effect on a hardened repository "
                    "(block generation applies to object storage only)")
    archive = archive_flags_typed(a)
    if archive:
        errs.append(f"{', '.join(archive)}: Vault Archive needs a Vault tier in front of it, "
                    "and a hardened repository on its own has none (add --capacity)")
    return errs + capacity_flag_problems(a)


def validate_hardened(a):
    raise_problems(problems_hardened(a))


def build_hardened(a, block_gen):
    """VM/Agent payload for a hardened repository: object storage and the Vault
    flags off, XFS block cloning and immutability on at --immut."""
    p = build_vm(a, block_gen)
    p.update({"useVDV": False, "ObjectStorage": False, "isCapTierVDCV": False,
              "Blockcloning": True, "immutablePerf": True, "immutablePerfDays": a.immut})
    return p


HARDENED_ROUNDING = {"repo": _keep}


def figures_hardened(data, a):
    """Unrounded hardened repository figures. The local figure is the calculator's
    total storage (the block-repository disk entry), working space included."""
    return {"repo": "hardened", "local_tb": float(data.get("totalStorageTB") or 0),
            "workspace_tb": (data.get("workspaceGB") or 0) / 1024}


# ---------- SOBR: hardened repository performance tier + Vault capacity tier ----------

def problems_sobr(a):
    """VBR's rules for a SOBR: the hardened repository's, then the Vault capacity tier's."""
    errs = hardened_tier_problems(a)
    if not CAPACITY_MIN_IMMUT <= a.capacity_immut <= CAPACITY_MAX_IMMUT:
        errs.append(f"--capacity-immut must be {CAPACITY_MIN_IMMUT}-{CAPACITY_MAX_IMMUT} days "
                    "(Vault capacity tier)")
    if a.days < VAULT_MIN_DAYS:
        errs.append(f"--days must be >= {VAULT_MIN_DAYS} for Vault")
    if a.days < a.capacity_immut:
        errs.append(f"--days ({a.days}) must be >= --capacity-immut ({a.capacity_immut})")
    if a.capacity == "copy":
        if "move_days" in typed_flags(a):
            errs.append("--move-days needs --capacity move or both (a copy policy has no window)")
    elif a.move_days < 0:
        errs.append("--move-days must be >= 0")
    # Vault Archive is reached through the Vault capacity tier. Its immutability
    # is checked but never sent: the request's one capacity immutability field
    # is the capacity tier's (see build_sobr).
    return errs + archive_problems(a, "capacity")


def validate_sobr(a):
    raise_problems(problems_sobr(a))


def build_sobr(a, block_gen):
    """VM/Agent payload for a SOBR: the hardened repository request plus a Vault
    capacity tier with its policy, move window and its own immutability, and
    Vault Archive as build_vm sends it. immutableCapDays is always the capacity
    tier's: sending the archive's (as build_vm does) inflates the capacity tier."""
    p = build_hardened(a, block_gen)
    p.update({"isCapTierVDCV": True,
              "copyCapacityTierEnabled": a.capacity in ("copy", "both"),
              "moveCapacityTierEnabled": a.capacity in ("move", "both"),
              "immutableCap": True, "immutableCapDays": a.capacity_immut})
    if a.capacity != "copy":  # a copy policy has no window: keep the request's own
        p["capacityTierDays"] = a.move_days
    return p


SOBR_ROUNDING = {"repo": _keep, "capacity": _keep, "platform": _keep, **ARCHIVE_ROUNDING}


def figures_sobr(data, a):
    """Unrounded SOBR figures. totalStorageTB is the local tier only; the Vault
    capacity tier is its own disk entry, immutability overhead included. With
    --archive, Vault Archive is reported as for vm; capacity tier PUTs never are."""
    out = {"repo": "hardened", "capacity": a.capacity, "platform": a.platform,
           **figures_hardened(data, a),
           "vault_tb": _vol_tb(data, DISK_CAPACITY),
           "immut_overhead_tb": (data.get("capacityTierImmutabilityTaxGB") or 0) / 1024}
    if a.archive:
        out.update(figures_archive(data))
    return out


def sobr_split(t):
    """A move window shorter than the hardened lock: VBR keeps locked backups on
    the hardened repository until the lock expires, which one request can't size.
    The target's own request keeps the real window and sizes the Vault capacity
    tier and archive; a second request with window max(move-days, immut) and no
    archive sizes the local tier. One target, one line, and a warning."""
    a = t.args
    if a.capacity == "copy" or not 0 <= a.move_days < a.immut:
        return t
    local = argparse.Namespace(**vars(a))
    local.move_days, local.archive, local.standalone = a.immut, False, False
    t.tier, t.point_tiers = "capacity", ("capacity", "archive")
    add_request(t, engine_target(t.name, "sobr", local, block_gen=t.block_gen), sobr_local_figures,
                tier="performance", point_tiers=("performance",))
    t.warning = (f"--immut ({a.immut}) > --move-days ({a.move_days}): locked backups stay on the "
                 f"hardened repository until their lock expires; local_tb sized with "
                 f"{indefinite_article(a.immut)} {a.immut}-day window")
    return t


def indefinite_article(n):
    """'an' before a number read with a vowel sound (8, 11, 18, 80-89, 800-899, ...)."""
    digits = str(n)
    an = digits.startswith("8") or (len(digits) % 3 == 2 and digits[:2] in ("11", "18"))
    return "an" if an else "a"


def sobr_local_figures(t, local):
    """Take the local tier's figures from the split's local request."""
    t.figures.update({k: local.figures[k] for k in ("local_tb", "workspace_tb")})


# ---------- NAS / Object ----------

def problems_nas(a, key=cli_flag):
    """VBR's Vault rules for a NAS/Object target, naming settings with key()."""
    errs = source_floor_problems(a) + policy_floor_problems(a, key)
    if a.change < 0:
        errs.append("--change must be >= 0")
    if a.items_m is not None and a.items_m < 1:
        errs.append("--items-m must be >= 1 (millions of items)")
    if a.sources < 1:
        errs.append("--sources must be >= 1")
    if a.immut < VAULT_MIN_IMMUT:
        errs.append(f"{key('immut')} must be >= {VAULT_MIN_IMMUT} days (Vault minimum)")
    # No days >= immut rule: unstructured immutability starts when retention marks
    # versions for deletion, so the lock adds to retention. Vault sets no retention minimum.
    if a.days < 1:
        errs.append(f"{key('days')} must be >= 1")
    if a.points:
        errs.append("--points is only supported for vm")
    return errs


def validate_nas(a):
    raise_problems(problems_nas(a))


def build_nas(a, block_gen=None):
    """NAS/Object payload. block_gen is set by the target; None means the --platform default."""
    if block_gen is None:
        block_gen = platform_block_gen(a)
    items = a.items_m if a.items_m is not None else max(1, int(a.tb))
    return {
        "calculatorMode": 1,
        "blockGenerationDays": block_gen,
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


NAS_ROUNDING = {"puts_mo": _keep}  # raw PUT counts, already whole


def figures_nas(data, a):
    """Unrounded NAS/Object figures from an API response's data."""
    pr = data.get("primaryRepo") or {}
    oc = pr.get("objectCapacityTB") or {}
    ar = pr.get("arraySizing") or {}
    puts = pr.get("objPuts") or {}
    return {
        "vault_tb": float(oc.get("objCapacityFinalTB") or 0),
        "vault_tb_m1": float(oc.get("objCapacityMonth1TB") or 0),
        "gfs_tb": float(ar.get("capacityGfsTB") or 0),
        "puts_mo": [puts.get("objPutsMonth1", 0), puts.get("objPutsFinal", 0)],
    }


# ---------- targets ----------

@dataclass
class Target:
    """One sized place backups land, and the calculator request that sizes it
    (plus any extra_requests, which are Targets too; see add_request).

    args holds the target's own settings (the CLI args for the primary, the
    resolved copy spec for a copy). The pipeline fills payload, body and figures
    (unrounded) in turn; rounding happens only when output is rendered.
    """
    name: str
    path: str
    validate: object   # fn(args) -> raises UsageError
    build: object      # fn(args, block_gen) -> payload
    figures_of: object  # fn(data, args) -> unrounded figures
    rounding: dict
    block_gen: int
    args: object = None
    error: str = None  # a problem found before checking (a copy spec's, or the primary's --forecast-years)
    local: bool = False  # a local repository primary: its line opens with no platform=
    extra_requests: list = None  # more requests that size this target (add_request)
    tier: str = None     # labels this request on --dry-run/--raw when a target sends several
    point_tiers: tuple = None  # the tiers whose restore points this request supplies (None: all)
    merge: object = None  # an extra request's fn(target, request), run once every request has figures
    warning: str = None  # printed to stderr beside the target's result (not on exit 2 or 3)
    year: int = None     # the sizing period year this request sizes (--forecast-years), else None
    payload: dict = None
    body: dict = None
    figures: dict = None

    @property
    def data(self):
        return (self.body or {}).get("data") or {}

    @property
    def requests(self):
        """The requests that size this target, in order: its own, then its extra ones."""
        return [self] + (self.extra_requests or [])

    @property
    def restore_points(self):
        """Each tier's points, from the request that sized that tier."""
        return [p for r in self.requests for p in r.data.get("restorePoints") or []
                if r.point_tiers is None or point_tier(p) in r.point_tiers]


def add_request(t, req, merge, tier=None, point_tiers=None):
    """Make req one more request that sizes target t (cloud --points, a split SOBR).
    t's checks already cover it. merge(t, req) folds its figures into t's; tier
    labels it on --dry-run/--raw; point_tiers are the tiers whose points it supplies."""
    req.validate, req.merge, req.tier, req.point_tiers = None, merge, tier, point_tiers
    t.extra_requests = (t.extra_requests or []) + [req]


# Engines: the calculator request that sizes a target, by name.
ENGINES = {
    "vm": ("/VmAgent", validate_vm, build_vm, figures_vm, VM_ROUNDING),
    "nas": ("/Unstructured", validate_nas, build_nas, figures_nas, NAS_ROUNDING),
    "hardened": ("/VmAgent", validate_hardened, build_hardened, figures_hardened, HARDENED_ROUNDING),
    "sobr": ("/VmAgent", validate_sobr, build_sobr, figures_sobr, SOBR_ROUNDING),
}
LOCAL_ENGINES = ("hardened", "sobr")  # their primary is a local repository, not Vault


def engine_target(name, engine, args, block_gen=None):
    """A target sized by engine; block_gen defaults to VBR's for args.platform."""
    path, validate, build, figures_of, rounding = ENGINES[engine]
    if block_gen is None:
        block_gen = platform_block_gen(args)
    return Target(name, path, validate, build, figures_of, rounding, block_gen, args=args,
                  local=engine in LOCAL_ENGINES)


def targets_vm(cli):
    a = resolve_vm(cli)
    if a.repo == "hardened" and a.capacity:
        return [sobr_split(engine_target("primary", "sobr", a))]  # block generation is the Vault capacity tier's
    if a.repo == "hardened":
        return [engine_target("primary", "hardened", a, block_gen=HARDENED_BLOCK_GEN)]
    return [engine_target("primary", "vm", a)]


def targets_nas(a):
    return [engine_target("primary", "nas", a)]


TARGETS = {"vm": targets_vm, "nas": targets_nas}


# ---------- cloud (VB for Azure / VB for AWS VM backups -> Vault) ----------
# /PublicCloud is the official VB for Azure/AWS calculator. Request keys are
# PascalCase and must be exact: the endpoint validates nothing and silently
# drops misspelled keys. It applies the appliance's block generation itself.

CLOUD_TYPE = {"azure": 0, "aws": 1}         # Google (2) is never sent
CLOUD_BLOCK_GEN = {"azure": 10, "aws": 25}  # appliance block generation (also the --points request's)
POINTS_DRIFT_TB = 0.05  # report points_drift_tb when the two engines differ by more


def validate_cloud(a):
    errs = source_problems(a) + policy_floor_problems(a)
    if a.immut is not None:
        errs.append("cloud has no --immut: VB for Azure / VB for AWS lock backups for their retention "
                    "plus block generation, with no separate immutability period, so set --days instead")
    # --days is also the immutability, so it carries both Vault minimums
    min_days = max(VAULT_MIN_DAYS, VAULT_MIN_IMMUT)
    if a.days < min_days:
        errs.append(f"--days must be >= {min_days} for Vault")
    if a.archive:
        errs.append('cloud has no Vault Archive; the only route is a VBR backup copy job: '
                    'use --copy "...,archive"')
    raise_problems(errs)


def build_cloud(a, block_gen=None):
    """/PublicCloud payload. block_gen is ignored: the endpoint applies the appliance's own."""
    return {
        "Type": CLOUD_TYPE[a.platform],
        "VmSourceTb": a.tb, "VmChangeRatePercent": a.change, "CompressionPercent": a.reduction,
        "VmObjectRetention": {"Days": a.days,
                              "Gfs": {"Weeks": a.weeks, "Months": a.months, "Years": a.years}},
        "Immutability": True, "VmImmutabilityDays": a.days,  # the appliance locks for retention
        "GrowthRatePercent": a.growth, "GrowthRateScopeYears": a.forecast_years,
    }


CLOUD_ROUNDING = {"platform": _keep, "points_drift_tb": _r2}


def figures_cloud(data, a):
    """Unrounded cloud figures: the VM object (backup) tier, which is the Vault figure."""
    obj = ((data.get("vmResults") or {}).get("objectRes")) or {}
    return {"vault_tb": float(obj.get("capacityTB") or 0), "platform": a.platform}


def cloud_points_args(a):
    """VM engine args for the hybrid --points request: the cloud policy, Vault, no archive."""
    v = argparse.Namespace(**copy_defaults("vm"))
    for k in ("tb", "change", "reduction", "growth", "forecast_years",
              "days", "weeks", "months", "years", "platform", "points"):
        setattr(v, k, getattr(a, k))
    v.immut = a.days  # the appliance locks for retention, as build_cloud sends it
    return v


def cloud_points_drift(t, points_req):
    """Add points_drift_tb (VM total - cloud vault_tb, unrounded) when the engines disagree."""
    drift = points_req.figures["vault_tb"] - t.figures["vault_tb"]
    if abs(drift) > POINTS_DRIFT_TB:
        t.figures["points_drift_tb"] = drift


def targets_cloud(cli):
    a = argparse.Namespace(**vars(cli))  # resolved settings; the CLI args stay as given
    t = Target("primary", "/PublicCloud", validate_cloud, build_cloud,
               figures_cloud, CLOUD_ROUNDING,
               block_gen=CLOUD_BLOCK_GEN[a.platform], args=a)
    if a.points:
        # /PublicCloud returns no restore points, so --points asks the VM engine
        # for the same policy at the appliance's block generation. validate_cloud
        # already checked the inputs.
        add_request(t, engine_target("primary", "vm", cloud_points_args(a),
                                     block_gen=CLOUD_BLOCK_GEN[a.platform]), cloud_points_drift)
    return [t]


TARGETS["cloud"] = targets_cloud


def _add_cloud(sub):
    p = sub.add_parser("cloud", help="VB for Azure / VB for AWS VM backups -> Vault")
    p.add_argument("--platform", choices=list(CLOUD_TYPE), required=True)
    _add_source(p, change=1, reduction=50, change_help="daily change %% (>= 0.1)")
    _add_retention(p)
    p.add_argument("--immut", help=argparse.SUPPRESS)  # any value exits 2: the appliance locks for --days
    _add_growth(p)
    p.add_argument("--archive", action="store_true", help=argparse.SUPPRESS)  # rejected
    _add_output(p, points_help="restore points from a second /VmAgent request (+ points_drift_tb)")
    _add_copy(p, "add a VBR backup copy job target (repeatable); see schema")


# ---------- backup copy jobs (--copy) ----------
# Each --copy "k=v,..." adds a target sized by its own independent run. A copy
# inherits its source's source data (and compression unless the spec sets
# `reduction`); every other policy key falls back to the copy engine's CLI
# default, never to the source's value. Per source workload, the tables below
# say which spec keys are allowed, what is inherited and which engine sizes it.

FLAG = "flag"  # spec key that takes no value
POLICY_KEYS = {"days": int, "weeks": int, "months": int, "years": int, "immut": int,
               "platform": tuple(BLOCK_GEN), "reduction": float}
ARCHIVE_KEYS = {"archive": FLAG, "archive-days": int, "archive-immut": int, "standalone": FLAG}
COPY_KEYS = {"vm": {**POLICY_KEYS, **ARCHIVE_KEYS}, "nas": POLICY_KEYS}
# Keys a workload's copy spec rejects with a specific reason (not just "unknown").
COPY_REJECTS = {"nas": dict.fromkeys(ARCHIVE_KEYS, "NAS has no Vault Archive, so a nas copy takes no archive keys")}
# Source data: always inherited, never settable in a spec (CLI key names).
SOURCE_DATA_KEYS = {
    "vm": ("tb", "source-unit", "change", "growth", "forecast-years", "migrated-years"),
    "nas": ("tb", "source-unit", "change", "growth", "forecast-years", "migrated-years",
            "type", "items-m", "sources"),
}
COPY_INHERITS = {
    "vm": ("tb", "change", "growth", "forecast_years", "migrated_years", "reduction"),
    "nas": ("tb", "change", "growth", "forecast_years", "migrated_years", "reduction",
            "type", "items_m", "sources"),
}
# A cloud source's copy spec and inheritance are the vm ones.
for _table in (COPY_KEYS, SOURCE_DATA_KEYS, COPY_INHERITS):
    _table["cloud"] = _table["vm"]
# Source workload -> engine that sizes its copies. VBR writes a cloud copy (a
# BCJ reading the appliance's vault), so it is a VM request at VBR's block
# generation for the copy's platform (Azure 10, AWS 30), not the appliance's.
COPY_ENGINE = {"vm": "vm", "nas": "nas", "cloud": "vm"}
# The rules each copy engine checks, naming settings by spec key.
COPY_PROBLEMS = {"vm": problems_vm, "nas": problems_nas}


def copy_defaults(engine):
    """The engine's CLI defaults for every setting a copy spec can omit (and --window)."""
    d = vars(parser().parse_args([engine, "--tb", "1"]))
    keep = {k.replace("-", "_") for k in COPY_KEYS[engine]} | {"window"}
    return {k: v for k, v in d.items() if k in keep}


def parse_copy(spec, workload):
    """Parse a copy spec. Returns ({dest: value}, problems, rejected keys).

    rejected holds the allowed keys whose value was unusable; they keep their
    default, so rule errors naming them would blame the default, not the spec.
    """
    allowed = COPY_KEYS[workload]
    out, errs, rejected = {}, [], set()
    for item in (s.strip() for s in spec.split(",")):
        if not item:
            continue
        key, eq, raw = (s.strip() for s in item.partition("="))
        kind = allowed.get(key)
        dest = key.replace("-", "_")
        if kind is None:
            if key in COPY_REJECTS.get(workload, {}):
                errs.append(f"{key}: {COPY_REJECTS[workload][key]}")
            elif key in SOURCE_DATA_KEYS[workload]:
                errs.append(f"{key} is source data, which a copy always inherits from its source")
            else:
                errs.append(f"unknown copy key '{key}' (allowed: {', '.join(allowed)})")
            continue
        n = len(errs)
        if dest in out or key in rejected:
            errs.append(f"{key} is set twice")
        elif kind == FLAG:
            if eq:
                errs.append(f"{key} is a flag and takes no value")
            else:
                out[dest] = True
        elif not eq:
            errs.append(f"{key} needs a value ({key}=...)")
        elif isinstance(kind, tuple):
            if raw in kind:
                out[dest] = raw
            else:
                errs.append(f"{key} must be one of {'|'.join(kind)}, got '{raw}'")
        else:
            try:
                out[dest] = kind(raw)
            except ValueError:
                errs.append(f"{key} must be {'an integer' if kind is int else 'a number'}, got '{raw}'")
        if len(errs) > n:
            rejected.add(key)
    return out, errs, rejected


_MARK = "\x1f"  # wraps setting names in copy rule messages, so filtering can find them


def _marked(key):
    return f"{_MARK}{key}{_MARK}"


def copy_target(a, name, spec, year=None):
    """A copy target: engine defaults, then inherited source data, then the spec.
    With a sizing period year, the copy's own GFS is capped for that year.

    Spec problems and the engine's rules are both reported, so one run shows
    everything wrong with the target; rules that name a rejected key are left out.
    """
    engine = COPY_ENGINE[a.cmd]
    values, errs, rejected = parse_copy(spec, a.cmd)
    c = argparse.Namespace(**copy_defaults(engine))
    for k in COPY_INHERITS[a.cmd]:
        setattr(c, k, getattr(a, k))
    for k, v in values.items():
        setattr(c, k, v)
    c.points = a.points
    if year:
        c = year_args(c, year)
    t = engine_target(name, engine, c)

    def validate(args):
        msgs = COPY_PROBLEMS[engine](args, key=_marked)
        raise_problems([m.replace(_MARK, "") for m in msgs
                        if not any(_marked(k) in m for k in rejected)])

    t.validate = validate
    t.error = "; ".join(errs) or None
    return t


def add_copies(a, targets, year=None):
    """Append one target per --copy, named copy1, copy2, ... in declaration order
    (each capped for the sizing period year, when given)."""
    for i, spec in enumerate(getattr(a, "copy", None) or [], 1):
        targets.append(copy_target(a, f"copy{i}", spec, year))
    return targets


def year_args(a, y):
    """a for sizing period year y: the source grown for y years, and GFS capped at the
    points kept by the end of year y, counting the migrated history's years (--migrated-years)
    as already kept. Daily retention, immutability and archive stay."""
    ya = argparse.Namespace(**vars(a))
    ya.forecast_years = y
    kept = y + a.migrated_years
    ya.weeks = min(a.weeks, WEEKS_PER_YEAR * kept)
    ya.months = min(a.months, MONTHS_PER_YEAR * kept)
    ya.years = min(a.years, kept)
    return ya


def sized_targets(a):
    """Every target the command sizes. With --forecast-years N (1-N), the primary and
    its copies are sized once per year y = 1..N, year by year, each capping its own GFS.
    Otherwise the targets are the primary and its copies, and a rejected forecast is
    the primary's problem (exit 2 in check)."""
    problems = forecast_problems(a)
    if problems or not a.forecast_years:
        targets = add_copies(a, TARGETS[a.cmd](a))
        targets[0].error = "; ".join(problems) or None
        return targets
    targets = []
    for y in range(1, a.forecast_years + 1):
        ya = year_args(a, y)
        year = add_copies(ya, TARGETS[a.cmd](ya), y)  # a copy caps its own spec's GFS
        for t in year:
            for r in t.requests:
                r.year = y
        targets += year
    return targets


def request_tags(r):
    """year= per sizing period year, then tier= on a target that sends one request per tier."""
    return ([f"year={r.year}"] if r.year else []) + ([f"tier={r.tier}"] if r.tier else [])


def check(targets, labelled):
    """Check every target before any request; raise one UsageError listing all problems.

    labelled (copies declared): one line per failing target, prefixed '<target>: '.
    Otherwise the problems are joined on one line, as before copies existed.
    """
    errs = []
    for t in targets:
        msgs = [t.error] if t.error else []
        if t.validate:
            try:
                t.validate(t.args)
            except UsageError as e:
                msgs.append(str(e))
        if msgs:
            errs.append(f"{t.name}: " + "; ".join(msgs) if labelled else "; ".join(msgs))
    if errs:
        raise UsageError(("\n" if labelled else "; ").join(dict.fromkeys(errs)))


def points_lines(t):
    """A target's --points lines. A hardened repository's working space isn't a
    restore point, so it is added to the first tier line as workspace=<x>TB."""
    lines = compact_points(t.restore_points)
    if "workspace_tb" in t.figures and len(lines) > 1:
        lines[0] += f" workspace={_r2(t.figures['workspace_tb'])}TB"
    return lines


def target_head(t, extra=None):
    """The keys that open a labelled target: its name, any extra keys (a sizing period
    row's gfs=), then the platform it was sized on. A local repository isn't Vault, so
    its head carries no platform (a SOBR's figures carry it after capacity=)."""
    head = {"target": t.name, **(extra or {})}
    if not t.local:
        head["platform"] = t.args.platform
    return head


def year_head(t):
    """The keys that open a sizing period row: its year, then the GFS retention sized."""
    a = t.args
    return {"year": t.year, "gfs": f"{a.weeks}w/{a.months}m/{a.years}y"}


def _target_json(a, t, points=True):
    """A target's JSON figures; points=False leaves out its restore points (an earlier sizing period year)."""
    s = round_figures(t.figures, t.rounding)
    if a.points and points:
        s["points"] = points_lines(t)[:-1]
    return s


def total_figures(targets):
    """The targets' total: Vault only, as a local repository's figure is never bought as Vault."""
    total = {"vault_tb": _r(sum(t.figures.get("vault_tb", 0) for t in targets))}
    if any(getattr(t.args, "archive", False) for t in targets):
        total["archive_tb"] = _r(sum(t.figures.get("archive_tb", 0) for t in targets))
    return total


def target_lines(a, targets, extra=lambda t: {}, points=True):
    """One labelled line per target (with --points, its tier lines), and the legend.
    extra(t) adds keys after target=, before platform=; points=False leaves out the
    restore points (an earlier sizing period year)."""
    lines, legend = [], []
    for t in targets:
        s, th = round_figures(t.figures, t.rounding), target_head(t, extra(t))
        if "platform" in th:
            s.pop("platform", None)  # already in the target prefix
        lines.append(f"{fmt_text(th)} {fmt_text(s)}")
        if a.points and points:
            *tiers, legend = points_lines(t)
            lines += tiers
            legend = [legend]
    return lines, legend


def render_year_groups(a, targets):
    """Copies with --forecast-years: per year, one line per target then that year's total.
    --points shows the final year's restore points only: each target's tier lines after
    its line, then the total, then the legend, as --copy --points does without years."""
    years = {}
    for t in targets:
        years.setdefault(t.year, []).append(t)
    final = max(years)
    if a.format == "json":
        def doc(t):  # year is the entry's; each target keeps its own capped GFS
            return {**target_head(t, {"gfs": year_head(t)["gfs"]}), **_target_json(a, t, t.year == final)}
        entries = [{"year": y, "targets": [doc(t) for t in ts], "total": total_figures(ts)}
                   for y, ts in years.items()]
        return [json.dumps(entries, separators=(",", ":"))]
    lines = []
    for y, ts in years.items():
        year_lines, legend = target_lines(a, ts, year_head, points=y == final)
        lines += year_lines + [f"total year={y} " + fmt_text(total_figures(ts))] + legend
    return lines


def render(a, targets, labelled):
    """Format the finished targets as output lines (the only stage that rounds)."""
    if labelled and targets[0].year:
        return render_year_groups(a, targets)
    if not labelled and targets[0].year:
        # One row per sizing period year; --points shows the final year's restore points only.
        final = max(t.year for t in targets)
        if a.format == "json":
            rows = [{**year_head(t), **_target_json(a, t, t.year == final)} for t in targets]
            return [json.dumps(rows, separators=(",", ":"))]
        lines = [f"{fmt_text(year_head(t))} {fmt_text(round_figures(t.figures, t.rounding))}"
                 for t in targets]
        return lines + (points_lines(targets[-1]) if a.points else [])
    if not labelled:
        t = targets[0]
        if a.format == "json":
            return [json.dumps(_target_json(a, t), separators=(",", ":"))]
        lines = [fmt_text(round_figures(t.figures, t.rounding))]
        if a.points:
            lines += points_lines(t)
        return lines
    total = total_figures(targets)
    if a.format == "json":
        docs = [{**target_head(t), **_target_json(a, t)} for t in targets]
        return [json.dumps({"targets": docs, "total": total}, separators=(",", ":"))]
    lines, legend = target_lines(a, targets)
    lines.append("total " + fmt_text(total))
    return lines + legend


# ---------- HTTP / output ----------

def post(path, payload, base=None):
    req = urllib.request.Request(
        (base or BASE_URL).rstrip("/") + path,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", "User-Agent": f"vcalc/{VERSION}"},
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


def _add_source(p, change, reduction, change_help="daily change %%"):
    p.add_argument("--tb", type=float, required=True, help="source data size (TiB unless --source-unit tb)")
    p.add_argument("--source-unit", choices=["tib", "tb"], default="tib",
                   help="unit of --tb; tb (decimal) is converted to TiB before sizing")
    p.add_argument("--change", type=float, default=change, help=change_help)
    p.add_argument("--reduction", type=float, default=reduction, help="compress by %%")


def _add_retention(p):
    p.add_argument("--days", type=int, default=30)
    p.add_argument("--weeks", type=int, default=0)
    p.add_argument("--months", type=int, default=0)
    p.add_argument("--years", type=int, default=0)


def _add_growth(p):
    p.add_argument("--growth", type=float, default=0, help="annual growth %%")
    p.add_argument("--forecast-years", type=int, default=0)
    p.add_argument("--migrated-years", type=int, default=0, action=RecordTyped,
                   help="years of existing backups brought into Vault (with --forecast-years)")


def _add_output(p, points_help=None):
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--points", action="store_true", help=points_help)
    p.add_argument("--raw", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--base-url")


def _add_copy(p, help="add a backup copy job target (repeatable); see schema"):
    p.add_argument("--copy", action="append", metavar="K=V,...", help=help)


def _add_common(p, change, reduction, change_help="daily change %%"):
    """Flags shared by the VBR workloads (vm, nas)."""
    _add_source(p, change, reduction, change_help)
    _add_retention(p)
    p.add_argument("--immut", type=int, default=VAULT_MIN_IMMUT, action=RecordTyped,
                   help="immutability days")
    p.add_argument("--platform", choices=list(BLOCK_GEN), default="azure", action=RecordTyped)
    _add_growth(p)
    p.add_argument("--window", type=float, default=8, help="backup window hours")
    _add_output(p)
    _add_copy(p)


def parser():
    ap = argparse.ArgumentParser(prog="vcalc.py", description="Veeam Vault sizing (token-efficient).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    vm = sub.add_parser("vm", help="VM/Agent -> Vault (+ Vault Archive)")
    _add_common(vm, change=1, reduction=50, change_help="daily change %% (>= 0.1)")
    vm.add_argument("--repo", choices=["vault", "hardened"], default="vault",
                    help="primary target: Vault, or a local hardened repository")
    vm.add_argument("--capacity", choices=["copy", "move", "both"],
                    help="with --repo hardened: a SOBR with a Vault capacity tier using this policy")
    vm.add_argument("--move-days", type=int, default=DEFAULT_MOVE_DAYS, action=RecordTyped,
                    help="capacity tier move window, days (--capacity move|both)")
    vm.add_argument("--capacity-immut", type=int, default=CAPACITY_MIN_IMMUT, action=RecordTyped,
                    help="Vault capacity tier immutability days (30-999)")
    vm.add_argument("--archive", action="store_true", help="enable Vault Archive tier")
    vm.add_argument("--archive-days", type=int, default=ARCHIVE_MIN_MOVE, action=RecordTyped,
                    help="move to archive after N days (>=90)")
    vm.add_argument("--archive-immut", type=int, default=ARCHIVE_MIN_IMMUT, action=RecordTyped,
                    help="Vault Archive immutability days (>=180)")
    vm.add_argument("--standalone", action="store_true", help="standalone (full) archives")
    nas = sub.add_parser("nas", help="NAS/Object -> Vault")
    _add_common(nas, change=0.5, reduction=10)
    nas.add_argument("--type", choices=["nas", "object"], default="nas")
    nas.add_argument("--items-m", type=int, help="items in millions (default int(tb), like the UI)")
    nas.add_argument("--sources", type=int, default=1)
    _add_cloud(sub)
    sub.add_parser("schema", help="print compact flag/rule reference")
    return ap


def main(argv=None):
    a = parser().parse_args(argv)
    if getattr(a, "source_unit", "tib") == "tb":
        a.tb = round(a.tb / TB_PER_TIB, 4)
    if a.cmd == "schema":
        print(SCHEMA)
        return 0
    # Pipeline: check every target, build every payload, send every request,
    # then format. Nothing reaches stdout until every request has succeeded.
    # With --copy every target is labelled in errors and output; without it,
    # output is exactly as it was before copies existed.
    labelled = bool(getattr(a, "copy", None))
    targets = sized_targets(a)
    try:
        check(targets, labelled)
    except UsageError as e:
        for line in str(e).splitlines():
            print(f"error: {line}", file=sys.stderr)
        return 2
    requests = [r for t in targets for r in t.requests]
    for r in requests:
        r.payload = r.build(r.args, r.block_gen)

    def label(r):
        """target= and path= with --copy; year= per sizing period year; tier= on a target
        that sends one request per tier."""
        parts = [f"target={r.name}"] if labelled else []
        parts += request_tags(r)
        parts += [f"path={r.path}"] if labelled else []
        return " ".join(parts) + " " if parts else ""

    def warn():
        # Only beside a result: a failed request (exit 3) prints nothing but its error.
        # Once per target, not once per sizing period year.
        for line in dict.fromkeys(f"warning: {t.name}: {t.warning}" for t in targets if t.warning):
            print(line, file=sys.stderr)

    if a.dry_run:
        warn()
        print("\n".join(label(r) + json.dumps(r.payload, separators=(",", ":")) for r in requests))
        return 0
    try:
        for r in requests:
            r.body = post(r.path, r.payload, a.base_url)
    except RuntimeError as e:
        print(f"error: {e}", file=sys.stderr)
        return 3
    warn()
    if a.raw:
        print("\n".join(label(r) + json.dumps(r.body, separators=(",", ":")) for r in requests))
        return 0
    for r in requests:
        r.figures = r.figures_of(r.data, r.args)
    for t in targets:
        for r in t.extra_requests or []:
            r.merge(t, r)
    print("\n".join(render(a, targets, labelled)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
