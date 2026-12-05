#!/usr/bin/env python3
"""Self-test of the improve mode (mode 5): tools/telesma_improve.py, the `improve` commands of
tools/telesma-task.py and what tools/telesma-guard.py protects for it.

Every case builds a git project in a temp directory whose goals are numbers read from files, so a
"change" is a new number in a file. The trust record goes to a temp XDG_CONFIG_HOME. Nothing here
touches this repository.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

TELESMA = Path(__file__).resolve().parent.parent
TOOL = TELESMA / "tools" / "telesma-task.py"
GUARD = TELESMA / "tools" / "telesma-guard.py"
TEMPLATE = (TELESMA / "templates" / "config.md").read_text(encoding="utf-8")
REPORT = (TELESMA / "templates" / "REPORT.md").read_text(encoding="utf-8")
sys.path.insert(0, str(TELESMA / "tools"))
sys.path.insert(0, str(TELESMA / "templates" / "setup"))
import telesma_state as ts  # noqa: E402
import telesma_improve as ti  # noqa: E402
import trust  # noqa: E402

FAILURES = []
XDG = tempfile.mkdtemp(prefix="telesma-improve-xdg-")
ENV = dict(os.environ, XDG_CONFIG_HOME=XDG, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid",
           GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.invalid", TELESMA_TEST_TIMEOUT="60",
           CLAUDE_CONFIG_DIR=tempfile.mkdtemp(prefix="telesma-improve-claude-"))
ENV.pop("GIT_DIR", None)
PROJECTS = []
GOALS = ("  - score | higher | 10 | 1 | `cat score.t*`\n"
         "  - weight | lower | 5 | 1 | `bash measure/weight.sh`\n")
PLAN = "# Plan\n\n## Tasks\n\n### Phase 1: Start\n\n- [x] Task 1.1: The program\n"


def ok(cond, desc):
    print(("  ✓ " if cond else "  ✗ ") + desc)
    if not cond:
        FAILURES.append(desc)


def sh(d, *cmd, check=True):
    r = subprocess.run(list(cmd), cwd=d, env=ENV, capture_output=True, text=True)
    if check and r.returncode != 0:
        raise AssertionError(f"{cmd}: {r.stdout}{r.stderr}")
    return r


def config(goals=GOALS, **fields):
    t = TEMPLATE
    fields = dict({"Test command": "python3 -m unittest discover -s tests -q",
                   "Full suite command": "python3 -m unittest discover -s tests -q", "Linter/formatter": "none"}, **fields)
    for label, value in fields.items():
        t, n = re.subn(r"^- \*\*" + re.escape(label) + r"\*\*:.*$", f"- **{label}**: {value}", t, count=1, flags=re.M)
        assert n == 1, label
    assert t.count("- **Goals**:\n") == 1
    return t.replace("- **Goals**:\n", "- **Goals**:\n" + goals)


def restamp(d):
    """The person confirms the config on this machine (the launcher's trust gate)."""
    old = os.environ.get("XDG_CONFIG_HOME")
    os.environ["XDG_CONFIG_HOME"] = XDG
    trust.stamp(str(d), None)
    if old is None:
        del os.environ["XDG_CONFIG_HOME"]
    else:
        os.environ["XDG_CONFIG_HOME"] = old


def project(trusted=True, plan=PLAN, **cfg):
    d = Path(tempfile.mkdtemp(prefix="telesma-improve-"))
    PROJECTS.append(d)
    (d / "telesma" / "state").mkdir(parents=True)
    (d / "telesma" / "changes").mkdir()
    (d / "telesma" / "guidelines").mkdir()
    (d / "telesma" / "guidelines" / "general.md").write_text("# general\n", encoding="utf-8")
    (d / "telesma" / "state" / "PLAN.md").write_text(plan, encoding="utf-8")
    (d / "telesma" / "state" / "REPORT.md").write_text(REPORT, encoding="utf-8")
    (d / "telesma" / "state" / ".telesma-version").write_text("25\n", encoding="utf-8")
    (d / "telesma" / "config.md").write_text(config(**cfg), encoding="utf-8")
    (d / "tests").mkdir()
    (d / "tests" / "__init__.py").write_text("", encoding="utf-8")
    (d / "tests" / "test_base.py").write_text(
        "import pathlib\nimport unittest\n\nclass T(unittest.TestCase):\n    def test_ok(self):\n"
        "        self.assertFalse(pathlib.Path('broken').exists())\n", encoding="utf-8")
    (d / "measure").mkdir()
    (d / "measure" / "weight.sh").write_text("echo measuring\necho \"weight: $(cat weight.txt) kg in 3 files\" | sed 's/ in 3 files//'\n",
                                             encoding="utf-8")
    (d / "score.txt").write_text("5\n", encoding="utf-8")
    (d / "weight.txt").write_text("3\n", encoding="utf-8")
    (d / ".gitignore").write_text("__pycache__/\n", encoding="utf-8")
    sh(d, "git", "init", "-q", "-b", "main")
    sh(d, "git", "add", "-A")
    sh(d, "git", "commit", "-q", "-m", "init")
    if trusted:
        restamp(d)
    return d


def task(d, *args):
    r = subprocess.run([sys.executable, str(TOOL), *args], cwd=d, env=ENV, capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


def read(d, rel):
    return (d / rel).read_text(encoding="utf-8")


def branch(d):
    return sh(d, "git", "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()


def branches(d):
    return [b for b in sh(d, "git", "for-each-ref", "--format=%(refname:short)", "refs/heads/telesma/improve/").stdout.split()]


def build(d, n, files, goal="score"):
    """The cycle's work through the usual channel: the change request, the plan task, done."""
    name = f"improve-{n}-{goal}.md"
    (d / "telesma" / "changes").mkdir(exist_ok=True)     # git drops a directory left without a tracked file
    (d / "telesma" / "changes" / name).write_text(
        f"---\ndate: 2026-12-03\npriority: normal\nkind: correction\naffects: general\n---\n\n# What changes\n\nCycle {n}.\n",
        encoding="utf-8")
    rc, out = task(d, "changes")
    assert rc == 0 and name in out, out
    plan = read(d, "telesma/state/PLAN.md")
    phase = max(int(x) for x in re.findall(r"^### Phase (\d+):", plan, re.M)) + 1
    (d / "telesma" / "state" / "PLAN.md").write_text(
        plan + f"\n### Phase {phase}: Improve\n\n- [ ] Task {phase}.1: Improvement step (change: {name})\n", encoding="utf-8")
    rc, out = task(d, "changes-done", name, "--kind", "correction", "-m", f"cycle {n}")
    assert rc == 0, out
    rc, out = task(d, "next")
    assert rc == 0 and f"Task {phase}.1" in out, out
    for rel, text in files.items():
        (d / rel).write_text(text, encoding="utf-8")
    rc, out = task(d, "done")
    assert rc == 0, out
    return out


def cycle(d, files, hypothesis, conclusion="it did what it said", goal="score", extra=()):
    rc, out = task(d, "improve", "next")
    assert rc == 0 and "TELESMA IMPROVE: cycle" in out, out
    n = int(re.search(r"TELESMA IMPROVE: cycle (\d+)", out).group(1))
    rc, out = task(d, "improve", "begin", "--hypothesis", hypothesis, "--scope", "score.txt", *extra)
    assert rc == 0, out
    build(d, n, files, goal)
    return task(d, "improve", "finish", "-m", conclusion)


# --- the module -----------------------------------------------------------------------------

print("telesma_improve — goals, numbers, the verdict")
goal_list, errors = ti.goals(ts.Config(config()))
ok(not errors and [g.name for g in goal_list] == ["score", "weight"] and goal_list[1].command == "bash measure/weight.sh",
   "goals are read from the list under ## Improve → Goals, the command without its backticks")
ok(goal_list[0].direction == "higher" and goal_list[0].target == 10 and goal_list[0].gain == 1, "… with direction, target and minimal gain")
ok(ti.goals(ts.Config(config(goals="")))[0] == [], "the template's examples in comments are not goals")
piped, _ = ti.goals(ts.Config(config(goals="  - lint | lower | 0 | 1 | `npx eslint . -f json | python3 count.py`\n")))
ok(piped and piped[0].command == "npx eslint . -f json | python3 count.py", "a command may hold a pipe")
bad = ti.goals(ts.Config(config(goals="  - a | sideways | 1 | 1 | `x`\n  - b | higher | many | 1 | `x`\n  - c | higher | 1\n"
                                      "  - d | lower | 1 | 1 | `x`\n  - d | lower | 1 | 1 | `y`\n")))
ok(len(bad[1]) == 4 and [g.name for g in bad[0]] == ["d"], "a wrong direction, a non-number, a short line and a duplicate are errors")
ok(ti.parse_number("building…\n12 files\ncoverage: 81.5%\n") == 81.5 and ti.parse_number("TOTAL 10 20 7.25e1\n\n") == 72.5,
   "the measurement is the last number on the last non-empty line")
ok(ti.parse_number("done\n") is None and ti.parse_number("") is None, "no number = not measured")
s, w = goal_list
ok(ti.verdict(s, goal_list, {"score": 5, "weight": 3}, {"score": 6, "weight": 3}) == ("accepted", "gain"),
   "a gain of exactly the minimal gain is accepted")
ok(ti.verdict(s, goal_list, {"score": 5, "weight": 3}, {"score": 5.5, "weight": 3})[1] == "no gain"
   and ti.verdict(s, goal_list, {"score": 5, "weight": 3}, {"score": 4, "weight": 1})[1] == "no gain",
   "less than the minimal gain, or a loss, is no gain")
ok(ti.verdict(s, goal_list, {"score": 9.5, "weight": 3}, {"score": 10, "weight": 3}) == ("accepted", "reached the target")
   and ti.verdict(s, goal_list, {"score": 9.5, "weight": 3}, {"score": 9.9, "weight": 3})[1] == "no gain"
   and ti.verdict(s, goal_list, {"score": 10, "weight": 3}, {"score": 10.5, "weight": 3})[1] == "no gain"
   and ti.verdict(s, goal_list, {"score": 9.5, "weight": 3}, {"score": 10, "weight": 4.5})[1] == "worsened weight",
   "a target nearer than the minimal gain: reaching it is accepted, a smaller step short of it is not")
ok(ti.verdict(s, goal_list, {"score": 5, "weight": 3}, {"score": 8, "weight": 4.5})[1] == "worsened weight"
   and ti.verdict(s, goal_list, {"score": 5, "weight": 3}, {"score": 8, "weight": 4})[0] == "accepted",
   "another goal losing more than its own minimal gain rejects; within it, it is noise")
ok(ti.verdict(s, goal_list, {"score": 5, "weight": 3}, {"score": 8, "weight": None})[1] == "measurement failed: weight",
   "a goal that cannot be measured afterwards rejects")
ok(ti.verdict(w, goal_list, {"score": 5, "weight": 9}, {"score": 5, "weight": 7})[0] == "accepted",
   "for a `lower` goal less is the gain")
hist = [{"cycle": 1, "goal": "score", "verdict": "rejected", "hypothesis": "cache the parsed index between two requests"},
        {"cycle": 2, "goal": "score", "verdict": "accepted", "hypothesis": "x"},
        {"cycle": 3, "goal": "score", "verdict": "rejected", "hypothesis": "y"},
        {"cycle": 4, "goal": "weight", "verdict": "accepted", "hypothesis": "z"},
        {"cycle": 5, "goal": "score", "verdict": "rejected", "hypothesis": "q"}]
ok(ti.streak(hist, "score") == 2 and ti.streak(hist, "weight") == 0 and ti.streak(hist, "score", since=3) == 1,
   "rejected in a row is counted per goal, from the newest, after the person's last go-on")
ok(ti.repeated(hist, "score", "Cache the parsed index between requests")["cycle"] == 1
   and ti.repeated(hist, "score", "replace the linear scan with a hash lookup") is None
   and ti.repeated(hist, "weight", "cache the parsed index between two requests") is None,
   "a hypothesis in nearly the same words as a rejected one of the same goal is a repeat")
ok(ti.next_cycle(hist, ["telesma/improve/9-score", "main"]) == 10, "the cycle number follows the log and the branches")

# --- the gates ------------------------------------------------------------------------------

print("improve — what must hold before anything is measured")
d = project(trusted=False)
rc, out = task(d, "improve", "next")
ok(rc == 1 and "not confirmed on this machine" in out, "goals nobody confirmed on this machine are not run")
restamp(d)
(d / "telesma" / "config.md").write_text(read(d, "telesma/config.md").replace("`cat score.t*`", "`cat score.t*; echo 99`"),
                                         encoding="utf-8")
rc, out = task(d, "improve", "next")
ok(rc == 1 and "not confirmed" in out, "… nor a goal whose command changed since")
d = project(goals="")
rc, out = task(d, "improve", "next")
ok(rc == 1 and "no goal yet" in out, "without goals the mode says they are set with the person")
d = project(Repository="github")
rc, out = task(d, "improve", "status")
ok(rc == 1 and "Repository" in out, "with the GitHub integration the mode refuses (a cycle is a local branch)")
d = project(plan=PLAN + "- [ ] Task 1.2: Still to do\n")
rc, out = task(d, "improve", "next")
ok(rc == 0 and "plan is not finished" in out and branch(d) == "main", "an unfinished plan comes first")
d = project()
(d / "stray.txt").write_text("x\n", encoding="utf-8")
rc, out = task(d, "improve", "next")
ok(rc == 1 and "uncommitted" in out, "a cycle starts from a clean tree")
(d / "stray.txt").unlink()
(d / "telesma" / "guidelines" / "python.md").write_text("# python\n", encoding="utf-8")
rc, out = task(d, "improve", "next")
ok(rc == 0 and "TELESMA IMPROVE: cycle 1" in out and sh(d, "git", "status", "--porcelain").stdout == ""
   and "files updated by the launcher" in sh(d, "git", "log", "-1", "--format=%s").stdout,
   "what the launcher left uncommitted under telesma/ is committed on the base first, not on the cycle's branch")
d = project(goals="  - score | higher | 10 | 1 | `cat nothing-here.txt`\n")
rc, out = task(d, "improve", "next")
ok(rc == 0 and "TELESMA BLOCKED" in out and "cannot be measured" in read(d, "telesma/state/BLOCKED.md"),
   "a goal that cannot be measured on the code as it is blocks, with the reason")
d = project()
task(d, "session-mode", "improve")
rc, out = task(d, "next")
ok(rc == 0 and "improve next" in out and "TELESMA COMPLETE" not in out, "in the improve mode a finished plan leads to `improve next`")

# --- a rejected cycle -----------------------------------------------------------------------

print("improve — a cycle without gain leaves the base as it was")
d = project()
rc, out = task(d, "improve", "status")
ok(rc == 0 and "- score: 5 — target 10" in out and "- weight: 3 — target 5" in out and "reached" in out,
   "status measures every goal (a script's last line, a file's number)")
rc, out = task(d, "improve", "begin", "--hypothesis", "raise the score by tuning the scoring table", "--scope", "score.txt")
ok(rc == 1 and "improve next" in out, "begin needs a measured goal")
rc, out = task(d, "improve", "next")
ok(rc == 0 and "TELESMA IMPROVE: cycle 1 — goal `score`: 5 now, target 10" in out and "No attempt for this goal yet" in out,
   "next measures, takes the goal still open (weight is at its target) and shows its history")
ok("measure/weight.sh" in out, "… and names the files that measure, not to be touched")
ok(branch(d) == "main", "nothing is opened before the hypothesis")
rc, out = task(d, "improve", "begin", "--hypothesis", "faster", "--scope", "score.txt")
ok(rc == 1 and "one full sentence" in out, "a hypothesis is a sentence")
rc, out = task(d, "improve", "begin", "--hypothesis", "raise the score by tuning the scoring table", "--scope", "score.txt")
ok(rc == 0 and branch(d) == "telesma/improve/1-score" and "improve-1-score.md" in out, "begin opens the cycle's branch")
rc, out = task(d, "improve", "finish", "-m", "x")
ok(rc == 1 and "nothing was committed" in out, "finish with nothing built is refused")
rc, out = task(d, "improve", "next")
ok("is open on `telesma/improve/1-score`" in out, "a second next names the open cycle")
out = build(d, 1, {"score.txt": "5.5\n"})
ok("suite" not in out.lower().split("committed")[-1], "inside a cycle `done` does not ask for the phase suite")
rc, out = task(d, "next")
ok(rc == 0 and "improve finish" in out and "TELESMA COMPLETE" not in out, "when the cycle's tasks are done, next points at finish")
(d / "scratch.txt").write_text("x\n", encoding="utf-8")
rc, out = task(d, "improve", "finish", "-m", "tuned the table")
ok(rc == 1 and "uncommitted" in out, "finish measures what is committed")
(d / "scratch.txt").unlink()
rc, out = task(d, "improve", "finish", "-m", "tuned the table; half a point only")
ok(rc == 0 and "TELESMA IMPROVE REJECTED: cycle 1 — no gain" in out and "- score: 5 → 5.5" in out, "a gain under the minimal gain is rejected")
ok(branch(d) == "main" and read(d, "score.txt") == "5\n", "the base branch holds the old code")
ok("Phase 2" not in read(d, "telesma/state/PLAN.md") and not (d / "telesma/changes/processed").exists()
   and "improve-1-score.md" not in read(d, "telesma/state/REPORT.md"),
   "… and neither the plan task, the processed request nor the Change history entry")
ok(branches(d) == ["telesma/improve/1-score"]
   and "Phase 2" in sh(d, "git", "show", "telesma/improve/1-score:telesma/state/PLAN.md").stdout,
   "the attempt stays whole on its branch")
log = read(d, "telesma/state/IMPROVE.md")
ok("### [" in log and "Cycle 1 — score: rejected (no gain)" in log and "- **Hypothesis**: raise the score by tuning the scoring table" in log
   and "- **Measurements**: score: 5 → 5.5; weight: 3 → 3" in log and "- **Conclusion**: tuned the table; half a point only" in log
   and "- **Code**: branch `telesma/improve/1-score`" in log, "the attempt is written to IMPROVE.md with its numbers and conclusion")
ok(re.search(r"## Rejected hypotheses\n\n- \[\d{4}-\d\d-\d\d\] cycle 1 · `score` — raise the score.*→ no gain \(5 → 5\.5\)", log) is not None,
   "… and as one line under Rejected hypotheses")
data = [json.loads(l) for l in read(d, "telesma/state/IMPROVE.jsonl").strip().split("\n")]
row = data[-1]
ok(data[0].get("event") == "goals" and data[0]["goals"]["score"] == {"direction": "higher", "target": 10.0, "gain": 1.0, "command": "cat score.t*"}
   and re.search(r"## Goal changes\n\n- \[\d{4}-\d\d-\d\d\] `score` added: higher, target 10, minimal gain 1", log) is not None,
   "the goals are written to the record the first time a cycle is measured against them")
ok(row.get("goal_def", {}).get("target") == 10 and len(row.get("base_sha", "")) == 40 and "model" in row and "telesma" in row,
   "the attempt carries the goal as it was defined, the commit it started from, the model and the Telesma version")
kept = sh(d, "git", "rev-parse", "refs/telesma/improve/1").stdout.strip()
ok(row.get("keep") == "refs/telesma/improve/1" and kept == sh(d, "git", "rev-parse", "telesma/improve/1-score").stdout.strip()
   and "kept as `refs/telesma/improve/1`" in log, "a rejected attempt's code is kept under a ref that is not a branch")
ok(row["cycle"] == 1 and row["verdict"] == "rejected" and row["before"] == {"score": 5.0, "weight": 3.0} and row["after"]["score"] == 5.5,
   "IMPROVE.jsonl keeps the numbers")
ok(sh(d, "git", "status", "--porcelain").stdout == "" and "Telesma: improve 1 — score: rejected (no gain)" in sh(d, "git", "log", "-1", "--format=%s").stdout
   and ts.FOOTER in sh(d, "git", "log", "-1", "--format=%B").stdout, "the log is committed on the base, with the footer")

print("improve — the next cycle knows what was tried")
rc, out = task(d, "improve", "next")
ok("TELESMA IMPROVE: cycle 2" in out and "Rejected hypotheses for this goal" in out and "raise the score by tuning the scoring table" in out
   and "- cycle 1 · `score` · rejected (no gain) · 5 → 5.5 — tuned the table" in out and "### [" not in out
   and "improve history --goal \"score\"" in out, "next prints the rejected hypothesis and the last attempt, one line each, and where the rest is")
rc, out = task(d, "improve", "begin", "--hypothesis", "Raise the score by tuning the scoring table.", "--scope", "score.txt")
ok(rc == 1 and "repeats the hypothesis rejected in cycle 1" in out and branch(d) == "main", "the same hypothesis again is refused")
rc, out = task(d, "improve", "begin", "--hypothesis", "raise the score by tuning the scoring table", "--scope", "score.txt",
               "--again", "this time with the bonus rows too")
ok(rc == 0 and branch(d) == "telesma/improve/2-score", "… unless it says what is different")
build(d, 2, {"score.txt": "8\n", "weight.txt": "9\n"})
rc, out = task(d, "improve", "finish", "-m", "bonus rows raise the score but triple the weight")
ok(rc == 0 and "REJECTED: cycle 2 — worsened weight" in out and read(d, "weight.txt") == "3\n",
   "a gain paid for with another goal is rejected")
ok("- **Tried again because**: this time with the bonus rows too" in read(d, "telesma/state/IMPROVE.md"), "the reason for the retry is in the log")

print("improve — a cycle with gain is merged")
rc, out = cycle(d, {"score.txt": "8\n"}, "precompute the lookup so the score counts every row once")
ok(rc == 0 and "TELESMA IMPROVE ACCEPTED: cycle 3 merged into `main`" in out and read(d, "score.txt") == "8\n", "the branch is merged")
plan = read(d, "telesma/state/PLAN.md")
ok("- [x] Task 2.1: Improvement step (change: improve-3-score.md)" in plan and (d / "telesma/changes/processed/improve-3-score.md").is_file()
   and "improve-3-score.md" in read(d, "telesma/state/REPORT.md"), "with its plan task, its request and its history")
merge = sh(d, "git", "log", "--merges", "-1", "--format=%B").stdout
ok("Telesma: improve 3 — score: 5 → 8" in merge and "Hypothesis: precompute the lookup" in merge and ts.FOOTER in merge
   and "score: 5 → 8; weight: 3 → 3" in merge, "the merge commit carries the hypothesis and the measurements")
ok(branches(d) == ["telesma/improve/1-score", "telesma/improve/2-score"], "the merged branch is gone, the rejected ones stay")
log = read(d, "telesma/state/IMPROVE.md")
ok(log.index("Cycle 3 — score: accepted") < log.index("Cycle 2 — score: rejected") < log.index("Cycle 1 — score")
   and log.split("## Rejected hypotheses")[1].count("\n- [") == 2 and "- **Code**: merge `" in log, "the newest attempt is first; only rejected ones get a one-liner")
rc, out = cycle(d, {"score.txt": "10\n"}, "drop the rounding step that loses a point per group")
ok(rc == 0 and "ACCEPTED: cycle 4" in out and "(reached)" in out, "the next cycle starts from the merged state")
rc, out = task(d, "improve", "next")
ok(rc == 0 and "TELESMA COMPLETE — every goal of ## Improve is at its target" in out and branch(d) == "main",
   "every goal at its target ends the mode")

# --- tests, abandon, limits ------------------------------------------------------------------

print("improve — a red suite, an abandoned cycle, the stop")
d = project(**{"Stop after rejected": "2", "Keep rejected branches": "1"})
task(d, "improve", "next")
task(d, "improve", "begin", "--hypothesis", "inline the helper that the scorer calls in its loop", "--scope", "score.txt")
build(d, 1, {"score.txt": "9\n"})
(d / "broken").write_text("x\n", encoding="utf-8")
sh(d, "git", "add", "broken")
sh(d, "git", "commit", "-q", "-m", "break the suite")
rc1, out1 = task(d, "improve", "finish", "-m", "inlined")
rc2, out2 = task(d, "improve", "finish", "-m", "inlined")
ok(rc1 == 1 and "full suite is red" in out1 and "run 1 of 3" in out1 and rc2 == 1 and branch(d) == "telesma/improve/1-score",
   "a red full suite refuses finish and asks for a fix")
rc, out = task(d, "improve", "finish", "-m", "inlined, but it breaks the base test")
ok(rc == 0 and "REJECTED: cycle 1" in out and "stayed red" in out and branch(d) == "main" and not (d / "broken").exists()
   and "rejected (tests)" in read(d, "telesma/state/IMPROVE.md"), "the third red run rejects the attempt")
task(d, "improve", "next")
task(d, "improve", "begin", "--hypothesis", "replace the table scan with a dictionary keyed by group", "--scope", "score.txt")
(d / "half.txt").write_text("work in progress\n", encoding="utf-8")
rc, out = task(d, "improve", "abandon")
ok(rc == 1 and "-m" in out, "abandon wants the reason")
rc, out = task(d, "improve", "abandon", "-m", "the scan is not where the time goes")
ok(rc == 0 and branch(d) == "main" and not (d / "half.txt").exists()
   and "work in progress" in sh(d, "git", "show", "telesma/improve/2-score:half.txt").stdout,
   "abandon keeps the unfinished work on the branch and returns to the base")
ok("rejected (abandoned)" in read(d, "telesma/state/IMPROVE.md") and "the scan is not where the time goes" in read(d, "telesma/state/IMPROVE.md"),
   "… and is written as a rejected attempt with its reason")
ok(branches(d) == ["telesma/improve/2-score"], "Keep rejected branches: 1 leaves the newest only")
ok("work in progress" not in sh(d, "git", "show", "refs/telesma/improve/1:score.txt").stdout
   and sh(d, "git", "show", "refs/telesma/improve/1:score.txt").stdout == "9\n"
   and "work in progress" in sh(d, "git", "show", "refs/telesma/improve/2:half.txt").stdout,
   "… while the code of every rejected attempt, the pruned one too, stays under refs/telesma/improve/<n>")

rc, out = task(d, "improve", "next")
ok(rc == 0 and "TELESMA BLOCKED" in out and "Stop after rejected" in out and "rejected 2 times in a row" in out,
   "every open goal rejected `Stop after rejected` times stops the session")
rc, out = task(d, "session-start")
ok(rc == 3 and "Stop after rejected" in out, "the next start of the launcher sees the stop")
rc, out = task(d, "session-start", "--continue")
rc, out = task(d, "improve", "next")
ok(rc == 0 and "TELESMA IMPROVE: cycle 3" in out and "- [" in out, "after the person's go-on the count starts again, the history stays")

print("improve — the goals change, and the record says when and how")
c = d / "telesma" / "config.md"
c.write_text(read(d, "telesma/config.md").replace("score | higher | 10 | 1 |", "score | higher | 8 | 0.5 |"), encoding="utf-8")
sh(d, "git", "commit", "-qam", "the person lowers the target")
restamp(d)
before_rows = len(read(d, "telesma/state/IMPROVE.jsonl").strip().split("\n"))
rc, out = task(d, "improve", "next")
log = read(d, "telesma/state/IMPROVE.md")
ok("Goals of ## Improve changed" in out and "`score`: target 10 → 8, minimal gain 1 → 0.5" in out
   and re.search(r"- \[\d{4}-\d\d-\d\d\] `score`: target 10 → 8, minimal gain 1 → 0\.5\n\n## Rejected hypotheses", log) is not None,
   "a changed target and minimal gain are written under Goal changes before the next cycle")
ok(len(read(d, "telesma/state/IMPROVE.jsonl").strip().split("\n")) == before_rows + 1
   and sh(d, "git", "status", "--porcelain", "--", "telesma/state/IMPROVE.md").stdout == "", "… once, and committed")
rc, out = task(d, "improve", "status")
ok(rc == 0 and "score: rejected" not in out, "status: after the person's go-on the count of rejections in a row starts again")
rc, out = task(d, "improve", "history")
ok(rc == 0 and out.index("`score` added") < out.index("cycle 1 · `score` (target 10, minimal gain 1) · rejected (tests)")
   < out.index("cycle 2 · `score`") < out.index("`score`: target 10 → 8") and "2 attempt(s): 0 accepted, 2 rejected" in out
   and "refs/telesma/improve/1" in out, "history is the timeline: goal changes between the attempts, each with the goal as it was then")
rc, out = task(d, "improve", "history", "--verdict", "accepted")
ok(rc == 0 and "Nothing in the record matches" in out, "… with filters")
rc, out = task(d, "improve", "history", "--retry", "--model", "claude-new")
ok(rc == 0 and "with no model recorded" in out and "cycles 2, 1" in out and "another model" not in out.split("\n")[0] and "cycle 2" in out and "cycle 1" in out and "the scan is not where the time goes" in out,
   "--retry lists the rejected attempts another model made, with what they concluded; one with no model recorded is called that")
rows_ = [{"cycle": 1, "goal": "score", "verdict": "rejected", "model": "old"}, {"cycle": 2, "goal": "score", "verdict": "rejected"},
         {"cycle": 3, "goal": "score", "verdict": "rejected", "model": "new"}]
note = ti.retry_note(ti.by_other_model(rows_, "new"), "new")
ok("another model than the one working now (new): cycles 1" in note and "no model recorded" in note and "cycles 2" in note
   and "3" not in note, "the note tells another model's attempts from unrecorded ones and leaves out the current model's")

print("improve — a goal the person changed is a new goal: its rejections are counted from there")
d = project(**{"Stop after rejected": "1"})
task(d, "improve", "next")
task(d, "improve", "begin", "--hypothesis", "unroll the inner loop of the scorer for the common case", "--scope", "score.txt")
build(d, 1, {"score.txt": "5.5\n"})
task(d, "improve", "finish", "-m", "half a point")
rc, out = task(d, "improve", "status")
ok(rc == 0 and "score: rejected 1 time(s) in a row of the 1" in out and "set aside" in out, "status shows the count and that the goal is set aside")
c = d / "telesma" / "config.md"
c.write_text(read(d, "telesma/config.md").replace("score | higher | 10 | 1 |", "score | higher | 9.9 | 1 |"), encoding="utf-8")
sh(d, "git", "commit", "-qam", "a slightly different target")
restamp(d)
rc, out = task(d, "improve", "next")
ok(rc == 0 and "TELESMA IMPROVE: cycle 2" in out and "TELESMA BLOCKED" not in out and "target 10 → 9.9" in out
   and "unroll the inner loop" in out, "after a change of the goal, however small, the count starts again — the history stays")
rc, out = task(d, "improve", "status")
ok(rc == 0 and "score: rejected" not in out, "… and status says so")

# --- the person's own change request during a cycle -------------------------------------------

print("improve — a change request dropped in during a cycle is not the cycle's")
d = project()
task(d, "improve", "next")
task(d, "improve", "begin", "--hypothesis", "memoise the group totals instead of summing them per row", "--scope", "score.txt")
(d / "telesma" / "changes" / "new-export.md").write_text("---\npriority: normal\n---\n\n# What changes\n\nAn export.\n", encoding="utf-8")
build(d, 1, {"score.txt": "5.2\n"})
rc, out = task(d, "next")
ok("CHANGES PENDING" not in out and "improve finish" in out, "next does not hand it out inside the cycle")
rc, out = task(d, "changes-done", "new-export.md", "--kind", "feature", "-m", "x")
ok(rc == 1 and "waits until the cycle is closed" in out, "… and it cannot be processed there")
ok("new-export.md" not in sh(d, "git", "ls-files").stdout, "the cycle's commits do not carry it")
rc, out = task(d, "improve", "finish", "-m", "memoised; the sum was not the cost")
ok(rc == 0 and "REJECTED" in out and (d / "telesma/changes/new-export.md").is_file() and branch(d) == "main",
   "after a rejected cycle it is still there, on the base")
rc, out = task(d, "improve", "next")
ok("plan is not finished" in out, "… and comes first, as in mode 1")

# --- measures that misbehave ----------------------------------------------------------------

print("improve — a noisy measure, a lucky run, a measure that writes into the project")
SEQ = Path(tempfile.mkdtemp(prefix="telesma-improve-seq-"))


def sequence(name, numbers):
    """A measure command that prints the next number of `numbers` at every run (the last one repeats)."""
    (SEQ / name).write_text("0\n", encoding="utf-8")
    return (f"python3 -c \"import pathlib; p = pathlib.Path('{SEQ / name}'); n = int(p.read_text()); p.write_text(str(n + 1)); "
            f"v = {list(numbers)!r}; print(v[min(n, len(v) - 1)])\"")


d = project(goals=f"  - time | lower | 1.0 | 0.4 | `{sequence('lucky', [0.96, 1.3])}`\n")
rc, out = task(d, "improve", "next")
ok("the target is nearer (0.3) than the minimal gain (0.4)" in out,
   "a target nearer than the minimal gain is said: only an overshoot could be accepted")
ok(rc == 0 and "measuring again" in out and "TELESMA COMPLETE" not in out and "goal `time`: 1.3 now" in out,
   "a goal at its target by less than the minimal gain is measured again; one lucky run does not end the mode")
d = project(goals=f"  - time | lower | 1.0 | 0.4 | `{sequence('reached', [0.9, 0.95])}`\n")
rc, out = task(d, "improve", "next")
ok(rc == 0 and "TELESMA COMPLETE" in out and "- time: 0.95" in out, "reached twice is reached, with the worse of the two as its value")
d = project(goals=f"  - time | lower | 1.0 | 0.4 | `{sequence('noisy', [2.0, 2.9, 2.3])}`\n", **{"Measure runs": "3"})
rc, out = task(d, "improve", "next")
ok(rc == 0 and "TELESMA BLOCKED" in out and "noisier than the gain" in out and "differ by 0.9" in out and branch(d) == "main",
   "runs on the same code that differ by more than the minimal gain: no cycle on such numbers")
d = project(goals=f"  - time | lower | 1.0 | 0.4 | `{sequence('noisy2', [2.0, 2.9, 2.3])}`\n  - score | higher | 10 | 1 | `cat score.t*`\n",
            **{"Measure runs": "3"})
rc, out = task(d, "improve", "next")
ok(rc == 0 and "goal `score`" in out and "Set aside for this cycle" in out, "… while a steady goal is still open, it is taken instead")
d = project(goals="  - score | higher | 10 | 1 | `echo run >> tracked.log; cat score.t*`\n")
(d / "tracked.log").write_text("", encoding="utf-8")
sh(d, "git", "add", "tracked.log")
sh(d, "git", "commit", "-q", "-m", "a file the measure rewrites")
rc, out = task(d, "improve", "next")
ok(rc == 0 and "rewrote tracked file(s) tracked.log — put back" in out and read(d, "tracked.log") == ""
   and "TELESMA IMPROVE: cycle 1" in out, "a tracked file the measure rewrote is put back, and the cycle starts")
d = project(goals="  - score | higher | 10 | 1 | `touch report.xml; cat score.t*`\n")
rc, out = task(d, "improve", "next")
ok(rc == 0 and "TELESMA BLOCKED" in out and "report.xml" in out and ".gitignore" in out,
   "a new file the measure leaves, which git does not ignore, blocks with what to do")
d = project()
(d / ".coverage").write_text("data\n", encoding="utf-8")
sh(d, "git", "add", ".coverage")
sh(d, "git", "commit", "-q", "-m", "a data file committed by mistake")
sh(d, "git", "rm", "-q", "--cached", ".coverage")
(d / ".gitignore").write_text(read(d, ".gitignore") + ".coverage\n", encoding="utf-8")
rc, out = task(d, "commit", "--kind", "backlog", "-m", "stop tracking the coverage data file")
ok(rc == 0 and ".coverage" not in sh(d, "git", "ls-files").stdout and (d / ".coverage").is_file()
   and sh(d, "git", "status", "--porcelain").stdout == "",
   "a file taken out of the index and put into .gitignore is committed as removed (git add refused the ignored path)")
shutil.rmtree(SEQ, ignore_errors=True)

# --- with the quality checks on --------------------------------------------------------------

print("improve — with ## Checks on, the merge and the record pass the checks")
d = project(Enabled="yes")
shutil.copytree(TELESMA / "templates" / "checks", d / "telesma" / "checks")
sh(d, "git", "add", "-A")
sh(d, "git", "commit", "-q", "-m", "checks")
sh(d, sys.executable, str(d / "telesma" / "checks" / "telesma-checks.py"), "--baseline", str(d),
   "--templates", str(TELESMA / "templates" / "checks"), "--config-section")
restamp(d)
rc, out = cycle(d, {"score.txt": "8\n"}, "precompute the lookup so the score counts every row once")
ok(rc == 0 and "ACCEPTED: cycle 1" in out and "was not committed" not in out, "an accepted cycle: merged and recorded")
rc, out = cycle(d, {"score.txt": "8.2\n"}, "skip the second pass over rows that already have a group")
ok(rc == 0 and "REJECTED: cycle 2" in out and "was not committed" not in out
   and sh(d, "git", "status", "--porcelain").stdout.split() in ([], ["??", "telesma/state/CHECKS.jsonl"]),
   "a rejected cycle after a merge: the record is committed, nothing but this machine's check log is left")

# --- the guard ------------------------------------------------------------------------------

print("guard — the record and the measure are not the model's to edit")


def guard(d, path, old="3", new="4"):
    r = subprocess.run([sys.executable, str(GUARD)], capture_output=True, text=True,
                       input=json.dumps({"tool_name": "Edit", "cwd": str(d),
                                         "tool_input": {"file_path": str(d / path), "old_string": old, "new_string": new}}),
                       env=dict(ENV, CLAUDE_PROJECT_DIR=str(d)))
    return json.loads(r.stdout)["hookSpecificOutput"]["permissionDecision"] if r.stdout.strip() else None


task(d, "session-mode", "improve")
ok(guard(d, "telesma/state/IMPROVE.md") == "deny" and guard(d, "telesma/state/IMPROVE.jsonl") == "deny",
   "an edit of IMPROVE.md / IMPROVE.jsonl is refused")
ok(guard(d, "measure/weight.sh") == "deny", "with a goal measured (the improve mode), an edit of a file its command names is refused")
ok(guard(d, "weight.txt") is None, "the code under measurement is free to change")
task(d, "improve", "next")
task(d, "session-mode", "plan")
ok(guard(d, "measure/weight.sh") is None,
   "another mode, no cycle open: the measure script is an ordinary file again (the person fixes it in a bugfix chat)")
g = project()
ok(guard(g, "measure/weight.sh") is None, "outside the improve mode the same file is an ordinary file")

# --- a measure that is expensive: numbers reused while nothing changed ---------------------------

print("improve — a measurement is reused while the code and the goals are as measured")
counter = Path(tempfile.mkdtemp(prefix="telesma-improve-count-")) / "runs"
PROJECTS.append(counter.parent)


def runs():
    return len(counter.read_text().split()) if counter.exists() else 0


d = project(goals=f"  - score | higher | 10 | 1 | `echo r >> {counter}; cat score.t*`\n")
task(d, "improve", "next")
task(d, "improve", "begin", "--hypothesis", "vectorise the scoring of a whole batch at once", "--scope", "score.txt")
build(d, 1, {"score.txt": "5.5\n"})
task(d, "improve", "finish", "-m", "half a point")
ok(runs() == 2, "a cycle measures before and after")
rc, out = task(d, "improve", "next")
ok(rc == 0 and "the numbers are reused" in out and "TELESMA IMPROVE: cycle 2 — goal `score`: 5 now" in out and runs() == 2,
   "after a rejected cycle the base is as measured: the next cycle does not measure it again")
task(d, "improve", "begin", "--hypothesis", "cache the per-group weights between two scoring passes", "--scope", "score.txt")
build(d, 2, {"score.txt": "8\n"})
rc, out = task(d, "improve", "finish", "-m", "three points")
ok("ACCEPTED" in out and runs() == 3, "the cycle's own result is always measured")
rc, out = task(d, "improve", "next")
ok(rc == 0 and "the numbers are reused" in out and "`score`: 8 now" in out and runs() == 3,
   "after a merge the base is the tree that was just measured: its numbers are reused too")
(d / "weight.txt").write_text("4\n", encoding="utf-8")
sh(d, "git", "commit", "-qam", "the person changes code between cycles")
rc, out = task(d, "improve", "next")
ok(rc == 0 and "reused" not in out and runs() == 4, "any other change of the code is measured")
c = d / "telesma" / "config.md"
c.write_text(read(d, "telesma/config.md").replace("- **Reuse measurements**: yes", "- **Reuse measurements**: no"), encoding="utf-8")
sh(d, "git", "commit", "-qam", "always measure")
restamp(d)
task(d, "improve", "next")
before_runs = runs()
rc, out = task(d, "improve", "next")
ok(rc == 0 and "reused" not in out and runs() == before_runs + 1, "Reuse measurements: no measures before every cycle")

# --- what the goals are judged on ---------------------------------------------------------------

print("improve — protected paths and the measure's own files are not a cycle's to change")
d = project(**{"Protected paths": "data/, seed.txt, golden/*.json"})
(d / "data").mkdir()
(d / "data" / "eval.txt").write_text("hard cases\n", encoding="utf-8")
(d / "seed.txt").write_text("7\n", encoding="utf-8")
sh(d, "git", "add", "-A")
sh(d, "git", "commit", "-qm", "evaluation data")
rc, out = task(d, "improve", "next")
ok(rc == 0 and "data" in out.split("## Then")[1] and "seed.txt" in out.split("## Then")[1], "next names the protected paths with the measure's files")
task(d, "improve", "begin", "--hypothesis", "weigh the rare classes higher when the score is summed", "--scope", "score.txt")
build(d, 1, {"score.txt": "9\n", "data/eval.txt": "easy cases\n"})
rc, out = task(d, "improve", "finish", "-m", "four points")
ok(rc == 0 and "REJECTED: cycle 1 — changed what measures: data/eval.txt" in out and branch(d) == "main"
   and read(d, "score.txt") == "5\n" and read(d, "data/eval.txt") == "hard cases\n",
   "a cycle that changed a protected file is rejected before it is measured, whatever it gained")
ok("rejected (changed what measures: data/eval.txt)" in read(d, "telesma/state/IMPROVE.md"), "… and the record says why")
task(d, "improve", "next")
task(d, "improve", "begin", "--hypothesis", "skip the normalisation pass for inputs that are already normal", "--scope", "score.txt")
build(d, 2, {"score.txt": "9\n", "measure/weight.sh": "echo 1\n"})
rc, out = task(d, "improve", "finish", "-m", "four points")
ok(rc == 0 and "changed what measures: measure/weight.sh" in out, "the same for a file a goal's command names, written by any tool")
task(d, "session-mode", "improve")
ok(guard(d, "data/eval.txt") == "deny" and guard(d, "seed.txt") == "deny" and guard(d, "golden/a.json") == "deny"
   and guard(d, "score.txt") is None, "the guard refuses an edit under Protected paths (a directory, a file, a glob) and nothing else")
task(d, "session-mode", "plan")
ok(guard(d, "data/eval.txt") is None, "outside the improve mode they are the person's ordinary files")

print("improve — the person's notes reach the cycle, and a renamed goal keeps what was learned")
d = project()
rc, out = task(d, "improve", "note", "-m", "A missed risky case costs more than a false alarm.", "--goal", "nothing")
ok(rc == 1 and "is not a goal" in out and not (d / "telesma/state/IMPROVE.md").exists(), "a note for a goal that does not exist is refused")
rc, out = task(d, "improve", "note", "-m", "The score is what users see first.\nBegin with the table.", "--goal", "score")
ok(rc == 0 and "note 1 · `score` — The score is what users see first. Begin with the table." in read(d, "telesma/state/IMPROVE.md")
   and sh(d, "git", "status", "--porcelain").stdout == "" and "Telesma: improve: note" in sh(d, "git", "log", "-1", "--format=%s").stdout,
   "a note is one line of the record, committed")
task(d, "improve", "note", "-m", "Nothing may slow the start.")
rc, out = task(d, "improve", "next")
ok(rc == 0 and "Notes from the person" in out and "note 1 · `score`" in out and "note 2 — Nothing may slow the start." in out,
   "next shows the notes of the chosen goal and the general ones")
task(d, "improve", "begin", "--hypothesis", "sort the table once instead of at every call", "--scope", "score.txt")
rc, out = task(d, "improve", "note", "-m", "too late")
ok(rc == 1 and "a cycle is open" in out, "no note while a cycle is open (the record is the base's)")
build(d, 1, {"score.txt": "8\n"})
rc, out = task(d, "improve", "finish", "-m", "sorting once gave three points")
ok(rc == 0 and "ACCEPTED" in out, "(a cycle accepted for `score`)")
ok("## Notes for the cycles\n\n- [" in read(d, "telesma/state/IMPROVE.md") and "## Goal changes\n\n- [" in read(d, "telesma/state/IMPROVE.md")
   and read(d, "telesma/state/IMPROVE.md").index("## Notes for the cycles") < read(d, "telesma/state/IMPROVE.md").index("## Goal changes")
   < read(d, "telesma/state/IMPROVE.md").index("## Rejected hypotheses"), "notes and goal changes are lists above the attempts")
text = ti.history_text(str(d), "weight")
ok("No attempt for this goal yet" in text and "Accepted for other goals" in text and "- cycle 1 · `score` · this goal: 3 → 3 — sort the table" in text
   and "note 2" in text and "note 1" not in text, "another goal sees what was accepted meanwhile and what it did to its own number")
(d / "telesma" / "config.md").write_text(read(d, "telesma/config.md").replace("  - score | higher | 10 | 1 |", "  - score_cv | higher | 10 | 1 |"),
                                         encoding="utf-8")
sh(d, "git", "commit", "-qam", "the score is measured on five folds now")
restamp(d)
rc, out = task(d, "improve", "note", "-m", "Mean of five folds now.", "--goal", "score_cv", "--follows", "scor")
ok(rc == 1 and "not an earlier goal" in out and "score" in out, "--follows takes a goal the record knows")
rc, out = task(d, "improve", "note", "-m", "Mean of five folds now; cycle 1 was judged on one set.", "--goal", "score_cv", "--follows", "score")
ok(rc == 0 and "note 3 · `score_cv` (follows `score`)" in out, "a renamed goal is tied to the one it follows")
rc, out = task(d, "improve", "next")
ok(rc == 0 and "goal `score_cv`" in out and "This goal follows `score`" in out and "- cycle 1 · `score` · accepted (gain) · 5 → 8 — sorting once" in out
   and "note 1 · `score`" in out and "No attempt for this goal yet" not in out,
   "the renamed goal starts with the attempts and the notes of the old name")
ok(ti.streak(ti.rows(str(d)), "score_cv") == 0, "… and with no rejection counted")
rc, out = task(d, "improve", "status")
ok(rc == 0 and "note 3" in out and "--drop" in out, "status lists the notes")
rc, out = task(d, "improve", "note", "--drop", "2")
ok(rc == 0 and "note 2 —" not in read(d, "telesma/state/IMPROVE.md") and "note 1 ·" in read(d, "telesma/state/IMPROVE.md")
   and '"note-drop"' in read(d, "telesma/state/IMPROVE.jsonl"), "a withdrawn note leaves the list; the data keeps that it was said")
rc, out = task(d, "improve", "history")
ok("note 2 — Nothing may slow the start." in out and "note 2 withdrawn" in out and "follows `score`" in out, "the history shows notes as they came and went")
rc, out = task(d, "improve", "note", "--drop", "2")
ok(rc == 1 and "no note 2" in out, "a note is withdrawn once")

print("improve — where a number comes from is asked for, not pushed")
d = project()
rc, out = task(d, "improve", "details")
ok(rc == 1 and "names no command" in out, "without Diagnostics there is nothing to run")
rc, out = task(d, "improve", "next")
ok("improve details" not in out, "… and next does not offer it")
d = project(**{"Diagnostics": "`sh measure/report.sh`"})
(d / "measure" / "report.sh").write_text("for i in $(seq 1 200); do echo \"row $i\"; done\necho 'fold 2: 76 of 100'\n", encoding="utf-8")
sh(d, "git", "add", "-A")
sh(d, "git", "commit", "-qm", "a report")
rc, out = task(d, "improve", "next")
ok(rc == 0 and "improve details` (where the number comes from)" in out and "fold 2" not in out and "measure/report.sh" in out.split("## Then")[1],
   "next names the command and protects its file; the report itself is not printed")
rc, out = task(d, "improve", "details")
ok(rc == 0 and out.rstrip().endswith("fold 2: 76 of 100") and "row 1\n" not in out and "of 201 lines" in out, "details prints the end of the report")
task(d, "session-mode", "improve")
ok(guard(d, "measure/report.sh") == "deny", "the report's file is not a cycle's to edit")
shown = subprocess.run([sys.executable, str(TELESMA / "templates" / "setup" / "trust.py"), "show", str(d)], capture_output=True, text=True,
                       env=dict(ENV, XDG_CONFIG_HOME=XDG)).stdout
ok("sh measure/report.sh" in shown, "the trust gate shows the Diagnostics command with the goals")

for x in PROJECTS:
    shutil.rmtree(x, ignore_errors=True)
shutil.rmtree(XDG, ignore_errors=True)
shutil.rmtree(ENV["CLAUDE_CONFIG_DIR"], ignore_errors=True)
print()
if FAILURES:
    print(f"FAILED: {len(FAILURES)}")
    sys.exit(1)
print("OK — all checks passed")
