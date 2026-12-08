from contextlib import closing
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from context import SRC  # noqa: F401  (adds src/ to sys.path)

from literature import (
    CASES, CASE_TOPICS, DATASET_QUERIES, LiteratureStore, STOPWORDS, article_record, arxiv_records, dataset_record,
    fetch_records, inverted_abstract,
)
from research_topics import BUILT_IN_TOPICS
from workspace_store import WorkspaceError, WorkspaceStore


class LiteratureRequestTests(unittest.TestCase):
    def test_explicit_years_are_sent_to_supported_providers(self):
        fixtures = [
            ("OpenAlex", b'{"results":[]}', "type:article,from_publication_date:2023-01-01,to_publication_date:2024-12-31"),
            ("Crossref", b'{"message":{"items":[]}}', "type:journal-article,from-pub-date:2023-01-01,until-pub-date:2024-12-31"),
        ]
        for provider, payload, expected in fixtures:
            with self.subTest(provider=provider), patch("literature.download", return_value=payload) as download:
                self.assertEqual(fetch_records(provider, "sampling", 12, year_range=(2023, 2024)), [])
                query = parse_qs(urlsplit(download.call_args.args[0]).query)
                self.assertEqual(query["filter"], [expected])

ARXIV_XML = b"""<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <entry>
    <id>http://arxiv.org/abs/2401.01234v2</id>
    <published>2024-01-02T00:00:00Z</published>
    <title>Liver Segmentation Revisited</title>
    <summary>A study of abdominal organ segmentation.</summary>
    <author><name>Ada Lovelace</name></author>
    <link rel="alternate" href="https://arxiv.org/abs/2401.01234v2"/>
    <category term="cs.CV"/>
  </entry>
</feed>"""

OPENALEX_RAW = {
    "id": "https://openalex.org/W1234567890",
    "title": "Liver segmentation with deep learning",
    "publication_year": 2023,
    "authorships": [{"author": {"display_name": "Ada Lovelace"}}],
    "primary_location": {
        "source": {"display_name": "Medical Image Analysis"},
        "landing_page_url": "https://example.org/article",
    },
    "abstract_inverted_index": {
        "Deep": [0], "learning": [1], "improves": [2], "segmentation": [3],
    },
    "doi": "https://doi.org/10.1000/xyz123",
    "cited_by_count": "42",
    "open_access": {"is_oa": True},
    "topics": [{"display_name": "Medical imaging"}],
}

EUROPE_PMC_RAW = {
    "id": "12345", "source": "MED", "title": "Liver segmentation review",
    "authorString": "Ada Lovelace", "pubYear": "2024",
    "journalTitle": "Medical Image Analysis", "abstractText": "U-Net on CT",
    "doi": "10.1000/liver-review", "isOpenAccess": "Y", "citedByCount": 7,
}


def article_data(article_id, title, abstract, provider, kind="article"):
    return {
        "id": article_id, "title": title, "authors": "", "year": "2024",
        "journal": "", "doi": "", "provider": provider, "url": "https://example.org",
        "abstract": abstract, "pmcid": "", "can_fetch": False, "kind": kind,
    }


