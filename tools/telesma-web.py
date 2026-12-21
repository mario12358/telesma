#!/usr/bin/env python3
"""The web view: one project's state in a browser, read-only, live.

    telesma-web.py [PROJECT] [--port N] [--host ADDR] [--no-open]      serve (telesma.sh --web-only, --web)
    telesma-web.py [PROJECT] --json                      print the snapshot once and exit

What it is: a local HTTP server (127.0.0.1 only) with one page (tools/web/index.html) that shows
what the files Telesma keeps anyway say — the plan, the report, the release tags and their
scenario files, the usage record, the improve record, the check log, the logs of modes 2 and 3.
It has no store of its own and creates no file in the project: a restart rebuilds everything from
the files and from git.

What it never does: write to the project, run a command of the project (a goal of `## Improve` is
shown as last measured, never measured here), or — unless the person asks for it — serve anything
to another machine. The page is opened with a token in the address (a cookie afterwards); a
request without it, or with a `Host` that is not this server's, is refused — the judge log and the
transcripts behind the counters are this machine's data. From `PERMISSIONS.jsonl` only counters
leave this process, never a command.

A running session is the exception to "counters only", by the owner's decision: the live view
shows what the person asked, what the model said and every tool call with its command or pattern,
read from the end of the session's transcript and passed through telemetry's secret patterns. The
text of an edit, what a file holds and what a tool printed are never read into the snapshot (of a
failed call: its first line).

`--host ADDR` is the person's choice to listen elsewhere than 127.0.0.1 — for a session that runs
in a container or a VM whose loopback the browser cannot reach (`--host 0.0.0.0` there, the page
opened from the host machine under the container's address). The token is then the only thing
between the page and whoever can reach that address, and it travels unencrypted: for a private
network between a machine and its own containers, not for a shared one. A `Host` header must then
be an IP address or `localhost` with this server's port — a name is still refused, which is what
stops a page on the internet from reaching the view through the browser (DNS rebinding).

Live: a watcher compares the size and mtime of the files read (and of git's refs) once a second;
a change rebuilds the snapshot and every open page gets it over Server-Sent Events. One direction
is all a read-only view needs, and the standard library has no WebSocket.

The tokens parsed here are the contract of CLAUDE.md ("State files are a contract"): a change of
one of them changes this reader and tools/test-web.py too. Stdlib only, Python 3.9+.
"""
import argparse
import datetime
import hmac
import importlib.util
import ipaddress
import json
import mimetypes
import os
import re
import secrets
import socket
import subprocess
import sys
import threading
import time
import unicodedata
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import telesma_improve as ti      # noqa: E402
import telesma_state as ts        # noqa: E402
import telesma_usage as tu        # noqa: E402

PAGE = os.path.join(HERE, "web", "index.html")
DEFAULT_PORT = 4780
PORT_TRIES = 50
POLL_SECONDS = 1.0
ACTIVITY_TICK = 5                 # the work tree of a running session is looked at this often (seconds)
ACTIVITY_TAIL = 3_000_000         # bytes read from the end of the running session's transcript
ACTIVITY_STEPS = 14
ACTIVITY_EVENTS = 80              # messages and tool calls kept for the live view
SAY_LIMIT, PROMPT_LIMIT, DETAIL_LIMIT = 2000, 1200, 500
LIVE_TICK = 20                    # a running session's counters are recounted this often (seconds)
HEARTBEAT = 15
COOKIE = "telesma_web"
STATE = "telesma/state"
TITLE_LIMIT = 240
TEXT_LIMIT = 1200
FEED_LIMIT = 40
ARTIFACT_TYPES = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".webm", ".mp4", ".mov")
TEST_PATH = re.compile(r"(^|/)(tests?|__tests__|spec|e2e)/|(^|/)test_[^/]*$|[._-](test|spec)\.[A-Za-z]+$|_test\.[A-Za-z]+$")
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
TASK_SUBJECT = re.compile(r"^(?:Telesma: )?Task\b")      # the task tool's commit subject, with or without its prefix
STAMP = re.compile(r"(\d{4}-\d{2}-\d{2})(?:[ T](\d{2}:\d{2}))?")


# --- small helpers --------------------------------------------------------------------------

def read(root, rel):
    return ts.read_text(os.path.join(root, rel)) or ""


def cut(text, limit=TITLE_LIMIT):
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    return t if len(t) <= limit else t[:limit - 1].rstrip() + "…"


def no_comments(text):
    return re.sub(r"<!--.*?-->", "", text or "", flags=re.S)


def sections(text, level="## "):
    """{title: body} of the `## ` sections, in file order (comments stripped by the caller)."""
    out, title, buf = {}, None, []
    for line in (text or "").split("\n"):
        if line.startswith(level):
            if title is not None:
                out[title] = "\n".join(buf)
            title, buf = line[len(level):].strip(), []
        elif title is not None:
            buf.append(line)
    if title is not None:
        out[title] = "\n".join(buf)
    return out


