#!/usr/bin/env python3
"""Тесты assets/check_docs.py на unittest: флаги --adr, --rotate, --move-stage и обычный запуск на шаблонах assets/.

Запуск: python3 -m unittest discover -s <каталог-скилла>/tests
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
ASSETS_DIR = SKILL_DIR / "assets"

ADR_FIXTURE = """# ADR 0002 — fixture

- Дата: 2026-12-23
- Статус: действует

## Решения

| Вопрос | Вариант | Причина |
|---|---|---|
| Q4. С поправками | A: исходное решение Q4 | причина |
| Q5. Без поправок | B: исходное решение Q5 | причина |

## Поправки

| Дата | Вопрос | Новое решение | Причина |
|---|---|---|---|
| 2026-12-29 | Q4 | поправка 2 | причина |
| 2026-12-26 | Q4 | поправка 1 | причина |

## Последствия

- текст
"""

JOURNAL_HEADER = """# Журнал сессий

| Дата | Сессия | Что сделано | Проверка |
|------|--------|-------------|----------|
"""


def load_check_docs():
    """Импортирует assets/check_docs.py по пути; модуль регистрируется в sys.modules для dataclass."""
    spec = importlib.util.spec_from_file_location("check_docs", ASSETS_DIR / "check_docs.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def journal_rows(month: str, count: int) -> list[str]:
    """Возвращает count строк журнала одного месяца с неубывающими датами; 600 строк превышают порог 61 440 байт."""
    rows: list[str] = []
    per_day = 20
    for index in range(count):
        day = 30 - index // per_day
        rows.append(f"| {month}-{day:02d} | Сессия {index % per_day + 1:02d} | {'запись ' * 10}{index:04d} | проверка |")
    return rows


class CheckDocsTestCase(unittest.TestCase):
    """Временный каталог, импорт скрипта по пути, перехват stdout."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)
        self.agent_dir = self.root / "agent"
        self.cd = load_check_docs()

    def run_main(self, *argv: str) -> tuple[int, list[str]]:
        """Возвращает код выхода и строки stdout вызова main(argv); номера строк заменены на N."""
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = self.cd.main(list(argv))
        return code, [re.sub(r"строка \d+", "строка N", line) for line in buffer.getvalue().splitlines()]

    def build_agent_from_templates(self) -> None:
        """Создаёт свежий agent/ из шаблонов assets/."""
        (self.agent_dir / "adr").mkdir(parents=True)
        (self.agent_dir / "scripts").mkdir()
        for name in ("PLAN.md", "PROGRESS.md", "JOURNAL.md", "ARCHIVE.md", "BACKLOG.md", "CONTEXT.md", "DOMAIN.md"):
            shutil.copyfile(ASSETS_DIR / name, self.agent_dir / name)
        shutil.copyfile(ASSETS_DIR / "adr" / "README.md", self.agent_dir / "adr" / "README.md")
        shutil.copyfile(ASSETS_DIR / "check_docs.py", self.agent_dir / "scripts" / "check_docs.py")


class AdrFlagTests(CheckDocsTestCase):
    """Флаг --adr: вопрос без поправок, с двумя поправками, отсутствующий вопрос."""

    def setUp(self):
        super().setUp()
        (self.agent_dir / "adr").mkdir(parents=True)
        (self.agent_dir / "adr" / "0002-fixture.md").write_text(ADR_FIXTURE, encoding="utf-8")

    def test_question_without_amendments(self):
        code, lines = self.run_main("--root", str(self.root), "--adr", "ADR-0002/Q5")
        self.assertEqual(code, 0)
        self.assertEqual(lines, ["agent/adr/0002-fixture.md", "Q5", "  Решение (строка N): B: исходное решение Q5 — действующая"])

    def test_question_with_two_amendments_sorted_by_date(self):
        code, lines = self.run_main("--root", str(self.root), "--adr", "ADR-0002/Q4")
        self.assertEqual(code, 0)
        self.assertEqual(
            lines,
            [
                "agent/adr/0002-fixture.md",
                "Q4",
                "  Решение (строка N): A: исходное решение Q4",
                "  Поправка 2026-12-26 (строка N): поправка 1",
                "  Поправка 2026-12-29 (строка N): поправка 2 — действующая",
            ],
        )

    def test_missing_question(self):
        code, lines = self.run_main("--root", str(self.root), "--adr", "ADR-0002/Q7")
        self.assertEqual(code, 1)
        self.assertEqual(lines, ["agent/adr/0002-fixture.md", "вопрос Q7 отсутствует в ADR-0002 (0002-fixture.md)"])


