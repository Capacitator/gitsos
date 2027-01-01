# Changelog

## 0.4.0

- Says so when a file is staged with the `<<<<<<<` lines of a conflict still in it, as after `git add .` in the middle of a merge or rebase.
  Before, it offered `git commit` or `git rebase --continue` without a word about them.
- Finds lost commits also on a branch that has no commits yet, for example after `git update-ref -d HEAD`.
- After a pull, prints a push command that works when the branch has another name on the server, and never one that sends a feature branch to main.
  The advice after an amend could do that with the setting `push.default=upstream`.
- Keeps commits that you made during a `git bisect`, and explains a stash conflict in the middle of a rebase the right way round.
- Names files with `--assume-unchanged` before a `git reset --hard`, because `git stash` does not save your edits in them.
- Better advice for a worktree folder that was moved or deleted, a sparse checkout, a submodule, and a fork set with `remote.pushDefault`.

## 0.3.0

- When one side deleted a file and the other edited it, says which side deleted it and gives both commands: keep the file or delete it.
  Before, it told you to look for `<<<<<<<` lines that are not there. By @KangW1201 (#15).
- New practice repository: `gitsos --sandbox modify-delete`.

## 0.2.1

- First version on PyPI: `pipx install gitsos`. The code is the same as 0.2.0.

## 0.2.0

- Names an ignored file (such as `.env`) before a suggested command that makes git overwrite it, and no longer calls that command `[safe]`.
- Pull advice that also works with staged files, local settings, unrelated histories and a treeless clone.
- Sees conflicts left by `git merge --squash` and `git cherry-pick -n`, other lock files, and repositories that git cannot read.
- Starts no program that the repository brings along: hooks, filters, submodule settings, Python files next to it.
- Says where the commands belong when it looked at another folder.
- Fewer false alarms after a squash, a rebase or a removed commit.
- Much faster with many squash-merged branches and long reflogs.
- `| head`, Ctrl-C and old Windows consoles no longer give a traceback or codes.

## 0.1.0

First version.
