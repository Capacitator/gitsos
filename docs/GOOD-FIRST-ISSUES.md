# Good first issues (drafts, to be pasted as GitHub issues)

Suggested labels: `good first issue`, `detector`, `docs`, `help wanted`.
Every detector issue needs: a sandbox scenario, a "diagnosed" test, a "fix works as printed" test, and a quiet look-alike.

## 1. `git stash pop` that conflicted
**Labels:** good first issue, detector
After a conflicting `stash pop` the stash is kept and files are conflicted, but no merge is "in progress".
Detect conflicted files with no operation and explain `git restore`/`git checkout --theirs`, `git add`, `git stash drop`.

## 2. Committed a secret or a huge file by mistake (not pushed)
**Labels:** detector
Detect files over a size limit or named like `.env`/`id_rsa` in unpushed commits and explain
`git reset --soft HEAD~N` + `.gitignore`, and when to rotate the secret (always, if pushed).

## 3. Submodules and worktrees
**Labels:** help wanted
Run gitsos inside a submodule and inside a `git worktree`; fix what breaks (`gitdir` paths, `display_path`), add a sandbox scenario for each.

## 4. Translate the README: Hindi, Traditional Chinese, Spanish, Portuguese
**Labels:** good first issue, docs
Put it in `docs/README.<lang>.md`, keep code blocks in English. Translating the *output* strings is a separate, bigger issue (needs an i18n layer).

## 5. Shell integration: show a hint in the prompt when something is STUCK
**Labels:** help wanted
`gitsos --prompt` prints one short word (`rebase`, `merge`, ...) or nothing, fast (<30 ms), for use in PS1 and starship.

## 6. Real-world false-alarm report
**Labels:** help wanted
Run `gitsos` on 5 of your own repositories and open an issue for each `CAREFUL` finding that was not a real problem.
This is the best way to improve it. Please paste the output with private names removed.
