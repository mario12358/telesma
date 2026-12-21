#!/usr/bin/env python3
"""Self-test of the web view (tools/telesma-web.py, tools/web/index.html).

Builds one git project in a temp directory with every file the view reads, then checks: what the
snapshot says, that reading leaves the project byte-identical, that a command from the judge log
never leaves the process (a canary), what the server refuses (no token, a foreign Host, a write,
a file outside the artifacts directory), that a change on disk reaches an open page over
Server-Sent Events, the port fallback, and that the page's two languages hold the same keys.
Nothing here touches this repository.
"""
import hashlib
import http.client
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

TELESMA = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(TELESMA / "tools"))
os.environ["CLAUDE_CONFIG_DIR"] = tempfile.mkdtemp(prefix="telesma-web-claude-")
spec = importlib.util.spec_from_file_location("telesma_web", TELESMA / "tools" / "telesma-web.py")
web = importlib.util.module_from_spec(spec)
spec.loader.exec_module(web)

FAILURES = []
ENV = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid", GIT_COMMITTER_NAME="t",
           GIT_COMMITTER_EMAIL="t@example.invalid")
ENV.pop("GIT_DIR", None)
CANARY = "CANARY-9f3b-command-never-leaves"


def ok(cond, desc):
    print(("  ✓ " if cond else "  ✗ ") + desc)
    if not cond:
        FAILURES.append(desc)


def sh(d, *cmd):
    r = subprocess.run(list(cmd), cwd=d, env=ENV, capture_output=True, text=True)
    if r.returncode != 0:
        raise AssertionError(f"{cmd}: {r.stdout}{r.stderr}")
    return r.stdout


def write(root, rel, text):
    p = Path(root) / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def tree_hash(root):
    """Every file of the work tree and of .git that a reader could change, by content."""
    h = hashlib.sha256()
    for base, dirs, files in os.walk(root):
        dirs.sort()
        for n in sorted(files):
            p = os.path.join(base, n)
            h.update(os.path.relpath(p, root).encode())
            with open(p, "rb") as f:
                h.update(f.read())
    return h.hexdigest()


CONFIG = """# config

## Project

- **Clarified**: yes
- **Language**: pl

## Checks

- **Enabled**: yes

## Visual artifacts

- **Artifacts dir**: telesma/artifacts/

## Improve

- **Goals**:
  - coverage | higher | 85 | 0.5 | `cat cov.txt`
  - speed_s | lower | 1 | 0.1 | `cat speed.txt`
- **Stop after rejected**: 2
"""
PLAN = """# Plan

## Project information

- **Name**: Rental — web test

## Tasks

### Phase 1: Setup — ✅ completed
<!-- telesma-archived: 1.1 1.2 -->

### Phase 2: Loans

- [x] Task 2.1: Loan form (tech: python) (spec: spec.md)
  - AC: entry — the reader clicks `Borrow`
- [x] Test: 2.1 — borrowing twice is refused
- [ ] Task 2.2: Return with a late fee (requires: 2.1) (tech: python) (change: late-fee.md)
- [ ] ⛔ Task 2.3: Check the printed receipt on the real printer (requires: 2.2)
- [ ] Task 2.4: Reservation queue (requires: 2.2) (pr: #7)

### Phase 2.Z1: Rework of fees

- [ ] Task 2.Z1.1: Grace period applies to money only
"""
PLAN_ARCHIVE = """# archive

### Phase 1: Setup

- [x] Task 1.1: Architecture skeleton
- [x] Task 1.2: Project skeleton
"""
REPORT = """# report

## Summary

- **Start**: 2026-11-01
- **Status**: In progress
- **Progress**: 4/8 tasks completed

## Test status

<!-- **Regression after Phase 99 (2026-01-01) — RED:** a template example that is not a run -->

**Regression after Phase 1 (2026-11-02) — RED:** `pytest -q` — 10 passed, 2 failed, 0 skipped (3 s).
Fixed in the second attempt.

**Regression after Phase 1 (2026-11-03) — GREEN:** `pytest -q` — 12 passed, 0 failed, 0 skipped (4 s). Tag `telesma/phase-1`.

| Metric | Value |
|--------|-------|
| Total tests | 12 |
| Pass | 12 |
| Fail | 0 |
| Skip | 0 |
| Last run | 2026-11-03 10:42 |

## Task history

| Task | Status | Tests | Tries | Commit | Time |
|------|--------|-------|-------|--------|------|
| Task 1.1: Architecture skeleton | ✅ | 2 passed (0 s) | 1 | aaa1111 | 2026-11-02 09:00 (5 min) |
| Task 2.1: Loan form with a `\\|` pipe | ✅ | 12 passed (1 s) | 3 | bbb2222 | 2026-11-03 11:00 (9 min) |

## Change history

### 2026-11-03 late-fee.md
- **Kind**: bug
- **Bug source**: task 2.1
- **Detected by**: owner
- **Summary**: The fee was charged a day too early.

## Problem log

[2026-11-03] Task 2.1: the date helper used local time
  - fixed by a UTC helper; lesson: never call now() in a rule
"""
DECISIONS = """# DECISIONS

<!--
## 2026-01-01 00:00 — a template example
**Kind**: bug
-->

## 2026-11-03 12:00 — Fees round up
**Kind**: correction
**Question/context**: Should 1.5 round up?
**Outcome**: Yes, always to the reader's disadvantage of one grosz.
"""
BUGFIXES = """# BUGFIXES

## 2026-11-04 09:30 — Return after midnight
**Symptom**: one day too many
**Cause**: local time
**Fix**: UTC helper
**Test**: 13 passed
**Commit**: ccc3333
"""
BACKLOG = """# BACKLOG

## Entry format

```markdown
- [ ] **Title** — `priority` `area`
```

---

## Unclassified

- [ ] **Export to CSV** — `P2` `reports`
  - **Context**: asked on 2026-11-03
- [x] **Rename the fee field** — `P1` `api`
"""
QUESTIONS = """# QUESTIONS

## Status

- **State**: done

## Assumptions

### A1: Fees in grosze
- **Status**: ✅

## Questions

### Q1: Which printer?
- **Status**: open
"""
SCENARIOS = """# v0.1.0 — manual test scenarios

- **Tag:** `v0.1.0`
- **Scope:** loans and returns

---

## What this version changes

| # | Intended change | Where | Scenarios |
|---|------|------|------|
| Z1 | A reader can borrow a book | Loans | 1.1 |
| Z2 | A late return costs money | Returns | 1.2 |

## 1. Loans

### 1.1 A reader borrows a book

**Kind:** change (Z1) — the loan form is new

**Steps:**
1. Open "Loans"
2. Press "Borrow"

**Expected:** the book is on the reader's list
**Failure signal:** the list stays empty

- [x] **Result 1.1** — matches
- [-] **Result 1.2** — the fee shows twice

Saw two fee rows after one return.
- [ ] **Result 1.3** — matches

---

## Result

- **Tested by:** _______
- **Date:** _______
"""

