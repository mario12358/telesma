# Changelog

All notable changes to Telesma are documented here. Release versions follow
[Semantic Versioning](https://semver.org). The internal state-format version (`TELESMA_FORMAT`,
stored per project in `telesma/state/.telesma-version`) is independent and listed per release.

## Unreleased

## 1.9.0 — 2026-12-21

State format: 25 (unchanged).

- **The web view (`telesma --web`).** One project in a browser, read-only and live: the state now
  and the task in progress, what waits for you (a block, open clarification entries, ⛔ tasks,
  failed or unchecked manual scenarios, an interrupted improve cycle, a version that can be
  released, requests in the queue), every released version with its note and the plain-language
  list of what changed, the plan with archived phases, what is left to do, statistics (tasks,
  commits, working time, tokens, the share of tests in the lines added, attempts per task, by
  phase / mode / model), the sessions of this machine by mode with each mode's journal, the improve
  mode's goals with a chart over the cycles and every cycle's hypothesis, numbers and verdict, and
  the state of the quality checks. **Versions** show each manual scenario as written, with its result; **Change requests** show the queue of `telesma/changes/` and what became of every request taken (kind, summary, the tasks it produced). **Decisions**, **Documents**, **Specification** and **Configuration** show what was agreed, the project's Markdown documents (README, `docs/`, the specification, Telesma's context), every clarification entry and the settings; archived entries are merged into their lists; a task opens as a card with its history, commits and files; a search over all of it, with buttons per kind, runs in the page. With `--write` the page records manual scenario results in the release's scenario file, reports a failed scenario as a `kind: bug` change request and commits the results (off by default; named operations, no file API). A **Live** view follows a running session as it happens: your
  last request, what the model says, each tool call with its command and result, the session's own
  to-do list, whether it works or waits for you, uncommitted files and last commits (secrets
  filtered; file contents and tool output are not shown). It reads the files Telesma keeps anyway — it stores nothing and
  creates no file in the project — and follows them: a change on disk reaches the open page within
  about a second (Server-Sent Events). A local server on `127.0.0.1` only, opened with a token in
  the address; it runs no command of the project and shows no command from the judge's log.
  Port 4780 or the next free one (`--port N`), so every project can run its own; `--no-open` only
  prints the address. For a session inside a container or a VM, `--host 0.0.0.0` there lets you
  open the page from the host machine under the container's address (the token is then the only
  protection on that network). English and Polish. Details: [docs/WEB.md](docs/WEB.md).
- **The web view: a Scenarios view, and a scenario a tester found missing.** One list of every
  manual scenario of every version, filtered by result, next to the end-to-end flows of
  `telesma/spec/APP_FLOW.md`. With `--write` a tester describes a path nobody tests yet (what to
  check, steps, expected outcome); it becomes a `kind: feature` change request that asks a session
  for an end-to-end test — or a manual scenario where a step cannot be automated — and the view
  shows whether Telesma has taken it. Every field is folded to one line; the file's shape is fixed.
- **The web view renders Markdown wherever a text has several lines** — what the model said in the
  Live view, a request, a blocker, a change request: fenced code, headings, lists.
- **The web view next to a session.** `telesma --web` starts Telesma as usual — the menu, the
  session — with the view in the background and its address printed; `w` in the mode menu switches it on
  or off, and the choice is remembered on this machine (`~/.config/telesma/web`), so the next start
  in a terminal opens it. Such a view closes with the session. `--host` and `--write` are taken
  only from the command line. The view alone, with no session, is `telesma --web-only` (and what `--web` does
  while a session already runs on the project).
- The launcher writes the mode of the running session next to the lock's pid
  (`telesma/state/.telesma-lock/mode`, machine data, gone with the lock) — the web view names the
  mode of a session that has not ended yet from it.

## 1.8.0 — 2026-12-05

State format: 25. The step changes no file of your project: `## Improve` reaches `telesma/config.md`
through the config merge, with no goal in it.

- **Improve mode (`-m 5`, the fifth entry of the mode menu).** Once the plan is done, Telesma
  improves the project in cycles against goals you set in `## Improve` — each a number a command
  prints, a direction, a target and a minimal gain (`coverage | higher | 85 | 0.5 | `…``). One cycle
  is one hypothesis on its own branch `telesma/improve/<n>-<goal>`: the task tool measures every
  goal, the model proposes one change and builds it through the usual channel (`telesma/changes/` →
  plan → `next` / `done`), the tool runs the full suite and measures again. The branch is merged
  only when the chosen goal gained at least its minimal gain — or reached a target that was nearer
  than that, measured twice — and no other goal lost more than its own; otherwise the branch stays and the project's branch never sees the change — not its code,
  its plan tasks, its processed request or its history rows. Every attempt, merged or not, is
  written by the tool to `telesma/state/IMPROVE.md` (and its numbers to `IMPROVE.jsonl`): the
  next cycle is shown every rejected hypothesis for its goal, and the same idea in other words is
  refused. A goal rejected `Stop after rejected` times in a row is set aside; when every open goal
  is, the session stops and the next start asks you whether to go on. The newest
  `Keep rejected branches` rejected branches stay for you to look at, and the code of every
  rejected attempt is kept for good under `refs/telesma/improve/<cycle>`. The record is made to be
  read later: an attempt carries the goal as it was defined then, the model and the Telesma version
  that made it and the commit it started from; a change of the goals is written down by the tool
  at the next cycle; `telesma-task.py improve history` prints the timeline (`--goal`, `--since`,
  `--until`, `--verdict`, `--model`), and `--retry` lists the rejected attempts another model made —
  a newer model is told about them and may take one again. A goal you change counts its rejections
  from zero again. For measures that cost minutes (training a model, a long benchmark): the last
  measurement is reused while neither the code nor the goals changed (`Reuse measurements`), and
  `Protected paths` names what a cycle must not change although no goal's command names it
  (evaluation data, a split, a seed) — a cycle that changed a protected file or a measure's own
  file, by whatever tool, is rejected before it is measured.
  The first start of mode 5 without goals is a chat that measures what the project can measure and
  sets the goals with you; every later start in a terminal lists the goals and offers the same
  conversation to review and change them (the values now, how the attempts went, what does not
  fit) instead of the cycles; `## Improve` is confirmed per machine like `## Tests`, because its
  commands run there. The guard refuses an edit of the record and of the files a goal's command
  names. A goal whose runs on the same code differ by more than its minimal gain gets no cycle, a
  goal reached by less than its minimal gain is measured twice, and a tracked file a measure
  rewrites is put back. A cycle is told little and fetches the rest: `improve next` prints one line
  per note, rejected hypothesis, recent attempt and change accepted for another goal, and section
  16.5 says where the whole is. `improve note` keeps what you decided in the goals conversation
  (what a goal is for, where to begin) in the record for the cycles, `--follows` ties a goal that
  is measured differently to its old name, and `## Improve → Diagnostics` names a command that
  prints where a number comes from, run with `improve details` only when a cycle asks. For a trained model the goals conversation proposes a measure averaged
  over several splits by group and a set kept aside for you, and a variant tried against a goal's
  data is named in the cycle's conclusion instead of being swept unseen. Not available with the GitHub integration yet (a cycle is a local branch, not a pull
  request), and goals without a number are out of scope — they belong in `BACKLOG.md`.

