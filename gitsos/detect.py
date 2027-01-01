"""The rules. Each detector reads a Repo and returns zero or more Findings.

A detector must be quiet when nothing is wrong. Every suggested command must work
when pasted as-is; tests/test_fixes.py runs them against real repositories.
"""
from __future__ import annotations

import os
import posixpath
import re
import shlex
from typing import List

from .model import CAREFUL, HISTORY, LOSES, SAFE, STUCK, TIP, ORDER, Finding, Option, Step
from .repo import DEFAULT_BRANCHES, Repo, run


# A plain `git stash` leaves new files where they are, and `git reset --hard` overwrites them. "Commit first" is no
# help either: the reset takes that commit off the branch.
HARD_NOTE = "throws away uncommitted edits, also in new files; safer: `git stash -u` first"


def q(s: str) -> str:
    if os.name == "nt":
        # PowerShell also treats typographic single quotes as delimiters.
        for quote in "'\u2018\u2019\u201a\u201b":
            s = s.replace(quote, quote * 2)
        return "'" + s + "'"
    return shlex.quote(s)


def names(*args: str) -> str:
    """Quote branch and remote names for a git command. Quotes do not stop git from reading a name that starts
    with "-" as an option, so then "--" goes in front."""
    return ("-- " if any(a.startswith("-") for a in args) else "") + " ".join(q(a) for a in args)


def pushed(branch: str) -> str:
    """Branch name for `git push`, where a "+" in front means force: "+main" would overwrite main on the server."""
    return "refs/heads/" + branch if branch.startswith("+") else branch


def own_branch(r: Repo) -> str:
    """The same for a push to a branch of its own. With push.default=upstream, `git push origin feature` goes to the branch that
    feature follows, and that can be main. So then name the place as well."""
    name = pushed(r.branch)
    return name + ":" + name if r.setting("push.default") in ("upstream", "tracking") and r.upstream_push else name


def qpath(path: str) -> str:
    """Quote a file name for a git command. Shell quotes are not enough: git itself expands
    * ? [ and a leading ":" in a path, so a file called "*" would mean every file."""
    if path.startswith(":") or any(c in path for c in "*?[\\"):
        path = ":(literal)" + path
    return q(path)


def batches(files: List[str], size: int = 8) -> List[str]:
    """File names quoted for a command, `size` at a time. A long list is split over several commands and never
    cut short: "..." is not something git understands."""
    return [" ".join(qpath(f) for f in files[i:i + size]) for i in range(0, len(files), size)]


def in_the_way(r: Repo, target: str, verb: str = "copy", rebase: bool = False) -> List[Step]:
    """A first step for commands that check out `target`, when that would destroy files such as .env."""
    files = r.overwritten_by(target, rebase)
    if files is None:
        return [Step(None, "git could not say here which files change: %s the files that .gitignore lists and that you need "
                           "somewhere else first, because git does not protect them" % verb)]
    if not files:
        return []
    what = ", ".join(files[:5]) + (" and %d more" % (len(files) - 5) if len(files) > 5 else "")
    return [Step(None, "first %s %s somewhere else: .gitignore lists it, so git does not protect it, and a file with that name "
                       "is about to take its place" % (verb, what))]


def hidden_edits(r: Repo) -> List[Step]:
    """A first step for `git reset --hard`: some edits are neither shown by `git status` nor saved by `git stash`."""
    files = r.assumed_unchanged
    return [Step(None, "first copy %s somewhere else if you edited %s: git was told to ignore edits there (--assume-unchanged), so "
                       "`git stash` does not save them, and the next commands throw them away" % (
                           ", ".join(files[:5]) + (" and %d more" % (len(files) - 5) if len(files) > 5 else ""),
                           "it" if len(files) == 1 else "them"))] + [
        # else git refuses the reset when such a file is another one there
        Step("git update-index --no-assume-unchanged -- " + b) for b in batches(files)] if files else []


def still_marked(r: Repo) -> List[Step]:
    """Everything is staged, but the conflict is not solved: `git add .` does not look at what is in a file."""
    files = r.staged_markers()
    if not files:
        return []
    return [Step(None, "%s %s staged, but still %s the lines <<<<<<<, ======= and >>>>>>> of a conflict. Open %s, keep the version you want "
                       "and delete those marker lines. If they belong there, go on" % (
                           ", ".join(files[:5]) + (" and %d more" % (len(files) - 5) if len(files) > 5 else ""),
                           *(("is", "has", "it") if len(files) == 1 else ("are", "have", "them"))))] + \
           [Step("git add -- " + b) for b in batches(files)]


SPARSE = "if git says that a file is outside of your sparse checkout, use `git add --sparse` or `git rm --sparse` for it"


def switch(r: Repo, args: str, target: str, note: str = "") -> List[Step]:
    """`git switch`, which also overwrites ignored files unless told not to."""
    there = r.other_worktree(target) if target.startswith("refs/") else ""
    if there and not os.path.exists(there):
        # no command to paste: a prune also deletes what was staged or committed in a folder that was only moved
        gone = r.missing_worktrees()
        others = [p for p in gone if p != there]
        return [Step(None, "'%s' was open in the folder %s (a git worktree), which is not there any more. If you moved or renamed it, run "
                           "`git worktree repair NEW-PATH` and go on there. If you deleted it, run `git worktree prune`, which makes git forget "
                           "%s, and then gitsos again. If it is on a drive that is not connected now, connect that first"
                     % (target[len("refs/heads/"):], there, "it" if not others else
                        "every folder that is missing, also " + ", ".join(others[:5]) + (" and more" if len(others) > 5 else "")))]
    if there:
        return [Step(None, "'%s' is open in another folder (a git worktree), and git does not open a branch twice. Go on there: %s"
                     % (target[len("refs/heads/"):], there))]
    move = in_the_way(r, target, "move")
    return move + [Step("git switch " + ("--no-overwrite-ignore " if move else "") + args, note)]


def ago(seconds: float) -> str:
    s = max(0, int(seconds))
    for unit, n in (("day", 86400), ("hour", 3600), ("minute", 60)):
        if s >= n:
            v = s // n
            return "%d %s%s ago" % (v, unit, "" if v == 1 else "s")
    return "just now"