root = tempfile.mkdtemp(prefix="telesma-web-")
outside = tempfile.mkdtemp(prefix="telesma-web-outside-")
with open(os.path.join(outside, "leak.md"), "w", encoding="utf-8") as _f:
    _f.write("# outside the project\n\nDOC_CANARY\n")
sh(root, "git", "init", "-q", "-b", "main")
write(root, "telesma/config.md", CONFIG)
write(root, "telesma/state/PLAN.md", PLAN)
write(root, "telesma/state/PLAN_ARCHIVE.md", PLAN_ARCHIVE)
write(root, "telesma/state/REPORT.md", REPORT)
write(root, "telesma/state/DECISIONS.md", DECISIONS)
write(root, "telesma/state/BUGFIXES.md", BUGFIXES)
write(root, "telesma/state/BACKLOG.md", BACKLOG)
write(root, "telesma/state/QUESTIONS.md", QUESTIONS)
write(root, "telesma/state/.telesma-version", "25\n")
write(root, "telesma/changes/EXAMPLE.md", "# example\n")
write(root, "telesma/changes/2026-11-05-audiobooks.md", "---\nkind: feature\npriority: critical\n---\n# Audiobooks as a new item type\n")
write(root, "telesma/changes/processed/late-fee.md",
      "---\ndate: 2026-11-03\nkind: bug\naffects: general\n---\n<!-- template comment -->\n# Late fee a day too early\n\n"
      "The fee shows up on the due date itself.\n\nIt should start the day after.\n")
write(root, "telesma/changes/processed/old-wish.md", "---\nkind: feature\ndate: 2026-10-30\n---\n# A wish moved by hand\n")
write(root, "telesma/state/REPORT_ARCHIVE.md", "# archive\n\n## Change history\n\n### 2026-10-31 opening-hours.md\n"
      "- **Kind**: correction\n- **Summary**: withdrawn — contradicts the agreed opening hours.\n\n## Problem log\n\n"
      "[2026-10-29] Task 1.1: the first skeleton had no entry point\n  - fixed by wiring main(); lesson: run it once\n")
write(root, "telesma/state/PROJECT_CONTEXT.md", "# PROJECT_CONTEXT\n\n## Tech stack\n\n- Language: Python\n\n## Key decisions\n\n"
      "| Date | Decision | Reason |\n|---|---|---|\n| 2026-11-02 | 📌 Money is kept in grosze | no float rounding |\n\n"
      "## Known problems and solutions\n\n| Problem | Solution |\n|---|---|\n| The clock is local | use the UTC helper |\n\n"
      "## Current state\n\nPhase 2 in progress.\n")
write(root, "telesma/state/CONTEXT_ARCHIVE.md", "# archive\n\n| Date | Decision | Reason |\n|---|---|---|\n"
      "| 2026-10-28 | One process, no queue | small load |\n")
write(root, "telesma/state/BACKLOG_DONE.md", "# done\n\n## Archived 2026-11-01\n\n- [x] **Dark mode** — `P3` `ui`\n")
write(root, "README.md", "# Rental\n\nHow to run it: `make run`.\n\n## Install\n\n| a | b |\n|---|---|\n| 1 | 2 |\n")
write(root, "docs/RUNBOOK.md", "# Runbook\n\nPorts and commands.\n")
write(root, "docs/secrets.md", "# never listed\n\nDOC_CANARY\n")
write(root, "telesma/spec/rental.md", "# Rental specification\n\nA reader borrows books.\n")
os.symlink(os.path.join(outside, "leak.md"), os.path.join(root, "docs", "linked.md"))
write(root, "docs/test-scenarios/v0.1.0.md", SCENARIOS)
write(root, "src/app.py", "print('a')\n" * 30)
write(root, "tests/test_app.py", "assert True\n" * 10)
write(root, "telesma/artifacts/screens/B1_Overview.png", "PNG-BYTES")
write(root, "telesma/artifacts/screens/notes.txt", "not an artifact")
write(root, "secret.png", "outside the artifacts directory")
goal_def = {"coverage": {"direction": "higher", "target": 85, "gain": 0.5, "command": "cat cov.txt"}}
rows = [
    {"event": "goals", "date": "2026-11-04", "goals": goal_def, "changes": ["`coverage` added: higher, target 85"]},
    {"cycle": 1, "date": "2026-11-04", "goal": "coverage", "verdict": "accepted", "reason": "gain", "hypothesis": "Test the fee rule",
     "scope": "tests/", "conclusion": "worked", "before": {"coverage": 70.0, "speed_s": 2.0}, "after": {"coverage": 80.0, "speed_s": 2.0},
     "model": "claude-test", "telesma": "1.8.0", "ref": "abc1234"},
    {"cycle": 2, "date": "2026-11-05", "goal": "speed_s", "verdict": "rejected", "reason": "no gain", "hypothesis": "Cache the catalogue",
     "scope": "src/", "conclusion": "noise", "before": {"coverage": 80.0, "speed_s": 2.0}, "after": {"coverage": 80.0, "speed_s": 2.05},
     "ref": "telesma/improve/2-speed-s", "keep": "refs/telesma/improve/2"},
    {"cycle": 3, "date": "2026-11-05", "goal": "speed_s", "verdict": "rejected", "reason": "no gain", "hypothesis": "Index by id",
     "scope": "src/", "conclusion": "noise", "before": {"coverage": 80.0, "speed_s": 2.0}, "after": {"coverage": 80.0, "speed_s": 1.98},
     "ref": "telesma/improve/3-speed-s"},
]
write(root, "telesma/state/IMPROVE.jsonl", "".join(json.dumps(r) + "\n" for r in rows))
checks = [
    {"ts": "2026-11-05T10:00:00", "point": "commit", "head": "bbb2222", "check": "secrets", "decision": "clean", "files": 2},
    {"ts": "2026-11-05T10:00:01", "point": "commit", "head": "bbb2222", "check": "tests", "decision": "blocks", "rule": "only",
     "file": "tests/test_app.py", "line": 3, "message": "a .only left in", "fingerprint": "f1"},
    "not json",
]
write(root, "telesma/state/CHECKS.jsonl", "".join((json.dumps(r) if isinstance(r, dict) else r) + "\n" for r in checks))
write(root, "telesma/state/PERMISSIONS.jsonl",
      json.dumps({"tool": "Bash", "input": f"curl https://example.invalid/{CANARY}", "decision": "ask", "layer": 2}) + "\n"
      + json.dumps({"tool": "Bash", "decision": "allow", "layer": "read"}) + "\n")
