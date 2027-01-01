"""Reads the current state of a repository. Never writes."""
from __future__ import annotations

import collections
import functools
import os
import posixpath
import re
import time
from dataclasses import dataclass
from typing import Dict, List, Optional

from .git import run, run_raw

# Fixed options, so the user's git config cannot change what we compare or start a diff program.
DIFF_OPTS = ("--no-color", "--no-ext-diff", "--no-textconv", "--no-renames", "--ignore-submodules=none")

# A submodule has a .git/config of its own, with programs of its own. Say when it is at another commit, but do not look
# for edits inside it: no command that gitsos prints touches those.
NOT_INSIDE = ("--ignore-submodules=dirty",)

ORIGIN = "%P%x1f%T%x1f%an%x1f%ae%x1f%at"

DEFAULT_BRANCHES = ("main", "master")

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
        try:
            self.cwd = os.path.abspath(path)
        except FileNotFoundError:
            raise NotARepo("the folder you are in does not exist any more")
        self.now = now if now is not None else time.time()
        if not os.path.isdir(self.cwd):
            raise NotARepo("no such folder: %s" % self.cwd)
        rc, out, err = run(self.cwd, "rev-parse", "--show-toplevel")
        if rc != 0:
            if "safe.directory" in err:  # git refuses a repository that belongs to another user
                raise NotARepo("git does not want to read this repository:\n" + err.strip())
            rc2, out2, _ = run(self.cwd, "rev-parse", "--is-bare-repository")
            if rc2 == 0 and out2.strip() == "true":
                raise NotARepo("this is a bare repository (no working folder); gitsos needs a normal clone")
            # "(or any of the parent directories)" or "(or any parent up to mount point /home)". Without that git has more
            # to say, e.g. "bad config line 7 in file .git/config"
            if "not a git repository (or any" not in err:
                raise NotARepo("git cannot read this repository:\n" + err.strip())
            raise NotARepo("not inside a git repository" + (
                ". There is a .git here, but git does not take it for one: is .git/HEAD missing or empty?"
                if os.path.exists(os.path.join(self.cwd, ".git")) else ""))
        self.top = out.rstrip("\n")  # not strip(): a folder name can end with a space
        self.gitdir = self.g("rev-parse", "--absolute-git-dir") or os.path.join(self.top, ".git")
        # where the user is, counted from the top of the repository: "" or e.g. "src/api/"
        self.prefix = (self.g("rev-parse", "--show-prefix") or "").rstrip("/")
        self._reflog: Optional[List[ReflogEntry]] = None
        self._status: Optional[Dict[str, List[str]]] = None
        self._both = set()
        self._lost: Dict[str, List[str]] = {}  # commits that nothing can reach, and their parents

    # -- helpers ---------------------------------------------------------
    def g(self, *args) -> Optional[str]:
        rc, out, _ = run(self.cwd, *args)
        # not strip(): for Python \x1f is a space too, and then the first commit, with no parent, loses its empty field
        return out.strip(" \t\r\n") if rc == 0 else None

    def ok(self, *args) -> bool:
        return run(self.cwd, *args)[0] == 0

    def path_in_gitdir(self, name: str) -> str:
        return os.path.join(self.gitdir, name)

    def from_here(self, path: str) -> str:
        """git reports paths from the top of the repository, but a pasted command reads them
        from the folder the user is in. Turn the first kind into the second."""
        if not self.prefix:
            return path
        rel = posixpath.relpath(path, self.prefix)
        return rel + "/" if path.endswith("/") else rel

    def display_path(self, name: str) -> str:
        """Path of a file inside the git dir, as relative to where the user is."""
        p = self.g("rev-parse", "--git-path", name) or self.path_in_gitdir(name)
        return p

    # -- basic state -----------------------------------------------------
    @functools.cached_property
    def trouble(self) -> str:
        """What git says when it cannot read all of this repository, else ""."""
        for cmd in (("status", "--porcelain", "--untracked-files=no", *NOT_INSIDE), ("rev-list", "-n", "1", "--all")):
            rc, _, err = run(self.cwd, *cmd)
            if rc != 0:
                return err.strip()
        if not self.head and self.branch and self.last_readable("refs/heads/" + self.branch):
            return "bad object refs/heads/" + self.branch  # git calls this "No commits yet"
        return ""

    def last_readable(self, ref: str) -> Optional[str]:
        """The newest commit that this branch was at, and that git can still read."""
        # os.path.join: this is the path from the current folder, or an absolute one in a linked worktree
        rows = (self.read(os.path.join(self.cwd, self.display_path("logs/" + ref))) or "").split("\n")
        shas = [ln.split(" ")[1] for ln in rows[-50:] if ln.count(" ") > 1]
        return next((s for s in reversed(shas) if self.ok("rev-parse", "-q", "--verify", s + "^{tree}")), None)

    @property
    def head(self) -> Optional[str]:
        return self.g("rev-parse", "-q", "--verify", "HEAD")

    @property
    def branch(self) -> Optional[str]:
        return self.g("symbolic-ref", "-q", "--short", "HEAD")

    @property
    def upstream(self) -> Optional[str]:
        return self.g("rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}")

    @property
    def upstream_ref(self) -> Optional[str]:
        """Full name, e.g. refs/remotes/origin/main. Never starts with "-", for commands where "--" means files."""
        return self.g("rev-parse", "--symbolic-full-name", "@{u}")

    def ahead_behind(self):
        if not self.upstream:
            return None
        out = self.g("rev-list", "--left-right", "--count", "HEAD...@{u}")
        if not out:
            return None
        a, b = out.split()
        return int(a), int(b)

    @property
    def upstream_push(self):
        """(remote, branch on that remote) of the upstream, or None, e.g. when the upstream is a local branch."""
        # the full name: with a tag of the same name, self.branch is "heads/<name>"
        full = self.g("symbolic-ref", "-q", "HEAD")
        if not full:
            return None
        out = self.g("for-each-ref", "--format=%(upstream:remotename)%00%(upstream:remoteref)", full) or ""
        remote, _, ref = out.partition("\0")
        if remote in ("", ".") or not ref.startswith("refs/heads/"):
            return None
        return remote, ref[len("refs/heads/"):]

    def rewritten_after_push(self) -> Optional[str]:
        """The server's commit, when everything that only the server has is an old version of your work, or None.

        The server's newest commit must have been checked out here, and each commit that only the server has needs
        its own replacement on your branch: made by the same person, after that checkout, with the same author and
        author date, and with the same subject or the same change. A teammate who amends your commit keeps the
        author, date and subject, so the committer and the time are what tell the two apart.
        """
        up = self.g("rev-parse", "-q", "--verify", "@{u}")
        seen = [e.ts for e in self.reflog if e.sha == up]
        if not up or not seen:
            return None
        sides = []
        for side in ("--right-only", "--left-only"):
            # %m is "=" for a commit whose change is also on the other side
            rc, out, _ = run(self.cwd, "log", "--no-show-signature", side, "--cherry-mark",
                             "--format=%an%x1f%ae%x1f%at%x1f%ce%x1f%ct%x1f%m%x1f%s", "HEAD...@{u}")
            if rc != 0:
                return None
            rows = [ln.split("\x1f", 6) for ln in out.split("\n") if ln]
            if any(len(row) != 7 for row in rows):
                return None  # e.g. a carriage return inside a subject; do not guess about a force push
            sides.append(rows)
        old, mine = sides
        for o in old:
            new = next((m for m in mine if m[:4] == o[:4] and int(m[4]) >= seen[-1]
                        and (m[6] == o[6] or m[5] == o[5] == "=")), None)
            if new is None:
                return None
            mine.remove(new)
        return up

    def pushed_and_removed(self) -> List[str]:
        """Subjects of the commits that only the server has, when it is certain that you pushed them from here yourself,
        from this branch, and made all of them: a squash or a dropped commit after a push. Else []."""
        up, me = self.g("rev-parse", "-q", "--verify", "@{u}"), self.g("log", "-1", "--format=%ce")
        full = self.g("symbolic-ref", "-q", "HEAD")
        if not up or not full:
            return []
        # a fetch that finds something new on the server adds an entry of its own on top
        if self.g("reflog", "-n", "1", "--format=%H %gs", self.upstream_ref) != up + " update by push":
            return []
        if up not in (self.g("reflog", "--format=%H", full) or "").split():
            return []
        rows = [ln.split("\x1f", 1) for ln in (self.g("log", "--no-show-signature", "--format=%ce%x1f%s", "HEAD..@{u}") or "").split("\n")]
        return [row[1] for row in rows] if all(len(row) == 2 and row[0] == me for row in rows) else []

    @property
    def on_server(self) -> bool:
        """The last fetch or push has seen HEAD on a remote, with or without `git push -u`."""
        return self.g("rev-list", "-n", "1", "HEAD", "--not", "--remotes") == ""

    @property
    def branch_on_server(self) -> bool:
        """The same for the branch that `git push` goes to: one of the same name."""
        name = (self.g("symbolic-ref", "-q", "HEAD") or "")[len("refs/heads/"):]
        there = ["refs/remotes/%s/%s" % (rem, name) for rem in self.remotes if name]
        if self.upstream_push and self.upstream_push[1] not in DEFAULT_BRANCHES:  # pushed under another name
            there.append("@{u}")
        return any(self.is_ancestor("HEAD", ref) for ref in there)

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
            rc, out, _ = run(self.cwd, "status", "--porcelain=v1", "-z", "--untracked-files=normal", *NOT_INSIDE,
                             "--no-renames")  # a rename is two staged changes, and unstaging has to name both
            res = {"staged": [], "modified": [], "untracked": [], "conflicted": []}
            self.promised = []  # after `git add -N`, git knows the name but not the content
            parts = out.split("\0") if rc == 0 else []
            i = 0
            while i < len(parts):
                e = parts[i]
                i += 1
                if len(e) < 4:
                    continue
                xy, path = e[:2], self.from_here(e[3:])
                if xy == "??":
                    res["untracked"].append(path)
                elif xy in CONFLICT_CODES:
                    if xy in ("UU", "AA"):
                        self._both.add(path)
                    res["conflicted"].append(path)
                else:
                    if xy[0] not in " ?!":
                        res["staged"].append(path)
                    if xy[1] not in " ?!":
                        res["modified"].append(path)
                    if xy == " A":
                        self.promised.append(path)
            self._status = res
        return self._status

    @property
    def replaced(self) -> List[str]:
        """Files that git tracks and that are a folder now. `git stash` forgets what is in such a folder."""
        return [f for f in self.status["modified"] if os.path.isdir(os.path.join(self.cwd, f)) and not os.path.lexists(os.path.join(self.cwd, f, ".git"))]

    def setting(self, name: str) -> str:
        """The value of one git setting, "" if it is not set."""
        return (self.g("config", "--get", name) or "").lower()

    @property
    def both_changed(self) -> set:
        """Conflicted files that exist on both sides."""
        return self._both if self.status["conflicted"] else set()

    def conflicted_files(self) -> List[str]:
        # Ask for literal paths, without Git's own quoting or octal escapes.
        # From the top: in a subfolder diff.relative=true would leave files out and cut the names of the others.
        _, out, _ = run(self.top, "diff", *NOT_INSIDE, "--name-only", "--diff-filter=U", "-z")
        files = [self.from_here(f) for f in out.rstrip("\0").split("\0")] if out else []
        return files or self.status["conflicted"]

    def other_worktree(self, ref: str) -> str:
        """The folder where this branch is checked out, if that is another one than this: git does not check it out twice."""
        path = self.g("for-each-ref", "--format=%(worktreepath)", "--", ref) or ""
        return "" if not path or os.path.exists(path) and os.path.samefile(path, self.top) else path

    @functools.cached_property
    def _unmerged(self):
        """Unmerged status rows, with the file name (which can contain spaces) in the last field."""
        out = run(self.top, "status", "--porcelain=v2", "-z", "--untracked-files=no", *NOT_INSIDE)[1]
        return [e.split(" ", 10) for e in out.split("\0") if e.startswith("u ")]

    @property
    def submodule_conflicts(self) -> Dict[str, List[str]]:
        """Conflicted submodules, each with the commit that our side and the other side want."""
        return {self.from_here(row[10]): row[8:10] for row in self._unmerged if "160000" in row[4:6]}

    @functools.cached_property
    def missing_side(self) -> Dict[str, str]:
        """Conflicts where at least one side has no file at this path."""
        if not self.status["conflicted"]:
            return {}
        return {self.from_here(row[10]): row[1] for row in self._unmerged
                if row[1] in ("DU", "UD", "AU", "UA", "DD") and "160000" not in row[3:6]}

    def staged_markers(self) -> List[str]:
        """Files that are staged with the <<<<<<< lines of a conflict still in them, as after `git add .`"""
        out = run(self.top, "diff", *DIFF_OPTS, "--cached", "--check")[1]
        found = dict.fromkeys(re.findall(r'^([^"\n].*?):\d+: leftover conflict marker$', out, re.M))
        # "=======" alone can also be the underline of a title
        return [self.from_here(f) for f in list(found)[:50]
                if re.search(rb"^<<<<<<< ", run_raw(self.top, "cat-file", "blob", ":" + f)[1], re.M)]

    @property
    def assumed_unchanged(self) -> List[str]:
        """Files with `git update-index --assume-unchanged`: git does not see your edits in them, and still overwrites them."""
        out = run(self.cwd, "ls-files", "-v", "-z", "--", ":(top)")[1]
        return [e[2:] for e in out.split("\0") if e[:1] == "h"]

    @property
    def pushes_to(self) -> str:
        """The remote that `git push` goes to, if that is another one than the branch follows: a fork."""
        to = self.push_remote
        return to if to and self.upstream_push and to != self.upstream_push[0] else ""

    @property
    def push_remote(self) -> str:
        """The remote that the settings name for `git push`, or ""."""
        to = self.setting("branch.%s.pushRemote" % self.branch) or self.setting("remote.pushDefault")
        return to if to in self.remotes else ""

    def missing_worktrees(self) -> List[str]:
        """Folders of linked worktrees that are not there any more: deleted, moved, or on a drive that is not connected."""
        home = os.path.join(self.cwd, self.g("rev-parse", "--git-common-dir") or ".git", "worktrees")
        found = []
        for name in sorted(os.listdir(home)) if os.path.isdir(home) else []:
            path = os.path.dirname(self.read(os.path.join(home, name, "gitdir")) or "")
            if path and os.path.isabs(path) and not os.path.exists(path):
                found.append(path)
        return found
    def without_markers(self, files: List[str]) -> List[str]:
        """Conflicted files that exist but have no <<<<<<< line: git cannot merge a binary file or a symlink, and leaves
        one version there. Or the user has fixed them already."""
        found = []
        for f in files:
            p = os.path.join(self.cwd, f)
            if os.path.islink(p):
                found.append(f)
            elif os.path.isfile(p):
                try:
                    with open(p, "rb") as fh:
                        if not any(ln.startswith(b"<<<<<<<") for ln in fh):
                            found.append(f)
                except OSError:
                    pass
        return found

    def conflicting_stash(self, limit: int = 20):
        """The stash that the conflicts come from, or None. A dict: index (in `git stash list`, None if several stashes
        fit), all_exist (every conflicted file still exists in the stash), untracked (it also holds untracked files).

        git leaves no note that a `stash pop` stopped. But each conflict keeps the original and the incoming version
        of the file, and after a pop those are exactly the old and new version in the stash.
        """
        rc, out, _ = run(self.top, "status", "--porcelain=v2", "-z", "--untracked-files=no", *NOT_INSIDE)
        rows = [e.split(" ", 10) for e in out.split("\0") if e.startswith("u ")] if rc == 0 else []
        if not rows:
            return None
        want = {(row[7], row[9]) for row in rows}  # not the path: the file may have been renamed since
        found = []
        for i, sha in enumerate((self.g("stash", "list", "--format=%H") or "").split()[:limit]):
            rc, out, _ = run(self.top, "diff", *DIFF_OPTS, "--raw", "--no-abbrev", "-z", sha + "^1", sha, "--")
            have = {tuple(e.split(" ")[2:4]) for e in out.split("\0") if e.startswith(":")} if rc == 0 else set()
            if want <= have:
                found.append((i, sha))
        if not found:
            return None
        return {"index": found[0][0] if len(found) == 1 else None, "all_exist": all(new.strip("0") for _, new in want),
                "untracked": any(self.ok("rev-parse", "-q", "--verify", sha + "^3") for _, sha in found)}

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
        # several commits at once: after `git commit` the two files above are gone, but the other commits still wait
        todo = (self.read(os.path.join("sequencer", "todo")) or "").split(" ")[0]
        if todo in ("pick", "revert"):
            return "cherry-pick" if todo == "pick" else "revert"
        if self.exists("BISECT_LOG"):
            return "bisect"
        return None

    def sequencer_stop(self):
        """(id, subject, number of commits after it) of the commit where a cherry-pick or revert of several stopped."""
        rows = [ln for ln in (self.read(os.path.join("sequencer", "todo")) or "").split("\n") if ln]
        _, sha, subject = (rows[0].split(" ", 2) + ["", ""])[:3]
        return sha, subject, len(rows) - 1

    def removed_but_here(self, old: str) -> int:
        """How many files of the commit `old` are not in HEAD, but something in the folder is in their place."""
        _, out, _ = run(self.top, "diff", *DIFF_OPTS, "--name-only", "--diff-filter=D", "-z", old, "HEAD", "--")
        return len({self._in_place_of(f) for f in out.split("\0")} - {""})

    def overwritten_by(self, target: str, rebase: bool = False) -> Optional[List[str]]:
        """Files that git replaces without asking when it goes from HEAD to `target`: the new commit has them, HEAD does
        not, and the ones in the folder are listed in .gitignore. git only protects untracked files that are not.
        None if git cannot compare the two. A rebase also writes the files that your commits added and removed again."""
        # resolved first: the name can come from a file in .git, and `git diff --output=x` would write a file
        sha = self.g("rev-parse", "-q", "--verify", target + "^{commit}")
        if not sha:
            return []
        rc, out, _ = run(self.top, "diff", *DIFF_OPTS, "--name-only", "--diff-filter=A", "-z", "HEAD", sha, "--")
        if rc != 0:
            return None
        if rebase:
            out += "\0" + run(self.top, "log", *DIFF_OPTS, "--no-show-signature", "--format=", "--name-only", "--diff-filter=A", "-z",
                              sha + "..HEAD", "--")[1]
        here = sorted({self._in_place_of(f) for f in out.split("\0")} - {""})
        found = []
        for i in range(0, len(here), 200):  # Windows allows about 32,000 characters in a command
            out = run(self.top, "status", "--porcelain=v1", "-z", "--no-renames", "--ignored=matching", "--untracked-files=all",
                      "--", *(":(top,literal)" + f for f in here[i:i + 200]))[1]
            gone = [e[3:] for e in out.split("\0") if e.startswith("!! ")]  # "secrets/" when the whole folder is ignored
            found += [f for f in here[i:i + 200] if any(
                f == g.rstrip("/") or g.endswith("/") and f.startswith(g) or g.startswith(f + "/") for g in gone)]
        return [self.from_here(f) for f in found]

    @property
    def has_ignored(self) -> bool:
        return bool(self.g("ls-files", "--others", "--ignored", "--exclude-standard", "--directory", "--", ":(top)"))

    def _in_place_of(self, path: str) -> str:
        """What is in the folder now where git wants to write `path`, or "". It can also be a file, or a link, where
        git needs a folder."""
        at = ""
        for part in path.split("/") if path else ():
            at = posixpath.join(at, part)
            full = os.path.join(self.top, at)
            if os.path.islink(full) or os.path.isfile(full):
                return at
            if not os.path.lexists(full):
                return ""
        return at

    def rebase_stop(self):
        """(word, rest) of the line in the list of `git rebase -i` where git stopped, e.g. ("exec", "make test")."""
        done = (self.read(os.path.join("rebase-merge", "done")) or "").split("\n")[-1]
        word, _, rest = done.partition(" ")
        return {"e": "edit", "x": "exec", "b": "break"}.get(word, word), rest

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
                self.cwd, "reflog", "--date=unix", "-n", "5000",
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
            if not entries and not self.head:
                entries = self._reflog_file()
            self._reflog = entries
        return self._reflog

    def _reflog_file(self) -> List[ReflogEntry]:
        """On a branch without commits, `git reflog` has nothing to say about HEAD. But what it was at before is still written
        down: after `git update-ref -d HEAD`, or on a new branch made with `git switch --orphan`."""
        rows = [re.match(r"[0-9a-f]+ ([0-9a-f]+) [^\t]*> (\d{1,12}) [-+]\d{4}(?:\t(.*))?$", ln) for ln in (self.read(os.path.join("logs", "HEAD")) or "").split("\n")[-5000:]]
        rows = [m.groups() for m in rows if m and m.group(1).strip("0")]
        out = run(self.cwd, "log", "--no-show-signature", "--no-walk", "--ignore-missing", "--stdin", "--format=%H%x1f%s",
                  stdin="\n".join(dict.fromkeys(sha for sha, _, _ in rows)) + "\n")[1] if rows else ""
        about = dict(ln.split("\x1f", 1) for ln in out.split("\n") if "\x1f" in ln)
        return [ReflogEntry(sha, int(ts), action or "", about[sha]) for sha, ts, action in reversed(rows) if sha in about]

    def is_ancestor(self, a: str, b: str) -> bool:
        return self.ok("merge-base", "--is-ancestor", a, b)

    def short(self, sha: str) -> str:
        """Shortest id (7+ characters) that git reads back as this commit.

        7 characters are not always enough in a big repository, and a tag or branch can be
        NAMED like a short id: git then silently picks the tag, not the commit.
        """
        for n in (7, 10, 16):
            if self.g("rev-parse", "-q", "--verify", sha[:n] + "^{commit}") == sha:
                return sha[:n]
        return sha

    def reachable_subjects(self) -> dict:
        """(subject, author and date) of recent commits on any branch, and (subject, first parent) of those on this one,
        each with the time it was made and the id of the newest.
        A subject alone, such as "wip" or "fix", says nothing: work that is really lost can have the same one."""
        found = {}
        for n, where in (300, ["HEAD"]), (1000, ["--branches", "--remotes"]):
            for ln in (self.g("log", "-n", str(n), "--format=" + ORIGIN + "%x1f%ct%x1f%H%x1f%s", *where, "--") or "").split("\n"):
                f = ln.split("\x1f", 7)
                if len(f) == 8:
                    for key in [(f[7], "\x1f".join(f[2:5]))] + ([(f[7], f[0].split(" ")[0])] if n == 300 else []):
                        found[key] = max(found.get(key, (0, "")), (int(f[5]), f[6]))
        return found

    def _same_changes(self, lost, copies) -> bool:
        """True when each of the commits `lost` has a copy that changes the same lines, as after a rebase that was undone.
        The other way round, a copy that is older than the lost commit can miss the work that went into it later."""
        def changes(shas):
            out = run_raw(self.top, "log", *DIFF_OPTS, "--no-show-signature", "--no-walk", "-p", "-U0",
                          "--format=%x01%H%x1f%an%x1f%ae%x1f%at%x1f%s", *shas, "--")[1]
            got = {}
            for part in out.split(b"\x01")[1:]:
                head, _, diff = part.partition(b"\n")
                sha, _, key = head.decode("utf-8", "surrogateescape").partition("\x1f")
                who, _, subj = key.rpartition("\x1f")
                got[sha] = (subj, who), [ln for ln in diff.split(b"\n") if ln[:1] in (b"+", b"-", b"B", b"n", b"d")]
            return got

        pairs = [(copies.get(key, (0, ""))[1], diff) for key, diff in changes(lost).values()]
        if not all(sha for sha, _ in pairs):
            return False
        theirs = changes({sha for sha, _ in pairs})
        return all(theirs.get(sha, (None, None))[1] == diff for sha, diff in pairs)

    def _kept_by_rebase(self, tip: str) -> bool:
        """True when a rebase began at `tip` and kept each commit, maybe with another message or squashed.
        What the rebase made is in the reflog too, so if that is lost as well, it is found by itself."""
        log, start, melted = self.reflog, None, 0
        for i in range(len(log) - 1, 0, -1):
            new = log[i - 1]
            if log[i].sha == tip and re.match(r"(rebase|pull).*\(start\):", new.action):
                start, melted = new.sha, 0
            elif start and re.match(r"rebase.*\((squash|fixup)\):", new.action):
                melted += 1
            elif start and "(finish):" in new.action:
                # git keeps the author and the date of each commit, but not of one that it melts into another
                who = [self.g("log", "--no-show-signature", "--no-merges", "--format=%an%x1f%ae%x1f%at", *what)
                       for what in ([start + ".." + tip], [start + ".." + new.sha])]
                gone = collections.Counter((who[0] or "").split("\n")) - collections.Counter((who[1] or "").split("\n"))
                return bool(who[0] and who[1]) and sum(gone.values()) <= melted
            elif start and "(abort)" in new.action:
                start = None
        return False

    def reachable_parents(self, n: int = 300) -> set:
        out = self.g("log", "-n", str(n), "--format=%P", "HEAD") or ""
        return set(out.split())

    def reachable_origins(self, n: int = 1000) -> dict:
        """(first parent, author and date) and (first parent, tree) of recent commits on any branch, with the newest time.

        Amending or rewording a commit keeps the first pair; undoing it and committing the same files again keeps
        the second. A lost commit that shares either pair was replaced, not lost.
        """
        out = self.g("log", "-n", str(n), "--format=%ct%x1f" + ORIGIN, *(["HEAD"] if self.head else []), "--branches", "--remotes", "--") or ""
        found = {}
        for ln in out.split("\n"):
            f = ln.split("\x1f", 3)
            for key in f[2:]:
                key = (f[1].split(" ")[0], key)
                found[key] = max(found.get(key, 0), int(f[0]))
        return found

    # -- squash merges ---------------------------------------------------
    def _patch(self, a: str, b: str, context: int = 3, paths=()):
        """The diff a..b as (text without line numbers, hunks), or None. A hunk is (file, old start, lines added).

        The text is the same after other commits moved the lines; _shifted() then checks they are the same lines.
        """
        rc, out = run_raw(self.top, "diff", *DIFF_OPTS, "--submodule=short", "--full-index", "-U%d" % context, a, b, "--", *paths)
        if rc != 0:
            return None
        lines, hunks, index, name = [], [], b"", b""
        for ln in out.split(b"\n"):
            if ln.startswith(b"index "):
                index = ln
            elif ln.startswith(b"@@ "):
                old, new = [[int(n) for n in r[1:].split(b",")] for r in ln.split()[1:3]]
                hunks.append((name, old[0], (new + [1])[1] - (old + [1])[1]))
                lines.append(b"@@")
            elif ln.startswith(b"Binary files "):
                lines += [index, ln]  # no text to compare, so the exact blobs must match
            else:
                if ln.startswith(b"diff --git "):
                    name = ln
                lines.append(ln)
        return b"\n".join(lines), hunks

    def _shifted(self, hunks, a: str, b: str, files) -> Optional[list]:
        """Where these hunks of commit `a` start in the later commit `b`, or None. `files` are the files they are in."""
        # git quotes some names in its output, and Windows allows about 32,000 characters in a command
        some = len(files) <= 50 and not any(f.startswith('"') for f in files)
        moves = self._patch(a, b, 0, [":(top,literal)" + f for f in files] if some else ())
        if moves is None:
            return None
        return [(f, start + sum(d for g, s, d in moves[1] if g == f and s < start)) for f, start, _ in hunks]

    @functools.cached_property
    def _main_tips(self) -> List[str]:
        """Where a squash merge would land: the current branch, its upstream and the default branches."""
        names = ["HEAD", "@{u}", "refs/heads/main", "refs/heads/master"]
        for rem in self.remotes:
            names += ["refs/remotes/%s/%s" % (rem, b) for b in ("HEAD", "main", "master")]
        shas = [self.g("rev-parse", "-q", "--verify", n + "^{commit}") for n in names]
        return list(dict.fromkeys(s for s in shas if s))

    @functools.lru_cache(maxsize=None)
    def _g(self, *args) -> Optional[str]:
        return self.g(*args)

    def _forks(self, tip: str, main: str) -> List[str]:
        """The merge bases of a commit and a branch. Many lost branches started at the same place, so ask git from there:
        nothing in the row of lost commits before `tip` can be on `main`."""
        while len(self._lost.get(tip, ())) == 1:
            tip = self._lost[tip][0]
        return (self._g("merge-base", "--all", tip, main) or "").split()

    def squashed_into(self, tip: str, max_commits: int = 2000) -> Optional[str]:
        """The commit on a main branch that contains ALL the changes of the branch that ended at `tip`, or None.

        Only an exact match counts: hiding work that is really lost is worse than a false alarm.
        """
        for main in self._main_tips:
            fork = (self._forks(tip, main) + [""])[0]
            if not fork or fork in (tip, main):
                continue
            files = {ln.partition("\t")[2] for ln in self._raw_changes(fork, tip)}
            if not files:
                continue
            # the same list for every lost branch, so git only has to read it once
            out = self._g("log", *DIFF_OPTS, "--no-show-signature", "--no-merges", "--name-only",
                          "-n", str(max_commits), "--format=%x1e%H", main, "--") or ""
            want = None
            for entry in out.split("\x1e")[1:]:
                sha, _, names = entry.partition("\n")
                if {n for n in names.split("\n") if n} != files:
                    continue  # cheap test first; diffs are only read for commits that touch the same files
                want = want or self._patch(fork, tip)
                got = self._patch(sha + "^", sha)
                # equal text can still be an edit to another copy of the same lines, so the place must match too
                if want and got and want[0] == got[0] and \
                        [h[:2] for h in got[1]] == self._shifted(want[1], fork, sha + "^", files) and \
                        not self.is_ancestor(sha, fork):  # done before, and undone since
                    return sha
        return None

    @functools.lru_cache(maxsize=None)
    def _raw_changes(self, base: str, tip: str) -> set[str]:
        # Compare quoted paths, file modes and complete object IDs, not patch
        # text or rename guesses. Do not compare output with decoding loss.
        rc, out, _ = run(
            self.top, "diff", *DIFF_OPTS, "--raw", "--no-abbrev", base, tip, "--",
        )
        return set(out.rstrip("\n").split("\n")) if rc == 0 and out and "\ufffd" not in out else set()

    def _changes_in_head(self, tip: str, head: str) -> bool:
        """True when every file the lost branch changed is byte for byte the same in `head`, however it got there.

        squashed_into() covers the other case: the files were edited again, but one commit made the same change.
        """
        bases = self._forks(tip, head)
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
        rc, out, _ = run(self.cwd, "rev-list", "--parents", "--stdin", "--not", "--all", stdin="\n".join(cands) + "\n")
        if rc != 0:
            return []
        graph = self._lost = {ln.split()[0]: ln.split()[1:] for ln in out.splitlines()}

        children = {}
        for sha, parents in graph.items():
            for parent in parents:
                children.setdefault(parent, []).append(sha)

        @functools.lru_cache(maxsize=32)
        def back(sha):
            """The commit and all that came before it, as far as nothing else can reach them."""
            got, new = set(), [sha]
            while new:
                s = new.pop()
                if s in graph and s not in got:
                    got.add(s)
                    new += graph[s]
            return got

        tips = [c for c in cands if c in graph]
        if not tips:
            return []
        rc, out, _ = run(self.cwd, "log", "--no-show-signature", "--no-walk", "--stdin", "--format=%H%x1f" + ORIGIN + "%x1f%ct%x1f%s",
                         stdin="\n".join(tips) + "\n")
        about = {f[0]: f[1:] for f in (ln.split("\x1f", 7) for ln in out.split("\n")) if len(f) == 8}
        copies = self.reachable_subjects()
        siblings, origins = self.reachable_parents(), self.reachable_origins()
        amended = {old.sha for new, old in zip(log, log[1:]) if new.action.startswith("commit (amend)")}
        head = self.head or "HEAD"
        res = []
        skipped, squashed = [], []
        for t in tips:
            if any(t in back(r["sha"]) for r in res):
                continue
            if any(t in back(s) for s in squashed):
                continue  # an earlier commit of a branch that was squash-merged
            if not include_copies and t in amended:
                continue  # the new version is on a branch, or is a tip of its own
            parents, tree, *who, made, subj = about.get(t, [""] * 7)
            parents, who, made = parents.split(), "\x1f".join(who), int(made or 0)
            copy = max(copies.get((subj, key), (-1, "")) for key in (who, (parents + [""])[0]))
            if not include_copies and copy[1] and (copy[0] >= made or len(skipped) > 50 or self._same_changes(sorted(back(t))[:100], copies)):
                skipped.append(t)
                continue  # almost always the old copy of a rebased or amended commit
            idx = next(i for i, e in enumerate(log) if e.sha == t)
            moved_by = log[idx - 1].action if idx > 0 else ""
            n = len(back(t))
            if not include_copies and n == 1 and parents:
                # A sibling alone proves nothing: other work can start from the same parent.
                if origins.get((parents[0], who), -1) >= made or (parents[0], tree) in origins:
                    continue  # amended, reworded in a rebase, or committed again
                if len(parents) > 1 and parents[0] in siblings:
                    continue  # a merge that was undone; both sides still exist
            if not include_copies:
                # the branch may have ended at a later commit that was skipped above as a copy
                later, new = set(), [t]
                while new:
                    for s in children.get(new.pop(), ()):
                        if s not in later:
                            later.add(s)
                            new.append(s)
                # the newest few: comparing a commit with the main branches takes 20 ms, and there can be thousands
                ends = [t] + [s for s in skipped if s in later][:5]
                end = next((s for s in ends if self._kept_by_rebase(s)), None) or next(
                    (s for s in ends if self._changes_in_head(s, head) or self.squashed_into(s)), None)
                # `git reset --soft main` and then one commit of it all
                if not end and moved_by.startswith("reset: ") and idx > 1 and log[idx - 2].action.startswith("commit: ") \
                        and self._changes_in_head(t, log[idx - 2].sha):
                    end = t
                if end:
                    squashed.append(end)
                    continue
            res.append({
                "sha": t, "subject": subj, "count": n,
                "when": log[idx].ts, "moved_by": moved_by,
            })
            if len(res) >= limit:
                break
        return res