# ---------------------------------------------------------------- stuck
def leftover_lock(r: Repo) -> List[Finding]:
    ref = r.g("symbolic-ref", "-q", "HEAD")
    paths = [r.display_path(n + ".lock") for n in ("index", "HEAD", "config", "packed-refs", ref) if n]
    found = [p for p in paths if os.path.exists(os.path.join(r.cwd, p))]
    if not found:
        return []
    remove = "Remove-Item -LiteralPath " if os.name == "nt" else "rm "
    return [Finding(
        "index-lock", STUCK, "A leftover lock file is blocking git",
        "git says \"Unable to create '.../%s': File exists\" when a lock file is left behind, "
        "usually after a crash or a killed git command. If no other git command or editor is "
        "running in this repository right now, the file is safe to delete." % posixpath.basename(found[0].replace("\\", "/")),
        [Option("remove-lock", "Delete the stale lock file", SAFE,
                [Step(remove + q(p), "only do this when no other git process is running") for p in found])],
    )]


def unreadable(r: Repo) -> List[Finding]:
    """A disk that was full, a power cut or a sync program can damage .git."""
    problem = r.trouble
    if not problem:
        return []
    opts = [Option("copy", "First copy this whole folder, with .git, to another place", SAFE,
                   [Step("git fsck --full", "then this lists what is damaged; it changes nothing")])]
    if "index file" in problem or "index " in problem and "signature" in problem:
        index = r.display_path("index")
        opts.append(Option("index", "Then let git make a new index (the list of what `git add` has staged)", LOSES,
                           [Step("mv %s %s" % (q(index), q(index + ".broken"))),
                            Step("git reset", "your files stay as they are; you have to `git add` again")]))
    bad = re.search(r"bad object (refs/heads/\S+|HEAD)$", problem, re.M)
    ref = "" if not bad else bad.group(1) if bad.group(1) != "HEAD" else "refs/heads/" + r.branch if r.branch else ""
    last = r.last_readable(ref) if ref else None
    if last:
        path = r.display_path(ref)
        opts.append(Option("ref", "Then put the branch back at its last commit that git can read", HISTORY,
                           ([Step("rm " + q(path))] if os.path.exists(os.path.join(r.cwd, path)) else []) +
                           [Step("git update-ref %s %s" % (q(ref), last), "your files stay as they are; compare them "
                                 "with `git status` and `git diff`")]))
    if r.remotes:
        opts.append(Option("clone", "Or start again from the server", SAFE,
                           [Step(None, "clone the project into a new folder and copy your changed files over. Commits that you "
                                       "never pushed are only in the damaged copy, so keep that")]))
    return [Finding("unreadable", STUCK, "git cannot read all of this repository",
                    "Something in .git is damaged or missing, so the rest of this report would be a guess. git says: "
                    + problem[:300], opts)]


def modify_delete(r: Repo) -> List[Finding]:
    if not r.missing_side:
        return []
    here, there = {
        "merge": ("Your branch", "The incoming branch"),
        "rebase": ("The branch you are rebasing onto", "The commit being replayed"),
        "cherry-pick": ("Your branch", "The commit you are copying"),
        "revert": ("Your branch", "The change that undoes the commit"),
    }.get(r.operation, ("Our side (git calls it 'ours')", "The other side (git calls it 'theirs')"))
    found = []
    for path, code in r.missing_side.items():
        if code == "DD":
            why = "Both sides removed the file at this path. If the file was renamed, check the new names too."
        elif code in ("AU", "UA"):
            why = "Only %s has a file with this name. It may have been renamed." % (here if code == "AU" else there).lower()
        else:
            why = "%s deleted this file. The other side edited it." % (here if code == "DU" else there)
        opts = []
        # A control character turns into a wildcard when printed. Never let git rm match a different file.
        name = qpath(path) if path.isprintable() else None
        exists = os.path.lexists(os.path.join(r.cwd, path))
        if exists:
            opts.append(Option("keep", "Keep the file", SAFE,
                               [Step("git add -- " + name if name else None, "" if name else "use git add with the original name")]))
        note = "this throws away the edits" if exists else "the file is already gone from your folder"
        opts.append(Option("delete", "Delete the file" if exists else "Confirm the deletion", LOSES,
                           [Step("git rm -- " + name if name else None, note if name else "use git rm with the original name")]))
        if r.setting("core.sparseCheckout") == "true":
            why += " " + SPARSE[0].upper() + SPARSE[1:] + "."
        found.append(Finding("modify-delete", STUCK, "Conflict in %s" % path, why, opts))
    return found


def resolve_steps(r: Repo, files: List[str]) -> List[Step]:
    first = []
    if r.missing_side:
        first.append(Step(None, "first choose what to do with each file above" + (
            "; " + SPARSE if r.setting("core.sparseCheckout") == "true" else "")))
        files = [f for f in files if f not in r.missing_side]
        if not files:
            return first
    libs = r.submodule_conflicts
    first += [Step(None, "%s is a submodule: HEAD wants commit %s and the other side %s. Go into that folder, check out or merge "
                        "the commit you need there, and come back" % (f, *(s[:12] if s.strip("0") else "(none)" for s in (a, b))))
             for f, (a, b) in libs.items() if f in files]
    if r.setting("core.sparseCheckout") == "true":
        first.append(Step(None, SPARSE))
    if first and all(f in libs for f in files):
        return first + [Step("git add -- " + b) for b in batches(files)]
    plain = r.without_markers([f for f in files if f in r.both_changed])
    note = []
    if plain:
        what = ", ".join(plain[:5]) + (" and %d more" % (len(plain) - 5) if len(plain) > 5 else "")
        note = [Step(None, "no such lines in %s. If you did not fix that yourself, git could not merge it (e.g. a picture) and "
                           "you have to pick one version: `git checkout --ours -- FILE` takes the one from HEAD, "
                           "`git checkout --theirs -- FILE` the one that came in" % what)]
    return first + [Step(None, "open each conflicted file and look for the lines <<<<<<<, ======= and >>>>>>>; "
                       "keep the version you want and delete those three marker lines")] + note + \
           [Step("git add -- " + b, "tell git each file is resolved" if i == 0 else "")
            for i, b in enumerate(batches(files))]


def stage_first(r: Repo) -> List[Step]:
    """git does not go back while a file is staged and edited again."""
    twice = [f for f in r.status["staged"] if f in r.status["modified"]]
    return [Step("git add -- " + b, "you edited %s after git had changed it, and git will not go back while it is not staged. "
                                    "Copy it somewhere else first if you want to keep that edit"
                                    % ("it" if len(twice) == 1 else "these files") if i == 0 else "")
            for i, b in enumerate(batches(twice))] + [
        # not `git add`: going back would delete the file then, and git has no other copy
        Step("git rm -q --cached -- " + b, "git will not go back after `git add -N`; this forgets that, and leaves the file") for b in batches(r.promised)]