sh(root, "git", "add", "-A")
sh(root, "git", "commit", "-q", "-m", "Telesma: Task 2.1: Loan form")
sh(root, "git", "tag", "-a", "v0.1.0", "-m", "Readers can borrow and return books.")
sh(root, "git", "tag", "telesma/phase-1")
write(root, "src/app.py", "print('b')\n" * 40)
sh(root, "git", "commit", "-q", "-am", "Telesma: Task 2.2: Return")
gd = Path(sh(root, "git", "rev-parse", "--absolute-git-dir").strip())
(gd / "telesma-usage").mkdir()
usage = {"models": {"claude-test": {"input": 10, "output": 200, "cache_read": 3000, "cache_write": 40, "turns": 5}},
         "tool_calls": 9, "tool_errors": 1, "compactions": 0, "peak_context": 5000, "active_seconds": 600}
(gd / "telesma-usage" / "usage.jsonl").write_text(
    json.dumps({"type": "task", "task": "2.1", "phase": "2", "to": "2026-11-03T10:00:00.000Z", "minutes": 9, "usage": usage}) + "\n"
    + json.dumps({"type": "session", "from": "2026-11-03T09:00:00.000Z", "to": "2026-11-03T10:05:00.000Z", "mode": "1",
                  "minutes": 10, "wall_minutes": 65, "tasks": 1, "usage": usage}) + "\n"
    + json.dumps({"type": "session", "from": "2026-11-04T09:00:00.000Z", "to": "2026-11-04T09:20:00.000Z", "mode": "2",
                  "minutes": 12, "wall_minutes": 20, "tasks": 0, "usage": usage}) + "\n", encoding="utf-8")
(gd / "telesma-task").mkdir()
session = {"started": "2026-11-05T09:00:00", "task": {"tid": "2.2"}, "name": "Task 2.2: Return with a late fee",
           "issued": "2026-11-05T09:10:00", "issues": 2, "refusals": 1, "tasks_this_session": 1,
           "limits": {"Max attempts per task": 3}, "improve_since": 0}
(gd / "telesma-task" / "session.json").write_text(json.dumps(session), encoding="utf-8")

print("The snapshot")
before = tree_hash(root)
project = web.Project(root)
snap = project.snapshot()
payload = json.dumps(snap, ensure_ascii=False)
ok(tree_hash(root) == before, "reading the project leaves every file of it (and of .git) byte-identical")
ok(CANARY not in payload and snap["quality"]["judge"] == {"ask": 1, "allow": 1},
   "the judge log gives counters only: a command from it is not in the snapshot")
ok(snap["project"]["name"] == "Rental — web test" and snap["project"]["language"] == "pl" and snap["project"]["format"] == "25",
   "project: name from the plan, language and format")
plan = snap["plan"]
ok((plan["done"], plan["total"]) == (4, 8), f"plan counts archived tasks as done (got {plan['done']}/{plan['total']})")
p1 = plan["phases"][0]
ok(p1["archived"] and p1["title"] == "Setup" and [t["id"] for t in p1["tasks"]] == ["1.1", "1.2"],
   "an archived phase shows its tasks from PLAN_ARCHIVE.md, its stub marker stripped from the title")
p2 = plan["phases"][1]
t = {x["id"]: x for x in p2["tasks"] if x["kind"] == "task"}
ok(t["2.1"]["title"] == "Loan form" and t["2.1"]["tech"] == ["python"] and t["2.1"]["ac"] == ["entry — the reader clicks `Borrow`"],
   "a task: title without tags, tech tags, AC lines")
ok(t["2.3"]["human"] and t["2.4"]["pr"] == 7 and t["2.2"]["requires"] == ["2.1"], "⛔, (pr: #n) and (requires:) are read")
ok(plan["phases"][2]["rework"], "a rework phase is marked")
tests = snap["tests"]
ok(tests["pass"] == 12 and tests["last_run"] == "2026-11-03 10:42", "tests: the metrics table")
ok([r["verdict"] for r in tests["runs"]] == ["red", "green"] and tests["runs"][0]["fail"] == 2
   and "Fixed in the second attempt" in tests["runs"][0]["text"],
   "test runs: dated paragraphs with their verdict; a dateless paragraph continues the run above; a template comment is no run")
h = snap["history"]
ok(len(h) == 2 and h[1]["tries"] == 3 and h[1]["commit"] == "bbb2222" and h[1]["minutes"] == 9 and "|" in h[1]["task"],
   "task history rows, an escaped pipe in a cell kept")
ok(snap["problems"][-1]["date"] == "2026-11-03" and "lesson" in snap["problems"][-1]["text"], "a problem-log entry is a block, not a line")
cd = {c["file"]: c for c in snap["changes_done"]}
ok(cd["late-fee.md"]["kind"] == "bug" and cd["late-fee.md"]["detected"] == "owner", "change history entries with Kind / Detected by")
ok(cd["late-fee.md"]["title"] == "Late fee a day too early" and "It should start the day after." in cd["late-fee.md"]["text"]
   and "template comment" not in cd["late-fee.md"]["text"] and "kind: bug" not in cd["late-fee.md"]["text"],
   "a taken request carries its own text from changes/processed/, without frontmatter and comments")
ok([(t["id"], t["done"]) for t in cd["late-fee.md"]["tasks"]] == [("2.2", False)], "a request is linked to the plan tasks tagged (change: <file>)")
ok(cd["opening-hours.md"]["withdrawn"] and cd["opening-hours.md"]["kind"] == "correction", "an archived entry is read too; a withdrawn request is marked")
ok(cd["old-wish.md"]["title"] == "A wish moved by hand" and cd["old-wish.md"]["summary"] == "", "a processed file without an entry is still listed")
ok([c["file"] for c in snap["changes_done"]] == ["old-wish.md", "opening-hours.md", "late-fee.md"], "taken requests in date order")
ok(snap["changes"] == {"total": 3, "kinds": {"feature": 1, "correction": 1, "bug": 1}, "open_tasks": 1}, "change request counters by kind")
rel = snap["releases"]
ok(len(rel) == 1 and rel[0]["tag"] == "v0.1.0" and rel[0]["message"] == "Readers can borrow and return books.",
   "releases come from v* tags only (a phase tag is not a version), with the tag message")
