# Launch plan (honest version)

No fake stars, no "please star" DMs, no star-for-star groups, no posting the same text everywhere on one day.
Goal: let people who are stuck in git find it, try it in 20 seconds, and tell us where it is wrong.

## Before posting (checklist)
- [ ] Sufal approves creating `Capacitator/gitsos` (nothing has been pushed yet).
- [ ] Push, then **watch the first CI run**: the matrix (ubuntu + macOS, Python 3.9/3.11/3.13) has not run yet. Only macOS + Python 3.11 was run locally. Windows is untested and the README should say so (it does).
- [ ] Repo description: "Stuck in git? Reads your repo's state and tells you what happened and what to type. Read-only." Topics: `git`, `cli`, `python`, `undo`, `reflog`, `rebase`, `merge-conflicts`, `beginners`, `developer-tools`.
- [ ] Social preview image: render `docs/demo-lost-commits.svg` to PNG at 1280x640.
- [ ] Publish the 10 drafts from GOOD-FIRST-ISSUES.md as issues with labels.
- [ ] Tag `v0.1.0`. Test `pipx install git+https://github.com/Capacitator/gitsos` on a machine that is not yours.
- [ ] PyPI: only with Sufal's own PyPI account and his go-ahead (the name `gitsos` was free on 21 Dec 2026). `pipx install gitsos` in the README is much better than a git URL.
- [ ] Read the README as a stranger: in 10 seconds, do you see what it does and the picture?

## Timing
Dec 24 to Jan 1 is a dead zone on HN and Reddit. Launch on a **Tuesday or Wednesday in January 2027**
(for example Tue 12 Jan), when people are back at work and students start the new term.
Show HN works best around 8-10 am US Eastern = **9-11 pm in Taiwan** (UTC+8, 13 h ahead of Eastern in winter). Be awake and reply for the first 3 hours.

## Day 1: Show HN, once
Title: `Show HN: Gitsos – reads your repo's state and tells you how to get out of a git mess`
First comment, in Sufal's own words: why (the Stack Overflow numbers: 16.8M views on "undo last commit"), what it is not
(not a TUI, does not run anything, not AI), how every suggestion is tested by running it on a real broken repo, the
measured table, the known false alarm (squash-merged branches), and the ask: "tell me which git situation I forgot".
Expect the replies "just use reflog" and "ugit/lazygit exist": answer politely, link them, say the difference once.

## Week 1-2: the people who are stuck (one post each, read each community's self-promotion rules first)
- r/git: show the demo picture, ask for situations. r/learnprogramming and r/cscareerquestions mostly ban self-promo:
  only post if the rules allow a "tool I made" thread; otherwise skip.
- r/commandline and r/Python (use the Showcase / weekly thread if there is one).
- r/developersIndia (flair for projects) and Indian college dev groups (GDG/campus Discord or WhatsApp groups Sufal is already in):
  angle "git mein phans gaye? try this", for students writing their first group project.
- Taiwan: a short Mandarin post in the Python Taiwan / Taiwan software Facebook groups and PTT Soft_Job with the demo picture
  (Sufal writes it himself, casual tone). Taiwan university CS clubs. Check for a local PyCon TW / COSCUP lightning-talk slot later in the year; do not promise one.
- Content: a post "Every way I got stuck in git, ranked by Stack Overflow views, and how a tool can tell which one you are in".
  That is the trust-earning piece (dev.to or personal site), with the table from EVIDENCE.md. Optional 30-second Hinglish
  screen-recording short ("reset --hard ke baad commits wapas") on his creator account; only if he wants to.

## Ongoing
- Answer every issue within a day; each fixed false alarm becomes a line in the changelog thanking the reporter.
- Add scenarios people report. This is the project's moat: a growing set of real, tested broken repositories.
- Submit to curated lists only where it truly fits (awesome-git style lists, awesome-cli-apps), one PR each, following their rules, and only after real users exist.
- Do not answer Stack Overflow questions with links to your own tool; it gets flagged. Help people for real, mention it only if it is the honest best answer and disclose that you wrote it.

## What success looks like
Month 1: tens of stars from real users, 3-5 people reporting situations, one or two merged scenarios.
Hundreds of stars would be a very good outcome; the neighbours (ugit, ohshitgit) are at about 1.5k after years. If the first
false-alarm reports do not turn into fixes within days, stop promoting and fix quality first.
