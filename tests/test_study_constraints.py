"""Data feasibility, transferable designs, and evidence scope regressions."""

from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from context import KNOWLEDGE_DB
import app
from external_search import search_external_literature
import model_providers
from search import load_entries
from study_constraints import answer_respects_geometry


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
        self.assertIn("未覆盖的分层无法", reply["answer"])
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
                self.assertNotIn("零次识别表示", reply["answer"])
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

    def test_aggregate_policy_effect_ignores_catalog_and_does_not_use_participation_template(self):
        for question in (
            "学校想知道延长图书馆开放时间有没有增加到馆次数。请区分预测下周到馆量和评估政策效果，只有前后各四周的每天进馆总次数。",
            "社区降低停车收费是否减少临停总量？只有调整前后按天汇总的数据，预测接下来一周和评估这次调整分别怎么理解？",
        ):
            with self.subTest(question=question):
                lookup = Mock()
                result = self.ask(question, external_fetcher=lookup, related_fetcher=lookup, library_fetcher=lookup)
                self.assertEqual(result["context"]["study_focus"], "policy_effect")
                self.assertIn("同期事件", result["answer"])
                self.assertIn("预测未来观测值", result["answer"])
                self.assertNotIn("出勤", result["answer"])
                self.assertFalse(result["references"])
                lookup.assert_not_called()

    def test_bad_area_guidance_is_replaced_even_if_model_reviewer_accepts_it(self):
        profile = SimpleNamespace(provider="deepseek")
        reviewer = Mock(return_value=True)
        question = "CT 中要分别判断哪张切片可疑、标明大致位置、计算区域面积。逐项写出输出和所需标注。"
        invalid = "单层面积要用 PixelSpacing 或重建层厚。先把掩膜与原始切片对齐。"
        self.assertFalse(answer_respects_geometry(question, invalid))
        with patch.object(app, "generate", return_value=(invalid, "")):
            response = self.ask(question, profile=profile, guidance_verifier=reviewer)
        reviewer.assert_not_called()
        self.assertIn("两个面内像素间距", response["answer"])
        self.assertNotIn("或重建层厚", response["answer"])

    def test_slice_area_uses_both_stated_distances_without_generation(self):
        question = ("工业断层切片的缺陷掩膜有 80 个像素，行像素间距是 0.4 毫米，列像素间距是 0.06 厘米。"
                    "请计算单张切片上缺陷面积；如果只知道切片厚度，还能换算吗？")
        with patch.object(app, "generate") as generate:
            result = self.ask(question, profile=SimpleNamespace(provider="deepseek"))
        generate.assert_not_called()
        self.assertIn("19.2 平方毫米", result["answer"])
        self.assertIn("无法换算", result["answer"])

    def test_annotated_baseline_follow_up_does_not_degenerate_into_literature_listing(self):
        for initial, follow in (
            ("用腹部 CT 切片做肝脏二维分割。", "同一个患者有两次复查，只有部分切片有完整轮廓。原来的二维基线还保留吗？怎么划测试集？"),
            ("用同一批材料显微图像做划痕分割。", "同一金属样品拍了两次，只有部分图像画了轮廓。原来的分割基线怎么改？怎么用未标注图像？"),
        ):
            with self.subTest(initial=initial):
                recent = [{"question": initial, "response": {"kind": "general", "answer": "先做二维监督分割。",
                           "context": {"deliverable": "validation_plan"}}}]
                profile = SimpleNamespace(provider="deepseek")
                lookup = Mock()
                with patch.object(app, "generate", side_effect=app.ModelError(502, "Output unavailable")):
                    result = self.ask(follow, profile=profile, recent=recent, external_fetcher=lookup)
                self.assertTrue(result["context"]["follow_up"])
                self.assertEqual(result["context"]["study_focus"], "annotation_revision")
                self.assertIn("未标注", result["answer"])
                self.assertIn("可靠轮廓", result["answer"])
                lookup.assert_not_called()

    def test_cross_domain_operational_screening_carries_budget_to_subgroup_follow_up(self):
        initial = ("把运营异常筛查借到制冷柜巡检。我只有温度和振动日志，少量异常已确认，"
                   "每周最多人工复核 20 条。请给一项可以先试的具体方法并说明怎么估计没被筛中的异常。")
        answer = self.ask(initial)
        self.assertIn("滚动中位数偏差", answer["answer"])
        self.assertIn("未入选层实际抽查的数量", answer["answer"])
        self.assertFalse(answer["references"])
        result = self.ask("两种型号的正常温度差不少，原来的筛查怎么调整？这周复核总量不变。",
                          recent=[{"question": initial, "response": answer}])
        self.assertTrue(result["context"]["follow_up"])
        self.assertEqual(result["context"]["study_focus"], "grouped_screening")
        self.assertIn("第一组高分复核 8 条、随机抽查 2 条", result["answer"])
        self.assertIn("第二组高分复核 7 条、随机抽查 3 条，共 20 条", result["answer"])

    def test_complete_comparison_table_and_partial_table_are_distinguished(self):
        text = "| 任务 | 输出 |\n| --- | --- |\n| A | 数值 |\n| B | 估计 |"
        self.assertTrue(app.validation_plan_complete(text))
        self.assertFalse(app.validation_plan_complete(text[:-1]))

    def test_daily_sales_with_coincident_changes_does_not_switch_to_case_literature(self):
        lookup = Mock()
        reply = self.ask("校园书店换了陈列方式有没有增加销量？预测下周销量和这项效果评估有什么区别？"
                         "只有前后各三周的每日销量，换陈列当天正好开始打折。",
                         external_fetcher=lookup, library_fetcher=lookup, related_fetcher=lookup)
        self.assertEqual(reply["context"]["study_focus"], "policy_effect")
        self.assertIn("同一变化点", reply["answer"])
        self.assertFalse(reply["references"])
        lookup.assert_not_called()

    def test_short_annotation_changes_inherit_named_method_and_angle_coverage(self):
        initial = "我有陶瓷表面的照片和裂纹轮廓。每件拍了三个角度，做二维分割，怎么划分训练和测试、怎么验收？"
        recent = [{"question": initial, "response": {
            "kind": "general", "answer": "首选二维 U-Net。",
            "context": {"deliverable": "validation_plan"}}}]
        for question in (
            "现在发现只有一个拍摄角度有完整轮廓，另外两个角度没标。原方法还保留吗？",
            "现在只标了一部分。",
        ):
            with self.subTest(question=question):
                lookup = Mock()
                reply = self.ask(question, recent=recent, external_fetcher=lookup,
                                 library_fetcher=lookup, related_fetcher=lookup)
                self.assertTrue(reply["context"]["follow_up"])
                self.assertEqual(reply["context"]["study_focus"], "annotation_revision")
                self.assertIn("保留二维 U-Net", reply["answer"])
                self.assertIn("同一对象的所有角度", reply["answer"])
                self.assertIn("独立测试对象的这些角度补标", reply["answer"])
                lookup.assert_not_called()

    def test_screening_audit_keeps_correct_denominators_with_or_without_budget(self):
        initial = ("我想用异常检测筛查冷柜温度日志。只有少量确认异常，其余记录没核验。"
                   "每天最多人工复核 12 条。请给一个可试跑的方法，并说明怎样估计没被筛中的异常。")
        profile = SimpleNamespace(provider="deepseek")
        reviewer = Mock(return_value=True)
        bad = "随机复核 4 条，再乘未核验记录总数得到遗漏。抽查零命中说明漏检率较低。"
        with patch.object(app, "generate", return_value=(bad, "")):
            reply = self.ask(initial, profile=profile, guidance_verifier=reviewer)
        reviewer.assert_not_called()
        self.assertNotIn(bad, reply["answer"])
        self.assertIn("未入选层实际抽查的数量", reply["answer"])
        self.assertIn("再乘以未入选总数", reply["answer"])
        self.assertIn("入选池真实异常数＋估计遗漏数", reply["answer"])
        self.assertIn("少量样本不足以判断", reply["answer"])
        self.assertIn("按记录去重", reply["answer"])
        follow = ("现在发现两种冷柜的正常温度范围不同，但每天总共还是只能复核 12 条。"
                  "原来的打分和验证怎么改？请给一个具体的名额分配示例。")
        grouped = self.ask(follow, recent=[{"question": initial, "response": reply}])
        self.assertEqual(grouped["context"]["study_focus"], "grouped_screening")
        self.assertIn("第一组高分复核 5 条、随机抽查 1 条", grouped["answer"])
        self.assertIn("第二组高分复核 4 条、随机抽查 2 条，共 12 条", grouped["answer"])
        no_budget = self.ask("温度异常筛查如何估计没被筛中的异常？记录有核验和未核验两类。")
        self.assertIn("未入选层实际抽查的数量", no_budget["answer"])

    def test_zero_hit_audit_answers_the_actual_inference_without_a_draft(self):
        question = "仓库用规则筛查错发。从没筛中的记录里随机抽查 1 条，没有发现错发。能说明漏检率很低吗？"
        with patch.object(app, "generate") as generate:
            result = self.ask(question, profile=SimpleNamespace(provider="deepseek"))
        generate.assert_not_called()
        self.assertTrue(result["answer"].startswith("**仅凭这次零命中"))
        self.assertIn("入选池真实异常数＋估计遗漏数", result["answer"])

    def test_number_only_image_overclaim_is_not_shown(self):
        question = "路面照片要分别判断有无、定位并量面积，需要哪些标注？只有编号没有原图怎么办？"
        profile = SimpleNamespace(provider="deepseek")
        with patch.object(app, "generate", return_value=("如果没有原图，此项仍可做。", "")):
            reply = self.ask(question, profile=profile)
        self.assertNotIn("此项仍可做", reply["answer"])
        self.assertIn("需要原图或适用的图像特征", reply["answer"])

    def test_zero_detection_is_explained_when_the_question_asks_about_it(self):
        reply = self.ask("相机只有每小时的识别次数，某小时为零。请区分记录次数和实际个体数，零次能说明什么？")
        self.assertIn("真实事件是否发生", reply["answer"])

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