s = rel[0]["scenarios"]
ok(s and (s["ok"], s["broken"], s["open"]) == (1, 1, 1) and s["changes"] == ["A reader can borrow a book", "A late return costs money"],
   "a release's scenario file: results counted, `What this version changes` as the plain-language list")
it = s["items"]
ok([(x["id"], x["mark"]) for x in it] == [("1.1", "ok"), ("1.2", "broken"), ("1.3", "open")] and it[0]["title"] == "A reader borrows a book"
   and it[0]["steps"] == ['Open "Loans"', 'Press "Borrow"'] and it[0]["expected"] == "the book is on the reader's list"
   and it[0]["failure"] == "the list stays empty" and it[0]["area"] == "Loans" and it[0]["kind"].startswith("change (Z1)"),
   "a scenario as written: title, kind, steps, expected, failure signal, its result")
ok(it[1]["result"] == "the fee shows twice" and it[1]["note"] == "Saw two fee rows after one return." and not it[0]["note"],
   "the tester's note under a failed result belongs to that scenario")
ok([c["subject"] for c in snap["commits"]] == ["Task 2.2: Return", "Task 2.1: Loan form"] and all(c["task"] for c in snap["commits"]),
   "recent commits, the framework's prefix dropped")
ok(snap["unreleased"] == {"since": "v0.1.0", "commits": 1, "tasks": ["Task 2.2: Return"]}, "what lies after the newest version")
pl = snap["problems"]
ok([(x["date"], x["archived"]) for x in pl] == [("2026-10-29", True), ("2026-11-03", False)] and "lesson: run it once" in pl[0]["text"],
   "the problem log includes the archive's entries, marked")
cx = snap["context"]
ok([(d["date"], d["pinned"], d["archived"]) for d in cx["decisions"]] == [("2026-11-02", True, False), ("2026-10-28", False, True)]
   and cx["problems"][0]["solution"] == "use the UTC helper" and cx["stack"] == ["Language: Python"],
   "key decisions and known problems of PROJECT_CONTEXT.md, the context archive included")
qe = {e["id"]: e for e in snap["questions"]["entries"]}
ok(set(qe) == {"A1", "Q1"} and qe["A1"]["done"] and not qe["Q1"]["done"], "clarification entries in full, answered ones too")
cf = {c["title"]: dict(c["rows"]) for c in snap["config"]}
ok(cf["Project"]["Language"] == "pl" and cf["Checks"]["Enabled"] == "yes", "the configuration by section")
docs = {d["id"]: d for d in snap["docs"]}
ok({"README.md", "docs/RUNBOOK.md", "telesma/spec/rental.md", "telesma/state/PROJECT_CONTEXT.md", "telesma/state/REPORT_ARCHIVE.md"} <= set(docs)
   and docs["README.md"]["title"] == "Rental" and docs["telesma/spec/rental.md"]["group"] == "spec"
   and docs["telesma/state/REPORT_ARCHIVE.md"]["group"] == "archive", "the document list: root, docs/, the specification, context and archives")
ok("docs/secrets.md" not in docs and "docs/linked.md" not in docs and not any(d.endswith(".py") for d in docs),
   "no document with a secret's name, none that a symlink takes out of the project, no source file")
ok("DOC_CANARY" not in json.dumps(snap), "a document's text is not part of the snapshot")
cm = snap["commits"][0]
ok(cm["tid"] == "2.2" and cm["files"] and cm["added"] >= 0 and all(len(f) == 3 for f in cm["files"]), "a commit carries its task and the files it touched")
todo = snap["todo"]
ok([c["file"] for c in todo["changes"]] == ["2026-11-05-audiobooks.md"] and todo["changes"][0]["title"] == "Audiobooks as a new item type" and todo["changes"][0]["priority"] == "critical",
   "pending change requests, EXAMPLE.md left out")
ok([(b["title"], b["priority"], b["done"], b["archived"]) for b in todo["backlog"]] ==
   [("Export to CSV", "P2", False, False), ("Rename the fee field", "P1", True, False), ("Dark mode", "P3", True, True)],
   "backlog items; the format example in a code block is no item")
ok([q["id"] for q in snap["questions"]["open"]] == ["Q1"], "open clarification entries")
logs = snap["logs"]
ok(len(logs["decisions"]) == 1 and logs["decisions"][0]["fields"]["Kind"] == "correction" and logs["decisions"][0]["time"] == "12:00",
   "decisions: entries with their fields; the commented template example is no entry")
ok(logs["bugfixes"][0]["fields"]["Commit"] == "ccc3333", "bugfix entries")
u = snap["usage"]
ok(u["tokens"]["total"] == 2 * 3250 and u["minutes"] == 22 and [s["mode"] for s in u["sessions"]] == ["2", "1"],
   "usage: tokens and minutes summed over the session rows, sessions newest first")
ok(u["tries"] == {"1": 1, "2": 0, "3+": 1} and u["by_phase"][0]["tasks"] == 1, "tries per task from the report, tasks per phase from the record")
g = snap["git"]
ok(g["commits"] == 2 and g["test_added"] == 10 and g["added"] == 30 + 10 + 40 + 1 + SCENARIOS.count("\n") + 9 + 3 + 3 + 1,   # + README, RUNBOOK, secrets.md, the link
   f"git: commits and lines without telesma/ (got {g})")
imp = snap["improve"]
goals = {x["name"]: x for x in imp["goals"]}
ok(goals["coverage"]["value"] == 80.0 and goals["coverage"]["first"] == 70.0 and not goals["coverage"]["reached"],
   "improve: a goal's value is the base after the last cycle (an accepted cycle moves it)")
ok(goals["speed_s"]["value"] == 2.0 and goals["speed_s"]["rejected"] == 2 and goals["speed_s"]["set_aside"],
   "improve: a rejected cycle leaves the value; a goal rejected `Stop after rejected` times in a row is set aside")
ok([c["cycle"] for c in imp["cycles"]] == [3, 2, 1] and imp["cycles"][1]["ref"] == "refs/telesma/improve/2", "improve: cycles newest first")
q = snap["quality"]
ok(q["enabled"] and q["findings"][0]["file"] == "tests/test_app.py" and {c["check"] for c in q["checks"]} == {"secrets", "tests"},
   "checks: per-check state and findings; an unreadable log line is skipped")
