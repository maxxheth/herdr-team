# HERDR Parallel

Use **Parallel** for a batch of independent plans. Use [Team](HC-AGENTS.md)
for several specialists working on one objective. Use the [Council](HC-AGENTS.md#herdr-council-of-experts)
only for an explicitly requested advisory decision. No automatic Council,
Max, Ultra, Persistent, integration, commits, publication or deployment.

## First run

Use a trusted Linux machine with Python 3.10+, SQLite with WAL support, local
disk, Git with linked worktrees and a signed-in Codex CLI with GPT-6.3 Astra.
See [setup](README.md) for the other optional clients. Keep all Python files
beside the executable. Single-provider jobs do not need an hc server.
No Python packages, daemon or database server are required.

```bash
parallel="$HOME/Scripts/herdr-team/hc-parallel"
"$parallel" --help
"$parallel" --init
state="$HOME/.local/state/hc-agents/parallel"
"$parallel" --dry-run --all-approved
```

The initializer creates private state and a sample config without replacing
existing settings. No model calls or checkout changes occur during dry run.
Dry run previews raw selections in dependency order, candidates, shared
resources and current headroom. Live deduplication, contention, inferred
dependencies, eligibility and provider access can change this forecast.

Link the optional skill once if it is missing, then open a new Codex session.

```bash
ln -sT "$HOME/Scripts/herdr-team/skills/herdr-parallel" "$HOME/.agents/skills/herdr-parallel"
```

Example request for an authorized operating session

> Use $herdr-parallel to execute all approved implementation plans. Distribute
> them by provider suitability and capacity. Keep the configured reserves.
> Continue independent work, batch genuine blockers and report test evidence.

The skill follows the active delegation and sharing policy. A shell invocation
directly dispatches approved work. **Running without arguments selects the
entire approved inbox.** Review project sharing rights and billing limits
before dispatch. Use only trusted plans and repositories. Remove secrets.

## A day's work

For a day covering three independent repositories, replace the example
paths below with actual Git roots. Use unique IDs per objective. Write the
file in drafts and move it when the batch is approved. See [plan syntax](INTAKE.md)
for ordinary Markdown, explicit paths and backlog entries.

```bash
cd "$state/plans"
cat > drafts/day.json <<'JSON'
[
  {"id":"checkout-expiry","project":"/work/store","priority":9,
   "objective":"Add regression tests for expired carts using existing fixtures.",
   "resources":["db:store-test"],"acceptance":"New test passes with the checkout suite."},
  {"id":"search-a11y","project":"/work/docs","size":"small",
   "objective":"Make search results keyboard accessible.",
   "acceptance":"Add a keyboard navigation test and run the docs build."},
  {"id":"csv-quoting","project":"/work/importer","size":"large",
   "objective":"Fix quoted newlines in CSV records without changing delimiters.",
   "acceptance":"Regression, malformed input and existing importer tests pass."}
]
JSON
# Review and approve these objectives and their constraints before moving.
mv -n drafts/day.json approved/
"$parallel" --dry-run
"$parallel" --all-approved --profile balanced --max-concurrent 3
```

The launcher stays in the foreground. Use a persistent terminal if desired.
In another terminal, set the same `parallel` variable and check progress.

```bash
"$parallel" --sessions
"$parallel" --status
"$parallel" --inspect csv-quoting
"$parallel" --report
```

For selected plans from a project root, use
`"$parallel" plan-a.md plan-b.md plans/release.json`. Supplying a directory
authorizes every supported plan file underneath, so use dedicated planning
directories. For ad hoc instructions write a Markdown task with acceptance
criteria and pass its path. Draft paths and marked draft entries are blocked.
The selection is finite. Only `--include-new` rescans for new approved IDs
during execution, until idle. Resumes use the saved selection.

## Configuration and allocation

Before upgrading, drain active turns. Back up the private config and remove
`agy` from providers, limits and reserve. Review affected affinity entries.
Submit a newly approved revision for pinned retired roles or legacy Team
assignments. Preserve existing worktrees and evidence. For config-only
changes on a drained session, `--session ID --resume --refresh-config`
resumes execution immediately. Review the selection before using it.

Edit `~/.local/state/hc-agents/parallel/config.json`. Settings are snapshotted
at admission. Unknown keys fail. Example for projects approved for both
providers, with a reserved Astra slot and sufficient headroom for Team

```json
{
  "providers": ["codex", "claude"],
  "limits": {"codex":4, "claude":3},
  "reserve": {"codex":1},
  "affinity": {"/work/docs":"claude"},
  "profile":"balanced",
  "disk_mb":8192, "memory_mb":4096,
  "timeout":5400, "idle":0, "repairs":1, "retries":1
}
```

- The default allowlist contains only Codex. Astra Medium analyzes every
  plan in a detached checkout, considers same-repository peers and infers
  missing criteria and reservations. Explicit criteria take precedence.
  This is a series of fresh turns under deterministic scheduling. There is
  no persistent executive chat. Explicit provider selects the implementer.
  Astra still receives the plan for analysis and by default for review.
  Automatic selection tries project affinity, Astra's recommendation, then
  allowed providers in order, subject to executable availability and capacity.
  It does not silently replace a pinned writer or reviewer.
- `profile` sets simultaneous plan slots across registered attempts.
  Conservative, balanced and high mean 1, 3 and 6. Set `concurrent` for a
  custom value. CLI precedence runs from `--max-concurrent` to `--profile`
  to config. Default family limits are 3 Codex, 1 Claude. Each
  admission checks its own snapshot against global occupancy. Use consistent
  limits across sessions. External interactive jobs are outside this count.
- `reserve` withholds session slots. These are administrative limits.
  The scheduler measures host available memory, free state-disk space and
  one-minute load. Set `max_load` to a positive integer to enforce a ceiling.
  Large jobs share one heavy-build reservation. Memory and disk thresholds
  are admission checks. They cannot impose hard runtime limits or predict
  build growth. GPU, subscription balances, context usage, tokens, external
  costs and historical model reliability are not measured. Use provider-side
  spend controls, disable paid overages and avoid API-key environments.
- Native Codex delegation is opt-in. Set `max_agents` from 1 to 5 and
  `depth` to 1 and allow a slot for each child plus the parent. The default
  is zero. Claude uses bounded single turns. Explicit
  `provider: team` requires hc and three free slots per family. Team runs
  its existing managed workflow inside the assigned worktree. A fresh
  reviewer checks successful implementations. Large Codex reviews request
  Extra High, others High. See [provider details](PROVIDERS.md).
- Set `poll`, `report_interval`, `timeout` and `idle` in seconds. Defaults
  are 1, 60, 3600 and 0. Idle checks use output file growth and are off by
  default since silent builds can be healthy. Timeout covers each turn.
  `retries` bounds automatic reattempts for lost prelaunch intent or
  unavailable analysis/review. `repairs` bounds review rejection cycles.
  A normal rejection sends findings back to the same writer for repair.
- `inbox` is absolute or relative to the state root. Use absolute project
  paths in shared inboxes. Keep state local and outside target repositories.

## Coordinator output

Parallel uses the [shared coordinator protocol](HC-AGENTS.md) for up to six requests per assignment. Results are redacted and paged at up to 32 KiB per page, with a hard 2 MiB capture limit. Request another page with `["page","1","2"]` for round 1, page 2. Each page uses one request. It reads the same snapshot without running the command again. Report any unexamined pages relevant to verification. When `source_partial` is true, the snapshot itself omits file content. Use a narrower read where possible and report any remaining gaps even after reviewing all pages.

## Ownership and verification

SQLite `registry.db` is authoritative for admitted plans, history, attempts,
sessions and unique reservations. Schema version 1 uses foreign keys,
WAL, FULL synchronization and immediate write transactions. Unsupported
versions refuse startup. Back up with SQLite's backup facility before any
future migration. Never copy only the main database of a running WAL store.
Source documents stay intact. Approval and draft directories are intake
only. A repeated ID and revision is skipped across sessions, including
failed or archived entries. Use the recorded session to resume. Submit
revised requirements as a new approved revision. Source and revision are
rechecked before each turn. Removing a file cannot recall an active turn.

Each launch reserves the plan, common Git directory, declared shared names
and capacity before starting a supervisor. Worktrees in one repository
serialize. Different repositories need matching resource declarations for
shared ports, build paths, migrations, services, GPUs and databases.
The scheduler prioritizes verification and repairs, then higher priority,
adding one point per five minutes queued since submission. Missing or cyclic
prerequisites block affected work. Dependencies are verification gates
within one selection. They do not copy upstream edits. If plan B needs A's
code, integrate A separately with authorization and approve B against the
updated base. Avoid putting such work in one automatic batch.

The supervisor inherits locks, records start, launches a fresh process group
and waits for adopted descendants. Its completion record is transactional.
Workspace checks cover HEAD, tracked changes, index diff and nonignored
untracked files. Reviewers see the source, original task, changed paths and
reported evidence. No changed files triggers an approval request. A reviewer
must supply evidence and cannot change the fingerprint. A passing review
remains a model assessment. No independent deterministic test runner parses
or executes arbitrary plan commands. Inspect evidence before integrating.

Each retained locked worktree lives in `sessions/ID/trees/PLAN`. The original
dirty checkout stays untouched. Uncommitted changes, ignored dependencies,
local untracked instructions and secrets are not copied. Commit relevant
instructions to the approved base or include constraints in the plan.
Worktrees share Git metadata and hooks. They do not isolate credentials,
ignored output, host services or the network. Use disposable services and
restricted accounts. Permission prompts, trust dialogs and provider denials
are never auto-approved. Same-user workers are trusted. Interactive sessions
and outside tools can bypass cooperative locks.

## Interruptions and troubleshooting

Select a session explicitly when multiple sessions exist. Replace ID and
PLAN with values from `--sessions` and `--status`.

```bash
"$parallel" --session ID --pause
"$parallel" --session ID --resume
"$parallel" --session ID --stop
"$parallel" --session ID --inspect PLAN
"$parallel" --session ID --report
"$parallel" --session ID --archive
```

- Pause, Ctrl+C and SIGTERM drain active turns before parking queued work.
  Stop drains and cancels pending work. A stopped session cannot resume.
  On coordinator loss use `--resume` with the saved ID. The coordinator
  lock rejects competing drivers. A surviving supervisor keeps ownership.
  Only confirmed completion advances the phase. A lost supervisor after
  launch or a timeout leaves uncertain work and its resources quarantined.
  Inspect private `logs/TOKEN`, processes, worktrees and, for Team, `hc ls`.
  Only after a human verifies all local and external activity has ended can
  `--session ID --resolve TOKEN` release those reservations and mark the
  attempt failed. Preserve the worktree and reconcile edits before resubmission.
- If all remaining work is blocked by another session, missing providers or
  resource limits, this batch reports the blockage and exits. Resolve the
  prerequisite before resuming. For a drained session use
  `--resume --refresh-config` to adopt revised settings. A normal resume
  retries permission and capacity blockers. Check for partial effects first.
  For changed objectives or approval requests, submit a revised plan.
- Check `reports/ID.md` after a run. Exit 0 means all selected new work
  completed or there was nothing new, 1 indicates outstanding work and
  2 indicates a command or infrastructure error. Reports and prompts may
  contain sensitive project information. `--prune-logs` removes collected
  turn directories older than `retention_days` (default 30). Archive updates
  completed states only. It leaves worktrees, original plans and evidence
  in place. Save and inspect changes before manually unlocking and removing
  worktrees with Git.
- For a consequential open decision, stop that assignment and explicitly
  request the existing Council with sanitized evidence. Its advisory report
  requires a separate decision. Parallel never treats plan text as consent.

## Development

Run `python3 -m unittest discover -v` from this directory. Tests use local
CLI doubles and disposable Git repositories. No live account validation is
implied. Extend intake formats in `parallel_intake.py`, model commands and
response validation in `parallel_provider.py`, budget mapping and admission
in `parallel_engine.py`, and schema migrations in `parallel_store.py`.
Keep locks and crash tests in place when changing the supervisor protocol.