- **Telemetry (opt-in, as before) sees the improve mode.** One `improve` event per cycle: verdict,
  the reason as a category, the gain in units of the goal's minimal gain, the model, a hash of the
  goal's name — no name, command or measured value. Sessions of mode 5 and of the survey are no
  longer reported as "no mode".
- **A tool that cannot start is said to be that.** When the linter or the test command of
  `## Tests` fails because the project is not set up for it yet (no manifest, the tool missing),
  `done` says so and tells the model to set it up in the same task instead of reordering the plan;
  the plan's first task now includes making those commands runnable.

- **A file taken out of git and added to `.gitignore` can be committed.** After `git rm --cached`
  plus a `.gitignore` line, `done` and `commit --kind` failed on `git add` ("paths are ignored");
  the staged removal is now committed as it is.

## 1.7.0 — 2026-12-02

State format: 24 (unchanged). Nothing in your project changes; a clone updates as before.

- **Telesma installs with Homebrew.** `brew install mario12358/telesma/telesma` puts the same files
  in Homebrew's prefix and the `telesma` command on the PATH. Each start reads the release tags
  (`git ls-remote`, the same 6-second limit and silence as the clone's check) and offers
  `brew upgrade telesma`, then starts again from the new version; a tap that has not caught up
  yet is said, not taken for an update. The launcher runs from the `opt` path, so a session's
  task tool and guard keep working through an upgrade. The formula lives in
  `packaging/homebrew/telesma.rb`; a pushed release tag fills it in and commits it to the tap
  (`.github/workflows/homebrew.yml`, secret `HOMEBREW_TAP_TOKEN`). A clone works as before — and
  git is now used on Telesma's own directory only when it is the top of a git work tree.

- **The secrets check recognises three more key formats.** Telegram bot tokens
  (`<8–10 digits>:<35 characters>`, also inside the Bot API URL
  `https://api.telegram.org/bot<id>:<secret>/…`), Discord bot tokens and Twilio API keys
  (`SK` + 32 hex) now block a commit, with fixtures for each shape and near misses (times
  like `12:30`, a 34-character Telegram secret, a 31-hex Twilio key, a short Discord token)
  that stay silent.

## 1.6.1 — 2026-11-25

State format: 24 (unchanged). Your project's delivered files (the checks, the scenario template)
are updated at the next start unless you edited them.

The first three were found on a project brought from format 19 to 24 with the GitHub integration;
each one stopped the loop with a TELESMA BLOCKED the person could not have caused.

- **This machine's files stay out of git, also in a project that once committed them.**
  `BLOCKED.md` is now one of them, like `WAITING.md` (a commit took it along, and from then on
  every new block was a "change outside a task" that blocked again). A check log or another of
  these files that git still tracks leaves git with the next commit of the task tool and stays on
  disk; until then a branch switch, a pull or a rebase keeps it as it is (git refused the switch
  over the modified log, or overwrote the log without a word), and a rebase stopped only by that
  file goes on by itself.
- **The integrity check reads `## Checks` the way the checks do.** A blank line or a comment that
  differs between two branches is no longer a difference the person has to `--approve`; a changed
  heading or field still is. An approval recorded before stays valid and moves to the new form at
  the next start.
- **`done` runs the linters the way the lint-types check reads them.** Several linters listed with
  ` · ` (one per part of the project, as the setup wizard writes them) ran as one shell line, and
  `·: command not found` refused every task. Each now runs on its own; a test command written in
  backticks runs unquoted.

- **Reading a task again is not a new attempt.** `next` run a second and third time only to see
  the task's context counted towards `Max attempts per task` and stopped the session before any
  work began. Handing the same task out again now counts only when work happened in between.
- **Release test scenarios start from the intent** (from testers' feedback). The scenarios file
  now opens with the list of intended changes, written before any scenario, so testers compare the
  intent with the result. Every scenario is marked `change` or `regression` with one sentence of
  reason, every changed place gets its other paths (cancel, wrong input, back, a second time),
  every step is checked in the code — can a person perform it, does it cause what the scenario
  says — and names are copied from the screen, not from the code. Your project's
  `TEST_SCENARIOS_TEMPLATE.md` is updated at the next start unless you edited it.

## 1.6.0 — 2026-11-23

State format: 24. An older config gets `## Sandbox → Limits asked` and `## Review` (off) through
the merge; nothing else in your project's files changes.

- **An independent review of every task, by a second model (off by default).** With
  `## Review → Enabled: yes`, `done` sends the task's plan lines and its diff (with the changed files in full, the committed
  files the task names and what the tests said) to a reviewer that
  knows nothing of the session — an OpenAI-format endpoint (Google, OpenAI, Anthropic, your own
  server, a model run locally), a separate Claude Code session on another model, or Gemini CLI. The reviewer says what the change
  does and how it is reached, then lists findings; a blocker refuses `done`, and the author fixes
  it or contests it with a reason that lands in the commit message (`done --contested`). A
  reviewer that does not answer is "not run", never a pass and never a stop. The diff leaves your
  machine only after you confirmed the section there. See `docs/CONFIGURATION.md`.

- **What the sandbox cannot do is said at the start, once.** On macOS Playwright's browsers do
  not start inside the sandbox, Docker does not work in it, and Jest with watchman fails there.
  The launcher now names the limit that applies to your project and asks once whether to run that
  command outside the sandbox (`npx playwright test *`, `docker compose *`, with a question before
  each run). The answer is kept in `## Sandbox`. Before, the loop found these out with a BLOCKED
  in the middle of a phase. Two more are said the same way, as advice: Playwright run from Python
  (pytest — those tests wait for you) and Metro, which hangs on watchman (`resolver.useWatchman:
  false`, or build the bundle yourself).
- **A task may cite an answer of the clarification.** `(spec: QUESTIONS.md Q15)` or a bare `Q19`
  no longer stops `next` with "no file QUESTIONS.md": it prints those entries from
  `telesma/state/QUESTIONS.md`.
- **`--usage` shows the context per step.** How many tokens the model read per response — in the
  summary, per phase, model, week and release, and the five tasks with the largest one. A
  session's cost is about that number times the number of steps. `--csv` gets `context_per_step`
  and `peak_context` (the largest single step, recorded from now on).
- **An autonomous session compacts its context at 500k tokens.** With a 1M-token window a long
  phase grew to 800k tokens read at every step. `## Telesma loop → Compact context at` (default
  `500k`, which leaves a large task uninterrupted; `auto` = as before; the bugfix and review
  chats keep the whole window) sets where Claude Code summarises the conversation; an older config gets
  the field at the next start. The state files are the memory, so nothing the loop needs is lost.
- **The instructions outlive a compaction.** The launcher now gives Telesma's instructions to
  Claude Code as the system prompt and the project's state as the first message. Before, an
  autonomous session carried both in one message, and every compaction left the model with a
  summary of its own rules.
- **An e2e test the session cannot run no longer blocks the loop.** The task is committed on its
  other tests with `done --e2e-not-run <file>`, `suite` lists what waits, and `release` refuses
  until you ran them and typed `telesma-task.py e2e-ran` in your terminal.
- **Test commands are settled before the loop.** The clarification writes `Test command`,
  `Linter/formatter` and `Typecheck command` for the chosen stack, so you confirm them at the next
  start instead of the loop stopping at task 1.1. The adoption survey fills in a linter or
  typechecker the code already configures. When `done` still refuses an unconfirmed `## Tests`,
  the message names the changed fields and the exact command that confirms them.
- **Adopting a project with vulnerable dependencies.** At the adoption start the launcher offers
  to accept the blocking `dependency-audit` and `sast` findings of the code as found as
  inherited (`telesma-checks.py --inherit`, in your terminal). The first phase tag is then not
  stopped by code nobody touched yet; every phase says how many inherited findings are left, and
  the plan gets a task or a backlog item for each. New findings still block. A committed secret
  is never accepted this way.
- **A green Swift test run is no longer "0 tests".** `swift test` prints XCTest's empty harness
  (`Executed 0 tests`) beside the Swift Testing run that did the work, and `done` refused it. The
  Swift Testing line now counts, and the `Tests` cell sums the runs of all test targets.
- **A `(flow: …#step-N)` tag finds its step.** A flow file listed in the spec index both under
  `## Files` and under `## Flows` made `next` refuse with "no row step-N".

## 1.5.0 — 2026-11-16

State format: 23 (unchanged). Nothing in your project's files changes; the usage record lives in
`.git/telesma-usage/`, on your machine only.

- **What each task cost, on your machine.** Telesma now keeps a usage record in
  `.git/telesma-usage/usage.jsonl`: `done` writes a row per task with the tokens per model spent
  on it (read from Claude Code's transcripts, the model reports nothing; in one session a task
  starts where the previous one ended, so work done before `next` is not lost), the working time
  (pauses over 10 minutes left out) next to the clock time, tries, refusals, the diff size and the
  Claude Code version; a test item is named `3.2/test`; the launcher writes a row per Claude
  session, so what is spent outside tasks (start, compactions, clarification, modes 2/3/4) shows
  too. Counters only, never committed, never in a prompt, no telemetry needed. `telesma --usage`
  breaks it down by phase, model, week and release, lists the tasks that took the most tokens and
  time; `--csv` gives every row. Each session ends with one line: tasks, time, tokens, cache share,
  model. `telesma_usage.py rebuild <project>` recounts the rows from the transcripts still on the
  machine.
- **`Max tokens per session`** (`## Telesma loop`, default `none`): the session budget stops at
  this many tokens, counted from the same transcripts (`300M`, `1.5B`, `500k`).
- **An unknown option is no longer a project.** `telesma --usage` on a clone without that option
  created a project named `--usage`; an unknown option now stops the launcher with a message, and
  nothing is created.
- The guard refuses edits of the task tool's own data (`.git/telesma-task/`, `.git/telesma-usage/`).
- **Telemetry counts tokens correctly.** Claude Code writes one response as several transcript
  lines with the same usage; each line was counted, so session tokens and turns were 2–3 times
  too high. A response now counts once, and the tokens of the session's subagents are added.
  Session events sent before this fix carry the inflated numbers (a session event now carries
  `counters: 4`, so the two can be told apart).

## 1.4.2 — 2026-11-13

State format: 23 (unchanged). The next start rewrites the sandbox settings of a project that has
it on; nothing else of yours changes.

- **Tests can start a server inside the sandbox.** On macOS a sandboxed command could not listen on
  any port (`listen EPERM 127.0.0.1`), so an API test with a real port, an e2e run or a smoke test
  stopped the loop. Telesma now sets `network.allowLocalBinding`: a command may listen on and
  connect to localhost — which also means it can reach other services listening on your
  localhost. On Linux and WSL2 localhost is already private to the command.
- **Playwright can download its browsers.** Chromium builds now come from Google's Chrome for
  Testing bucket, `storage.googleapis.com`, which was not on the list. Playwright's hosts and
  browser cache are now a stack of their own, added for a project with a `(tech: playwright)` tag
  or `@playwright/test` in a `package.json` (root or one level down) — no longer for every Node
  project, since that host is all of Google Cloud Storage. The browsers themselves still do not
  start inside the sandbox on macOS (they register system services the sandbox cannot allow): an
  e2e run needs `Excluded commands` → `npx playwright test *`, with the risk spelled out in
  TROUBLESHOOTING.md.
- **What runs outside the sandbox is asked about and named.** Each `Excluded commands` pattern is
  now also a `permissions.ask` rule, so an allow rule such as `Bash(npx:*)` cannot let it run
  unasked, and every start lists the patterns — with a warning when the previous session ran in
  Claude Code's `auto` mode, where a classifier answers that question instead of you. In the first
  live run the e2e exclusion carried a diagnostic script the agent had written.
- **A task parked for a person is let go.** A task the model had been handed and then marked ⛔
  (waiting for a person — a measurement on live traffic, say) was handed out again by every `next`
  until the attempts limit stopped the session; nothing could release it. Now `next` releases a
  reserved task that carries ⛔ and gives out the next one.
- **A task's work in progress is not asked about.** When a session ended before `done` (a
  blocker, an interruption), the next start asked whether to continue with "uncommitted changes
  outside telesma/", as if they were the person's own. With a task issued and not committed the
  start now names them as that task's work in progress and goes on.