def table_rows(body):
    """Cells of the table rows of a section, header and separator rows left out."""
    rows = []
    for line in (body or "").split("\n"):
        s = line.strip()
        if not s.startswith("|"):
            continue
        cells = [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", s)[1:-1]]
        if not any(cells) or all(re.fullmatch(r":?-{2,}:?", c or "--") for c in cells):
            continue
        rows.append(cells)
    return rows[1:] if rows else []


def fields(block):
    """`**Label**: value` and `- **Label**: value` lines of an entry → {label: value}."""
    out = {}
    for line in (block or "").split("\n"):
        m = re.match(r"^\s*(?:-\s*)?\*\*(.+?)\*\*\s*(?:\(optional\))?\s*:\s*(.*)$", line) \
            or re.match(r"^\s*(?:-\s*)?\*\*(.+?):\*\*\s*(.*)$", line)
        if m:
            out[m.group(1).strip()] = m.group(2).strip()
    return out


def dated_entries(text, level="## "):
    """Entries opened by `## YYYY-MM-DD[ HH:MM] — title` (DECISIONS, BUGFIXES, REVIEWS)."""
    out = []
    for title, body in sections(no_comments(text), level).items():
        m = STAMP.match(title)
        if not m:
            continue
        name = re.sub(r"^[\s—–-]+", "", title[m.end():]).strip()
        f = fields(body)
        rest = [l.strip() for l in body.split("\n") if l.strip() and not re.match(r"^\s*(?:-\s*)?\*\*.+?\*\*", l)]
        out.append({"date": m.group(1), "time": m.group(2) or "", "title": cut(name),
                    "fields": {k: cut(v, TEXT_LIMIT) for k, v in f.items()},
                    "lines": [cut(l, 400) for l in rest][:40]})
    out.sort(key=lambda e: (e["date"], e["time"]), reverse=True)
    return out


def git(root, *args):
    try:
        r = subprocess.run(["git", "-C", root, *args], capture_output=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return r.stdout.decode("utf-8", "replace") if r.returncode == 0 else ""


def git_dir(root):
    d = git(root, "rev-parse", "--absolute-git-dir").strip()
    return d or None


_ALIVE = {}


def alive(pid):
    """Whether the launcher that holds the lock still runs. On Windows the pid is Git Bash's own
    (not a Windows process id) and `os.kill(pid, 0)` there TERMINATES a process — so Bash is asked
    (`kill -0`, the test the launcher's own lock uses), at most once in five seconds."""
    if not str(pid).strip().isdigit():
        return False
    if os.name == "nt":
        at, value = _ALIVE.get(pid, (0, True))
        if time.time() - at > 5:
            try:
                value = bool(ti.BASH) and subprocess.run([ti.BASH, "-c", f"kill -0 {int(pid)}"], capture_output=True,
                                                         timeout=10).returncode == 0
            except (OSError, subprocess.TimeoutExpired):
                value = True                # not known: the lock directory exists, say so
            _ALIVE[pid] = (time.time(), value)
        return value
    try:
        os.kill(int(pid), 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except (OSError, OverflowError, ValueError):
        return False


def local(stamp):
    """An ISO stamp of any kind → `YYYY-MM-DD HH:MM` in this machine's time, or ''."""
    dt = tu.utc(stamp)
    return dt.astimezone().strftime("%Y-%m-%d %H:%M") if dt else ""


def tokens(usage):
    s = tu.sums(usage)
    s["total"] = sum(s.values())
    return s


def load_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def jsonl(path, limit=None):
    rows = []
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if isinstance(r, dict):
                    rows.append(r)
    except OSError:
        pass
    return rows[-limit:] if limit else rows


# --- the parts of the snapshot --------------------------------------------------------------

def part_project(root, cfg, plan_text):
    name = ""
    m = re.search(r"^- \*\*Name\*\*:[ \t]*(.+)$", plan_text, re.M)
    if m and not m.group(1).strip().startswith("["):
        name = m.group(1).strip()
    return {"name": cut(name or os.path.basename(os.path.abspath(root)), 80),
            "dir": os.path.basename(os.path.abspath(root)),
            "language": cfg.field("Project", "Language", "en").strip().lower()[:2] or "en",
            "clarified": ts.is_yes(cfg.field("Project", "Clarified")),
            "format": read(root, STATE + "/.telesma-version").strip(),
            "branch": git(root, "rev-parse", "--abbrev-ref", "HEAD").strip(),
            "head": git(root, "rev-parse", "--short", "HEAD").strip()}


def part_plan(root, plan):
    """Phases with their tasks; the tasks of archived phases come from PLAN_ARCHIVE.md."""
    archive = ts.Plan(read(root, STATE + "/PLAN_ARCHIVE.md"))
    phases = []
    for pid, p in plan.phases.items():
        src, items = plan, [o for o in plan.order if o["phase"] == pid]
        if p["archived"] and not items and pid in archive.phases:
            src, items = archive, [o for o in archive.order if o["phase"] == pid]
        tasks = []
        for o in items:
            line = src.lines[o["idx"]]
            block = src.block(o)
            tasks.append({"id": o["tid"] or "", "kind": "test" if re.match(r"^- \[.\]\s*\W*Test\b", line) else "task",
                          "title": cut(ts.title_of(line)), "done": o["done"],
                          "human": ts.WAITING_ON_HUMAN in line, "pr": o["pr"],
                          "requires": o["deps"], "tech": ts.tags(line, "tech"),
                          "change": ts.tags(line, "change"),
                          "ac": [cut(re.sub(r"^\s*-\s*AC:\s*", "", b), 300) for b in block[1:]
                                 if re.match(r"^\s*-\s*AC:", b)]})
        archived_ids = [t for t, v in plan.tasks.items() if v.get("archived") and v["phase"] == pid]
        total = len(tasks) or len(archived_ids)
        done = sum(1 for t in tasks if t["done"]) if tasks else len(archived_ids)
        title = re.sub(r"\s*—\s*✅.*$", "", p["title"]).strip()
        phases.append({"id": pid, "title": cut(title, 120), "done": done, "total": total,
                       "archived": p["archived"], "rework": ".Z" in pid, "tasks": tasks})
    done, total = plan.counts()
    return {"done": done, "total": total, "phases": phases, "errors": plan.errors[:10]}


def run_blocks(body):
    """Dated run paragraphs of `## Test status` (or of the archive): a paragraph opened by bold
    text carrying a date; a dateless one continues the run above it."""
    runs = []
    for para in re.split(r"\n\s*\n", body or ""):
        p = para.strip()
        if not p or p.startswith("|") or p.startswith("#"):
            continue
        m = re.match(r"^\*\*(.+?)\*\*", p, re.S)
        if m and DATE.search(m.group(1)):
            head = m.group(1)
            verdict = "red" if re.search(r"\bRED\b", head) else "green" if re.search(r"\bGREEN\b", head) else ""
            c = ts.parse_counts(p) or {}
            secs = re.search(r"\((\d+(?:\.\d+)?) ?s\)", p)
            runs.append({"date": DATE.search(head).group(0), "title": cut(head.rstrip(":"), 160), "verdict": verdict,
                         "text": cut(p[m.end():].lstrip(": "), 600), "pass": c.get("pass"), "fail": c.get("fail"),
                         "skip": c.get("skip"), "seconds": float(secs.group(1)) if secs else None})
        elif runs and m is None:
            runs[-1]["text"] = cut(runs[-1]["text"] + " " + p, 600)
    return runs


def part_tests(report, archive):
    body = report.get("Test status", "")
    table = {r[0]: r[1] for r in table_rows("| Metric | Value |\n" + "\n".join(
        l for l in body.split("\n") if l.strip().startswith("|") and "Metric" not in l)) if len(r) > 1}

    def num(key):
        try:
            return int(str(table.get(key, "")).strip())
        except ValueError:
            return None
    runs = run_blocks(archive.get("Test status", "")) + run_blocks(body)
    seen, uniq = set(), []
    for r in runs:
        k = (r["date"], r["title"])
        if k not in seen:
            seen.add(k)
            uniq.append(r)
    last = table.get("Last run", "").strip()
    return {"total": num("Total tests"), "pass": num("Pass"), "fail": num("Fail"), "skip": num("Skip"),
            "last_run": "" if last in ("-", "") else last, "runs": uniq[-60:]}


def history_rows(body):
    rows = []
    for c in table_rows(body):
        if len(c) < 6 or not re.match(r"^(Task|Test)\b", c[0]):
            continue
        m = STAMP.search(c[5])
        mins = re.search(r"\((\d+) min\)", c[5])
        tries = re.match(r"\d+", c[3])
        rows.append({"task": cut(c[0]), "label": tu.task_label(c[0]), "status": c[1], "tests": cut(c[2], 80),
                     "tries": int(tries.group(0)) if tries else None, "commit": c[4][:12],
                     "date": m.group(1) if m else "", "time": (m.group(2) or "") if m else "",
                     "minutes": int(mins.group(1)) if mins else None})
    return rows


def part_history(report, archive_text):
    """Task history rows, the archive first. A row is recognised by its shape, so the archive's own
    layout (whole `### Phase` subsections) needs no second parser."""
    rows = history_rows(no_comments(archive_text)) + history_rows(report.get("Task history", ""))
    seen, uniq = set(), []
    for r in rows:
        k = (r["task"], r["commit"])
        if k not in seen:
            seen.add(k)
            uniq.append(r)
    return uniq


def problem_entries(text):
    """`[date] …` entries of a problem log; an entry runs to the next one, a heading ends it."""
    out, cur = [], None
    for line in (text or "").split("\n"):
        m = re.match(r"^\s*(?:-\s*)?\[(\d{4}-\d{2}-\d{2})[^\]]*\]\s*(.*)$", line)
        if m:
            cur = {"date": m.group(1), "text": m.group(2).strip()}
            out.append(cur)
        elif line.startswith("#") or line.lstrip().startswith("|"):
            cur = None
        elif cur and line.strip():
            cur["text"] += " " + line.strip()
    return out


def part_problems(report, archive_text):
    """The problem log, older entries from the archive first (marked as such)."""
    old = problem_entries(no_comments(archive_text))
    new = problem_entries(report.get("Problem log", ""))
    seen, out = set(), []
    for e, archived in [(e, False) for e in new] + [(e, True) for e in old]:
        k = (e["date"], e["text"][:60])
        if k not in seen:
            seen.add(k)
            out.append({"date": e["date"], "text": cut(e["text"], 900), "archived": archived})
    out.sort(key=lambda e: e["date"])
    return out[-400:]


CHANGE_ENTRY = re.compile(r"^### (\d{4}-\d{2}-\d{2})\s+(.+?)\s*$")
CHANGE_TEXT = 6000


def change_file(root, rel, name):
    """One change file: its frontmatter, its first heading and its text as the person wrote it."""
    raw = read(root, f"{rel}/{name}")
    fm = ts.frontmatter(raw)
    body = no_comments(re.sub(r"^---\s*\n.*?\n---\s*(?:\n|$)", "", raw, count=1, flags=re.S)).strip()
    body = re.sub(r"\n{3,}", "\n\n", body)
    head = re.search(r"^#\s+(.+)$", body, re.M)
    title = head.group(1) if head else ""
    if not title or title.strip().lower() in ("what changes", "co się zmienia"):
        first = next((x.strip() for x in body.split("\n") if x.strip() and not x.startswith("#")), "")
        title = first or name
    if head and title == head.group(1):                # the heading is shown as the title already
        body = (body[:head.start()] + body[head.end():]).strip()
    if len(body) > CHANGE_TEXT:
        body = body[:CHANGE_TEXT].rstrip() + "\n…"
    return {"file": name, "title": cut(title, 160), "kind": fm.get("kind", "").lower(),
            "priority": fm.get("priority", "").lower(), "date": fm.get("date", ""),
            "affects": cut(fm.get("affects", ""), 200), "text": body}


def change_entries(text):
    """`### <date> <file>` entries wherever they sit — the report's section and the archive alike."""
    out, cur = [], None
    for line in no_comments(text).split("\n"):
        m = CHANGE_ENTRY.match(line)
        if m:
            cur = {"date": m.group(1), "file": m.group(2), "body": []}
            out.append(cur)
        elif line.startswith("## ") or line.startswith("### "):
            cur = None
        elif cur is not None:
            cur["body"].append(line)
    return out


def part_changes(root, report_text, archive_text, plan):
    """The queue of telesma/changes/, and what became of every request already taken: the
    Change history entry (report + archive), the request's own text from changes/processed/,
    and the plan tasks that carry `(change: <file>)`."""
    tasks = {}
    for p in plan["phases"]:
        for t in p["tasks"]:
            for name in t.get("change", []):
                tasks.setdefault(name, []).append({"id": t["id"], "title": t["title"], "done": t["done"],
                                                   "human": t["human"], "phase": p["id"]})

    def linked(name):
        return tasks.get(name) or tasks.get(name[:-3] if name.endswith(".md") else name + ".md") or []

    pending = []
    for name in ts.change_order(root, ts.pending_changes(root)):
        c = change_file(root, ts.CHANGES, name)
        c["tasks"] = linked(name)
        pending.append(c)
    processed = ts.CHANGES + "/processed"
    try:
        files = {n for n in os.listdir(os.path.join(root, processed)) if n.endswith(".md")}
    except OSError:
        files = set()
    done, seen = [], set()
    for e in change_entries(archive_text) + change_entries(report_text):
        name = e["file"].strip("`")
        if (e["date"], name) in seen:
            continue
        seen.add((e["date"], name))
        f = fields("\n".join(e["body"]))
        src = change_file(root, processed, name) if name in files else {}
        summary = f.get("Summary", "")
        done.append({"date": e["date"], "file": name, "title": src.get("title", ""),
                     "kind": (f.get("Kind", "") or src.get("kind", "")).lower(),
                     "priority": (f.get("Priority", "") or src.get("priority", "")).lower(),
                     "affects": cut(f.get("Affects", "") or src.get("affects", ""), 200),
                     "summary": cut(summary, 600), "source": cut(f.get("Bug source", ""), 120),
                     "detected": cut(f.get("Detected by", ""), 60),
                     "modified": cut(f.get("Modified pending tasks", ""), 200),
                     "rework": cut(f.get("New rework phase", ""), 200),
                     "withdrawn": summary.lower().startswith("withdrawn"),
                     "text": src.get("text", ""), "tasks": linked(name)})
    logged = {d["file"] for d in done}
    for name in sorted(files - logged):                # moved by hand, or its entry is gone
        c = change_file(root, processed, name)
        c.update({"summary": "", "source": "", "detected": "", "modified": "", "rework": "", "withdrawn": False,
                  "tasks": linked(name)})
        done.append(c)
    done.sort(key=lambda d: d["date"])
    kinds = {}
    for d in done:
        kinds[d["kind"] or "?"] = kinds.get(d["kind"] or "?", 0) + 1
    return pending, done, {"total": len(done), "kinds": kinds,
                           "open_tasks": sum(1 for d in done for t in d["tasks"] if not t["done"])}


def part_backlog(root):
    items = backlog_items(read(root, STATE + "/BACKLOG.md"))
    for it in backlog_items(read(root, STATE + "/BACKLOG_DONE.md")):
        it.update({"done": True, "archived": True})
        items.append(it)
    return items


def backlog_items(text):
    text = no_comments(text)
    text = re.sub(r"```.*?```", "", text, flags=re.S)
    items, cur = [], None
    for line in text.split("\n"):
        m = re.match(r"^- \[([^\]]*)\]\s*\*\*(.+?)\*\*(.*)$", line)
        if m:
            mark = m.group(1).strip()
            ticks = re.findall(r"`([^`]+)`", m.group(3))
            prio = next((t for t in ticks if re.fullmatch(r"P[0-3]", t)), "")
            cur = {"title": cut(m.group(2), 200), "done": mark.lower() == "x", "promoted": mark.startswith("→"),
                   "priority": prio, "area": next((t for t in ticks if t != prio), ""), "context": "",
                   "archived": False}
            items.append(cur)
        elif cur and re.match(r"^\s+-\s*\*\*(Context|Suggested solution)\*\*", line):
            f = fields(line)
            cur["context"] = cut(cur["context"] + " " + next(iter(f.values()), ""), 400)
        elif line.startswith("## "):
            cur = None
    return items


def part_questions(root):
    """Contradictions (S), assumptions (A) and questions (Q) with everything written under them."""
    text = no_comments(read(root, STATE + "/QUESTIONS.md"))
    if not text.strip():
        return {"state": "", "open": [], "total": 0, "entries": []}
    status = fields(sections(text).get("Status", ""))
    entries = []
    for title, body in sections(text, "### ").items():
        m = re.match(r"^([SAQ]\d+[a-z]?):\s*(.*)$", title)
        if m:
            f = fields(body.split("\n## ")[0])
            entries.append({"id": m.group(1), "title": cut(m.group(2), 300), "done": "✅" in f.get("Status", ""),
                            "fields": [[k, cut(v, TEXT_LIMIT)] for k, v in f.items() if k != "Status" and v.strip()]})
    return {"state": status.get("State", ""), "total": len(entries), "entries": entries[:400],
            "open": [{"id": e["id"], "title": e["title"], "done": False} for e in entries if not e["done"]][:40]}


def part_context(root):
    """PROJECT_CONTEXT.md: the two tables Telesma keeps (key decisions, known problems), rows
    rotated to CONTEXT_ARCHIVE.md included; the prose sections are read as a document."""
    cur = sections(no_comments(read(root, STATE + "/PROJECT_CONTEXT.md")))
    decisions, problems = [], []

    def take(rows, archived):
        for r in rows:
            r = [c for c in r]
            if len(r) >= 3 and DATE.search(r[0]):
                decisions.append({"date": DATE.search(r[0]).group(0), "decision": cut(r[1], TEXT_LIMIT),
                                  "reason": cut(" · ".join(c for c in r[2:] if c), TEXT_LIMIT),
                                  "pinned": "📌" in "".join(r), "archived": archived})
            elif len(r) == 2 and r[0] and r[0].lower() not in ("problem", "date"):
                problems.append({"problem": cut(r[0], TEXT_LIMIT), "solution": cut(r[1], TEXT_LIMIT),
                                 "pinned": "📌" in "".join(r), "archived": archived})
    for title, body in cur.items():
        if title.lower().startswith(("key decisions", "known problems")):
            take(table_rows(body), False)
    old = no_comments(read(root, STATE + "/CONTEXT_ARCHIVE.md"))
    take([r for r in table_rows("| x |\n" + old) if r], True)
    seen, uniq = set(), []
    for d in decisions:
        k = (d["date"], d["decision"][:60])
        if k not in seen:
            seen.add(k)
            uniq.append(d)
    uniq.sort(key=lambda d: d["date"], reverse=True)
    stack = [cut(l.lstrip("-* "), 300) for l in cur.get("Tech stack", "").split("\n") if l.strip()][:20]
    state = "\n".join(l for l in cur.get("Current state", "").split("\n")).strip()
    return {"decisions": uniq[:500], "problems": problems[:300], "stack": stack, "state": state[:3000]}


SECRET_LABEL = re.compile(r"key|token|secret|password|credential", re.I)


def part_config(root):
    """config.md as sections of `label: value`; a literal secret is never sent (a pointer to one —
    `env:`, `file:`, `cmd:` — is)."""
    out = []
    for title, body in sections(no_comments(read(root, ts.CONFIG))).items():
        rows = []
        for k, v in fields(body).items():
            if SECRET_LABEL.search(k) and v and not re.match(r"^(env:|file:|cmd:|built-in|none|-|\[)", v.strip(), re.I):
                v = "•••"
            rows.append([k, cut(v, 400)])
        if rows:
            out.append({"title": cut(title, 80), "rows": rows[:80]})
    return out


DOC_LIMIT = 400_000
DOC_COUNT = 300
SECRET_FILE = re.compile(r"(^|[._-])(env|secret|secrets|credential|credentials|password|passwords|token|tokens|key|keys)([._-]|$)", re.I)
DOC_GROUPS = (("project", "", False), ("docs", "docs", True), ("spec", "telesma/spec", True),
              ("state", STATE, False))
STATE_DOCS = {"PROJECT_CONTEXT.md": "state", "SPEC_INDEX.md": "spec", "SECURITY_MAP.md": "state", "IMPROVE.md": "state",
              "SURVEY.md": "state", "AS_BUILT.md": "state", "CHECK_EXCEPTIONS.md": "state"}


def doc_title(text, rel):
    m = re.search(r"^#\s+(.+)$", no_comments(text[:4000]), re.M)
    return cut(m.group(1).strip() if m else os.path.basename(rel), 120)


def doc_list(root):
    """The Markdown documents a reader may open: the root's, docs/, telesma/spec/, and of the
    state directory the context, the indexes and the archives. No source file, no file whose
    name looks like a secret, nothing that a symlink takes out of the project."""
    real_root = os.path.realpath(root)
    out = []

    def add(rel, group):
        path = os.path.join(root, rel)
        name = os.path.basename(rel)
        if not name.lower().endswith(".md") or SECRET_FILE.search(name[:-3]) or len(out) >= DOC_COUNT:
            return
        real = os.path.realpath(path)
        try:
            if os.path.commonpath([real, real_root]) != real_root or not os.path.isfile(real):
                return
            st = os.stat(real)
        except (OSError, ValueError):
            return
        with open(real, encoding="utf-8", errors="replace") as f:
            head = f.read(4000)
        out.append({"id": rel.replace(os.sep, "/"), "title": doc_title(head, rel), "group": group,
                    "size": st.st_size, "stamp": st.st_mtime_ns})

    for group, sub, deep in DOC_GROUPS:
        base = os.path.join(root, sub)
        if group == "state":
            try:
                names = sorted(os.listdir(base))
            except OSError:
                names = []
            for n in names:
                if n in STATE_DOCS:
                    add(f"{sub}/{n}", STATE_DOCS[n])
                elif n.endswith("_ARCHIVE.md") or n == "BACKLOG_DONE.md":
                    add(f"{sub}/{n}", "archive")
            continue
        for cur, dirs, files in os.walk(base):
            depth = os.path.relpath(cur, base).count(os.sep) + (0 if cur == base else 1)
            dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d != "node_modules") if deep and depth < 4 else []
            for n in sorted(files):
                add(os.path.relpath(os.path.join(cur, n), root), group)
    return out


def doc_text(root, rel):
    """A listed document's text, or None — the list is the only way in."""
    if not any(d["id"] == rel for d in doc_list(root)):
        return None
    text = read(root, rel)
    return text if len(text) <= DOC_LIMIT else text[:DOC_LIMIT] + "\n\n…"


SC_MARK = {"x": "ok", "X": "ok", "-": "broken", " ": "open"}
SC_FIELDS = {"kind": "kind", "steps": "steps", "expected": "expected", "failure signal": "failure",
             "reference": "reference", "measured value": "measured"}


def scenario_list(text):
    """The scenarios of a release file as written: `### N.M` blocks with their fields, closed by
    the `Result N.M` checkbox (what follows it is the tester's note); plain checkboxes of a section
    (preparation, regression) are its checks."""
    out, checks, area, cur, field, after = [], [], "", None, None, None
    for line in no_comments(text).split("\n"):
        s = line.strip()
        if line.startswith("## "):
            area, cur, field, after = cut(re.sub(r"^\d+\.\s*", "", line[3:]), 120), None, None, None
            continue
        if line.startswith("### "):
            m = re.match(r"^###\s+(\S+?\.\S+)\s+(.*)$", line)
            cur = {"id": m.group(1) if m else "", "title": cut(m.group(2) if m else line[4:], 240), "area": area,
                   "kind": "", "steps": [], "expected": "", "failure": "", "reference": "", "measured": "",
                   "mark": "", "result": "", "note": ""}
            out.append(cur)
            field, after = None, None
            continue
        r = re.match(r"^- \[( |x|X|-)\]\s*\*\*Result\s*([^*]*)\*\*\s*(?:[—–-]\s*)?(.*)$", line)
        if r:
            rid = r.group(2).strip()
            if cur is None or cur["mark"] or (cur["id"] and rid and cur["id"] != rid):
                cur = {"id": rid, "title": "", "area": area, "kind": "", "steps": [], "expected": "", "failure": "",
                       "reference": "", "measured": "", "mark": "", "result": "", "note": ""}
                out.append(cur)
            cur["mark"], cur["result"] = SC_MARK[r.group(1)], cut(r.group(3), 300)
            field, after = None, cur
            continue
        c = re.match(r"^- \[( |x|X|-)\]\s*(.+)$", line)
        if c and area and not area.lower().startswith("result"):
            checks.append({"area": area, "text": cut(c.group(2), 400), "mark": SC_MARK[c.group(1)]})
            cur, field, after = None, None, None
            continue
        if not s or s == "---":
            continue
        if after is not None:
            after["note"] = cut((after["note"] + " " + s).strip(), 600)
            continue
        if cur is None:
            continue
        f = re.match(r"^\*\*(.+?):\*\*\s*(.*)$", s) or re.match(r"^\*\*(.+?)\*\*:\s*(.*)$", s)
        if f and f.group(1).strip().lower() in SC_FIELDS:
            field, s = SC_FIELDS[f.group(1).strip().lower()], f.group(2).strip()
            if not s:
                continue
        if field == "steps":
            cur["steps"].append(cut(re.sub(r"^(?:\d+[.)]|[-*])\s*", "", s), 400))
        elif field:
            cur[field] = cut((cur[field] + " " + s).strip(), 600)
    for sc in out:
        sc["steps"] = sc["steps"][:30]
    return [sc for sc in out if sc["mark"] or sc["steps"] or sc["expected"]][:120], checks[:60]


def scenario_file(root, tag):
    text = read(root, f"docs/test-scenarios/{tag}.md")
    if not text:
        return None
    marks = re.findall(r"^- \[( |x|X|-)\]\s*\*\*Result", text, re.M)
    changes = []
    for title, body in sections(text).items():
        if title.lower().startswith("what this version changes"):
            changes = [cut(r[1], 300) for r in table_rows(body) if len(r) > 1 and r[1]]
    head = fields(text.split("\n---")[0])
    items, checks = scenario_list(text)
    return {"path": f"docs/test-scenarios/{tag}.md", "total": len(marks), "items": items, "checks": checks,
            "ok": sum(1 for m in marks if m in "xX"), "broken": marks.count("-"), "open": marks.count(" "),
            "changes": changes[:30], "scope": cut(head.get("Scope", ""), 400)}


def part_releases(root):
    """Release versions from the `v*` tags, newest first, and what lies after the newest."""
    raw = git(root, "for-each-ref", "--sort=-creatordate", "refs/tags/v*",
              "--format=%(refname:short)%00%(creatordate:iso-strict)%00%(contents)%01")
    tags = []
    for rec in raw.split("\x01"):
        parts = rec.strip("\n").split("\x00")
        if len(parts) == 3 and re.fullmatch(r"v\d+\.\d+\.\d+\S*", parts[0]):
            tags.append(parts)
    releases = []
    for i, (tag, date, message) in enumerate(tags):
        prev = tags[i + 1][0] if i + 1 < len(tags) else None
        subjects = [s for s in git(root, "log", "--format=%s", f"{prev}..{tag}" if prev else tag).split("\n") if s]
        message = re.sub(r"-----BEGIN PGP SIGNATURE-----.*", "", message, flags=re.S).strip()
        releases.append({"tag": tag, "date": local(date), "message": cut(message, TEXT_LIMIT), "previous": prev,
                         "commits": len(subjects), "tasks": sum(1 for s in subjects if TASK_SUBJECT.match(s)),
                         "fixes": sum(1 for s in subjects if re.match(r"^(?:Telesma: )?(Fix|Bugfix)\b", s, re.I)),
                         "scenarios": scenario_file(root, tag)})
    last = tags[0][0] if tags else None
    since = [s for s in git(root, "log", "--format=%s", f"{last}..HEAD" if last else "HEAD").split("\n") if s]
    return releases, {"since": last, "commits": len(since),
                      "tasks": [cut(re.sub(r"^Telesma: ", "", s), 160) for s in since if TASK_SUBJECT.match(s)][:40]}


def part_git_stats(root):
    """Commits and lines from `git log --numstat` (state files under telesma/ left out of the
    line counts: they are the bookkeeping, not the work)."""
    raw = git(root, "log", "--numstat", "--format=%x01%cs")
    days, commits, added, deleted, test_added = {}, 0, 0, 0, 0
    for block in raw.split("\x01")[1:]:
        lines = block.split("\n")
        day = lines[0].strip()
        commits += 1
        days[day] = days.get(day, 0) + 1
        for l in lines[1:]:
            p = l.split("\t")
            if len(p) != 3 or not p[0].isdigit() or p[2].startswith("telesma/"):
                continue
            added += int(p[0])
            deleted += int(p[1]) if p[1].isdigit() else 0
            if TEST_PATH.search(p[2]):
                test_added += int(p[0])
    return {"commits": commits, "added": added, "deleted": deleted, "test_added": test_added,
            "commit_days": days}


def recent_commits(root, limit=300):
    """The last commits with the files each touched (names and line counts, never contents)."""
    out, cur = [], None
    for line in git(root, "log", f"-{limit}", "--numstat", "--format=%x01%h%x02%cI%x02%s").splitlines():
        if line.startswith("\x01"):
            h, _, rest = line[1:].partition("\x02")
            stamp, _, subject = rest.partition("\x02")
            tid = re.search(r"\b(?:Task|Test)\s+(\d+[A-Z]?(?:\.Z\d+)?\.\d+)", subject)
            cur = {"hash": h, "ts": local(stamp), "subject": cut(re.sub(r"^Telesma: ", "", subject), 200),
                   "task": bool(TASK_SUBJECT.match(subject)), "tid": tid.group(1) if tid else "",
                   "added": 0, "deleted": 0, "files": [], "more": 0}
            out.append(cur)
        elif cur and line.strip():
            a, _, rest = line.partition("\t")
            d, _, name = rest.partition("\t")
            cur["added"] += int(a) if a.isdigit() else 0
            cur["deleted"] += int(d) if d.isdigit() else 0
            if len(cur["files"]) < 25:
                cur["files"].append([cut(name, 200), int(a) if a.isdigit() else None, int(d) if d.isdigit() else None])
            else:
                cur["more"] += 1
    return out


def work_tree(root):
    """Files changed and not committed. `--no-optional-locks`: status must not refresh the index —
    the view writes nothing, and a session next to it is using that index."""
    out = []
    for line in git(root, "--no-optional-locks", "status", "--porcelain").splitlines():
        if len(line) > 3:
            out.append({"code": line[:2].strip() or "?", "path": cut(line[3:].strip().strip('"'), 200)})
    return out


def newest_transcript(root):
    """The transcript the running session writes: the most recently changed top-level one."""
    try:
        d = tu.transcripts_dir(root)
        best = None
        for name in os.listdir(d) if d else []:
            if name.endswith(".jsonl"):
                p = os.path.join(d, name)
                st = os.stat(p)
                if best is None or st.st_mtime_ns > best[1]:
                    best = (p, st.st_mtime_ns, st.st_size)
        return best
    except OSError:
        return None


FILE_TOOLS = {"Read": "file_path", "Edit": "file_path", "Write": "file_path", "MultiEdit": "file_path",
              "NotebookEdit": "notebook_path"}
DETAIL_KEYS = ("command", "pattern", "query", "url", "prompt", "skill", "subject")
_SCRUB = []


def scrub(text, limit):
    """Text from a running session, for the page: secrets removed by the patterns telemetry uses
    (keys, tokens, URLs with credentials, e-mail addresses), control characters dropped, cut.
    When the patterns cannot be loaded nothing is shown — the text would go out unfiltered."""
    if not _SCRUB:
        try:
            spec = importlib.util.spec_from_file_location("telesma_telemetry", os.path.join(HERE, "telesma-telemetry.py"))
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            _SCRUB.append(mod.SECRETS)
        except Exception:                                        # noqa: BLE001
            _SCRUB.append(None)
    if _SCRUB[0] is None:
        return ""
    t = str(text or "")[:limit * 4]
    for pattern, to in _SCRUB[0]:
        t = pattern.sub(to, t)
    t = re.sub(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]", " ", t).strip()
    return t if len(t) <= limit else t[:limit - 1].rstrip() + "…"


def inside(root, path):
    """A path as the page shows it: relative when inside the project, the bare name otherwise."""
    full = os.path.realpath(path if os.path.isabs(path) else os.path.join(root, path))
    base = os.path.realpath(root)
    return cut(os.path.relpath(full, base), 160) if full.startswith(base + os.sep) else os.path.basename(full)


def step_target(root, name, args):
    """What a tool call is about, in a few words: a file's path, or the one-line description the
    model gave the call."""
    if not isinstance(args, dict):
        return ""
    if name in FILE_TOOLS:
        path = str(args.get(FILE_TOOLS[name]) or "")
        return inside(root, path) if path else ""
    if isinstance(args.get("description"), str):
        return scrub(args["description"], 160)
    if name in ("Grep", "Glob") and args.get("path"):
        return inside(root, str(args["path"]))
    return ""


def step_detail(args):
    """The call itself — the command, the pattern, the query. Never what a file holds: the text
    of an edit and the output of a tool stay in the transcript."""
    if not isinstance(args, dict):
        return ""
    for k in DETAIL_KEYS:
        if isinstance(args.get(k), str) and args[k].strip():
            return scrub(args[k], DETAIL_LIMIT)
    return ""


def said(content):
    """The text blocks of a message, harness reminders and command wrappers removed."""
    if isinstance(content, str):
        text = content
    else:
        text = "\n".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")
    text = re.sub(r"<(system-reminder|local-command-stdout|command-name|command-message|command-args|task-notification)>.*?</\1>",
                  "", text, flags=re.S)
    return text.strip()


def error_line(content):
    if isinstance(content, list):
        content = "\n".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")
    for line in str(content or "").splitlines():
        if line.strip():
            return scrub(line, 200)
    return ""


def transcript_activity(root, path):
    """The end of a session's transcript as the page shows it: what the person asked, what the
    model said, every tool call with how it ended, the session's own to-do list, and what it is
    doing this second."""
    out = {"events": [], "steps": [], "todos": [], "last": "", "idle_seconds": None, "state": "idle", "waiting_input": False,
           "title": "", "model": "", "context": None, "running_tools": [], "truncated": False}
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - ACTIVITY_TAIL))
            raw = f.read().decode("utf-8", "replace")
    except OSError:
        return out
    lines = raw.split("\n")
    out["truncated"] = size > ACTIVITY_TAIL
    events, by_id, todos, task_ids, last_stamp, state = [], {}, [], {}, None, "idle"
    for line in lines[1:] if out["truncated"] else lines:
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if not isinstance(r, dict) or r.get("isSidechain"):
            continue
        if r.get("type") == "ai-title" and isinstance(r.get("aiTitle"), str):
            out["title"] = scrub(r["aiTitle"], 120)
        stamp = tu.utc(r.get("timestamp"))
        when = stamp.astimezone().strftime("%Y-%m-%d %H:%M:%S") if stamp else ""
        if r.get("subtype") == "compact_boundary":
            events.append({"ts": when, "kind": "compact"})
        m = r.get("message")
        if not isinstance(m, dict) or r.get("type") not in ("user", "assistant"):
            continue
        if stamp:
            last_stamp = stamp
        content = m.get("content")
        blocks = content if isinstance(content, list) else []
        if m.get("role") == "assistant":
            if isinstance(m.get("model"), str) and not m["model"].startswith("<"):
                out["model"] = m["model"][:60]
            use = m.get("usage")
            if isinstance(use, dict):
                side = [use.get(tu.KEYS[k]) for k in tu.INPUT_SIDE]
                out["context"] = sum(v for v in side if isinstance(v, int)) or out["context"]
            text = said(blocks)
            if text:
                events.append({"ts": when, "kind": "say", "text": scrub(text, SAY_LIMIT)})
            used = False
            for b in blocks:
                if not isinstance(b, dict) or b.get("type") != "tool_use":
                    continue
                used = True
                name, args = str(b.get("name") or ""), b.get("input")
                step = {"ts": when, "kind": "tool", "tool": cut(name, 60), "target": step_target(root, name, args),
                        "detail": step_detail(args), "state": "running", "error": "", "_start": stamp}
                events.append(step)
                by_id[b.get("id")] = step
                if name == "TodoWrite" and isinstance(args, dict) and isinstance(args.get("todos"), list):
                    todos = [{"text": scrub(t.get("content"), 200), "status": str(t.get("status") or "pending")[:20]}
                             for t in args["todos"] if isinstance(t, dict)]
                elif name == "TaskCreate" and isinstance(args, dict):
                    item = {"text": scrub(args.get("subject") or args.get("description"), 200), "status": "pending"}
                    todos.append(item)
                    task_ids[b.get("id")] = item
                elif name == "TaskUpdate" and isinstance(args, dict):
                    item = task_ids.get(str(args.get("taskId")))
                    if item and args.get("status"):
                        item["status"] = str(args["status"])[:20]
            if used:
                state = "tool"
            elif any(isinstance(b, dict) and b.get("type") == "thinking" for b in blocks) and not text:
                state = "thinking"
            else:
                state = "waiting" if m.get("stop_reason") in ("end_turn", "stop_sequence") else "thinking"
        else:
            results = [b for b in blocks if isinstance(b, dict) and b.get("type") == "tool_result"]
            for b in results:
                step = by_id.get(b.get("tool_use_id"))
                if not step:
                    continue
                step["state"] = "error" if b.get("is_error") else "ok"
                if b.get("is_error"):
                    step["error"] = error_line(b.get("content"))
                if stamp and step["_start"]:
                    step["seconds"] = max(0, int((stamp - step["_start"]).total_seconds()))
                item = task_ids.pop(b.get("tool_use_id"), None)
                if item is not None:                             # "Task #3 created": later updates name it by that id
                    found = re.search(r"#(\d+)", error_line(b.get("content")))
                    task_ids[found.group(1) if found else str(len(todos))] = item
            text = "" if r.get("isMeta") else said(content if isinstance(content, str) else
                                                   [b for b in blocks if isinstance(b, dict) and b.get("type") == "text"])
            if text:
                events.append({"ts": when, "kind": "prompt", "text": scrub(text, PROMPT_LIMIT)})
            if results or text:
                state = "thinking"
    running = [e for e in events if e["kind"] == "tool" and e["state"] == "running"]
    if state != "waiting" and running:
        state = "tool"
    for e in events:
        e.pop("_start", None)
    out["todos"] = [t for t in todos if t["text"]][:40]
    out["events"] = events[-ACTIVITY_EVENTS:][::-1]
    out["steps"] = [e for e in out["events"] if e["kind"] == "tool"][:ACTIVITY_STEPS]
    out["running_tools"] = [e["tool"] for e in running][-6:]
    out["state"] = state
    out["waiting_input"] = state == "waiting"
    if last_stamp:
        out["last"] = last_stamp.astimezone().strftime("%Y-%m-%d %H:%M:%S")
        out["idle_seconds"] = max(0, int((tu.now_utc() - last_stamp).total_seconds()))
    return out


