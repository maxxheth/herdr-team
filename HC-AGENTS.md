# Herdr team

From a trusted project directory, use the same shell environment and Herdr session you normally use. Keep `hc-agents`, `hc_team.py`, `hc_council.py`, `hc_health.py`, `hc_preflight.py` and `hc_issues.py` together. See [connectivity and incident recovery](HEALTH.md).

```bash
~/Scripts/herdr-team/hc-agents --status
~/Scripts/herdr-team/hc-agents --review
~/Scripts/herdr-team/hc-agents --auto "Fix the failing tests and explain the cause"
~/Scripts/herdr-team/hc-agents --lead codex "Implement the pagination change and test it"
~/Scripts/herdr-team/hc-agents --lead claude "Resolve the dependency cycle"
~/Scripts/herdr-team/hc-agents --lead agy "Add input validation and regression tests"
~/Scripts/herdr-team/hc-agents --swarm "Implement the independent changes in the project plan"
```

Managed jobs use fresh CLI processes on the same local hc server. They don't read your interactive conversations. Each provider receives project context and may receive the others' reports. Check that the project can be shared with all three providers. Start with `--review` on a Git project with changes. Read-only roles use Codex read-only, Claude restricted tools and plan mode, and AGY plan mode. Model instructions and plan modes are not operating system isolation.

Neon Medium plans from the request and a fixed list of project markers present at the root. The planner receives no file contents from this inventory. It runs in an empty directory with command, file, URL and MCP tools denied by session settings. It can request subsequent read-only investigations. A failed or invalid plan stops dispatch.

Neon Medium plans up to eight tasks and selects a lead unless specified. Up to eight parallel investigations run according to scope. Astra, Opus and Helium execute at Medium. Helium Extra High checks each successful task, with one High repair attempt. Independent Astra and Opus reviews run at High or Extra High. Neon Extra High reviews the combined result. A failed integrated review allows one correction cycle and fresh reviews. Standalone review never requests corrections. Inspect the test evidence before shipping.

The normal writer works in your current checkout. Swarm uses detached Git worktrees for independent tasks in a clean repository. Workers must mark new source files with `git add -N`. Conflicts, untracked files and changed base state stop integration. Successful patches are applied without committing. Changed worktrees are retained under the printed temporary directory. Inspect with `git worktree list` and save anything needed before temporary storage expires. Failures can leave edits in place. There is no automatic rollback.

Job prompts, logs, answers and the combined report are in the printed private temporary directory. These may contain sensitive project information. Check `hc ls --table` before retrying interrupted jobs. A terminal may still be running. A malformed result, permission problem or unavailable model stops the workflow. Check the job log and answer. The coordinator never automatically accepts trust dialogs.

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
