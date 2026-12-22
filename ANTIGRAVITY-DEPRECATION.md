---
status: implemented
---

# Deprecating Antigravity in Herdr

**Local implementation** — Herdr Team runs with Codex and Claude Code. Herdr Parallel offers Codex, Claude Code and the two-provider Team. Both work on a machine without the Antigravity CLI (`agy`). No Team or Parallel path may start Antigravity, reuse its terminal or send it project data.

**Approved scope change** — The Council keeps three separate opinions across two providers. Claude Opus 5.6 takes the former Gemini seat alongside Claude Fable 5.2 and GPT-6.3 Astra. Both Claude members run in fresh sessions with separate evidence records. The Opus seat stays at Extra High. Sonnet and Opus use 5.6 throughout Herdr. Standalone Antigravity, accounts, credentials and historical records remain untouched.

This document records the migration and rollback procedure. It is excluded from executable plan intake. Verification uses fake providers. Live model access, cost and quality are outside the offline checks.

## What changes for users

| Current entry point | After cutover |
| --- | --- |
| `--auto`, `--swarm`, `--lead codex`, `--lead claude`, `--review` | Keep the commands. Only Codex and Claude participate. Review stays read-only. |
| Interactive start, `--send`, `--team`, `--read` | Target only Codex and Claude. Claude covers correctness, edge cases and tests for `--team`. Leave old terminals untouched. |
| `--lead agy` or MCP lead `agy` | Reject before launch. Explain how to explicitly choose `codex` or `claude`. Never substitute a lead. |
| Parallel writer, reviewer or affinity pinned to `agy` | Identify the affected plan or setting. Require an approved replacement before that work can run. |
| Parallel `auto` or `team` | Keep Codex as the default allowlist and analysis provider. Require both providers to be enabled for Team. MCP Parallel stays Codex-only. |
| Status, inspection and reports | Continue to show historical providers and outstanding jobs. Reading history must never restart a job. |

## Replacement workflow

Before migration, choosing a different lead still ran Neon for planning and final review, and Helium for task checks. Replace these dependencies together in [hc_team.py](hc_team.py).

| Stage | Behavior |
| --- | --- |
| Planning | Claude Opus 5.6 Medium in a fresh empty directory, with no tools, network research or command forwarding. Provide only the request and bounded root markers. Validate the whole plan before dispatch, including any fixed lead, task sizes and probe count. |
| Investigations | Use Sonnet 5.6 Medium and Astra Low. Route former Helium assignments through the bounded `source.json` snapshot in [hc_probe.py](hc_probe.py). Choose isolation by assignment type. Preserve coordinator-only shell access, private evidence and error aggregation. |
| Implementation | Keep the selected Astra or Opus lead at Medium. Keep clean-worktree checks, conflict detection and recovery for swarms. |
| Task checks | A fresh read-only reviewer from the other provider checks each task at Extra High. Allow one High repair by the original writer and one recheck. Stop on remaining findings. |
| Integrated review | Run fresh Astra and Opus reviews independently at the existing High or Extra High levels. Require both to pass. Preserve both findings in the report. A missing or invalid verdict cannot pass. Allow one correction cycle and fresh reviews for implementation only. |

**Tradeoff** — Removing Neon loses an independent final assessment of both reviews. Either remaining reviewer can block completion, so competing findings may need human resolution. Never request a third opinion automatically. Before rollout, replay saved verdicts including disagreement and missing responses. If live evaluation is authorized, compare detection of known defects, false positives, elapsed time and usage against previous results on the same examples.

## Rollout

### 1. Announce the change and prepare migration

- Publish a deprecation notice and the table above before switching defaults. During the notice period, clearly disclose that the old workflow still sends data to Antigravity. Users excluding it must avoid that workflow until cutover.
- Capture a baseline from the actual working tree, including pending probe, forwarding and capacity changes. Preserve those changes separately from the deprecation diff. Record offline test results and any existing failures.
- Inventory supported entry points, active work, saved sessions, approved plans and local provider settings. Report fields needing changes without copying private prompts or project paths into repository docs. Back up affected settings privately. Use SQLite's backup facility for the registry.

### 2. Build and test the replacement before switching users