class RotateFlagTests(CheckDocsTestCase):
    """Флаг --rotate: перенос предыдущих месяцев, отсутствие превышения, один месяц в журнале."""

    def write_journal(self, *blocks: list[str]) -> Path:
        """Записывает JOURNAL.md из заголовка и блоков строк; возвращает путь."""
        journal_path = self.agent_dir / "JOURNAL.md"
        journal_path.write_text(JOURNAL_HEADER + "\n".join(line for block in blocks for line in block) + "\n", encoding="utf-8")
        return journal_path

    def test_rotate_moves_previous_months(self):
        self.build_agent_from_templates()
        journal_path = self.write_journal(journal_rows("2026-12", 3), journal_rows("2026-11", 600))
        code, lines = self.run_main("--root", str(self.root), "--rotate")
        self.assertEqual(code, 0)
        self.assertTrue(lines[0].startswith("ротация JOURNAL.md: "), lines[0])
        self.assertIn("agent/journal/2026-11.md — 600", lines[0])
        self.assertEqual(lines[1], "OK")
        remaining = [line for line in journal_path.read_text(encoding="utf-8").splitlines() if line.startswith("| 2026-")]
        self.assertEqual([line[:12] for line in remaining], ["| 2026-12-30"] * 3)
        month_file = self.agent_dir / "journal" / "2026-11.md"
        moved = month_file.read_text(encoding="utf-8").splitlines()
        self.assertEqual(moved[:4], ["# Журнал сессий — 2026-11", "", "| Дата | Сессия | Что сделано | Проверка |", "|------|--------|-------------|----------|"])
        self.assertEqual(len(moved), 4 + 600)
        self.assertTrue(all(line.startswith("| 2026-11-") for line in moved[4:]))

    def test_rotate_not_required_below_limit(self):
        self.build_agent_from_templates()
        journal_path = self.write_journal(journal_rows("2026-12", 3))
        size = journal_path.stat().st_size
        code, lines = self.run_main("--root", str(self.root), "--rotate")
        self.assertEqual(code, 0)
        self.assertEqual(lines, [f"ротация не требуется: JOURNAL.md — {size} байт, порог 61440 не превышен", "OK"])
        self.assertFalse((self.agent_dir / "journal").exists())

    def test_rotate_single_month_above_limit(self):
        self.build_agent_from_templates()
        self.write_journal(journal_rows("2026-12", 600))
        code, lines = self.run_main("--root", str(self.root), "--rotate")
        self.assertEqual(code, 0)
        self.assertTrue(lines[0].startswith("ротация не требуется: в JOURNAL.md один месяц (2026-12)"), lines[0])
        self.assertEqual(lines[1], "OK")
        self.assertFalse((self.agent_dir / "journal").exists())


