"""Data feasibility, transferable designs, and evidence scope regressions."""

from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from context import KNOWLEDGE_DB
import app
from external_search import search_external_literature
import model_providers
from search import load_entries


class StudyConstraintTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.entries = load_entries(KNOWLEDGE_DB)

    def ask(self, question, **kwargs):
        return app.answer_question({"case": "FIN", "mode": "auto", "question": question}, self.entries, **kwargs)

    def test_causal_questions_do_not_turn_missing_assignment_into_a_group(self):
        for response in (
            "学生自愿报名参加课后辅导。想知道参加有没有提高成绩，和预测期末成绩有何区别？只有期初成绩、上课出勤和期末成绩。",
            "城市居民自愿申请安装节水器。我只有改造前后用水总量，想知道它有没有减少用水。我能拿现有数据做什么？",
        ):
            with self.subTest(question=response):
                online, related = Mock(), Mock()
                result = self.ask(response, external_fetcher=online, related_fetcher=related)
                self.assertEqual(result["context"]["deliverable"], "study_design")
                self.assertIn("不能比较参加组和未参加组", result["answer"])
                self.assertIn("明确门槛", result["answer"])
                self.assertFalse(result["references"])
                online.assert_not_called()
                related.assert_not_called()

    def test_annotation_and_area_use_only_the_right_measurement_inputs(self):
        question = "组织显微断层切片只标了哪些图片可疑，没有画框或轮廓。请比较分类、检测和分割的输入输出，量单张切片的区域面积还缺什么？"
        result = self.ask(question)
        self.assertIn("未标记对象的状态仍然未知", result["answer"])
        self.assertIn("两个面内像素间距", result["answer"])
        self.assertIn("层厚和层间距用于跨层体积", result["answer"])
        self.assertFalse(result["references"])

    def test_ordinary_photo_requires_scale_or_perspective_calibration(self):
        result = self.ask("道路巡检只标了可疑照片，没有画框或轮廓。比较分类与定位，量真实面积需要什么？")
        self.assertIn("比例尺或图像标定", result["answer"])
        self.assertIn("透视", result["answer"])
        self.assertNotIn("层厚", result["answer"])

    def test_transfer_does_not_attach_catalog_analogy_as_experimental_evidence(self):
        question = "我想借用工业质检的图像异常检测来筛查古籍扫描件上的破损。我有大量正常页面、少量破损页面，每天最多人工检查 30 页。怎么设计一个可用的初版？"
        answer = "把页级异常分数做成复核排序。按书分组划分数据，保留独立的标注测试书。"
        profile = SimpleNamespace(provider="deepseek")
        related = Mock()
        with patch.object(app, "generate", return_value=(answer, "")):
            result = self.ask(question, profile=profile, guidance_verifier=Mock(return_value=True), related_fetcher=related)
        self.assertIn("每天合计最多 30 页", result["answer"])
        self.assertIn("先形成入选清单，再按组统计", result["answer"])
        self.assertFalse(result["references"])
        related.assert_not_called()

    def test_duplicate_group_budget_is_rejected_before_model_review(self):
        first = "用图像筛查家具表面破损，没有破损标签，每班次最多审阅 18 张照片。"
        follow = "新车间表面颜色不同，原来的验证方案怎么改？"
        stored = [{"question": first, "response": {"kind": "general", "answer": ""}}]
        verifier = Mock(return_value=True)
        profile = SimpleNamespace(provider="deepseek")
        with patch.object(app, "generate", return_value=("各组分别取前 18 张做独立测试。", "")):
            result = self.ask(follow, profile=profile, recent=stored, guidance_verifier=verifier)
        self.assertTrue(result["context"]["follow_up"])
        self.assertIn("每班次合计最多 18 张", result["answer"])
        self.assertNotIn("各组分别取前 18 张", result["answer"])
        verifier.assert_not_called()

    def test_provider_limit_is_detected_even_when_some_text_was_returned(self):
        samples = (
            ("deepseek", {"choices": [{"finish_reason": "length", "message": {"content": "部分回答"}}]}),
            ("anthropic", {"stop_reason": "max_tokens", "content": [{"type": "text", "text": "部分回答"}]}),
        )
        for provider, response in samples:
            with self.subTest(provider=provider):
                profile = model_providers.Profile(provider, "fixture", "none", "", "")
                with patch.object(model_providers, "request_json", return_value=response):
                    with self.assertRaises(model_providers.ModelOutputLimit):
                        model_providers.generate(profile, "", "")

    def test_incomplete_research_plan_is_retried_before_review(self):
        question = "我有一批值班日志和确认过的少量重复告警，每班次只能抽查 15 条。请给我一套能直接试跑的筛查流程，说明怎样确认漏掉多少。"
        complete = "用同一批留出的日志评估，并用可复核的事件时间和告警编码确认重复。"
        profile = model_providers.Profile("deepseek", "fixture", "low", "", "")
        reviewer = Mock(return_value=True)
        with patch.object(app, "generate", side_effect=[model_providers.ModelOutputLimit(), (complete, "")]) as generate:
            reply = self.ask(question, profile=profile, guidance_verifier=reviewer)
        self.assertIn(complete, reply["answer"])
        self.assertIn("随机抽查 3 条，共 15 条", reply["answer"])
        self.assertEqual(reply["source"], "deepseek")
        self.assertEqual([call.args[0].effort for call in generate.call_args_list], ["low", "none"])
        reviewer.assert_called_once()

    def test_incomplete_research_plan_has_a_complete_budgeted_fallback(self):
        question = "我有仓库出库流水，其中只核对过少量重复记录。每批可人工抽查 20 条。请给我一套查重流程，并说明怎么估计漏掉多少。"
        profile = model_providers.Profile("deepseek", "fixture", "none", "", "")
        reviewer = Mock(return_value=True)
        with patch.object(app, "generate", return_value=("给每条记录打重复分。未抽样处必须报", "")):
            reply = self.ask(question, profile=profile, guidance_verifier=reviewer)
        self.assertEqual(reply["context"]["deliverable"], "study_design")
        self.assertNotEqual(reply["source"], "deepseek")
        self.assertIn("排名靠前的 15 条", reply["answer"])
        self.assertIn("随机抽查 5 条", reply["answer"])
        self.assertIn("乘以未入选总数", reply["answer"])
        self.assertNotIn("未抽样处必须报", reply["answer"])
        self.assertFalse(reply["references"])
        reviewer.assert_not_called()

    def test_missed_case_estimate_preserves_random_audit_budget(self):
        question = "手头有温室湿度记录，只确认了少数探头漂移，每周最多检查 16 个。借鉴水务巡检，给我一套先筛再查的流程，同时估计没筛中的漂移。"
        profile = model_providers.Profile("deepseek", "fixture", "none", "", "")
        reviewer = Mock(return_value=True)
        candidate = "取前K=16检查，然后另随机抽查 4 个确认漏检。"
        with patch.object(app, "generate", return_value=(candidate, "")):
            reply = self.ask(question, profile=profile, guidance_verifier=reviewer)
        self.assertNotIn(candidate, reply["answer"])
        self.assertIn("排名靠前的 12 个", reply["answer"])
        self.assertIn("随机抽查 4 个，共 16 个", reply["answer"])
        self.assertIn("确认的异常数除以未入选层实际抽查的数量", reply["answer"])
        self.assertIn("没有覆盖的分层无法", reply["answer"])
        reviewer.assert_not_called()

    def test_public_data_search_prefers_evidence_and_uses_dataset_query(self):
        records = [
            {"DOI": "10.1000/local", "title": ["Transit demand forecasting using a private dataset"]},
            {"DOI": "10.1000/open", "title": ["Transit demand forecasts"],
             "abstract": "We used two public datasets for transit demand prediction."},
        ]
        with patch("external_search.fetch_records", side_effect=lambda provider, *_args, **_kwargs: records if provider == "Crossref" else []):
            result = search_external_literature("transit demand forecasting", None, force=True, public_data=True)
        self.assertTrue(any("public dataset" in query for query in result["queries"]))
        self.assertEqual(result["sources"][0]["doi"], "10.1000/open")

    def test_local_server_does_not_share_a_listening_port(self):
        with app.LocalResearchServer(("127.0.0.1", 0), app.ResearchHandler) as server:
            with self.assertRaises(OSError):
                app.LocalResearchServer(server.server_address, app.ResearchHandler)

    def test_prototype_intent_survives_no_model_and_different_transfer_wording(self):
        samples = (
            ("我想借用工业视觉质检筛查展柜照片里的玻璃划痕。原图都在，只有少数划痕照片经过确认，每天最多人工复核 24 张。怎么做一个初版？", "24 张", "18 张", "6 张"),
            ("我只有一些已确认开裂的桥面照片，其他照片没有核验。每天最多检查 12 张。请设计一个试点，筛查照片里的裂缝。", "12 张", "9 张", "3 张"),
        )
        for question, total, top, sample in samples:
            with self.subTest(question=question):
                lookup = Mock()
                with patch.object(app, "generate", side_effect=app.ModelError(502, "No returned text")):
                    reply = self.ask(question, profile=SimpleNamespace(provider="deepseek"), external_fetcher=lookup,
                                     related_fetcher=lookup, library_fetcher=lookup)
                self.assertEqual(reply["context"]["deliverable"], "study_design")
                for marker in (total, top, sample, "独立测试", "保留未知状态"):
                    self.assertIn(marker, reply["answer"])
                self.assertFalse(reply["references"])
                lookup.assert_not_called()

    def test_measurement_request_does_not_show_irrelevant_catalog_or_literature(self):
        samples = (
            ("生态学同学想用录音判断哪片林地的鸟更多。我们只有每段录音的时间、地点和识别出的叫声次数。请区分叫声次数、物种数和鸟的个体数，分别说说现有数据能比较什么、还缺什么。", "探测概率"),
            ("交通站只有每小时闸机刷卡次数，没有匿名人员标识。请区分刷卡次数和实际到站人数，现有数据能比较什么？", "去重"),
        )
        for question, marker in samples:
            with self.subTest(question=question):
                lookup = Mock()
                reply = self.ask(question, external_fetcher=lookup, library_fetcher=lookup, related_fetcher=lookup)
                self.assertIn(marker, reply["answer"])
                self.assertIn("真实事件是否发生", reply["answer"])
                self.assertFalse(reply["references"])
                lookup.assert_not_called()

    def test_reworded_follow_up_preserves_budget_from_stored_study_design(self):
        initial = "我想借鉴质检给档案扫描照片做筛查，每天最多复核 24 张。怎么搭一个原型？"
        recent = [{"question": initial, "response": self.ask(initial)}]
        lookup = Mock()
        reply = self.ask("低照度照片误报偏多。跟原方案比，应该改哪一步？", recent=recent, external_fetcher=lookup)
        self.assertTrue(reply["context"]["follow_up"])
        self.assertIn("每天合计最多 24 张", reply["answer"])
        self.assertIn("各自按规则生成名单", reply["answer"])
        lookup.assert_not_called()

    def test_explicit_paper_request_still_retrieves(self):
        fetcher = Mock(return_value={"sources": []})
        self.ask("我想借用工业质检筛查玻璃照片并做一个初版。先找三篇用公开数据的论文，逐篇列出数据集和 DOI。",
                 external_fetcher=fetcher)
        fetcher.assert_called_once()

    def test_same_intents_without_scenario_words_or_original_prompt_phrases(self):
        examples = (
            ("我们拿楼宇 Wi-Fi 探针的打点量来代替独立访客，手里没有可去重的设备标识。来访规模到底可不可以这样估？需要补录什么？", "去重"),
            ("目前仅有每个楼层借阅流水的条数，无法把记录关联到个人。可以把交易笔数直接看成来过的学生数量吗？怎么核对？", "去重"),
            ("能不能把车速的变化叫作交通拥堵？我只有每五分钟的速度，没有流量和车道数，能回答什么？", "独立、可对照的实测"),
            ("想拿产线那套图像质检做档案馆封面破损排查。手头只有少量人工确认的破损和未核验照片，每周能复核 50 张。从哪一步着手？", "每周合计最多 50 张"),
            ("我有一批值班日志和确认过的少量重复告警，每班次只能抽查 15 条。请给我一套能直接试跑的筛查流程，说明怎样确认漏掉多少。", "每班次合计最多 15 条"),
        )
        for question, marker in examples:
            with self.subTest(question=question):
                lookup = Mock()
                reply = self.ask(question, external_fetcher=lookup, related_fetcher=lookup, library_fetcher=lookup)
                self.assertEqual(reply["context"]["deliverable"], "study_design")
                self.assertIn(marker, reply["answer"])
                self.assertFalse(reply["references"])
                lookup.assert_not_called()