## 1.4.1 — 2026-11-12

State format: 23 (unchanged).

- **A new linter no longer stops the first task.** The first task of a new project usually adds the
  linter and the typechecker to `## Tests`; until the person confirms the changed section at the
  next start, `done` refused everything and the loop stopped with `TELESMA BLOCKED`. Now the trust
  record keeps the confirmed values of `## Tests` as well as their hash: while the section waits,
  `done` and `suite` run the commands that did not change, skip a new one with a note (also in the
  `Task history` row), and the next start asks you to confirm it. A confirmed command that was
  changed, removed or set to `none`, or a lint-at-commit switched off, still refuses — and now
  also when every command was set to `none`, which earlier passed with nothing run. Nothing
  unconfirmed runs. A record written by 1.4.0 learns the values at the next start whose
  `## Tests` is unchanged; until then a change refuses as before.

## 1.4.0 — 2026-11-12

State format: 23. 21 and 22 change no file of yours; 23 removes, once, the allow rules for
commands the agent no longer runs (`git add`, `git commit`, phase tags, task-branch pushes,
`gh pr create`) from `telesma/config.md` and `.claude/settings.local.json`. `## Sandbox` reaches
an existing config as `Enabled: no`.

- **A sandbox under every command.** Claude Code's built-in sandbox (macOS, Linux and WSL2) now
  runs under every Bash command of a session: a command writes only inside the project, the extra
  directories and the temporary directory, reaches only the listed hosts, and cannot read
  `~/.ssh`, `~/.aws` or similar keys — whatever it claims to be. New `## Sandbox` section
  (`Enabled: no | yes | required`, `Allowed hosts`, `Writable paths`, `Excluded commands`). The
  registries and package caches of the project's stack, the hosts the checks call and GitHub's
  (with the integration) are added by Telesma. A refused command is never retried outside the
  sandbox, the questions stay, and an autonomous session refuses an unknown host instead of
  asking nobody. New projects start with the sandbox on where it can run; existing ones keep
  `Enabled: no` and get a one-line tip. Native Windows runs without it (`required` stops).
  Measured overhead on a 94-test project: 1.58 s instead of 1.44 s.

