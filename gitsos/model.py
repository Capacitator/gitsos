from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional

# how risky is a command? shown next to every suggestion
SAFE = "safe"                      # nothing is deleted or moved
HISTORY = "rewrites history"       # moves a branch; the old position stays in the reflog
LOSES = "can lose uncommitted work"  # may destroy edits that git cannot bring back

STUCK, CAREFUL, TIP = "stuck", "careful", "tip"
ORDER = {STUCK: 0, CAREFUL: 1, TIP: 2}


@dataclass
class Step:
    cmd: Optional[str]          # None = a manual step the user does by hand
    note: str = ""


@dataclass
class Option:
    key: str                    # stable id, used by tests and --json
    label: str
    risk: str
    steps: List[Step] = field(default_factory=list)


@dataclass
class Finding:
    id: str
    severity: str
    title: str
    why: str
    options: List[Option] = field(default_factory=list)
