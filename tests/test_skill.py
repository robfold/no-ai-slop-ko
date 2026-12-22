"""스킬 파일 구조와 공개 문서의 경계를 검사한다."""
from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL_DIR = ROOT / "skills" / "no-ai-slop-ko"
SKILL = SKILL_DIR / "SKILL.md"
README = ROOT / "README.md"
PATTERNS = SKILL_DIR / "references" / "korean-patterns.md"
RESEARCH = SKILL_DIR / "references" / "research.md"
OVER_EDIT = SKILL_DIR / "references" / "over-edit-failures.md"
EVAL = SKILL_DIR / "eval.md"
SCRIPT = SKILL_DIR / "scripts" / "check_edit.py"

TEXT_SUFFIXES = {".md", ".py", ".json", ".yaml", ".yml", ".txt", ""}


def repo_text_files() -> list[Path]:
    files = []
    for path in ROOT.rglob("*"):
        if ".git" in path.parts or "__pycache__" in path.parts or not path.is_file():
            continue
        if path.suffix in TEXT_SUFFIXES:
            files.append(path)
    return files


class SkillStructureTest(unittest.TestCase):
    def test_frontmatter_is_discoverable(self):
        skill = SKILL.read_text(encoding="utf-8")
        self.assertTrue(skill.startswith("---\nname: no-ai-slop-ko\n"))
        self.assertIn("description:", skill.split("---")[1])

    def test_required_files_exist(self):
        for path in (PATTERNS, RESEARCH, OVER_EDIT, EVAL, SCRIPT):
            with self.subTest(path=path.name):
                self.assertTrue(path.exists())

    def test_patterns_keep_six_categories_and_do_not_fix_section(self):
        headings = re.findall(r"^## (\d)\. (.+)$", PATTERNS.read_text(encoding="utf-8"), re.M)
        self.assertEqual([n for n, _ in headings], ["1", "2", "3", "4", "5", "6", "7"])
        self.assertEqual(headings[-1][1], "고치지 말 것")

    def test_eval_links_over_edit_casebook(self):
        eval_text = EVAL.read_text(encoding="utf-8")
        self.assertIn("references/over-edit-failures.md", eval_text)
        casebook = OVER_EDIT.read_text(encoding="utf-8")
        self.assertIn("스크립트가 못 잡는 실패", casebook)
        self.assertIn("F01", casebook)
        self.assertIn("F15", casebook)

    def test_relative_links_resolve(self):
        for doc in (README, SKILL, PATTERNS, RESEARCH, OVER_EDIT, EVAL):
            text = doc.read_text(encoding="utf-8")
            for target in re.findall(r"\]\(([^)]+)\)", text):
                if target.startswith(("http://", "https://", "#")):
                    continue
                with self.subTest(doc=doc.name, target=target):
                    self.assertTrue((doc.parent / target).exists())


class PublicSurfaceTest(unittest.TestCase):
    def test_related_projects_match_current_stack(self):
        readme = README.read_text(encoding="utf-8")
        self.assertIn("규칙 73개", readme)
        self.assertNotIn("규칙 70개", readme)
        self.assertIn("STE-KO 10.3-10.5, 10.15-10.17", readme)

    def test_retired_and_hidden_names_are_absent(self):
        # 이 파일 자신에 걸리지 않게 이름을 나눠 쓴다.
        names = ("plain-" + "korean", "beam" + "onic")
        for path in repo_text_files():
            text = path.read_text(encoding="utf-8").lower()
            for name in names:
                with self.subTest(path=str(path.relative_to(ROOT)), name=name):
                    self.assertNotIn(name, text)

    def test_research_lists_sources(self):
        research = RESEARCH.read_text(encoding="utf-8")
        self.assertIn("## 출처", research)
        self.assertGreaterEqual(research.count("https://"), 5)


if __name__ == "__main__":
    unittest.main()