def in_progress(r: Repo) -> List[Finding]:
    op = r.operation
    if not op:
        return []
    files = r.conflicted_files()
    conflict_steps = resolve_steps(r, files) if files else still_marked(r) if op != "bisect" else []
    marked = bool(conflict_steps) and not files

    # abort and skip put the files back, also the ones the user has already fixed by hand, and git has no copy of those.
    # A rebase resets every tracked file; the others leave edits alone that are not staged and not part of the conflict.
    fixed = ("every edit since the rebase stopped is thrown away, also conflicts you" if op == "rebase" else
             "anything you staged is thrown away, also conflicts you already") + \
        " fixed by hand; copy those files somewhere else to keep them"
    ready = stage_first(r)

    if op == "rebase" and not r.exists(os.path.join("rebase-merge", "head-name")) and not r.exists("rebase-apply"):
        return [Finding("rebase", STUCK, "A rebase stopped before it began",
                        "git put your edits aside for a rebase and could then not start it. `--continue` and `--abort` do not work any more.",
                        [Option("quit", "Forget that rebase", SAFE, [
                            Step("git rebase --quit", "your branch stays as it is; edits that git put aside are in `git stash list` then")])])]
    if op == "rebase":
        prog = r.rebase_progress()
        where = "step %d of %d" % (prog[0], prog[1]) if prog else "in the middle"
        onbr = (" of '%s'" % prog[2]) if prog and prog[2] else ""
        word, cmd = r.rebase_stop()
        planned = word in ("edit", "exec", "break")  # so a conflict here comes from another command, run during the stop
        if planned and any(r.exists(h) for h in ("CHERRY_PICK_HEAD", "REVERT_HEAD", "MERGE_HEAD")):
            conflict_steps.append(Step("git commit", "the cherry-pick, revert or merge you started during the rebase"))
        stop = "because it needs you"
        if files:
            stop = "because of conflicts in %d file%s" % (len(files), "" if len(files) == 1 else "s")
        elif planned:
            stop = {"edit": "because you marked this commit with `edit`: change it now, or go on",
                    "exec": "because this command failed: `%s`. git does not run it again when you go on" % cmd[:200],
                    "break": "because you put `break` there"}[word]
        why = ("You are %s of a rebase%s. A rebase replays your commits one by one on top of another base, "
               "and it stopped %s." % (where, onbr, stop))
        if files and planned and r.conflicting_stash():
            why += " This conflict comes from a stash that you applied since then: 'ours' / HEAD is what you have here, and 'theirs' is the stash."
            conflict_steps.append(Step("git commit", "git does not go on while anything is staged; with `git commit --amend` it becomes part of "
                                                     "the last commit instead"))
            conflict_steps.append(Step(None, "the stash is still in `git stash list`, because git keeps one that did not apply cleanly: drop it "
                                             "when you have checked that nothing is missing"))
        elif files and not planned:
            why += (" Careful: during a rebase the words are swapped. 'ours' / HEAD is the branch you are "
                    "rebasing ONTO, and 'theirs' is YOUR commit that is being replayed.")
        cont = [Step("git rebase --continue", "go on to the next commit")]
        if planned and not files and (r.status["modified"] or r.status["staged"] and word != "edit"):
            cont.insert(0, Step(None, "git does not go on while you have edits: `git add` them" + (
                "" if word == "edit" else " and commit them, with `git commit` as a commit of their own or with "
                                          "`git commit --amend` as part of the last one") + ", or `git stash` them"))
        if files and [f for f in r.status["modified"] if f not in files]:
            cont.insert(0, Step(None, "git does not go on while other files have edits that are not staged, and says that you must resolve "
                                      "conflicts: `git add` them if they belong to this commit, or copy them somewhere else"))
        if not files and not planned:
            cont.insert(0, Step(None, "if git said that an untracked file would be overwritten, move that file somewhere else first"))
        opts = [Option("continue", "Resolve the conflict and continue" if files else "Continue the rebase",
                       SAFE, conflict_steps + cont),
                Option("skip", "Drop just this one commit and carry on", LOSES,
                       [Step("git rebase --skip", "this commit's change is left out (it stays in the reflog); " + fixed)]),
                Option("abort", "Give up: go back to how things were before the rebase", LOSES,
                       [Step("git rebase --abort", "your branch returns to where it was when you started; " + fixed)])]
        if planned:
            del opts[1]  # the commit is in already, and --skip would not take it out
        return [Finding("rebase", STUCK, "A rebase is in progress", why, opts)]

    if op == "merge":
        if files:
            why = ("A merge is waiting for you, with conflicting changes from both sides in %d file%s."
                   % (len(files), "" if len(files) == 1 else "s"))
            if r.both_changed:
                why += (" In the files, the part between <<<<<<< HEAD and ======= is YOUR branch, the part "
                        "after ======= is the incoming branch.")
            fin = conflict_steps + [Step("git commit", "finishes the merge")]
        else:
            why = ("A merge is not finished yet. Everything is staged, but a conflict is still in there." if marked else
                   "A merge has no conflicts left but is not finished yet: it needs a commit.")
            fin = conflict_steps + [Step("git commit", "finishes the merge")]
        return [Finding("merge", STUCK, "A merge is in progress", why, [
            Option("finish", "Resolve the conflicts and finish the merge" if files else "Finish the merge", SAFE, fin),
            Option("abort", "Give up: undo the merge attempt", LOSES,
                   ready + [Step("git merge --abort", "back to how things were before `git merge`; " + fixed)]),
        ])]

    if op in ("cherry-pick", "revert"):
        finish = Option("finish", "Resolve and continue", SAFE, conflict_steps + [Step("git %s --continue" % op)])
        problem = "conflicts in %d file%s" % (len(files), "" if len(files) == 1 else "s") if files else "a problem"
        if not (r.exists("CHERRY_PICK_HEAD") or r.exists("REVERT_HEAD")):
            # committed, left out by a reset, never tried because a file was in the way, or `-n`: git keeps no note of which
            sha, subject, more = r.sequencer_stop()
            problem = ("a problem at %s '%s'. Git does not wait for that commit any more; %d other%s still to do"
                       % (sha, subject[:50], more, "" if more == 1 else "s"))
            finish.label = "Go on after that commit"
            finish.steps[-1:] = [Step(None, "git now goes on after %s and does not try it again: if you want it and it is not on "
                                            "your branch yet, run `git %s %s` first" % (sha, op, sha)), finish.steps[-1]]
            if files or r.status["staged"]:
                finish.steps.insert(-2, Step("git commit", "git does not go on while anything is staged"))
        elif not (files or r.status["staged"]):  # --skip leaves edits alone that are not staged
            problem = "a problem: nothing is staged, so there is nothing to commit. The change is probably on your branch already"
            finish = Option("finish", "Leave this commit out and continue", SAFE, [Step("git %s --skip" % op)])
            if r.status["modified"]:
                finish.steps.insert(0, Step(None, "if edits in your folder belong to this commit, `git add` them and run "
                                                  "`git %s --continue` instead" % op))

    if op == "cherry-pick":
        return [Finding("cherry-pick", STUCK, "A cherry-pick is in progress",
                        "You copied a commit onto this branch and it hit %s." % problem,
                        [finish,
                         Option("abort", "Give up", LOSES, ready + [Step("git cherry-pick --abort", fixed)])])]

    if op == "revert":
        return [Finding("revert", STUCK, "A revert is in progress",
                        "You are undoing a commit with `git revert` and it hit %s." % problem,
                        [finish,
                         Option("abort", "Give up", LOSES, ready + [Step("git revert --abort", fixed)])])]

    if op == "am":
        if not files and not r.status["staged"]:  # without --3way git changes nothing when a patch does not fit
            conflict_steps = [Step(None, "the patch does not fit your files, and nothing of it was applied. Look at it with "
                                         "`git am --show-current-patch`, make the change by hand and `git add` the files. "
                                         "`git am --show-current-patch | git apply --reject` does the parts that fit")]
        return [Finding("am", STUCK, "A patch (git am) is half applied",
                        "`git am` stopped while applying a patch series.",
                        [Option("finish", "Resolve and continue", SAFE,
                                conflict_steps + [Step("git am --continue")]),
                         Option("skip", "Skip this patch", LOSES, ready + [Step("git am --skip", fixed)]),
                         Option("abort", "Give up", LOSES, ready + [Step("git am --abort", fixed)])])]

    if op == "bisect":
        start = r.read("BISECT_START") or "HEAD"  # a branch, or an id
        move = in_the_way(r, "refs/heads/" + start) or in_the_way(r, start)
        first = [start] if re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", start) else []  # never a name: it is text from a file
        made = int(r.g("rev-list", "--count", "HEAD", "--not", "--branches", "--tags", "--remotes", "--glob=refs/bisect/*", *first) or 0)
        if made:
            move.insert(0, Step("git branch rescued-work", "keeps the %d commit%s you made during the bisect; pick any name that is still free"
                                % (made, "" if made == 1 else "s")))
        return [Finding("bisect", STUCK, "You are in the middle of a git bisect",
                        "`git bisect` checks out old commits to hunt for a bug, so your files look "
                        "like an older version of the project until you leave bisect mode.",
                        [Option("reset", "Leave bisect and return to your branch", LOSES if move and move[-1].cmd is None else SAFE,
                                move + [Step("git bisect reset", "your branch and files come back")])])]
    return []


