"""Reads the current state of a repository. Never writes."""
from __future__ import annotations

import os
import time
from dataclasses import dataclass
from typing import Dict, List, Optional

from .git import run

CONFLICT_CODES = {"DD", "AU", "UD", "UA", "DU", "AA", "UU"}


@dataclass
class ReflogEntry:
    sha: str
    ts: int
    action: str       # e.g. "commit: Add search", "reset: moving to HEAD~2"
    subject: str      # subject of the commit at that point


class NotARepo(Exception):
    pass


class Repo:
    def __init__(self, path: str = ".", now: Optional[float] = None):
        self.cwd = os.path.abspath(path)
        self.now = now if now is not None else time.time()
        rc, out, err = run(self.cwd, "rev-parse", "--show-toplevel")
        if rc != 0:
            rc2, out2, _ = run(self.cwd, "rev-parse", "--is-bare-repository")
            if rc2 == 0 and out2.strip() == "true":
                raise NotARepo("this is a bare repository (no working folder); gitsos needs a normal clone")
            raise NotARepo("not inside a git repository")
        self.top = out.strip()
        self.gitdir = self.g("rev-parse", "--absolute-git-dir") or os.path.join(self.top, ".git")
        self._reflog: Optional[List[ReflogEntry]] = None
        self._status: Optional[Dict[str, List[str]]] = None

    # -- helpers ---------------------------------------------------------
    def g(self, *args) -> Optional[str]:
        rc, out, _ = run(self.cwd, *args)
        return out.strip() if rc == 0 else None

    def ok(self, *args) -> bool:
        return run(self.cwd, *args)[0] == 0

    def path_in_gitdir(self, name: str) -> str:
        return os.path.join(self.gitdir, name)

    def display_path(self, name: str) -> str:
        """Path of a file inside the git dir, as relative to where the user is."""
        p = self.g("rev-parse", "--git-path", name) or self.path_in_gitdir(name)
        return p

    # -- basic state -----------------------------------------------------
    @property
    def head(self) -> Optional[str]:
        return self.g("rev-parse", "-q", "--verify", "HEAD")

    @property
    def branch(self) -> Optional[str]:
        return self.g("symbolic-ref", "-q", "--short", "HEAD")

    @property
    def upstream(self) -> Optional[str]:
        return self.g("rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}")

    def ahead_behind(self):
        if not self.upstream:
            return None
        out = self.g("rev-list", "--left-right", "--count", "HEAD...@{u}")
        if not out:
            return None
        a, b = out.split()
        return int(a), int(b)

    @property
    def remotes(self) -> List[str]:
        return (self.g("remote") or "").split()

    @property
    def stash_count(self) -> int:
        out = self.g("stash", "list")
        return len(out.splitlines()) if out else 0

    # -- working tree ----------------------------------------------------
    @property
    def status(self) -> Dict[str, List[str]]:
        if self._status is None:
            rc, out, _ = run(self.cwd, "status", "--porcelain=v1", "-z", "--untracked-files=normal")
            res = {"staged": [], "modified": [], "untracked": [], "conflicted": []}
            parts = out.split("\0") if rc == 0 else []
            i = 0
            while i < len(parts):
                e = parts[i]
                i += 1
                if len(e) < 4:
                    continue
                xy, path = e[:2], e[3:]
                if xy[0] in "RC":
                    i += 1  # skip the "from" path of a rename/copy
                if xy == "??":
                    res["untracked"].append(path)
                elif xy in CONFLICT_CODES:
                    res["conflicted"].append(path)
                else:
                    if xy[0] not in " ?!":
                        res["staged"].append(path)
                    if xy[1] not in " ?!":
                        res["modified"].append(path)
            self._status = res
        return self._status

    def conflicted_files(self) -> List[str]:
        # Ask for literal paths, without Git's own quoting or octal escapes.
        _, out, _ = run(self.cwd, "diff", "--name-only", "--diff-filter=U", "-z")
        files = out.rstrip("\0").split("\0") if out else []
        return files or self.status["conflicted"]

    # -- operations in progress -----------------------------------------
    def exists(self, name: str) -> bool:
        return os.path.exists(self.path_in_gitdir(name))

    def read(self, name: str) -> Optional[str]:
        try:
            with open(self.path_in_gitdir(name), encoding="utf-8", errors="replace") as f:
                return f.read().strip()
        except OSError:
            return None

    @property
    def operation(self) -> Optional[str]:
        if self.exists("rebase-merge"):
            return "rebase"
        if self.exists("rebase-apply"):
            return "am" if self.exists(os.path.join("rebase-apply", "applying")) else "rebase"
        if self.exists("MERGE_HEAD"):
            return "merge"
        if self.exists("CHERRY_PICK_HEAD"):
            return "cherry-pick"
        if self.exists("REVERT_HEAD"):
            return "revert"
        if self.exists("BISECT_LOG"):
            return "bisect"
        return None

    def rebase_progress(self):
        """(step, total, onto-branch, branch being rebased) or None."""
        for d, cur, tot in (("rebase-merge", "msgnum", "end"), ("rebase-apply", "next", "last")):
            if self.exists(d):
                step = self.read(os.path.join(d, cur))
                total = self.read(os.path.join(d, tot))
                head = (self.read(os.path.join(d, "head-name")) or "").replace("refs/heads/", "")
                if step and total and step.isdigit() and total.isdigit():
                    return int(step), int(total), head
        return None

    # -- history ---------------------------------------------------------
    @property
    def reflog(self) -> List[ReflogEntry]:
        if self._reflog is None:
            rc, out, _ = run(
                self.cwd, "reflog", "--date=unix", "-n", "400",
                "--format=%H%x1f%gd%x1f%gs%x1f%s", "HEAD",
            )
            entries = []
            if rc == 0:
                for line in out.splitlines():
                    f = line.split("\x1f")
                    if len(f) != 4:
                        continue
                    try:
                        ts = int(f[1].split("@{")[1].rstrip("}"))
                    except (IndexError, ValueError):
                        continue
                    entries.append(ReflogEntry(f[0], ts, f[2], f[3]))
            self._reflog = entries
        return self._reflog

    def is_ancestor(self, a: str, b: str) -> bool:
        return self.ok("merge-base", "--is-ancestor", a, b)

    def short(self, sha: str) -> str:
        return sha[:7]

    def subject(self, sha: str) -> str:
        return self.g("log", "-1", "--format=%s", sha) or ""

    def reachable_subjects(self, n: int = 300) -> set:
        out = self.g("log", "-n", str(n), "--format=%s", "HEAD") or ""
        return set(out.splitlines())

    def reachable_parents(self, n: int = 300) -> set:
        out = self.g("log", "-n", str(n), "--format=%P", "HEAD") or ""
        return set(out.split())

    def _raw_changes(self, base: str, tip: str) -> set[str]:
        # Compare quoted paths, file modes and complete object IDs, not patch
        # text or rename guesses. Do not compare output with decoding loss.
        rc, out, _ = run(
            self.cwd, "diff", "--raw", "--no-abbrev", "--no-renames",
            "--no-relative", "--no-ext-diff", "--no-textconv",
            "--ignore-submodules=none", base, tip, "--",
        )
        return set(out.rstrip("\n").split("\n")) if rc == 0 and out and "\ufffd" not in out else set()

    def _changes_in_head(self, tip: str, head: str) -> bool:
        bases = (self.g("merge-base", "--all", tip, head) or "").split()
        if len(bases) != 1:
            return False
        base = bases[0]
        changes = self._raw_changes(base, tip)
        return bool(changes) and changes <= self._raw_changes(base, head)

    def lost_tips(self, max_age_days: int = 30, limit: int = 3, include_copies: bool = False):
        """Commits you recently had checked out that no branch, tag, remote or stash can reach.

        Returns a list of dicts: sha, subject, count (commits in the lost chain), when, moved_by
        (the reflog entry that moved HEAD away from it).
        """
        log = self.reflog
        if not log:
            return []
        seen, cands = set(), []
        for e in log:
            if e.sha not in seen and self.now - e.ts <= max_age_days * 86400:
                seen.add(e.sha)
                cands.append(e.sha)
        if not cands:
            return []
        rc, out, _ = run(self.cwd, "rev-list", *cands, "--not", "--all")
        if rc != 0:
            return []
        unreachable = set(out.split())
        tips = [c for c in cands if c in unreachable]
        copies = self.reachable_subjects()
        siblings = self.reachable_parents()
        head = None if include_copies else self.g("rev-parse", "--verify", "HEAD")
        grouped_tips = []
        res = []
        for t in tips:
            if any(self.is_ancestor(t, seen_tip) for seen_tip in grouped_tips):
                continue
            subj = self.subject(t)
            if not include_copies and subj in copies:
                continue  # almost always the old copy of a rebased or amended commit
            idx = next(i for i, e in enumerate(log) if e.sha == t)
            moved_by = log[idx - 1].action if idx > 0 else ""
            n = self.g("rev-list", "--count", t, "--not", "--all")
            parent = self.g("rev-parse", "-q", "--verify", t + "^")
            if not include_copies and int(n or 1) == 1 and parent in siblings:
                continue  # replaced by a sibling with the same parent: that is what `commit --amend` does
            grouped_tips.append(t)
            if head and self._changes_in_head(t, head):
                continue  # all net changes from this chain are still in HEAD
            res.append({
                "sha": t, "subject": subj, "count": int(n or 1),
                "when": log[idx].ts, "moved_by": moved_by,
            })
            if len(res) >= limit:
                break
        return res