def session_view(row, live=False):
    u = row.get("usage") or {}
    return {"from": local(row.get("from")), "to": local(row.get("to")), "mode": str(row.get("mode") or ""),
            "minutes": row.get("minutes"), "wall_minutes": row.get("wall_minutes"), "tasks": row.get("tasks"),
            "tokens": tokens(u), "model": tu.main_model(u) or "", "tool_calls": u.get("tool_calls"),
            "tool_errors": u.get("tool_errors"), "compactions": u.get("compactions"),
            "peak_context": u.get("peak_context"), "live": live}


def part_usage(root, history):
    rows = tu.read_rows(root)
    task_rows = [r for r in rows if r.get("type") == "task"]
    sessions = [session_view(r) for r in rows if r.get("type") == "session"]
    sessions.reverse()
    by_day, by_model, by_phase, by_mode = {}, {}, {}, {}
    total = dict.fromkeys(("input", "output", "cache_read", "cache_write", "total"), 0)
    minutes = 0
    for r in rows:
        if r.get("type") != "session":
            continue
        u = r.get("usage") or {}
        t = tokens(u)
        for k in total:
            total[k] += t[k]
        minutes += r.get("minutes") or 0
        day = local(r.get("to"))[:10]
        d = by_day.setdefault(day, {"date": day, "minutes": 0, "tokens": 0, "tasks": 0, "sessions": 0})
        d["minutes"] += r.get("minutes") or 0
        d["tokens"] += t["total"]
        d["sessions"] += 1
        m = by_mode.setdefault(str(r.get("mode") or "?"), {"mode": str(r.get("mode") or "?"), "sessions": 0,
                                                             "minutes": 0, "tokens": 0, "tasks": 0})
        m["sessions"] += 1
        m["minutes"] += r.get("minutes") or 0
        m["tokens"] += t["total"]
        m["tasks"] += r.get("tasks") or 0
        for model, c in (u.get("models") or {}).items():
            b = by_model.setdefault(model, {"model": model, "tokens": 0, "output": 0, "turns": 0})
            b["tokens"] += sum(c.get(k, 0) for k in tu.FIELDS)
            b["output"] += c.get("output", 0)
            b["turns"] += c.get("turns", 0)
    for r in task_rows:
        t = tokens(r.get("usage"))
        day = local(r.get("to"))[:10]
        by_day.setdefault(day, {"date": day, "minutes": 0, "tokens": 0, "tasks": 0, "sessions": 0})["tasks"] += 1
        p = by_phase.setdefault(str(r.get("phase") or "?"), {"phase": str(r.get("phase") or "?"), "tasks": 0,
                                                               "minutes": 0, "tokens": 0})
        p["tasks"] += 1
        p["minutes"] += r.get("minutes") or 0
        p["tokens"] += t["total"]
    # A project whose usage record is younger than its history: the days come from the report too
    if history:
        seen = {d for d, v in by_day.items() if v["tasks"]}
        for h in history:
            if h["date"] and h["date"] not in seen:
                by_day.setdefault(h["date"], {"date": h["date"], "minutes": 0, "tokens": 0, "tasks": 0,
                                              "sessions": 0})["tasks"] += 1
    tries = {"1": 0, "2": 0, "3+": 0}
    for h in history:
        if h["tries"]:
            tries["1" if h["tries"] == 1 else "2" if h["tries"] == 2 else "3+"] += 1
    return {"sessions": sessions[:200], "tokens": total, "minutes": minutes,
            "by_day": sorted((v for k, v in by_day.items() if k), key=lambda v: v["date"])[-90:],
            "by_model": sorted(by_model.values(), key=lambda v: -v["tokens"]),
            "by_phase": list(by_phase.values()), "by_mode": sorted(by_mode.values(), key=lambda v: v["mode"]),
            "tries": tries, "recorded_tasks": len(task_rows), "has_record": bool(rows)}