- Separate Team roles from Council membership. In [hc-agents](hc-agents), [hc_team.py](hc_team.py) and [hc_council.py](hc_council.py), restrict Team to supported roles, reject unknown roles explicitly and remove the AGY stream adapter. Retain separate diagnostics for the three Council sessions. Preserve the `Reviews passed` and `Open findings` report headers consumed by Parallel and MCP.
- Make [preflight](hc_preflight.py), [MCP approval and health](hc_mcp.py) and [request validation](hc_dispatch.py) agree on the exact providers per mode. Remove `agy` from health discovery and required tools. Keep one-shot host approval, coordinator command limits, recursion protection and personal Max approval intact.
- In [intake](parallel_intake.py), [scheduling](parallel_engine.py) and [provider execution](parallel_provider.py), remove AGY from new choices, analysis prompts, validation and executable checks. Reject stale explicit selections before analysis. Recheck eligibility before dispatch, including retries, repairs and saved assignments.
- Reserve three Codex and three Claude slots per Parallel Team. Cap concurrent probes at the lower of each provider's reservation and scope limit. Both remaining providers previously had zero slots for trivial work, so allow one Sonnet probe there. Run up to eight requested probes in batches. Never silently drop a requested probe or start a writer after a blocked probe.

### 3. Migrate settings and switch all entry points together

- Pause new dispatch and drain active turns before changing launchers. Preserve locks, worktrees and uncertain reservations. Resolve uncertain work only after a human verifies that activity has ended.
- In `~/.local/state/hc-agents/parallel/config.json`, remove `agy` from `providers`, `limits` and `reserve` where present. Resolve affected `affinity` entries explicitly. Retain remaining limits and reserves. Do not redistribute quota or enable Claude on Codex-only installations.
- In [hc_parallel.py](hc_parallel.py), validate saved policy on resume. For drained sessions with only obsolete config, use `--session ID --resume --refresh-config` after authorization. This resumes execution. It cannot fix pinned plans. Require a newly approved revision for an AGY writer, reviewer, assigned repair or a Team assignment requiring the old roster. Preserve original history and reconcile partial edits before resubmission.
- Update [setup](README.md), [Team](HC-AGENTS.md), [health](HEALTH.md), [Parallel](PARALLEL.md), [intake](INTAKE.md), [provider guidance](PROVIDERS.md), the [Team skill](skills/herdr-team/SKILL.md) and its [menu text](skills/herdr-team/agents/openai.yaml). Check the [Parallel](skills/herdr-parallel/SKILL.md) and [Council](skills/herdr-council-of-experts/SKILL.md) instructions for consistency. Remove AGY installation instructions. Retire the Antigravity Team setup prompt.
- Back up and review external instruction edits separately. In the active Codex instructions, change option 2 to name Codex and Claude Code. Preserve all five choices and list Astra, Fable and Opus explicitly in option 3. Ensure MCP approval wording names the same recipients.
- Activate the tested code and matching instructions together. Refresh long-lived MCP clients and assistant sessions. Remove obsolete Team model aliases and tests once migration is verified. Retain clear errors for retired inputs.

## Acceptance and rollback

The original working tree passed 169 offline tests. The updated working tree passed 178, including mixed batches, saved session migration and both Claude Council seats. Ruff and whitespace checks passed. The local installation had no Parallel registry to migrate. Existing interactive sessions keep their original models. Start fresh sessions and reload existing MCP clients to pick up the changes.

Run `python3 -m unittest discover -v` with disposable homes, repositories, fake CLIs and a temporary registry. Add coverage for each condition below.

- [x] Exercise managed and Parallel workflows without an AGY executable. Verify both leads, swarm, review, MCP input validation and Council dispatch. Use a trap executable for managed routes and check interactive reads and sends against an existing AGY terminal.
- [x] Invalid plans, missing reviewers, malformed responses, denied commands and unresolved findings stop safely. Verify repair limits, reviewer independence, no edits in review mode, and all eight probes under contention.
- [x] Cover legacy metadata, config, queued assignments, retries, resumes and mixed batches. Verify no silent substitutions, no capacity overrun and no lost history. Check dry-run blockers as data even when exit status is zero.
- [x] Verify the explicit Council still requires all three members. Check that a missing Claude CLI prevents partial dispatch and that cancelled MCP approvals launch nothing.
- [x] Review remaining AGY, Gemini, Neon and Helium references individually. Allow migration guidance, history and negative tests. Record offline results separately from any authorized live smoke test on a disposable project.

**Rollback triggers** include unexpected provider contact, a misleading approval prompt, lost review coverage, unsafe resume or a capacity overrun. Freeze dispatch, preserve evidence and drain jobs. Restore the previous code, instructions and matching configuration as a set. Keep the current registry and worktrees intact. Recheck historical access and offline tests. The previous version can contact Antigravity again, so keep affected routes disabled unless that sharing is explicitly approved.