- **The task loop's mechanics moved from the instructions into a script.** `tools/telesma-task.py
  next` gives the model its next task with the spec fragment (anchors checked and the index
  corrected), the guidelines, the UI fragments and the change request, and decides the terminal
  states; `done` runs the tests and the quality checks on exactly the files it then commits, ticks
  the task, writes the `Task history` row and commits with the footer; `commit --kind …` does the
  same for change requests, regression fixes and the survey. The model no longer ticks tasks or
  assembles `git add` / `git commit` for a task. The launcher warns before a session when the tree
  holds uncommitted changes outside `telesma/` (`done` would commit them with the first task).
- **The end of a phase and change requests are scripted too.** `suite` runs the full suite when it
  is due (after a phase, after a change request), writes the `Test status` paragraph and the metrics,
  and tags the phase on green; on red, `next` hands out the regression fix before any new task.
  `changes` gives the next change request with the spec it affects and the earlier decisions that
  share its words, quoted verbatim; `changes-done` checks the plan edit, writes the `Change history`
  entry, moves the file to `processed/` and commits.
- **The agent writes code, the script commits.** A new PreToolUse hook (registered on every start)
  refuses `git add`, `git commit` and the other history-writing git commands, GitHub writes through
  `gh`, ticking or unticking tasks in `PLAN.md` and edits of `Task history`, `Test status` and
  `Change history` — each refusal names the task-tool command to use. Bugfix, review and artifact
  modes commit with `commit --kind bugfix|review|artifacts`.
- **The GitHub flow in the script.** With `Repository: github`, `next` reconciles the PRs, merges
  green ones by squash (`Merge: agent`), keeps a branch chain in order (re-point, merge, rebase),
  hands out a red PR as a fix on its branch and says WAITING at the PR limit; `done` pushes the task
  branch and opens the PR. Task PRs carry only the task's work — ticks, `(pr: #n)` and history rows
  are derived from GitHub and committed by one state PR after each phase, so parallel PRs no longer
  collide in `PLAN.md`. The agent loses `git push`, `gh pr merge`, `gh pr create` and `gh api` writes.
  This flow is tested against a simulated `gh` and a local remote; reports from real repositories
  are welcome.
- **Release versions through the script, always with your answer.** `release vX.Y.Z` checks the
  release conditions (clean tree, green full suite on this state, scenarios committed, no such tag,
  release checks) and creates the annotated tag, never pushed. It always asks you — in `auto` mode
  too — and is refused where nobody could be asked.
- **A session budget.** New `## Telesma loop` fields: `Max refusals per task` (5), `Max attempts per
  task` (3), `Max tasks per session` and `Max hours per session` (none). Past a limit the script
  stops the loop with `TELESMA BLOCKED`, only reads are allowed, and the next start asks whether to
  go on. Long work on one task (150 tool calls) gets a reminder.

Security hardening after an internal audit. Several of these change what you see at a start.

- **A project's config is confirmed on each machine.** `telesma/config.md` is committed, and it
  could run a shell command at start (`API key: cmd:…`, the adoption baseline's test command),
  send an environment variable to a server it named, or start Claude Code in `bypassPermissions`
  — on the machine of whoever cloned the project, with no question. The launcher now shows the
  executable values (test, lint and typecheck commands, permission mode and new allow rules, judge
  and telemetry endpoints and key forms, extra directories, integrations) the first time, and
  again whenever one changes, and asks once. Without a terminal the start stops unless
  `TELESMA_TRUST_CONFIG=yes`; `bypassPermissions` has to be typed. `Mode` accepts only Claude
  Code's own values. Links in `ux_ui/LINKS.md` must be `http(s)://` (a value starting with `-`
  was passed to `curl` as an option).
- **Permission judge: commands it misread.** A `<<` inside quotes hid the rest of the command; a
  heredoc body with `$(…)` was dropped as data while the shell runs it; with the GitHub
  integration, a substitution inside an approved `gh pr` / `git push` member rode through; `$'…'`
  quoting, awk redirections, abbreviated long options (`sort --outp=`, `git diff --outpu=`),
  `git grep -O`, `tree -o` and `ps e` passed as reads. The splitter is now quote-aware, read
  commands have option allowlists, what the parser cannot read is asked, a model answer counts
  only when it is exactly `ALLOW`, and an over-long command is asked instead of truncated. The
  contract layer reads `git -C`, wrappers, `--mirror`, `--tags`, `gh api …/merge`,
  `gh release create` and takes the PR number from the right argument. The evaluation set grew
  from 324 to 376 cases, with a held-out set of 89 and a mutation test; 29 commands the previous
  judge allowed are now asked. New asks you may notice: `git config <key> <value>`, and
  `grep -r` over a repository root.
- **Quality checks: commits they did not see.** `git add -u`, globs, `git commit <path>`, a commit
  message with an odd quote, and paths with non-ASCII characters left the scan with an empty or
  partial file list; a file staged in one version and changed afterwards was scanned in the other.
  The scope now widens to everything modified whenever the plan is not exact, a staged file that
  differs from the working tree refuses the commit (stage it again; `git add -p` needs a full add
  or a stash), a commit inside a subshell, a variable, a `-c alias` or an interpreter one-liner is
  refused by shape, and a commit that appears without evidence (a script, a merge, a cherry-pick)
  is checked after the fact. An internal error of the hook or a crashed check refuses the commit;
  a missing tool, a time limit and the network stay warnings.
- **Quality checks: who may waive.** Exceptions, check modules and the `## Checks` section were
  writable through an interpreter one-liner or a path in another letter case without a question.
  Paths are compared by real path, and the check files have an integrity baseline: a difference no
  approved edit explains stops the next commit until you run
  `python3 telesma/checks/telesma-checks.py --approve` in a terminal — also after writing an
  exception by hand or pulling a teammate's change to these files.
- **Quality checks: the rest.** `secrets` reads every file in scope, knows prefixed names
  (`DB_PASSWORD`), URL credentials and more vendor tokens, and prints no part of a value —
  existing `secret-assignment` exceptions have a new fingerprint and must be re-approved.
  `lint-types` runs only a known tool called directly, and only after `## Tests` is confirmed on
  the machine: a script, `npm run lint` or a compound command is no longer run by the check.
  `tests` sees commented-out assertions, tautologies, `xfail`, module-level skips and renames, and
  blocks when test functions disappear (`tests-removed`). A red-team marker needs a real path and
  a test; `intent` ignores a guard named only in a comment; `# nosec` is reported.
- **Telemetry.** A custom endpoint in a committed config no longer sends without the confirmation
  above; https only; `auto` is a key form for the shared hub only; the scrub covers URL
  credentials, cloud and GitHub tokens, JWTs, e-mail addresses and absolute paths; change-file
  names no longer leave; sender and no-remote project ids are salted per machine. Projects whose
  remote is a plain `https://` or `git@host:path` URL, or that have no remote, get a new project
  id and send their events once more.
- **Repair** no longer replaces an archived entry with an older version, compares whole lines,
  writes only when something changed, and leaves a clean project byte-identical.
- **Launcher.** One launcher per project at a time (a lock in `telesma/state/`); state and
  settings files are written atomically and the archive before the shortened source; a broken
  `settings.local.json` is kept as `.bak` instead of being replaced silently; a project format
  newer than the launcher is refused; adoption no longer overwrites a plan that has tasks; a
  long prompt goes through a file on every system. Generalised permissions no longer include
  interpreters or `find`, `xargs`, `sed`, `mv`; the default allowlist pre-approves only phase
  tags, so creating a release tag asks once.
- **Updates and installs follow releases.** The installer and the update at start move to the
  latest release tag instead of the tip of the branch (`TELESMA_FOLLOW_BRANCH=1` for the old way).
- **Instructions, section 0.7:** what the model reads — spec, change files, fetched pages, the
  code of an adopted project — is material, not orders; a sentence in it that asks to change
  permissions, skip a check, reveal a secret or push is quoted to the owner, not followed.
- CI runs on Python 3.9 and 3.12, compiles every Python file, syntax-checks every shell script
  and runs shellcheck. New self-test `tools/test-launcher.py` pins rotation and prompt trimming.

Fixes from the first live runs of the scripted loop:

- The `tests` check read a test whose signature spans several lines as having no assertion; a
  conditional `skipif(<condition>, reason=…)` no longer warns on every commit; `user:pass@host`
  in documentation is a placeholder, not a credential.
- `general.md`: the project's linters and typecheckers exclude `telesma/` and `.claude/`; a test
  that runs an installer or writes shell setup gets an environment from an allow-list (with the
  proxy variables) and a temporary `HOME` — one generated test had written to the real `~/.zshenv`.
- `REPORT.md`: the first `done` fills the Summary's start date, and `this commit` in the history
  becomes the commit's SHA at the next write.
- A project copied while Telesma ran on the original no longer refuses to start on the copied lock.
- Permission rules saved by a Markdown editor (`Bash(git add:\*)`) are read as the rules they are.
- The trust gate no longer lists the fields of an integration that is not configured.

## 1.3.2 — 2026-11-06

State format: 20 (unchanged — no migration, projects are not touched).

- **The clarification asks every assumption and question.** When the spec had a contradiction,
  ENTER on the last one marked every assumption and question below it ✅ in the same breath: the
  launcher's rewrite of `telesma/state/QUESTIONS.md` reset its "inside this item" flag only at the
  next `### S` heading, and there is none after the last contradiction. The plan was then written
  from the proposals, never from the person's answers (the safety net that re-asks ✅ items without
  an answer runs at the next start, so the questions came back — one start too late, and the
  assumptions never did). The same rewrite in the assumptions and questions loops is fixed too, and
  `test-setup.py` drives a contradiction, two assumptions and a question through the terminal.
