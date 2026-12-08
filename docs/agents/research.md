# Research tickets

How a `wayfinder:research` ticket is resolved in this repo. A brief for a research subagent should name the ticket number and point here, rather than restate this file.

## Steps

1. **Claim and read.** Read the ticket (`gh issue view <n> --json title,body`) and its map's **Notes**. Call the Skill tool with `research`.
2. **Work in a worktree.** Run in its own git worktree, so parallel research doesn't fight over the checkout. Cut the branch `research/<slug>` from `origin/main`, where `<slug>` is a short kebab-case name for the question.
3. **Find the facts.**
   - **Veeam behaviour:** use the `veeam-kb` MCP and the pre-13.2 dump, and confirm each quoted sentence against the live page, as in CLAUDE.md's **Verifying behaviour**.
   - **Calculator behaviour:** measure the live API with `tools/probe.py` or `vcalc.py --dry-run` / `--raw` / `--points`. Send requests one at a time; a few dozen per ticket is enough.
   - **Say whose behaviour each finding is:** the calculator's (measured) or VBR's / the appliance's (cited). Say where the docs are silent.
4. **Write it up** in `research/<slug>.md`. Include the question, the answer first, the evidence (each citation as URL plus sentence, each measurement as request plus figure), and what's still open. Record facts, not decisions: the grilling ticket decides.
5. **Push the branch with no PR.** Commit with the session's attribution trailer and push. Research branches are never merged.
6. **Comment on the ticket.** Post a 5–10 line summary that links the file on its branch. Leave the ticket open and the map unedited: the session driving the map closes the ticket and updates **Decisions so far**.
7. **Remove the worktree** (`git worktree remove <path>`) once the branch is pushed. The branch lives on `origin`.

## Rules

- **Public sources only.** The repo is public: cite official Veeam docs, vendor docs and public API behaviour. Never cite or describe internal source or internal artifacts.
- **No code changes.** The findings file is the only file a research ticket adds.
