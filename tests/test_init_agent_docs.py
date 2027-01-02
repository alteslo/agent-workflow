#!/usr/bin/env python3
"""Тесты scripts/init_agent_docs.py на unittest: создание структуры, CONTEXT.md, DOMAIN.md, AGENTS.md, --dry-run, --sync-scripts.

Запуск: python3 -m unittest discover -s <каталог-скилла>/tests
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
ASSETS_DIR = SKILL_DIR / "assets"
SCRIPT_PATH = SKILL_DIR / "scripts" / "init_agent_docs.py"


def load_init_agent_docs():
    """Импортирует scripts/init_agent_docs.py по пути; модуль регистрируется в sys.modules."""
    spec = importlib.util.spec_from_file_location("init_agent_docs", SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class InitAgentDocsTestCase(unittest.TestCase):
    """Временный корень проекта, импорт скрипта по пути, перехват stdout."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.root, True)
        self.agent_dir = self.root / "agent"
        self.init = load_init_agent_docs()

    def run_main(self, *argv: str) -> tuple[int, list[str]]:
        """Возвращает код выхода и строки stdout вызова main(argv)."""
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = self.init.main(list(argv))
        return code, buffer.getvalue().splitlines()

    def init_fresh(self, *extra: str) -> tuple[int, list[str]]:
        """Запускает инициализацию в пустом корне с --yes и дополнительными аргументами."""
        return self.run_main("--root", str(self.root), "--yes", *extra)


class StructureCreationTests(InitAgentDocsTestCase):
    """Создание файлов структуры, CONTEXT.md и отсутствие DOMAIN.md."""

    def test_creates_structure_and_context_not_domain(self):
        self.assertTrue((ASSETS_DIR / "DOMAIN.md").is_file())
        code, lines = self.init_fresh()
        self.assertEqual(code, 0)
        for name in ("PLAN.md", "PROGRESS.md", "JOURNAL.md", "ARCHIVE.md", "BACKLOG.md"):
            self.assertEqual((self.agent_dir / name).read_bytes(), (ASSETS_DIR / name).read_bytes(), name)
        self.assertEqual((self.agent_dir / "CONTEXT.md").read_bytes(), (ASSETS_DIR / "CONTEXT.md").read_bytes())
        self.assertEqual(
            (self.agent_dir / "adr" / "README.md").read_bytes(), (ASSETS_DIR / "adr" / "README.md").read_bytes()
        )
        self.assertEqual(
            (self.agent_dir / "scripts" / "check_docs.py").read_bytes(), (ASSETS_DIR / "check_docs.py").read_bytes()
        )
        self.assertTrue((self.agent_dir / "specs").is_dir())
        self.assertFalse((self.agent_dir / "DOMAIN.md").exists())
        self.assertIn(f"создан: {self.agent_dir / 'CONTEXT.md'}", lines)
        self.assertFalse(any("DOMAIN.md" in line for line in lines))

    def test_skips_existing_context(self):
        self.agent_dir.mkdir()
        context = self.agent_dir / "CONTEXT.md"
        context.write_text("# Глоссарий\n\nсвой текст\n", encoding="utf-8")
        code, lines = self.init_fresh()
        self.assertEqual(code, 0)
        self.assertEqual(context.read_text(encoding="utf-8"), "# Глоссарий\n\nсвой текст\n")
        self.assertIn(f"пропуск: {context} уже существует", lines)

    def test_dry_run_does_not_create_context(self):
        code, lines = self.init_fresh("--dry-run")
        self.assertEqual(code, 0)
        self.assertFalse(self.agent_dir.exists())
        self.assertIn(f"будет создан: {self.agent_dir / 'CONTEXT.md'}", lines)
        self.assertIn(f"будет создан каталог: {self.agent_dir / 'specs'}", lines)
        self.assertFalse(any("DOMAIN.md" in line for line in lines))


class AgentsMdTests(InitAgentDocsTestCase):
    """Создание и обновление AGENTS.md."""

    def expected_agents(self) -> str:
        return (
            (ASSETS_DIR / "AGENTS.md").read_text(encoding="utf-8").rstrip("\n")
            + "\n\n"
            + (ASSETS_DIR / "AGENTS-workflow-section.md").read_text(encoding="utf-8").strip()
            + "\n"
        )

    def test_creates_agents_md(self):
        code, lines = self.init_fresh()
        self.assertEqual(code, 0)
        agents = self.root / "AGENTS.md"
        self.assertEqual(agents.read_text(encoding="utf-8"), self.expected_agents())
        self.assertIn(f"создан: {agents}", lines)

    def test_appends_workflow_section_with_yes(self):
        agents = self.root / "AGENTS.md"
        agents.write_text("# Проект\n\n- правило\n", encoding="utf-8")
        code, lines = self.init_fresh()
        self.assertEqual(code, 0)
        section = (ASSETS_DIR / "AGENTS-workflow-section.md").read_text(encoding="utf-8").strip()
        self.assertEqual(agents.read_text(encoding="utf-8"), "# Проект\n\n- правило\n\n" + section + "\n")
        self.assertIn(f"обновлён: {agents}", lines)

    def test_skips_agents_md_with_workflow(self):
        agents = self.root / "AGENTS.md"
        agents.write_text(self.expected_agents(), encoding="utf-8")
        code, lines = self.init_fresh()
        self.assertEqual(code, 0)
        self.assertEqual(agents.read_text(encoding="utf-8"), self.expected_agents())
        self.assertIn(f"пропуск: {agents} уже содержит раздел Workflow", lines)

    def test_dry_run_does_not_change_agents_md(self):
        agents = self.root / "AGENTS.md"
        agents.write_text("# Проект\n", encoding="utf-8")
        code, lines = self.init_fresh("--dry-run")
        self.assertEqual(code, 0)
        self.assertEqual(agents.read_text(encoding="utf-8"), "# Проект\n")
        self.assertIn("dry-run: AGENTS.md не изменён", lines)


class SyncScriptsTests(InitAgentDocsTestCase):
    """Сверка agent/scripts/check_docs.py с assets/check_docs.py."""

    def test_reports_mismatch_without_sync_scripts(self):
        self.init_fresh()
        target = self.agent_dir / "scripts" / "check_docs.py"
        target.write_text("# изменённый текст\n", encoding="utf-8")
        code, lines = self.init_fresh()
        self.assertEqual(code, 0)
        self.assertEqual(target.read_text(encoding="utf-8"), "# изменённый текст\n")
        self.assertIn(
            f"расхождение: {target} отличается от assets/check_docs.py; для обновления запустите с --sync-scripts",
            lines,
        )

    def test_sync_scripts_updates_copy(self):
        self.init_fresh()
        target = self.agent_dir / "scripts" / "check_docs.py"
        target.write_text("# изменённый текст\n", encoding="utf-8")
        code, lines = self.init_fresh("--sync-scripts")
        self.assertEqual(code, 0)
        self.assertEqual(target.read_bytes(), (ASSETS_DIR / "check_docs.py").read_bytes())
        self.assertIn(f"обновлён: {target}", lines)


if __name__ == "__main__":
    unittest.main()
