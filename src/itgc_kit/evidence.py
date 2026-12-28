"""The common shape every check returns.

A check produces a *population* (every row it looked at that is in scope, e.g.
all holders of a privileged role) and marks the rows that are exceptions with a
non-empty ``finding``. Auditors want both: the population proves the test was
complete, the exceptions are what management has to answer for.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class CheckResult:
    control_id: str
    check: str
    title: str
    columns: list[str]
    rows: list[dict[str, Any]] = field(default_factory=list)

    @property
    def exceptions(self) -> list[dict[str, Any]]:
        return [r for r in self.rows if r.get("finding")]

    @property
    def status(self) -> str:
        """PASS when nothing in the population is an exception."""
        return "EXCEPTION" if self.exceptions else "PASS"

    def summary(self) -> str:
        return (f"{self.control_id:<8} {self.title:<40} population={len(self.rows):<4} "
                f"exceptions={len(self.exceptions):<4} {self.status}")
