from pathlib import Path

import yaml

from app.domain.recommendation_v12 import recommend
from app.infra.memory.candidate_reader import InMemoryCandidateReader
from app.infra.memory.demo_world import DemoWorld

SHEET = Path(__file__).parents[1] / "domain/fixtures/recommendation_v1_2_answer_sheet.yaml"


def test_memory_reader_reproduces_seed_demo_answer_sheet():
    seed = yaml.safe_load(SHEET.read_text(encoding="utf-8"))["worlds"]["SEED_demo"]
    reader = InMemoryCandidateReader(DemoWorld())
    searcher = reader.load_profile(seed["searcher"]["id"])
    cands, history = reader.load_candidates(searcher.id)
    result = recommend(searcher, cands, history)

    expected = {c["id"]: c["expected"] for c in seed["candidates"]}
    assert [i.business_id for i in result.items] == seed["expected_top3"]
    for item in result.items:
        assert item.internal.score4 == expected[item.business_id]["score4"]
        assert list(item.reason_codes) == expected[item.business_id]["reason_codes"]
