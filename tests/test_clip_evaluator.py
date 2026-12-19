import pytest

from clip_evaluator import format_for, ranking_block, selection_block, theme_of
from clip_evaluator import search
from clip_evaluator.repertoire import load


@pytest.fixture(autouse=True)
def temp_cache(tmp_path, monkeypatch):
    monkeypatch.setenv("CLIP_EVALUATOR_CACHE", str(tmp_path / "cache"))
    monkeypatch.setenv("CLIP_EVALUATOR_SEARCH", "on")
    monkeypatch.setenv("CLIP_EVALUATOR_NICHE", "filosofia")


def fake_search(query):
    recent = query.startswith("http")
    return [
        {"id": "a", "title": "O que é a vida?", "channel": "X", "views": 900 if recent else 9000, "seconds": 70},
        {"id": "e", "title": "Strong recent one", "channel": "Z", "views": 4000 if recent else 10, "seconds": 90},
        {"id": "b", "title": "Full lecture", "channel": "X", "views": 99999, "seconds": 3000},
        {"id": "c", "title": "No views", "channel": "X", "views": None, "seconds": 50},
        {"id": "d", "title": "Coragem e medo", "channel": "Y", "views": 500, "seconds": 120},
    ]


def test_repertoire_has_examples():
    data = load()
    assert data["shorts"], "the repertoire needs Shorts examples"
    for item in data["shorts"]:
        assert item["title"] and item["why"]


def test_selection_block_has_rules_and_examples():
    block = selection_block("short")
    assert "first 1.5-3 seconds" in block
    assert "REAL EXAMPLES" in block
    assert "Mexa-se" in block


def test_long_format_uses_long_rules():
    assert "first 30 seconds" in selection_block("long")


def test_theme_examples_filters_and_sorts():
    found = search.theme_examples("medo", "short", search=fake_search)
    assert [i["title"] for i in found["all_time"]] == ["O que é a vida?", "Coragem e medo", "Strong recent one"]
    # recent videos under 1,000 views do not count as working
    assert [i["title"] for i in found["recent"]] == ["Strong recent one"]


def test_theme_examples_uses_the_cache():
    calls = []

    def counting(query):
        calls.append(query)
        return fake_search(query)

    search.theme_examples("coragem", "short", search=counting)
    search.theme_examples("coragem", "short", search=counting)
    assert len(calls) == 2  # one all-time and one recent search, only the first time


def test_search_failure_does_not_break():
    def broken(query):
        raise RuntimeError("no internet")

    assert search.theme_examples("vida", "short", search=broken) == {"theme": "vida", "all_time": [], "recent": []}


def test_search_can_be_turned_off(monkeypatch):
    monkeypatch.setenv("CLIP_EVALUATOR_SEARCH", "off")
    assert search.theme_examples("vida", "short", search=fake_search)["all_time"] == []


def test_ranking_block_includes_the_theme(monkeypatch):
    monkeypatch.setattr(search, "_youtube_search", fake_search)
    block = ranking_block("short", "medo e coragem")
    assert 'GENERAL THEME: "medo e coragem"' in block
    assert "Most viewed of all time" in block and "Working right now" in block


def test_search_query_uses_the_niche():
    queries = []
    search.theme_examples("medo", "short", search=lambda q: queries.append(q) or [])
    assert queries[0] == "ytsearch40:medo filosofia shorts"
    assert "sp=CAI" in queries[1] and "medo+filosofia+shorts" in queries[1]


def test_recent_video_with_views_counts():
    found = search.theme_examples("vida", "short", search=lambda q: [{"title": "New", "views": 5000, "seconds": 60}])
    assert found["recent"][0]["title"] == "New"


def test_theme_of_uses_topics_or_title():
    assert theme_of(["medo", "coragem", "trabalho"]) == "medo coragem"
    assert theme_of([], title="PONDÉ - Flow #269") == "PONDÉ - Flow #269"


def test_format_for():
    assert format_for("tiktok") == "tiktok"
    assert format_for("long") == "short"