def stash_conflict(r: Repo) -> List[Finding]:
    if r.operation or not r.status["conflicted"]:
        return []
    found = r.conflicting_stash()
    if not found:
        return []
    files = r.conflicted_files()
    steps = resolve_steps(r, files)
    add = [s for s in steps if s.cmd]
    opts = [Option("resolve", "Resolve the conflict and keep both", SAFE, steps)]
    # A control character is printed as "?", which git reads as a wildcard: this command could then overwrite another file.
    if found["all_exist"] and not r.missing_side and not any(ord(c) < 32 or ord(c) == 127 for f in files for c in f):
        opts.append(Option("theirs", "Or take the version from the stash for every conflicted file", LOSES,
                           [Step("git checkout --theirs -- " + b, "'theirs' is the stash here; conflicts you already "
                                 "fixed are thrown away" if i == 0 else "")
                            for i, b in enumerate(batches(files))] + add))
    if found["index"] is None:
        # naming one would be a guess, and dropping the wrong stash loses the work in it
        drop = [Step(None, "more than one stash has this change: compare them with `git stash list` and "
                           "`git stash show -p` before you run `git stash drop` on one")]
    else:
        stash = "stash@{%d}" % found["index"]
        drop = [Step(None, "check with `git stash list` that %s is still the same stash: the numbers move when you "
                           "stash something else" % stash),
                Step("git stash drop " + q(stash), "it is still there because git keeps a stash that did not apply cleanly")]
    if found["untracked"]:
        drop.insert(0, Step(None, "this stash also holds untracked files, and git does not put one back when a file with "
                                  "that name exists: check that you have them all"))
    opts += [
        Option("undo", "Or undo the pop: your files as they were, the stash stays in the list", LOSES,
               stage_first(r) + [Step("git reset --merge", "conflicts you already fixed and anything that is staged are thrown away")]),
        Option("drop", "Afterwards, when you have checked that nothing is missing: delete the stash", LOSES, drop),
    ]
    markers = (" In the files, the part after <<<<<<< is what your branch has and the part "
               "after ======= comes from the stash.") if r.both_changed else ""
    return [Finding(
        "stash-conflict", STUCK, "Your stash conflicts with newer changes",
        "`git stash pop` (or apply) stopped halfway: %d file%s changed both in the stash and on your branch. Nothing is "
        "lost, the stash is still in the list.%s You cannot commit until this is resolved."
        % (len(files), "" if len(files) == 1 else "s", markers), opts)]


def unresolved(r: Repo) -> List[Finding]:
    """Conflicts of commands that leave no note in .git about what they were doing."""
    files = r.conflicted_files() if r.status["conflicted"] and not r.operation else []
    if not files:
        return []
    markers = (" In the files, the part after <<<<<<< is what you had and the part after ======= is what came in. Only after "
               "`git checkout -m` it is the other way round: what you had is the part that ends with >>>>>>> local.")
    return [Finding(
        "unresolved", STUCK, "%d file%s with an unresolved conflict" % (len(files), "" if len(files) == 1 else "s"),
        "No merge or rebase is waiting, but git refuses to commit or switch until this is solved. It can come from "
        "`git merge --squash`, `git cherry-pick -n`, `git apply --3way`, `git checkout -m` or a stash that is gone."
        + (markers if r.both_changed else ""),
        [Option("resolve", "Resolve the conflict, then commit as usual", SAFE, resolve_steps(r, files)),
         Option("undo", "Or give up: put the files back as they are in your last commit", LOSES,
                stage_first(r) + [Step("git reset --merge", "conflicts you already fixed and anything that is staged are thrown "
                                                            "away; edits in other files stay")])])]


