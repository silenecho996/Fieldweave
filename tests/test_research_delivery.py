"""Delivery checks across topics, including failed-model and incomplete-evidence paths."""

from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from context import KNOWLEDGE_DB
import app
from search import load_entries


class ResearchDeliveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.entries = load_entries(KNOWLEDGE_DB)

    def ask(self, question, **kwargs):
        case = kwargs.pop("case", "EPI")
        return app.answer_question({"case": case, "mode": "auto", "question": question}, self.entries, **kwargs)

    def test_planning_in_different_fields_skips_literature(self):
        for question, markers in (
            ("共享单车明早逐小时需求，晴天多，大雨只有五天，怎样分组做验证？评估依据和指标怎么汇报？", ("晴天", "大雨", "MAE")),
            ("工厂换了两台传感器，想知道模型移到新设备后效果如何，应该怎么划分训练和测试？", ("冻结原场景", "最终测试")),
            ("I want to predict tomorrow's library visits. How should I validate the forecast?", ("时间顺序", "此前")),
        ):
            with self.subTest(question=question):
                online, library = Mock(), Mock()
                result = self.ask(question, external_fetcher=online, library_fetcher=library)
                self.assertEqual(result["context"]["deliverable"], "validation_plan")
                for marker in markers:
                    self.assertIn(marker, result["answer"])
                online.assert_not_called()
                library.assert_not_called()

    def test_rejected_plan_keeps_budget_from_unanswered_turn(self):
        first = "实验室用异常分数筛查传感器记录，没有异常标签，每批最多人工抽查 80 条，应该怎么评估？"
        second = "现在只复核了高分记录。原来的验证方案怎么改？这批标签怎么选阈值，怎么做最终测试？"
        history = [{"question": first, "response": {"kind": "general", "answer": "", "results": []}}]
        profile = SimpleNamespace(provider="deepseek")
        with patch.object(app, "generate", return_value=("把已有的样本同时用于调整方案和评估。", "")):
            result = self.ask(second, recent=history, profile=profile, guidance_verifier=Mock(return_value=False))
        self.assertTrue(result["context"]["follow_up"])
        self.assertIn("80条", result["answer"])
        self.assertIn("高分记录", result["answer"])
        self.assertIn("独立的新批次", result["answer"])
        self.assertNotIn("同时用于调整", result["answer"])

    def test_method_transfer_with_no_catalog_match_still_answers_directly(self):
        question = "借用图上的最短路方法研究校园无障碍导航，楼梯、坡道和关闭的通道分别怎样表示？道路长度之外还缺什么数据？"
        online = Mock()
        profile = SimpleNamespace(provider="deepseek")
        with patch.object(app, "generate", return_value=("将关闭的通道从候选边中排除。", "")) as generate:
            result = self.ask(question, profile=profile, external_fetcher=online)
        self.assertEqual(result["context"]["deliverable"], "method_design")
        self.assertIn("适用边界", generate.call_args.args[1])
        self.assertIn("关闭的通道", generate.call_args.args[2])
        self.assertIn("候选边", result["answer"])
        online.assert_not_called()

    def test_explicit_study_request_keeps_literature_route(self):
        fetch = Mock(return_value={"sources": []})
        reply = self.ask("怎样验证用电预测？先找三篇公开论文，每篇列出评价指标和原文链接。", external_fetcher=fetch)
        self.assertEqual(reply["context"]["route"], "literature")
        fetch.assert_called_once()

    def test_public_data_and_prediction_horizon_are_checked_per_paper(self):
        question = "找三篇使用公开数据预测建筑室温的论文。逐篇列出数据集、预测时间跨度、评估指标和 DOI。"
        sources = [
            {"id": "EXT-1", "title": "Building thermal forecasts", "abstract": "We used 36 months of sensor data.", "doi": "10.1000/sensors"},
            {"id": "EXT-2", "title": "Indoor temperature forecasts", "abstract": "We used two public datasets. The forecast horizon was two hours.", "doi": "10.1000/forecasts"},
        ]
        model = {"papers": [
            {"id": "EXT-1", "relevant": True, "quotes": {"预测时间跨度": sources[0]["abstract"]}},
            {"id": "EXT-2", "relevant": True, "quotes": {"预测时间跨度": "The forecast horizon was two hours."}},
        ]}
        with patch("research_deliverables.review_json", return_value=model):
            result = self.ask(question, profile=SimpleNamespace(provider="deepseek"),
                              external_fetcher=Mock(return_value={"sources": sources}))
        answer = result["answer"]
        self.assertIn("有 1 篇", answer)
        self.assertIn("待核实公开数据的候选", answer)
        self.assertNotIn("预测时间跨度**　摘要摘录「We used 36 months", answer)
        self.assertIn("The forecast horizon was two hours", answer)
        self.assertEqual(answer.count("**预测时间跨度**"), 2)
        self.assertEqual(answer.count("**DOI 或原文链接**"), 2)
        self.assertEqual(result["external_sources"], sources[::-1])

    def test_mixed_review_preserves_only_independently_checked_claims(self):
        supported = "模型使用过去观测值进行预测"
        unsupported = "这种方法对所有电表预测的准确率均为百分之百"
        evidence = [{"id": "EXT-1", "title": "Forecasting", "text": "Uses historical observations as inputs."}]
        valid = {"claim": supported, "source": "EXT-1", "quote": evidence[0]["text"], "supported": True}
        result = {"answer": f"{supported} [EXT-1]\n{unsupported} [EXT-1]", "source": "deepseek"}
        verdict = {"relevant": True, "complete": False, "unsupported": [unsupported], "claims": [valid]}
        app.check_generated(result, Mock(return_value=verdict), "这种预测依据什么数据？", evidence, [])
        self.assertIn(supported, result["answer"])
        self.assertNotIn(unsupported, result["answer"])
        self.assertEqual(result["verification"]["partial_claims"], [
            {"claim": supported, "source": "EXT-1", "quote": evidence[0]["text"]},
        ])

    def test_requested_extra_fields_cannot_duplicate_standard_fields_or_use_a_word_fragment(self):
        question = "For each paper, list the forecast horizon, dataset, and sensor placement."
        source = {"id": "EXT-1", "abstract": "The dataset comprises ground stations. We sampled the western entrance."}
        model = {"extra_fields": ["forecast horizon", "dataset", "sensor placement"], "papers": [
            {"id": "EXT-1", "quotes": {"数据或样本": "The dataset comprises ground st",
                                       "sensor placement": "We sampled the western entrance."}},
        ]}
        with patch("research_deliverables.review_json", return_value=model):
            rows = app.paper_detail_rows(question, SimpleNamespace(provider="deepseek"), [source], app.paper_detail_fields(question))
        self.assertEqual(rows[0][1], {"数据或样本": "", "预测时间跨度": "", "sensor placement": "We sampled the western entrance."})

    def test_unfinished_model_output_reverts_to_a_complete_validation_plan(self):
        question = "图书馆估计每天逐小时借阅量。平常日多，考试周少，应该怎么做验证并分别汇报指标？"
        with patch.object(app, "generate", return_value=("估计每组误差，例如：考试周实际 [20", "")):
            reply = self.ask(question, profile=SimpleNamespace(provider="deepseek"), guidance_verifier=Mock(return_value=True))
        self.assertEqual(reply["source"], "local")
        self.assertIn("平常日", reply["answer"])
        self.assertIn("考试周", reply["answer"])
        self.assertIn("平均绝对误差", reply["answer"])

    def test_public_data_is_detected_inside_an_unsegmented_provider_abstract(self):
        from research_deliverables import public_data_passage

        evidence = "We conduct reproducible one-hour-ahead demand forecasting on two public datasets (UCI and Seoul)"
        abstract = "Background " * 45 + evidence + " under forward-chaining temporal splits."
        self.assertEqual(public_data_passage(abstract, [evidence]), evidence)
        fallback = public_data_passage(abstract)
        self.assertIn("two public datasets", fallback)
        self.assertIn(fallback, abstract)