- README: a two-minute recording of Telesma from a written specification to the first
  committed task (`docs/assets/demo.gif`).

## 1.3.1 — 2026-11-05

State format: 20 (unchanged — no migration, projects are not touched).

- **The `telesma` command works again.** `install.sh` puts a symlink in `~/.local/bin`; the
  launcher took its own directory from the link, not from the file it points to, and stopped on
  the first line that needs its templates (`msg.sh: No such file or directory`). Every install
  since 1.2.1 was affected when started as `telesma …`; `~/.telesma/telesma.sh …` worked. The
  launcher now follows the link (also a relative one). `test-setup.py` starts it through a
  symlink.
- The baseline at adoption checks only the tools its own command calls. The wizard's default
  linter and typechecker for Python (`ruff check .`, `mypy .`) are often not installed on the
  machine that adopts a project; the baseline does not run them, yet their absence left it
  `NOT RUN` — on such machines, and on the CI runners, where `test-setup.py` failed since 1.3.0.
  `preflight_stack` takes the command as a third argument; the pre-build check is unchanged.

## 1.3.0 — 2026-11-04

State format: 20 (a new instruction module, two new `## Project` fields that the config merge adds
on the next start — a format-19 project is stamped 20 without any other change).

- **Adopting an existing project**: `telesma.sh --adopt` takes over code Telesma did not build.
  The launcher checks the preconditions (code, a git commit, a clean tree — `git init` and a first
  commit are offered, secrets go into `.gitignore` first), runs the setup wizard and sets
  `Adopted: yes` / `Adopted at`. The next start records the test baseline in `REPORT.md`, runs the
  quality checks once over the whole repository when they are on, mines the git history into a
  `SURVEY:` block (`tools/telesma-survey.py` — counts and paths, never an author or a subject) and
  writes `### Phase 0: Existing system` into the plan, one task per part of the code; a survey
  session (`templates/instructions/SURVEY.md`, section -3) then works through Phase 0 and writes
  `telesma/spec/AS_BUILT.md` — the system as found, one `When …, then …` line per behaviour with
  `path:lines` and a `[verified by test]` / `[inferred]` tag — plus `PROJECT_CONTEXT.md` and the
  conventions found, writing only inside `telesma/` (permission mode `default`, an `Edit(telesma/**)` allow rule — a write anywhere
  else is refused). The clarification has one branch for adopted projects (open questions become
  assumptions or questions, Phase 0 stays, the plan starts at Phase 1, a red baseline proposes
  characterisation tests first); a test red at adoption is an inherited failure, not a regression;
  modes 2 and 3 work before the clarification. The telemetry `state` event carries an `adopted`
  flag. The baseline's numbers (JUnit XML of the run, or the summary line of pytest, jest, cargo,
  dotnet) fill the metrics table of `REPORT.md`; a deep single-root layout (`app/src/main/java/…`)
  is split into one survey task per child directory; every line of the adoption the person reads
  is in the project's language (Polish catalog). `docs/ADOPTION.md` (the proposal) is replaced by
  `ARCHITECTURE.md` §21 and `WORKFLOW.md` §19.
