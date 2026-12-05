"""The improve mode's arithmetic and memory (mode 5, section 16), for tools/telesma-task.py.

A project that finished its plan is improved in cycles against goals the person set in
`## Improve` of telesma/config.md. A goal is a number a command prints, a direction and a target:

    - **Goals**:
      - coverage | higher | 85 | 0.5 | `scripts/coverage.sh`
      - search p95 ms | lower | 120 | 5 | `python3 bench/search.py`
        name     | higher|lower | target | minimal gain | command

One cycle = one hypothesis on its own branch (`telesma/improve/<n>-<goal>`): the script measures
every goal before, the model proposes and builds one change through the usual channel
(telesma/changes/ → plan → next / done), the script runs the full suite and measures again. The
branch is merged only when the chosen goal gained at least its minimal gain (or reached a target
that was nearer than that) and no other goal lost more than its own; otherwise the branch stays as it is and the base branch never sees the change.

What was tried is kept where the next cycle reads it, written by the script only, on the base
branch, for accepted and rejected attempts alike:

    telesma/state/IMPROVE.md      `## Goal changes` and `## Rejected hypotheses` (one line each, never
                                  rotated) and
                                  `## Attempts` (whole entries, the newest KEEP_ENTRIES; older ones
                                  go to IMPROVE_ARCHIVE.md, written before the file is shortened)
    telesma/state/IMPROVE.jsonl   one row per attempt with the numbers, the goal as it was defined then,
                                  the model and the Telesma version that made it, the base commit; one
                                  `event: goals` row whenever the goals of ## Improve differ from the
                                  last ones recorded — what a later reader needs to say what was the
                                  aim in a period and which attempts are worth taking again

A rejected attempt's code is kept for good under `refs/telesma/improve/<n>` (not a branch: it does not
show in the branch list, nothing prunes it, `git push origin 'refs/telesma/improve/*:refs/telesma/improve/*'`
shares it); the branch itself goes after `Keep rejected branches`.

The model judges nothing here: the verdict is the numbers. Stdlib only, Python 3.9+.
"""
import fnmatch
import hashlib
import json
import os
import re
import shutil
import statistics
import subprocess

import telesma_state as ts

LOG = "telesma/state/IMPROVE.md"
DATA = "telesma/state/IMPROVE.jsonl"
ARCHIVE = "telesma/state/IMPROVE_ARCHIVE.md"
STATE_FILES = (LOG, DATA, ARCHIVE)
BRANCH_PREFIX = "telesma/improve/"
KEEP_PREFIX = "refs/telesma/improve/"
SECTION = "Improve"
KEEP_ENTRIES = 30
MEASURE_TIMEOUT = int(os.environ.get("TELESMA_MEASURE_TIMEOUT", "900"))
SUITE_TRIES = 3               # red full suites at `improve finish` before the attempt is rejected
SIMILAR = 0.75                # share of common words that makes a hypothesis a repeat
BASH = shutil.which("bash")
NUMBER = re.compile(r"[-+]?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][-+]?\d+)?")
NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _./%-]{0,39}$")

HEADER = """# IMPROVE — attempts of the improve mode

Written by `telesma-task.py improve` only (the guard refuses an edit). One entry per cycle, kept
whether the change was merged or not: this file is what the next cycle reads to know which way
was already tried. A rejected attempt's code stays under `refs/telesma/improve/<cycle>` (and on
its branch for as long as `## Improve → Keep rejected branches` keeps it); its one line in the
list below stays. `telesma-task.py improve history` prints the whole record as a timeline.

## Notes for the cycles

## Goal changes

## Rejected hypotheses

## Attempts
"""
HEAD_LISTS = ("Notes for the cycles", "Goal changes")      # one-line lists above the attempts; never rotated


class MeasureError(Exception):
    pass


class Goal:
    def __init__(self, name, direction, target, gain, command):
        self.name, self.direction, self.target, self.gain, self.command = name, direction, target, gain, command

    def good(self, before, after):
        """How much better `after` is than `before`, in the goal's own direction (negative = worse)."""
        return (after - before) if self.direction == "higher" else (before - after)

    def reached(self, value):
        return value >= self.target if self.direction == "higher" else value <= self.target

    def gap(self, value):
        """Distance to the target relative to the numbers involved — goals in different units
        are compared by it."""
        return abs(self.target - value) / max(abs(self.target), abs(value), 1e-9)

    def describe(self):
        return f"{self.name} ({self.direction}, target {fmt(self.target)}, minimal gain {fmt(self.gain)})"


