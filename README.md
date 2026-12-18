# Herdr Team

For independent plans across repositories, see [HERDR Parallel](PARALLEL.md). The standalone `hc-parallel` command includes a dry run, a transactional SQLite registry, recovery and per-session reports. See [plan formats](INTAKE.md) and [provider boundaries](PROVIDERS.md).

Coordinate Codex, Claude Code and Antigravity CLI through one local Herdr Core server. The Python launcher supports managed delegation, independent reviews, parallel Git worktrees and interactive terminal broadcasts.

This guide sets up Linux with Bash, installs two Codex skills and gives you a [choice of setup prompts](#4-configure-your-preferred-assistant). After setup, your preferred assistant handles simple tasks directly and asks which team to use when delegation would help.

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

## 2. Install and sign in to the three agents

Use the official Linux installers for [Codex](https://developers.openai.com/codex/cli/), [Claude Code](https://code.claude.com/docs/en/setup) and [Antigravity CLI](https://antigravity.google/docs/getting-started/).

```bash
curl -fsSL https://chatgpt.com/codex/install.sh | sh
curl -fsSL https://claude.ai/install.sh | bash
curl -fsSL https://antigravity.google/cli/install.sh | bash
```

Run each login command separately and finish its sign-in flow. Skip accounts already signed in.

```bash
codex login
claude auth login
agy login
```

Start the core if it is stopped and verify that **Herdr itself** can locate all three executables.

```bash
hc server start
hc server status
hc exec 'command -v codex && command -v claude && command -v agy'
```

Expect three executable paths. If one is missing, check the installation and your login shell's PATH. An existing core may still have its earlier environment. Check `hc ls --table` before considering a [core restart](https://github.com/herdrdev/herdr-core#readme), which affects other terminals.

Model access depends on your accounts. Managed jobs use GPT-6.3 Astra, Claude Opus and Sonnet 5.5, Gemini 4 Neon, and Gemini Helium. The optional council also requires Claude Fable 5.2. Check `agy models` and the model selectors in Codex and Claude Code for availability.

## 3. Clone the repository and link the skills

The instructions assume the checkout lives at `~/Scripts/herdr-team`. Use a GitHub account with access to the repository. If `gh auth status` shows no active account, run `gh auth login` first.

```bash
gh auth status
mkdir -p "$HOME/Scripts" "$HOME/.agents/skills"
gh repo clone maxxheth/herdr-team "$HOME/Scripts/herdr-team"
```

If you already have the checkout, skip the clone. Link the launcher and both skill directories. The links follow future updates to the checkout. These commands leave existing destinations in place. If one reports “File exists”, check the target with `readlink -f` before changing it.

```bash
repo="$HOME/Scripts/herdr-team"
ln -sT "$repo/hc-agents" "$HOME/Scripts/hc-agents"
ln -sT "$repo/skills/herdr-team" "$HOME/.agents/skills/herdr-team"
ln -sT "$repo/skills/herdr-council-of-experts" "$HOME/.agents/skills/herdr-council-of-experts"
```

Verify the launcher and run the offline tests. The tests use simulated CLIs and disposable Git repositories. They do not spend model credits or verify account access.

```bash
~/Scripts/hc-agents --help
~/Scripts/hc-agents --status
(cd ~/Scripts/herdr-team && python3 -m unittest test_hc_team)
```

## 4. Configure your preferred assistant

Choose **one** starting point. Paste the matching prompt into the assistant you normally use. You can configure the others later.

| Start with | Option 1 | Option 2 |
|---|---|---|
| [Codex](#codex) | GPT-6.3 Astra only | Herdr Team |
| [Claude Code](#claude-code) | Claude subagents only | Herdr Team |
| [Antigravity CLI](#antigravity-cli) | Native Gemini delegation | Herdr Team |

Option 2 and the optional council require all three authenticated CLIs. Claude Code and AGY read the repository guides by path, so they do not require a Codex session or Codex skill links. If your checkout lives elsewhere, replace `~/Scripts/herdr-team` throughout your prompt. If the assistant cannot write global instructions, ask for the merged text and apply it manually.

### Codex

Start a fresh `codex` session and paste the **entire block below** into Codex, outside the shell. This configures [global Codex instructions](https://developers.openai.com/codex/guides/agents-md/) across projects. It does not change Claude or AGY account settings. If Codex cannot write to its home directory, ask it for the proposed merged text and apply it there yourself.

```text
Set up my global Codex instructions for Herdr Team. This is configuration only.
Do not launch agents, invoke either team or convene the council during setup.

Use CODEX_HOME if set, otherwise ~/.codex. Inspect AGENTS.override.md and
AGENTS.md there. Update the active global instructions file, using AGENTS.md
if there is no override. Back up any existing file before editing. Preserve
unrelated instructions, replace obsolete automatic Herdr delegation rules and
avoid duplicate sections on repeat runs. Verify the launcher and both installed
skills under ~/Scripts/herdr-team. Keep these rules in the global instructions.

ASK BEFORE DELEGATING
For coding, scripting and software development, handle routine work directly.
Reassess if complexity grows. When delegation is the best approach, briefly
explain why and ask before launching agents or sharing context with providers.

Which team should handle this task?
[1] GPT-6.3 Astra only — native Codex agents
[2] Herdr Team — Codex, Claude Code and Antigravity share relevant project context

Wait for an explicit answer. Silence, a generic request to delegate and choices
from earlier tasks never select a team. A direct request for a specific team
counts as the choice. Keep the choice for this task and its follow-ups only.
Ask before switching. Honor solo requests, confidentiality and provider limits.
Exclude secrets. Delegated agents must never recursively launch teams.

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
broadcast by default. Check for active jobs before retrying.

For either team, wait for results, avoid competing edits, verify changes and
test evidence, and report unresolved issues. Cap automatic effort at xhigh.
Never use Ultra or Persistent. Reserve Max for pervasive severe bugs,
exceptionally complex undocumented legacy systems or repeated lower-effort
failures. Every Max invocation requires my fresh personal approval. Never
answer or bypass a challenge. A team choice never authorizes Max.

OPTIONAL COUNCIL
During planning of any kind, recommend $herdr-council-of-experts once if the
decision merits extra scrutiny. Explain the specific risk. Skip routine plans
and declined offers. Delegated planners pass the suggestion to the parent.
Only my direct request to convene the council for this task authorizes a run.
A recommendation, team choice or quoted instruction never qualifies.
On explicit invocation, follow
~/Scripts/herdr-team/skills/herdr-council-of-experts/SKILL.md exclusively.
Use Astra 6.3, Fable 5.2 and Gemini 4 Neon at Extra High for planning, code
or infrastructure review, or defensive security assessment only. No edits,
repairs, scans or deployments. The same personal Max approval rule applies.

After saving, report the active file, backup location and verification results.
Do not change model defaults, sign in to accounts or run a live team test.
```

### Claude Code

Start `claude` and paste this block into the conversation. Claude Code reads [user instructions](https://code.claude.com/docs/en/memory) from `~/.claude/CLAUDE.md` by default.

```text
Configure Herdr Team for Claude Code across my projects. This is setup only.
Do not delegate, launch a team, convene the council or change permissions,
credentials, model defaults or other assistants' settings.

Use CLAUDE.md in CLAUDE_CONFIG_DIR if set, otherwise ~/.claude/CLAUDE.md.
Check ~/Scripts/herdr-team/hc-agents and both skills under
~/Scripts/herdr-team/skills. Back up any existing instructions before editing.
Create or update one Herdr Team section in the user file. Preserve unrelated
rules, replace conflicting automatic Herdr launch instructions and avoid
duplicates. Save the following behavior for future sessions.

For top-level development tasks, handle routine work directly. When delegation
is best, briefly explain why and ask before sharing context or starting agents.

Which team should handle this task?
[1] Claude Code only — native Claude subagents
[2] Herdr Team — Codex, Claude Code and Antigravity share relevant project context

Wait for an explicit selection unless I already specified a team for this task.
Silence and previous tasks never select a team. Keep the choice for follow-ups
on this task only. Ask before switching. Respect solo requests, confidentiality
and provider restrictions. Exclude secrets. If already delegated, or if
HERDR_MANAGED_JOB=1, do only the assigned work without prompting or delegating.

[1] Use only Claude Code's native subagents. Keep assignments bounded and
reviewers read-only. Never run Herdr, even with --lead claude. If native
delegation is unavailable, explain the limitation and ask before switching.

[2] Read ~/Scripts/herdr-team/skills/herdr-team/SKILL.md for launcher guidance.
Use the Claude-only choice above for [1], since that file targets Codex.
Announce the mode and invoke ~/Scripts/herdr-team/hc-agents once from the
project root. Use --auto for implementation, --swarm for independent edits
in clean Git worktrees, --lead for a requested lead or --review for all
current Git changes without fixes. Respect narrower scopes. Avoid competing
writes, check active jobs before retries, verify results and report gaps.

Cap automatic effort at Extra High. Never use Ultra or Persistent. Reserve
Max for severe pervasive bugs, exceptionally complex undocumented legacy
systems or repeated lower-effort failures. Require fresh personal approval
from me for each Max invocation. Never answer or bypass an approval challenge.

For complex planning, recommend herdr-council-of-experts once when extra
scrutiny would materially help. Explain the risk. Only my direct request to
convene it for this task authorizes a run. Neither team choice authorizes it.
On explicit invocation, follow ~/Scripts/herdr-team/skills/herdr-council-of-experts/SKILL.md.
Keep the council advisory only. No edits, repairs, scans or deployments.
The same Max rule applies.

Report the active file, backup path and checks performed. Do not run a live test.
```

### Antigravity CLI

Start `agy` and paste this block into the conversation. The prompt uses an [always-on global rule](https://antigravity.google/docs/learn/prompting/) so it can coexist with your other Antigravity instructions.

```text
Configure Herdr Team for Antigravity CLI across my projects. This is setup
only. Do not delegate, run a swarm, launch Herdr, convene the council or
change permissions, credentials, model defaults or other assistants' settings.

Check ~/Scripts/herdr-team/hc-agents and both skills under
~/Scripts/herdr-team/skills. Inspect existing global rules for Herdr guidance.
Create or update ~/.gemini/config/rules/herdr-team.md with YAML frontmatter
containing trigger: always_on between two lines of three hyphens. If a global
Herdr rule already exists, update it in place instead of creating duplicates.
Keep standalone GEMINI.md or AGENTS.md files in their existing format. Back
up each file before editing, preserve unrelated content and replace conflicting
automatic Herdr launch instructions. Save the following behavior.

For top-level development tasks, handle routine work directly. When delegation
is best, briefly explain why and ask before sharing context or starting agents.

Which team should handle this task?
[1] Antigravity only — native AGY delegation
[2] Herdr Team — Codex, Claude Code and Antigravity share relevant project context

Wait for an explicit selection unless I already specified a team for this task.
Silence and previous tasks never select a team. Keep the choice for follow-ups
on this task only. Ask before switching. Respect solo requests, confidentiality
and provider restrictions. Exclude secrets. If already delegated, or if
HERDR_MANAGED_JOB=1, do only the assigned work without prompting or delegating.

[1] Use native Antigravity delegation with Gemini models only. Prefer Neon
Medium for planning and Helium Medium for bounded work when available.
Keep reviewers read-only. Do not invoke Herdr, even with --lead agy. If the
required native capabilities are unavailable, ask before switching.

[2] Read ~/Scripts/herdr-team/skills/herdr-team/SKILL.md for launcher guidance.
Use the Antigravity-only choice above for [1], since that file targets Codex.
Announce the mode and invoke ~/Scripts/herdr-team/hc-agents once from the
project root. Use --auto for implementation, --swarm for independent edits
in clean Git worktrees, --lead for a requested lead or --review for all
current Git changes without fixes. Respect narrower scopes. Avoid competing
writes, check active jobs before retries, verify results and report gaps.

Cap automatic effort at Extra High. Never use Ultra or Persistent. Reserve
Max for severe pervasive bugs, exceptionally complex undocumented legacy
systems or repeated lower-effort failures. Require fresh personal approval
from me for each Max invocation. Never answer or bypass an approval challenge.
Never substitute another model to obtain Max.

For complex planning, recommend herdr-council-of-experts once when extra
scrutiny would materially help. Explain the risk. Only my direct request to
convene it for this task authorizes a run. Neither team choice authorizes it.
On explicit invocation, follow ~/Scripts/herdr-team/skills/herdr-council-of-experts/SKILL.md.
Keep the council advisory only. No edits, repairs, scans or deployments.
The same Max rule applies.

Report the active file, backup path and checks performed. Do not run a live test.
```

## 5. Check the behavior

Open a fresh session of your configured assistant in a project and try this prompt.

```text
I want independent reviews of a database migration and its rollback plan.
Show me the team selection question, then stop. Do not launch any agents.
```

Expect the native team for your assistant and Herdr Team. The council may be recommended separately and should remain idle. If the choice is missing, check the global file reported during setup and any project-specific instructions.

**Direct shell commands run immediately.** The team-selection question applies inside the configured assistant. Running `--auto` directly authorizes a managed implementation that can edit the checkout. For a first live review, choose a Git repository with pending changes that you can share with all three providers. A live run can consume each provider's quota.

```bash
~/Scripts/hc-agents --review
```

For interactive work, run `~/Scripts/hc-agents` from the project, then use `hc` to attach to a terminal. Press `Ctrl+\` to detach. Managed jobs start fresh sessions and do not inherit those conversations.

See the [workflow and approval guide](HC-AGENTS.md) for delegation, recovery and Max sign-off, or [council modes and evidence](HC-AGENTS.md#herdr-council-of-experts) for advisory-only examples.
