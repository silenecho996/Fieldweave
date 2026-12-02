import unittest

from context import KNOWLEDGE_DB
from knowledge import dialogue_scope, prior_answer
from search import load_entries


class DialogueIntentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.entries = load_entries(KNOWLEDGE_DB)

    def history(self, *, source="local", answer="", results=None):
        if results is None:
            results = [{"entry_id": "MED-01", "method": "U-Net"},
                       {"entry_id": "MED-08", "method": "UNETR"}]
        return [{
            "question": "怎样做腹部 CT 肝脏分割？",
            "response": {"retrieval_case": "MED", "mode": "method", "source": source,
                         "answer": answer, "results": results},
        }]

    def scope(self, question, recent):
        return dialogue_scope(question, self.entries, "FIN", recent)

    def test_new_subjects_do_not_inherit_research_just_because_of_the_opening(self):
        recent = self.history()
        for question in ("How about React vs Vue?", "这个 iPhone 能换电池吗？", "那如果下雨呢？",
                         "用表格比较 React 和 Vue", "继续比较买什么手机", "这些衣服怎么洗？"):
            with self.subTest(question=question):
                self.assertIsNone(prior_answer(question, recent))
                self.assertIsNone(self.scope(question, recent))

    def test_follow_ups_can_omit_the_subject(self):
        recent = self.history()
        recent.append({"question": "好的，谢谢", "response": {"kind": "general", "answer": "不客气"}})
        for question in ("为什么？", "有啥局限？", "能不能举个例子？", "数据需要多少？",
                         "如果只有少量标注呢？", "What data are needed?", "这是什么意思？"):
            with self.subTest(question=question):
                scope = self.scope(question, recent)
                self.assertEqual((scope.case, scope.turns_back), ("MED", 2))

    def test_short_reformatting_question_anchors_metadata_only_literature(self):
        recent = [{"question": "查找图像分割论文",
                   "response": {"kind": "external", "external_sources": [{"id": "EXT-1"}]}}]
        self.assertEqual(prior_answer("用表格整理一下", recent)[0], 1)
        self.assertIsNone(prior_answer("用表格整理一下我这周的课程", recent))

    def test_new_named_paper_search_does_not_inherit_previous_research(self):
        recent = self.history()
        self.assertEqual(prior_answer("再找 2024 年之后的公开论文", recent)[0], 1)
        self.assertEqual(prior_answer("继续找 U-Net 的论文", recent)[0], 1)
        self.assertIsNone(prior_answer("再找几篇关于 React 和 Vue 的论文", recent))

    def test_first_ordinal_uses_the_only_method_actually_mentioned_in_cloud_reply(self):
        recent = self.history(source="deepseek", answer="建议先看 UNETR [MED-08]。")
        scope = self.scope("第一种需要多少数据？", recent)
        self.assertFalse(scope.ambiguous_ordinal)
        self.assertEqual(scope.focus_ids, ("MED-08",))

    def test_ambiguous_ordinals_do_not_retrieve_arbitrary_previous_methods(self):
        for recent, question in (
            (self.history(), "第六种怎么样？"),
            (self.history(), "第二种 U-Net 有哪些限制？"),
            (self.history(source="deepseek", answer="可以研究 U-Net 和 UNETR。"), "第一个呢？"),
            (self.history(source="deepseek", answer="1. U-Net\n\n1. UNETR"), "第一种有什么前提？"),
        ):
            with self.subTest(question=question, source=recent[0]["response"]["source"]):
                scope = self.scope(question, recent)
                self.assertTrue(scope.ambiguous_ordinal)
                self.assertEqual(scope.focus_ids, ())
                self.assertEqual(scope.query, question)

    def test_ordinary_follow_up_keeps_conversation_without_grounding_in_knowledge(self):
        recent = [{
            "question": "介绍 React 和 Vue",
            "response": {"kind": "general", "answer": "React 和 Vue 都可用于前端开发。"},
        }]
        self.assertEqual(prior_answer("能不能举个例子？", recent)[0], 1)
        self.assertIsNone(self.scope("能不能举个例子？", recent))


if __name__ == "__main__":
    unittest.main()