def detached_head(r: Repo) -> List[Finding]:
    if r.branch is not None or not r.head or r.operation:  # git refuses to switch until the operation is finished
        return []
    unique = int(r.g("rev-list", "--count", "HEAD", "--not", "--branches", "--tags", "--remotes") or 0)
    prev = None
    for e in r.reflog:
        if e.action.startswith("checkout: moving from "):
            prev = e.action[len("checkout: moving from "):].split(" to ")[0]
            break
    if prev and (len(prev) >= 7 and all(c in "0123456789abcdef" for c in prev)):
        prev = None
    back = []
    # in a submodule, going to a branch changes which commit the project around it uses
    submodule = r.g("rev-parse", "--show-superproject-working-tree")
    if prev and not submodule and r.ok("rev-parse", "-q", "--verify", "refs/heads/" + prev):
        back = switch(r, names(prev), "refs/heads/" + prev, "go back to your branch")
    if unique:
        why = ("You are on a 'detached HEAD': not on any branch. You have %d commit%s here that no branch "
               "knows about. If you switch away now, they become hard to find." % (unique, "" if unique == 1 else "s"))
        opts = [Option("save", "Keep this work: put it on a new branch", SAFE,
                       [Step("git switch -c rescued-work", "pick any name that is still free instead of rescued-work")])]
        if back:
            opts.append(Option("discard", "Throw the new commits away and go back (they stay in the reflog for ~30 days)",
                               HISTORY, back))
        return [Finding("detached-head", CAREFUL, "You are on a detached HEAD with unsaved commits", why, opts)]
    why = (("This is a submodule, and here it is normal to be at a commit and not on a branch." if submodule else
            "You are looking at an old commit or a tag, not at a branch.") + " Nothing is wrong and nothing is lost. "
           "Anything you commit here would not belong to a branch.")
    opts = []
    if back:
        opts.append(Option("back", "Go back to your branch", SAFE, back))
    opts.append(Option("branch", "Or start working from here on a new branch", SAFE,
                       [Step("git switch -c my-new-branch", "pick any name")]))
    return [Finding("detached-head", TIP, "You are on a detached HEAD", why, opts)]


# -------------------------------------------------------------- careful
def lost_commits(r: Repo, max_age_days: int = 30, include_copies: bool = False) -> List[Finding]:
    if r.operation in ("rebase", "bisect", "am"):
        return []
    tips = r.lost_tips(max_age_days, include_copies=include_copies)
    out = []
    for t in tips:
        s7 = r.short(t["sha"])
        n = t["count"]
        cause = ""
        mb = t["moved_by"]
        if mb.startswith("reset:"):
            cause = "Looks like a `git reset` moved your branch back."
        elif mb.startswith("checkout: moving from"):
            cause = "Looks like you switched away from it (or deleted its branch) afterwards."
        elif mb:
            cause = "The step after it was: " + mb.split(":")[0] + "."
        opts = [Option("rescue", "Put it back on a new branch (changes nothing else)", SAFE,
                       [Step("git show --stat " + s7, "optional: check it is the work you want"),
                        Step("git branch rescued-" + s7 + " " + s7, "now a branch points to it again")])]
        # only when nothing on the current branch would be left behind
        if r.is_ancestor("HEAD", t["sha"]) and not r.operation:
            opts.append(Option("reset-to", "Or move your CURRENT branch to it", LOSES,
                               in_the_way(r, t["sha"]) + hidden_edits(r) + [Step("git reset --hard " + s7, HARD_NOTE)]))
        out.append(Finding(
            "lost-commits", CAREFUL,
            "%d commit%s that no branch points to: '%s'" % (n, "" if n == 1 else "s", t["subject"][:50]),
            "%s is not on any branch, tag or remote, so normal git commands cannot see it. "
            "git keeps it for about 30 days after you left it. %s" % (("The newest, %s (%s)," if n > 1 else "Commit %s (%s)") % (s7, ago(r.now - t["when"])), cause), opts))
    if len(out) == 3:
        out[-1].why += " There can be more than these three: rescue the ones you want, then run gitsos again."
    return out


def replace_on_server(r: Repo, dest, old: str, label: str) -> Option:
    """Force push over the commit `old`, but never from a feature branch over main, or what the server calls its main branch."""
    remote, name = dest
    main = r.g("symbolic-ref", "-q", "refs/remotes/%s/HEAD" % remote)
    if (name in DEFAULT_BRANCHES or main == "refs/remotes/%s/%s" % (remote, name)) and name != r.branch:  # made with `git switch -c feature origin/main`
        return Option("own-branch", "Push your version to a branch of its own; '%s' on the server stays as it is" % name, SAFE,
                      [Step("git push -u " + names(remote, own_branch(r)))])
    # Name everything: a bare --force-with-lease trusts the last fetch, which editors do in the background,
    # and with push.default=matching it also pushes other branches.
    lease = "%s:%s" % (pushed(name), r.short(old))
    ref = pushed(name) if r.branch == name else "%s:%s" % (pushed(r.branch), pushed(name))
    return Option("force", label, HISTORY,
                  [Step(None, "only do this if nobody else works on this branch: their copy will no longer match"),
                   Step("git push %s %s" % (q("--force-with-lease=" + lease), names(remote, ref)),
                        "stops if the server has anything newer than %s; plain `--force` would delete it" % lease.split(":")[1])])