class MoveStageFlagTests(CheckDocsTestCase):
    """Флаг --move-stage: перенос выполненного и отменённого этапа, отказы до изменения файлов."""

    PLAN_STAGE = """## Этап 1 — Первый этап

Цель: проверить перенос.

- 1.1 Задача один — проверка: нет.

Проверка: нет.

Критерий приёмки: перенесено.
"""

    def write_stage_files(
        self,
        *,
        status: str = "в работе",
        task_line: str = "- [x] 1.1 (2026-12-28)",
        plan_stage: str | None = PLAN_STAGE,
        archive_extra: str = "",
    ) -> None:
        """Создаёт agent/ из шаблонов и добавляет этап 1 в PLAN.md, PROGRESS.md и при необходимости в ARCHIVE.md."""
        self.build_agent_from_templates()
        plan = (ASSETS_DIR / "PLAN.md").read_text(encoding="utf-8")
        if plan_stage is not None:
            plan = plan.rstrip("\n") + "\n\n" + plan_stage
        (self.agent_dir / "PLAN.md").write_text(plan, encoding="utf-8")
        progress = (ASSETS_DIR / "PROGRESS.md").read_text(encoding="utf-8")
        progress = progress.replace("- Текущий этап: нет активных этапов.", "- Текущий этап: этап 1 — Первый этап.")
        progress = progress.replace(
            "- Следующий шаг: создать этап в `agent/PLAN.md` и задачи в `agent/PROGRESS.md`.",
            "- Следующий шаг: задача 1.1.",
        )
        progress = progress.replace(
            "|------|--------|-------------|-----------------|",
            f"|------|--------|-------------|-----------------|\n| 1 — Первый этап | {status} | 2026-12-28 | |",
        )
        block = f"### Этап 1 — Первый этап\n\n{task_line}\n\n"
        progress = progress.replace("## Журнал сессий", block + "## Журнал сессий")
        (self.agent_dir / "PROGRESS.md").write_text(progress, encoding="utf-8")
        if archive_extra:
            archive = (ASSETS_DIR / "ARCHIVE.md").read_text(encoding="utf-8")
            (self.agent_dir / "ARCHIVE.md").write_text(archive.rstrip("\n") + "\n\n" + archive_extra, encoding="utf-8")

    def snapshot(self) -> dict[str, str]:
        """Возвращает содержимое PLAN.md, PROGRESS.md и ARCHIVE.md для проверки «файлы не изменены»."""
        return {name: (self.agent_dir / name).read_text(encoding="utf-8") for name in ("PLAN.md", "PROGRESS.md", "ARCHIVE.md")}

    def test_move_stage_completed(self):
        self.write_stage_files(task_line="- [x] 1.1 (2026-12-28)")
        code, lines = self.run_main("--root", str(self.root), "--move-stage", "1", "--date", "2026-12-29")
        self.assertEqual(code, 0)
        self.assertEqual(lines, ["этап 1 перенесён: PLAN.md → ARCHIVE.md; статус выполнен, дата завершения 2026-12-29", "OK"])
        plan = (self.agent_dir / "PLAN.md").read_text(encoding="utf-8")
        archive = (self.agent_dir / "ARCHIVE.md").read_text(encoding="utf-8")
        progress = (self.agent_dir / "PROGRESS.md").read_text(encoding="utf-8")
        self.assertIn("## Этап 1 — Первый этап", plan)
        self.assertNotIn("Цель: проверить перенос.", plan)
        self.assertIn("## Этап 1 — Первый этап\n\nЦель: проверить перенос.", archive)
        self.assertIn("- 1.1 Задача один — проверка: нет.", archive)
        self.assertIn("| 1 — Первый этап | выполнен | 2026-12-28 | 2026-12-29 |", progress)
        self.assertNotIn("### Этап 1", progress)
        self.assertNotIn("- [x] 1.1", progress)
        self.assertIn("- Текущий этап: нет активных этапов.", progress)

    def test_move_stage_cancelled_with_open_tasks(self):
        self.write_stage_files(task_line="- [ ] 1.1")
        code, lines = self.run_main("--root", str(self.root), "--move-stage", "1", "--date", "2026-12-29", "--cancelled")
        self.assertEqual(code, 0)
        self.assertEqual(lines, ["этап 1 перенесён: PLAN.md → ARCHIVE.md; статус отменён, дата завершения 2026-12-29", "OK"])
        progress = (self.agent_dir / "PROGRESS.md").read_text(encoding="utf-8")
        self.assertIn("| 1 — Первый этап | отменён | 2026-12-28 | 2026-12-29 |", progress)
        self.assertNotIn("### Этап 1", progress)

    def test_move_stage_refuses_open_tasks(self):
        self.write_stage_files(task_line="- [ ] 1.1")
        before = self.snapshot()
        code, lines = self.run_main("--root", str(self.root), "--move-stage", "1", "--date", "2026-12-29")
        self.assertEqual(code, 1)
        self.assertEqual(lines, ["у этапа 1 есть открытые задачи: 1.1; завершение невозможно (отмена — --cancelled)"])
        self.assertEqual(self.snapshot(), before)

    def test_move_stage_refuses_missing_in_plan(self):
        self.write_stage_files(plan_stage=None)
        before = self.snapshot()
        code, lines = self.run_main("--root", str(self.root), "--move-stage", "1", "--date", "2026-12-29")
        self.assertEqual(code, 1)
        self.assertEqual(lines, ["этап 1 не найден в PLAN.md"])
        self.assertEqual(self.snapshot(), before)

    def test_move_stage_refuses_already_in_archive(self):
        self.write_stage_files(archive_extra="## Этап 1 — Первый этап\n\n- 1.1 Задача один.")
        before = self.snapshot()
        code, lines = self.run_main("--root", str(self.root), "--move-stage", "1", "--date", "2026-12-29")
        self.assertEqual(code, 1)
        self.assertEqual(lines, ["этап 1 уже есть в ARCHIVE.md"])
        self.assertEqual(self.snapshot(), before)

    def test_move_stage_refuses_closed_status(self):
        self.write_stage_files(status="выполнен")
        before = self.snapshot()
        code, lines = self.run_main("--root", str(self.root), "--move-stage", "1", "--date", "2026-12-29")
        self.assertEqual(code, 1)
        self.assertEqual(lines, ["этап 1 имеет статус выполнен; перенос допустим только для не начат или в работе"])
        self.assertEqual(self.snapshot(), before)

    def test_move_stage_refuses_invalid_date(self):
        self.write_stage_files()
        before = self.snapshot()
        code, lines = self.run_main("--root", str(self.root), "--move-stage", "1", "--date", "2026-13-99")
        self.assertEqual(code, 1)
        self.assertEqual(lines, ["некорректная дата --date '2026-13-99'; ожидается YYYY-MM-DD"])
        self.assertEqual(self.snapshot(), before)


