import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from context import SRC  # noqa: F401

from external_search import parse_queries, search_external_literature
from app import answer_question
from search import load_entries
from context import KNOWLEDGE_DB


class ExternalQueryTests(unittest.TestCase):
    def test_parser_falls_back_to_original_question(self):
        self.assertEqual(parse_queries("not json", "BFS"), ["BFS"])
        self.assertEqual(
            parse_queries('```json\n{"queries":["breadth first search"]}\n```', "BFS"),
            ["breadth first search"],
        )

    def test_parser_respects_non_research_intent(self):
        self.assertEqual(
            parse_queries('{"research":false,"queries":[]}', "BFS"), [])

    def test_numeric_input_does_not_trigger_literature_search(self):
        with patch("external_search.generate") as generate, \
                patch("external_search.fetch_records") as fetch:
            result = search_external_literature("12346", SimpleNamespace(provider="deepseek"))
        self.assertFalse(result["research"])
        self.assertEqual(result["sources"], [])
        generate.assert_not_called()
        fetch.assert_not_called()

    def test_model_can_reject_non_research_input(self):
        with patch("external_search.generate",
                   return_value=('{"research":false,"queries":[]}', "")), \
                patch("external_search.fetch_records") as fetch:
            result = search_external_literature(
                "今天过得怎么样", SimpleNamespace(provider="deepseek"))
        self.assertEqual(result["sources"], [])
        fetch.assert_not_called()

    def test_technical_question_overrides_false_intent(self):
        with patch("external_search.generate",
                   return_value=('{"research":false,"queries":[]}', "")), \
                patch("external_search.fetch_records", return_value=[]) as fetch:
            result = search_external_literature(
                "Prim 算法是什么", SimpleNamespace(provider="deepseek"))
        self.assertTrue(result["research"])
        self.assertEqual(result["queries"], ["Prim 算法是什么"])
        self.assertEqual(fetch.call_count, 3)