def fmt(x):
    if x is None:
        return "?"
    return f"{x:.6g}"


def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:30] or "goal"


# --- the config section ---------------------------------------------------------------------

def goal_items(cfg):
    """The list items under `- **Goals**:` of `## Improve` (comments and other fields skipped)."""
    out, inside = [], False
    for line in cfg.section(SECTION).split("\n"):
        m = ts.FIELD_RE.match(line)
        if m:
            inside = m.group(1).strip() == "Goals"
            continue
        if not inside or line.lstrip().startswith("<!--"):
            continue
        m = re.match(r"^\s+-\s+(.+?)\s*$", line)
        if m:
            out.append(m.group(1))
    return out


def goals(cfg):
    """([Goal], [error]) of `## Improve → Goals`."""
    out, errors, seen = [], [], set()
    for item in goal_items(cfg):
        parts = [p.strip() for p in item.split("|", 4)]
        if len(parts) != 5:
            errors.append(f"`{item}` — expected `name | higher|lower | target | minimal gain | `command``")
            continue
        name, direction, target, gain, command = parts
        command = command.strip().strip("`").strip()
        direction = direction.lower()
        try:
            target_n, gain_n = float(target), float(gain)
        except ValueError:
            errors.append(f"goal `{name}`: target and minimal gain are numbers (got `{target}`, `{gain}`)")
            continue
        if not NAME.match(name):
            errors.append(f"goal name `{name}`: letters, digits, space, `_ . / % -`, up to 40 characters")
        elif name.lower() in seen:
            errors.append(f"goal `{name}` is listed twice")
        elif direction not in ("higher", "lower"):
            errors.append(f"goal `{name}`: direction is `higher` or `lower` (got `{direction}`)")
        elif gain_n < 0:
            errors.append(f"goal `{name}`: the minimal gain is not negative")
        elif not command or command.startswith("["):
            errors.append(f"goal `{name}` has no command")
        else:
            seen.add(name.lower())
            out.append(Goal(name, direction, target_n, gain_n, command))
    return out, errors


def setting(cfg, label, default):
    """A whole-number field of the section; `all` / `none` = None (no limit)."""
    v = cfg.field(SECTION, label).strip().lower()
    if v in ("all", "none", "unlimited", "-"):
        return None
    try:
        return max(0, int(v))
    except ValueError:
        return default


def measure_files(root, goal_list, cfg=None):
    """Project files a goal's command (or the `Diagnostics` command) names: what the model must not
    edit while it is being measured by them (the guard asks this). Repository-relative paths."""
    out = set()
    base = os.path.realpath(root)
    for command in [g.command for g in goal_list] + ([diagnostics(cfg)] if cfg is not None else []):
        for token in re.split(r"[\s;&|()<>\"'=]+", command):
            if not token or token.startswith("-"):
                continue
            full = os.path.realpath(os.path.join(root, token))
            if full.startswith(base + os.sep) and os.path.isfile(full):
                out.add(os.path.relpath(full, base).replace(os.sep, "/"))
    return sorted(out)


def diagnostics(cfg):
    """`Diagnostics` of the section: a command that prints where the goals' numbers come from (per
    category, per fold, the slowest calls). Run by `improve details`, on request — never measured."""
    raw = (cfg.field(SECTION, "Diagnostics") or "").strip().strip("`").strip()
    return "" if raw.lower() in ("-", "none", "no") else raw


def protected_patterns(cfg):
    """`Protected paths` of the section: files, directories and globs the model does not change in
    a cycle although no goal's command names them — evaluation data, a fixed seed, a split."""
    raw = cfg.field(SECTION, "Protected paths")
    out = []
    for part in re.split(r"[,\n]", raw or ""):
        part = part.strip().strip("`").strip()
        if part and part.lower() not in ("-", "none", "no") and not part.startswith(("/", "..")):
            out.append(part.rstrip("/") if part != "/" else part)
    return out


def is_protected(rel, patterns):
    return any(rel == p or rel.startswith(p + "/") or fnmatch.fnmatch(rel, p) for p in patterns)


