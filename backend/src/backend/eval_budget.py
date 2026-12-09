import sqlite3
from contextlib import closing, contextmanager
from decimal import ROUND_CEILING, Decimal
from pathlib import Path

from backend.errors import Problem

UNITS = Decimal(1_000_000_000)


def dollars(value: str | float | Decimal) -> int:
    amount = Decimal(str(value))
    if not amount.is_finite() or amount < 0:
        raise ValueError("The evaluation budget must be a non-negative USD amount.")
    return int((amount * UNITS).to_integral_value(rounding=ROUND_CEILING))


class EvaluationBudget:
    def __init__(self, path: Path, cap: int):
        self.path = path
        self.cap = cap
        with self._transaction() as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS budget (id INTEGER PRIMARY KEY, cap INTEGER NOT NULL)"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS attempts (id INTEGER PRIMARY KEY, reserved INTEGER NOT NULL, billed INTEGER)"
            )
            db.execute(
                """CREATE TABLE IF NOT EXISTS measurements (
                    attempt_id INTEGER PRIMARY KEY, duration_ms INTEGER NOT NULL,
                    input_tokens INTEGER, output_tokens INTEGER
                )"""
            )
            db.execute("INSERT OR IGNORE INTO budget VALUES (1, ?)", (cap,))
            row = db.execute("SELECT cap FROM budget WHERE id = 1").fetchone()
            if row[0] != cap:
                raise Problem(
                    409, "The approved budget is different from this evaluation's saved budget."
                )

    @contextmanager
    def _transaction(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            yield db

    def reserve(self, amount: int) -> int:
        with self._transaction() as db:
            billed, reserved = self._usage(db)
            if self.cap <= 0 or amount <= 0 or billed + reserved + amount > self.cap:
                raise Problem(
                    409, "The approved Jev evaluation budget is unavailable or exhausted."
                )
            if reserved:
                raise Problem(409, "Reconcile the previous Jev request before sending another.")
            result = db.execute("INSERT INTO attempts(reserved) VALUES (?)", (amount,))
            assert result.lastrowid is not None
            return result.lastrowid

    def pin_model(self, slug: str) -> None:
        with self._transaction() as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS judge_model (id INTEGER PRIMARY KEY, slug TEXT NOT NULL)"
            )
            db.execute("INSERT OR IGNORE INTO judge_model VALUES (1, ?)", (slug,))
            saved = db.execute("SELECT slug FROM judge_model WHERE id = 1").fetchone()[0]
            if saved != slug:
                raise Problem(
                    409, "The resolved Jev model differs from this evaluation's saved model."
                )

    @staticmethod
    def _usage(db: sqlite3.Connection) -> tuple[int, int]:
        return tuple(
            db.execute(
                "SELECT COALESCE(SUM(billed), 0), COALESCE(SUM(CASE WHEN billed IS NULL THEN reserved ELSE 0 END), 0) FROM attempts"
            ).fetchone()
        )

    def settle(self, attempt_id: int, billed: int) -> None:
        with self._transaction() as db:
            row = db.execute(
                "SELECT reserved FROM attempts WHERE id = ? AND billed IS NULL", (attempt_id,)
            ).fetchone()
            if row is None:
                raise Problem(409, "The Jev request reservation is no longer pending.")
            db.execute("UPDATE attempts SET billed = ? WHERE id = ?", (billed, attempt_id))
        if billed > row[0]:
            raise Problem(
                409, "Reported Jev charges exceeded the reservation. Review OpenRouter activity."
            )

    def totals(self) -> dict[str, str]:
        with self._transaction() as db:
            billed, reserved = self._usage(db)
        return {
            label: str(Decimal(value) / UNITS)
            for label, value in {
                "approved": self.cap,
                "billed": billed,
                "reserved": reserved,
                "remaining": self.cap - billed - reserved,
            }.items()
        }

    def measure(
        self, attempt: int, milliseconds: int, input_tokens: int | None, output_tokens: int | None
    ) -> None:
        with self._transaction() as db:
            db.execute(
                "INSERT INTO measurements VALUES (?, ?, ?, ?)",
                (attempt, milliseconds, input_tokens, output_tokens),
            )

    def measurements(self) -> list[tuple[int, int | None, int | None]]:
        with self._transaction() as db:
            return db.execute(
                "SELECT duration_ms, input_tokens, output_tokens FROM measurements"
            ).fetchall()