class OptionalFilesTests(CheckDocsTestCase):
    """Проверки CONTEXT.md и DOMAIN.md: отсутствие файлов, структура, ошибки."""

    def test_optional_files_absent(self):
        self.build_agent_from_templates()
        (self.agent_dir / "CONTEXT.md").unlink()
        (self.agent_dir / "DOMAIN.md").unlink()
        code, lines = self.run_main("--root", str(self.root))
        self.assertEqual((code, lines), (0, ["OK"]))

    def test_context_empty_definition(self):
        self.build_agent_from_templates()
        (self.agent_dir / "CONTEXT.md").write_text(
            "# Глоссарий\n\n## Область\n\n### Термин\n- Определение:\n- _Avoid_: синоним\n",
            encoding="utf-8",
        )
        code, lines = self.run_main("--root", str(self.root))
        self.assertEqual(code, 1)
        self.assertEqual(
            lines,
            [
                "agent/CONTEXT.md:6: пустое значение в строке «- Определение:» у термина «Термин»",
                "Ошибок: 1",
            ],
        )

    def test_context_missing_term(self):
        self.build_agent_from_templates()
        (self.agent_dir / "CONTEXT.md").write_text("# Глоссарий\n\n## Область\n", encoding="utf-8")
        code, lines = self.run_main("--root", str(self.root))
        self.assertEqual(code, 1)
        self.assertEqual(lines, ["agent/CONTEXT.md:3: в разделе «Область» нет терминов", "Ошибок: 1"])

    def test_context_missing_fields(self):
        self.build_agent_from_templates()
        (self.agent_dir / "CONTEXT.md").write_text("# Глоссарий\n\n## Область\n\n### Термин\n", encoding="utf-8")
        code, lines = self.run_main("--root", str(self.root))
        self.assertEqual(code, 1)
        self.assertEqual(
            lines,
            [
                "agent/CONTEXT.md:5: у термина «Термин» нет строки «- Определение:»",
                "agent/CONTEXT.md:5: у термина «Термин» нет строки «- _Avoid_:»",
                "Ошибок: 2",
            ],
        )

    def test_domain_invalid_structure(self):
        self.build_agent_from_templates()
        (self.agent_dir / "DOMAIN.md").write_text(
            "# Доменные документы\n\n## Источники\n\n- `agent/CONTEXT.md` — термины.\n\n## Правила\n\n1. Одно правило.\n",
            encoding="utf-8",
        )
        code, lines = self.run_main("--root", str(self.root))
        self.assertEqual(code, 1)
        self.assertEqual(
            lines,
            [
                "agent/DOMAIN.md:3: в разделе «## Источники» нет пункта с путём «agent/adr/»",
                "agent/DOMAIN.md:3: в разделе «## Источники» нет пункта с путём «agent/specs/»",
                "agent/DOMAIN.md:7: в разделе «## Правила» меньше двух пунктов списка (1)",
                "Ошибок: 3",
            ],
        )


