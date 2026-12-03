"""Pure file checks on db/seed/demo_seed.sql (no database)."""

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
SQL = (ROOT / "db/seed/demo_seed.sql").read_text(encoding="utf-8")
FIXTURE = ROOT / "tests/domain/fixtures/recommendation_v1_2_answer_sheet.yaml"
TRIGGER = "nook_business_phone_snapshot"


def _shops():
    world = yaml.safe_load(FIXTURE.read_text(encoding="utf-8"))["worlds"]["SEED_demo"]
    return [world["searcher"], *world["candidates"]]


def test_every_seed_shop_appears_with_id_100_plus_k():
    for shop in _shops():
        pattern = rf"\({100 + shop['id']}, '[0-9a-f-]{{36}}'::uuid, 'DEMO-SEED-0{100 + shop['id']}', '{shop['name']}'"
        assert re.search(pattern, SQL), shop["name"]


def test_no_destructive_statements():
    assert not re.search(r"\b(TRUNCATE|DELETE)\b", SQL, re.IGNORECASE)


def test_only_phone_snapshot_trigger_is_toggled_once():
    assert len(re.findall(rf"DISABLE TRIGGER {TRIGGER};", SQL)) == 1
    assert len(re.findall(rf"ENABLE TRIGGER {TRIGGER};", SQL)) == 1
    assert len(re.findall(r"DISABLE TRIGGER", SQL, re.IGNORECASE)) == 1
    assert "session_replication_role" not in SQL


def test_owner_uuids_present():
    for uid in (
        "2160b5c2-15cc-4d40-9854-9822f1037d34",
        "a64b5e1e-71c4-4a55-8c2e-b93d978c043c",
        "c6695ecb-b9b5-42e8-b310-67cf24dec007",
    ):
        assert uid in SQL


def test_single_transaction():
    assert SQL.count("\nBEGIN;") == 1 and SQL.count("\nCOMMIT;") == 1
    assert "COALESCE(v.hashtags, '{}'::text[])" in SQL


def test_one_pending_received_request_106_to_101_without_project_or_match():
    # The demo presenter (101) accepts this in the app; the acceptance trigger creates the project.
    stmts = re.findall(r"^INSERT INTO [^;]*;", SQL, re.MULTILINE)
    pending = [s for s in stmts if re.search(r"SELECT 106, 101,", s)]
    assert len(pending) == 1
    assert pending[0].startswith("INSERT INTO public.collab_requests")
    assert "'profile'" in pending[0] and "'pending'" in pending[0]
    assert "'accepted'" not in pending[0]
    # No other statement (project, match, contents) refers to the 106 pair.
    others = [s for s in stmts if s != pending[0] and "business_profiles" not in s]
    assert not any(re.search(r"business_id = 106\b", s) for s in others)
    assert "collab_matches" not in SQL.split("-- Checks")[0]
