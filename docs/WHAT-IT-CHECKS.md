# What gitsos checks

Severity: **STUCK** git is blocked until you act. **CAREFUL** work could be lost. **TIP** worth knowing.
Every command is labelled `safe`, `rewrites history` (moves a branch; the old position stays in the reflog) or
`can lose uncommitted work`. `--abort` and `--skip` have the last label, because they throw away conflicts you already fixed
(in a rebase, every edit since it stopped).

| id | severity | trigger (read from) | options offered |
|---|---|---|---|
| `index-lock` | STUCK | `index.lock`, `HEAD.lock`, `config.lock`, `packed-refs.lock` or the lock of the current branch exists in `.git` | delete it (safe if no git process is running) |
| `unreadable` | STUCK | `git status` or `git rev-list --all` fails: a damaged index, commit or branch file | copy the folder, `git fsck`, new index, branch back to its last readable commit, fresh clone. Nothing else is reported then. |
| `rebase` | STUCK | `rebase-merge/` or `rebase-apply/` in the git dir | continue, skip, abort (no skip when it stopped at an `edit`, `exec` or `break` of yours). Step number from `msgnum`/`end`. |
| `modify-delete` | STUCK | a conflicted file is missing on one or both sides (`git status`, DU, UD, AU, UA, DD) | choose for each file before continuing. Keep the copy in your folder with `git add`, or delete it with `git rm` (throws away edits). If both sides renamed it, check the new names and confirm removal of the old one. |
| `merge` | STUCK | `MERGE_HEAD` | finish (resolve, `git add`, `git commit`), abort |
| `cherry-pick` | STUCK | `CHERRY_PICK_HEAD`, or `pick` in `sequencer/todo` | continue (or skip, when nothing is left to commit), abort |
| `revert` | STUCK | `REVERT_HEAD`, or `revert` in `sequencer/todo` | continue (or skip, when nothing is left to commit), abort |
| `am` | STUCK | `rebase-apply/applying` | continue, skip, abort |
| `bisect` | STUCK | `BISECT_LOG` | `git bisect reset` |
| `stash-conflict` | STUCK | conflicted files, no operation in progress, and a stash holds exactly the incoming version of each of them (`git status`, `git diff --raw`) | resolve and `git add`; take the stash's version; `git reset --merge`; then `git stash drop` |
| `unresolved` | STUCK | conflicted files, no operation in progress and no such stash: `git merge --squash`, `git cherry-pick -n`, `git apply --3way`, `git checkout -m` | resolve and `git add`; `git reset --merge` |
| `detached-head` | CAREFUL if commits exist that no branch/tag/remote has, else TIP | `HEAD` is not a branch | save to a new branch, or go back to the previous branch (taken from the reflog) |
| `lost-commits` | CAREFUL | commits in the HEAD reflog (last 30 days) that no ref can reach (`git rev-list <shas> --not --all`), minus old copies of amended/rebased commits and branches that were squash-merged | put it on a new branch; or, if that leaves nothing behind, move the current branch to it |
| `dropped-stash` | CAREFUL | `--deep`: unreachable commits with 2+ parents and a `WIP on`/`On` subject (`git fsck`) | `git stash apply <sha>` |
| `diverged` | CAREFUL | ahead and behind upstream | `pull --rebase`, `pull --no-rebase`. Warns against `push --force`. |
| `rewritten-after-push` | CAREFUL | like `diverged`, but the server's tip is in the HEAD reflog and each commit only the server has has a newer version on your branch (same author, author date and committer, and the same subject or change) | `push --force-with-lease=<branch>:<old commit>`, or reset to the server's version |
| `behind` | TIP | behind upstream only | `git pull --ff-only` |
| `commits-on-main` | TIP | on `main`/`master`, ahead of upstream, not behind | move commits to a new branch and reset `main` |
| `no-upstream` | TIP | branch with commits, a remote exists, no upstream | `git push -u` |
| `staged` | TIP | staged files, nothing else going on | `git restore --staged` |
| `last-action` | TIP | newest HEAD reflog entry, less than 24 h old: commit (unpushed), amend, merge/pull, rebase finish, cherry-pick/revert, reset, switch | the matching undo |

Quiet by design: an in-progress rebase does not also report a "detached HEAD" or "lost commits"; a plain
commit that is already pushed produces no tip; old copies from amend/rebase are not "lost".
A commit counts as an old copy when it was amended according to the reflog, or when a commit you still have has the same
subject plus the same author and author date or the same parent, or the same parent plus the same author and author date, or
the same parent and the same files. All commits of a branch count as old copies when the reflog shows that it was rebased and
that none of them was left out.
A deleted branch is treated as merged in two cases: every file it changed is exactly the same in `HEAD` now, or one commit on
the current branch, its upstream or `main`/`master` (the newest 2,000) makes exactly the same change as the whole branch. Anything less, such as
a squash that was edited on the way in and has different contents, is still reported. Use `--include-copies` to see all.
