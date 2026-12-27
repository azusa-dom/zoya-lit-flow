"""End-to-end interaction with the terminal entry point; fixtures only."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
BIB = ROOT / "examples/demo.bib"
SCRIPT = [sys.executable, "-B", str(ROOT / "scripts/wizard.py")]
SETUP = ["合成缩图", "小目标定位会失准吗？", "导师", "仅合成资料", str(BIB)]
PENDING = ["DEMO_D", "abstract"]
SUPPORT = ["DEMO_A", "full_text", "supports", "S01", "p.4", "高信噪比误差接近", "小样本"]
CONTRA = ["DEMO_B", "full_text", "challenges", "S02", "Fig.3", "低信噪比误差增加", "目标更小"]
GAP = "尚需在同一图集分开噪声与目标大小"
AIM = ["new", "分开两个条件", "配对模拟", "原图", "定位误差", "区间上限低于阈值", "M2",
       "漏检", "单报漏检率", "done"]
GRANT = ["合成基金", "https://example.org/demo", "2026-01-10", "new", "解释为什么要做",
         "§1", "A1", "说明局部误差", ":skip", "项目负责人", "done"]


class WizardTests(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.base = Path(d.name)
        self.out = self.base / "private" / "result"

    def run_session(self, *replies, code=0):
        p = subprocess.run(SCRIPT, input="\n".join(map(str, replies)) + "\n", text=True,
                           capture_output=True, timeout=8, cwd=self.base)
        self.assertEqual(p.returncode, code, p.stdout + p.stderr)
        self.assertFalse(p.stderr, p.stderr)
        return p.stdout

    def saved(self, mode):
        self.assertEqual(sorted(p.name for p in self.out.iterdir()),
                         sorted((mode + ".md", "project.json", "evidence-map.json")))
        return json.loads((self.out / "project.json").read_text(encoding="utf-8"))

    def test_proposal_full_session(self):
        t = self.run_session("3", *SETUP, *SUPPORT, *CONTRA, *PENDING, "done",
                             GAP, *AIM, "full", "save", self.out, "yes")
        self.assertIn("读者是谁", t)
        self.assertIn("直接证据有分歧", t)
        self.assertIn("拟开展的工作", t)
        self.assertIn("已写入 3 个文件", t)
        d = self.saved("proposal")
        self.assertEqual(d["audience"], "导师")
        self.assertEqual(d["aims"][0]["question"], "Q1")
        self.assertTrue(d["demo"])
        self.assertEqual(d["evidence"][-1]["kind"], "pending")

    def test_grant_asks_funder_and_does_not_invent_budget(self):
        t = self.run_session("4", *SETUP, *PENDING, "done", GAP, *AIM, *GRANT,
                             "full", "save", self.out, "yes")
        self.assertIn("基金/具体征集名称", t)
        self.assertIn("真实征集要求", t)
        self.assertIn("C1 → A1 · 待补", t)
        d = self.saved("grant")
        self.assertEqual(d["funding"]["criteria"][0]["resources"], "")
        self.assertIn("待填写", (self.out / "grant.md").read_text(encoding="utf-8"))

    def test_background_optional_gap_and_only_requested_output(self):
        self.run_session("1", *SETUP, *PENDING, "done", ":skip", "save", self.out, "yes")
        d = self.saved("background")
        self.assertEqual(d["questions"][0]["gap"], "")
        self.assertFalse(d["aims"])
        self.assertIsNone(d["funding"])

    def test_back_edits_question_during_initial_intake(self):
        self.run_session("2", SETUP[0], "原来的问题", ":back", "改后的问题",
                         *SETUP[2:], *PENDING, "done", GAP, "save", self.out, "yes")
        self.assertEqual(self.saved("gap")["questions"][0]["claim"], "改后的问题")

    def test_review_then_revise_for_gap(self):
        t = self.run_session("2", *SETUP, "?Low-contrast", *SUPPORT, *PENDING,
                             "done", GAP, "evidence", "edit 1", "full_text", "indirect",
                             "S01", "Table 1", "改写后的发现", "不能直接测量", "done", "",
                             "save", self.out, "yes")
        self.assertIn("匹配 1 条", t)
        self.assertIn("已更新本次会话", t)
        d = self.saved("gap")
        self.assertEqual(d["evidence"][0]["finding"], "改写后的发现")
        self.assertEqual(d["evidence"][0]["kind"], "indirect")

    def test_decline_then_cancel_makes_no_directories(self):
        t = self.run_session("2", *SETUP, *PENDING, "done", GAP, "save", self.out,
                             "no", ":cancel", code=2)
        self.assertIn("没有写入项目文件", t)
        self.assertEqual(list(self.base.iterdir()), [])

    def test_eof_after_save_prompt_makes_no_files(self):
        self.run_session("2", *SETUP, *PENDING, "done", GAP, "save", self.out, code=2)
        self.assertEqual(list(self.base.iterdir()), [])

    def test_ambiguous_confirmation_cannot_save(self):
        t = self.run_session("2", *SETUP, *PENDING, "done", GAP, "save", self.out,
                             "y", ":cancel", code=2)
        self.assertIn("未确认，什么都没写", t)
        self.assertEqual(list(self.base.iterdir()), [])

    def test_never_overwrite_file_or_symlink(self):
        existing = self.base / "existing"
        existing.mkdir()
        sentinel = existing / "proposal.md"
        sentinel.write_text("KEEP")
        symlink = self.base / "link"
        symlink.symlink_to(existing, target_is_directory=True)
        t = self.run_session("2", *SETUP, *PENDING, "done", GAP, "save", existing, "save",
                             symlink, "save", self.out, "yes")
        self.assertEqual(t.count("目录已存在，不能覆盖"), 2)
        self.assertEqual(sentinel.read_text(), "KEEP")
        self.saved("gap")

    def test_correct_mode_then_restart_keeps_user_in_control(self):
        self.run_session("2", *SETUP, *PENDING, "done", GAP, "setup",
                         "1", "", "替换论断", "", "", "", "yes", *PENDING, "done", ":skip",
                         "save", self.out, "yes")
        d = self.saved("background")
        self.assertEqual(len(d["evidence"]), 1)
        self.assertEqual(d["questions"][0]["claim"], "替换论断")
        self.assertEqual(d["questions"][0]["gap"], "")

    def test_duplicate_or_reserved_fields_do_not_silently_continue(self):
        t = self.run_session("2", *SETUP, *PENDING, *PENDING, "done", ":skip", GAP,
                             "save", self.out, "yes")
        self.assertIn("这条观察已存在", t)
        self.assertEqual(len(self.saved("gap")["evidence"]), 1)

    def test_decline_new_scope_or_book_keeps_original_project(self):
        different = self.base / "new.bib"
        different.write_text("@misc{OTHER,title={Another publication}}", encoding="utf-8")
        t = self.run_session("3", *SETUP, *SUPPORT, "done", GAP, *AIM, "setup",
                             "", "", "", "", "另一套范围", different, "no", "full",
                             "save", self.out, "yes")
        self.assertIn("这个修改会重置 1 条证据", t)
        self.assertIn("已保留原问题、证据和计划", t)
        d = self.saved("proposal")
        self.assertEqual(d["scope"], SETUP[3])
        self.assertEqual(d["evidence"][0]["citekey"], "DEMO_A")
        self.assertEqual(d["aims"][0]["id"], "A1")

    def test_back_at_save_does_not_return_to_planning(self):
        t = self.run_session("3", *SETUP, *PENDING, "done", GAP, *AIM, "save", ":back",
                             "save", self.out, ":back", "full", "save", self.out, "yes")
        self.assertEqual(t.count("3 / 4"), 1)
        self.assertIn("拟开展的工作", t)
        self.saved("proposal")