def measure_key(goal_list, runs):
    """What a kept measurement depends on besides the code: the goals as defined and the runs."""
    text = json.dumps([[g.name, g.direction, g.target, g.gain, g.command] for g in goal_list] + [runs], sort_keys=True)
    return hashlib.sha256(text.encode()).hexdigest()[:16]


# --- measuring ------------------------------------------------------------------------------

def parse_number(output):
    """The measurement is the last number on the last non-empty line the command printed."""
    lines = [l for l in (output or "").split("\n") if l.strip()]
    if not lines:
        return None
    found = NUMBER.findall(lines[-1])
    try:
        return float(found[-1]) if found else None
    except ValueError:
        return None


def median(values):
    return float(statistics.median(values))


def measure(root, goal, runs=1):
    """The goal's number: the median of `runs` runs."""
    return median(measure_runs(root, goal, runs))


def measure_runs(root, goal, runs=1):
    """The number of each of `runs` runs. MeasureError when a run fails, takes too long or prints
    no number."""
    values = []
    for _ in range(max(1, runs or 1)):
        argv = [BASH, "-c", goal.command] if BASH else goal.command
        try:
            r = subprocess.run(argv, shell=not BASH, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               timeout=MEASURE_TIMEOUT)
        except subprocess.TimeoutExpired:
            raise MeasureError(f"`{goal.command}` did not finish within {MEASURE_TIMEOUT} s")
        out = r.stdout.decode("utf-8", "replace")
        if r.returncode != 0:
            err = (out + r.stderr.decode("utf-8", "replace")).strip().split("\n")[-8:]
            raise MeasureError(f"`{goal.command}` failed (exit {r.returncode}):\n" + "\n".join(err))
        value = parse_number(out)
        if value is None:
            raise MeasureError(f"`{goal.command}` printed no number on its last line "
                               f"(last line: {out.strip().split(chr(10))[-1][:120]!r})")
        values.append(value)
    return values


def near_target(goal, value):
    """Reached, but by less than the minimal gain: closer to the target than the measure can tell."""
    return goal.reached(value) and abs(goal.target - value) < goal.gain


def worse(goal, a, b):
    return min(a, b) if goal.direction == "higher" else max(a, b)


def verdict(chosen, goal_list, before, after):
    """("accepted" | "rejected", reason). Accepted: the chosen goal gained at least its minimal
    gain (and more than nothing) — or reached its target from a value that was nearer to it than
    the minimal gain, where no cycle could gain that much without overshooting (logstat,
    2026-12-04: 0.66 → 0.58 s, target 0.6, minimal gain 0.1 was "no gain"). The caller measures a
    value that near the target twice and passes the worse one. And no other goal lost more than
    its own minimal gain."""
    for g in goal_list:
        if after.get(g.name) is None:
            return "rejected", f"measurement failed: {g.name}"
    lost = [g.name for g in goal_list if g.name != chosen.name and before.get(g.name) is not None
            and g.good(before[g.name], after[g.name]) < -g.gain and g.good(before[g.name], after[g.name]) < 0]
    gained = chosen.good(before[chosen.name], after[chosen.name])
    arrived = not chosen.reached(before[chosen.name]) and chosen.reached(after[chosen.name])
    if gained <= 0 or (gained < chosen.gain and not arrived):
        return "rejected", "no gain"
    if lost:
        return "rejected", "worsened " + ", ".join(lost)
    return "accepted", "gain" if gained >= chosen.gain else "reached the target"


# --- the memory -----------------------------------------------------------------------------

def all_rows(root):
    """Every row of IMPROVE.jsonl in file order: attempts (`cycle`) and goal changes (`event: goals`)."""
    out = []
    for line in (ts.read_text(os.path.join(root, DATA)) or "").split("\n"):
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict):
            out.append(row)
    return out


def rows(root):
    return [r for r in all_rows(root) if isinstance(r.get("cycle"), int)]


def goal_def(goal):
    return {"direction": goal.direction, "target": goal.target, "gain": goal.gain, "command": goal.command}


def recorded_goals(root):
    """The goals as last written to the record ({name: definition}), or None when never."""
    last = None
    for r in all_rows(root):
        if r.get("event") == "goals" and isinstance(r.get("goals"), dict):
            last = r["goals"]
    return last


