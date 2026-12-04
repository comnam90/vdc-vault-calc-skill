# vdc-vault-calc-skill

A Claude Code plugin with one skill that drives the official [Veeam calculator](https://www.veeam.com/calculators/simple/vdc/vault) to get **Veeam Data Cloud Vault** and **Vault Archive** storage figures.

It contains no sizing logic or advice of its own. It teaches an AI agent how to drive the calculator correctly: the right inputs, the Vault rules, units, and how to read the results. The bundled CLI turns the calculator's ~8 KB JSON responses into a single line, so it uses very little of the context window.

> **Unofficial.** This project is not affiliated with, endorsed by, or supported by Veeam Software. Results come from the public calculator and are estimates. Confirm sizing and pricing with Veeam or your partner.

## What it sizes

- **VM/Agent backups** by Veeam Backup & Replication, with optional Vault Archive for long-term GFS
- **NAS file share and object storage backups** by VBR
- **VM backups by Veeam Backup for Microsoft Azure / for AWS**
- **A local hardened repository**, alone or in a SOBR with a Vault capacity tier (the local figure is shown, never counted as Vault)
- **Backup copy jobs** of any of these to Vault, sized as a second target

Each scenario takes the calculator's inputs: source size, change rate, retention, GFS, immutability, growth, and Azure or AWS edition.

## Install

### Claude desktop app

1. Open **Customize → Plugins**.
2. Add a marketplace: `comnam90/vdc-vault-calc-skill`.
3. Install the **vdc-vault-calc** plugin from it.

### Claude Code CLI

```
/plugin marketplace add comnam90/vdc-vault-calc-skill
/plugin install vdc-vault-calc@vdc-vault-calc-skill
```

### Try it

Ask something like *"How much Vault do I need for 40 TiB of VMs with 30 days, 4 weeklies and 12 monthlies, plus a copy to a second region with 1 yearly?"*

Requires Python 3 (standard library only) and outbound HTTPS to `calculator.veeam.com`. In claude.ai Chat and Cowork, `calculator.veeam.com` must be on the org's allowed domains (on Team and Enterprise plans only an org owner can add it). Claude Code usually doesn't need this.

**Windows:** Python isn't installed by default, so install Python 3 first (for example from [python.org](https://www.python.org/downloads/windows/)). The skill tries `python3`, then `py -3`, then `python`, so the python.org launcher works without extra setup.

## Use the CLI directly

```bash
python3 plugin/skills/vdc-vault-calc/scripts/vcalc.py vm --tb 31.9 --weeks 5 --months 12 --years 3 --archive
# vault_tb=23.8 archive_tb=28.9 immut_overhead_tb=1.6 puts_k_mo_perf=12711/3122 puts_k_mo_arch=2.5/3.33

python3 plugin/skills/vdc-vault-calc/scripts/vcalc.py nas --tb 50 --months 12
# vault_tb=74.2 vault_tb_m1=67.5 gfs_tb=13.5 puts_mo=910/2504

python3 plugin/skills/vdc-vault-calc/scripts/vcalc.py schema   # all flags, defaults and rules
```

- **Defaults** match the calculator's Vault tab. Add `--format json` for JSON output, `--points` for the restore point layout (VM), or `--dry-run` to see the request without sending it.
- **Rules.** The CLI checks VBR's Vault minimums before calling the calculator:
  - immutability at least 30 days (Vault) or 180 days (Vault Archive)
  - archive move period at least 90 days
  - Vault Archive needs at least 26 weeklies, 6 monthlies or 1 yearly
- **Exit codes:** 0 ok, 2 invalid input (nothing sent), 3 API or network error.

## Units

Vault is purchased and metered in **TiB**. The calculator labels its figures "TB" but calculates in binary units, so every `*_tb` output is TiB.

`--tb` is read as TiB, which is what VBR reports. If your source figure is in decimal TB (from a storage array, vendor or cloud console), add `--source-unit tb` and the CLI converts it. Mixing the two units changes the result by about 10%.

## Development

```bash
python3 -m unittest discover -s tests   # offline; uses saved calculator responses
claude plugin validate .               # marketplace
claude plugin validate plugin          # plugin
claude --plugin-dir plugin             # load the plugin locally
```

See `CLAUDE.md` for how the code is put together.
