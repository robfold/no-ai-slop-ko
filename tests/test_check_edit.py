"""편집 전후 대조 스크립트를 golden 사례로 검사한다."""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "skills" / "no-ai-slop-ko" / "scripts" / "check_edit.py"
CASES = json.loads((ROOT / "tests" / "golden" / "cases.json").read_text(encoding="utf-8"))
OVER_EDIT_CASES = json.loads((ROOT / "tests" / "golden" / "over_edit_cases.json").read_text(encoding="utf-8"))["cases"]

spec = importlib.util.spec_from_file_location("check_edit", SCRIPT)
check_edit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check_edit)


class GoldenCasesTest(unittest.TestCase):
    def test_cases_cover_bad_and_clean_edits(self):
        self.assertGreaterEqual(len(CASES), 8)
        self.assertTrue(any(c.get("exact") for c in CASES))
        self.assertTrue(any(c.get("must") for c in CASES))

    def test_golden_cases(self):
        for case in CASES:
            with self.subTest(case=case["id"]):
                kinds = {s["kind"] for s in check_edit.analyze(case["before"], case["after"])}
                if case.get("exact"):
                    self.assertEqual(kinds, set(), case["note"])
                    continue
                self.assertTrue(set(case["must"]) <= kinds, f"{case['note']}: {kinds}")
                self.assertFalse(set(case.get("must_not", [])) & kinds, f"{case['note']}: {kinds}")

    def test_identical_text_has_no_signal(self):
        for case in CASES:
            with self.subTest(case=case["id"]):
                self.assertEqual(check_edit.analyze(case["before"], case["before"]), [])


class RegisterClassificationTest(unittest.TestCase):
    def test_plain_nida_endings_are_not_hapsyo(self):
        for sentence in (
            "이번 결과는 확정안이 아니다.",
            "그는 팀의 신뢰를 지니다.",
            "매일 이 길로 다니다.",
        ):
            with self.subTest(sentence=sentence):
                self.assertEqual(check_edit._register(sentence), "plain")

    def test_true_hapsyo_nida_endings_stay_hapsyo(self):
        for sentence in (
            "검토를 부탁드립니다.",
            "이 문서는 확정안입니다.",
            "자료는 내일 공유드리겠습니다.",
            "이 문서는 확정안이 아닙니다.",
            "추가 확인이 필요합니다.",
            "매일 이 길로 다닙니다.",
        ):
            with self.subTest(sentence=sentence):
                self.assertEqual(check_edit._register(sentence), "hapsyo")

    def test_plain_anida_safe_edit_does_not_flag_register(self):
        before = "이번 배포에서 모든 테스트가 통과한 것은 아니다. 결제 모듈 테스트 두 건은 아직 실패 상태로 남아 있다."
        after = "이번 배포에서 모든 테스트가 통과하지는 않았다. 결제 모듈 테스트 두 건은 아직 실패 상태로 남아 있다."
        kinds = {s["kind"] for s in check_edit.analyze(before, after)}
        self.assertEqual(kinds, set())


class OverEditCasesTest(unittest.TestCase):
    def test_cases_cover_detected_and_blind_failures(self):
        self.assertEqual(len(OVER_EDIT_CASES), 15)
        self.assertTrue(any(c["slips_through"] for c in OVER_EDIT_CASES))
        self.assertTrue(any(not c["slips_through"] for c in OVER_EDIT_CASES))

    def test_safe_edits_have_no_signal(self):
        for case in OVER_EDIT_CASES:
            with self.subTest(case=case["id"]):
                kinds = {s["kind"] for s in check_edit.analyze(case["before"], case["safe"])}
                self.assertEqual(kinds, set(case["safe_signals"]), case["why"])

    def test_bad_edits_match_documented_signals(self):
        for case in OVER_EDIT_CASES:
            with self.subTest(case=case["id"]):
                kinds = {s["kind"] for s in check_edit.analyze(case["before"], case["bad"])}
                expected = set(case["bad_signals"])
                if case["slips_through"]:
                    self.assertEqual(kinds, set(), case["failure_type"])
                    self.assertEqual(expected, set())
                else:
                    self.assertTrue(expected, case["failure_type"])
                    self.assertTrue(expected <= kinds, f"{case['failure_type']}: {kinds}")


class CommandLineTest(unittest.TestCase):
    def run_cli(self, before: str, after: str, *extra: str) -> subprocess.CompletedProcess:
        with tempfile.TemporaryDirectory() as tmp:
            b, a = Path(tmp, "before.txt"), Path(tmp, "after.txt")
            b.write_text(before, encoding="utf-8")
            a.write_text(after, encoding="utf-8")
            return subprocess.run(
                [sys.executable, str(SCRIPT), str(b), str(a), *extra],
                capture_output=True, text=True, encoding="utf-8",
            )

    def test_exit_code_is_zero_without_signal(self):
        result = self.run_cli("일정은 3월 2일이다.", "일정은 3월 2일이다.")
        self.assertEqual(result.returncode, 0)
        self.assertIn("신호 없음", result.stdout)

    def test_exit_code_is_one_with_signal_and_json_parses(self):
        result = self.run_cli("줄일 수 있을 것으로 보인다.", "줄인다.", "--json")
        self.assertEqual(result.returncode, 1)
        kinds = {s["kind"] for s in json.loads(result.stdout)["signals"]}
        self.assertIn("hedge_drop", kinds)

    def test_text_output_says_it_is_not_a_verdict(self):
        result = self.run_cli("줄일 수 있을 것으로 보인다.", "줄인다.")
        self.assertIn("판정이 아니다", result.stdout)

    def test_missing_file_exits_two(self):
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "/nonexistent/a.txt", "/nonexistent/b.txt"],
            capture_output=True, text=True, encoding="utf-8",
        )
        self.assertEqual(result.returncode, 2)


if __name__ == "__main__":
    unittest.main()
