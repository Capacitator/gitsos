# Changelog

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
