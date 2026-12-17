"""Offline examples only; no external literature or database."""
import json
import tempfile
import unittest
from pathlib import Path

from scripts import research
from scripts.bibliography import parse_bib

ROOT = Path(__file__).resolve().parents[1]


class Evidence(unittest.TestCase):
    def setUp(self):
        self.data = json.loads((ROOT / "examples/project.json").read_text(encoding="utf-8"))
        self.refs = research.bibliography(ROOT / "examples/demo.bib")
        self.rows = self.data["evidence"]
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dest = Path(folder.name) / "briefs"

    def run_all(self):
        return research.export(self.data, self.refs, research.MODES, self.dest)

    def test_report_vs_study_and_counterexample(self):
        self.assertEqual(self.run_all(), 6)
        summary = json.loads((self.dest / "evidence-map.json").read_text(encoding="utf-8"))["summary"]
        self.assertEqual(len(summary["Q1"]["reports"]), 3)
        self.assertEqual(summary["Q1"]["studies"], ["S01", "S02"])
        self.assertEqual(summary["Q1"]["by_kind"]["supports"], ["S01"])
        self.assertIn("分歧", summary["Q1"]["status"])
        self.assertIn("间接", summary["Q2"]["status"])
        self.assertEqual(summary["Q2"]["pending_reports"], ["DEMO_D"])
        self.assertEqual(summary["Q2"]["direct_studies"], [])
        for mode in research.MODES:
            output = (self.dest / (mode + ".md")).read_text(encoding="utf-8")
            self.assertIn("合成示例", output)
            self.assertIn("p. 6, Fig. 3", output)
            self.assertEqual("拟开展" in output, mode in ("proposal", "grant"))
            self.assertEqual("待填写" in output, mode == "grant")

    def test_nonexclusive_directions_count_the_same_study_once(self):
        self.rows[2]["study"] = "S01"
        s = research.summarize(["Q1"], self.rows)["Q1"]
        self.assertEqual(s["direct_studies"], ["S01"])
        self.assertIn("分歧", s["status"])

    def test_pending_not_published_as_fact(self):
        self.rows[-1]["finding"] = "NEVER_EMIT_THIS"
        self.run_all()
        for p in self.dest.iterdir():
            self.assertNotIn("NEVER_EMIT_THIS", p.read_text(encoding="utf-8"))

    def test_never_overwrite(self):
        self.run_all()
        with self.assertRaises(FileExistsError):
            self.run_all()

    def test_unknown_key_and_abstract_cannot_be_direct(self):
        for key, val in [("citekey", "UNKNOWN"), ("access", "abstract"), ("locator", ""),
                         ("study", None), ("kind", "support"), ("limit", " ")]:
            with self.subTest(field=key):
                old = self.rows[0][key]
                self.rows[0][key] = val
                with self.assertRaises(ValueError):
                    self.run_all()
                self.assertFalse(self.dest.exists())
                self.rows[0][key] = old

    def test_duplicate_observation(self):
        self.rows.append(self.rows[0].copy())
        with self.assertRaisesRegex(ValueError, "duplicate observation"):
            self.run_all()

    def test_duplicate_doi(self):
        for r in list(self.refs.values())[:2]:
            r["doi"] = "10.0000/example"
        with self.assertRaisesRegex(ValueError, "share a DOI"):
            self.run_all()

    def test_require_gap_before_aim(self):
        self.data["questions"][0]["gap"] = ""
        with self.assertRaisesRegex(ValueError, "explicit gap"):
            self.run_all()

    def test_criterion_requires_aim_and_call(self):
        c = self.data["funding"]["criteria"][0]
        c["aim"] = "missing"
        with self.assertRaisesRegex(ValueError, "unknown aim"):
            self.run_all()
        self.data["funding"] = None
        with self.assertRaisesRegex(ValueError, "funding"):
            self.run_all()

    def test_review_only_does_not_guess_aims_or_novelty(self):
        starter = research.starter(self.refs, "Test", "Claim", "Demo scope")
        research.export(starter, self.refs, ["review"], self.dest)
        text = (self.dest / "review.md").read_text(encoding="utf-8")
        self.assertIn("未编码可用全文证据", text)
        self.assertNotIn("拟开展的工作", text)

    def test_key_reassignment_requires_manual_recheck(self):
        starter = research.starter(self.refs, "Test", "Claim", "Demo scope")
        self.refs["DEMO_A"]["title"] = "Different paper"
        with self.assertRaisesRegex(ValueError, "source changed"):
            research.export(starter, self.refs, ["gap"], self.dest)

    def test_demo_marker_cannot_be_dropped(self):
        del self.data["demo"]
        with self.assertRaisesRegex(ValueError, "demo"):
            self.run_all()

    def test_nested_biblatex_fields_and_private_notes(self):
        p = self.dest.parent / "project.bib"
        p.write_text('\ufeff  @article(A,\n note = {doi = {WRONG}},\n title = {沉降 {MRI} | samples},\n'
                     '  date = {2020-05}, doi = "https://doi.org/10.0000/Test",\n'
                     '  file = {private.pdf}, journaltitle = {Journal})\n', encoding="utf-8")
        ref = research.bibliography(p)["A"]
        self.assertEqual(ref, {"title": "沉降 MRI | samples", "year": "2020", "doi": "10.0000/test"})
        self.assertNotIn("private.pdf", str(ref))

    def test_bad_or_duplicate_bib(self):
        p = self.dest.parent / "source.bib"
        for content in ["@misc{a, title={open}", "@misc{a,title={A}}\n@misc{a,title={B}}",
                        "@misc{a,title={A} # {B}}"]:
            p.write_text(content, encoding="utf-8")
            with self.assertRaises(ValueError):
                parse_bib(p)

    def test_duplicate_json_keys(self):
        with self.assertRaisesRegex(ValueError, "duplicate JSON"):
            json.loads('{"id": 2, "id": 1}', object_pairs_hook=research.unique_keys)

    def test_matrix_tracks_unassessed_without_conflating_pending(self):
        matrix = research.study_matrix(["Q1", "Q2"], self.rows)
        self.assertEqual(matrix["S01"]["Q1"], ["supports"])
        self.assertEqual(matrix["S01"]["Q2"], [])
        self.assertEqual(matrix["S03"]["Q2"], ["indirect"])
        self.assertNotIn("", matrix)
        self.rows[2]["study"] = "S01"
        self.assertEqual(research.study_matrix(["Q1"], self.rows)["S01"]["Q1"],
                         ["supports", "challenges"])

    def test_review_works_while_grant_unfinished(self):
        self.data["funding"] = {"call": "draft"}
        self.data["aims"] = [{}]
        self.assertEqual(research.export(self.data, self.refs, ["review"], self.dest), 2)

    def test_real_project_source_guard(self):
        refs = {"Example2025": {"title": "Illustrative only", "year": "2025", "doi": ""}}
        starter = research.starter(refs, "Title", "A claim", "Scope")
        research.validate(starter, refs, ["background"])
        del starter["evidence"][0]["source_id"]
        with self.assertRaisesRegex(ValueError, "source_id"):
            research.validate(starter, refs, ["background"])

    def test_cli_init_then_export_and_guard_against_reuse(self):
        import subprocess
        import sys
        bib = self.dest.parent / "refs.bib"
        project = self.dest.parent / "project.json"
        bib.write_text("@misc{key1,title={One source},year={2026}}", encoding="utf-8")
        cmd = [sys.executable, "-B", research.__file__, "--bib", str(bib)]
        init = cmd + ["--init", str(project), "--title", "Study", "--claim", "Example", "--scope", "Demo"]
        subprocess.run(init, capture_output=True, check=True)
        starter = project.read_bytes()
        self.assertNotEqual(subprocess.run(init, capture_output=True).returncode, 0)
        self.assertEqual(starter, project.read_bytes())
        subprocess.run(cmd + ["--project", str(project), "--mode", "gap", "--out-dir", str(self.dest)],
                       capture_output=True, check=True)
        summary = json.loads((self.dest / "evidence-map.json").read_text(encoding="utf-8"))["summary"]
        self.assertEqual(summary["Q1"]["pending_reports"], ["key1"])
        self.assertFalse(summary["Q1"]["studies"])