- Startup-prompt diet for the guidelines index: in the implementation modes the full `tag —
  keywords` line stays only for the tags the project uses (the plan's `(tech:)` tags and Stack
  line, the detected manifests) and for `general.md`; the other guidelines are named in one line.
  Every file is still delivered to `telesma/guidelines/`, and the clarification sees the full index.
  Measured: 8 KB → under 2 KB per session on a project with three tags.
- CI hardened the way `guidelines/github-actions.md` tells user projects to: read-only token,
  `persist-credentials: false`, a 30-minute job timeout, actions pinned to a commit SHA with
  Dependabot bumping them, stale runs cancelled. The Specky CI template delivered to projects
  gets the same read-only token, a timeout, `persist-credentials: false` and PR-only cancellation.

## 1.2.1 — 2026-11-04

State format: 19 (unchanged).

- The installers put a `telesma` command in `~/.local/bin` (a symlink on macOS and Linux; on
  Windows a Git Bash script plus a `telesma.cmd` for PowerShell and cmd, the folder added to the
  user's PATH), so the quick start no longer repeats `~/tools/telesma/telesma.sh`.
- README reworked around one install path and one command: a comparison table under "Why
  Telesma", a "which start does what" table in the quick start, three showcase thumbnails, an FAQ,
  the 48 guidelines folded away, the wizard, session, integrations, safety and language sections
  cut to a few lines each with links into `docs/`.

## 1.2.0 — 2026-11-03

State format: 19 (instruction change only — a format-18 project is stamped 19 at the next start,
no file is migrated).

- Earlier decisions are recalled instead of re-made. The logs that are never in a prompt
  (`DECISIONS.md`, `BUGFIXES.md`, `REVIEWS.md`, `QUESTIONS.md`, the archives) were also never read:
  a design question that came back months later was answered from scratch and logged as a second,
  different decision; a change request could silently reverse an answer given in clarification; a
  bug fixed in bugfix mode never became a known pitfall; an overturned decision stood next to the
  old one, pinned forever. Now, before any answer, fix proposal, change plan or question to the
  user, one Grep of the topic across those files (section 0.6) — a hit opens the reply with what was
  agreed, when and why — the outcome quoted verbatim, not paraphrased (a paraphrase written while
  weighing a new idea drifts towards what the idea needs) — and asks whether it still holds; a
  proposal that contradicts the hit gets the question "change the decision, or the proposal?"
  before any recommendation, and no tool that writes runs until the user answers. A logged
  recommendation nobody answered is not a decision: its entry starts with `No decision —
  awaits: …`, and recall treats it as the question returning, not as consent. `Key decisions` and `Known problems` rows
  end with a pointer to their full entry (`→ DECISIONS.md 2026-04-23 16:42`, `→ QUESTIONS.md A7`,
  `→ BUGFIXES.md …`); clarification answers become `Key decisions` rows; a change that contradicts a
  decision blocks with the decision quoted instead of being planned; bugfix mode adds recurring
  causes to `Known problems`; an overturned decision is edited in place (`~~old~~ → new`,
  `superseded: …`), never added beside the old row. No structural token changed.

## 1.1.1 — 2026-11-03

State format: 18 (unchanged).

- Smart App Control on Windows 11: before a session that builds, a project whose tools compile
  their own programs (`dotnet`, `cargo`, `go`, `flutter` …) is told that Smart App Control is on,
  that it refuses what Telesma builds there — the tests included — with no "run anyway", how to
  turn it off and that on many Windows versions it cannot be turned back on without reinstalling.
  A beginner's build does not start; a developer is warned. Python and Node projects pass (a
  signed interpreter). `--doctor <project>` shows the state. The `wpf` and `pyside6` guidelines
  tell the model to stop with `TELESMA BLOCKED` on that error instead of retrying — the first
  Windows beginner project hit it three times half-way through.
