from __future__ import annotations

import json
import os
import re
import shutil
import textwrap
from dataclasses import asdict
from typing import List

from .detect import ago, q
from .model import CAREFUL, HISTORY, LOSES, SAFE, STUCK, TIP, Finding
from .repo import Repo

CODES = {"bold": "1", "dim": "2", "red": "1;31", "yellow": "1;33", "green": "32", "cyan": "36", "reset": "0"}
TAG = {STUCK: ("STUCK", "red"), CAREFUL: ("CAREFUL", "yellow"), TIP: ("TIP", "cyan")}
RISK_COLOR = {SAFE: "green", HISTORY: "yellow", LOSES: "red"}


def wrap(text: str, width: int) -> List[str]:
    return textwrap.wrap(text, width, break_on_hyphens=False)  # "git pull --no-rebase" must not become "--no-" "rebase"


def visible(s: str) -> str:
    """Replace control characters, which file names, branch names and commit messages may contain.

    Printed raw, they could move the cursor or start a new line and fake a suggested command. The ones for
    right-to-left text can make a command look different from what is pasted.
    git usually still matches the file, because "?" is a wildcard; if not, the command just fails.
    """
    return re.sub(r"[\x00-\x1f\x7f-\x9f\u061c\u200e\u200f\u2028-\u202e\u2066-\u2069]", "?", s)


class Paint:
    def __init__(self, on: bool):
        self.on = on

    def __call__(self, style: str, text: str) -> str:
        if not self.on:
            return text
        return "\033[%sm%s\033[0m" % (CODES[style], text)


def summary_lines(r: Repo) -> List[str]:
    b = r.branch
    if r.trouble:  # git answers some questions with "no" when it cannot read the answer
        return ["branch %s" % b] if b else []
    if not r.head:
        return ["branch %s has no commits yet, but other branches do." % b if b and r.g("rev-list", "-n", "1", "--all") else
                "No commits yet in this repository."]
    if r.operation:
        where = "in the middle of a%s %s" % ("n" if r.operation == "am" else "", r.operation)
    elif b is None:
        where = "detached HEAD at %s" % r.short(r.head)
    else:
        where = "branch %s" % b
        ab = r.ahead_behind()
        if ab:
            a, bh = ab
            if a and bh:
                where += " (%d ahead, %d behind %s)" % (a, bh, r.upstream)
            elif a:
                where += " (%d ahead of %s)" % (a, r.upstream)
            elif bh:
                where += " (%d behind %s)" % (bh, r.upstream)
            else:
                where += " (in sync with %s)" % r.upstream
        elif r.remotes:
            where += " (its branch is not on the server)" if r.upstream_push else \
                     " (all its commits are on the server)" if r.on_server else " (not pushed anywhere yet)"
    st = r.status
    parts = ["%d %s" % (len(st[k]), k) for k in ("conflicted", "staged", "modified", "untracked") if st[k]]
    tree = ", ".join(parts) if parts else "clean"
    lines = ["%s | working folder: %s" % (where, tree)]
    n = r.stash_count
    if n:
        lines.append("%d stash%s saved (git stash list)" % (n, "" if n == 1 else "es"))
    return lines


def render_text(r: Repo, findings: List[Finding], color: bool = False, width: int = 0) -> str:
    c = Paint(color)
    width = width or min(shutil.get_terminal_size((92, 24)).columns, 92)
    out = []
    out.append(c("bold", "gitsos") + c("dim", "  reads your repo and never changes it"))
    for line in summary_lines(r):
        out.append(c("dim", visible(line)))
    out.append("")
    if not any(f.severity in (STUCK, CAREFUL) for f in findings):
        out.append(c("green", "Nothing looks wrong.") + " No half-finished operation, no lost commits seen, nothing blocking you."
                   + (" A few tips:" if findings else ""))
        out.append("")
    if not findings:
        out.append(c("dim", "gitsos only read your repository."))
        return "\n".join(out) + "\n"
    if not os.path.samefile(r.cwd, os.curdir):
        out.append("The commands below are for another folder than the one you are in. Go there first:")
        out.append("       " + c("cyan", "$ " + visible("cd " + q(r.cwd))))
        out.append("")
    # a branch needs a commit to point to, and in a damaged repository `git branch` can fail
    risky = r.head and not r.trouble and any(o.risk != SAFE for f in findings for o in f.options)
    for i, f in enumerate(findings, 1):
        tag, col = TAG[f.severity]
        out.append(c(col, tag.ljust(8)) + c("bold", visible(f.title)))
        for ln in wrap(visible(f.why), width - 4):
            out.append("    " + ln)
        letters = "ABCDEF"
        for j, o in enumerate(f.options):
            out.append("")
            out.append("    " + c("bold", "%s) %s" % (letters[j], visible(o.label))) + "  " + c(RISK_COLOR[o.risk], "[%s]" % o.risk))
            for s in o.steps:
                note = visible(s.note)
                if s.cmd:
                    # the note goes below: zsh, the default on macOS, has no comments in a pasted line and would run "# note" too
                    out.append("       " + c("cyan", "$ " + visible(s.cmd)))
                    for ln in wrap(note, width - 11) if note else ():
                        out.append("         " + c("dim", ln))
                else:
                    for k, ln in enumerate(wrap(note, width - 11)):
                        out.append("       " + ("- " if k == 0 else "  ") + ln)
        out.append("")
    if risky:
        for ln in wrap("Before a [%s] or [%s] command, bookmark where you are (keeps your commits, not edits you have not "
                       "committed):" % (HISTORY.split()[0], "can lose"), width):
            out.append(c("dim", ln))
        out.append(c("dim", "  git branch backup-before-sos"))
    if os.name == "nt":
        out.append(c("dim", "Paste the commands into PowerShell, not cmd.exe or Git Bash: the quoting is different."))
    out.append(c("dim", "gitsos only read your repository. Copy the commands you want; nothing was run."))
    return "\n".join(out) + "\n"


def render_json(r: Repo, findings: List[Finding]) -> str:
    return json.dumps({
        "schema_version": 1,
        "folder": r.cwd,
        "branch": r.branch,
        "head": r.head,
        "upstream": r.upstream,
        "operation": r.operation,
        "status": r.status,
        "findings": [asdict(f) for f in findings],
    }, indent=2)
