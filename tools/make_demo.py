"""Render real gitsos output into docs/*.svg (no dependencies).

    python3 tools/make_demo.py
Builds the sandbox scenarios in a temp folder, runs gitsos on them with --color=always, and draws the
output as an SVG terminal. The pictures in the README are exactly what the tool printed.
"""
import html
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from gitsos import sandbox  # noqa: E402

COL = {"1": "#f0f6fc", "2": "#8b949e", "1;31": "#ff7b72", "1;33": "#e3b341", "32": "#56d364", "36": "#79c0ff"}


def run_gitsos(repo):
    env = dict(os.environ, PYTHONPATH=ROOT, COLUMNS="92")
    p = subprocess.run([sys.executable, "-m", "gitsos", "--color", "always"], cwd=repo, capture_output=True, text=True, env=env)
    return p.stdout


def svg(title_cmd, text, out, prelude=()):
    lines = [("\033[2m$ " + c + "\033[0m") for c in prelude] + [("\033[2m$ " + title_cmd + "\033[0m")] + text.rstrip("\n").split("\n")
    plain = lambda l: re.sub(r"\033\[[0-9;]*m", "", l)
    W = max(len(plain(l)) for l in lines)
    cw, lh, pad = 8.45, 19, 20
    rows = []
    for i, l in enumerate(lines):
        spans, cur = [], "#c9d1d9"
        for part in re.split(r"(\033\[[0-9;]*m)", l):
            m = re.fullmatch(r"\033\[([0-9;]*)m", part)
            if m:
                cur = "#c9d1d9" if m.group(1) in ("0", "") else COL.get(m.group(1), "#c9d1d9")
            elif part:
                spans.append('<tspan fill="%s">%s</tspan>' % (cur, html.escape(part)))
        rows.append('<text x="%d" y="%d" xml:space="preserve">%s</text>' % (pad, pad + 30 + i * lh, "".join(spans)))
    w, h = int(W * cw + pad * 2), int(len(lines) * lh + pad * 2 + 30)
    doc = ('<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d" '
           "font-family=\"Menlo, Consolas, 'DejaVu Sans Mono', monospace\" font-size=\"14\">"
           '<rect width="%d" height="%d" rx="10" fill="#0d1117"/>'
           '<circle cx="22" cy="18" r="6" fill="#ff5f56"/><circle cx="42" cy="18" r="6" fill="#ffbd2e"/>'
           '<circle cx="62" cy="18" r="6" fill="#27c93f"/>%s</svg>') % (w, h, w, h, w, h, "\n".join([""] + rows + [""]))  # one row per line, for readable diffs
    with open(out, "w", newline="\n") as f:
        f.write(doc + "\n")
    print("wrote", out, w, "x", h)


if __name__ == "__main__":
    for scenario, name, pre in (("reset-hard", "demo-lost-commits", ["git reset --hard HEAD~2   # oops"]),
                                ("rebase-conflict", "demo-rebase", ["git rebase main", "# CONFLICT (content): Merge conflict in app.py", "# ...now what?"])):
        d = tempfile.mkdtemp(prefix="gitsos-demo-")
        try:
            repo = sandbox.build(scenario, d)
            svg("gitsos", run_gitsos(repo).replace(repo, "~/myproject"), os.path.join(ROOT, "docs", name + ".svg"), pre)
        finally:
            shutil.rmtree(d, True)