def goal_changes(old, new):
    """One line per difference between two {name: definition} maps."""
    out = []
    for name in new:
        if name not in old:
            d = new[name]
            out.append(f"`{name}` added: {d['direction']}, target {fmt(d['target'])}, minimal gain {fmt(d['gain'])}, "
                       f"`{d['command']}`")
            continue
        o, d, parts = old[name], new[name], []
        if o.get("direction") != d["direction"]:
            parts.append(f"direction {o.get('direction')} → {d['direction']}")
        if o.get("target") != d["target"]:
            parts.append(f"target {fmt(o.get('target'))} → {fmt(d['target'])}")
        if o.get("gain") != d["gain"]:
            parts.append(f"minimal gain {fmt(o.get('gain'))} → {fmt(d['gain'])}")
        if o.get("command") != d["command"]:
            parts.append(f"command `{o.get('command')}` → `{d['command']}`")
        if parts:
            out.append(f"`{name}`: " + ", ".join(parts))
    out += [f"`{name}` removed (was: target {fmt(old[name].get('target'))}, `{old[name].get('command')}`)"
            for name in old if name not in new]
    return out


def record_goals(root, goal_list, date, commit=""):
    """Writes a goal-change row and its lines when ## Improve differs from the goals last recorded
    (the first time: the goals as found). Returns the files written, [] when nothing changed."""
    new = {g.name: goal_def(g) for g in goal_list}
    old = recorded_goals(root)
    if old == new:
        return []
    changes = goal_changes(old or {}, new)
    if not changes:
        return []
    row = {"event": "goals", "date": date, "goals": new, "changes": changes, "commit": commit}
    data_path = os.path.join(root, DATA)
    ts.atomic_write(data_path, (ts.read_text(data_path) or "") + json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    _head_list(root, "Goal changes", add=[f"- [{date}] {c}" for c in changes])
    return [DATA, LOG]


def _head_list(root, title, add=(), drop=None):
    """Appends lines to one of the lists above `## Rejected hypotheses` (and removes the lines
    `drop` matches). The lists are written in the order of HEAD_LISTS, made when the file is older."""
    log_path = os.path.join(root, LOG)
    head, rejected, blocks = _split(ts.read_text(log_path))
    body = head[:re.search(r"(?m)^## Rejected hypotheses[ \t]*$", head).start()]
    first = re.search(r"(?m)^## ", body)
    intro = (body[:first.start()] if first else body).rstrip("\n")
    lists, current = {t: [] for t in HEAD_LISTS}, None
    for line in (body[first.start():] if first else "").split("\n"):
        m = re.match(r"## (.+?)[ \t]*$", line)
        if m:
            current = m.group(1)
            lists.setdefault(current, [])
        elif line.strip() and current:
            lists[current].append(line)
    kept = [l for l in lists.setdefault(title, []) if not (drop and drop(l))]
    lists[title] = kept + list(add)
    text = intro + "".join(f"\n\n## {t}" + ("\n\n" + "\n".join(l) if l else "") for t, l in lists.items())
    ts.atomic_write(log_path, _join(text + "\n\n## Rejected hypotheses", rejected, blocks))


def _append_row(root, row):
    data_path = os.path.join(root, DATA)
    ts.atomic_write(data_path, (ts.read_text(data_path) or "") + json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def notes(every_row):
    """The notes in force (the person's, written with `improve note`), oldest first."""
    gone = {r.get("id") for r in every_row if r.get("event") == "note-drop"}
    return [r for r in every_row if r.get("event") == "note" and r.get("id") not in gone]


def note_line(row):
    return (f"- [{row['date']}] note {row['id']}" + (f" · `{row['goal']}`" if row.get("goal") else "")
            + (f" (follows `{row['follows']}`)" if row.get("follows") else "") + f" — {row['text']}")


def add_note(root, date, text, goal="", follows=""):
    """A note for the cycles: what a goal is for, where to begin, what not to try — or which earlier
    goal this one follows. Returns (its number, the files written)."""
    every = all_rows(root)
    n = max([r.get("id") or 0 for r in every if r.get("event") == "note"], default=0) + 1
    row = {"event": "note", "id": n, "date": date, "goal": goal, "follows": follows, "text": one_line(text, 300)}
    _append_row(root, row)
    _head_list(root, HEAD_LISTS[0], add=[note_line(row)])
    return n, [DATA, LOG]


def drop_note(root, n, date):
    if not any(r.get("id") == n for r in notes(all_rows(root))):
        return []
    _append_row(root, {"event": "note-drop", "id": n, "date": date})
    _head_list(root, HEAD_LISTS[0], drop=lambda l: re.match(rf"- \[[^\]]*\] note {n}\b", l))
    return [DATA, LOG]


def lineage(every_row, goal_name):
    """The goal and the goals it follows (a goal renamed because it is measured differently keeps
    what was learned under the old name), nearest first."""
    names, active = [goal_name], notes(every_row)
    while True:
        older = next((r["follows"] for r in active if r.get("goal") == names[-1] and r.get("follows")
                      and r["follows"] not in names), None)
        if not older:
            return names
        names.append(older)


def known_goals(every_row):
    out = set()
    for r in every_row:
        if isinstance(r.get("cycle"), int):
            out.add(r.get("goal"))
        elif r.get("event") == "goals":
            out.update(r.get("goals") or {})
    return out


def _join(head, rejected, blocks):
    return (head + "\n\n" + "\n".join(rejected) + ("\n\n" if rejected else "") + "## Attempts\n\n"
            + "\n\n".join(blocks)).rstrip("\n") + "\n"


def next_cycle(history, branches):
    numbers = [r["cycle"] for r in history]
    for b in branches:
        m = re.match(re.escape(BRANCH_PREFIX) + r"(\d+)-", b)
        if m:
            numbers.append(int(m.group(1)))
    return max(numbers, default=0) + 1


def streak(history, goal_name, since=0):
    """Rejected attempts in a row for the goal, counted back from the newest, among the cycles
    after `since` (the person's "go on" at a start begins the count again)."""
    n = 0
    for r in sorted(history, key=lambda r: r["cycle"], reverse=True):
        if r.get("goal") != goal_name or r["cycle"] <= since:
            continue
        if r.get("verdict") != "rejected":
            break
        n += 1
    return n


def goal_since(every_row, goal_name):
    """The last cycle before the goal's definition last changed (0 when it never did). A goal
    the person changed is a new goal, however small the change: its rejections in a row are
    counted from there."""
    last, since = 0, 0
    for r in every_row:
        if isinstance(r.get("cycle"), int):
            last = max(last, r["cycle"])
        elif r.get("event") == "goals" and any(c.startswith(f"`{goal_name}`") for c in r.get("changes") or []):
            since = last
    return since


def words(text):
    return {w for w in re.findall(r"[^\W_]{3,}", (text or "").lower())}


def repeated(history, goal_name, hypothesis):
    """The rejected attempt of the same goal this hypothesis repeats, or None."""
    new = words(hypothesis)
    if not new:
        return None
    for r in sorted(history, key=lambda r: r["cycle"], reverse=True):
        if r.get("goal") != goal_name or r.get("verdict") != "rejected":
            continue
        old = words(r.get("hypothesis"))
        if old and len(new & old) / len(new | old) >= SIMILAR:
            return r
    return None


def numbers_text(goal_list, before, after=None, only=None):
    parts = []
    for g in goal_list:
        if only and g.name != only:
            continue
        b = before.get(g.name)
        parts.append(f"{g.name}: {fmt(b)}" + (f" → {fmt(after.get(g.name))}" if after is not None else ""))
    return "; ".join(parts)


def one_line(text, limit=400):
    text = re.sub(r"\s+", " ", text or "").strip().replace("|", "/")
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def rejected_line(row):
    b, a = (row.get("before") or {}).get(row["goal"]), (row.get("after") or {}).get(row["goal"])
    return (f"- [{row['date']}] cycle {row['cycle']} · `{row['goal']}` — {one_line(row.get('hypothesis'), 200)} "
            f"→ {row.get('reason')} ({fmt(b)} → {fmt(a)})" + (f" · {row['model']}" if row.get("model") else "")
            + f" · `{row.get('keep') or row.get('ref')}`")


def entry(row, goal_list):
    chosen = next((g for g in goal_list if g.name == row["goal"]), None)
    after = row.get("after") or {}
    names = [g.name for g in goal_list]
    measured = "; ".join(f"{n}: {fmt((row.get('before') or {}).get(n))} → {fmt(after.get(n))}" for n in names)
    code = f"merge `{row['ref']}`" if row["verdict"] == "accepted" else f"branch `{row['ref']}`"
    if row.get("keep"):
        code += f", kept as `{row['keep']}`"
    if row.get("base_sha"):
        code += f" (from `{row['base_sha'][:9]}`)"
    made = ", ".join(x for x in (row.get("model"), f"Telesma {row['telesma']}" if row.get("telesma") else "") if x)
    lines = [f"### [{row['date']}] Cycle {row['cycle']} — {row['goal']}: {row['verdict']} ({row['reason']})",
             f"- **Goal**: {chosen.describe() if chosen else row['goal']}",
             f"- **Hypothesis**: {one_line(row.get('hypothesis'))}",
             f"- **Scope**: {one_line(row.get('scope'))}"]
    if row.get("again"):
        lines.append(f"- **Tried again because**: {one_line(row['again'])}")
    lines += [f"- **Measurements**: {measured}",
              f"- **Verdict**: {row['verdict']} — {row['reason']}",
              f"- **Conclusion**: {one_line(row.get('conclusion'))}",
              f"- **Code**: {code}"]
    if made:
        lines.append(f"- **Made by**: {made}")
    return "\n".join(lines)


def _split(text):
    """(head up to and including the `## Rejected hypotheses` line, its lines, the attempt blocks)."""
    m = re.search(r"(?m)^## Rejected hypotheses[ \t]*$", text or "")
    a = re.search(r"(?m)^## Attempts[ \t]*$", text or "")
    if not m or not a or a.start() < m.end():
        text = HEADER
        m = re.search(r"(?m)^## Rejected hypotheses[ \t]*$", text)
        a = re.search(r"(?m)^## Attempts[ \t]*$", text)
    blocks = [b.strip() for b in re.split(r"(?m)^(?=### \[)", text[a.end():]) if b.strip()]
    return text[:m.end()], [l for l in text[m.end():a.start()].split("\n") if l.strip()], blocks


def record(root, row, goal_list):
    """The attempt written to IMPROVE.jsonl and IMPROVE.md (the archive first). Returns the
    repository-relative files written."""
    written = [DATA, LOG]
    data_path = os.path.join(root, DATA)
    ts.atomic_write(data_path, (ts.read_text(data_path) or "") + json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    log_path = os.path.join(root, LOG)
    head, rejected, blocks = _split(ts.read_text(log_path))
    blocks.insert(0, entry(row, goal_list))
    if row["verdict"] == "rejected":
        rejected.append(rejected_line(row))
    if len(blocks) > KEEP_ENTRIES:
        archive_path = os.path.join(root, ARCHIVE)
        old = ts.read_text(archive_path) or "# IMPROVE — archive of older attempts (write-only, never read by a session)\n"
        ts.atomic_write(archive_path, old.rstrip("\n") + "\n\n" + "\n\n".join(blocks[KEEP_ENTRIES:]) + "\n")
        blocks = blocks[:KEEP_ENTRIES]
        written.append(ARCHIVE)
    ts.atomic_write(log_path, _join(head, rejected, blocks))
    return written


def timeline(root, goal=None, since=None, until=None, verdict=None, model=None):
    """The record as lines, oldest first: goal changes and attempts, filtered."""
    out = []
    for r in all_rows(root):
        date = r.get("date") or ""
        if (since and date < since) or (until and date > until):
            continue
        if r.get("event") == "goals":
            lines = [c for c in r.get("changes") or [] if not goal or f"`{goal}`" in c]
            if lines and not verdict and not model:
                out.append(f"[{date}] goals changed" + (f" (at `{r['commit'][:9]}`)" if r.get("commit") else "") + ":\n"
                           + "\n".join("    " + c for c in lines))
            continue
        if r.get("event") in ("note", "note-drop"):
            if verdict or model or (goal and r.get("goal") not in ("", None, goal) and r.get("event") == "note"):
                continue
            out.append(f"[{date}] " + (note_line(r)[len(f"- [{date}] "):] if r["event"] == "note"
                                       else f"note {r.get('id')} withdrawn"))
            continue
        if not isinstance(r.get("cycle"), int):
            continue
        if (goal and r.get("goal") != goal) or (verdict and r.get("verdict") != verdict) \
                or (model and model.lower() not in (r.get("model") or "unknown").lower()):
            continue
        d = r.get("goal_def") or {}
        b, a = (r.get("before") or {}).get(r["goal"]), (r.get("after") or {}).get(r["goal"])
        aim = f" (target {fmt(d.get('target'))}, minimal gain {fmt(d.get('gain'))})" if d else ""
        out.append(f"[{date}] cycle {r['cycle']} · `{r['goal']}`{aim} · {r.get('verdict')} ({r.get('reason')}) · "
                   f"{fmt(b)} → {fmt(a)} · {r.get('model') or 'model not recorded'}"
                   + (f" · Telesma {r['telesma']}" if r.get("telesma") else "")
                   + f" · `{r.get('keep') or r.get('ref')}`"
                   + f"\n    hypothesis: {one_line(r.get('hypothesis'), 300)}"
                   + (f"\n    again because: {one_line(r['again'], 200)}" if r.get("again") else "")
                   + f"\n    conclusion: {one_line(r.get('conclusion'), 300)}")
    return out


def by_other_model(history, current, goal=None):
    """Rejected attempts made by another model than `current`, or by one nobody recorded — the
    ones a newer model may take again. Newest first; every rejected one when `current` is unknown."""
    out = []
    for r in sorted(history, key=lambda r: r["cycle"], reverse=True):
        if r.get("verdict") != "rejected" or (goal and r.get("goal") != goal):
            continue
        if not current or r.get("model") != current:
            out.append(r)
    return out


def retry_note(found, current):
    """One sentence that tells the attempts of another model from those nobody recorded a model for."""
    other = [str(r["cycle"]) for r in found if r.get("model")]
    unknown = [str(r["cycle"]) for r in found if not r.get("model")]
    parts = []
    if other:
        parts.append(f"made by another model than the one working now ({current}): cycles " + ", ".join(other[:12]))
    if unknown:
        parts.append("with no model recorded (older Telesma, or no transcript on this machine): cycles "
                     + ", ".join(unknown[:12]))
    return "Rejected attempts " + "; ".join(parts) + "."


def history_text(root, goal_name, full=3, others=5):
    """What `improve next` prints for the chosen goal, one line per thing: the person's notes, every
    rejected hypothesis, the last attempts, and what the changes accepted for other goals did to
    this one. The whole entries are in the record (`improve history`)."""
    every = all_rows(root)
    names = lineage(every, goal_name)
    history = sorted((r for r in every if isinstance(r.get("cycle"), int)), key=lambda r: r["cycle"])
    mine = [r for r in history if r.get("goal") in names]

    def moved(r):
        name = next((n for n in names if n in (r.get("before") or {})), None)
        return f"{fmt(r['before'][name])} → {fmt((r.get('after') or {}).get(name))}" if name else "not measured then"

    out = []
    said = [r for r in notes(every) if r.get("goal") in ("", None) or r.get("goal") in names]
    if said:
        out.append("Notes from the person (the goals conversation):\n" + "\n".join(note_line(r) for r in said))
    if len(names) > 1:
        out.append("This goal follows " + ", ".join(f"`{n}`" for n in names[1:]) + ": measured differently, so the "
                   "old numbers do not compare with the new ones — what was learned does.")
    rejected = [rejected_line(r) for r in mine if r.get("verdict") == "rejected"]
    if rejected:
        out.append("Rejected hypotheses for this goal — do not take the same way again:\n" + "\n".join(rejected))
    if mine:
        out.append("The last attempts:\n" + "\n".join(
            f"- cycle {r['cycle']} · `{r['goal']}` · {r.get('verdict')} ({r.get('reason')}) · {moved(r)} — "
            f"{one_line(r.get('conclusion') or r.get('hypothesis'), 200)}" for r in mine[::-1][:full]))
    else:
        out.append("No attempt for this goal yet.")
    other = [r for r in history if r.get("goal") not in names and r.get("verdict") == "accepted"][::-1][:others]
    if other:
        out.append("Accepted for other goals (the same code may be what holds this one):\n" + "\n".join(
            f"- cycle {r['cycle']} · `{r['goal']}` · this goal: {moved(r)} — {one_line(r.get('hypothesis'), 140)}"
            for r in other))
    return "\n\n".join(out)