def part_improve(root, cfg, session):
    goal_list, errors = ti.goals(cfg)
    every = ti.all_rows(root)
    cycles = [r for r in every if isinstance(r.get("cycle"), int)]
    if not goal_list and not cycles:
        return {"enabled": False, "goals": [], "cycles": [], "pending": None, "notes": [], "changes": []}
    pending = ((session.get("improve") or {}).get("pending")) or None
    stop_after = ti.setting(cfg, "Stop after rejected", 3)
    names = [g.name for g in goal_list]
    for r in cycles:
        for n in list((r.get("before") or {})) + list((r.get("after") or {})):
            if n not in names:
                names.append(n)
    defs = {g.name: g for g in goal_list}
    goals = []
    for name in names:
        g = defs.get(name)
        series, value, first = [], None, None
        for r in sorted(cycles, key=lambda r: r["cycle"]):
            before, after = (r.get("before") or {}).get(name), (r.get("after") or {}).get(name)
            if before is None and after is None:
                continue
            if first is None:
                first = before if before is not None else after
            accepted = r.get("verdict") == "accepted"
            value = after if accepted and after is not None else before if before is not None else value
            series.append({"cycle": r["cycle"], "date": r.get("date", ""), "value": value, "tried": after,
                           "verdict": r.get("verdict", ""), "chosen": r.get("goal") == name})
        if pending and name in (pending.get("baseline") or {}):
            value = pending["baseline"][name]
        mine = [r for r in cycles if r.get("goal") == name]
        streak = 0
        if g:
            try:
                since = max(int(session.get("improve_since") or 0), ti.goal_since(every, name))
                streak = ti.streak(cycles, name, since)
            except Exception:                                    # noqa: BLE001 — a view never fails on the record
                streak = 0
        reached = bool(g and value is not None and g.reached(value))
        goals.append({"name": name, "active": g is not None,
                      "direction": g.direction if g else "", "target": g.target if g else None,
                      "gain": g.gain if g else None, "value": value, "reached": reached,
                      "first": first if first is not None else value,
                      "set_aside": bool(g and not reached and stop_after and streak >= stop_after),
                      "streak": streak, "accepted": sum(1 for r in mine if r.get("verdict") == "accepted"),
                      "rejected": sum(1 for r in mine if r.get("verdict") == "rejected"), "series": series})
    view = [{"cycle": r["cycle"], "date": r.get("date", ""), "goal": r.get("goal", ""),
             "verdict": r.get("verdict", ""), "reason": cut(r.get("reason"), 160),
             "hypothesis": cut(r.get("hypothesis"), 600), "scope": cut(r.get("scope"), 300),
             "conclusion": cut(r.get("conclusion"), 600), "before": r.get("before") or {},
             "after": r.get("after") or {}, "model": r.get("model") or "", "telesma": r.get("telesma") or "",
             "ref": r.get("keep") or r.get("ref") or "", "again": cut(r.get("again"), 300)}
            for r in sorted(cycles, key=lambda r: r["cycle"], reverse=True)]
    changes = []
    for r in every:
        if r.get("event") == "goals":
            changes += [{"date": r.get("date", ""), "text": cut(c, 300)} for c in r.get("changes") or []]
    try:
        notes = [cut(ti.note_line(n), 400) for n in ti.notes(every)]
    except Exception:                                            # noqa: BLE001
        notes = []
    return {"enabled": True, "goals": goals, "cycles": view[:200], "errors": errors[:5], "notes": notes,
            "changes": changes[-40:], "stop_after": stop_after,
            "pending": {"cycle": pending.get("n"), "goal": pending.get("goal")} if pending else None}