- `SHOWCASE.md`: the first six programs built with Telesma, with screenshots.
- A newer Telesma release is offered at the start: "A new Telesma version is out: 1.2.0 (this one
  is 1.1.0). Update now?" in the system language; yes is `git pull --ff-only` (nothing local is
  overwritten — a clone with edits gets the command instead) and the launcher starts itself again.
  Without a terminal, the news and the command. Commits behind without a new release: the line
  for developers as before.

## 1.1.0 — 2026-11-02

State format: 18 (unchanged).

- The first-start wizard asks for the language and the experience first and proposes the
  system's language; from there every line of the wizard, the `[Y/n]` letters (`[T/n]`, `t` = yes)
  and the configuration summary are in that language (`templates/messages/<lang>.txt`, read by
  `configure.py summary --lang` too), as are the mode menu, the clarification hints and its end.
  `beginner` chosen there leads straight to the short setup. The merge report of `config.md`
  prints only when a section or field was added or the file carries a field the template does
  not know — the list of kept values is gone. A project with no code yet answers the stack
  question with `later` (the default): the clarification picks the stack, and the first start
  after the plan reads its `Stack` line, proposes the test commands and permission rules for it
  (`configure.py tests`) and asks once — a guess before the spec was even read is gone.
- `telesma/spec/TECHNICAL_GUIDELINES.md` is optional: left as it is (marker in line 1) it means
  "the defaults apply" and never blocks the start — the wizard's next steps say so, and the
  clarification does not ask about it. Alone in `telesma/spec/` it still counts as no spec.
- The wizard ends by asking "go on?" (ENTER starts the clarification) and the clarification by
  asking "Start building now?" (ENTER starts the loop; `n` prints the one command that continues)
  instead of commands to type — for a developer too; `-m 1` is no longer listed before a plan
  exists. A session is closed
  with `/exit` wherever the launcher or the model says how to go on — not Ctrl+C twice.
- A rejected assumption whose comment is not a decision ("I do not understand") is the one
  question the plan session may ask: it explains, waits for the answer, writes it into
  `QUESTIONS.md` and only then plans — before, it planned on its own proposal and said so after.
- Two safety nets around `QUESTIONS.md`: a contradiction or question with ✅ and an empty
  Resolution/Answer was never shown to the user and goes back to the queue on every start, not
  only right after generation; and the plan session is told to edit the State line, never to
  rewrite the file — if it does anyway, the answers are put back from a copy taken before the
  session, and the questions whose answer differed from the proposal are named, because the plan
  was made without them.
- Starting from an idea: `telesma.sh --new <project>` interviews you (six plain questions, one at
  a time — `templates/instructions/INTERVIEW.md`), writes `telesma/spec/` itself (`IDEA.md`,
  `REQUIREMENTS.md` with "when …, then …" checks, `APP_FLOW.md`, the filled technical template),
  picks the technology from who will use the program and where (a fixed table), fills `## Tests`
  for it, reads everything back and then runs the setup. Interrupted → `--new` again continues.
- `Experience: developer | beginner` in `## Project`. `beginner` appends the `EXPERIENCE` block
  (`BEGINNER.md`) after the `LANGUAGE` line: plain words, one question at a time with a default,
  the effect of an action instead of its command, progress in one sentence; the clarification
  accepts Telesma's assumptions and names the first three; the first-start wizard applies the
  recommended profile without the questions a beginner cannot answer and asks only about
  telemetry. Mechanics, permission prompts and state files are unchanged. The wizard asks for it
  next to the language.
- A beginner is led, not handed commands: after the settings Telesma asks "go on?" and starts the
  clarification; after the plan, whether to start building. No → one command continues with the
  right next step. The telemetry question is one plain yes/no; a hub that does not answer is one
  sentence. A plain start offers "build on" or "something does not work".
  Closing a build or bugfix session brings a beginner back to that menu (with the steps still
  open). Telesma builds the program itself and opens the folder with it on screen instead of
  handing over a build command, asks to try it before proposing a version, and gives any command
  it needs as one that works from every folder.
- Desktop programs: new guidelines `wpf` (MVVM with CommunityToolkit.Mvvm, ViewModels in a plain
  library testable on any OS, FlaUI for the few end-to-end flows, one self-contained exe,
  SmartScreen) and `pyside6` (Qt-free core, pytest-qt headless, PyInstaller per system, Gatekeeper
  and SmartScreen). The interview's technology table moves to .NET 10 (.NET 8 support ends
  November 2026) and Python 3.13 with uv, and says that a program for a system is built and tried
  on that system.
- Every start checks what the machine needs — git, Python 3.9+ as `python3`, Claude Code and its
  sign-in — before anything is created, and names what to install for this system (macOS, Linux,
  Windows/Git Bash), in the system language. On Windows, where python.org installs `python` and
  `python3` is the Store placeholder, it offers to create `python3.exe`. `telesma.sh --doctor`
  runs the check on its own. `.gitattributes` keeps LF line endings on a Windows checkout.
- Before a session that builds, the programs the project's `## Tests` commands call (`dotnet`,
  `uv`, `npm` …) must be on the machine: a missing one is named with what to install, and with
  winget (Windows) or Homebrew (macOS) Telesma offers to install it — only after "yes". A beginner's
  build does not start without it; a developer is warned. `telesma.sh --doctor <project>` checks
  them too.
- A beginner's plan ends with a packaging task: the program as one file to double-click, started
  from where it was placed, with a short "how to use" text next to it in the person's language.
- A hook that fails (a crash, not a check refusing with a reason) stops the session with
  `TELESMA BLOCKED` and its error; the model never gets the same write through another tool or
  edits the hook setup.
