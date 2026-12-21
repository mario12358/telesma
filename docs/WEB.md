# The web view

`telesma --web` shows one project in a browser: where it stands, what waits for you, which
versions were released and what changed in them, what is left, how much work it took, and — for
the improve mode — the goals and every cycle against them. It is **read-only** and **live**: leave
it open next to a working session and it follows the files as Telesma writes them.

```bash
telesma --web /path/to/project            # Telesma as usual (menu, session) with the view next to it
telesma --web -m 1 /path/to/project       # the same, straight into mode 1
telesma --web-only /path/to/project       # the view alone: no session; Ctrl+C stops the server
telesma --web-only --port 5000 /path/to/project
telesma --web --no-open /path/to/project  # only print the address
telesma --web --write /path/to/project    # the page may also record manual scenario results
```

**Next to a session (`--web`).** The launcher starts the view in the background, prints its
address, opens the browser and goes on as any start does — the mode menu, then the session. The
same from the mode menu without the flag: **`w`** switches the view on (or off) and the menu asks again. That choice
is remembered on this machine (`~/.config/telesma/web`, an empty file — delete it or press `w`
again to forget), so the next start of any project in a terminal opens the view without asking.
A view started this way closes when the session ends; `telesma --web-only` starts one that
stays, with no session and no tokens spent — and `--web` does the same by itself when a session
already runs on the project in another terminal. It starts where the mode is chosen, so not during the interview, the clarification or the
survey. `--host` and `--write` are never taken from the menu or the remembered choice — only from
the command line of that start.

It starts on port 4780, or on the next free one — so every project can run its own view at the
same time. No Claude session is started and no tokens are spent.