class ExternalSearchTests(unittest.TestCase):
    def test_road_evidence_search_replaces_off_topic_planner_and_filters_candidates(self):
        def fake_fetch(provider, query, limit):
            self.assertIn("urban road network", query)
            if provider != "Crossref":
                return []
            return [{"title": [title], "DOI": f"10.1000/{index}", "abstract": abstract}
                    for index, (title, abstract) in enumerate((
                        ("How to write a paper", "Manuscript presentation."),
                        ("Arctic routing with shortest paths", "Shipping in sea ice."),
                        ("Urban road network connectivity", "Graph theory measures network connectivity."),
                    ))]
        with patch("external_search.generate", return_value=('{"queries":["how to write a paper"]}', "")), \
                patch("external_search.fetch_records", side_effect=fake_fetch):
            result = search_external_literature("城市道路交通规划与图论有什么联系", SimpleNamespace(provider="deepseek"),
                                                force=True, supporting=True)
        self.assertEqual([source["title"] for source in result["sources"]], ["Urban road network connectivity"])

    def test_search_returns_deduplicated_public_sources(self):
        profile = SimpleNamespace(provider="deepseek")

        def fake_fetch(provider, query, limit):
            return [{
                "id": provider, "source": "MED", "title": "Breadth-first search",
                "authorString": "Ada Lovelace", "pubYear": "2020",
                "journalTitle": "Example", "abstractText": "Graph traversal",
                "doi": "10.1000/search",
            }]

        def fake_record(provider, raw):
            return {
                "id": "a" * 32, "title": "Breadth-first search",
                "authors": "Ada Lovelace", "year": "2020", "venue": "Example",
                "doi": "10.1000/search", "url": "https://doi.org/10.1000/search",
                "abstract": "Graph traversal", "provider": provider,
                "citation_count": 1, "topics": [],
            }

        with patch("external_search.generate",
                   return_value=('{"queries":["breadth first search"]}', "")), \
                patch("external_search.fetch_records", side_effect=fake_fetch), \
                patch("external_search.article_record", side_effect=fake_record):
            result = search_external_literature("BFS 是什么", profile)
        self.assertEqual(len(result["sources"]), 1)
        source = result["sources"][0]
        self.assertEqual(source["id"], "EXT-1")
        self.assertEqual(source["doi"], "10.1000/search")
        self.assertEqual(source["url"], "https://doi.org/10.1000/search")

    def test_no_profile_returns_nothing(self):
        self.assertEqual(search_external_literature("BFS", None)["sources"], [])

    def test_duplicate_doi_keeps_the_record_with_an_abstract(self):
        def fake_fetch(provider, _query, _limit):
            if provider == "OpenAlex":
                return [{
                    "id": "https://openalex.org/W1",
                    "title": "Graph traversal",
                    "doi": "https://doi.org/10.1000/Traversal",
                    "publication_year": 2022,
                }]
            if provider == "Crossref":
                return [{
                    "title": ["Graph traversal"],
                    "DOI": "10.1000/%74RAVERSAL",
                    "abstract": "An example abstract on graph traversal.",
                    "issued": {"date-parts": [[2022]]},
                }]
            return []

        with patch("external_search.fetch_records", side_effect=fake_fetch):
            result = search_external_literature("graph traversal", None, force=True)
        self.assertEqual(len(result["sources"]), 1)
        source = result["sources"][0]
        self.assertEqual(source["doi"], "10.1000/traversal")
        self.assertEqual(source["url"], "https://doi.org/10.1000/traversal")
        self.assertEqual(source["provider"], "Crossref")
        self.assertEqual(source["abstract"], "An example abstract on graph traversal.")

    def test_force_works_without_a_model_and_applies_year_filter(self):
        def fake_fetch(provider, _query, _limit, *, year_range):
            self.assertEqual(year_range, (2023, 2024))
            if provider != "Crossref":
                return []
            return [
                {"title": [f"Graph traversal {label}"], "DOI": f"10.1000/{label}",
                 "issued": {"date-parts": [[year]]}}
                for label, year in (("old", 2022), ("alpha", 2023), ("known", 2024),
                                    ("unknown", None), ("future", 2025))
            ]

        with patch("external_search.fetch_records", side_effect=fake_fetch), \
                patch("external_search.generate") as generate:
            result = search_external_literature(
                "graph traversal", None, year_range=(2023, 2024), prefer_recent=True, force=True)
        generate.assert_not_called()
        self.assertTrue(result["research"])
        self.assertEqual(result["year_range"], (2023, 2024))
        self.assertEqual([item["year"] for item in result["sources"]], ["2024", "2023"])
        self.assertEqual([item["id"] for item in result["sources"]], ["EXT-1", "EXT-2"])

    def test_force_falls_back_when_model_declines_search(self):
        with patch("external_search.generate",
                   return_value=('{"research":false,"queries":[]}', "")), \
                patch("external_search.fetch_records", return_value=[]) as fetch:
            result = search_external_literature(
                "graph traversal", SimpleNamespace(provider="deepseek"), force=True)
        self.assertEqual(result["queries"], ["graph traversal"])
        self.assertEqual(fetch.call_count, 3)


class ExternalAnswerTests(unittest.TestCase):
    def test_answer_uses_external_sources_when_local_has_no_hit(self):
        entries = load_entries(KNOWLEDGE_DB)
        source = {
            "id": "EXT-1", "title": "Breadth-first search", "authors": "Ada",
            "year": "2020", "venue": "Example", "doi": "10.1000/search",
            "url": "https://doi.org/10.1000/search", "provider": "OpenAlex",
            "abstract": "Graph traversal",
        }
        profile = SimpleNamespace(provider="deepseek")

        def external(_question):
            return {"queries": ["breadth first search"], "sources": [source], "errors": []}

        with patch("app.generate", return_value=("BFS 是逐层遍历图的方法 [EXT-1]", "")):
            result = answer_question(
                {"case": "MED", "mode": "auto", "question": "BFS 是什么"},
                entries, profile, external_fetcher=external)
        self.assertEqual(result["kind"], "external")
        self.assertEqual(result["source"], "deepseek")
        self.assertEqual(result["external_sources"][0]["id"], "EXT-1")
        self.assertIn("[EXT-1]", result["answer"])

    def test_numeric_input_returns_a_research_clarification(self):
        entries = load_entries(KNOWLEDGE_DB)
        profile = SimpleNamespace(provider="deepseek")

        def external(_question):
            return {"research": False, "queries": [], "sources": [], "errors": []}

        result = answer_question(
            {"case": "MED", "mode": "auto", "question": "12346"},
            entries, profile, external_fetcher=external)
        self.assertEqual(result["kind"], "general")
        self.assertEqual(result["source"], "local")
        self.assertIn("不是一个研究问题", result["answer"])
        self.assertEqual(result["external_sources"], [])


if __name__ == "__main__":
    unittest.main()