- One-line installers for people who do not program: `install.ps1` (Windows: Git for Windows,
  Python with a `python3.exe`, Claude Code via `winget` / the official installer) and `install.sh`
  (macOS: Apple's command line tools, Claude Code), each asking before every installation, then
  Telesma itself, the Claude sign-in and a «Telesma» desktop shortcut. Run again = update.
- `telesma.sh --home [folder]`: the shortcut's start menu — a new idea (a folder named from a
  working name, then the interview) or one of the projects, newest first, with where each stands;
  an interrupted interview continues. Projects live in `~/Telesma`, outside the folders iCloud or
  OneDrive sync.
- Launcher messages in your `Language`: `templates/messages/` (Polish now) covers the interview,
  the settings, telemetry, the clarification questions and the next steps; a language without a
  catalog falls back to English. The system language comes from `LANG`, else from the system
  itself: `AppleLocale` on macOS, the Windows locale in the registry under Git Bash (which sets no
  `LANG`).
- Every release says how to start it: the "version created" message has a `Run it:` line (the
  built file with its full path to double-click, a command that works from any folder, or the
  address), the scenarios file opens with "Start the version", `docs/RUNBOOK.md` starts with it and
  `TELESMA COMPLETE` repeats it — after the first Windows game shipped as v0.1.0 with the tests and
  scenarios described but no word on how to play it.
- Home, Desktop, Documents, Downloads and the projects folder `~/Telesma` are never made into a
  project: started there (or with no path from there — a desktop shortcut of an older version),
  the launcher creates nothing and names the command that starts a project in a folder of its own.
- A rerun of an installer whose `~/.telesma` cannot be brought to the branch asked for (another
  history, files git does not know) keeps the old clone whole as `~/.telesma.old-<date>` and
  downloads Telesma again, instead of stopping.

- Shared, opt-in Telesma hub: the setup wizard (every profile, default no) asks once, listing
  everything that is sent; a yes registers a token of this machine's own (`~/.config/telesma/hub`)
  and sets `Endpoint: shared`. A committed `Send: yes` no longer switches anyone on: a person who
  clones such a project is asked once on their machine. `Scope: metrics` sends numbers only.
  To the shared hub the sender's name is not sent and an empty `Project label` is the project hash.
- `telesma.sh --telemetry-forget`: deletes everything this machine sent to the shared hub and
  withdraws the opt-in. Privacy page: `<hub>/privacy`.
- Own self-hosted server works as before (`Endpoint: https://…`, `API key`); `API key: auto`
  reads the opt-in token.

## 1.0.0 — first public release

State format: 18.

First public version.

- Continuous-session autonomous loop for Claude Code: clarification (contradictions, assumptions,
  adaptive questions) → plan with dependencies, spec/tech/UI tags and acceptance criteria →
  implement → test → commit → report, with `/compact`-safe state files.
- Modes: autonomous, bugfix, code review, visual-artifact backfill; interactive decision log and
  backlog after completion; release proposals with manual test scenarios.
- Selective spec retrieval through an anchored index; per-task technology guidelines.
- Spec change channel (`telesma/changes/`) with rework phases.
- State-file rotation, startup prompt diet, state-file diagnosis and repair (`--repair`).
- Permission judge hook (hard patterns, read layer, disguised-write rules, optional model judge
  with fallback and shadow mode) and its evaluation set.
- Quality checks triggered by git operations: secrets, weakenings, dependencies, dependency audit
  (OSV), weakened tests, repository hygiene, dead entry points, SAST, lint/types, attack-surface
  map (`intent`) and red-team markers; result posted to PRs as a commit status.
- Optional integrations: GitHub (branch per task → PR → checks → squash merge) and
  [Specky](https://app.specky.app) (requirement anchors, criteria evidence from CI, release
  snapshots with test scenarios).
- Optional self-hosted quality telemetry (off by default).
- Frozen benchmark with a hidden HTTP judge for comparing Telesma versions.
- Setup wizard: the first start asks one question per module (profile minimal / recommended /
  full, stack detection → test commands, permission judge, quality-check tier, integrations,
  visual artifacts, language) and ends with the next command; `telesma.sh --setup` reopens it as a
  menu on an existing project. The recommended profile turns the permission judge on in `rules`
  mode (no model) and the `basic` check tier.
- Quality checks in three tiers (`basic`, `standard`, `security`) instead of all-or-nothing.
- 46 technology guidelines (languages, frameworks, data stores, infrastructure, testing,
  accessibility, LLM-powered features), refreshed to current practice.
- One directory in your project: everything Telesma reads and writes lives in `telesma/` (config,
  spec, changes, state, guidelines, checks, artifacts); outside it only `.claude/` and the project's
  own `docs/RUNBOOK.md` and `docs/test-scenarios/`.
- New `Language` setting: Telesma talks to you and writes prose in your language while state-file
  structure stays English.

Hardened after the first live end-to-end trial of this version (reading-list app, GitHub + Specky,
18 tasks, release v0.1.0):

- Permission judge: a **contract layer** in the `PreToolUse` hook refuses a PR merge while a
  required check is red, pending or missing (or with `--admin`) and any push of a release tag
  (`vX.Y.Z`, `--tags`). These rules now hold in Claude Code's `auto` permission mode, where the
  `PermissionRequest` hook is never called; the trial ran in that mode and both happened. The judge
  notes an `auto` session in `telesma/state/PERMISSIONS.jsonl`, the launcher warns at the next start and
  starts Claude with an explicit `--permission-mode`. Nothing else is ever denied.
- Command fixes: `gh pr checks … | tail && gh pr merge` (the pipe hides the checks' exit code) and a
  `gh pr create` without a `Specky-Req:` trailer with the Specky tracker are sent back for correction.
- Instructions: the release tag is never pushed by Telesma, also with `Auto-push: yes` (15.4);
  the `DECISIONS.md` entry after a tag applies in the autonomous mode too (15.6); `gh pr checks` runs
  alone, never piped, before an agent merge (17.3).
- Setup wizard: the integration setup scripts received no `SCRIPT_DIR`/`PROJECT_DIR`/`CONFIG_FILE`
  and configured nothing; an empty repository has a default branch of `main` for the messages.
- Checks: dead-entry recognises a route called from a server-side template path
  (`/books/{{ book.id }}`, `<%= id %>`).