class LiteratureMigrationTests(unittest.TestCase):
    def test_kind_column_is_added_and_backfilled(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "workspace.sqlite3"
            with closing(sqlite3.connect(path)) as db, db:
                db.executescript("""
                    CREATE TABLE literature_articles (
                        id TEXT PRIMARY KEY, data TEXT NOT NULL, fulltext TEXT,
                        collected_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
                    CREATE TABLE literature_records (
                        article_id TEXT NOT NULL, provider TEXT NOT NULL, data TEXT NOT NULL,
                        PRIMARY KEY (article_id, provider));
                    CREATE TABLE literature_cases (
                        article_id TEXT NOT NULL, case_code TEXT NOT NULL,
                        PRIMARY KEY (case_code, article_id));
                """)
                paper = article_data("a1", "Liver segmentation", "deep learning", "Europe PMC")
                dataset = article_data("a2", "Liver data", "open dataset", "Zenodo")
                db.execute("INSERT INTO literature_articles (id, data) VALUES (?, ?)",
                           ("a1", json.dumps(paper)))
                db.execute("INSERT INTO literature_articles (id, data) VALUES (?, ?)",
                           ("a2", json.dumps(dataset)))
                db.execute("INSERT INTO literature_records VALUES ('a1', 'Europe PMC', '{}')")
                db.execute("INSERT INTO literature_records VALUES ('a2', 'Zenodo', '{}')")
                db.execute("INSERT INTO literature_cases VALUES ('a1', 'MED')")
                db.execute("INSERT INTO literature_cases VALUES ('a2', 'MED')")

            store = WorkspaceStore(path)
            library = LiteratureStore(store)
            with store.connect() as db:
                kinds = {row["article_id"]: row["kind"] for row in
                         db.execute("SELECT article_id, kind FROM literature_cases")}
            self.assertEqual(kinds, {"a1": "article", "a2": "dataset"})
            self.assertEqual([item["id"] for item in library.list("MED", "article")["articles"]], ["a1"])
            self.assertEqual([item["id"] for item in library.list("MED", "dataset")["articles"]], ["a2"])


class LiteratureTopicTests(unittest.TestCase):
    def test_every_builtin_topic_has_literature_defaults(self):
        for settings in (CASES, CASE_TOPICS, DATASET_QUERIES):
            self.assertEqual(set(settings), set(BUILT_IN_TOPICS))

    def test_new_builtin_topics_collect_papers_datasets_and_share_a_paper(self):
        topics = {"CV": ("image segmentation object detection", "image segmentation"),
                  "STAT": ("causal inference statistical methods", "time series"),
                  "DS": ("anomaly detection machine learning", "anomaly detection")}
        paper = {"DOI": "10.1000/topic-study", "title": ["A study of data methods"]}
        dataset = {"id": 912, "metadata": {
            "title": "Public dataset", "description": "Measurements", "publication_date": "2025-01-01",
            "access_right": "open", "resource_type": {"type": "dataset"}, "doi": "10.5281/zenodo.912",
        }}
        with tempfile.TemporaryDirectory() as temp:
            library = LiteratureStore(WorkspaceStore(Path(temp) / "workspace.sqlite3"))
            for code, (article_query, dataset_query) in topics.items():
                with self.subTest(code=code):
                    with patch("literature.fetch_records", side_effect=[[paper], [dataset]]) as fetch:
                        self.assertEqual(library.collect({"case": code})["added"], 1)
                        self.assertEqual(library.collect({"case": code, "kind": "dataset"})["added"], 1)
                    self.assertEqual([call.args for call in fetch.call_args_list],
                                     [("Crossref", article_query, 6), ("Zenodo", dataset_query, 6)])
                    article, = library.list(code)["articles"]
                    public_data, = library.list(code, "dataset")["articles"]
                    self.assertEqual(article["doi"], paper["DOI"])
                    self.assertEqual(public_data["doi"], dataset["metadata"]["doi"])
                    self.assertEqual(library.export(code)["case"], code)
            article_id = library.list("CV")["articles"][0]["id"]
            self.assertEqual(library.list("MED")["total"], 0)
            self.assertTrue(library.save_to_topic(article_id, "MED")["added"])
            self.assertEqual(library.list("MED")["articles"][0]["id"], article_id)
            self.assertTrue(all(library.has_record(code, article_id, "article") for code in topics))
            citation = {"title": paper["title"][0], "doi": paper["DOI"]}
            self.assertEqual(library.save_citation({"case": "CV", "citation": citation}),
                             {"article_id": article_id, "added": False})

    def test_citation_lookup_matches_crawled_doi_and_keeps_new_topic_link_visible(self):
        with tempfile.TemporaryDirectory() as temp:
            library = LiteratureStore(WorkspaceStore(Path(temp) / "workspace.sqlite3"))
            doi = "10.1109/tpami.2016.2577031"
            citation = {"title": "Faster R-CNN", "url": "https://doi.org/" + doi}
            with patch("literature.fetch_records", return_value=[{"DOI": doi, "title": ["Faster R-CNN"]}]):
                library.collect({"case": "FIN"})
            old, = library.list("FIN")["articles"]
            for index in range(35):
                library.save_citation({"case": "MED", "citation": {"title": f"Paper {index}", "doi": f"10.1000/paper{index}"}})
            matches = library.citation_status({"citations": [
                {**citation, "case": "MED"}, {"url": "https://example.org/unknown"}, {"url": "invalid"},
            ]})["matches"]
            self.assertEqual(matches, [{"article_id": old["id"], "case_code": "FIN"}, None, None])
            saved = library.save_citation({"case": "MED", "citation": citation})
            self.assertEqual(saved, {"article_id": old["id"], "added": True})
            self.assertEqual(library.list("MED", limit=30)["articles"][0]["id"], old["id"])
            self.assertEqual(library.citation_status({"citations": [{**citation, "case": "MED"}]})["matches"][0]["case_code"], "MED")
            newest = library.list("MED", limit=1)["articles"][0]["id"]
            focus = library.list("MED", offset=35, limit=1)["articles"][0]["id"]
            self.assertEqual(library.list("MED", limit=1, focus=focus)["articles"][0]["id"], focus)
            self.assertEqual(library.list("MED", offset=1, limit=1, focus=focus)["articles"][0]["id"], newest)

    def test_chat_citations_archive_to_multiple_topics_without_replacing_metadata(self):
        with tempfile.TemporaryDirectory() as temp:
            library = LiteratureStore(WorkspaceStore(Path(temp) / "workspace.sqlite3"))
            topic = library.save_topic({"label": "分割实验"})["code"]
            citation = {"title": "U-Net", "url": "https://doi.org/10.48550/arxiv.1505.04597",
                        "year": "2015", "authors": "Ronneberger et al.", "abstract": "Method abstract"}
            first = library.save_citation({"case": "MED", "citation": citation})
            self.assertTrue(first["added"])
            retry = {"title": "U-Net shortened", "url": "https://arxiv.org/abs/1505.04597v1"}
            self.assertEqual(library.save_citation({"case": "MED", "citation": retry}),
                             {"article_id": first["article_id"], "added": False})
            self.assertEqual(library.save_citation({"case": topic, "citation": retry}), first)
            stored, = library.list(topic)["articles"]
            self.assertEqual(stored["abstract"], "Method abstract")
            self.assertEqual(stored["doi"], "10.48550/arxiv.1505.04597")
            self.assertEqual(library.export(topic)["records"][0]["article"]["title"], "U-Net")
            with self.assertRaises(WorkspaceError):
                library.save_citation({"case": topic, "citation": {"title": "Invalid", "url": "javascript:alert(1)"}})

    def test_collection_assignment_and_rename_keep_the_same_topic(self):
        route_paper = {"DOI": "10.1000/transit", "title": ["Metro passenger flow forecasting"]}
        route_data = {"id": 404, "metadata": {
            "title": "Metro ridership records", "description": "Hourly counts", "publication_date": "2025-01-01",
            "access_right": "open", "resource_type": {"type": "dataset"}, "doi": "10.5281/zenodo.404",
        }}
        with tempfile.TemporaryDirectory() as temp:
            store = WorkspaceStore(Path(temp) / "workspace.sqlite3")
            library = LiteratureStore(store)
            name = "城市交通"
            topic = library.save_topic({"label": name, "query": "metro ridership"})
            code = topic["code"]
            second = library.save_topic({"label": "校园交通"})["code"]
            with patch("literature.fetch_records", side_effect=[[EUROPE_PMC_RAW], [route_paper], [route_data]]) as fetch:
                library.collect({"case": "MED"})
                library.collect({"case": code})
                library.collect({"case": code, "kind": "dataset"})
            self.assertEqual(fetch.call_args_list[1].args, ("Crossref", "metro ridership", 6))
            self.assertEqual(fetch.call_args_list[2].args, ("Zenodo", "metro ridership", 6))
            paper, = library.list(code)["articles"]
            dataset, = library.list(code, "dataset")["articles"]
            old, = library.list("MED")["articles"]
            self.assertTrue(library.save_to_topic(old["id"], code)["added"])
            self.assertFalse(library.save_to_topic(old["id"], code)["added"])
            self.assertTrue(library.save_to_topic(old["id"], "EPI")["added"])
            self.assertFalse(library.save_to_topic(old["id"], "EPI")["added"])
            self.assertTrue(library.save_to_topic(dataset["id"], second)["added"])
            self.assertTrue(library.save_to_topic(dataset["id"], "FIN")["added"])
            self.assertFalse(library.has_record(code, dataset["id"], "article"))

            renamed = library.save_topic({"code": code, "label": "城市轨道交通", "query": "metro passenger flow"})
            self.assertEqual(renamed["code"], code)
            reopened = LiteratureStore(WorkspaceStore(store.path))
            self.assertEqual(reopened.topics()[0], renamed)
            self.assertEqual(reopened.list(code)["default_query"], "metro passenger flow")
            self.assertEqual(reopened.list("MED")["total"], 1)
            self.assertEqual(reopened.export(code)["case"], code)
            self.assertTrue(reopened.has_record(code, paper["id"], "article"))
            self.assertTrue(reopened.has_record(second, dataset["id"], "dataset"))
            self.assertTrue(reopened.has_record("EPI", old["id"], "article"))
            self.assertTrue(reopened.has_record("FIN", dataset["id"], "dataset"))
            with self.assertRaisesRegex(WorkspaceError, "同名"):
                reopened.save_topic({"label": "城市轨道交通"})


class RelatedTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = WorkspaceStore(Path(self.temp.name) / "workspace.sqlite3")
        self.library = LiteratureStore(self.store)
        with self.store.connect(write=True) as db:
            for article_id, title, abstract in [
                ("a1", "Deep learning for liver segmentation", "U-Net on CT scans"),
                ("a2", "Influenza forecasting", "time series models"),
            ]:
                data = article_data(article_id, title, abstract, "Europe PMC")
                db.execute("INSERT INTO literature_articles (id, data) VALUES (?, ?)",
                           (article_id, json.dumps(data)))
                db.execute("INSERT INTO literature_cases (case_code, article_id, kind) VALUES ('MED', ?, 'article')",
                           (article_id,))

    def tearDown(self):
        self.temp.cleanup()

    def test_chinese_aliases_find_english_records(self):
        related = self.library.related("MED", "肝脏分割")
        self.assertEqual(related[0]["id"], "a1")

    def test_stemming_matches_plural(self):
        self.assertEqual(LiteratureStore._match_count({self.library._stem("network")}, "neural networks"), 1)
        self.assertEqual(LiteratureStore._match_count({"liver"}, "livers"), 1)

    def test_stopwords_are_ignored(self):
        self.assertIn("model", STOPWORDS)
        self.assertEqual(LiteratureStore._match_count({"model"}, "model model"), 0)

    def test_related_matches_method_variants_and_short_research_terms(self):
        nested = article_data("p1", "U-Net++ for segmentation", "Nested architecture", "Europe PMC")
        with self.store.connect(write=True) as db:
            db.execute("INSERT INTO literature_articles (id, data) VALUES (?, ?)", ("p1", json.dumps(nested)))
            db.execute("INSERT INTO literature_cases (case_code, article_id, kind) VALUES ('MED', 'p1', 'article')")
        for query, expected in (("UNet++", "p1"), ("U‐Net", "a1"), ("CT", "a1")):
            with self.subTest(query=query):
                self.assertEqual([item["id"] for item in self.library.related("MED", query)], [expected])

    def test_related_resolves_explicit_paper_identifiers_without_topic_substitutes(self):
        doi_paper = {**article_data("p1", "A benchmark paper", "", "Crossref"),
                     "doi": "10.1000/liver-segmentation"}
        arxiv_paper = {**article_data("p2", "An open preprint", "", "arXiv"),
                       "url": "https://arxiv.org/abs/2401.01234v2"}
        with self.store.connect(write=True) as db:
            for record in (doi_paper, arxiv_paper):
                db.execute("INSERT INTO literature_articles (id, data) VALUES (?, ?)",
                           (record["id"], json.dumps(record)))
                db.execute("INSERT INTO literature_cases (case_code, article_id, kind) VALUES ('MED', ?, 'article')",
                           (record["id"],))
        for query, expected in (
            ("请核对 https://doi.org/10.1000%2FLIVER-SEGMENTATION，关于肝脏分割", ["p1"]),
            ("https://arxiv.org/pdf/2401.01234v3", ["p2"]),
            ("10.1000/missing，关于肝脏分割", []),
        ):
            with self.subTest(query=query):
                self.assertEqual([item["id"] for item in self.library.related("MED", query)], expected)

    def test_related_results_are_capped_at_ten(self):
        with self.store.connect(write=True) as db:
            for index in range(12):
                data = article_data(
                    f"x{index}", f"Liver segmentation study {index}", "U-Net on CT scans",
                    "Europe PMC")
                db.execute("INSERT INTO literature_articles (id, data) VALUES (?, ?)",
                           (data["id"], json.dumps(data)))
                db.execute(
                    "INSERT INTO literature_cases (case_code, article_id, kind) VALUES ('MED', ?, 'article')",
                    (data["id"],))
        related = self.library.related("MED", "liver segmentation")
        self.assertEqual(len(related), 10)
        self.assertIn("citation_count", related[0])
        self.assertIn("open_access", related[0])


class LiteratureEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        store = WorkspaceStore(Path(self.temp.name) / "workspace.sqlite3")
        self.library = LiteratureStore(store)
        papers = [
            dict(article_data("p1", "Deep learning for liver segmentation on CT",
                              "The paper evaluates CT segmentation in two cohorts. " * 35, "Europe PMC"),
                 doi="10.1000/liver-ct", authors="Ada Lovelace", journal="Medical Image Analysis", url=""),
            article_data("p2", "Deep learning for kidney segmentation", "Validation of segmentation.", "OpenAlex"),
            article_data("p3", "Graph neural networks for credit risk", "A benchmark for credit risk.", "Crossref"),
            article_data("p4", "CT liver segmentation protocol", "   ", "Crossref"),
            article_data("p5", "Deep learning liver segmentation dataset", "Dataset documentation.", "Zenodo"),
            article_data("p6", "U-Net++ on CT", "The study extends the earlier architecture.", "OpenAlex"),
            article_data("p7", "Renal tumor detection", "CT detection of tumors.", "OpenAlex"),
        ]
        with store.connect(write=True) as db:
            db.executemany("INSERT INTO literature_articles (id, data) VALUES (?, ?)",
                           [(item["id"], json.dumps(item)) for item in papers])
            db.executemany("INSERT INTO literature_cases (case_code, article_id, kind) VALUES (?, ?, ?)", [
                ("MED", "p1", "article"), ("MED", "p2", "article"), ("FIN", "p3", "article"),
                ("MED", "p4", "article"), ("MED", "p5", "dataset"), ("EPI", "p1", "article"),
                ("MED", "p6", "article"), ("MED", "p7", "article"),
            ])

    def test_exact_title_and_doi_keep_source_metadata(self):
        for question in ("请核对 Deep learning for liver segmentation on CT 的研究",
                         "https://doi.org/10.1000%2FLIVER-CT"):
            with self.subTest(question=question):
                first = self.library.evidence("MED", question)[0]
                self.assertEqual(first["id"], "LIB-1")
                self.assertEqual(first["article_id"], "p1")
                self.assertEqual(first["authors"], "Ada Lovelace")
                self.assertEqual(first["year"], "2024")
                self.assertEqual(first["venue"], "Medical Image Analysis")
                self.assertEqual(first["provider"], "Europe PMC")
                self.assertEqual(first["doi"], "10.1000/liver-ct")
                self.assertEqual(first["url"], "https://doi.org/10.1000/liver-ct")
                self.assertEqual(len(first["abstract"]), 1200)

    def test_keywords_require_multiple_matches_or_a_distinct_method(self):
        self.assertEqual([item["article_id"] for item in self.library.evidence("MED", "肝脏分割")], ["p1"])
        self.assertEqual(self.library.evidence("MED", "图像分割"), [])
        self.assertEqual(self.library.evidence("MED", "lunarscape topography"), [])
        self.assertEqual(self.library.evidence("MED", "10.1000/missing 肝脏分割"), [])
        self.assertEqual([item["article_id"] for item in self.library.evidence("MED", "find original U-Net++ paper")], ["p6"])

    def test_named_organ_limits_topic_matches(self):
        self.assertEqual(self.library.evidence("MED", "脾脏 CT 分割"), [])
        self.assertEqual([item["article_id"] for item in self.library.evidence("MED", "肾肿瘤检测")], ["p7"])

    def test_scope_abstract_and_kind_are_respected(self):
        self.assertEqual(self.library.evidence("MED", "credit risk"), [])
        self.assertEqual(self.library.evidence("UNKNOWN", "credit risk"), [])
        self.assertEqual([item["article_id"] for item in self.library.evidence(None, "credit risk")], ["p3"])
        self.assertEqual([item["article_id"] for item in self.library.evidence(None, "CT liver segmentation")], ["p1"])
        self.assertEqual(self.library.evidence(None, "liver segmentation", limit=0), [])


class ProviderRecordTests(unittest.TestCase):
    def test_openalex_rebuilds_abstract_and_metrics(self):
        record = article_record("OpenAlex", OPENALEX_RAW)
        self.assertIsNotNone(record)
        self.assertEqual(record["title"], "Liver segmentation with deep learning")
        self.assertEqual(record["abstract"], "Deep learning improves segmentation")
        self.assertEqual(record["year"], "2023")
        self.assertEqual(record["authors"], "Ada Lovelace")
        self.assertEqual(record["venue"], "Medical Image Analysis")
        self.assertEqual(record["doi"], "10.1000/xyz123")
        self.assertEqual(record["url"], "https://example.org/article")
        self.assertEqual(record["citation_count"], 42)
        self.assertTrue(record["open_access"])
        self.assertEqual(record["topics"], ["Medical imaging"])
        self.assertRegex(record["id"], r"^[0-9a-f]{32}$")

    def test_arxiv_atom_is_parsed_into_article(self):
        records = arxiv_records(ARXIV_XML)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["authors"], ["Ada Lovelace"])
        self.assertEqual(records[0]["categories"], ["cs.CV"])
        record = article_record("arXiv", records[0])
        self.assertIsNotNone(record)
        self.assertEqual(record["title"], "Liver Segmentation Revisited")
        self.assertEqual(record["year"], "2024")
        self.assertEqual(record["journal"], "arXiv")
        self.assertEqual(record["url"], "https://arxiv.org/abs/2401.01234v2")
        self.assertTrue(record["open_access"])
        self.assertEqual(record["topics"], ["cs.CV"])
        self.assertEqual(record["doi"], "")
        self.assertRegex(record["id"], r"^[0-9a-f]{32}$")

    def test_inverted_abstract_follows_word_positions(self):
        self.assertEqual(
            inverted_abstract({"world": [1], "Hello": [0], "again": [2]}),
            "Hello world again",
        )
        self.assertEqual(inverted_abstract(None), "")


class ExpandTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = WorkspaceStore(Path(self.temp.name) / "workspace.sqlite3")
        self.library = LiteratureStore(self.store)

    def tearDown(self):
        self.temp.cleanup()

    def test_expand_deduplicates_across_queries_and_providers(self):
        arxiv_raw = arxiv_records(ARXIV_XML)[0]

        def fake_fetch(provider, query, limit):
            if provider == "Europe PMC":
                return [dict(EUROPE_PMC_RAW)]
            return [dict(arxiv_raw)]

        with patch("literature.fetch_records", side_effect=fake_fetch) as fetch:
            result = self.library.expand({"case": "MED", "limit_per_query": 2})

        self.assertEqual(result["found"], 2)
        self.assertEqual(result["added"], 2)
        self.assertEqual(result["provider_counts"], {"Europe PMC": 5, "arXiv": 5})
        self.assertEqual(fetch.call_count, 10)
        articles = self.library.list("MED")["articles"]
        self.assertEqual(len(articles), 2)
        self.assertEqual(
            {article["provider"] for article in articles}, {"Europe PMC", "arXiv"})

    def test_expand_requires_a_known_case(self):
        with self.assertRaises(WorkspaceError):
            self.library.expand({"case": "UNKNOWN", "limit_per_query": 2})

    def test_list_supports_pagination(self):
        arxiv_raw = arxiv_records(ARXIV_XML)[0]

        def fake_fetch(provider, query, limit):
            return [dict(EUROPE_PMC_RAW)] if provider == "Europe PMC" else [dict(arxiv_raw)]

        with patch("literature.fetch_records", side_effect=fake_fetch):
            self.library.expand({"case": "MED", "limit_per_query": 2})
        first = self.library.list("MED", limit=1, offset=0)
        second = self.library.list("MED", limit=1, offset=1)
        self.assertEqual(first["total"], 2)
        self.assertEqual(len(first["articles"]), 1)
        self.assertTrue(first["has_more"])
        self.assertEqual(second["total"], 2)
        self.assertEqual(len(second["articles"]), 1)
        self.assertFalse(second["has_more"])
        with self.assertRaises(WorkspaceError):
            self.library.list("MED", limit=0)

    def test_catalog_filters_all_records_before_pagination(self):
        articles = [
            {**EUROPE_PMC_RAW, "id": "10001", "title": "影像分割 accuracy", "doi": "10.1000/early",
             "authorString": "Tiago Fernández"},
            {**EUROPE_PMC_RAW, "id": "10002", "title": "MRI accuracy evaluation", "doi": "10.1000/later"},
            {**EUROPE_PMC_RAW, "id": "10003", "title": "Other article", "doi": "10.1000/no-match"},
        ]
        with patch("literature.fetch_records", return_value=articles):
            self.library.collect({"case": "MED"})
        first = self.library.list("MED", limit=1, filter_text="ＡＣＣＵＲＡＣＹ")
        second = self.library.list("MED", limit=1, offset=1, filter_text="accuracy")
        self.assertEqual((first["collection_total"], first["total"], first["has_more"]), (3, 2, True))
        self.assertEqual((second["total"], second["has_more"]), (2, False))
        self.assertEqual(second["articles"][0]["doi"], "10.1000/early")
        for query in ("FERNÁNDEZ 影像", "https://doi.org/10.1000%2FEARLY", "DOI: 10.1000/early"):
            with self.subTest(query=query):
                matches = self.library.list("MED", limit=1, filter_text=query)
                self.assertEqual([item["doi"] for item in matches["articles"]], ["10.1000/early"])
        self.assertEqual(self.library.list("EPI", filter_text="accuracy")["total"], 0)

    def test_citation_metadata_retains_source_author_components(self):
        article = {
            **EUROPE_PMC_RAW,
            "authorList": {"author": [{"lastName": "de Vries", "firstName": "Anna"}]},
            "journalInfo": {"volume": "10", "issue": "3"}, "pageInfo": "22-29",
        }
        with patch("literature.fetch_records", return_value=[article]):
            self.library.collect({"case": "MED"})
        article_id = self.library.list("MED")["articles"][0]["id"]
        citation = self.library.article(article_id)["citation"]
        self.assertEqual(citation, {"authors": ["de Vries, Anna"], "volume": "10", "issue": "3", "pages": "22-29"})


class DatasetRecordTests(unittest.TestCase):
    def test_only_open_dataset_with_safe_files_is_accepted(self):
        raw = {
            "id": 42,
            "metadata": {
                "title": "Open liver data", "access_right": "open",
                "resource_type": {"type": "dataset"},
                "license": {"id": "cc-by-4.0"}, "creators": [], "doi": "10.5281/zenodo.42",
            },
            "files": [
                {"key": "data.csv", "size": 10, "checksum": "md5:" + "a" * 32},
                {"key": "../evil.csv", "size": 10, "checksum": "md5:" + "b" * 32},
            ],
        }
        record = dataset_record(raw)
        self.assertIsNotNone(record)
        self.assertEqual([file["name"] for file in record["files"]], ["data.csv"])
        self.assertTrue(record["files"][0]["can_import"])

    def test_closed_dataset_is_rejected(self):
        raw = {"id": 1, "metadata": {"title": "Closed", "access_right": "closed"}}
        self.assertIsNone(dataset_record(raw))


if __name__ == "__main__":
    unittest.main()
