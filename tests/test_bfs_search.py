import unittest
from types import SimpleNamespace
from unittest.mock import patch

from context import SRC
from external_search import search_external_literature


def record(title, doi, *, abstract="", year=2024):
    return {"title": [title], "DOI": f"10.1000/{doi}", "abstract": abstract,
            "issued": {"date-parts": [[year]]}}


class GraphSearchIntentTests(unittest.TestCase):
    def search(self, question, records, *, plan=None, **kwargs):
        def fetch(provider, _query, limit, **_options):
            return records[:limit] if provider == "Crossref" else []

        profile = SimpleNamespace(provider="deepseek") if plan else None
        with patch("external_search.generate", return_value=(plan, "")) as generate, \
                patch("external_search.fetch_records", side_effect=fetch) as fetch_records:
            result = search_external_literature(question, profile, force=True, **kwargs)
        if not profile:
            generate.assert_not_called()
        self.assertTrue(result["research"])
        self.assertEqual(set(result["queries"]), {call.args[1] for call in fetch_records.call_args_list})
        return result

    def test_breadth_search_forces_right_meaning_even_for_wrong_planner_output(self):
        records = [
            record("Best-First Search for Graph Traversal", "best",
                   abstract="Our baseline is breadth-first search.", year=2026),
            record("Graph Search Methods", "generic", abstract="Tree algorithms."),
            record("Parallel Breadth‑First Search", "breadth"),
        ]
        result = self.search("联网搜索 BFS 在图算法中的论文", records,
                             plan='{"research":true,"queries":["best first search graphs"]}',
                             prefer_recent=True)
        self.assertIn("breadth-first search", result["queries"])
        self.assertTrue(all("best-first" not in query for query in result["queries"]))
        self.assertEqual([entry["doi"] for entry in result["sources"]], ["10.1000/breadth"])

    def test_chinese_variants_and_fullwidth_acronym_converge_on_breadth_first_search(self):
        records = [record("A Graph Traversal Study", "traversal",
                          abstract="A comparative study evaluating BFS and DFS.")]
        for question in ("宽度优先遍历的论文", "广度优先搜索相关文献", "ＢＦＳ"):
            with self.subTest(question=question):
                result = self.search(question, records)
                self.assertIn("breadth-first search", result["queries"])
                self.assertEqual(result["sources"][0]["doi"], "10.1000/traversal")

    def test_explicit_best_first_expansion_does_not_switch_to_breadth(self):
        records = [record("Greedy Best-First Search", "best"), record("Breadth-First Search", "breadth")]
        result = self.search("查 Best-First Search（BFS） 的论文", records,
                             plan='{"queries":["breadth-first search algorithms"]}')
        self.assertIn("best-first search", result["queries"])
        self.assertTrue(all("breadth-first" not in query for query in result["queries"]))
        self.assertEqual([entry["doi"] for entry in result["sources"]], ["10.1000/best"])

    def test_comparing_both_algorithms_keeps_candidates_for_both(self):
        records = [
            record("Breadth-First Search Parallel Graph Traversal", f"breadth-{index}", year=2026)
            for index in range(7)
        ] + [record("Greedy Best-First Search", "best", year=2024)]
        result = self.search("对比 BFS 和最佳优先搜索", records, prefer_recent=True)
        self.assertEqual(result["queries"], ["breadth-first search", "best-first search"])
        self.assertEqual(result["sources"][0]["doi"], "10.1000/breadth-0")
        self.assertIn("10.1000/best", [entry["doi"] for entry in result["sources"]])

    def test_other_explicit_expansion_is_not_rewritten(self):
        result = self.search("Banking Financial Services (BFS) report", [
            record("Banking Financial Services (BFS) report", "finance"),
        ])
        self.assertEqual(result["queries"], ["Banking Financial Services (BFS) report"])
        self.assertEqual(result["sources"][0]["doi"], "10.1000/finance")

    def test_dijkstra_transport_requires_both_the_algorithm_and_the_domain(self):
        result = self.search("找三篇实际用 Dijkstra 算法做交通路线规划的论文。逐篇说明节点和边。", [
            record("Dynamic Programming for Urban Traffic", "other-method"),
            record("Dijkstra's Algorithm for Robot Motion in a Maze", "other-domain"),
            record("Road Network Routing with Dijkstra's Algorithm", "road"),
        ])
        self.assertTrue(all("dijkstra" in query and "road" in query for query in result["queries"]))
        self.assertEqual([entry["doi"] for entry in result["sources"]], ["10.1000/road"])


if __name__ == "__main__":
    unittest.main()
