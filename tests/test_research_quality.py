"""Regression cases for intent, dialogue context, and the evidence boundary."""

from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from context import KNOWLEDGE_DB

import app
from knowledge import CASE_PRESETS
from model_providers import Profile
from search import load_entries


COHORT_QUESTION = "我只有每批借款人的人数与总体违约率，没有个人标签。如何估计个人层面的信用风险？"
FORECAST_QUESTION = "我只有月度汇总的消费贷余额与各批次逾期率，没有个人征信；预测下一季度的违约总量该怎么做？"
UNET_QUESTION = "U-Net 在腹部 CT 肝脏分割中可用作基线吗？"
UNET_CLAIM = "U-Net 可以作为腹部 CT 肝脏分割的基线"
UNET_PASSAGE = "UNet++论文在LiTS肝脏切片上报告U-Net基线分割结果"


class ResearchQualityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.entries = load_entries(KNOWLEDGE_DB)

    def ask(self, question, **kwargs):
        case = kwargs.pop("case", "MED")
        return app.answer_question({"case": case, "mode": "auto", "question": question},
                                   self.entries, **kwargs)

    def medical_history(self):
        question = "腹部 CT 肝脏分割有哪些方法可以参考？"
        return [{"question": question, "response": self.ask(question)}]

    def test_choosing_an_evaluation_method_preserves_knowledge_routing(self):
        for question, case_code, entry_id in (
            ("假设股市暴跌，想测算投资组合损失和流动性缺口，应该用什么评估方法？", "FIN", "FIN-10"),
            ("根据按日新增病例估计传播强度，应该选用哪种评估方法？", "EPI", "EPI-07"),
        ):
            with self.subTest(question=question):
                result = self.ask(question)
                self.assertEqual(result["context"]["route"], "knowledge")
                self.assertEqual(result["retrieval_case"], case_code)
                self.assertEqual(result["results"][0]["entry_id"], entry_id)

    def test_request_to_validate_an_existing_model_still_gets_a_plan(self):
        result = self.ask("已经训练了肝脏分割 U-Net，应该如何评估模型？")
        self.assertEqual(result["context"]["deliverable"], "validation_plan")

    def test_local_method_response_includes_definition_and_grounded_starting_steps(self):
        method = self.ask("U-Net 在腹部 CT 肝脏分割中可用作基线吗？")
        candidate = next(item for item in method["results"] if item["entry_id"] == "MED-01")
        self.assertIn("逐像素", candidate["definition"])
        self.assertTrue(any("标注" in step for step in candidate["first_steps"]))

    def test_method_prompt_adds_explanation_and_steps_only_for_method_answers(self):
        profile = SimpleNamespace(provider="deepseek")
        with patch.object(app, "generate", return_value=("示例 [MED-01]", "")) as generate:
            self.ask("U-Net 在腹部 CT 肝脏分割中可用作基线吗？", profile=profile)
        self.assertIn("第一节写推荐方法的名字", generate.call_args.args[1])
        self.assertIn("工作台方法附注", generate.call_args.args[2])

        with patch.object(app, "generate", return_value=("示例 [MED-04]", "")) as generate:
            alignment = self.ask("医学影像里的病灶区域识别对应计算机视觉中的什么任务？", profile=profile)
        self.assertEqual(alignment["mode"], "concept")
        self.assertNotIn("第一节写推荐方法的名字", generate.call_args.args[1])
        self.assertNotIn("工作台方法附注", generate.call_args.args[2])
        self.assertNotIn("definition", alignment["results"][0])

    def test_imaging_alignment_explains_output_and_keeps_row_citations_in_scope(self):
        answer = self.ask("医学影像中的病灶区域识别，对应计算机视觉中的什么任务？")
        details = answer["alignment_detail"]
        self.assertIn("轮廓", details["heading"])
        self.assertEqual([row["task"] for row in details["rows"]], ["图像分割", "目标检测", "图像分类"])
        self.assertTrue(details["example"])
        self.assertEqual(details["rows"][1]["entry_ids"], ["MED-09"])
        self.assertFalse(details["rows"][2]["entry_ids"])
        evidence = {row["entry_id"] for row in answer["references"]}
        self.assertTrue(all(set(row["entry_ids"]) <= evidence for row in details["rows"]))

    def test_other_default_alignments_keep_distinct_statistical_and_screening_outputs(self):
        cases = [
            ("EPI", "预测未来病例数和估计近期传播强度，在统计学里是同一个问题吗？", ("时间序列预测", "估计时变再生数 Rt")),
            ("FIN", "筛查可疑交易，在数据科学里可以对应什么任务？", ("异常检测", "有监督分类")),
        ]
        for case, question, tasks in cases:
            with self.subTest(case=case):
                results = self.ask(question, case=case)["alignment_detail"]
                self.assertEqual(tuple(row["task"] for row in results["rows"]), tasks)
                self.assertTrue(results["boundary"])

    def test_default_examples_answer_the_requested_task_with_resolvable_citations(self):
        for case, method_id in (("MED", "MED-01"), ("EPI", "EPI-07"), ("FIN", "FIN-01")):
            for mode in ("method", "concept"):
                with self.subTest(case=case, mode=mode):
                    response = self.ask(CASE_PRESETS[case][mode], case=case)
                    self.assertEqual(response["context"]["route"], "knowledge")
                    self.assertEqual(response["retrieval_case"], case)
                    self.assertEqual(response["mode"], mode)
                    self.assertFalse(response["notice"])
                    references = {item["entry_id"] for item in response["references"]}
                    if mode == "method":
                        first = response["results"][0]
                        self.assertEqual(first["entry_id"], method_id)
                        self.assertIn(method_id, references)
                        self.assertTrue(first["definition"])
                        self.assertGreaterEqual(len(first["first_steps"]), 2)
                    else:
                        detail = response["alignment_detail"]
                        self.assertGreaterEqual(len(detail["rows"]), 2)
                        self.assertTrue(detail["example"])
                        for row in detail["rows"]:
                            self.assertLessEqual(set(row["entry_ids"]), references)

    def test_default_examples_explain_measurement_and_validation_boundaries(self):
        imaging = self.ask(CASE_PRESETS["MED"]["concept"])["alignment_detail"]
        self.assertIn("行像素间距和列像素间距", imaging["example"])

        forecast = self.ask(CASE_PRESETS["EPI"]["concept"], case="EPI")["alignment_detail"]
        self.assertIn("传播间隔分布", forecast["boundary"])
        self.assertIn("周度数据", forecast["boundary"])

        screening = self.ask(CASE_PRESETS["FIN"]["concept"], case="FIN")["alignment_detail"]
        self.assertIn("前 16 笔", screening["example"])
        self.assertIn("随机抽查 4 笔", screening["example"])

        risk = self.ask(CASE_PRESETS["FIN"]["method"], case="FIN")["results"][0]
        steps = " ".join(risk["first_steps"])
        self.assertIn("观察期完整", steps)
        self.assertIn("按申请时间划分", steps)
        self.assertIn("已获批借款人", steps)

    def test_conceptual_relationship_returns_an_explanation_without_paper_search(self):
        profile = SimpleNamespace(provider="deepseek")
        reply = "计算机可以帮助处理交易、分析风险以及自动化跨境单证。"
        for question in (
            "金融贸易与计算机之间有什么联系",
            "用通俗的话说，国际贸易和计算机如何联系起来？举两个例子",
            "金融学和统计学是怎样合作的？不用找论文",
            "What is the relationship between finance and computing? No citations please.",
        ):
            with self.subTest(question=question):
                library, online, verify = Mock(), Mock(), Mock()
                with patch.object(app, "generate", return_value=(reply, "")) as generate:
                    result = self.ask(question, profile=profile, library_fetcher=library,
                                      external_fetcher=online, claim_verifier=verify)
                self.assertEqual(result["answer"], reply)
                self.assertEqual(result["context"]["route"], "general")
                self.assertIn("概念解释", generate.call_args.args[1])
                library.assert_not_called()
                online.assert_not_called()
                verify.assert_not_called()

    def test_explicit_public_literature_remains_evidence_lookup(self):
        online = Mock(return_value={"sources": []})
        reply = self.ask("金融贸易与计算机之间有什么联系？查找 2025 年的公开论文", external_fetcher=online)
        online.assert_called_once()
        self.assertEqual(online.call_args.kwargs["year_range"], (2025, 2025))
        self.assertEqual(reply["context"]["route"], "literature")

    def test_empirical_claim_in_overview_still_looks_for_evidence(self):
        online = Mock(return_value={"sources": []})
        profile = SimpleNamespace(provider="deepseek")
        with patch.object(app, "generate", return_value=("现有资料不能判断效果。", "")):
            self.ask("计算机和贸易有什么联系？有数据证明它能降低成本吗？",
                     profile=profile, external_fetcher=online)
        online.assert_called_once()

    def test_requested_bibliography_uses_metadata_without_generating_a_review(self):
        profile = SimpleNamespace(provider="deepseek")
        work = {"id": "EXT-1", "title": "Breadth-first search for graph traversal", "year": "2025",
                "url": "https://example.invalid/graph", "abstract": ""}
        for question in ("给我找几篇运用BFS的文献", "给我三篇分析 BFS 复杂度的论文",
                         "Show me papers using breadth-first search"):
            with self.subTest(question=question):
                online = Mock(return_value={"sources": [work], "errors": ["a provider failed"]})
                verifier = Mock()
                with patch.object(app, "generate") as generate:
                    result = self.ask(question, profile=profile, external_fetcher=online, claim_verifier=verifier)
                self.assertTrue(result["list_only"])
                self.assertIn(f"**{work['title']}**（2025） [EXT-1]", result["answer"])
                self.assertIn("部分公开来源", result["notice"])
                self.assertEqual(result["external_sources"], [work])
                self.assertTrue(online.call_args.kwargs["force"])
                generate.assert_not_called()
                verifier.assert_not_called()

    def test_search_and_summary_still_verifies_the_draft(self):
        profile = SimpleNamespace(provider="deepseek")
        verifier = Mock(return_value={"relevant": False, "complete": False, "unsupported": [], "claims": []})
        source = {"id": "EXT-1", "title": "Breadth-first search for graphs", "year": "2025",
                  "url": "https://example.invalid/graph", "abstract": "The study explores graph traversal."}
        online = Mock(return_value={"sources": [source]})
        with patch.object(app, "generate", return_value=("这是使用广度优先搜索的研究 [EXT-1]", "")):
            result = self.ask("给我找几篇运用 BFS 的文献，并总结这些文献如何使用它。", profile=profile,
                              external_fetcher=online, claim_verifier=verifier)
        verifier.assert_called_once()
        self.assertEqual(result["verification"]["status"], "insufficient")
        self.assertEqual(result["external_sources"], [source])
        self.assertFalse(result["answer"])

    def test_requested_count_is_used_for_both_list_and_source_drawer(self):
        works = [{"id": f"EXT-{number}", "title": f"Work {number}", "year": "2024"} for number in range(1, 6)]
        result = self.ask("给我两篇使用广度优先搜索的文献", external_fetcher=Mock(return_value={"sources": works}))
        self.assertEqual(result["external_sources"], works[:2])
        self.assertIn("本次列出 2 篇", result["answer"])
        self.assertNotIn("[EXT-3]", result["answer"])

    def test_worked_forecast_uses_only_provided_months_and_no_literature(self):
        examples = (
            ("确认第 34–36 月整月缺失，我要预测第 37 月。请用第 1–33 月的数据，举一个具体的历史验证例子，"
             "写清训练用哪些月份、跳过哪三个月、预测哪一月，以及如何和去年同月基线比较。", "4", "1–29", "30–32", "33", "21"),
            ("第 44–45 月整月缺失，预测第 46 月。用第 3–43 月的数据给一个回测示例，和去年同月比较。",
             "3", "3–40", "41–42", "43", "31"),
        )
        for question, horizon, train, gap, target, seasonal in examples:
            with self.subTest(question=question):
                online, library = Mock(), Mock()
                result = self.ask(question, case="EPI", external_fetcher=online, library_fetcher=library)
                online.assert_not_called()
                library.assert_not_called()
                for expected in (f"{horizon} 步预测", f"第 {train} 月", f"第 {gap} 月",
                                 f"第 {target} 月实际值", f"第 {seasonal} 月的实际值"):
                    self.assertIn(expected, result["answer"])
                self.assertFalse(result["references"])

    def test_other_worked_example_requests_use_conversation_without_search(self):
        initial = "怎么用孤立森林筛查异常交易？"
        question = "按你刚才的方案，用 300 笔已复核的交易举个划分例子，写清怎么选阈值和最终评估。"
        online, library = Mock(), Mock()
        profile = SimpleNamespace(provider="deepseek")
        dialogue = [{"question": initial, "response": self.ask(initial, case="FIN")}]
        with patch.object(app, "generate", return_value=("用独立批次做最终测试。", "")) as generate:
            result = self.ask(question, case="FIN", recent=dialogue, profile=profile, external_fetcher=online, library_fetcher=library)
        self.assertEqual(result["answer"], "用独立批次做最终测试。")
        self.assertIn(initial, generate.call_args.args[2])
        self.assertIn("独立样本", generate.call_args.args[1])
        online.assert_not_called()
        library.assert_not_called()

    def test_per_paper_graph_fields_keep_attributable_quotes_when_model_is_unavailable(self):
        question = "找三篇实际用 Dijkstra 算法做交通路线规划的论文。逐篇说明节点和边各代表什么，附原文链接或 DOI。摘要没写清的地方请注明。"
        sources = [
            {"id": "EXT-1", "title": "Road planning", "abstract": "Nodes represent junctions. Edges represent road segments."},
            {"id": "EXT-2", "title": "Bus routing", "abstract": "We evaluated the new route with a transport network."},
        ]
        for source in sources:
            source["url"] = f"https://example.invalid/{source['id']}"
        with patch("research_deliverables.review_json", side_effect=app.ModelError(502, "No response")):
            reply = self.ask(question, profile=SimpleNamespace(provider="deepseek"),
                             external_fetcher=Mock(return_value={"sources": sources}))
        self.assertFalse(reply.get("list_only"))
        self.assertIn("少于你要求的 3 篇", reply["answer"])
        self.assertIn("Nodes represent junctions", reply["answer"])
        self.assertIn("Edges represent road segments", reply["answer"])
        self.assertEqual(reply["answer"].count("现有摘要未明确说明"), 2)
        self.assertEqual(reply["external_sources"], sources)

    def test_per_paper_extracts_requested_fields_across_topics_without_inventing_quotes(self):
        question = "找两篇城市客流预测的论文。每篇列出数据集和评估指标。"
        sources = [
            {"id": "EXT-1", "title": "Passenger forecasts", "abstract": "We used the Metro Counts dataset."},
            {"id": "EXT-2", "title": "Water demand forecasts", "abstract": "We used a municipal water dataset."},
        ]
        output = {"papers": [
            {"id": "EXT-1", "relevant": True, "quotes": {"数据或样本": sources[0]["abstract"], "评估指标": "All models used RMSE."}},
            {"id": "EXT-2", "relevant": False, "quotes": {}},
        ]}
        with patch("research_deliverables.review_json", return_value=output):
            reply = self.ask(question, profile=SimpleNamespace(provider="deepseek"),
                             external_fetcher=Mock(return_value={"sources": sources}))
        self.assertEqual(reply["external_sources"], sources[:1])
        self.assertIn("Metro Counts dataset", reply["answer"])
        self.assertIn("**评估指标**　现有摘要未明确说明", reply["answer"])
        self.assertNotIn("RMSE", reply["answer"])

    def test_applied_bfs_request_keeps_only_abstract_backed_roles_when_review_rejects_draft(self):
        question = "给我找三篇实际用广度优先搜索（BFS）解决问题的论文，分别说说 BFS 在每篇论文里做了什么，附上原文链接或 DOI"
        sources = [
            {"id": "EXT-1", "title": "Applying BFS to a Genealogy Website", "abstract": ""},
            {"id": "EXT-2", "title": "Direction-Optimizing Breadth-First Search",
             "abstract": "We use breadth-first search as a benchmark to measure edge visits."},
            {"id": "EXT-5", "title": "Experimental Study of Parallelizing Breadth First Search",
             "abstract": "We employ BFS to organize large datasets and compare its parallel implementations."},
            {"id": "EXT-6", "title": "Notes on Graph Traversal",
             "abstract": "Breadth-first search can be used for many interesting tasks in multiple domains."},
            {"id": "EXT-7", "title": "A Routing Algorithm for Access Networks",
             "abstract": "In future work we plan to apply the modified BFS algorithm to an optical network."},
            {"id": "EXT-8", "title": "Feature Selection with Graph Techniques",
             "abstract": "The study uses binary breadth-first search (BBFS) for feature selection. We use BFS to choose features for the model."},
            {"id": "EXT-3", "title": "Emergency Routing in a Building",
             "abstract": "We use breadth-first search to find a route from each room to a reachable exit."},
            {"id": "EXT-4", "title": "Mapping Connections in a Social Graph",
             "abstract": "We apply BFS to discover which accounts lie within two hops of a seed account."},
        ]
        for source in sources:
            source["url"] = f"https://example.invalid/{source['id']}"
        verifier = Mock(return_value={"relevant": False, "complete": False, "unsupported": [], "claims": []})
        with patch.object(app, "generate", return_value=("不应显示的草稿 [EXT-3]", "")):
            result = self.ask(question, profile=SimpleNamespace(provider="deepseek"),
                              claim_verifier=verifier, external_fetcher=Mock(return_value={"sources": sources}))
        verifier.assert_called_once()
        self.assertEqual(result["external_sources"], sources[-2:])
        self.assertIn("数量有限", result["notice"])
        self.assertIn("[EXT-3]", result["answer"])
        self.assertIn("each room to a reachable exit", result["answer"])
        self.assertIn("[EXT-4]", result["answer"])
        self.assertNotIn("不应显示的草稿", result["answer"])

    def test_partial_slice_follow_up_retains_unet_and_answers_changed_condition(self):
        first = "我有腹部 CT 切片和医生勾出的肝脏轮廓，想先做一个二维分割基线。你会推荐什么方法？请先解释方法，再结合我的数据说为什么适用、怎么开始、有什么局限"
        previous = self.ask(first)
        self.assertEqual(previous["results"][0]["entry_id"], "MED-01")
        recent = [{"question": first, "response": previous}]
        fetch = Mock()
        for question in ("如果我只有一部分切片有标注，你刚才的建议需要怎么调整？",
                         "如果只有部分切片有标注，没标注的切片能当作背景吗？",
                         "没有标注的切片能当作背景吗？"):
            with self.subTest(question=question):
                reply = self.ask(question, recent=recent, external_fetcher=fetch)
                self.assertTrue(reply["context"]["follow_up"])
                self.assertEqual(reply["context"]["focus_ids"], ["MED-01"])
                self.assertIn("不要填成全背景", reply["answer"])
                self.assertIn("按患者划分", reply["answer"])
        fetch.assert_not_called()

    def test_condition_changes_offer_contextual_guidance_across_cases(self):
        cases = (
            ("EPI", "我有三年的每月网店订单量，想预测下个月。SARIMA 能作为基线吗？",
             "如果最近三个月的数据有缺失，你刚才的建议怎么调整？", "网店订单", "EPI-04",
             "如果三个整月都缺，目标是下个月，就从最后一个有效月份往前推四步。以历史同样的缺口做验证。"),
            ("FIN", "如何用 Isolation Forest 在没有标签的交易记录中筛查异常？",
             "现在有一批交易已经人工复核，既有正常也有欺诈。原来的方案要怎么改？", "交易记录", "FIN-04",
             "保留原来的筛查分数做基线。在已复核样本上验证筛查效果，检查两类标签的数量后，再比较监督分类。"),
            ("MED", "腹部 CT 分割能不能用 TransUNet？我有医生画好的逐张器官轮廓。",
             "如果只有少量切片有标注，你刚才的方法怎么调整？", "腹部 CT", "MED-07",
             "先用有完整轮廓的切片建基线。缺少轮廓的切片保留未标注状态，并按患者划分训练和验证。"),
        )
        profile = Profile("deepseek", "test-model", "low", "https://example.invalid", "test")
        for case, initial, follow_up, topic, entry_id, guidance in cases:
            with self.subTest(case=case):
                recent = [{"question": initial, "response": self.ask(initial, case=case)}]
                verifier = Mock(return_value={"relevant": False, "complete": False, "unsupported": [], "claims": []})
                guidance_verifier = Mock(return_value=True)
                draft = f"已收录的通用方法说明 [{entry_id}]\n\n{app.GUIDANCE_MARKER}\n{guidance}"
                with patch.object(app, "generate", return_value=(draft, "")) as generate:
                    reply = self.ask(follow_up, case=case, profile=profile, recent=recent, claim_verifier=verifier,
                                     guidance_verifier=guidance_verifier)
                generate.assert_called_once()
                self.assertIn("本轮新增或改变的条件", generate.call_args.args[1])
                self.assertIn(topic, generate.call_args.args[2])
                self.assertIn(follow_up, generate.call_args.args[2])
                self.assertTrue(reply["context"]["follow_up"])
                self.assertEqual([item["entry_id"] for item in reply["references"]], [entry_id])
                self.assertFalse(reply["answer"])
                self.assertEqual(reply["guidance"], guidance)
                self.assertTrue(reply["background_only"])
                guidance_verifier.assert_called_once()

    def test_first_turn_can_recover_with_new_guidance_when_the_draft_is_rejected(self):
        question = "我有三年的每月网店订单量，想预测下个月。SARIMA 能作为基线吗？"
        profile = Profile("deepseek", "test-model", "low", "https://example.invalid", "test")
        guidance = "先检查订单是否每年同月反复波动。用去年同月订单量做基线，在按时间留出的数据上比较误差。"
        review = Mock(return_value=True)
        with patch.object(app, "generate", side_effect=[("无依据的草稿 [EPI-04]", ""), (guidance, "")]) as generate:
            result = self.ask(question, profile=profile, claim_verifier=lambda *_: {"claims": []}, guidance_verifier=review)
        self.assertEqual(result["guidance"], guidance)
        self.assertIn(question, generate.call_args.args[2])
        self.assertEqual(generate.call_args.args[0].effort, "none")

    def test_guidance_only_keeps_curated_method_explanation_across_cases(self):
        profile = Profile("deepseek", "test-model", "low", "https://example.invalid", "test")
        guidance = "先核对输入和标签，再留出独立测试样本。"
        for case, question, entry_id in (
            ("FIN", "有历史借款人的资料和违约标签。想估计新申请人的违约概率，可以参考什么方法？", "FIN-01"),
            ("MED", "我有腹部 CT 切片和人工标注，想自动勾出肝脏轮廓，可以参考哪些方法？", "MED-01"),
            ("EPI", "我有按月统计的病例数，想预测未来几个月，SARIMA 可以作为基线吗？", "EPI-04"),
        ):
            for rejected_claim in ("", f"模型草稿中的未经核对结论 [{entry_id}]。\n\n"):
                with self.subTest(case=case, rejected=bool(rejected_claim)):
                    draft = f"{rejected_claim}{app.GUIDANCE_MARKER}\n{guidance}"
                    with patch.object(app, "generate", return_value=(draft, "")):
                        reply = self.ask(question, case=case, profile=profile, guidance_verifier=lambda *_: True,
                                         claim_verifier=lambda *_: {"claims": []})
                    self.assertIn(f"[{entry_id}]", reply["answer"])
                    self.assertIn(app.method_note(entry_id)["definition"], reply["answer"])
                    for step in app.method_note(entry_id)["first_steps"]:
                        self.assertIn(step, reply["answer"])
                    self.assertIn("适用边界", reply["answer"])
                    self.assertNotIn("未经核对结论", reply["answer"])
                    self.assertEqual(reply["guidance"], guidance)

    def test_short_verified_answer_gets_steps_except_when_user_wants_one_sentence(self):
        profile = Profile("deepseek", "test-model", "low", "https://example.invalid", "test")
        draft = f"{UNET_CLAIM} [MED-01]。"
        verdict = {"relevant": True, "complete": True, "unsupported": [], "claims": [
            {"claim": UNET_CLAIM, "source": "MED-01", "quote": UNET_PASSAGE, "supported": True},
        ]}
        with patch.object(app, "generate", return_value=(draft, "")):
            for question, brief in ((UNET_QUESTION, False), (UNET_QUESTION + "请用一句话回答。", True)):
                reply = self.ask(question, profile=profile, claim_verifier=lambda *_: verdict,
                                 guidance_verifier=lambda *_: True)
                self.assertEqual(reply["verification"]["status"], "checked")
                if brief:
                    self.assertEqual(reply["answer"], draft)
                else:
                    self.assertIn("按患者划分", reply["answer"])
                    self.assertIn("Dice", reply["answer"])

    def test_long_partial_review_keeps_a_structured_method_reply_and_separate_proof(self):
        profile = Profile("deepseek", "test-model", "low", "https://example.invalid", "test")
        examples = (
            ("MED", "我有腹部 CT 切片和人工标注，想自动勾出肝脏轮廓，可以参考哪些方法？", "MED-01",
             ("只有框或切片标签时", "按患者划分", "Dice", "二维 TransUNet", "三维 UNETR")),
            ("FIN", "有历史借款人的资料和违约标签。想估计新申请人的违约概率，可以参考什么方法？", "FIN-01",
             ("逻辑回归", "申请时间", "观察期完整")),
        )
        for case, question, entry_id, expected in examples:
            with self.subTest(case=case):
                claims = [{"claim": f"这是逐条审核之后的片段 {index}，这里是一段内容较长的核对摘要",
                           "source": entry_id, "quote": "知识库摘录"} for index in range(20)]
                draft = f"模型生成的草稿 [{entry_id}]。\n{app.GUIDANCE_MARKER}\n先核对现有记录的标注口径。"
                with patch.object(app, "generate", return_value=(draft, "")), patch.object(
                        app, "verify_claims", return_value={"status": "insufficient", "partial_claims": claims}):
                    reply = self.ask(question, case=case, profile=profile, claim_verifier=lambda *_: None,
                                     guidance_verifier=lambda *_: True)
                self.assertEqual(reply["verification"]["partial_claims"], claims)
                self.assertNotIn("逐条审核之后的片段", reply["answer"])
                self.assertIn("匹配依据", reply["answer"])
                for phrase in expected:
                    self.assertIn(phrase, reply["answer"])

    def test_method_retries_once_on_model_output_limit_without_showing_incomplete_text(self):
        profile = Profile("deepseek", "test-model", "low", "https://example.invalid", "test")
        draft = f"{UNET_CLAIM} [MED-01]。"
        with patch.object(app, "generate", side_effect=[app.ModelOutputLimit(), (draft, "")]) as generate:
            reply = self.ask(UNET_QUESTION, profile=profile, guidance_verifier=lambda *_: True)
        self.assertIn("准备数据、实施与验证", reply["answer"])
        self.assertEqual(generate.call_count, 2)
        self.assertEqual(generate.call_args.args[0].effort, "none")

    def test_source_follow_up_reuses_supporting_links_from_the_previous_method(self):
        for case, topic, expected in (
            ("MED", UNET_QUESTION, "MED-01"),
            ("FIN", "有历史借款人的资料和违约标签。想估计新申请人的违约概率，可以参考什么方法？", "FIN-01"),
            ("EPI", "我有按月病例数，先用 SARIMA 做时间序列预测可以吗？", "EPI-04"),
        ):
            with self.subTest(case=case):
                previous = self.ask(topic, case=case)
                recent = [{"question": topic, "response": previous}]
                fetch = Mock()
                for follow_up in ("你的依据是什么，给我几篇能够支撑你的依据的论文", "你这个建议有论文依据吗？"):
                    reply = self.ask(follow_up, case=case, recent=recent, external_fetcher=fetch)
                    self.assertTrue(reply["context"]["follow_up"])
                    self.assertEqual([ref["entry_id"] for ref in reply["references"]], [expected])
                    self.assertTrue(reply["references"][0]["links"])
                    self.assertIn(f"[{expected}]", reply["answer"])
                fetch.assert_not_called()

    def test_source_follow_up_searches_using_previous_question_when_links_are_missing(self):
        topic = "我想用轻量分割模型识别无人机照片上的道路裂缝。应如何开始？"
        previous = {"kind": "general", "answer": "可以从轻量图像分割基线开始。"}
        recent = [{"question": topic, "response": previous}]
        fetch = Mock(return_value={"sources": []})
        reply = self.ask("给我几篇相关论文", recent=recent, external_fetcher=fetch)
        fetch.assert_called_once()
        self.assertIn("无人机照片上的道路裂缝", fetch.call_args.args[0])
        self.assertTrue(reply["context"]["follow_up"])

        fetch.reset_mock()
        self.ask("给我几篇关于地铁客流预测的论文", recent=recent, external_fetcher=fetch)
        fetch.assert_called_once()
        self.assertIn("地铁客流预测", fetch.call_args.args[0])
        self.assertNotIn("无人机", fetch.call_args.args[0])

    def test_evidence_follow_up_keeps_road_topic_and_only_reports_supported_passages(self):
        question = "你得到这些结论的依据是什么，给我几篇支撑你的依据的论文"
        topic = "城市道路交通规划与计算机里面的图论之间有什么联系"
        previous = {"kind": "general", "answer": "最短路可以计算小区到医院的可达性。"}
        passage = "We used shortest path routing on the urban road network to estimate hospital accessibility."
        sources = [
            {"id": "EXT-1", "title": "How to make a lasting impression with your paper?", "abstract": "Writing tips."},
            {"id": "EXT-2", "title": "Urban road network accessibility", "abstract": passage},
            {"id": "EXT-3", "title": "Arctic route planning with shortest paths", "abstract": "Ship routes through sea ice."},
            {"id": "EXT-4", "title": "Shortest paths in urban traffic assignment", "abstract": ""},
        ]
        online = Mock(return_value={"sources": sources})
        profile = SimpleNamespace(provider="deepseek")
        verdict = {"papers": [{"id": "EXT-2", "relevant": True,
                              "quotes": {"能支撑前文哪一点的摘要原句": passage}}]}
        with patch("research_deliverables.review_json", return_value=verdict) as reviewer:
            result = self.ask(question, profile=profile, recent=[{"question": topic, "response": previous}],
                              external_fetcher=online)
        self.assertIn(topic, online.call_args.args[0])
        self.assertNotIn(question, online.call_args.args[0])
        self.assertTrue(online.call_args.kwargs["supporting"])
        self.assertIn(previous["answer"], reviewer.call_args.args[2])
        self.assertEqual([source["id"] for source in result["external_sources"]], ["EXT-2", "EXT-4"])
        self.assertIn(passage, result["answer"])
        self.assertIn("待核对", result["answer"])

    def test_generic_evidence_follow_up_inherits_subject_and_excludes_unreviewed_sources(self):
        topic = "校园食堂怎样根据天气估计客流？"
        previous = {"kind": "general", "answer": "降雨量可以试作客流预测的特征。"}
        online = Mock(return_value={"sources": [{"id": "EXT-1", "title": "Algebra basics", "abstract": "An algebra textbook."}]})
        with patch("research_deliverables.review_json", return_value={}):
            result = self.ask("给我找几篇支持你的说法的论文", profile=SimpleNamespace(provider="deepseek"),
                              recent=[{"question": topic, "response": previous}], external_fetcher=online)
        self.assertIn(topic, online.call_args.args[0])
        self.assertEqual(result["external_sources"], [])
        self.assertIn("没有找到能核对", result["notice"])

    def test_explicit_concept_mapping_answers_without_triggering_literature(self):
        fetch = Mock()
        question = "计算机里面的最短路算法对应城市道路交通规划的什么概念"
        recent = [{"question": "查找道路规划相关论文", "response": {"kind": "external", "external_sources": [
            {"id": "EXT-1", "title": "Traffic assignment", "abstract": ""}]}}]
        reply = self.ask(question, recent=recent, external_fetcher=fetch, library_fetcher=fetch)
        self.assertIn("最小出行成本", reply["answer"])
        self.assertIn("可达性", reply["answer"])
        with patch.object(app, "generate", return_value=("先界定评价目标，再对齐概念。", "")):
            reply = self.ask("生态学的物种丰富度对应数据科学里的什么概念？",
                             profile=SimpleNamespace(provider="deepseek"), external_fetcher=fetch)
        self.assertEqual(reply["context"]["route"], "general")
        self.assertIn("评价目标", reply["answer"])
        fetch.assert_not_called()

    def test_screening_and_outline_answer_follows_the_two_requested_tasks(self):
        question = "医生想知道哪张 CT 切片值得再看，和想把可疑区域的边缘描出来，分别是什么任务？"
        online = Mock()
        with patch.object(app, "generate") as generate:
            reply = self.ask(question, profile=SimpleNamespace(provider="deepseek"), external_fetcher=online)
        self.assertEqual(reply["mode"], "concept")
        detail = reply["alignment_detail"]
        self.assertEqual([row["task"] for row in detail["rows"]], ["切片级分类或排序", "图像分割"])
        self.assertNotIn("面积", detail.get("example", ""))
        self.assertNotIn("guidance", reply)
        online.assert_not_called()
        generate.assert_not_called()

    def test_slice_label_follow_up_answers_directly_and_keeps_ct_for_source_requests(self):
        question = "医生想知道哪张 CT 切片值得再看，和想把可疑区域的边缘描出来，分别是什么任务？"
        recent = [{"question": question, "response": self.ask(question)}]
        follow_up = "如果我手里只有切片级标签，可以先做哪一步？"
        online = Mock(return_value={"sources": []})
        library = Mock()
        with patch.object(app, "generate") as generate:
            reply = self.ask(follow_up, recent=recent, profile=SimpleNamespace(provider="deepseek"),
                             external_fetcher=online, library_fetcher=library)
        self.assertEqual(reply["context"]["anchor_turns_back"], 1)
        for phrase in ("切片级筛查", "按患者划分", "未标注", "轮廓或掩膜"):
            self.assertIn(phrase, reply["answer"])
        generate.assert_not_called()
        online.assert_not_called()
        library.assert_not_called()
        self.ask("给我几篇支持你的说法的论文", recent=[*recent, {"question": follow_up, "response": reply}],
                 external_fetcher=online)
        self.assertIn(question, online.call_args.args[0])
        self.assertIn(follow_up, online.call_args.args[0])

    def test_short_data_revisions_share_context_across_fields_and_explicit_switch_is_respected(self):
        cases = (
            ("我想根据每小时的订单记录预测食堂明天的客流。", "现在手里只剩两周数据，怎么验证？", "食堂"),
            ("我想判断校园书店调整陈列后销量变化，只有每天的销量记录。", "如果我只有少量数据，可以先做哪一步？", "书店"),
            ("我有瓷砖照片，想先筛掉完好的图再描裂纹边界。", "如果只有整图级标注，可以先做什么？", "瓷砖"),
        )
        online = Mock(return_value={"sources": []})
        for topic, question, keyword in cases:
            with self.subTest(topic=topic):
                recent = [{"question": topic, "response": {"kind": "general", "answer": "先定义研究目标。"}}]
                profile = Profile("deepseek", "test-model", "low", "https://example.invalid", "test")
                with patch.object(app, "generate", return_value=("先按观测对象做独立核对。", "")) as generate:
                    reply = self.ask(question, recent=recent, profile=profile, external_fetcher=online)
                self.assertTrue(reply["context"]["follow_up"])
                if keyword == "瓷砖":
                    self.assertIn("图像级筛查", reply["answer"])
                    self.assertNotIn("按患者", reply["answer"])
                else:
                    self.assertIn(keyword, generate.call_args.args[2])
                online.assert_not_called()
        self.ask("换个话题，找几篇校园通勤的论文", recent=recent, external_fetcher=online)
        self.assertIn("校园通勤", online.call_args.args[0])
        self.assertNotIn("瓷砖", online.call_args.args[0])

    def test_demo_moves_from_clinical_goal_to_method_and_supporting_sources(self):
        alignment_question = ("老师让我在腹部 CT 上把肝脏找出来，后来又说要沿着边缘勾一圈，用来量每张切片上的面积。"
                              "组里有人建议用目标检测，给肝脏画个框。这样够用吗？模型最后应该给我什么？")
        method_question = ("医生已经逐张勾好了腹部 CT 的肝脏轮廓。下周组会想先做一个二维分割基线。"
                           "你会优先推荐什么方法？这样选的依据是什么？")
        alignment = self.ask(alignment_question)
        self.assertEqual(alignment["mode"], "concept")
        self.assertEqual({row["task"] for row in alignment["alignment_detail"]["rows"]},
                         {"目标检测", "图像分割", "图像分类"})

        recent = [{"question": alignment_question, "response": alignment}]
        method = self.ask(method_question, recent=recent)
        self.assertEqual(method["mode"], "method")
        self.assertEqual(method["results"][0]["entry_id"], "MED-01")

        recent.append({"question": method_question, "response": method})
        basis = self.ask("你的依据是什么，给我几篇能够支撑你的依据的论文", recent=recent)
        self.assertEqual([ref["entry_id"] for ref in basis["references"]], ["MED-01"])

    def test_model_failure_leaves_curated_overview_visible(self):
        profile = Profile("deepseek", "test-model", "low", "https://example.invalid", "test")
        for question, key in ((UNET_QUESTION, "definition"),
                              ("勾画肝脏轮廓和大致定位，对应什么任务？", "alignment_detail")):
            with self.subTest(question=question):
                with patch.object(app, "generate", side_effect=app.ModelError(502, "模型暂时不可用")):
                    reply = self.ask(question, profile=profile, guidance_verifier=lambda *_: True)
                self.assertFalse(reply["answer"])
                self.assertFalse(reply.get("background_only"))
                self.assertTrue(reply.get(key) or reply["results"][0].get(key))

    def test_guidance_cannot_tune_a_threshold_on_the_test_sample(self):
        profile = Profile("deepseek", "test-model", "low", "https://example.invalid", "test")
        question = "有历史借款人的资料和违约标签。想估计新申请人的违约概率，可以参考什么方法？"
        for allowed, advice in (
            (False, "输出概率后用独立测试样本选阈值和评估。最后仍要按时间留出数据。"),
            (True, "不要用独立测试样本选阈值。用验证集选择阈值，再在独立测试集评估。"),
        ):
            with self.subTest(allowed=allowed):
                reviewer = Mock(return_value=True)
                with patch.object(app, "generate", return_value=(f"{app.GUIDANCE_MARKER}\n{advice}", "")):
                    reply = self.ask(question, case="FIN", profile=profile, guidance_verifier=reviewer)
                self.assertEqual(bool(reply.get("guidance")), allowed)
                self.assertEqual(reviewer.called, allowed)

    def test_guidance_cannot_carry_unsupported_research_claims_or_citations(self):
        profile = Profile("deepseek", "test-model", "low", "https://example.invalid", "test")
        for advice in ("这个设置可以保证 100% 的预测准确率。", "用新方法能够达到绝对可靠的效果 [EPI-04]。"):
            with self.subTest(advice=advice):
                reviewer = Mock(return_value=True)
                draft = f"{app.GUIDANCE_MARKER}\n{advice}"
                with patch.object(app, "generate", return_value=(draft, "")):
                    result = self.ask("SARIMA 能用来预测每月网店订单吗？", profile=profile, guidance_verifier=reviewer)
                self.assertNotIn("guidance", result)
                self.assertFalse(result["answer"])
                reviewer.assert_not_called()

    def test_drafting_email_about_a_paper_is_an_ordinary_request(self):
        fetch = Mock(return_value={"sources": []})
        profile = SimpleNamespace(provider="deepseek")
        email = "同学你好，方便时能把那篇论文发给我吗？谢谢！"
        with patch.object(app, "generate", return_value=(email, "")):
            response = self.ask("写一封邮件，请同学把腹部 CT 分割论文发我",
                                profile=profile, external_fetcher=fetch)
        self.assertEqual(response["context"]["route"], "general")
        self.assertEqual(response["answer"], email)
        self.assertEqual(response["references"], [])
        fetch.assert_not_called()

    def test_new_objects_override_follow_up_like_openings(self):
        recent = self.medical_history()
        for question in ("这个周末有空吗？", "这些衣服怎么清洗？", "用表格列一下我这周的课程安排"):
            with self.subTest(question=question):
                response = self.ask(question, recent=recent)
                self.assertEqual(response["context"]["route"], "general")
                self.assertFalse(response["context"]["follow_up"])
                self.assertEqual(response["references"], [])

    def test_elliptical_example_question_keeps_research_context(self):
        response = self.ask("能不能举个例子？", recent=self.medical_history())
        self.assertEqual(response["context"]["route"], "knowledge")
        self.assertEqual(response["retrieval_case"], "MED")
        self.assertTrue(response["context"]["follow_up"])
        self.assertTrue(response["references"])

    def test_numbered_follow_up_can_resolve_an_unnumbered_single_recommendation(self):
        recent = self.medical_history()
        recent[0]["response"].update(source="deepseek", answer="建议先看 U-Net [MED-01]。")
        response = self.ask("第一种需要哪些数据？", recent=recent)
        self.assertEqual(response["context"]["focus_ids"], ["MED-01"])
        self.assertEqual([item["entry_id"] for item in response["references"]], ["MED-01"])

    def test_aggregate_lending_data_triggers_supplemental_search(self):
        for question in (COHORT_QUESTION, FORECAST_QUESTION):
            with self.subTest(question=question):
                library = Mock(return_value=[])
                external = Mock(return_value={"sources": []})
                response = self.ask(question, case="FIN", library_fetcher=library, external_fetcher=external)
                library.assert_called_once()
                external.assert_called_once()
                self.assertEqual(response["kind"], "insufficient")
                self.assertFalse(response["answer"])
                self.assertTrue(response["notice"])

    def test_catalog_hit_preserves_origin_without_inventing_model_analysis(self):
        source = {"id": "LIB-1", "title": "Synthetic study of aggregate loan data", "year": "2024",
                  "url": "https://example.invalid/cohort", "abstract": "An example of ecological inference for credit risk."}
        library = Mock(return_value=[source])
        external = Mock(return_value={"sources": []})
        response = self.ask(COHORT_QUESTION, case="FIN", library_fetcher=library, external_fetcher=external)
        library.assert_called_once()
        self.assertEqual(response["context"]["route"], "literature")
        self.assertEqual(response["kind"], "library")
        self.assertEqual(response["external_sources"], [source])
        self.assertFalse(response["answer"])

    def test_no_prose_if_a_real_citation_does_not_support_the_answer(self):
        profile = SimpleNamespace(provider="deepseek")
        claim = "任何样本量下分割都能达到 100% 准确率"
        verifier = Mock(return_value={
            "relevant": True, "complete": False, "claims": [], "unsupported": [claim],
        })
        with patch.object(app, "generate", return_value=(f"{claim} [MED-01]。", "")):
            response = self.ask(UNET_QUESTION, profile=profile, claim_verifier=verifier)
        verifier.assert_called_once()
        self.assertFalse(response["answer"])
        self.assertEqual(response["verification"]["status"], "insufficient")
        self.assertIn("MED-01", [item["entry_id"] for item in response["references"]])

    def test_verification_requires_a_verbatim_passage_from_the_claims_source(self):
        profile = SimpleNamespace(provider="deepseek")
        answer = f"{UNET_CLAIM} [MED-01]。"
        for quote, accepted in (("并没有出现在证据中的段落", False), (UNET_PASSAGE, True)):
            with self.subTest(quote=quote):
                verdict = {"relevant": True, "complete": True, "unsupported": [], "claims": [
                    {"claim": UNET_CLAIM, "source": "MED-01", "quote": quote, "supported": True},
                ]}
                with patch.object(app, "generate", return_value=(answer, "")):
                    response = self.ask(UNET_QUESTION, profile=profile, claim_verifier=Mock(return_value=verdict))
                self.assertEqual(response["answer"], answer if accepted else "")

    def test_valid_evidence_does_not_excuse_an_off_topic_answer(self):
        profile = SimpleNamespace(provider="deepseek")
        claim = "U-Net 用于图像分割"
        verdict = {"relevant": False, "complete": True, "unsupported": [], "claims": [
            {"claim": claim, "source": "MED-01", "quote": UNET_PASSAGE, "supported": True},
        ]}
        question = "使用 U-Net 做腹部 CT 肝脏分割时，训练需要哪些标注？"
        with patch.object(app, "generate", return_value=(f"{claim} [MED-01]。", "")):
            response = self.ask(question, profile=profile, claim_verifier=Mock(return_value=verdict))
        self.assertFalse(response["answer"])
        self.assertEqual(response["verification"]["status"], "insufficient")

    def test_unverified_factual_paragraph_cannot_hide_beside_a_verified_claim(self):
        profile = SimpleNamespace(provider="deepseek")
        verified = f"## 结论\n{UNET_CLAIM} [MED-01]。"
        unchecked = "任何样本量下，这个方法的分割准确率都能达到 100%。"
        verdict = {"relevant": True, "complete": True, "unsupported": [], "claims": [
            {"claim": UNET_CLAIM, "source": "MED-01", "quote": UNET_PASSAGE, "supported": True},
        ]}
        for answer, accepted in ((verified, True), (f"{verified}\n\n{unchecked}", False)):
            with self.subTest(answer=answer):
                with patch.object(app, "generate", return_value=(answer, "")):
                    response = self.ask(UNET_QUESTION, profile=profile, claim_verifier=Mock(return_value=verdict))
                self.assertEqual(response["answer"], answer if accepted else "")
