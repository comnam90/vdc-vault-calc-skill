"""Send vcalc's own requests to the calculator with fields overridden, and print chosen fields.

Contributor tool, not part of the installed plugin. Use it to research how the
calculator reacts to inputs the CLI can't express yet (or rejects):

    python3 tools/probe.py --set ObjectStorage=false --set Blockcloning=true \
        --pick totalStorageTB --pick disk:2 --pick workspaceGB -- vm --tb 31.9

Everything after `--` is ordinary vcalc arguments; the CLI's rules are not
checked, so a probe can send what the CLI would refuse. `--set key=json`
overrides a payload field (dotted keys reach nested fields, e.g.
retention.days=14); the key must already exist, because /PublicCloud silently
drops misspelled keys. `--pick` takes a dotted path into the response data, or
`disk:N` for the TiB sum of repoCompute.compute.volumes[diskPurpose==N].
`--save PATH` writes a single request's response body to PATH as a test
fixture (json.dump defaults, as in tests/fixtures/vm_sobr_*.json); it writes
nothing unless the status is 200:

    python3 tools/probe.py --save tests/fixtures/vm_x.json -- vm --tb 31.9

A target that sends one request per tier (a split SOBR: --move-days < --immut)
labels each line tier=<tier>; `--tier performance|capacity` keeps one, which is
how --save captures either request of a split.
One line per request: target, path, HTTP status, then each pick (or the
calculator's message on an error). `--dry-run` prints the payloads instead.
"""
import argparse
import json
import os
import sys
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "plugin", "skills", "vdc-vault-calc", "scripts"))
import vcalc  # noqa: E402


def requests_for(cli_args, overrides=None, tier=None):
    """[(label, path, payload)] that vcalc would send for cli_args, with overrides applied.
    label is "target=<name>", plus " year=<y>" per sizing period year (--forecast-years)
    and " tier=<tier>" on a target that sends one request per
    tier (a split SOBR); tier keeps only that tier's requests."""
    a = vcalc.parser().parse_args(cli_args)
    if getattr(a, "source_unit", "tib") == "tb":
        a.tb = round(a.tb / vcalc.TB_PER_TIB, 4)
    targets = vcalc.sized_targets(a)
    reqs = [r for t in targets for r in t.requests]
    if tier is not None:
        tiers = sorted({r.tier for r in reqs if r.tier})
        reqs = [r for r in reqs if r.tier == tier]
        if not reqs:
            raise KeyError(f"no request with tier {tier} (tiers: {', '.join(tiers) or 'none'})")
    out = [(f"target={r.name}" + (f" year={r.year}" if r.year else "") + (f" tier={r.tier}" if r.tier else ""),
            r.path, r.build(r.args, r.block_gen))
           for r in reqs]
    for key, value in (overrides or {}).items():
        # a key is set on every request that has it (cloud --points mixes two engines)
        if not [set_field(p, key, value) for _, _, p in out if has_field(p, key)]:
            raise KeyError(f"{key} is not in any payload (the calculator would ignore it)")
    return out


def has_field(payload, dotted):
    node = payload
    for part in dotted.split("."):
        if not isinstance(node, dict) or part not in node:
            return False
        node = node[part]
    return True


def set_field(payload, dotted, value):
    *parents, leaf = dotted.split(".")
    node = payload
    for p in parents:
        node = node[p]
    node[leaf] = value
    return True


def send(path, payload, base=None):
    """(HTTP status, parsed body); never raises on an HTTP error."""
    req = urllib.request.Request(
        (base or vcalc.BASE_URL).rstrip("/") + path, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", "User-Agent": "vcalc-probe"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw)
        except ValueError:
            return e.code, {"messages": [raw.decode(errors="replace")[:300]]}


def pick(body, field):
    data = body.get("data", body)
    if field.startswith("disk:"):
        purpose = int(field[5:])
        vols = (((data.get("repoCompute") or {}).get("compute") or {}).get("volumes")) or []
        return round(sum(v.get("diskGB", 0) for v in vols if v.get("diskPurpose") == purpose) / 1024, 3)
    node = data
    for part in field.split("."):
        node = node.get(part) if isinstance(node, dict) else None
    return node


def message(body):
    return "; ".join(map(str, body.get("messages") or [])) or "no message"


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if "--" not in argv:
        sys.exit("usage: probe.py [--set key=json]... [--pick field]... [--save path] [--tier t] [--dry-run] "
                 "-- <vcalc args>")
    split = argv.index("--")
    ap = argparse.ArgumentParser(prog="probe.py")
    ap.add_argument("--set", action="append", default=[], metavar="KEY=JSON")
    ap.add_argument("--pick", action="append", default=[], metavar="FIELD")
    ap.add_argument("--save", metavar="PATH", help="write the response body (one request, status 200)")
    ap.add_argument("--tier", help="only the request labelled tier=<tier> (a split SOBR: performance|capacity)")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--base-url")
    opts = ap.parse_args(argv[:split])
    overrides = {}
    for s in opts.set:
        key, _, raw = s.partition("=")
        overrides[key] = json.loads(raw)
    try:
        reqs = requests_for(argv[split + 1:], overrides, opts.tier)
    except KeyError as e:
        sys.exit(f"error: {e.args[0]}")
    if opts.save and (opts.dry_run or len(reqs) != 1):
        sys.exit(f"error: --save takes one request and no --dry-run ({len(reqs)} requests)")
    for label, path, payload in reqs:
        if opts.dry_run:
            print(f"{label} path={path} {json.dumps(payload, separators=(',', ':'))}")
            continue
        status, body = send(path, payload, opts.base_url)
        detail = " ".join(f"{f}={pick(body, f)}" for f in opts.pick) if status == 200 else f"msg={message(body)!r}"
        print(f"{label} path={path} status={status} {detail}".rstrip())
        if opts.save:
            if status != 200:
                sys.exit(f"error: status {status}: {opts.save} not saved")
            with open(opts.save, "w") as f:
                json.dump(body, f)
    return 0


if __name__ == "__main__":
    sys.exit(main())