ok(snap["artifacts"]["screens"] == [{"name": "B1_Overview", "path": "telesma/artifacts/screens/B1_Overview.png", "video": False}],
   "artifacts: image and video files only")
ok(snap["status"]["state"] == "idle" and snap["status"]["now"] is None, "no lock: no session is running, whatever session.json says")
kinds = [a["kind"] for a in snap["attention"]]
ok("human_tasks" in kinds and "scenarios_broken" in kinds and "changes" in kinds and "findings" in kinds,
   f"needs you: ⛔ tasks, broken scenarios, blocking findings, queued requests (got {kinds})")
ok(kinds.index("changes") > kinds.index("human_tasks"), "needs you: what needs an action comes before what is only worth knowing")
stamps = [e["ts"][:10] for e in snap["feed"]]
ok(snap["feed"][0]["kind"] == "release" and stamps == sorted(stamps, reverse=True)
   and {"task", "suite", "session", "release", "improve", "decision", "change"} <= {e["kind"] for e in snap["feed"]},
   "the feed merges the sources, newest first")

print("A running session, a block")
lock = Path(root) / "telesma/state/.telesma-lock"
lock.mkdir()
(lock / "pid").write_text(f"{os.getpid()}\n")
(lock / "mode").write_text("1\n")
st = project.snapshot()["status"]
ok(st["state"] == "working" and st["running"] and st["mode"] == "1", "a lock whose process lives: working, in the lock's mode")
ok(st["now"] and st["now"]["task"] == "Task 2.2: Return with a late fee" and st["now"]["phase"] == "2"
   and st["now"]["attempt"] == 2 and st["now"]["max_attempts"] == 3, "now: the reserved task, its phase and attempt from session.json")
ok(st["activity"] is not None and st["activity"]["steps"] == [], "a running session without a transcript: no steps, no error")
tdir = Path(os.environ["CLAUDE_CONFIG_DIR"]) / "projects" / re.sub(r"[^A-Za-z0-9]", "-", os.path.realpath(root))
tdir.mkdir(parents=True)
STEP_CANARY = "CANARY-step-command-7c1"


def rec(role, content, stamp, type=None, **extra):
    return json.dumps({"type": type or role, "timestamp": stamp, "message": dict({"role": role, "content": content}, **extra)}) + "\n"


SECRET = "sk-" + "A1b2C3d4E5f6G7h8I9j0"
(tdir / "s1.jsonl").write_text(
    json.dumps({"type": "ai-title", "aiTitle": "Late fee fixes"}) + "\n"
    + rec("user", f"The fee is charged twice <system-reminder>{STEP_CANARY}</system-reminder>", "2026-11-05T09:10:00.000Z", type="user")
    + rec("assistant", [{"type": "text", "text": "I will run the fee tests first."},
                        {"type": "tool_use", "id": "t1", "name": "Bash",
                         "input": {"command": f"pytest -k fee --token={SECRET}", "description": "Run the fee tests"}}],
          "2026-11-05T09:11:00.000Z", type="assistant", model="claude-test", usage={"input_tokens": 1200, "cache_read_input_tokens": 300})
    + rec("user", [{"type": "tool_result", "tool_use_id": "t1", "is_error": True, "content": "2 failed\n" + STEP_CANARY}],
          "2026-11-05T09:11:07.000Z", type="user")
    + rec("assistant", [{"type": "tool_use", "id": "t2", "name": "Edit",
                         "input": {"file_path": os.path.join(root, "src/app.py"), "old_string": STEP_CANARY, "new_string": "x"}},
                        {"type": "tool_use", "id": "t3", "name": "Read", "input": {"file_path": "/etc/hosts"}},
                        {"type": "tool_use", "id": "t4", "name": "Grep", "input": {"pattern": "late_fee"}},
                        {"type": "tool_use", "id": "t5", "name": "TodoWrite", "input": {"todos": [
                            {"content": "Reproduce the double fee", "status": "completed"},
                            {"content": "Fix the rule", "status": "in_progress"}]}}],
          "2026-11-05T09:12:00.000Z", type="assistant")
    + rec("user", [{"type": "tool_result", "tool_use_id": "t2", "content": "ok"}], "2026-11-05T09:12:01.000Z", type="user"),
    encoding="utf-8")
write(root, "src/app.py", "print('c')\n")
before_live = tree_hash(root)
project._activity_key = None
live_snap = project.snapshot()
act = live_snap["status"]["activity"]
ok(tree_hash(root) == before_live, "looking at a running session (git status included) writes nothing, the index too")
by = {x["tool"]: x for x in act["steps"]}
ok([x["tool"] for x in act["steps"]] == ["TodoWrite", "Grep", "Read", "Edit", "Bash"], "live: the session's last tool calls, newest first")
ok(by["Bash"]["target"] == "Run the fee tests" and by["Bash"]["state"] == "error" and by["Bash"]["error"] == "2 failed"
   and by["Bash"]["seconds"] == 7 and by["Edit"]["target"] == "src/app.py" and by["Edit"]["state"] == "ok"
   and by["Read"]["target"] == "hosts" and by["Read"]["state"] == "running" and by["Grep"]["detail"] == "late_fee",
   "live: a step shows what it is about, the command or pattern, how long it took and how it ended")
ok("pytest -k fee" in by["Bash"]["detail"] and SECRET not in json.dumps(live_snap), "live: a command is shown with its secrets removed")
ok(STEP_CANARY not in json.dumps(live_snap), "live: the text of an edit, a tool's output and harness reminders stay in the transcript")
kinds_live = [e["kind"] for e in act["events"]]
ok(kinds_live[-2:] == ["say", "prompt"] and act["events"][-1]["text"] == "The fee is charged twice"
   and act["events"][-2]["text"] == "I will run the fee tests first.", "live: what the person asked and what the model said")
ok(act["todos"] == [{"text": "Reproduce the double fee", "status": "completed"}, {"text": "Fix the rule", "status": "in_progress"}],
   "live: the session's own to-do list")
ok(act["title"] == "Late fee fixes" and act["model"] == "claude-test" and act["context"] == 1500 and act["state"] == "tool"
   and set(act["running_tools"]) == {"Read", "Grep", "TodoWrite"}, "live: title, model, context size and the tools running now")
ok({"code": "M", "path": "src/app.py"} in act["changed"] and not act["waiting_input"], "live: the uncommitted files")
with open(tdir / "s1.jsonl", "a", encoding="utf-8") as f:
    f.write(rec("assistant", [{"type": "text", "text": "Done."}], "2026-11-05T09:13:00.000Z", stop_reason="end_turn", type="assistant"))