def part_quality(root, cfg):
    enabled = ts.is_yes(cfg.field("Checks", "Enabled"))
    rows = jsonl(os.path.join(root, STATE, "CHECKS.jsonl"))
    checks, findings = {}, []
    for r in rows:
        name = str(r.get("check") or "?")
        c = checks.setdefault(name, {"check": name, "runs": 0, "last": "", "decision": "", "counts": {}})
        d = str(r.get("decision") or "")
        if r.get("rule") or r.get("file"):
            findings.append({"ts": str(r.get("ts", ""))[:16].replace("T", " "), "check": name,
                             "rule": str(r.get("rule") or ""), "file": str(r.get("file") or ""),
                             "line": r.get("line"), "decision": d, "point": str(r.get("point") or ""),
                             "message": cut(r.get("message"), 300), "head": str(r.get("head") or "")})
        else:
            c["runs"] += 1
        c["counts"][d] = c["counts"].get(d, 0) + 1
        if str(r.get("ts", "")) >= c["last"]:
            c["last"], c["decision"] = str(r.get("ts", "")), d
    for c in checks.values():
        c["last"] = c["last"][:16].replace("T", " ")
    exceptions = len(re.findall(r"^- `", no_comments(read(root, STATE + "/CHECK_EXCEPTIONS.md")), re.M))
    smap = sections(no_comments(read(root, STATE + "/SECURITY_MAP.md")))
    routes = table_rows(smap.get("Routes", ""))
    security = None
    if smap:
        security = {"routes": len(routes),
                    "public": sum(1 for r in routes if len(r) > 1 and re.search(r"anonymous|public", r[1], re.I)),
                    "unknown": sum(1 for r in routes if len(r) > 2 and "?" in (r[1] + r[2])),
                    "roles": len(table_rows(smap.get("Roles", ""))), "outbound": len(table_rows(smap.get("Outbound", "")))}
    judge = {}
    for r in jsonl(os.path.join(root, STATE, "PERMISSIONS.jsonl")):     # counters only — never a command
        d = str(r.get("decision") or "?")
        judge[d] = judge.get(d, 0) + 1
    return {"enabled": enabled, "checks": sorted(checks.values(), key=lambda c: c["check"]),
            "findings": findings[-60:][::-1], "exceptions": exceptions, "security": security, "judge": judge}


def part_artifacts(root, cfg):
    base = cfg.field("Visual artifacts", "Artifacts dir", "telesma/artifacts/").strip().strip("/") or "telesma/artifacts"
    out = {"screens": [], "flows": []}
    for kind in out:
        d = os.path.join(root, base, kind)
        try:
            names = sorted(n for n in os.listdir(d) if n.lower().endswith(ARTIFACT_TYPES))
        except OSError:
            continue
        out[kind] = [{"name": os.path.splitext(n)[0], "path": f"{base}/{kind}/{n}",
                      "video": n.lower().endswith((".webm", ".mp4", ".mov"))} for n in names[:200]]
    return out


def part_status(root, cfg, plan, session, gd):
    lock = os.path.join(root, STATE, ".telesma-lock")
    pid = read(root, STATE + "/.telesma-lock/pid").strip()
    running = os.path.isdir(lock) and alive(pid)
    blocked = no_comments(read(root, ts.BLOCKED)).strip()
    waiting = no_comments(read(root, ts.WAITING)).strip()
    done, total = plan.counts()
    mode = read(root, STATE + "/.telesma-lock/mode").strip() if running else ""
    if not mode and running and session.get("mode") == "improve":
        mode = "5"
    if blocked:
        state = "blocked"
    elif waiting:
        state = "waiting"
    elif running:
        state = "working"
    elif not ts.is_yes(cfg.field("Project", "Clarified")):
        state = "clarify"
    elif total and done == total:
        state = "done"
    else:
        state = "idle"
    now = None
    key = session.get("task")
    if running and key:
        item = plan.find(key)
        phase = item["phase"] if item else (key.get("phase") if isinstance(key, dict) else None)
        limits = session.get("limits") or {}
        now = {"task": cut(session.get("name") or ""), "phase": phase or "",
               "id": (item or {}).get("tid") or "",
               "phase_title": cut(plan.phases.get(phase, {}).get("title", ""), 120) if phase else "",
               "since": local(session.get("issued")), "attempt": session.get("issues") or 1,
               "max_attempts": limits.get("Max attempts per task"), "refusals": session.get("refusals") or 0,
               "committed": session.get("status") == "committed"}
    return {"state": state, "running": running, "mode": mode, "blocked": cut(blocked, TEXT_LIMIT),
            "waiting": cut(waiting, TEXT_LIMIT), "now": now, "last_task": cut(session.get("last") or ""),
            "session_started": local(session.get("started")) if running else "",
            "tasks_this_session": session.get("tasks_this_session") if running else None,
            "exhausted": cut((session.get("exhausted") or {}).get("reason"), 300),
            "e2e_pending": bool(gd and os.path.exists(os.path.join(gd, "telesma-task", "e2e-pending.json")))}


