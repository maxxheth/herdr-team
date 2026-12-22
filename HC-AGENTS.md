# Herdr team

From a trusted project directory, use the same shell environment and Herdr session you normally use. Keep `hc-agents`, `hc_team.py`, `hc_forward.py`, `hc_capacity.py`, `hc_pressure.py`, `hc_probe.py`, `hc_council.py`, `hc_health.py`, `hc_preflight.py` and `hc_issues.py` together. See [connectivity and incident recovery](HEALTH.md).

```bash
~/Scripts/herdr-team/hc-agents --status
~/Scripts/herdr-team/hc-agents --review
~/Scripts/herdr-team/hc-agents --auto "Fix the failing tests and explain the cause"
~/Scripts/herdr-team/hc-agents --lead codex "Implement the pagination change and test it"
~/Scripts/herdr-team/hc-agents --lead claude "Resolve the dependency cycle"
~/Scripts/herdr-team/hc-agents --lead agy "Add input validation and regression tests"
~/Scripts/herdr-team/hc-agents --swarm "Implement the independent changes in the project plan"
```

Managed jobs use fresh CLI processes on the same local hc server. They don't read your interactive conversations. Each provider receives project context and may receive the others' reports. Check that the project can be shared with all three providers. Start with `--review` on a Git project with changes. Read-only roles use Codex read-only, Claude restricted tools and plan mode, and AGY session permissions. AGY 1.6.1 warns that disabling slash expansion disables the plan flag. Read-only AGY jobs keep expansion disabled, omit that flag, request the [default mode](https://antigravity.google/docs/permissions/) and explicitly deny writes, unsandboxed access and MCP. These CLI settings depend on provider enforcement and do not provide operating system isolation.

Neon Medium plans from the request and a fixed list of project markers present at the root. The planner receives no file contents from this inventory. It runs in an empty directory with command, file, URL and MCP tools denied by session settings. It can request subsequent read-only investigations. A failed or invalid plan stops dispatch.

Each Helium investigation starts in a private directory containing only `source.json`. The session allows reading that file and denies shell commands and URL tools. The coordinator supplies the snapshot inline when space permits. It uses fixed local Git queries for tracked paths, staged names and recent commit IDs. An unreadable Git index stops Helium investigation. In a directory outside Git, the coordinator samples up to 1,024 directory entries for eligible source files without Git metadata. The snapshot contains at most 64 KiB, including up to 16 ranked excerpts of current working files and byte comparisons with the index for small files. Selection samples up to 128 eligible files (in Git, from the first 512 KiB of index output) and reads the first 64 KiB per file. Hidden paths, symlinks, common credential patterns and selected generated files are excluded. These filters can miss secrets and relevant evidence. Only use projects approved for provider access.

The coordinator saves all investigation outcomes in private `probes.json`. A negative finding (`fail`) goes to the implementer as labeled evidence. A blocked investigation or operational error stops dispatch after all probes finish. The CLI lists each failed probe and its category. Inspect private records for details.

Neon Medium plans up to eight tasks and selects a lead unless specified. Up to eight parallel investigations run according to scope. Astra, Opus and Helium execute at Medium. Helium Extra High checks each successful task, with one High repair attempt. Independent Astra and Opus reviews run at High or Extra High. Neon Extra High reviews the combined result. A failed integrated review allows one correction cycle and fresh reviews. Standalone review never requests corrections. Inspect the test evidence before shipping.

The normal writer works in your current checkout. Swarm uses detached Git worktrees for independent tasks in a clean repository. Swarm writers return a `new_files` array with intended new relative paths. The coordinator checks them and runs `git add -N` in the isolated worktree. Conflicts, untracked files and changed base state stop integration. Successful patches are applied without committing. Changed worktrees are retained under the printed temporary directory. Inspect with `git worktree list` and save anything needed before temporary storage expires. Failures can leave edits in place. There is no automatic rollback.

Job prompts, logs, answers and the combined report are in the printed private temporary directory. These may contain sensitive project information. Check `hc ls --table` before retrying interrupted jobs. A terminal may still be running. A malformed result, permission problem or unavailable model stops the workflow. Check the job log and answer. The coordinator never automatically accepts trust dialogs.

## Coordinator command requests

Managed Team and [Parallel](PROVIDERS.md) workers send shell work to the coordinator. Codex launches disable shell and unified execution, Claude's tool list omits Bash, and AGY denies commands and unsandboxed execution. The planner and advisory Council cannot forward commands. A single-use Max approval never covers another provider turn. Interactive terminals and broadcasts have no forwarding protocol.

A worker can return one request in place of its final JSON object.

```json
{"command_request":{"argv":["rg","validate_input","src"],"cwd":".","purpose":"Find callers before editing","side_effects":"none"}}
```

The coordinator checks the request against the assigned worktree and phase, then starts a fresh turn of the same provider with the original assignment, requests, exit codes and sanitized output. Workers should finish independent work before requesting a command. Each follow-up can incur provider usage. Use the final answer to report any failed checks. A nonzero command exit can carry useful findings. A denied request, timeout or oversized result stops that assignment.

| Eligible roles | Supported requests |
|---|---|
| Investigators, analysts, reviewers and writers | `ls [path]`, `cat path [first_line]` (100 lines), literal `rg text [path]`, `git status --short`, `git ls-files`, `git log --oneline -5`, `git diff` (stat), `git diff --name-only`, `git diff path` |
| Write and repair only | Use `side_effects` of `sandbox` for `python3 -m unittest`, `python3 -m pytest`, `php -l file.php`, `make test` or `make lint` |
| Write and repair with an explicit operator grant | `make build` or `make deps`, using `sandbox` and a disposable writable copy |

For a separately approved build or dependency target, scope `HC_APPROVED_MAKE` to the launch process with the exact resolved worktree root, relative working directory and target, for example `{"root":"/srv/example","cwd":".","target":"build"}`. An approval for the original checkout does not apply to separate worktrees. No grant comes from a worker response or project file. The MCP launch environment omits this variable. Other commands need a separate decision. The coordinator never interprets a shell string.

### Dynamic command capacity

Team and Parallel processes sharing the same Linux home directory share one command queue. The primary coordinator has three execution slots. When all available slots are busy, three waiting requests or a two-second wait can activate another three slots. At most four coordinators handle 12 simultaneous commands in total. Each coordinator is a group of local execution slots. The requesting process launches the command and retains its own project data and authorization. Scaling starts no AI sessions or persistent services.

Additional capacity expires after 60 idle seconds. The scheduler checks expiry when admitting work. Before activating a group it checks CPU load, CPU affinity, available memory, available Linux pressure metrics and visible cgroup v2 limits. Expansion requires at least two CPUs, host load below 80% of the CPU count, and at least 1 GiB and 15% memory headroom. The ten-second CPU and memory stall averages must be below 20% and 10% respectively where available. If the required readings are unavailable, the primary slots can still run. These checks govern expansion and never cancel running work.

Investigations and analysis get priority. Other requests join that priority after five seconds. A request can queue for 60 seconds, then has 30 seconds to execute. Parallel's outer deadlines still apply. The limits remain three requests per assignment and 8 KiB of combined output per command.

The private `~/.local/state/hc-agents/commands/` directory holds lock files and idle timestamps. Do not delete it during a run. The next admission reclaims abandoned tickets without replaying commands. The coordinator claims each job round once in `command-N.json` before executing. A pending record after interruption requires reconciliation. Completed records show a request ID, coordinator number, slot, queue and execution times, exit status and sanitized output. Team follow-ups use `-rN` job suffixes. Parallel uses `resume-N` directories.

Local inspection requires Linux and `/usr/bin/python3`. Git and checks require working `/usr/bin/bwrap` with user namespaces. Git sees a read-only mount. Checks use system tools without network access on a filtered snapshot limited to 4,096 entries and 32 MiB. Hidden files, linked files, dependency directories and likely credentials can be absent. Missing dependencies, excluded fixtures and read-only files can change test results. Treat these checks as partial evidence. Output filtering cannot guarantee removal of every secret. Use only trusted projects suitable for the selected providers.

## Exceptional effort

Automatic jobs cap effort at xhigh. Ultra and Persistent are excluded. Only use Max for severe pervasive defects, exceptionally complex undocumented legacy systems or repeated lower-effort failures.

```bash
~/Scripts/herdr-team/hc-agents --lead codex "Describe the specific problem" --max-case exhausted
```

Choose codex or claude and one of severe-bugs, undocumented-legacy or exhausted. Planning and exploration use normal effort. Read the first implementation assignment and type the exact one-time challenge yourself to authorize that turn. A mismatch cancels. No saved approval, piped input, automatic retry at Max or inherited approval. Further tasks use normal effort. This local confirmation controls coordinator launches only. It does not authenticate the operator or govern other processes with terminal access.

## Interactive terminals

Without options the launcher starts or reuses interactive sessions. New Codex and Claude sessions use Astra Medium and Opus Medium. New AGY sessions request Orchestrator (Neon). In AGY use `/model` to confirm Neon Medium and Tab to choose Helium Medium on eligible accounts. Native Orchestrator ignores standalone effort flags. Existing sessions retain their settings.

`--send`, `--team` and `--read` use existing interactive terminals. These shortcuts do not run managed review or enforce provider effort settings. Keep the interactive agents idle during managed edits. Use `--status` for managed terminal names, requested models and effort. Use `hc attach NAME` to inspect an active job.

Run offline tests with `python3 -m unittest test_hc_team` from `~/Scripts/herdr-team`.

## Herdr Council of Experts

Explicitly invoke `$herdr-council-of-experts` in Codex or run one command from a project directory.

```bash
~/Scripts/herdr-team/hc-agents --herdr-council-of-experts plan 'Plan a no-downtime database migration with rollback criteria.'
~/Scripts/herdr-team/hc-agents --herdr-council-of-experts review 'Check concurrency assumptions and test coverage.' --evidence src/cache.py --evidence tests/test_cache.py
~/Scripts/herdr-team/hc-agents --herdr-council-of-experts assess 'Evaluate least privilege and failure isolation.' --evidence infra/policy.tf
```

GPT-6.3 Astra, Claude Fable 5.2 and Gemini 4 Neon give three independent opinions at Extra High. Ordinary automatic delegation, review and swarm jobs never select the council. For complex plans, Codex can recommend the council and proceed with the requested task without launching it.

The three CLIs start in separate empty directories. The advisory run takes no repository write lock. Use stable evidence files. Advisory inputs come from your question and optional selected evidence. No checkout, Git diff or conversation is added automatically. Supply redacted UTF-8 files within the project, up to 110,000 bytes total and under 120,000 bytes for each encoded prompt. Review the contents before sharing. Filename filters cannot detect all secrets. The runner sends the packet over stdin, restricts tools per provider and has no edit, repair or deployment stage. These restrictions do not constitute full OS isolation. Local CLI caches and private temporary job records may still be written.

The private `report.txt` preserves individual opinions. Exit zero signals three valid responses, even when they disagree or lack evidence. An unavailable member or invalid response makes the council incomplete. Check the private job directory and `hc ls --table` before considering another invocation. AGY transport failures preserve raw output in `agy-error.log`. Treat logs and provider responses as sensitive and untrusted.

### Read-only council research

For current vendor limits, pricing, versions or defaults, pass one `--research` per trusted public documentation host. Without it the panel stays evidence-only.

```bash
~/Scripts/herdr-team/hc-agents --herdr-council-of-experts review 'Verify the Lambda timeout and MySQL 8.4 I/O defaults.' --research docs.aws.amazon.com --research dev.mysql.com
```

Astra uses live search with a domain filter. Fable gets WebSearch and WebFetch with preapproved fetch domains. Neon gets domain-specific URL read permissions. Shell, file and MCP restrictions stay in place. Availability depends on the installed clients and account policies. These settings guide searches and URL reads, and do not guarantee network isolation. Searches can leave the provider. Use only public hostnames you trust including their subdomains, sanitize the question and evidence, and omit research for confidential material.

Each reviewer must supply an HTTPS source list. Missing, malformed or off-domain lists downgrade that opinion to `insufficient`. Review the cited pages before acting. The launcher checks URL syntax and hostnames only. It cannot attest that a page was fetched, is current or supports the claim.

### Exceptional council effort

For one exceptional opinion only, append `--max-member astra` or `--max-member fable` together with `--max-case severe-bugs`, `--max-case undocumented-legacy` or `--max-case exhausted`. The same narrow eligibility and personal sign-off rules above apply. Only the user may answer the fresh terminal challenge. Cancellation stops the whole run before dispatch. The other members stay at Extra High. The installed Neon catalog tops out at Extra High, so Neon Max is rejected.


### CLI compatibility

The command options were checked against Codex 0.178.0, Claude Code 2.1.348 and AGY 1.5.31. Astra uses read-only exec with the shell, apps, hooks and plugins disabled. Fable uses safe mode, an empty tool list by default and strict MCP configuration. Neon uses per-session deny rules and [one streaming JSON turn](https://antigravity.google/docs/cli/headless/). The pinned council ID `gemini-4-neon-xhigh` appears in `agy models`. The standard team selects the equivalent Neon level via `--effort xhigh` for final review. A local review confirmed the Neon stream format. CLI flag checks and mock tests do not establish account access to Fable or certify provider isolation.