project._activity_key = None
ok(project.snapshot()["status"]["activity"]["state"] == "waiting", "live: the model's turn ended — the session waits for the person")
sh(root, "git", "checkout", "-q", "--", "src/app.py")
(lock / "pid").write_text("999999999\n")
ok(project.snapshot()["status"]["state"] == "idle", "a lock whose process is gone is not a running session")
shutil.rmtree(lock)
write(root, "telesma/state/BLOCKED.md", "TELESMA BLOCKED\nTask: 2.2 — the fee table is missing\n")
blocked = project.snapshot()
ok(blocked["status"]["state"] == "blocked" and blocked["attention"][0]["kind"] == "blocked"
   and "fee table" in blocked["attention"][0]["text"], "BLOCKED.md: the state, and the first thing that needs the person")
os.remove(Path(root) / "telesma/state/BLOCKED.md")

print("An empty project")
bare = tempfile.mkdtemp(prefix="telesma-web-bare-")
os.mkdir(os.path.join(bare, "telesma"))
empty = web.Project(bare).snapshot()
ok(empty["status"]["state"] == "clarify" and empty["plan"]["total"] == 0 and empty["releases"] == [] and not empty["improve"]["enabled"],
   "a project with nothing but telesma/ (no git, no plan) gives a snapshot, not an error")

print("The server")
token = "test-token"
hub = web.Hub(project)
where = {"port": 0, "open": False}
handler = web.make_handler(hub, token, where)
server, port = web.bind(47990, handler)
server.daemon_threads = True
where["port"] = port
hub.refresh(force=True)
threading.Thread(target=hub.watch, daemon=True).start()
threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True).start()