def then_push(r: Repo, dest, rebased: bool) -> str:
    """What to run after the pull. A plain `git push` refuses when the branch has another name than the one it follows."""
    remote, name = dest
    if r.pushes_to:
        return "then push to '%s'. If your old commits are there already, that needs `--force-with-lease` after a rebase" % r.pushes_to
    if name == r.branch:
        return "then `git push`"
    main = r.g("symbolic-ref", "-q", "refs/remotes/%s/HEAD" % remote)
    if name in DEFAULT_BRANCHES or main == "refs/remotes/%s/%s" % (remote, name):
        there = r.g("rev-parse", "-q", "--verify", "refs/remotes/%s/%s" % (remote, r.branch))
        if not there:
            return "then `git push -u %s`, which makes a branch of its own on the server" % names(remote, own_branch(r))
        lease = q("--force-with-lease=%s:%s" % (pushed(r.branch), r.short(there))) + " " if rebased else ""
        return "then `git push -u %s%s`, to your branch on the server%s" % (lease, names(remote, own_branch(r)), (
            "; it has your old commits, and this stops if anybody else pushed there" if rebased else ""))
    return "then `git push %s`" % names(remote, "%s:%s" % (pushed(r.branch), pushed(name)))


def newer(r: Repo) -> str:
    return "; the pull also overwrites a file that .gitignore lists if the server got one of that name after your last `git fetch`" if r.has_ignored else ""


def pulls(r: Repo, note: str = "", more: str = "", merge_note: str = ""):
    """The commands for `git pull` as a rebase and as a merge, in a form that also works with your edits and settings."""
    dirty, staged = r.status["modified"] or r.status["staged"], r.status["staged"] or r.promised
    # not --autostash when something is staged: it forgets the staged version of a file that was edited again, or that a
    # file is executable, and after `git rm --cached` it stops halfway, in a rebase that only `git rebase --quit` can end
    stash = [Step("git add -- " + b, "git cannot stash a file after `git add -N`") for b in batches(r.promised)] + [
        Step("git stash", "a pull does not start, or forgets what is staged, while something is; `git stash pop --index` "
                          "brings everything back when the pull is done")] if staged else []
    merges = r.g("rev-list", "--merges", "--count", "@{u}..HEAD")
    rebase = stash + [Step("git pull --rebase" + (" --autostash" if dirty and not staged else ""), note + (
        "" if merges in (None, "0") else "; leaves out your merge commit%s, with any conflict you resolved in %s" % (
            ("", "it") if merges == "1" else ("s", "them"))))]
    merge = stash + [Step("git pull --no-rebase" + (" --ff" if "only" in (r.setting("merge.ff"), r.setting("pull.ff")) else "") + more, merge_note or note)]
    return rebase, merge


def folder_for_file(r: Repo) -> List[Step]:
    if not r.replaced:
        return []
    return [Step(None, "first move %s out of the repository: git knows a file with that name, not your folder, and forgets what "
                       "is in there when it puts your edits aside" % ", ".join(r.replaced[:5]))]


def no_shared_commit(r: Repo) -> List[Finding]:
    up, move = r.upstream, in_the_way(r, "@{u}") + folder_for_file(r)
    if r.g("rev-parse", "--is-shallow-repository") == "true":
        return [Finding(
            "diverged", CAREFUL, "The history here is too short to compare with %s" % up,
            "This is a shallow clone (`git clone --depth`): the commit where your branch and '%s' split is not here, so any "
            "count of new commits would be wrong." % up,
            [Option("deepen", "Get the rest of the history, then run gitsos again", SAFE, [Step("git fetch --unshallow")])])]
    return [Finding(
        "diverged", CAREFUL, "Your branch and %s have nothing in common" % up,
        "They do not share a single commit, for example because the project on the server was started with a README and "
        "yours with `git init`. A plain `git pull` refuses to combine them.",
        [Option("merge", "If they belong together: combine both histories with a merge commit", LOSES if move else SAFE,
                move + pulls(r, "files that both have can conflict", " --allow-unrelated-histories")[1])])]


def diverged_or_behind(r: Repo) -> List[Finding]:
    if r.operation or r.branch is None:
        return []
    ab = r.ahead_behind()
    if not ab:
        return []
    ahead, behind = ab
    up = r.upstream
    if ahead and behind and not r.g("merge-base", "HEAD", "@{u}"):
        return no_shared_commit(r)
    dest = r.upstream_push
    old = r.rewritten_after_push() if ahead and behind and dest else None
    if old:
        extra = ahead - behind
        return [Finding(
            "rewritten-after-push", CAREFUL, "You changed commits that were already pushed to %s" % up,
            "An amend or a rebase makes new commits, so the server still has the old version of your work (%d commit%s) "
            "and `git push` is rejected as 'non-fast-forward'. `git pull` would bring the old version back next to the "
            "new one." % (behind, "" if behind == 1 else "s"),
            [replace_on_server(r, dest, old, "Replace the old version on the server with yours"),
             Option("server", "Or drop your new version and go back to what the server has", LOSES,
                    in_the_way(r, "@{u}") + hidden_edits(r) + [Step("git reset --hard " + q(r.upstream_ref if up.startswith("-") else up), HARD_NOTE + (
                        "; also takes %d commit%s off your branch that the server never had" % (extra, "" if extra == 1 else "s")
                        if extra > 0 else ""))])],
        )]
    move = in_the_way(r, "@{u}") if behind else []
    aside = folder_for_file(r) if ahead and behind else []
    move, first = move + aside, in_the_way(r, "@{u}", rebase=True) + aside if ahead and behind else []
    rebase, merge = pulls(r, *([then_push(r, dest, True) + newer(r), "", then_push(r, dest, False) + newer(r)] if dest else []))
    if ahead and behind and not dest:  # it follows another branch of this repository
        return [Finding(
            "diverged", CAREFUL, "Your branch and %s have both moved on" % up,
            "Your branch follows '%s', which has %d commit%s that you don't, and you have %d that it doesn't."
            % (up, behind, "" if behind == 1 else "s", ahead),
            [Option("rebase", "Put your commits on top of it (straight history)", LOSES if first else HISTORY,
                    first + rebase),
             Option("merge", "Or combine both histories with a merge commit", LOSES if move else SAFE,
                    move + merge)])]
    if ahead and behind:
        gone = r.pushed_and_removed() if dest else []
        mine, last = "", []
        if gone:
            mine = (" You pushed %s yourself, from this branch. If you squashed or removed that on purpose, A and B bring it back."
                    % (", ".join("'%s'" % s[:50] for s in gone[:3]) + (" and %d more" % (len(gone) - 3) if len(gone) > 3 else "")))
            last = [replace_on_server(r, dest, r.g("rev-parse", "@{u}"), "Or, only if you removed them on purpose: take them off the server")]
        return [Finding(
            "diverged", CAREFUL, "Your branch and %s have both moved on" % up,
            "You have %d commit%s that the server doesn't, and the server has %d that you don't. "
            "%sDo NOT use `git push --force`: it would delete the other "
            "%d commit%s from the server.%s" % (ahead, "" if ahead == 1 else "s", behind,
                                                "`git push` will be rejected. " if dest[1] == r.branch and not r.pushes_to else "", behind, "" if behind == 1 else "s", mine),
            [Option("rebase", "Put your commits on top of the server's (straight history)", LOSES if first else HISTORY,
                    first + rebase),
             Option("merge", "Or combine both histories with a merge commit", LOSES if move else SAFE,
                    move + merge)] + last,
        )]
    if behind:
        return [Finding(
            "behind", TIP, "%s has %d new commit%s you don't have" % (up, behind, "" if behind == 1 else "s"),
            "Nothing is wrong. Your branch is simply behind.",
            [Option("pull", "Bring them in (cannot create a conflict)", LOSES if move else SAFE,
                    move + [Step("git pull%s --ff-only%s" % (
                        # with pull.rebase it is a rebase after all, and that one follows rebase.autoStash
                        " --no-rebase" if r.setting("pull.rebase") or r.setting("branch.%s.rebase" % r.branch) else "",
                        " --no-autostash" if r.setting("merge.autoStash") == "true" else ""), "stops if your edits are in the way; but a file that .gitignore lists is "
                                                "overwritten if the server has one with that name")])],
        )]
    return []