def attention(snap):
    """What waits for the person, most urgent first. Each item: kind, level (stop | act | info)
    and the numbers or text the page puts into its own sentence."""
    out = []
    st, plan = snap["status"], snap["plan"]
    if st["blocked"]:
        out.append({"kind": "blocked", "level": "stop", "text": st["blocked"]})
    if st["waiting"]:
        out.append({"kind": "waiting", "level": "act", "text": st["waiting"]})
    if st["e2e_pending"]:
        out.append({"kind": "e2e", "level": "act"})
    q = snap["questions"]
    if not snap["project"]["clarified"] and q["total"]:
        out.append({"kind": "questions", "level": "act", "n": len(q["open"]), "total": q["total"]})
    human = [t for p in plan["phases"] for t in p["tasks"] if t["human"] and not t["done"]]
    if human:
        out.append({"kind": "human_tasks", "level": "act", "n": len(human),
                    "items": [f"{t['id']} {t['title']}".strip() for t in human[:8]]})
    blocking = [f for f in snap["quality"]["findings"] if f["decision"].startswith("block")]
    latest = snap["quality"]["findings"][0]["head"] if snap["quality"]["findings"] else None
    blocking = [f for f in blocking if f["head"] == latest]
    if blocking:
        out.append({"kind": "findings", "level": "act", "n": len(blocking),
                    "items": [f"{f['check']}: {f['file']}" + (f":{f['line']}" if f["line"] else "") for f in blocking[:8]]})
    imp = snap["improve"]
    if imp["enabled"]:
        if imp["pending"] and not st["running"]:
            out.append({"kind": "improve_interrupted", "level": "act", "n": imp["pending"]["cycle"],
                        "goal": imp["pending"]["goal"]})
        open_goals = [g for g in imp["goals"] if g["active"] and not g["reached"]]
        if open_goals and all(g["set_aside"] for g in open_goals):
            out.append({"kind": "improve_stopped", "level": "act", "n": len(open_goals)})
    un, tests = snap["unreleased"], snap["tests"]
    green = bool(tests["runs"]) and tests["runs"][-1]["verdict"] == "green" and not tests["fail"]
    if un["commits"] and green and not st["blocked"] and plan["total"] and \
            any(p["total"] and p["done"] == p["total"] for p in plan["phases"]):
        out.append({"kind": "release_ready", "level": "info", "n": un["commits"], "since": un["since"] or ""})
    if snap["releases"]:
        r = snap["releases"][0]
        s = r["scenarios"]
        if s and s["broken"]:
            out.append({"kind": "scenarios_broken", "level": "act", "n": s["broken"], "tag": r["tag"]})
        elif s and s["open"]:
            out.append({"kind": "scenarios_open", "level": "info", "n": s["open"], "total": s["total"], "tag": r["tag"]})
    if snap["todo"]["changes"]:
        out.append({"kind": "changes", "level": "info", "n": len(snap["todo"]["changes"]),
                    "items": [c["title"] for c in snap["todo"]["changes"][:8]]})
    order = {"stop": 0, "act": 1, "info": 2}
    return sorted(out, key=lambda a: order[a["level"]])


def feed(snap):
    """One time line across the sources, newest first. `ts` is `YYYY-MM-DD HH:MM`, or a bare date
    for a source that keeps no time."""
    out = []
    for h in snap["history"]:
        if h["date"]:
            out.append({"ts": (h["date"] + " " + h["time"]).strip(), "kind": "task", "text": h["task"],
                        "ok": "✅" in h["status"] or h["status"].lower() in ("done", "ok"), "extra": h["tests"]})
    for r in snap["tests"]["runs"]:
        out.append({"ts": r["date"], "kind": "suite", "text": r["title"], "ok": r["verdict"] != "red", "extra": ""})
    for c in snap["changes_done"]:
        out.append({"ts": c["date"], "kind": "change", "text": c["summary"] or c["title"] or c["file"], "ok": True, "extra": c["kind"]})
    for d in snap["logs"]["decisions"]:
        out.append({"ts": (d["date"] + " " + d["time"]).strip(), "kind": "decision", "text": d["title"], "ok": True,
                    "extra": d["fields"].get("Kind", "")})
    for b in snap["logs"]["bugfixes"]:
        out.append({"ts": (b["date"] + " " + b["time"]).strip(), "kind": "bugfix", "text": b["title"], "ok": True, "extra": ""})
    for c in snap["improve"]["cycles"]:
        out.append({"ts": c["date"], "kind": "improve", "text": c["hypothesis"], "ok": c["verdict"] == "accepted",
                    "extra": f"{c['cycle']} · {c['goal']}"})
    for r in snap["releases"]:
        out.append({"ts": r["date"], "kind": "release", "text": r["tag"], "ok": True, "extra": ""})
    for c in snap["commits"]:
        if not c["task"] and c["ts"]:
            out.append({"ts": c["ts"], "kind": "commit", "text": c["subject"], "ok": True, "extra": c["hash"]})
    for s in snap["usage"]["sessions"]:
        if s["to"] and not s.get("live"):
            out.append({"ts": s["to"], "kind": "session", "text": s["mode"], "ok": True,
                        "extra": f"{s['tasks'] or 0}|{s['minutes'] or 0}"})
    out.sort(key=lambda e: (e["ts"][:10], e["ts"][11:]), reverse=True)     # within a day: timed entries first
    return out[:FEED_LIMIT]


# --- the snapshot ---------------------------------------------------------------------------