def get(path, method="GET", headers=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    c.request(method, path, headers=headers or {})
    r = c.getresponse()
    body = r.read()
    c.close()
    return r, body


r, body = get("/")
ok(r.status == 403, "the page without the token is refused")
r, body = get("/api/state")
ok(r.status == 403 and b"project" not in body, "the state without the token is refused")
r, body = get(f"/?t={token}", headers={"Host": "attacker.example"})
ok(r.status == 403, "a request under another host name is refused (DNS rebinding)")
r, body = get(f"/?t={token}", headers={"Host": f"192.168.64.9:{port}"})
ok(r.status == 403, "on loopback another address in Host is refused too")
r, body = get(f"/?t={token}", headers={"Host": f"127.0.0.1:{port + 1}"})
ok(r.status == 403, "a Host with another port is refused")
r, body = get(f"/?t={token}", headers={"Host": f"localhost:{port}"})
ok(r.status == 200, "localhost with the port is this server")
r, body = get("/?t=wrong")
ok(r.status == 403, "a wrong token is refused")
r, body = get(f"/?t={token}")
cookie = (r.getheader("Set-Cookie") or "").split(";")[0]
ok(r.status == 200 and b"<title>Telesma</title>" in body and "HttpOnly" in (r.getheader("Set-Cookie") or "")
   and "default-src 'none'" in (r.getheader("Content-Security-Policy") or ""),
   "the page with the token: served with a cookie and a policy that loads nothing from outside")
r, body = get("/api/state", headers={"Cookie": cookie})
state = json.loads(body)
ok(r.status == 200 and state["project"]["name"] == "Rental — web test" and CANARY.encode() not in body, "the state with the cookie")
for method in ("POST", "PUT", "DELETE", "PATCH"):
    r, body = get(f"/api/state?t={token}", method=method)
    ok(r.status == 405, f"{method} is refused: the view is read-only")
r, body = get("/artifact/telesma/artifacts/screens/B1_Overview.png", headers={"Cookie": cookie})
ok(r.status == 200 and body == b"PNG-BYTES" and r.getheader("Content-Type") == "image/png", "an artifact is served")
for path, why in (("/artifact/telesma/config.md", "a file that is no artifact"),
                  ("/artifact/secret.png", "an image outside the artifacts directory"),
                  ("/artifact/telesma/artifacts/screens/notes.txt", "another file type inside it"),
                  ("/artifact/telesma/artifacts/screens/../../../secret.png", "a path that climbs out"),
                  ("/artifact/%2e%2e/%2e%2e/etc/hosts", "an encoded climb")):
    r, body = get(path, headers={"Cookie": cookie})
    ok(r.status == 404, f"not served: {why}")
r, body = get("/artifact/telesma/artifacts/screens/B1_Overview.png")
ok(r.status == 403, "an artifact without the token is refused")
r, body = get("/api/doc?p=README.md", headers={"Cookie": cookie})
ok(r.status == 200 and "make run" in json.loads(body)["text"], "a listed document is served on request")
for path, why in (("src/app.py", "a source file"), ("telesma/config.md", "the configuration file"), ("docs/secrets.md", "a document named like a secret"),
                  ("docs/linked.md", "a symlink out of the project"), ("../README.md", "a path that climbs out"),
                  ("telesma/state/PERMISSIONS.jsonl", "the judge log")):
    r, body = get("/api/doc?p=" + path, headers={"Cookie": cookie})
    ok(r.status == 404 and b"DOC_CANARY" not in body, f"not served as a document: {why}")
r, body = get("/api/texts", headers={"Cookie": cookie})
tx = {d["id"]: d["text"] for d in json.loads(body)["docs"]}
ok(r.status == 200 and "A reader borrows books." in tx.get("telesma/spec/rental.md", "") and b"DOC_CANARY" not in body,
   "the search texts hold the listed documents only")
r, body = get("/api/doc?p=README.md")
ok(r.status == 403, "a document without the token is refused")

c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
c.request("GET", "/api/events", headers={"Cookie": cookie})
stream = c.getresponse()


def next_state():
    data = None
    while True:
        line = stream.readline().decode("utf-8")
        if not line:
            return None
        if line.startswith("data: "):
            data = json.loads(line[6:])
        elif line == "\n" and data is not None:
            return data


first = next_state()
ok(stream.getheader("Content-Type", "").startswith("text/event-stream") and first and first["plan"]["done"] == 4,
   "events: the current state arrives on connect")
time.sleep(0.05)
write(root, "telesma/state/PLAN.md", PLAN.replace("- [ ] Task 2.2", "- [x] Task 2.2"))
second = next_state()
ok(second and second["plan"]["done"] == 5 and second["version"] > first["version"],
   "events: a change of a state file on disk reaches the open page")
c.close()

where["open"] = True                       # --host: the person chose to listen beyond loopback
r, body = get(f"/?t={token}", headers={"Host": f"192.168.64.9:{port}"})
ok(r.status == 200, "--host: the page is served under the container's address")
r, body = get("/api/state", headers={"Host": f"192.168.64.9:{port}"})
ok(r.status == 403, "--host: still nothing without the token")
r, body = get(f"/?t={token}", headers={"Host": f"attacker.example:{port}"})
ok(r.status == 403, "--host: a DNS name in Host is still refused")
where["open"] = False
ok(web.loopback("127.0.0.1") and web.loopback("localhost") and not web.loopback("0.0.0.0") and not web.loopback("192.168.64.9"),
   "only a loopback address counts as this machine only")
wide, wide_port = web.bind(port + 20, handler, "0.0.0.0")
ok(wide.server_address[0] == "0.0.0.0", "--host 0.0.0.0 binds every interface")
wide.server_close()

print("Writing (--write)")


def post(body, headers=None, raw=None):
    h = {"Cookie": cookie, "X-Telesma": "1", "Content-Type": "application/json"}
    h.update(headers or {})
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    c.request("POST", "/api/act", body=raw if raw is not None else json.dumps(body).encode(), headers={k: v for k, v in h.items() if v is not None})
    r = c.getresponse()
    out = r.read()
    c.close()
    try:
        return r.status, json.loads(out)
    except ValueError:
        return r.status, {}


sc_path = os.path.join(root, "docs", "test-scenarios", "v0.1.0.md")
sc_before = open(sc_path, encoding="utf-8").read()
status, _ = post({"op": "scenario", "tag": "v0.1.0", "id": "1.3", "mark": "ok"})
ok(status == 405 and open(sc_path, encoding="utf-8").read() == sc_before, "without --write a write is refused and nothing changes")
where["write"] = True
project.write = True
ok(post({"op": "scenario", "tag": "v0.1.0", "id": "1.3", "mark": "ok"}, {"X-Telesma": None})[0] == 403, "a write without the page's own header is refused")
ok(post({"op": "scenario", "tag": "v0.1.0", "id": "1.3", "mark": "ok"}, {"Origin": "http://attacker.example"})[0] == 403, "a write from another origin is refused")
ok(post({"op": "scenario", "tag": "v0.1.0", "id": "1.3", "mark": "ok"}, {"Cookie": None})[0] == 403, "a write without the token is refused")
ok(open(sc_path, encoding="utf-8").read() == sc_before, "refused writes leave the file as it was")
before_tree = tree_hash(root)
for body, code, why in (({"op": "scenario", "tag": "../../telesma/config", "id": "1.3", "mark": "ok"}, 400, "a tag that is no release tag"),
                        ({"op": "scenario", "tag": "v9.9.9", "id": "1.3", "mark": "ok"}, 404, "a version without a scenario file"),
                        ({"op": "scenario", "tag": "v0.1.0", "id": "7.7", "mark": "ok"}, 409, "a scenario that is not in the file"),
                        ({"op": "scenario", "tag": "v0.1.0", "id": "1.3", "mark": "broken"}, 400, "`does not work` without a note"),
                        ({"op": "scenario", "tag": "v0.1.0", "id": "1.3", "mark": "ok", "was": "broken"}, 409, "the file changed since the page read it"),
                        ({"op": "scenario", "tag": "v0.1.0", "id": "1.3", "mark": "maybe"}, 400, "an unknown result"),
                        ({"op": "write", "path": "telesma/state/PLAN.md", "text": "x"}, 400, "an operation that does not exist"),
                        ({"op": "bug", "tag": "v0.1.0", "id": "1.1"}, 409, "reporting a scenario that works")):
    ok(post(body)[0] == code, f"refused ({code}): {why}")
ok(post(None, raw=b"not json")[0] == 400 and tree_hash(root) == before_tree, "every refused operation leaves the project byte-identical")
status, _ = post({"op": "scenario", "tag": "v0.1.0", "id": "1.3", "mark": "ok", "was": "open", "tester": "Ada"})
after = open(sc_path, encoding="utf-8").read()
ok(status == 200 and "- [x] **Result 1.3** — matches" in after and "- **Tested by:** Ada" in after
   and "- **Date:** " + time.strftime("%Y-%m-%d") in after, "a result is set on its own line; the tester and the date are filled in")
ok(after.replace("- [x] **Result 1.3**", "- [ ] **Result 1.3**").replace("Ada", "_______").replace(time.strftime("%Y-%m-%d"), "_______") == sc_before,
   "nothing else in the scenario file changed")
evil = "saw an error\n## Fake heading\n- [ ] **Result 9.9** — x <!-- hidden"
status, _ = post({"op": "scenario", "tag": "v0.1.0", "id": "1.3", "mark": "broken", "was": "ok", "note": evil})
after = open(sc_path, encoding="utf-8").read()
items, _ = web.scenario_list(after)
ok(status == 200 and [(x["id"], x["mark"]) for x in items] == [("1.1", "ok"), ("1.2", "broken"), ("1.3", "broken")]
   and "\n## Fake heading" not in after and "<!--" not in after and items[2]["note"].startswith("saw an error ## Fake heading"),
   "a note is written as one line: it cannot add a heading, a checkbox or a comment")
status, _ = post({"op": "scenario", "tag": "v0.1.0", "id": "1.3", "mark": "open", "was": "broken"})
ok(status == 200 and open(sc_path, encoding="utf-8").read().replace("Ada", "_______").replace(time.strftime("%Y-%m-%d"), "_______") == sc_before,
   "back to `not checked` removes the note: the file is as before")
status, out = post({"op": "bug", "tag": "v0.1.0", "id": "1.2"})
bug = os.path.join(root, "telesma", "changes", "scenario-v0.1.0-1-2.md")
text = open(bug, encoding="utf-8").read() if os.path.exists(bug) else ""
ok(status == 200 and "kind: bug" in text and "Saw two fee rows after one return." in text and "docs/test-scenarios/v0.1.0.md" in text,
   "a failed scenario becomes a change request built from the scenario file")
ok(post({"op": "bug", "tag": "v0.1.0", "id": "1.2"})[0] == 409, "a scenario is reported once")
snap2 = project.snapshot()
r0 = snap2["releases"][0]["scenarios"]
ok(snap2["write"] and r0["dirty"] and r0["reported"] == ["1.2"] and "scenario-v0.1.0-1-2.md" in [c["file"] for c in snap2["todo"]["changes"]],
   "the snapshot says what is uncommitted and what is already reported")
try:
    web.act_commit(root, {"tag": "v0.1.0"}, True)
    refused = False
except web.Refused as e:
    refused = e.code == 409
ok(refused, "results are not committed while a session runs")
head_before = sh(root, "git", "rev-parse", "HEAD")
os.environ.update({k: v for k, v in ENV.items() if k.startswith("GIT_")})    # a machine without a git identity
done = web.act_commit(root, {"tag": "v0.1.0"}, False)
names = sh(root, "git", "show", "--name-only", "--format=%s", "HEAD").strip().split("\n")
ok(sh(root, "git", "rev-parse", "HEAD") != head_before and names[0].startswith("Manual scenarios v0.1.0: results") and names[-1] == "docs/test-scenarios/v0.1.0.md"
   and len([n for n in names if n.strip()]) == 2, "the commit holds the scenario file and nothing else")
ok("?? telesma/changes/scenario-v0.1.0-1-2.md" in sh(root, "git", "status", "--porcelain", "--untracked-files=all"), "the change request is left for Telesma to take")
status, out = post({"op": "new_scenario", "title": "Return a book twice\n## Injected heading", "area": "Returns",
                    "steps": ["1. Open \"Returns\"", "", "- [x] **Result 9.9** — forged\n<!-- hidden -->", "Click Return again"],
                    "expected": "One fee row, and the message \"Already returned\".", "tester": "Ada"})
made = os.path.join(root, out.get("file", "missing"))
text = open(made, encoding="utf-8").read() if os.path.exists(made) else ""
ok(status == 200 and os.path.basename(made).startswith("scenario-new-") and "return-a-book-twice" in made and "kind: feature" in text
   and "# New test scenario: Return a book twice ## Injected heading" in text and "(Ada)" in text
   and '1. Open "Returns"\n2. x] **Result 9.9** — forged hidden\n3. Click Return again' in text and "\n## Injected" not in text and "<!--" not in text,
   "a missing scenario becomes a change request: a fixed skeleton, every field folded to one line")
ok(post({"op": "new_scenario", "title": "Return a book twice ## Injected heading", "steps": ["a"], "expected": "b"})[1].get("file", "").endswith("-2.md"),
   "the same title on the same day gets its own file")
for body, why in (({"op": "new_scenario", "title": "", "steps": ["a"], "expected": "b"}, "without a title"),
                  ({"op": "new_scenario", "title": "t", "steps": [" ", ""], "expected": "b"}, "without a step"),
                  ({"op": "new_scenario", "title": "t", "steps": ["a"], "expected": ""}, "without the expected outcome"),
                  ({"op": "new_scenario", "title": "t", "steps": "a\nb", "expected": "b"}, "with steps as one text block"),
                  ({"op": "new_scenario", "title": "t", "steps": ["a"] * 31, "expected": "b"}, "with more than 30 steps")):
    ok(post(body)[0] == 400, f"a new scenario {why} is refused")
flow = os.path.join(root, "telesma", "spec", "APP_FLOW.md")
with open(flow, "w", encoding="utf-8") as f:
    f.write("<!-- TELESMA_APP_FLOW_TEMPLATE: delete this line -->\n\n## Step 1 — Template step\n")
ok(project.snapshot()["flows"] == [], "an unfilled APP_FLOW.md lists no flow")
with open(flow, "w", encoding="utf-8") as f:
    f.write("# Flows\n\n## How to fill it in\n\n## Step 1 — Borrow a book\n\ntext\n\n<!-- ## Step 9 — hidden -->\n## Step 2 — Return it\n")
snap3 = project.snapshot()
ok(snap3["flows"] == [{"n": 1, "title": "Borrow a book"}, {"n": 2, "title": "Return it"}]
   and len([c for c in snap3["todo"]["changes"] if c["file"].startswith("scenario-new-")]) == 2,
   "the snapshot lists the end-to-end flows of APP_FLOW.md and the scenarios testers described")
os.remove(flow)
for name in os.listdir(os.path.join(root, "telesma", "changes")):
    if name.startswith("scenario-new-"):
        os.remove(os.path.join(root, "telesma", "changes", name))
where["write"] = False
project.write = False

second_server, second_port = web.bind(port, handler)
ok(second_port == port + 1, "a taken port: the next free one is used, so every project can run its own view")
second_server.server_close()
hub.stop = True
server.shutdown()
server.server_close()

print("The page and the launcher")
page = (TELESMA / "tools" / "web" / "index.html").read_text(encoding="utf-8")
m = re.search(r"\nen: \{(.*?)\n\},\npl: \{(.*?)\n\}\};", page, re.S)
keys = [set(re.findall(r'(?:^|[\s{,])"?([A-Za-z_0-9?+]+)"?:"', part)) for part in (m.group(1), m.group(2))] if m else [set(), {1}]
ok(bool(m) and keys[0] == keys[1] and len(keys[0]) > 150,
   f"the page's languages hold the same keys (only en: {sorted(keys[0] - keys[1])[:5]}, only pl: {sorted(keys[1] - keys[0])[:5]})")
ok(not re.search(r'(?:src|href)="https?://', page) and "@import" not in page, "the page loads nothing from outside")
used = set(re.findall(r'T\("([a-z_]+(?:\.[a-z_0-9]+)*)"', page))
missing = [k for k in used if k.split(".")[-1] not in keys[0]]
ok(not missing, f"every text key the page asks for exists (missing: {sorted(missing)[:8]})")
launcher = TELESMA / "telesma.sh"
r = subprocess.run(["bash", str(launcher), "--web-only", "--port", "abc", root], capture_output=True, text=True, env=ENV)
ok(r.returncode == 2 and "--port takes a number" in r.stderr, "the launcher refuses a port that is no number")
r = subprocess.run(["bash", str(launcher), "--help"], capture_output=True, text=True, env=ENV)
ok("--web" in r.stdout and "--host" in r.stdout, "the launcher's help names --web and --host")
r = subprocess.run([sys.executable, str(TELESMA / "tools" / "telesma-web.py"), tempfile.gettempdir(), "--json"],
                   capture_output=True, text=True, env=ENV)
ok(r.returncode == 2 and "not a Telesma project" in r.stderr, "a directory without telesma/ is refused with a hint")

shutil.rmtree(root, ignore_errors=True)
shutil.rmtree(bare, ignore_errors=True)
shutil.rmtree(os.environ["CLAUDE_CONFIG_DIR"], ignore_errors=True)
print()
if FAILURES:
    print(f"FAILED: {len(FAILURES)}")
    sys.exit(1)
print("OK — all checks passed")
