"""Pure file checks for db/seed/demo_reset.sql (M7-02); no DB access."""
import re
from pathlib import Path

SEED_DIR = Path(__file__).resolve().parent.parent / "db" / "seed"
START = "-- >>> SEED BODY START"
END = "-- <<< SEED BODY END"
SEED = (SEED_DIR / "demo_seed.sql").read_text(encoding="utf-8")
RESET = (SEED_DIR / "demo_reset.sql").read_text(encoding="utf-8")


def _block(text: str) -> str:
    return text[text.index(START) : text.index(END) + len(END)]


def test_seed_body_identical():
    assert _block(RESET) == _block(SEED)


def test_single_transaction_and_deletes_first():
    assert len(re.findall(r"^BEGIN;$", RESET, re.MULTILINE)) == 1
    assert len(re.findall(r"^COMMIT;$", RESET, re.MULTILINE)) == 1
    deletes = [m.start() for m in re.finditer(r"DELETE FROM", RESET)]
    assert len(deletes) == 2
    assert all(d < RESET.index(START) for d in deletes)


def test_every_delete_scoped_to_seed_shops():
    stmts = re.findall(r"DELETE FROM[^;]*;", RESET)
    assert stmts
    for stmt in stmts:
        assert "WHERE" in stmt and "BETWEEN 101 AND 110" in stmt, stmt


def test_forbidden_statements_absent():
    low = RESET.lower()
    for bad in ("truncate", "delete from public.business_profiles",
                "delete from public.external_events", "setval", "session_replication_role"):
        assert bad not in low, bad
