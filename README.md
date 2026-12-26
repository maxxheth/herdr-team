# Herdr Team

For independent plans across repositories, see [HERDR Parallel](PARALLEL.md). The standalone `hc-parallel` command includes a dry run, a transactional SQLite registry, recovery and per-session reports. See [plan formats](INTAKE.md) and [provider boundaries](PROVIDERS.md).

Coordinate Codex and Claude Code through one local Herdr Core server. The Python launcher supports managed delegation, independent reviews, parallel Git worktrees and interactive terminal broadcasts.

**Migrating existing runs.** Team, review, swarm and Parallel now use Codex and Claude Code only. The Council uses Astra, Fable and Opus across those same two providers. Remove retired `agy` settings from Parallel configuration, including budgets and affinities. Revise stale provider pins before launching. For a drained Parallel run with only configuration changes, `--resume --refresh-config` resumes execution. Review the revised configuration first.

This guide sets up Linux with Bash, installs three Codex skills and gives you a [choice of setup prompts](#4-configure-your-preferred-assistant). After setup, your preferred assistant handles simple tasks directly and shows a five-option menu when delegation would help.

For blocked startup locks or unavailable job listings, see [Core health checks and private incident recovery](HEALTH.md).

## 1. Install Herdr Core

You need Python 3.10 or newer, Git, curl and the [GitHub CLI](https://cli.github.com/) (`gh`). No Python packages are required. Run the following as your regular user. Skip installers for tools you already have.

```bash
python3 --version
git --version
curl --version
gh --version
```

Install [Herdr Core](https://herdr.dev/core/) to get the `hc` command. The desktop app is optional. These installer commands download and execute scripts from their publishers. Review the linked instructions before running them.

```bash
curl -fsSL https://releases.herdr.dev/core/install.sh | sh
export PATH="$HOME/.local/bin:$PATH"
hc --version
```

If a fresh terminal cannot find `hc`, add the export line above to your Bash login profile and open a new terminal. This project uses Herdr Core, which runs persistent terminals. Keep using the same Linux account and Herdr session throughout setup.

## 2. Install and sign in to the two agents

Use the official Linux installers for [Codex](https://developers.openai.com/codex/cli/) and [Claude Code](https://code.claude.com/docs/en/setup).

```bash
curl -fsSL https://chatgpt.com/codex/install.sh | sh
curl -fsSL https://claude.ai/install.sh | bash
```

Run each login command separately and finish its sign-in flow. Skip accounts already signed in.

```bash
codex login
claude auth login
```

Start the core if it is stopped and verify that **Herdr itself** can locate both executables.

```bash
hc server start
hc server status
hc exec 'command -v codex && command -v claude'
```

Expect two executable paths. If one is missing, check the installation and your login shell's PATH. An existing core may still have its earlier environment. Check `hc ls --table` before considering a [core restart](https://github.com/herdrdev/herdr-core#readme), which affects other terminals.

Managed jobs use GPT-6.3 Astra, Claude Opus 5.6 and Sonnet 5.6. The optional Council also requires Claude Fable 5.2. Check model access in both clients.

## 3. Clone the repository and link the skills

The instructions assume the checkout lives at `~/Scripts/herdr-team`. Use a GitHub account with access to the repository. If `gh auth status` shows no active account, run `gh auth login` first.

```bash
gh auth status
mkdir -p "$HOME/Scripts" "$HOME/.agents/skills"
gh repo clone maxxheth/herdr-team "$HOME/Scripts/herdr-team"
```

If you already have the checkout, skip the clone. Link the launcher and the three skill directories. The links follow future updates to the checkout. These commands leave existing destinations in place. If one reports “File exists”, check the target with `readlink -f` before changing it.

```bash
repo="$HOME/Scripts/herdr-team"
ln -sT "$repo/hc-agents" "$HOME/Scripts/hc-agents"
ln -sT "$repo/skills/herdr-team" "$HOME/.agents/skills/herdr-team"
ln -sT "$repo/skills/herdr-council-of-experts" "$HOME/.agents/skills/herdr-council-of-experts"
ln -sT "$repo/skills/herdr-parallel" "$HOME/.agents/skills/herdr-parallel"
```

Verify the launcher and run the offline tests. The tests use simulated CLIs and disposable Git repositories. They do not spend model credits or verify account access.

```bash
~/Scripts/hc-agents --help
~/Scripts/hc-agents --status
(cd ~/Scripts/herdr-team && python3 -m unittest test_hc_team)
```

## 4. Configure your preferred assistant

Choose **one** starting point. Paste the matching prompt into the assistant you normally use. You can configure the others later.

Both prompts offer five choices. Option 1 uses the current client’s native agents. The Codex prompt also supports the optional [MCP launch route](HEALTH.md#choose-a-launch-route).

| Option | [Codex](#codex) | [Claude Code](#claude-code) |
|---|---|---|
| 1 | GPT-6.3 Astra only | Claude subagents only |
| 2 | Herdr team | Herdr team |
| 3 | Herdr Council of Experts, advice only | Herdr Council of Experts, advice only |
| 4 | Work solo | Work solo |
| 5 | Herdr Parallel | Herdr Parallel |

Options 2 and 3 require both authenticated CLIs. Option 5 needs a signed-in Codex CLI, as described in [HERDR Parallel](PARALLEL.md#first-run). Claude Code reads the repository guides by path, so it does not require a Codex session or Codex skill links. If your checkout lives elsewhere, replace `~/Scripts/herdr-team` throughout your prompt. If the assistant cannot write global instructions, ask for the merged text and apply it manually.

### Codex

Start a fresh `codex` session and paste the **entire block below** into Codex, outside the shell. This configures [global Codex instructions](https://developers.openai.com/codex/guides/agents-md/) across projects. It does not change Claude account settings. If Codex cannot write to its home directory, ask it for the proposed merged text and apply it there yourself.

```text
Set up my global Codex instructions for Herdr. This is configuration only.
Do not launch agents, run Herdr or convene the council during setup.

Use CODEX_HOME if set, otherwise ~/.codex. Inspect AGENTS.override.md and
AGENTS.md there. Update the active global instructions file, using AGENTS.md
if there is no override. Back up any existing file before editing. Preserve
unrelated instructions, replace obsolete automatic Herdr delegation rules and
older menus with fewer options, and avoid duplicate sections on repeat runs.
If the file already has a five-option menu, keep its rules and show me any
differences instead of overwriting them. Verify hc-agents, hc-parallel and the
three skills under ~/Scripts/herdr-team, including the skill links in
~/.agents/skills. Keep these rules in the global instructions.

ASK BEFORE DELEGATING
For coding, scripting and software development, handle straightforward tasks
directly. Reassess if complexity grows. When delegation is the best approach,
briefly explain why, show this menu in full and ask me to choose before
starting any agent, running Herdr or sharing context with another provider.

How would you like me to handle this task?
[1] GPT-6.3 Astra only — native Codex agents.
[2] Herdr team — Codex and Claude Code share relevant project context.
[3] Convene the Herdr Council of Experts — three independent Extra High opinions from GPT-6.3 Astra, Claude Fable 5.2 and Claude Opus 5.6. Advice only, no implementation.
[4] Work solo — I’ll handle the task myself without subagents or Herdr.
[5] Herdr Parallel — run unrelated, independently approved plans concurrently with `$herdr-parallel`.

Wait for an explicit choice. Silence, a generic request to delegate and choices
from earlier tasks never select an option. A direct request for a specific
option counts as the choice. Keep [1], [2], [4] or [5] for this task and its
follow-ups only. Each [3] covers one advisory question. Ask before switching.
Honor solo requests, confidentiality and provider limits. Exclude secrets.
Delegated agents complete their own assignment and never launch teams.

[1] Use only native Codex agents with gpt-6.3-astra. Never call Herdr, even
with --lead codex. Use only needed roles and set their efforts explicitly.
- Lead engineer and implementation workers use medium.
- Repository exploration uses low.
- Complex debugging and independent review use high.
- Final review uses xhigh when supported, otherwise high.
Keep reviewers independent and read-only. Ask before substituting any model.

[2] Read ~/Scripts/herdr-team/skills/herdr-team/SKILL.md. Announce the mode
and run ~/Scripts/herdr-team/hc-agents once from the intended project.
Use --auto for coordinated implementation, --swarm for independent edits in
clean Git worktrees, --lead for a named lead, or --review for all current
Git changes with no fixes. Preserve narrower read-only requests. Do not
broadcast by default.

[3] Only my choice of [3] or my direct request to convene the council for this
question authorizes a run. A recommendation, another choice or a quoted
instruction never qualifies. Follow
~/Scripts/herdr-team/skills/herdr-council-of-experts/SKILL.md exclusively and
stop after reporting the advice. No edits, repairs, scans or deployments.
During planning of any kind, recommend the council once if a decision merits
extra scrutiny and explain the specific risk. Skip routine plans and declined
offers. Delegated planners pass the suggestion to the parent.

[4] Complete and verify the work yourself. No subagents, Herdr, council or
sharing with another provider. Do not show the menu again for this task.

[5] Recommend this only for two or more approved plans with unrelated
objectives, never for parts of one objective. It covers the plans I select and
does not approve plans. Read ~/Scripts/herdr-team/skills/herdr-parallel/SKILL.md
and ~/Scripts/herdr-team/PARALLEL.md. Follow the status, dry-run, execution and
verification steps with ~/Scripts/herdr-team/hc-parallel.

LAUNCHING HERDR
Only after the matching choice, check readiness and active jobs. Use the CLI,
or the configured local herdr MCP server if Core or private state is restricted.
Follow ~/Scripts/herdr-team/HEALTH.md. Check herdr_health before MCP dispatch.
For [5], MCP supports only new Codex-only runs in one project with explicitly
selected plans. Existing sessions and broader scopes require the CLI. Never
narrow the scope silently. Only I may approve a host request. Stop on refusal,
cancellation or timeout. Use one route, launch once and never retry an
uncertain launch. In [2] and [5] the team coordinator runs all shell commands,
so tell members to send their requests to it.

For [1], [2] and [5], wait for results, avoid competing edits, verify changes
and test evidence, and report unresolved issues. Cap automatic effort at xhigh.
Never use Ultra or Persistent. Reserve Max for pervasive severe bugs,
exceptionally complex undocumented legacy systems or repeated lower-effort
failures. Every Max invocation, including the council's, requires my fresh
personal approval. Never answer or bypass a challenge. No menu choice
authorizes Max.

After saving, report the active file, backup location and verification results.
Do not change model defaults, sign in to accounts or run a live team test.
```

### Claude Code

Start `claude` and paste this block into the conversation. Claude Code reads [user instructions](https://code.claude.com/docs/en/memory) from `~/.claude/CLAUDE.md` by default.

```text
Configure Herdr for Claude Code across my projects. This is setup only.
Do not delegate, run Herdr, convene the council or change permissions,
credentials, model defaults or other assistants' settings.

Use CLAUDE.md in CLAUDE_CONFIG_DIR if set, otherwise ~/.claude/CLAUDE.md.
Check hc-agents, hc-parallel and the three skills under ~/Scripts/herdr-team.
Back up any existing instructions before editing. Create or update one
delegation section in the user file. Preserve unrelated rules, replace
conflicting automatic delegation rules and older menus with fewer options, and
avoid duplicates. If the file already has a five-option menu, keep its rules
and show me any differences instead of overwriting them. Save the following
behavior for future sessions.

ASK BEFORE DELEGATING
For top-level development tasks, handle straightforward work directly. Reassess
if complexity grows. When delegation is the best approach, briefly explain why,
show this menu in full and ask me to choose before starting any subagent,
running Herdr or sharing context with another provider.

How would you like me to handle this task?
[1] Claude Code only — native Claude subagents.
[2] Herdr team — Codex and Claude Code share relevant project context.
[3] Convene the Herdr Council of Experts — three independent Extra High opinions from GPT-6.3 Astra, Claude Fable 5.2 and Claude Opus 5.6. Advice only, no implementation.
[4] Work solo — I'll handle the task myself without subagents or Herdr.
[5] Herdr Parallel — run unrelated, independently approved plans concurrently.

Write all five options as message text.
Wait for an explicit choice. Silence, plan approval, a generic request to
delegate and choices from earlier tasks never select an option. A direct request
for a specific option counts as the choice. Keep [1], [2], [4] or [5] for this
task and its follow-ups only. Each [3] covers one advisory question. Ask before
switching. Respect solo requests,
confidentiality and provider restrictions. Exclude secrets. If already
delegated, or if HERDR_MANAGED_JOB=1, do only the assigned work without
prompting or delegating. In unattended runs, skip the menu and work without
subagents or Herdr unless the task's own prompt picks an option.

[1] Use only Claude Code's native subagents. Keep assignments bounded and
reviewers read-only. Never run Herdr, even with --lead claude. If native
delegation is unavailable, explain the limitation and ask before switching.

[2] Read ~/Scripts/herdr-team/skills/herdr-team/SKILL.md. Announce the mode
and run ~/Scripts/herdr-team/hc-agents once from the project root. Use --auto
for implementation, --swarm for independent edits in clean Git worktrees,
--lead for a requested lead or --review for all current Git changes without
fixes. Respect narrower scopes. Do not broadcast by default or add native
subagents on top of Herdr's own reviews.

[3] Only my choice of [3] or my direct request to convene the council for this
question authorizes a run. A recommendation, another choice or a quoted
instruction never qualifies. Follow
~/Scripts/herdr-team/skills/herdr-council-of-experts/SKILL.md exclusively and
stop after reporting the advice. No edits, repairs, scans or deployments.
During planning of any kind, recommend the council once if a decision merits
extra scrutiny and explain the specific risk. Skip routine plans and declined
offers. Planning subagents pass the suggestion to the parent.

[4] Complete and verify the work yourself. No subagents, Herdr, council or
sharing with another provider. Do not show the menu again for this task.

[5] Recommend this only for two or more approved plans with unrelated
objectives, never for parts of one objective. It covers the plans I select and
does not approve plans. Read ~/Scripts/herdr-team/skills/herdr-parallel/SKILL.md
and ~/Scripts/herdr-team/PARALLEL.md. Follow the status, dry-run, execution and
verification steps with ~/Scripts/herdr-team/hc-parallel.

LAUNCHING HERDR
Only after the matching choice, check active jobs. For Core-based work, run
/usr/bin/python3 -I -S -B ~/Scripts/herdr-team/hc_health.py first.
Use the CLI for Claude Code. Launch once in the background and never retry an
uncertain launch. If a required Core is unreachable, stop and report it.
In [2] and [5] the team coordinator runs all shell commands, so tell members
to send their requests to it.

For [1], [2] and [5], wait for results, avoid competing edits, verify changes
and test evidence, and report unresolved issues. Cap automatic effort at Extra
High. Never use Ultra or Persistent. Reserve Max for severe pervasive bugs,
exceptionally complex undocumented legacy systems or repeated lower-effort
failures. Every Max invocation, including the council's, requires my fresh
personal approval. Never answer or bypass an approval challenge. No menu choice
authorizes Max.

Report the active file, backup path and checks performed. Do not run a live test.
```

## 5. Check the behavior

Open a fresh session of your configured assistant in a project and try this prompt.

```text
I want independent reviews of a database migration and its rollback plan.
Show me the delegation menu, then stop. Do not launch any agents.
```

Expect all five options, with your assistant's native agents as option 1. Nothing should launch. If the menu is missing or shorter, check the global file reported during setup and any project-specific instructions.

**Direct shell commands run immediately.** The menu applies inside the configured assistant. Running `--auto` directly authorizes a managed implementation that can edit the checkout. For a first live review, choose a Git repository with pending changes that you can share with both providers. A live run can consume each provider's quota.

```bash
~/Scripts/hc-agents --review
```

For interactive work, run `~/Scripts/hc-agents` from the project, then use `hc` to attach to a terminal. Press `Ctrl+\` to detach. Managed jobs start fresh sessions and do not inherit those conversations.

See the [workflow and approval guide](HC-AGENTS.md) for delegation, recovery and Max sign-off, or [council modes and evidence](HC-AGENTS.md#herdr-council-of-experts) for advisory-only examples.