# ------------------------------------------------------------------ tips
def wrong_branch(r: Repo) -> List[Finding]:
    if r.operation or r.branch not in DEFAULT_BRANCHES or not r.upstream_push:  # it can follow a branch in this repository
        return []
    ab = r.ahead_behind()
    if not ab or ab[0] == 0 or ab[1] != 0 or r.pushes_to and r.on_server:  # pushed to a fork
        return []
    ahead, up = ab[0], r.upstream
    return [Finding(
        "commits-on-main", TIP,
        "%d unpushed commit%s sit directly on '%s'" % (ahead, "" if ahead == 1 else "s", r.branch),
        "If that is what you wanted, ignore this. If you meant to work on a separate branch, you can move "
        "the commits there and put '%s' back to match %s. Your uncommitted edits stay where they are." % (r.branch, up),
        [Option("move", "Move the commits to a new branch", HISTORY,
                [Step("git switch -c my-feature", "pick any name; the commits come with you"),
                 Step("git branch -f " + names(r.branch, up), "'%s' goes back to match the server" % r.branch)])],
    )]


def no_upstream(r: Repo) -> List[Finding]:
    if r.operation or r.branch is None or not r.head or r.upstream or not r.remotes:
        return []
    if r.upstream_push:
        return []  # git knows where it goes, but the branch is not there: usually merged and deleted on the server
    fork = r.push_remote
    remote = fork or ("origin" if "origin" in r.remotes else r.remotes[0])
    there = "%s/%s" % (remote, r.branch)
    if fork and r.is_ancestor("HEAD", "refs/remotes/" + there):
        return []  # pushed, and `git push` knows where to go
    if r.ok("rev-parse", "-q", "--verify", "refs/remotes/" + there):  # pushed without -u
        return [Finding(
            "no-upstream", TIP, "'%s' does not know that it belongs to '%s'" % (r.branch, there),
            "The branch is on the server, but without this link a plain `git push` or `git pull` may not know where to go.",
            [Option("link", "Link the two", SAFE, [Step("git branch " + q("--set-upstream-to=" + there))])],
        )]
    return [Finding(
        "no-upstream", TIP, "'%s' is not on %s yet" % (r.branch, remote),
        "`git push` goes to '%s', as your settings say." % fork if fork else
        "A plain `git push` will fail with \"has no upstream branch\" until you tell git where this branch goes.",
        [Option("push", "Push it and remember where it goes", SAFE,
                [Step("git push -u " + names(remote, pushed(r.branch)))])],
    )]


def staged_by_mistake(r: Repo) -> List[Finding]:
    st = r.status["staged"]
    if r.operation or not st or r.status["conflicted"]:
        return []
    # ":/" is every file in the repository, also when the user is in a subfolder
    what = batches(st)[0] if len(st) <= 6 else ":/"
    note = "all %d files" % len(st) if len(st) > 6 else ""
    # the staged copy of these is not what is in the folder, and unstaging throws that copy away
    differ = len(set(st) & set(r.status["modified"]))
    if differ:
        note += ("; " if note else "") + ("%d of them changed or deleted again after `git add`: the staged version is "
                                          "thrown away, only what is in the folder now is kept" % differ)
    return [Finding(
        "staged", TIP, "%d file%s staged for the next commit" % (len(st), "" if len(st) == 1 else "s"),
        "If you did not mean to include everything, you can unstage without losing your edits.",
        [Option("unstage", "Unstage (your edits stay in the files)", LOSES if differ else SAFE,
                # before the first commit there is no HEAD to restore from
                [Step(("git restore --staged -- " if r.head else "git reset -q -- ") + what, note)])],
    )]