- [What you see](#what-you-see)
- [Where the data comes from](#where-the-data-comes-from)
- [What it never does](#what-it-never-does)
- [Recording results from the page (`--write`)](#recording-results-from-the-page---write)
- [In a container or a VM](#in-a-container-or-a-vm)
- [How it stays live](#how-it-stays-live)
- [Limits](#limits)

## What you see

| View | For | Contents |
|---|---|---|
| **Dashboard** | everyone | The state now (working / waiting / blocked / plan complete), the task in progress, what needs you, plan progress, tests, work done, the last versions, the improve goals. |
| **Live** | everyone | A running session as it happens: what you asked last, what the model says, every tool call with its command and how it ended, the session's own to-do list, whether it works or waits for you, uncommitted files, last commits, context size and counters. |
| **Needs you** | the owner | A block, a wait for a merge, open clarification entries, tasks marked ⛔, end-to-end tests waiting to be run, findings that block the last commit, an interrupted or stopped improve cycle, a version that can be released, manual scenarios that failed or were not checked, change requests in the queue. |
| **Scenarios** | testers | Every manual scenario of every version in one list, filtered by result (not checked / does not work / works); the automated end-to-end flows (`## Step N` of `telesma/spec/APP_FLOW.md`); the scenarios testers described from this page and whether Telesma has taken them; with `--write`, the form for a scenario that is missing |
| **Versions** | the non-technical reader | One card per `vX.Y.Z`: the release note in product language, the list of what changed, the manual scenarios themselves (steps, expected outcome, failure signal) with their results and the tester's notes, and what was built since the last version. |
| **Plan** | the developer | Every phase with its tasks, tags, dependencies and acceptance criteria; archived phases included. |
| **Change requests** | everyone | What you asked for through `telesma/changes/`: the queue with each request as written, and every request already taken — its kind, what Telesma made of it, the tasks that came out of it and whether they are done, a withdrawn request marked as such. |
| **Decisions** | everyone | What was agreed in conversations (by kind), the key decisions and known problems Telesma reads at every start, the whole problem log, bug fixes and reviews — rows rotated to the archives included. |
| **Documents** | everyone | The project's Markdown documents, rendered: the README, `docs/`, Telesma's context and its archives. |
| **Specification** | everyone | The files of `telesma/spec/` and the specification index, and every clarification entry in full: questions with their answers, assumptions, contradictions with their resolution. |
| **Configuration** | the developer | `telesma/config.md` by section, read-only; a literal secret is shown as `•••`. |
| **To do** | everyone | Open tasks, change requests in `telesma/changes/`, the backlog (done and archived items in a folded list), open clarification entries. |
| **Statistics** | everyone | Tasks, commits, working time, tokens, lines and the share of tests in them, tasks per day, attempts per task, time and tokens by phase / mode / model, full test runs, the problem log. |
| **Sessions** | the developer | Every session recorded on this machine, by mode; with the mode's own journal: task history (1), bug fixes (2), reviews (3), screens and recordings (4), improve goals (5), decisions from conversations. A running session is on top. |
| **Improve** | everyone | Each goal with its value now, its target and a chart over the cycles; every cycle with its hypothesis, measurements, verdict and conclusion; goal changes and the notes for the cycles. |
| **Quality and security** | the developer | The state of every check, recent findings, waived findings, the size of the attack-surface map, and the permission judge's counters. |

**A task opens as a card** wherever it is listed: its acceptance criteria, what it requires and what
needs it, its history rows (attempts, tests, time), its commits with the files each touched, the
request it came from, bugs later traced to it, and the problems and decisions that mention it.

**Search** (the field above the menu, `/` or `Ctrl/Cmd+K`) looks through everything the page holds
— tasks, requests, decisions, problems, versions and scenarios, clarification entries, backlog,
improve cycles, commits — and through the text of the documents. Every word must occur, in any
order; case and diacritics are ignored; a phrase goes in quotes. The buttons above the results
narrow them to one kind. A result opens the entry where it lives. It runs in the page: no index is
kept, and nothing is sent anywhere.

The page is in English and Polish (the switch is at the bottom of the menu; the first visit takes
the project's `Language`). What the project's files say — task titles, release notes, hypotheses —
is shown as written.

## Where the data comes from

Nothing is stored by the view. Every number is read from what Telesma keeps anyway:

| Shown | Read from |
|---|---|
| State, the task in progress | `telesma/state/.telesma-lock/` (a session is running when its process lives; `mode` names the mode), `.git/telesma-task/session.json`, `BLOCKED.md`, `WAITING.md` |
| Live | the end of the running session's Claude Code transcript (`~/.claude/projects/…`), `git status`, `git log` |
| Plan, to do | `PLAN.md`, `PLAN_ARCHIVE.md`, `telesma/changes/`, `BACKLOG.md`, `BACKLOG_DONE.md`, `QUESTIONS.md` |
| Decisions | `DECISIONS.md`, `BUGFIXES.md`, `REVIEWS.md`, the two tables of `PROJECT_CONTEXT.md` with `CONTEXT_ARCHIVE.md`, `## Problem log` of `REPORT.md` with `REPORT_ARCHIVE.md` |
| Documents, specification | the root's `*.md`, `docs/**/*.md`, `telesma/spec/**/*.md`; of `telesma/state/`: `PROJECT_CONTEXT.md`, `SPEC_INDEX.md`, `SECURITY_MAP.md`, `IMPROVE.md`, `SURVEY.md`, `AS_BUILT.md`, every `*_ARCHIVE.md`, `BACKLOG_DONE.md`; `QUESTIONS.md` |
| Configuration | `telesma/config.md` |
| A task's card | the plan, `## Task history`, `git log --numstat` (the last 300 commits: file names and line counts), the change history, the problem log, `DECISIONS.md` |
| Change requests | `telesma/changes/` (the queue), `telesma/changes/processed/` (the text of a taken request), `## Change history` in `REPORT.md` and its entries in `REPORT_ARCHIVE.md`, the `(change: <file>)` tags of plan tasks |
| Tests, history, problems | `REPORT.md`, `REPORT_ARCHIVE.md` |
| Versions | the `v*` tags and their messages, `docs/test-scenarios/vX.Y.Z.md` (`## What this version changes` is the plain-language list; `- [x]` / `- [-]` / `- [ ]` on the `Result` lines are the scenario results), `git log` |
| Statistics, sessions | `.git/telesma-usage/usage.jsonl`, `git log --numstat` (files under `telesma/` are left out of the line counts) |
| Journals | `DECISIONS.md`, `BUGFIXES.md`, `REVIEWS.md`, `telesma/artifacts/` |
| Improve | `## Improve` in `config.md`, `IMPROVE.jsonl`, the pending cycle in `session.json` |
| Quality | `CHECKS.jsonl`, `CHECK_EXCEPTIONS.md`, `SECURITY_MAP.md`, `PERMISSIONS.jsonl` (counters only) |

A goal's value is the last one **measured by the task tool**; the view never runs a goal's
command. "A version can be released" is derived (changes since the last version, a green full
suite, a completed phase) — the proposal itself is made by Telesma in a session.

## What it never does

- **It does not write** unless started with `--write` (next section). Without the flag no file
  in the project or in `.git` is created or changed and a request other than `GET` is refused;
  `tools/test-web.py` compares the whole tree before and after.
- **It runs nothing of the project** — no test, no goal command, no hook.
- **It is not reachable from another machine** unless you say so with `--host` (below). The server listens on `127.0.0.1` only. The
  address carries an access token (kept in a cookie afterwards, and removed from the address
  bar); a request without it, or one that arrives under another host name, is refused. The page
  loads nothing from the network, so it works offline.
- **It shows documents, not code.** Markdown documents from the places listed above are shown as
  written — the specification and the README included, so with `--host` whoever has the link
  reads them. Never served: a source file, any other file type, a file whose name looks like a
  secret (`secrets.md`, `.env.md`, `api-key.md`), a file a symlink takes out of the project. The
  live view shows the running session's messages and
  the commands it runs, with secrets filtered out (keys, tokens, URLs with credentials, e-mail
  addresses — the patterns telemetry uses). The text of an edit, file contents and the output of
  a tool are never sent to the page; of a failed call only its first line. From
  `PERMISSIONS.jsonl` only the number of decisions of each kind leaves the process. Besides the
  documents, only screenshots and recordings in the artifacts directory are served as files.
  A filter of patterns is not a guarantee — keep that in mind before using `--host`.

## Recording results from the page (`--write`)

With `--write` the page does four things a person otherwise does by hand, and nothing more:

| On the page | In the project |
|---|---|
| **Works / does not work / not checked** on a manual scenario, with a note | The one `- [ ] **Result N.M**` line of `docs/test-scenarios/vX.Y.Z.md` is set to `[x]` / `[-]` / `[ ]`, and the note is written under it — the format a tester fills in by hand. "Does not work" requires the note. The name typed in *Tested by* and today's date go into the file's `## Result` section. |
| **Report as a bug** on a scenario that does not work | A change request `telesma/changes/scenario-vX.Y.Z-N-M.md` (`kind: bug`) with the scenario's steps, the expected outcome and the tester's note. Telesma takes it like any other request; its fate is on the **Change requests** view. |
| **A scenario that is missing** — the form on the **Scenarios** view: what to check, the area, the steps (one per line), the expected outcome | A change request `telesma/changes/scenario-new-<date>-<title>.md` (`kind: feature`) in a fixed shape: the scenario as described, and the request to cover it with an end-to-end test — or, where a step cannot be automated, to add it to the manual scenarios of the next version. If the program does not do what the tester expects, the session is told to treat that as a bug, not to bend the test. The request's fate is on the **Scenarios** and **Change requests** views. |
| **Save the results in git** | One commit holding that scenario file and nothing else. Refused while a Telesma session runs. Without it the results stay uncommitted — and an uncommitted file blocks the next release version. |

How it is kept narrow:

- **Named operations, not a file API.** The page names a version, a scenario id and a result; the
  server finds the line. A path or a block of text chosen by the page is never written. Telesma's
  own files — plan, report, context — are not written here.
- **A new scenario is fields, not a document.** The title, the area, each step and the expected
  outcome are each folded to one line and placed in a fixed skeleton; at most 30 steps, and at
  most 30 such requests waiting in the queue.
- **A note is one line.** Line breaks are folded and a leading `#`, `-`, `|` is dropped, so typed
  text cannot add a heading, a checkbox or a comment to the file.
- **A change on disk wins.** If the scenario's result in the file is no longer what the page
  showed, the write is refused and the page shows the new state.
- **Only the page can ask.** A write needs the token, the page's own request header and a matching
  origin; a page of another site cannot send it.
- **Still nothing of the project runs** — the commit runs with git hooks off, and Telesma is not
  started: a reported bug waits in the queue for the next session.

With `--host`, whoever has the link can also record results. Start the view without `--write`
when the link is shared only for reading.

## In a container or a VM

When Telesma works inside a container, start the view **there** — next to the session, where the
lock's process and Claude Code's transcripts are — and open it from the host machine. The
container's `127.0.0.1` is not the host's, so tell the server to listen on the container's
address:

```bash
# inside the container
telesma --web-only --host 0.0.0.0 --no-open /workspace/my-project   # or --web, with the session
```

It prints the address to open on the host (`http://<container address>:4780/?t=…`). Three things
change with `--host`, and they are the reason it is a flag and not the default:

- whoever can reach that address **and** has the link sees the project's state — the token is the
  only protection;
- the link travels unencrypted, so use it on the private network between a machine and its own
  containers, not on a shared one;
- a `Host` header may then be any IP address (or `localhost`) with the server's port; a DNS name
  is still refused, which keeps a web page from reaching the view through your browser.

A runtime that only publishes ports (`docker run -p 4780:4780`) needs the same flag: the published
port reaches the container's interface, not its loopback.

Running the view on the host against the mounted project folder works too, with less: the lock's
process id belongs to the container, so "working" and the task in progress cannot be told, the
running session has no counters, and git reads the project's `.git/config` on the host.

## How it stays live

Once a second the server compares the size and modification time of the files it reads (and of
git's refs, and — while a session runs — of its transcript, so a new message or tool call is on
the page within about a second; uncommitted files are looked at every 5 seconds). When something changed it rebuilds the snapshot and pushes it to every open page over
Server-Sent Events (the snapshot holds the document **list**; a document's text is fetched when it is opened, and all of them once when the search is first used); the page redraws and keeps what you had opened. A running session's own
counters (minutes, tokens, tool calls) are recounted from Claude Code's transcripts every 20
seconds. A dropped connection is retried by the browser; the dot at the bottom of the menu shows
which state you are looking at.

## Limits

- **Live needs the transcript.** The live view reads Claude Code's transcript of the running
  session, so the view must run where the session runs (inside the container, see above). It
  shows the last 80 messages and calls; subagents' own steps are not followed, only the call that
  started them.
- **Sessions are this machine's.** The usage record lives in `.git/` and is not committed;
  Claude Code deletes its transcripts after about 30 days, after which a session keeps its
  counters only. On a fresh clone the statistics start empty, while everything that comes from
  committed files (plan, versions, improve, journals) is complete.
- **What is not shown.** Source code, the commands in the judge log, the guidelines of
  `telesma/guidelines/`, a document over 400 KB beyond that length, commits older than the last 300.
- **One project per server.** Start one view per project; each takes its own port.
- **Writing is narrow.** `--write` covers manual scenario results, reporting a failed one and
  describing a missing one.
  A request of your own, an answer in `QUESTIONS.md` or the goals of `## Improve` are still
  written by hand; they are files too, so a later version can write them the same way.