class Project:
    """One project's files → the snapshot the page shows. Git-derived parts are cached by the
    state of the refs: they cost a `git log`, the rest is file reads."""

    def __init__(self, root):
        self.root = os.path.abspath(root)
        self.git_dir = git_dir(self.root)
        self._git_key = None
        self._docs_tick, self._docs = None, []
        self.write = False
        self._git_parts = None
        self._live_key = None
        self._live = None
        self._activity_key = None
        self._activity = None

    def watched(self):
        root, out = self.root, []
        state = os.path.join(root, STATE)
        try:
            out += [os.path.join(state, n) for n in os.listdir(state)]
        except OSError:
            pass
        out += [os.path.join(root, ts.CONFIG), os.path.join(root, ts.CHANGES), os.path.join(root, "docs", "test-scenarios"),
                os.path.join(state, ".telesma-lock", "pid"), os.path.join(state, ".telesma-lock", "mode"),
                os.path.join(root, ts.CHANGES, "processed")]
        out += [os.path.join(root, ts.CHANGES, n) for n in ts.pending_changes(root)]
        out += [os.path.join(root, d["id"]) for d in self.docs()]
        try:
            d = os.path.join(root, "docs", "test-scenarios")
            out += [os.path.join(d, n) for n in os.listdir(d)]
        except OSError:
            pass
        if self.git_dir:
            g = self.git_dir
            out += [os.path.join(g, x) for x in ("HEAD", "packed-refs", "logs/HEAD", "refs/tags", "refs/heads",
                                                 "telesma-task/session.json", "telesma-task/e2e-pending.json",
                                                 "telesma-usage/usage.jsonl")]
        return out

    def running(self):
        pid = read(self.root, STATE + "/.telesma-lock/pid").strip()
        return bool(pid) and alive(pid)

    def signature(self):
        sig = []
        for p in self.watched():
            try:
                st = os.stat(p)
                sig.append((p, st.st_mtime_ns, st.st_size))
            except OSError:
                sig.append((p, 0, -1))
        run = self.running()
        if not run:
            return (tuple(sig), False)
        return (tuple(sig), True, int(time.time() // LIVE_TICK), int(time.time() // ACTIVITY_TICK), newest_transcript(self.root))

    def activity(self):
        """What the running session is doing: its last tool calls and the uncommitted files."""
        newest = newest_transcript(self.root)
        key = (newest, int(time.time() // ACTIVITY_TICK))
        if key != self._activity_key:
            self._activity_key = key
            try:
                a = transcript_activity(self.root, newest[0] if newest else "")
                a["changed"] = work_tree(self.root) if self.git_dir else []
                self._activity = a
            except Exception:                                    # noqa: BLE001
                self._activity = None
        return self._activity

    def docs(self):
        """The document list, walked at most every few seconds."""
        tick = int(time.time() // ACTIVITY_TICK)
        if tick != self._docs_tick:
            self._docs_tick, self._docs = tick, doc_list(self.root)
        return self._docs

    def git_parts(self):
        key = git(self.root, "for-each-ref", "--format=%(objectname)%(refname)", "refs/tags", "refs/heads") + \
            git(self.root, "rev-parse", "HEAD")
        if key != self._git_key:
            releases, unreleased = part_releases(self.root)
            self._git_parts = (releases, unreleased, part_git_stats(self.root), recent_commits(self.root))
            self._git_key = key
        else:                       # the scenario files are edited by the person after the tag
            for r in self._git_parts[0]:
                r["scenarios"] = scenario_file(self.root, r["tag"])
        return self._git_parts

    def live(self, session):
        """The running session's counters from the transcripts, recounted every LIVE_TICK."""
        started = session.get("started")
        key = (started, int(time.time() // LIVE_TICK))
        if key != self._live_key:
            self._live_key = key
            try:
                end = tu.now_utc()
                row = tu.session_row_between(self.root, tu.utc(started) or end, end)
                self._live = session_view(row, live=True)
            except Exception:                                    # noqa: BLE001
                self._live = None
        return self._live

    def snapshot(self):
        root = self.root
        cfg = ts.load_config(root)
        plan_text = read(root, ts.PLAN)
        plan = ts.Plan(plan_text)
        report_text = read(root, ts.REPORT)
        report = sections(no_comments(report_text))
        archive_text = read(root, STATE + "/REPORT_ARCHIVE.md")
        archive = sections(no_comments(archive_text))
        session = load_json(os.path.join(self.git_dir, "telesma-task", "session.json")) if self.git_dir else {}
        releases, unreleased, git_stats, commits = self.git_parts() if self.git_dir else (
            [], {"since": None, "commits": 0, "tasks": []},
            {"commits": 0, "added": 0, "deleted": 0, "test_added": 0, "commit_days": {}}, [])
        history = part_history(report, archive_text)
        plan_part = part_plan(root, plan)
        pending, changes_done, change_stats = part_changes(root, report_text, archive_text, plan_part)
        usage = part_usage(root, history)
        status = part_status(root, cfg, plan, session, self.git_dir)
        status["activity"] = self.activity() if status["running"] else None
        if status["running"]:
            live = self.live(session)
            if live:
                live["mode"] = status["mode"]
                usage["sessions"].insert(0, live)
        summary = fields(report.get("Summary", ""))
        snap = {
            "generated": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "project": part_project(root, cfg, plan_text),
            "status": status,
            "summary": {"start": summary.get("Start", ""), "status": cut(summary.get("Status", ""), 300)},
            "plan": plan_part,
            "tests": part_tests(report, archive),
            "history": history[-400:],
            "problems": part_problems(report, archive_text),
            "changes_done": changes_done[-200:],
            "changes": change_stats,
            "releases": releases,
            "flows": part_flows(root),
            "unreleased": unreleased,
            "todo": {"changes": pending, "backlog": part_backlog(root)},
            "questions": part_questions(root),
            "usage": usage,
            "git": git_stats,
            "commits": commits,
            "improve": part_improve(root, cfg, session),
            "quality": part_quality(root, cfg),
            "artifacts": part_artifacts(root, cfg),
            "logs": {"decisions": dated_entries(read(root, STATE + "/DECISIONS.md"))[:500],
                     "bugfixes": dated_entries(read(root, STATE + "/BUGFIXES.md"))[:300],
                     "reviews": dated_entries(read(root, STATE + "/REVIEWS.md"))[:300]},
            "context": part_context(root),
            "config": part_config(root),
            "docs": self.docs(),
            "write": self.write,
        }
        if self.write and self.git_dir:
            dirty = git(root, "--no-optional-locks", "status", "--porcelain", "--", "docs/test-scenarios")
            for r in snap["releases"]:
                if r["scenarios"]:
                    r["scenarios"]["dirty"] = f"docs/test-scenarios/{r['tag']}.md" in dirty
                    r["scenarios"]["reported"] = [x["id"] for x in r["scenarios"]["items"] if x["id"] and any(
                        os.path.exists(os.path.join(root, d, bug_file_name(r["tag"], x["id"])))
                        for d in (ts.CHANGES, ts.CHANGES + "/processed"))]
        snap["attention"] = attention(snap)
        snap["feed"] = feed(snap)
        return snap


class Hub:
    """The current snapshot and the pages waiting for the next one."""

    def __init__(self, project):
        self.project = project
        self.cond = threading.Condition()
        self.version = 0
        self.payload = b"{}"
        self.error = ""
        self.stop = False
        self._sig = None

    def refresh(self, force=False):
        sig = self.project.signature()
        if not force and sig == self._sig:
            return False
        self._sig = sig
        try:
            snap = self.project.snapshot()
            self.error = ""
        except Exception as e:                                   # noqa: BLE001 — a half-written file is read again next second
            self.error = f"{type(e).__name__}: {e}"
            return False
        with self.cond:
            self.version += 1
            snap["version"] = self.version
            self.payload = json.dumps(snap, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            self.cond.notify_all()
        return True

    def watch(self):
        while not self.stop:
            time.sleep(POLL_SECONDS)
            self.refresh()

    def wait(self, seen, timeout):
        with self.cond:
            if self.version == seen:
                self.cond.wait(timeout)
            return self.version, self.payload


# --- writing (only with --write) -------------------------------------------------------------
#
# The page writes what the person writes by hand today, and nothing else: a scenario's result in
# docs/test-scenarios/<tag>.md, and a change request in telesma/changes/. Each is a named
# operation with its own checks — never a path or a text block chosen by the page. Telesma's own
# files (plan, report, context) are not written here.

class Refused(Exception):
    def __init__(self, code, why):
        super().__init__(why)
        self.code, self.why = code, why


RELEASE_TAG = re.compile(r"v\d+\.\d+\.\d+[A-Za-z0-9.+-]*")
RESULT_LINE = re.compile(r"^(- \[)( |x|X|-)(\]\s*\*\*Result\s*)([^*]*?)(\s*\*\*.*)$")
MARK_CHAR = {"ok": "x", "broken": "-", "open": " "}
NOTE_LIMIT = 600
WRITE_LOCK = threading.Lock()


def one_line(text, limit):
    """What a person typed, as one safe line of Markdown: no line break can start a heading, a
    checkbox or a comment in the file."""
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    t = re.sub(r"\s+", " ", t.replace("<!--", "").replace("-->", ""))
    t = re.sub(r"^[#\-*>|\s\[\]]+", "", t)
    return t[:limit].strip()


def scenario_path(root, tag):
    if not RELEASE_TAG.fullmatch(str(tag or "")):
        raise Refused(400, "not a release tag")
    rel = f"docs/test-scenarios/{tag}.md"
    path = os.path.join(root, rel)
    real, real_root = os.path.realpath(path), os.path.realpath(root)
    if not os.path.isfile(path) or os.path.commonpath([real, real_root]) != real_root:
        raise Refused(404, "no scenario file for that version")
    return rel, path


def result_lines(lines):
    """Indexes of the `Result N.M` lines outside HTML comments, by id."""
    out, inside = {}, False
    for i, line in enumerate(lines):
        was = inside
        for m in re.finditer(r"<!--|-->", line):
            inside = m.group(0) == "<!--"
        if was or "<!--" in line:
            continue
        m = RESULT_LINE.match(line.rstrip("\r"))
        if m:
            out.setdefault(m.group(4).strip(), []).append(i)
    return out


def act_scenario(root, body):
    """Set one scenario's result (and the tester's note under it) in the release's file."""
    rel, path = scenario_path(root, body.get("tag"))
    sid, mark = str(body.get("id") or "").strip(), body.get("mark")
    if mark not in MARK_CHAR or not sid:
        raise Refused(400, "a scenario id and a result are required")
    note = one_line(body.get("note"), NOTE_LIMIT)
    if mark == "broken" and not note:
        raise Refused(400, "say in one sentence what you saw instead")
    raw = ts.read_text(path) or ""
    eol = "\r\n" if "\r\n" in raw else "\n"
    lines = raw.split("\n")
    at = result_lines(lines).get(sid) or []
    if len(at) != 1:
        raise Refused(409, "that scenario is not in the file exactly once")
    i = at[0]
    m = RESULT_LINE.match(lines[i].rstrip("\r"))
    now = {"x": "ok", "X": "ok", "-": "broken", " ": "open"}[m.group(2)]
    if body.get("was") not in (None, now):
        raise Refused(409, "the file changed since the page read it")
    lines[i] = m.group(1) + MARK_CHAR[mark] + m.group(3) + m.group(4) + m.group(5) + ("\r" if eol == "\r\n" else "")
    j = i + 1                                           # the note: what follows, up to the next block
    while j < len(lines) and not re.match(r"^(#|- \[|---|\*\*|\|)", lines[j].strip()):
        j += 1
    cr = "\r" if eol == "\r\n" else ""
    block = [cr] + ([note + cr, cr] if note and mark != "open" else [])
    lines[i + 1:j] = block if j < len(lines) else block[:-1] + [""]
    tester = one_line(body.get("tester"), 80)
    if tester:
        today = datetime.date.today().isoformat()
        for k, line in enumerate(lines):
            t = re.match(r"^(- \*\*Tested by:\*\*)\s*(.*?)\s*$", line.rstrip("\r"))
            d = re.match(r"^(- \*\*Date:\*\*)\s*(.*?)\s*$", line.rstrip("\r"))
            if t and k > i:
                names = [n.strip() for n in t.group(2).strip("_ ").split(",") if n.strip()]
                if tester not in names:
                    names.append(tester)
                lines[k] = f"{t.group(1)} {', '.join(names)}{cr}"
            elif d and k > i and re.fullmatch(r"_*|\d{4}-\d{2}-\d{2}", d.group(2)):
                lines[k] = f"{d.group(1)} {today}{cr}"
    ts.atomic_write(path, "\n".join(lines))
    return {"file": rel, "id": sid, "mark": mark}


def bug_file_name(tag, sid):
    return f"scenario-{tag}-{re.sub(r'[^A-Za-z0-9]+', '-', sid).strip('-')}.md"


def act_bug(root, body):
    """A failed scenario becomes a change request (kind: bug) in telesma/changes/ — built from
    the scenario file, not from text the page sends."""
    rel, path = scenario_path(root, body.get("tag"))
    sid = str(body.get("id") or "").strip()
    items, _ = scenario_list(ts.read_text(path) or "")
    sc = next((x for x in items if x["id"] == sid), None)
    if not sc or sc["mark"] != "broken":
        raise Refused(409, "only a scenario marked as not working can be reported")
    name = bug_file_name(body.get("tag"), sid)
    for d in (ts.CHANGES, ts.CHANGES + "/processed"):
        if os.path.exists(os.path.join(root, d, name)):
            raise Refused(409, "this scenario is already reported")
    title = sc["title"] or sc["result"] or sid
    out = ["---", f"date: {datetime.date.today().isoformat()}", "priority: normal", "kind: bug", "affects: general", "---", "",
           f"# Manual scenario {sid} of {body.get('tag')} does not work: {title}", "",
           f"Reported from the web view; the scenario is in `{rel}`.", "", "## What was seen", "",
           sc["note"] or "(no note)", ""]
    if sc["steps"]:
        out += ["## Steps", ""] + [f"{n}. {step}" for n, step in enumerate(sc["steps"], 1)] + [""]
    for label, key in (("Expected", "expected"), ("Failure signal", "failure")):
        if sc[key]:
            out += [f"## {label}", "", sc[key], ""]
    os.makedirs(os.path.join(root, ts.CHANGES), exist_ok=True)
    ts.atomic_write(os.path.join(root, ts.CHANGES, name), "\n".join(out))
    return {"file": f"{ts.CHANGES}/{name}"}


NEW_SCENARIO = "scenario-new-"
NEW_SCENARIO_QUEUE = 30


def act_new_scenario(root, body):
    """A scenario a tester found missing becomes a change request (kind: feature) in
    telesma/changes/: a fixed skeleton, and every field the page sends folded to one line. A
    session takes it like any request and covers it with an end-to-end test."""
    title = one_line(body.get("title"), 200)
    expected = one_line(body.get("expected"), NOTE_LIMIT)
    area = one_line(body.get("area"), 120)
    tester = one_line(body.get("tester"), 80)
    raw = body.get("steps")
    if not isinstance(raw, list) or len(raw) > 60:
        raise Refused(400, "the steps are a list")
    steps = [x for x in (one_line(re.sub(r"^\s*\d+[.)]\s*", "", str(st or "")), 400) for st in raw) if x]
    if not title or not steps or not expected:
        raise Refused(400, "a title, at least one step and the expected outcome are required")
    if len(steps) > 30:
        raise Refused(400, "at most 30 steps")
    folder = os.path.join(root, ts.CHANGES)
    waiting = [n for n in (os.listdir(folder) if os.path.isdir(folder) else []) if n.startswith(NEW_SCENARIO)]
    if len(waiting) >= NEW_SCENARIO_QUEUE:
        raise Refused(409, "too many new scenarios already wait in the queue")
    today = datetime.date.today().isoformat()
    plain = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", plain.lower()).strip("-")[:40].strip("-") or "scenario"
    name = next((n for n in (f"{NEW_SCENARIO}{today}-{slug}{'' if k == 1 else f'-{k}'}.md" for k in range(1, 10))
                 if not any(os.path.exists(os.path.join(root, d, n)) for d in (ts.CHANGES, ts.CHANGES + "/processed"))), None)
    if not name:
        raise Refused(409, "a scenario with this title was already described today")
    out = ["---", f"date: {today}", "priority: normal", "kind: feature", "affects: general", "---", "",
           f"# New test scenario: {title}", "",
           "Described by a tester in the web view" + (f" ({tester})" if tester else "") + ".", "",
           "## What changes", "",
           "Cover the scenario below with an automated end-to-end test, in the project's own e2e suite. If a step",
           "cannot be automated, add the scenario to the manual scenarios of the next release version instead and",
           "say why. If the program does not do what \"Expected\" says, do not bend the test: that is a bug —",
           "fix it first, or stop and say so.", "",
           "## Why", "",
           "A tester found this path missing from the scenarios of the project.", ""]
    if area:
        out += ["## Area", "", area, ""]
    out += ["## Steps", ""] + [f"{n}. {step}" for n, step in enumerate(steps, 1)] + ["", "## Expected", "", expected, ""]
    os.makedirs(folder, exist_ok=True)
    ts.atomic_write(os.path.join(folder, name), "\n".join(out))
    return {"file": f"{ts.CHANGES}/{name}"}


def part_flows(root):
    """The user flows of telesma/spec/APP_FLOW.md — one `## Step N — Title` is one end-to-end
    scenario. An unfilled template has none."""
    text = read(root, "telesma/spec/APP_FLOW.md")
    if not text or "TELESMA_APP_FLOW_TEMPLATE" in text.split("\n", 1)[0]:
        return []
    out = []
    for m in re.finditer(r"^##\s+Step\s+(\d+)\s*(?:[—–:-]\s*)?(.*)$", no_comments(text), re.M):
        out.append({"n": int(m.group(1)), "title": cut(m.group(2).strip(), 200)})
    return out[:200]


def act_commit(root, body, running):
    """Commit the results of one release's scenario file — that file and nothing else."""
    rel, path = scenario_path(root, body.get("tag"))
    if running:
        raise Refused(409, "a Telesma session is running; commit the results when it has finished")
    if not git(root, "--no-optional-locks", "status", "--porcelain", "--", rel).strip():
        raise Refused(409, "nothing to commit")
    s = scenario_file(root, body.get("tag")) or {}
    msg = (f"Manual scenarios {body.get('tag')}: results ({s.get('ok', 0)} work, {s.get('broken', 0)} do not, "
           f"{s.get('open', 0)} not checked)\n\n🤖 Generated with Telesma")
    try:                                                 # no hook of the project runs: the view runs nothing of it
        subprocess.run(["git", "-C", root, "add", "--", rel], check=True, capture_output=True, timeout=30)
        r = subprocess.run(["git", "-C", root, "-c", "core.hooksPath=/dev/null", "commit", "-q", "-m", msg, "--", rel],
                           capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError) as e:
        raise Refused(500, f"git failed: {e}")
    if r.returncode != 0:
        raise Refused(500, cut((r.stderr or r.stdout or "git commit failed").strip(), 300))
    return {"file": rel, "commit": git(root, "rev-parse", "--short", "HEAD").strip()}


def act(project, body):
    op = body.get("op")
    with WRITE_LOCK:
        if op == "scenario":
            return act_scenario(project.root, body)
        if op == "bug":
            return act_bug(project.root, body)
        if op == "commit":
            return act_commit(project.root, body, project.running())
        if op == "new_scenario":
            return act_new_scenario(project.root, body)
    raise Refused(400, "unknown operation")


# --- HTTP -----------------------------------------------------------------------------------

def loopback(host):
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return host == "localhost"


def host_allowed(header, port, open_host):
    """Whether a request's `Host` header names this server. On loopback: 127.0.0.1 or localhost
    with the port. With --host: any IP address (the container's, whichever interface the browser
    used) or localhost with the port — never a DNS name."""
    name, sep, p = (header or "").rpartition(":")
    if not sep or p != str(port):
        return False
    name = name.strip("[]")
    if name == "localhost":
        return True
    try:
        ip = ipaddress.ip_address(name)
    except ValueError:
        return False
    return True if open_host else ip.is_loopback


def own_address():
    """This machine's address on its default route (no packet is sent), or None."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))
            return s.getsockname()[0]
    except OSError:
        return None


def make_handler(hub, token, where):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version = "Telesma"
        sys_version = ""

        def log_message(self, *a):                               # quiet: the terminal belongs to the person
            pass

        def allowed(self, query):
            if not host_allowed(self.headers.get("Host", ""), where["port"], where["open"]):
                return False                                     # another name for this server = DNS rebinding
            given = (query.get("t") or [""])[0]
            for part in (self.headers.get("Cookie") or "").split(";"):
                k, _, v = part.strip().partition("=")
                if k == COOKIE:
                    given = given or v
            return hmac.compare_digest(given.encode(), token.encode())

        def send(self, code, body, ctype="text/plain; charset=utf-8", extra=()):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            for k, v in extra:
                self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def refuse_write(self):
            self.send(405, b"read-only\n", extra=(("Allow", "GET, HEAD"),))

        do_PUT = do_DELETE = do_PATCH = refuse_write

        def do_POST(self):
            """The named operations of `--write`; without the flag every write is refused as before."""
            url = urlparse(self.path)
            if not where.get("write") or url.path != "/api/act":
                return self.refuse_write()
            origin = self.headers.get("Origin")
            if not self.allowed({}) or self.headers.get("X-Telesma") != "1" \
                    or (origin is not None and urlparse(origin).netloc != self.headers.get("Host", "")):
                return self.send(403, b"refused\n")              # a page of another origin cannot set the header
            try:
                size = int(self.headers.get("Content-Length") or 0)
                if not 0 < size <= 65536:
                    raise ValueError
                body = json.loads(self.rfile.read(size).decode("utf-8"))
                if not isinstance(body, dict):
                    raise ValueError
            except (ValueError, UnicodeDecodeError):
                return self.send(400, b"bad request\n")
            try:
                out, code = act(hub.project, body), 200
            except Refused as e:
                out, code = {"error": e.why}, e.code
            except Exception as e:                               # noqa: BLE001
                out, code = {"error": f"{type(e).__name__}: {e}"}, 500
            hub.refresh(force=True)
            self.send(code, json.dumps(out, ensure_ascii=False).encode(), "application/json; charset=utf-8")

        def do_HEAD(self):
            self.do_GET()

        def do_GET(self):
            url = urlparse(self.path)
            query = parse_qs(url.query)
            if not self.allowed(query):
                return self.send(403, b"Open the address telesma --web printed (it carries the access token).\n")
            if url.path == "/":
                try:
                    with open(PAGE, "rb") as f:
                        body = f.read()
                except OSError:
                    return self.send(500, b"tools/web/index.html is missing\n")
                csp = ("default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
                       "img-src 'self' data:; media-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'none'")
                return self.send(200, body, "text/html; charset=utf-8",
                                 (("Set-Cookie", f"{COOKIE}={token}; HttpOnly; SameSite=Strict; Path=/"),
                                  ("Content-Security-Policy", csp)))
            if url.path == "/api/state":
                return self.send(200, hub.payload, "application/json; charset=utf-8")
            if url.path == "/api/events":
                return self.events()
            if url.path == "/api/doc":
                rel = (query.get("p") or [""])[0]
                text = doc_text(hub.project.root, rel)
                if text is None:
                    return self.send(404, b"not found\n")
                return self.send(200, json.dumps({"id": rel, "text": text}, ensure_ascii=False).encode(),
                                 "application/json; charset=utf-8")
            if url.path == "/api/texts":                         # every document's text, for the page's search
                root, total, out = hub.project.root, 0, []
                for d in doc_list(root):
                    text = no_comments(read(root, d["id"]))[:DOC_LIMIT]
                    if total + len(text) > 6_000_000:
                        break
                    total += len(text)
                    out.append({"id": d["id"], "text": text})
                return self.send(200, json.dumps({"docs": out}, ensure_ascii=False).encode(),
                                 "application/json; charset=utf-8")
            if url.path.startswith("/artifact/"):
                return self.artifact(unquote(url.path[len("/artifact/"):]))
            return self.send(404, b"not found\n")

        def events(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            seen = 0
            try:
                while not hub.stop:
                    version, payload = hub.wait(seen, HEARTBEAT)
                    if version != seen:
                        seen = version
                        self.wfile.write(b"event: state\ndata: " + payload + b"\n\n")
                    else:
                        self.wfile.write(b": still here\n\n")
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, OSError):
                pass

        def artifact(self, rel):
            """A screenshot or a recording from the artifacts directory — nothing else of the project."""
            cfg = ts.load_config(hub.project.root)
            base = cfg.field("Visual artifacts", "Artifacts dir", "telesma/artifacts/").strip().strip("/") or "telesma/artifacts"
            base_real = os.path.realpath(os.path.join(hub.project.root, base))
            path = os.path.realpath(os.path.join(hub.project.root, rel))
            if not path.lower().endswith(ARTIFACT_TYPES) or os.path.commonpath([path, base_real]) != base_real \
                    or not os.path.isfile(path):
                return self.send(404, b"not found\n")
            try:
                with open(path, "rb") as f:
                    body = f.read()
            except OSError:
                return self.send(404, b"not found\n")
            self.send(200, body, mimetypes.guess_type(path)[0] or "application/octet-stream")
    return Handler


def bind(port, handler, host="127.0.0.1"):
    """The server on the first free port from `port` up."""
    last = None
    for p in range(port, port + PORT_TRIES):
        try:
            return ThreadingHTTPServer((host, p), handler), p
        except OSError as e:
            last = e
    raise OSError(f"no free port between {port} and {port + PORT_TRIES - 1}: {last}")


def serve(root, port=DEFAULT_PORT, open_browser=True, out=sys.stdout, host="127.0.0.1", write=False):
    token = secrets.token_urlsafe(18)
    hub = Hub(Project(root))
    hub.project.write = bool(write)
    where = {"port": port, "open": not loopback(host), "write": bool(write)}
    handler = make_handler(hub, token, where)
    server, port = bind(port, handler, host)
    server.daemon_threads = True
    where["port"] = port
    hub.refresh(force=True)
    threading.Thread(target=hub.watch, daemon=True).start()
    name = os.path.basename(hub.project.root)
    mode = "scenario results can be written" if write else "read-only"
    if where["open"]:
        shown = (own_address() or "<this machine's address>") if host in ("0.0.0.0", "") else host
        url = f"http://{shown}:{port}/?t={token}"
        print(f"Telesma web view of {name} ({mode}), listening on {host}:{port}:", file=out)
        print(f"  {url}", file=out)
        print("Whoever can reach that address and has this link sees the project's state; the link is not", file=out)
        print("encrypted. Meant for a container or VM on this machine's private network.", file=out)
    else:
        url = f"http://127.0.0.1:{port}/?t={token}"
        print(f"Telesma web view of {name} ({mode}, this machine only):", file=out)
        print(f"  {url}", file=out)
    if write:
        print("--write: this page can set the results of manual scenarios, report a failed one as a change", file=out)
        print("request and commit the results. Everything else stays read-only.", file=out)
    print("Ctrl+C stops it.", file=out, flush=True)
    if hub.error:
        print(f"note: the first read failed ({hub.error}); it is retried every second", file=out, flush=True)
    if open_browser:
        try:
            webbrowser.open(url)
        except Exception:                                        # noqa: BLE001
            pass
    try:
        server.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        pass
    finally:
        hub.stop = True
        with hub.cond:
            hub.cond.notify_all()
        server.server_close()
    return 0


def main(argv):
    ap = argparse.ArgumentParser(prog="telesma-web.py", description="Telesma's read-only web view of one project.")
    ap.add_argument("project", nargs="?", default=".")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"first port to try (default {DEFAULT_PORT}; the next free one is taken)")
    ap.add_argument("--host", default="127.0.0.1", help="address to listen on (default 127.0.0.1 = this machine only; "
                    "0.0.0.0 inside a container, to open the page from the host machine)")
    ap.add_argument("--no-open", action="store_true", help="do not open the browser")
    ap.add_argument("--write", action="store_true", help="let the page set manual scenario results, report a failed "
                    "scenario as a change request and commit the results (default: the view only reads)")
    ap.add_argument("--json", action="store_true", help="print the snapshot once and exit")
    args = ap.parse_args(argv)
    root = os.path.abspath(args.project)
    if not os.path.isdir(os.path.join(root, "telesma")):
        print(f"{root} is not a Telesma project (no telesma/ directory). Start one with: telesma {args.project}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(Project(root).snapshot(), ensure_ascii=False, indent=1))
        return 0
    try:
        return serve(root, args.port, not args.no_open and loopback(args.host), host=args.host, write=args.write)
    except OSError as e:
        print(f"The web view could not start: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
