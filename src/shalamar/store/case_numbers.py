"""The case number every case gets, one sequence per programme (src/shalamar/programmes.py)."""

from __future__ import annotations

from shalamar.store.base import Connection


class CaseNumbers(Connection):
    def case_numbers(self, programme: str, refs: list[str]) -> dict[str, int]:
        """The case number of each case, given now to any that has none, in the order listed
        (oldest first): numbers are never reused or changed."""
        have = {
            r[0]: r[1] for r in self.db.execute("SELECT ref, number FROM case_number WHERE programme=?", (programme,))
        }
        new = [ref for ref in dict.fromkeys(refs) if ref not in have]
        if new:
            with self.db:
                top = self.db.execute(
                    "SELECT COALESCE(MAX(number), 0) FROM case_number WHERE programme=?", (programme,)
                ).fetchone()[0]
                for i, ref in enumerate(new, top + 1):
                    self.db.execute(
                        "INSERT OR IGNORE INTO case_number (programme, ref, number) VALUES (?,?,?)", (programme, ref, i)
                    )
                    have[ref] = i
        return {ref: have[ref] for ref in refs}