class AgentsTableTests(CheckDocsTestCase):
    """Проверка путей таблицы «Read before changing» в AGENTS.md."""

    def write_agents(self, content: str) -> None:
        (self.root / "AGENTS.md").write_text(content, encoding="utf-8")

    def test_valid_table(self):
        self.build_agent_from_templates()
        (self.agent_dir / "specs").mkdir()
        self.write_agents(
            "## Workflow\n\n### Read before changing\n\n| Change area | Read first |\n|---|---|\n| Документы | `agent/PLAN.md`, `agent/specs/` |\n"
        )
        code, lines = self.run_main("--root", str(self.root))
        self.assertEqual((code, lines), (0, ["OK"]))

    def test_missing_path(self):
        self.build_agent_from_templates()
        self.write_agents(
            "## Workflow\n\n### Read before changing\n\n| Change area | Read first |\n|---|---|\n| Документы | `agent/PLAN.md`, `agent/missing.md` |\n"
        )
        code, lines = self.run_main("--root", str(self.root))
        self.assertEqual(code, 1)
        self.assertEqual(lines, ["AGENTS.md:7: путь «agent/missing.md» не найден относительно корня репозитория", "Ошибок: 1"])

    def test_bad_header(self):
        self.build_agent_from_templates()
        self.write_agents(
            "## Workflow\n\n### Read before changing\n\n| Область | Документы |\n|---|---|\n| Документы | `agent/PLAN.md` |\n"
        )
        code, lines = self.run_main("--root", str(self.root))
        self.assertEqual(code, 1)
        self.assertEqual(
            lines,
            [
                "AGENTS.md:5: таблица «Read before changing» должна иметь колонки «Change area» и «Read first»",
                "Ошибок: 1",
            ],
        )

    def test_paths_require_backticks(self):
        self.build_agent_from_templates()
        self.write_agents(
            "## Workflow\n\n### Read before changing\n\n| Change area | Read first |\n|---|---|\n| Документы | agent/PLAN.md |\n"
        )
        code, lines = self.run_main("--root", str(self.root))
        self.assertEqual(code, 1)
        self.assertEqual(
            lines,
            [
                "AGENTS.md:7: в ячейке «Read first» текст вне обратных кавычек: 'agent/PLAN.md'",
                "AGENTS.md:7: в ячейке «Read first» нет путей в обратных кавычках",
                "Ошибок: 2",
            ],
        )

    def test_no_table_skipped(self):
        self.build_agent_from_templates()
        self.write_agents("## Workflow\n\n- правило\n")
        code, lines = self.run_main("--root", str(self.root))
        self.assertEqual((code, lines), (0, ["OK"]))


class TemplatesRunTests(CheckDocsTestCase):
    """Обычный запуск без ошибок на свежем agent/, собранном из шаблонов assets/."""

    def test_templates_validate(self):
        self.build_agent_from_templates()
        code, lines = self.run_main("--root", str(self.root))
        self.assertEqual((code, lines), (0, ["OK"]))


if __name__ == "__main__":
    unittest.main()