def last_action(r: Repo, have_lost: bool) -> List[Finding]:
    log = r.reflog
    if not r.head or not log or r.operation or r.now - log[0].ts > 86400:
        return []
    e = log[0]
    prev = log[1].sha if len(log) > 1 else None
    a = e.action
    p7 = r.short(prev) if prev else None
    ab = r.ahead_behind()
    pushed = r.on_server
    what, opts = None, []
    if a.startswith("commit (initial)") or not prev or re.match(r"(rebase|pull).*\((start|pick|continue|reword|edit|squash|fixup)\):", a) or \
            re.match(r"(rebase|pull\b.*--rebase.*):(?! Fast-forward)", a) and "(finish)" not in a:  # git before 2.26
        return []  # the last kind is a rebase on a detached HEAD, where git makes no note of the start
    rebased = a.startswith(("rebase", "pull")) and "(finish)" in a
    if rebased:
        # The entry before is the last replayed commit, and ORIG_HEAD can be one too (a `git reset` during the
        # rebase changes it). The branch's own reflog has one entry for the whole rebase.
        ref = r.g("symbolic-ref", "-q", "HEAD")
        last = ref and r.g("reflog", "-n", "1", "--date=unix", "--format=%gd %gs", ref) or ""
        # a rebase that changed nothing writes nothing there, and then the last entry is an older rebase
        done = "(finish)" in last and "@{%d}" % e.ts in last
        prev = r.g("rev-parse", "-q", "--verify", "@{1}") if done else None
        p7 = r.short(prev) if prev else None
    # not --merge: that one throws away everything that is staged
    keep = "git reset --keep %s" % p7
    stops = "changes nothing if your uncommitted edits are in the way; staged files are no longer staged afterwards"
    differ = len(set(r.status["staged"]) & set(r.status["modified"]))
    if differ:
        stops += "; %d of them changed again after `git add`: the staged version is thrown away" % differ
    back = r.removed_but_here(prev) if prev else 0
    if back:
        stops += ("; %d file%s in your folder can be overwritten by the old version: git protects untracked files, but not "
                  "one that .gitignore lists" % (back, "" if back == 1 else "s"))
    keep_risk = LOSES if differ or back else HISTORY
    if a.startswith("commit (amend)"):
        what = "amended the last commit"
        opts = [Option("undo", "Put the commit as it was before the amend back (the amended edits stay staged)", HISTORY,
                       [Step("git reset --soft " + p7)])]
    elif rebased:
        what = "finished a rebase"
        if prev and prev != e.sha:
            opts = [Option("undo", "Go back to how the branch was before the rebase", keep_risk, [Step(keep, stops)])]
    elif a.startswith("commit (merge)") or a.startswith("merge ") or a.startswith("pull"):
        what = "merged or pulled"
        if prev != e.sha:
            opts = [Option("undo", "Undo it (keeps your uncommitted edits)", keep_risk, [Step(keep, stops)])]
    elif a.startswith("commit"):
        what = "made a commit"
        if pushed:
            return []  # every normal commit-then-push would trigger this; not worth the noise
        else:
            opts = [Option("undo", "Undo the commit but keep all its changes staged", HISTORY,
                           [Step("git reset --soft HEAD~1", "to re-do it with a different message: `git commit --amend`")])]
    elif a.startswith("checkout: moving from"):
        if r.branch is None and r.g("rev-parse", "--show-superproject-working-tree"):
            return []  # `git submodule update` did that, and going back to a branch changes which commit the project around it uses
        what = "switched branch"
        old = a[len("checkout: moving from "):].split(" to ")[0]
        if r.ok("rev-parse", "-q", "--verify", "refs/heads/" + old):
            opts = [Option("back", "Go back to where you were", SAFE, switch(r, "-", "refs/heads/" + old))]
        elif old == prev:  # it was a detached HEAD, which `git switch -` refuses
            opts = [Option("back", "Go back to where you were (not on a branch)", SAFE,
                           switch(r, "--detach " + p7, p7))]
        else:
            return []  # that branch is deleted
    elif a.startswith("cherry-pick") or a.startswith("revert"):
        what = "copied or reverted a commit"
        opts = [Option("undo", "Undo it but keep its changes staged", HISTORY, [Step("git reset --soft " + p7)])]
    elif a.startswith("reset:") and not have_lost and prev != e.sha:  # the same commit: e.g. `git stash`
        what = "ran git reset"
        opts = [Option("undo", "Move the branch back to where it was before", LOSES,
                       in_the_way(r, prev) + hidden_edits(r) + [Step("git reset --hard " + p7, HARD_NOTE)])]
    if not opts:
        return []
    if r.branch_on_server and a.startswith(("commit", "merge", "rebase", "cherry-pick", "revert")) and "Fast-forward" not in a:
        opts[0].steps.append(Step(None, "careful: this is on the server already, so after the undo `git push` is rejected. To undo a "
                                        "change that others may have, use `git revert`"))
    return [Finding("last-action", TIP, "Your last git action (%s): you %s" % (ago(r.now - e.ts), what),
                    "git remembers every move in the reflog, so most of these can be undone. The reflog says: " + a[:70], opts)]


# ----------------------------------------------------------------- deep
def dangling_stashes(r: Repo) -> List[Finding]:
    """--deep only: stashes that were dropped but are still in the object store."""
    rc, out, _ = run(r.cwd, "fsck", "--no-reflogs", "--unreachable", "--no-progress")
    if rc not in (0, 1):
        return []
    # only the newest stash has a ref of its own, so fsck also calls the older ones in the list unreachable
    kept = set((r.g("stash", "list", "--format=%H") or "").split())
    gone = [ln.split()[-1] for ln in out.splitlines() if ln.startswith("unreachable commit ")]
    # in a partial clone that is every commit, so ask for all of them at once; a stash commit has 2 or 3 parents
    out = run(r.cwd, "log", "--no-show-signature", "--no-walk", "--stdin", "--min-parents=2", "--format=%ct%x1f%H%x1f%s",
              stdin="\n".join(s for s in gone if s not in kept) + "\n")[1] if gone else ""
    rows = [ln.split("\x1f", 2) for ln in out.split("\n")]
    found = [(int(f[0]), f[1], f[2]) for f in rows if len(f) == 3 and f[2].startswith(("WIP on ", "On "))]
    found.sort(reverse=True)
    out_f = []
    for ts, sha, s in found[:3]:
        move = in_the_way(r, sha)
        out_f.append(Finding(
            "dropped-stash", CAREFUL, "A dropped stash can still be recovered: '%s'" % s[:50],
            "Stash %s (%s) was dropped or cleared but git has not cleaned it up yet." % (r.short(sha), ago(r.now - ts)),
            [Option("apply", "Apply it to your working folder", LOSES if move else SAFE,
                    move + [Step("git stash apply " + sha, "or `git stash store -m recovered " + sha + "` to put it back in the list")])]))
    return out_f


def diagnose(r: Repo, deep: bool = False, max_age_days: int = 30, include_copies: bool = False) -> List[Finding]:
    found: List[Finding] = []
    found += leftover_lock(r)
    damaged = unreadable(r)
    if damaged:
        return found + damaged
    found += modify_delete(r)
    found += in_progress(r)
    conflict = stash_conflict(r) or unresolved(r)
    found += conflict
    if not conflict:
        found += detached_head(r)
    lost = lost_commits(r, max_age_days, include_copies)
    found += lost
    if not conflict:  # git refuses most of these commands while files are conflicted
        found += diverged_or_behind(r)
        found += wrong_branch(r)
        found += no_upstream(r)
        found += staged_by_mistake(r)
        found += last_action(r, bool(lost))
    if deep:
        found += dangling_stashes(r)
    return sorted(found, key=lambda f: ORDER[f.severity])
