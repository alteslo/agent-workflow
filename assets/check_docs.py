#!/usr/bin/env python3
"""Валидатор документов каталога agent/.

Проверяет инварианты PLAN.md, PROGRESS.md, ARCHIVE.md, JOURNAL.md, journal/ и BACKLOG.md, а также ADR,
необязательные CONTEXT.md и DOMAIN.md и пути таблицы «Read before changing» в AGENTS.md.
Флаг --adr печатает исходное решение и поправки по вопросам ADR без проверки документов.
Флаг --rotate до проверки переносит строки предыдущих месяцев JOURNAL.md в journal/YYYY-MM.md при превышении порога.
Флаг --move-stage переносит блок этапа PLAN.md → ARCHIVE.md, обновляет PROGRESS.md и выполняет проверку документов.
Скрипт использует только стандартную библиотеку и переносится копированием в другой проект;
имена файлов, словарь статусов, заголовки и колонки таблиц задаются константами ниже,
пути — аргументами CLI.

Владельцы фактов: PROGRESS.md — состояние (статусы этапов и даты, «Текущий этап», «Следующий шаг»,
строки задач только активных этапов); JOURNAL.md — история (даты выполнения, результаты проверки);
PLAN.md — замысел активных этапов; ARCHIVE.md — замысел закрытых этапов.

Запуск:
    python3 agent/scripts/check_docs.py
    python3 agent/scripts/check_docs.py --root /path/to/project --agent-dir agent
    python3 agent/scripts/check_docs.py --adr ADR-0002/Q4,Q12
    python3 agent/scripts/check_docs.py --rotate
    python3 agent/scripts/check_docs.py --move-stage 15 --date 2026-12-29
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path

# --- Константы проекта (меняются при переносе в другой проект) ---

PLAN_FILE = "PLAN.md"
PROGRESS_FILE = "PROGRESS.md"
ARCHIVE_FILE = "ARCHIVE.md"
JOURNAL_FILE = "JOURNAL.md"
JOURNAL_DIR = "journal"
BACKLOG_FILE = "BACKLOG.md"
CONTEXT_FILE = "CONTEXT.md"
DOMAIN_FILE = "DOMAIN.md"
AGENTS_FILE = "AGENTS.md"
ADR_DIR = "adr"
ADR_README = "README.md"

STAGE_STATUSES = ("не начат", "в работе", "выполнен", "отменён")
ACTIVE_STATUSES = ("не начат", "в работе")
CLOSED_STATUSES = ("выполнен", "отменён")
ADR_STATUSES = ("действует", "заменён")

CURRENT_STAGE_FIELD = "- Текущий этап:"
NEXT_STEP_FIELD = "- Следующий шаг:"

STAGES_TABLE_HEADING = "## Статусы этапов"
STAGES_TABLE_HEADER = "| Этап |"
CONSEQUENCES_HEADING = "## Последствия"
BACKLOG_COLUMNS = ("источник", "описание", "приоритет", "связь с этапом")

CONTEXT_TITLE = "# Глоссарий"
DOMAIN_TITLE = "# Доменные документы"
CONTEXT_DEFINITION_PREFIX = "- Определение:"
CONTEXT_AVOID_PREFIX = "- _Avoid_:"
DOMAIN_SOURCES_HEADING = "## Источники"
DOMAIN_RULES_HEADING = "## Правила"
DOMAIN_SOURCES = ("agent/CONTEXT.md", "agent/adr/", "agent/specs/")
AGENTS_TABLE_HEADING = "### Read before changing"
AGENTS_TABLE_COLUMNS = ("Change area", "Read first")

JOURNAL_LIMIT_FROM_FIELD = "- Лимит ячеек с:"
JOURNAL_COLUMNS = ("Дата", "Сессия", "Что сделано", "Проверка")
JOURNAL_CELL_LIMIT = 300
JOURNAL_SIZE_LIMIT = 61_440
JOURNAL_MONTH_TITLE = "# Журнал сессий — "

# Регулярные выражения форматов.

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
DATE_SEARCH_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
STAGE_ROW_RE = re.compile(r"^\|\s*(\d+)\s*—\s*(?P<name>[^|]*?)\s*\|\s*(?P<status>[^|]*?)\s*\|\s*(?P<start>[^|]*?)\s*\|\s*(?P<end>[^|]*?)\s*\|$")
STAGE_HEADER_RE = re.compile(r"^##\s+Этап\s+(\d+)\s+—\s+(?P<title>.+?)\s*$")
STAGE_NOTE_RE = re.compile(r"\((?P<note>[^()]*)\)\s*$")
PROGRESS_STAGE_RE = re.compile(r"^###\s+Этап\s+(\d+)\s+—")
CURRENT_STAGE_ITEM_RE = re.compile(r"этап\s+(\d+)")
PLAN_TASK_RE = re.compile(r"^-\s+(\d+)\.(\d+)\s+")
PROGRESS_TASK_RE = re.compile(r"^-\s+\[(?P<mark>[ x])\]\s+(?P<stage>\d+)\.(?P<task>\d+)(?P<rest>.*)$")
PROGRESS_DONE_RE = re.compile(r"^ \((?P<date>\d{4}-\d{2}-\d{2})\)(?P<tail>.*)$")
ARCHIVE_TASK_RE = re.compile(r"^-\s+(\d+)\.(\d+)\s+")
ARCHIVE_TASK_DATE_RE = re.compile(r"^-\s+\d+\.\d+\s+\(\d{4}-\d{2}-\d{2}\)")
JOURNAL_ROW_RE = re.compile(r"^\|\s*(\d{4}-\d{2}-\d{2})\s*\|")
JOURNAL_FILE_RE = re.compile(r"^(\d{4}-\d{2})\.md$")
JOURNAL_CELL_SPLIT_RE = re.compile(r"(?<!\\)\|")
ADR_README_ROW_RE = re.compile(r"^\|\s*ADR-(\d{4})\s*\|.*\|\s*(?P<status>[^|]*?)\s*\|\s*$")
ADR_STATUS_FIELD_RE = re.compile(r"^-\s+Статус:\s*(?P<value>.+?)\s*$")
ADR_LINK_RE = re.compile(r"ADR-(\d{4})/((?:Q\d+(?:[–-]Q\d+)?)(?:,\s*Q\d+(?:[–-]Q\d+)?)*)")
Q_ITEM_RE = re.compile(r"Q(\d+)(?:[–-]Q(\d+))?")
ADR_FILE_RE = re.compile(r"^(\d{4})-.+\.md$")
ADR_QUESTION_RE = re.compile(r"\bQ(\d+)\b")
ADR_DECISIONS_HEADING = "## Решения"
ADR_AMENDMENT_HEADINGS = ("## Поправки", "## Дополнения")
ADR_DECISION_ROW_RE = re.compile(r"^Q(\d+)\b")
LIST_ITEM_RE = re.compile(r"^(?:[-*+]|\d+\.)\s+(.*)$")
BACKTICK_RE = re.compile(r"`([^`]*)`")
TABLE_SEPARATOR_CELL_RE = re.compile(r"^:?-{3,}:?$")

# --- Вспомогательные структуры и функции ---


@dataclass(frozen=True)
class Error:
    """Ошибка проверки."""

    path: Path
    line: int
    message: str

    def format(self, root: Path) -> str:
        """Возвращает строку ошибки в формате path:line: message."""
        try:
            shown = self.path.relative_to(root)
        except ValueError:
            shown = self.path
        if self.line > 0:
            return f"{shown}:{self.line}: {self.message}"
        return f"{shown}: {self.message}"


@dataclass(frozen=True)
class JournalRow:
    """Строка журнала: путь, номер строки, дата и ячейки."""

    path: Path
    line: int
    date: str
    cells: tuple[str, ...]


@dataclass
class AdrQuestion:
    """Вопрос ADR: исходное решение (номер строки, текст) и поправки (дата, номер строки, текст)."""

    decision: tuple[int, str] | None
    amendments: list[tuple[str, int, str]]


def read_lines(path: Path, errors: list[Error]) -> list[str]:
    """Читает файл построчно; при отсутствии добавляет ошибку."""
    if not path.is_file():
        errors.append(Error(path, 0, "файл не найден"))
        return []
    return path.read_text(encoding="utf-8").splitlines()


def show_path(path: Path, root: Path) -> Path:
    """Возвращает путь относительно root, если он внутри root, иначе абсолютный."""
    try:
        return path.relative_to(root)
    except ValueError:
        return path


def is_valid_date(value: str) -> bool:
    """Проверяет формат и корректность даты YYYY-MM-DD."""
    if not DATE_RE.match(value):
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def stage_of(key: str) -> int:
    """Возвращает номер этапа по идентификатору задачи 'N.M'."""
    return int(key.split(".")[0])


def format_stages(stages: set[int]) -> str:
    """Возвращает отсортированный список номеров этапов через запятую."""
    return ", ".join(str(stage) for stage in sorted(stages)) or "—"


def note_marks_stage(note: str) -> bool:
    """Признак пометки статуса или даты в заголовке этапа."""
    return any(status in note for status in STAGE_STATUSES) or DATE_SEARCH_RE.search(note) is not None


def parse_stage_headers(lines: list[str], path: Path, file_label: str, errors: list[Error]) -> dict[int, tuple[int, str]]:
    """Возвращает этапы PLAN.md или ARCHIVE.md: номер -> (строка, заголовок); пометка статуса — ошибка."""
    stages: dict[int, tuple[int, str]] = {}
    for number, line in enumerate(lines, start=1):
        match = STAGE_HEADER_RE.match(line)
        if not match:
            continue
        stage = int(match.group(1))
        title = match.group("title")
        note = STAGE_NOTE_RE.search(title)
        if note and note_marks_stage(note.group("note")):
            errors.append(Error(path, number, f"пометка статуса или даты в заголовке этапа {stage} ({file_label}); статус и даты хранятся в {PROGRESS_FILE}"))
        if stage in stages:
            errors.append(Error(path, number, f"этап {stage} повторяется в {file_label}"))
        stages[stage] = (number, title)
    return stages


def parse_plan_tasks(lines: list[str]) -> dict[str, int]:
    """Возвращает задачи PLAN.md: 'N.M' -> номер строки."""
    tasks: dict[str, int] = {}
    for number, line in enumerate(lines, start=1):
        match = PLAN_TASK_RE.match(line)
        if match:
            tasks[f"{match.group(1)}.{match.group(2)}"] = number
    return tasks


def parse_progress_stage_headers(lines: list[str]) -> dict[int, int]:
    """Возвращает заголовки блоков задач PROGRESS.md: номер этапа -> номер строки."""
    headers: dict[int, int] = {}
    for number, line in enumerate(lines, start=1):
        match = PROGRESS_STAGE_RE.match(line)
        if match:
            headers[int(match.group(1))] = number
    return headers


def parse_progress_tasks(lines: list[str], errors: list[Error], path: Path) -> dict[str, tuple[int, str, str, str]]:
    """Возвращает задачи PROGRESS.md: 'N.M' -> (строка, отметка, дата, текст после даты или номера)."""
    tasks: dict[str, tuple[int, str, str, str]] = {}
    for number, line in enumerate(lines, start=1):
        match = PROGRESS_TASK_RE.match(line)
        if not match:
            continue
        key = f"{match.group('stage')}.{match.group('task')}"
        if key in tasks:
            errors.append(Error(path, number, f"задача {key} повторяется"))
        mark = match.group("mark")
        rest = match.group("rest")
        task_date = ""
        tail = rest.strip()
        if mark == "x":
            done = PROGRESS_DONE_RE.match(rest)
            if not done:
                errors.append(Error(path, number, f"у задачи {key} нет даты выполнения"))
            else:
                task_date = done.group("date")
                if not is_valid_date(task_date):
                    errors.append(Error(path, number, f"у задачи {key} некорректная дата {task_date}"))
                tail = done.group("tail").strip().lstrip("—-").strip()
        tasks[key] = (number, mark, task_date, tail)
    return tasks


def parse_archive_tasks(lines: list[str], errors: list[Error], path: Path) -> dict[str, int]:
    """Возвращает задачи ARCHIVE.md: 'N.M' -> номер строки; дата в строке задачи — ошибка."""
    tasks: dict[str, int] = {}
    for number, line in enumerate(lines, start=1):
        match = ARCHIVE_TASK_RE.match(line)
        if not match:
            continue
        key = f"{match.group(1)}.{match.group(2)}"
        if ARCHIVE_TASK_DATE_RE.match(line):
            errors.append(Error(path, number, f"дата в строке задачи {key}; даты выполнения хранятся в {JOURNAL_FILE}"))
        if key in tasks:
            errors.append(Error(path, number, f"задача {key} повторяется в архиве"))
        tasks[key] = number
    return tasks


def parse_progress_statuses(lines: list[str], errors: list[Error], path: Path) -> dict[int, tuple[int, str, str, str]]:
    """Возвращает статусы этапов PROGRESS.md: номер -> (строка, статус, начало, завершение)."""
    statuses: dict[int, tuple[int, str, str, str]] = {}
    in_table = False
    found_table = False
    for number, line in enumerate(lines, start=1):
        if line.strip() == STAGES_TABLE_HEADING:
            in_table = True
            continue
        if in_table and line.startswith("## "):
            break
        if not in_table:
            continue
        if line.strip().startswith(STAGES_TABLE_HEADER):
            found_table = True
            continue
        match = STAGE_ROW_RE.match(line)
        if not match:
            continue
        stage = int(match.group(1))
        status = match.group("status").strip()
        start = match.group("start").strip()
        end = match.group("end").strip()
        if status not in STAGE_STATUSES:
            errors.append(Error(path, number, f"неизвестный статус этапа {stage}: {status!r}"))
        if stage in statuses:
            errors.append(Error(path, number, f"этап {stage} повторяется в таблице статусов"))
        statuses[stage] = (number, status, start, end)
    if not found_table:
        errors.append(Error(path, 0, "не найдена таблица статусов этапов"))
    return statuses


def split_journal_cells(line: str) -> list[str]:
    """Разбивает строку таблицы журнала по незэкранированным «|»; «\\|» заменяется на «|»."""
    parts = JOURNAL_CELL_SPLIT_RE.split(line.strip())
    if parts and not parts[0].strip():
        parts = parts[1:]
    if parts and not parts[-1].strip():
        parts = parts[:-1]
    return [part.strip().replace("\\|", "|") for part in parts]


def parse_journal_rows(lines: list[str], path: Path, errors: list[Error]) -> list[JournalRow]:
    """Возвращает строки журнала с датой и четырьмя ячейками."""
    rows: list[JournalRow] = []
    for number, line in enumerate(lines, start=1):
        match = JOURNAL_ROW_RE.match(line)
        if not match:
            continue
        value = match.group(1)
        if not is_valid_date(value):
            errors.append(Error(path, number, f"некорректная дата {value}"))
            continue
        cells = split_journal_cells(line)
        if len(cells) != len(JOURNAL_COLUMNS):
            errors.append(Error(path, number, f"в строке журнала {len(cells)} ячеек вместо {len(JOURNAL_COLUMNS)}; «|» внутри ячейки экранируется как «\\|»"))
            continue
        rows.append(JournalRow(path, number, value, tuple(cells)))
    return rows


def find_journal_limit_from(lines: list[str], path: Path, errors: list[Error]) -> str | None:
    """Возвращает дату из поля «- Лимит ячеек с:» или None, если поля нет."""
    limit_from: str | None = None
    for number, line in enumerate(lines, start=1):
        if not line.startswith(JOURNAL_LIMIT_FROM_FIELD):
            continue
        value = line[len(JOURNAL_LIMIT_FROM_FIELD) :].strip()
        if limit_from is not None:
            errors.append(Error(path, number, f"поле «{JOURNAL_LIMIT_FROM_FIELD}» повторяется"))
        if not is_valid_date(value):
            errors.append(Error(path, number, f"некорректная дата в поле «{JOURNAL_LIMIT_FROM_FIELD}»: {value}"))
            continue
        limit_from = value
    return limit_from


# --- Проверки ---


def check_required_fields(lines: list[str], path: Path, errors: list[Error]) -> None:
    """Проверяет поля «Текущий этап» и «Следующий шаг» в PROGRESS.md."""
    for field in (CURRENT_STAGE_FIELD, NEXT_STEP_FIELD):
        found = False
        for number, line in enumerate(lines, start=1):
            if line.startswith(field):
                found = True
                if not line[len(field) :].strip():
                    errors.append(Error(path, number, f"пустое поле {field}"))
                break
        if not found:
            errors.append(Error(path, 0, f"не найдено поле {field}"))


def check_current_stage(lines: list[str], statuses: dict[int, tuple[int, str, str, str]], path: Path, errors: list[Error]) -> None:
    """Проверяет, что «Текущий этап» перечисляет только активные этапы."""
    for number, line in enumerate(lines, start=1):
        if not line.startswith(CURRENT_STAGE_FIELD):
            continue
        listed = {int(item) for item in CURRENT_STAGE_ITEM_RE.findall(line)}
        active = {stage for stage, (_line, status, _start, _end) in statuses.items() if status in ACTIVE_STATUSES}
        if listed != active:
            errors.append(Error(path, number, f"«Текущий этап» должен перечислять только активные этапы ({format_stages(active)}); указано: {format_stages(listed)}"))
        return


def check_stage_table(statuses: dict[int, tuple[int, str, str, str]], path: Path, errors: list[Error]) -> None:
    """Проверяет даты начала и завершения в таблице статусов."""
    for stage, (line, status, start, end) in statuses.items():
        if status == "в работе" and not start:
            errors.append(Error(path, line, f"у этапа {stage} в работе нет даты начала"))
        if status in CLOSED_STATUSES and not end:
            errors.append(Error(path, line, f"у этапа {stage} ({status}) нет даты завершения"))
        if status == "не начат" and (start or end):
            errors.append(Error(path, line, f"у этапа {stage} (не начат) указаны даты"))
        for value in (start, end):
            if value and not is_valid_date(value):
                errors.append(Error(path, line, f"у этапа {stage} некорректная дата {value}"))


def check_stages_consistency(
    plan_stages: dict[int, tuple[int, str]],
    progress_statuses: dict[int, tuple[int, str, str, str]],
    plan_path: Path,
    progress_path: Path,
    errors: list[Error],
) -> None:
    """Сверяет наличие этапов между PLAN.md и PROGRESS.md; статус хранится только в PROGRESS.md."""
    for stage, (plan_line, _title) in plan_stages.items():
        if stage not in progress_statuses:
            errors.append(Error(plan_path, plan_line, f"этап {stage} отсутствует в таблице статусов {PROGRESS_FILE}"))
    for stage, (progress_line, _status, _start, _end) in progress_statuses.items():
        if stage not in plan_stages:
            errors.append(Error(progress_path, progress_line, f"этап {stage} отсутствует в {PLAN_FILE}"))


def check_tasks(
    plan_tasks: dict[str, int],
    progress_tasks: dict[str, tuple[int, str, str, str]],
    progress_stage_headers: dict[int, int],
    archive_stages: dict[int, tuple[int, str]],
    archive_tasks: dict[str, int],
    progress_statuses: dict[int, tuple[int, str, str, str]],
    plan_path: Path,
    progress_path: Path,
    archive_path: Path,
    errors: list[Error],
) -> None:
    """Сверяет задачи и блоки этапов PLAN.md, PROGRESS.md и ARCHIVE.md."""

    def status_of(stage: int) -> str:
        return progress_statuses.get(stage, (0, "", "", ""))[1]

    for key, plan_line in plan_tasks.items():
        stage = stage_of(key)
        if key not in progress_tasks:
            errors.append(Error(plan_path, plan_line, f"задача {key} отсутствует в {PROGRESS_FILE}"))
        status = status_of(stage)
        if status in CLOSED_STATUSES:
            errors.append(Error(plan_path, plan_line, f"задача {key} относится к этапу {stage} со статусом {status}; блок закрытого этапа хранится в {ARCHIVE_FILE}"))

    for key, (progress_line, mark, _date, tail) in progress_tasks.items():
        stage = stage_of(key)
        status = status_of(stage)
        if status in ACTIVE_STATUSES:
            if key not in plan_tasks:
                errors.append(Error(progress_path, progress_line, f"задача {key} отсутствует в {PLAN_FILE}"))
            if tail:
                what = "даты" if mark == "x" else "номера"
                errors.append(Error(progress_path, progress_line, f"строка задачи {key} содержит текст после {what}; результат проверки хранится в {JOURNAL_FILE}"))
        if status in CLOSED_STATUSES:
            errors.append(Error(progress_path, progress_line, f"строка задачи {key} закрытого этапа {stage} ({status}); блок этапа удаляется из {PROGRESS_FILE} при закрытии"))
            if key not in archive_tasks:
                errors.append(Error(progress_path, progress_line, f"задача {key} этапа {stage} отсутствует в {ARCHIVE_FILE}"))

    for stage, header_line in progress_stage_headers.items():
        status = status_of(stage)
        if status in CLOSED_STATUSES:
            errors.append(Error(progress_path, header_line, f"заголовок «### Этап {stage}» закрытого этапа ({status}); блок этапа удаляется из {PROGRESS_FILE} при закрытии"))

    for key, archive_line in archive_tasks.items():
        stage = stage_of(key)
        status = status_of(stage)
        if not status:
            errors.append(Error(archive_path, archive_line, f"этап {stage} задачи {key} отсутствует в таблице статусов {PROGRESS_FILE}"))
        elif status in ACTIVE_STATUSES:
            errors.append(Error(archive_path, archive_line, f"задача {key} относится к активному этапу {stage} ({status}); архив только для этапов со статусом {' или '.join(CLOSED_STATUSES)}"))

    for stage, (progress_line, status, _start, _end) in progress_statuses.items():
        if status not in CLOSED_STATUSES:
            continue
        if stage not in archive_stages:
            errors.append(Error(progress_path, progress_line, f"этап {stage} ({status}) отсутствует в {ARCHIVE_FILE}"))
        elif status == "выполнен" and not any(key.startswith(f"{stage}.") for key in archive_tasks):
            errors.append(Error(archive_path, archive_stages[stage][0], f"у этапа {stage} (выполнен) нет задач в {ARCHIVE_FILE}"))

    for stage, (line, _title) in archive_stages.items():
        if stage not in progress_statuses:
            errors.append(Error(archive_path, line, f"этап {stage} отсутствует в таблице статусов {PROGRESS_FILE}"))


def check_journal_order(rows: list[JournalRow], errors: list[Error]) -> None:
    """Проверяет, что даты в файле журнала не возрастают."""
    previous: str | None = None
    for row in rows:
        if previous is not None and row.date > previous:
            errors.append(Error(row.path, row.line, f"дата {row.date} больше предыдущей {previous}; записи должны идти от нового к старому"))
        previous = row.date


def check_journal_cells(rows: list[JournalRow], limit_from: str | None, errors: list[Error]) -> None:
    """Проверяет длину ячеек строк с датой не раньше limit_from (все строки, если поле отсутствует)."""
    for row in rows:
        if limit_from is not None and row.date < limit_from:
            continue
        for column, cell in zip(JOURNAL_COLUMNS[1:], row.cells[1:], strict=True):
            if len(cell) > JOURNAL_CELL_LIMIT:
                errors.append(Error(row.path, row.line, f"ячейка «{column}» длиннее {JOURNAL_CELL_LIMIT} символов ({len(cell)}); строка от {row.date}"))


def check_journal_size(path: Path, rows: list[JournalRow], errors: list[Error]) -> None:
    """Проверяет порог ротации: размер JOURNAL.md при наличии строк предыдущих месяцев."""
    if not path.is_file():
        return
    size = path.stat().st_size
    months = {row.date[:7] for row in rows}
    if size > JOURNAL_SIZE_LIMIT and len(months) > 1:
        errors.append(Error(path, 0, f"{JOURNAL_FILE} превышает {JOURNAL_SIZE_LIMIT} байт ({size}) и содержит строки предыдущих месяцев; выполните ротацию"))


def read_rotated_journal(journal_dir: Path, limit_from: str | None, errors: list[Error]) -> list[JournalRow]:
    """Возвращает строки journal/YYYY-MM.md; проверяет имя файла, месяц дат, порядок и ячейки."""
    rows: list[JournalRow] = []
    if not journal_dir.is_dir():
        return rows
    for path in sorted(journal_dir.iterdir()):
        if not path.is_file():
            continue
        match = JOURNAL_FILE_RE.match(path.name)
        if not match or not is_valid_date(f"{match.group(1)}-01"):
            errors.append(Error(path, 0, f"имя файла в {JOURNAL_DIR}/ должно быть YYYY-MM.md"))
            continue
        month = match.group(1)
        file_rows = parse_journal_rows(read_lines(path, errors), path, errors)
        for row in file_rows:
            if not row.date.startswith(f"{month}-"):
                errors.append(Error(path, row.line, f"дата {row.date} не относится к месяцу в имени файла {path.name}"))
        check_journal_order(file_rows, errors)
        check_journal_cells(file_rows, limit_from, errors)
        rows.extend(file_rows)
    return rows


def check_journal(agent_dir: Path, progress_lines: list[str], progress_path: Path, errors: list[Error]) -> list[JournalRow]:
    """Проверяет JOURNAL.md и journal/; возвращает все строки журнала для сверки с PROGRESS.md."""
    journal_path = agent_dir / JOURNAL_FILE
    if not any(JOURNAL_FILE in line for line in progress_lines):
        errors.append(Error(progress_path, 0, f"нет ссылки на {JOURNAL_FILE}"))
    lines = read_lines(journal_path, errors)
    limit_from = find_journal_limit_from(lines, journal_path, errors)
    rows = parse_journal_rows(lines, journal_path, errors)
    check_journal_order(rows, errors)
    check_journal_cells(rows, limit_from, errors)
    check_journal_size(journal_path, rows, errors)
    rows.extend(read_rotated_journal(agent_dir / JOURNAL_DIR, limit_from, errors))
    return rows


def rotate_journal(agent_dir: Path, root: Path) -> bool:
    """Переносит строки месяцев, кроме последнего, из JOURNAL.md в journal/YYYY-MM.md при превышении порога; печатает результат.

    Returns:
        True — строки перенесены; False — ротация не требуется или файл отсутствует.
    """
    journal_path = agent_dir / JOURNAL_FILE
    if not journal_path.is_file():
        print(f"{JOURNAL_FILE} не найден: ротация не выполнена")
        return False
    size = journal_path.stat().st_size
    lines = journal_path.read_text(encoding="utf-8").splitlines()
    months = {match.group(1)[:7] for line in lines if (match := JOURNAL_ROW_RE.match(line))}
    if size <= JOURNAL_SIZE_LIMIT:
        print(f"ротация не требуется: {JOURNAL_FILE} — {size} байт, порог {JOURNAL_SIZE_LIMIT} не превышен")
        return False
    if len(months) <= 1:
        print(f"ротация не требуется: в {JOURNAL_FILE} один месяц ({next(iter(months), 'нет строк')}) — {size} байт, переносить нечего")
        return False
    last_month = max(months)
    keep: list[str] = []
    moved: dict[str, list[str]] = {}
    for line in lines:
        match = JOURNAL_ROW_RE.match(line)
        if match and match.group(1)[:7] != last_month:
            moved.setdefault(match.group(1)[:7], []).append(line)
        else:
            keep.append(line)
    journal_dir = agent_dir / JOURNAL_DIR
    journal_dir.mkdir(exist_ok=True)
    header = ("| " + " | ".join(JOURNAL_COLUMNS) + " |", "|" + "|".join("-" * (len(column) + 2) for column in JOURNAL_COLUMNS) + "|")
    report: list[str] = []
    for month, month_lines in sorted(moved.items(), reverse=True):
        target = journal_dir / f"{month}.md"
        existing = [line for line in target.read_text(encoding="utf-8").splitlines() if JOURNAL_ROW_RE.match(line)] if target.is_file() else []
        rows = sorted(existing + month_lines, key=lambda line: JOURNAL_ROW_RE.match(line).group(1), reverse=True)
        target.write_text("\n".join([JOURNAL_MONTH_TITLE + month, "", *header, *rows]) + "\n", encoding="utf-8")
        report.append(f"{show_path(target, root)} — {len(month_lines)}")
    journal_path.write_text("\n".join(keep) + "\n", encoding="utf-8")
    print(f"ротация {JOURNAL_FILE}: {size} → {journal_path.stat().st_size} байт; перенесено строк: {', '.join(report)}")
    return True


def move_stage(agent_dir: Path, stage: int, end_date: str, cancelled: bool) -> bool:
    """Переносит блок этапа PLAN.md → ARCHIVE.md, обновляет PROGRESS.md; печатает результат или причину отказа.

    Returns:
        True — этап перенесён; False — отказ, файлы не изменены.
    """
    if not is_valid_date(end_date):
        print(f"некорректная дата --date {end_date!r}; ожидается YYYY-MM-DD")
        return False
    plan_path = agent_dir / PLAN_FILE
    progress_path = agent_dir / PROGRESS_FILE
    archive_path = agent_dir / ARCHIVE_FILE
    for path in (plan_path, progress_path, archive_path):
        if not path.is_file():
            print(f"{path.name} не найден: перенос не выполнен")
            return False

    plan_lines = plan_path.read_text(encoding="utf-8").splitlines()
    archive_lines = archive_path.read_text(encoding="utf-8").splitlines()
    progress_lines = progress_path.read_text(encoding="utf-8").splitlines()

    header_index = None
    for index, line in enumerate(plan_lines):
        match = STAGE_HEADER_RE.match(line)
        if match and int(match.group(1)) == stage:
            header_index = index
            break
    if header_index is None:
        print(f"этап {stage} не найден в {PLAN_FILE}")
        return False
    if any((match := STAGE_HEADER_RE.match(line)) and int(match.group(1)) == stage for line in archive_lines):
        print(f"этап {stage} уже есть в {ARCHIVE_FILE}")
        return False

    statuses = parse_progress_statuses(progress_lines, [], progress_path)
    if stage not in statuses:
        print(f"этап {stage} отсутствует в таблице статусов {PROGRESS_FILE}")
        return False
    status = statuses[stage][1]
    if status not in ACTIVE_STATUSES:
        print(f"этап {stage} имеет статус {status}; перенос допустим только для {' или '.join(ACTIVE_STATUSES)}")
        return False

    block_end = next((index for index in range(header_index + 1, len(plan_lines)) if plan_lines[index].startswith("## ")), len(plan_lines))
    block_lines = plan_lines[header_index:block_end]
    while block_lines and not block_lines[-1].strip():
        block_lines.pop()
    plan_task_keys = [f"{match.group(1)}.{match.group(2)}" for line in block_lines if (match := PLAN_TASK_RE.match(line))]
    progress_task_marks = {
        f"{match.group('stage')}.{match.group('task')}": match.group("mark") for line in progress_lines if (match := PROGRESS_TASK_RE.match(line)) and int(match.group("stage")) == stage
    }
    if not cancelled:
        open_tasks = [key for key, mark in progress_task_marks.items() if mark == " "]
        if open_tasks:
            print(f"у этапа {stage} есть открытые задачи: {', '.join(sorted(open_tasks))}; завершение невозможно (отмена — --cancelled)")
            return False
        if not plan_task_keys:
            print(f"у этапа {stage} нет задач в {PLAN_FILE}")
            return False
        for key in plan_task_keys:
            if key not in progress_task_marks:
                print(f"задача {key} отсутствует в {PROGRESS_FILE}")
                return False

    new_status = "отменён" if cancelled else "выполнен"
    header_line = plan_lines[header_index]
    remaining = plan_lines[block_end:]
    new_plan_lines = plan_lines[:header_index] + [header_line]
    if remaining:
        new_plan_lines += [""] + remaining
    plan_path.write_text("\n".join(new_plan_lines) + "\n", encoding="utf-8")

    while archive_lines and not archive_lines[-1].strip():
        archive_lines.pop()
    archive_path.write_text("\n".join(archive_lines + ["", *block_lines]) + "\n", encoding="utf-8")

    filtered: list[str] = []
    for line in progress_lines:
        stage_match = PROGRESS_STAGE_RE.match(line)
        task_match = PROGRESS_TASK_RE.match(line)
        if (stage_match and int(stage_match.group(1)) == stage) or (task_match and int(task_match.group("stage")) == stage):
            continue
        if not line and filtered and not filtered[-1]:
            continue
        filtered.append(line)
    statuses_after: dict[int, tuple[str, str]] = {}
    updated: list[str] = []
    for line in filtered:
        row = STAGE_ROW_RE.match(line)
        if row and int(row.group(1)) == stage:
            name = row.group("name").strip()
            start = row.group("start").strip()
            line = f"| {stage} — {name} | {new_status} | {start} | {end_date} |"
        row = STAGE_ROW_RE.match(line)
        if row:
            statuses_after[int(row.group(1))] = (row.group("status").strip(), row.group("name").strip())
        updated.append(line)
    active = sorted((number, name) for number, (item_status, name) in statuses_after.items() if item_status in ACTIVE_STATUSES)
    current = "; ".join(f"этап {number} — {name}" for number, name in active) or "нет активных этапов"
    updated = [f"{CURRENT_STAGE_FIELD} {current}." if line.startswith(CURRENT_STAGE_FIELD) else line for line in updated]
    progress_path.write_text("\n".join(updated) + "\n", encoding="utf-8")
    print(f"этап {stage} перенесён: {PLAN_FILE} → {ARCHIVE_FILE}; статус {new_status}, дата завершения {end_date}")
    return True


def check_task_journal_links(
    progress_tasks: dict[str, tuple[int, str, str, str]],
    progress_statuses: dict[int, tuple[int, str, str, str]],
    journal_rows: list[JournalRow],
    progress_path: Path,
    errors: list[Error],
) -> None:
    """Проверяет, что каждая [x] N.M (дата) активного этапа имеет строку журнала с тем же номером и датой."""
    for key, (line, mark, task_date, _tail) in progress_tasks.items():
        if mark != "x":
            continue
        if progress_statuses.get(stage_of(key), (0, "", "", ""))[1] not in ACTIVE_STATUSES:
            continue
        pattern = re.compile(rf"(?<![\d.]){re.escape(key)}(?!\d)")
        if not any(row.date == task_date and pattern.search(row.cells[1]) for row in journal_rows):
            errors.append(Error(progress_path, line, f"нет строки {JOURNAL_FILE} с задачей {key} и датой {task_date}; ячейка «Сессия» должна содержать номер задачи"))


def check_adr_files(
    adr_dir: Path,
    errors: list[Error],
) -> dict[int, str]:
    """Проверяет ADR: поля «Статус» и «Последствия», состав в README.md."""
    readme_path = adr_dir / ADR_README
    readme_lines = read_lines(readme_path, errors)
    readme_statuses: dict[int, tuple[int, str]] = {}
    for number, line in enumerate(readme_lines, start=1):
        match = ADR_README_ROW_RE.match(line)
        if not match:
            continue
        adr_number = int(match.group(1))
        status = match.group("status").strip()
        if not status.startswith(ADR_STATUSES):
            errors.append(Error(readme_path, number, f"неизвестный статус ADR-{adr_number:04d}: {status!r}"))
        readme_statuses[adr_number] = (number, status)

    files: dict[int, Path] = {}
    if adr_dir.is_dir():
        for path in sorted(adr_dir.glob("*.md")):
            match = ADR_FILE_RE.match(path.name)
            if match:
                files[int(match.group(1))] = path
    for adr_number, path in files.items():
        lines = read_lines(path, errors)
        status_value = ""
        has_consequences = False
        for number, line in enumerate(lines, start=1):
            status_match = ADR_STATUS_FIELD_RE.match(line)
            if status_match:
                status_value = status_match.group("value").strip()
                if not status_value.startswith(ADR_STATUSES):
                    errors.append(Error(path, number, f"неизвестный статус ADR: {status_value!r}"))
            if line.strip() == CONSEQUENCES_HEADING:
                has_consequences = True
        if not status_value:
            errors.append(Error(path, 0, "нет поля «- Статус:»"))
        if not has_consequences:
            errors.append(Error(path, 0, "нет раздела «## Последствия»"))
        if adr_number not in readme_statuses:
            errors.append(Error(readme_path, 0, f"ADR-{adr_number:04d} отсутствует в таблице состава"))
        elif status_value:
            readme_status = readme_statuses[adr_number][1]
            if status_value.split()[0] != readme_status.split()[0]:
                errors.append(
                    Error(
                        readme_path,
                        readme_statuses[adr_number][0],
                        f"статус ADR-{adr_number:04d} в README ({readme_status}) не совпадает со статусом в файле ({status_value})",
                    )
                )
    for adr_number, (readme_line, _status) in readme_statuses.items():
        if adr_number not in files:
            errors.append(Error(readme_path, readme_line, f"ADR-{adr_number:04d} не найден файлом в {adr_dir.name}/"))
    return {number: path.name for number, path in files.items()}


def check_adr_links(
    agent_dir: Path,
    adr_files: dict[int, str],
    adr_dir: Path,
    errors: list[Error],
) -> None:
    """Проверяет ссылки ADR-000N/Qn во всех Markdown-файлах agent/."""
    adr_questions: dict[int, set[int]] = {}
    for adr_number, file_name in adr_files.items():
        path = adr_dir / file_name
        text = path.read_text(encoding="utf-8")
        adr_questions[adr_number] = {int(match) for match in ADR_QUESTION_RE.findall(text)}

    for path in sorted(agent_dir.rglob("*.md")):
        lines = path.read_text(encoding="utf-8").splitlines()
        for number, line in enumerate(lines, start=1):
            for link in ADR_LINK_RE.finditer(line):
                adr_number = int(link.group(1))
                if adr_number not in adr_files:
                    errors.append(Error(path, number, f"ссылка {link.group(0)}: файл ADR-{adr_number:04d} не найден"))
                    continue
                for item in Q_ITEM_RE.finditer(link.group(2)):
                    start = int(item.group(1))
                    end = int(item.group(2)) if item.group(2) else start
                    for question in range(start, end + 1):
                        if question not in adr_questions.get(adr_number, set()):
                            errors.append(Error(path, number, f"ссылка {link.group(0)}: вопрос Q{question} отсутствует в ADR-{adr_number:04d}"))


def parse_adr_questions(lines: list[str]) -> dict[int, AdrQuestion]:
    """Возвращает вопросы ADR: строку «Решения» и строки «Поправок»/«Дополнений»; поправки отсортированы по дате."""
    questions: dict[int, AdrQuestion] = {}
    section = ""
    for number, line in enumerate(lines, start=1):
        stripped = line.strip()
        if stripped.startswith("## "):
            section = stripped
            continue
        if not stripped.startswith("|"):
            continue
        cells = split_journal_cells(stripped)
        if len(cells) < 3 or not set("".join(cells)) - set("-: "):
            continue
        if section == ADR_DECISIONS_HEADING:
            match = ADR_DECISION_ROW_RE.match(cells[0])
            if match:
                questions.setdefault(int(match.group(1)), AdrQuestion(None, [])).decision = (number, cells[1])
        elif section in ADR_AMENDMENT_HEADINGS and DATE_RE.match(cells[0]):
            for item in Q_ITEM_RE.finditer(cells[1]):
                start = int(item.group(1))
                end = int(item.group(2)) if item.group(2) else start
                for question in range(start, end + 1):
                    questions.setdefault(question, AdrQuestion(None, [])).amendments.append((cells[0], number, cells[2]))
    for entry in questions.values():
        entry.amendments.sort(key=lambda amendment: (amendment[0], amendment[1]))
    return questions


def print_adr_questions(agent_dir: Path, spec: str, root: Path) -> int:
    """Печатает по вопросам из spec («ADR-NNNN/Qn[,Qm]») исходное решение и поправки; действует последняя строка.

    Returns:
        0 — все вопросы найдены; 1 — ADR или вопрос отсутствует; 2 — некорректный spec.
    """
    link = ADR_LINK_RE.fullmatch(spec.strip())
    if not link:
        print(f"некорректное значение --adr {spec!r}; ожидается ADR-NNNN/Qn с перечислением или диапазоном через запятую")
        return 2
    adr_number = int(link.group(1))
    asked = sorted({question for item in Q_ITEM_RE.finditer(link.group(2)) for question in range(int(item.group(1)), int(item.group(2) or item.group(1)) + 1)})
    adr_dir = agent_dir / ADR_DIR
    files = [path for path in sorted(adr_dir.glob(f"{adr_number:04d}-*.md")) if ADR_FILE_RE.match(path.name)]
    if not files:
        print(f"ADR-{adr_number:04d}: файл не найден в {adr_dir}")
        return 1
    path = files[0]
    entries = parse_adr_questions(read_lines(path, []))
    print(show_path(path, root))
    missing = [question for question in asked if question not in entries]
    for question in asked:
        entry = entries.get(question)
        if entry is None:
            continue
        print(f"Q{question}")
        if entry.decision:
            line, text = entry.decision
            print(f"  Решение (строка {line}): {text}" + ("" if entry.amendments else " — действующая"))
        for index, (amendment_date, line, text) in enumerate(entry.amendments):
            print(f"  Поправка {amendment_date} (строка {line}): {text}" + (" — действующая" if index == len(entry.amendments) - 1 else ""))
    for question in missing:
        print(f"вопрос Q{question} отсутствует в ADR-{adr_number:04d} ({path.name})")
    return 1 if missing else 0


def check_backlog(agent_dir: Path, errors: list[Error]) -> None:
    """Проверяет BACKLOG.md, если файл существует."""
    path = agent_dir / BACKLOG_FILE
    if not path.is_file():
        return
    lines = read_lines(path, errors)
    header = None
    for line in lines:
        if line.strip().startswith("|") and BACKLOG_COLUMNS[0] in line.lower():
            header = line.lower()
            break
    if header is None:
        columns = "», «".join(BACKLOG_COLUMNS)
        errors.append(Error(path, 0, f"не найдена таблица с колонками «{columns}»"))
        return
    for column in BACKLOG_COLUMNS:
        if column not in header:
            errors.append(Error(path, 0, f"в таблице BACKLOG.md нет колонки «{column}»"))


def first_nonempty_line(lines: list[str]) -> tuple[int, str] | None:
    """Возвращает номер и текст первой непустой строки или None."""
    for number, line in enumerate(lines, start=1):
        if line.strip():
            return number, line.strip()
    return None


def check_context(agent_dir: Path, errors: list[Error]) -> None:
    """Проверяет структуру CONTEXT.md, если файл существует."""
    path = agent_dir / CONTEXT_FILE
    if not path.is_file():
        return
    lines = path.read_text(encoding="utf-8").splitlines()
    first = first_nonempty_line(lines)
    if first is None:
        errors.append(Error(path, 0, f"файл пуст: первая непустая строка должна быть «{CONTEXT_TITLE}»"))
        return
    first_number, first_line = first
    if first_line != CONTEXT_TITLE:
        errors.append(Error(path, first_number, f"первая непустая строка должна быть «{CONTEXT_TITLE}»"))

    area_line: int | None = None
    area_title = ""
    area_has_terms = False
    areas = 0
    term_line: int | None = None
    term_title = ""
    has_definition = False
    has_avoid = False

    def finish_term() -> None:
        nonlocal term_line, term_title, has_definition, has_avoid
        if term_line is None:
            return
        if not has_definition:
            errors.append(Error(path, term_line, f"у термина «{term_title}» нет строки «{CONTEXT_DEFINITION_PREFIX}»"))
        if not has_avoid:
            errors.append(Error(path, term_line, f"у термина «{term_title}» нет строки «{CONTEXT_AVOID_PREFIX}»"))
        term_line = None
        term_title = ""
        has_definition = False
        has_avoid = False

    def finish_area() -> None:
        nonlocal area_line, area_title, area_has_terms
        if area_line is None:
            return
        finish_term()
        if not area_has_terms:
            if area_title:
                errors.append(Error(path, area_line, f"в разделе «{area_title}» нет терминов"))
            else:
                errors.append(Error(path, area_line, "в разделе области нет терминов"))
        area_line = None
        area_title = ""
        area_has_terms = False

    for number, line in enumerate(lines, start=1):
        stripped = line.strip()
        if stripped == "##" or stripped.startswith("## "):
            finish_area()
            areas += 1
            area_line = number
            area_title = stripped[3:].strip() if stripped.startswith("## ") else ""
            area_has_terms = False
            if not area_title:
                errors.append(Error(path, number, "пустой заголовок области"))
            continue
        if stripped == "###" or stripped.startswith("### "):
            if term_line is not None:
                finish_term()
            if area_line is None:
                errors.append(Error(path, number, "термин вне раздела области"))
            area_has_terms = True
            term_line = number
            term_title = stripped[4:].strip() if stripped.startswith("### ") else ""
            has_definition = False
            has_avoid = False
            if not term_title:
                errors.append(Error(path, number, "пустой заголовок термина"))
            continue
        if term_line is not None and stripped.startswith(CONTEXT_DEFINITION_PREFIX):
            value = stripped[len(CONTEXT_DEFINITION_PREFIX) :].strip()
            if not value:
                errors.append(Error(path, number, f"пустое значение в строке «{CONTEXT_DEFINITION_PREFIX}» у термина «{term_title}»"))
            has_definition = True
        elif term_line is not None and stripped.startswith(CONTEXT_AVOID_PREFIX):
            value = stripped[len(CONTEXT_AVOID_PREFIX) :].strip()
            if not value:
                errors.append(Error(path, number, f"пустое значение в строке «{CONTEXT_AVOID_PREFIX}» у термина «{term_title}»"))
            has_avoid = True
    finish_area()
    if areas == 0:
        errors.append(Error(path, 0, "нет разделов «## <область>»"))


def check_domain(agent_dir: Path, errors: list[Error]) -> None:
    """Проверяет структуру DOMAIN.md, если файл существует."""
    path = agent_dir / DOMAIN_FILE
    if not path.is_file():
        return
    lines = path.read_text(encoding="utf-8").splitlines()
    first = first_nonempty_line(lines)
    if first is None:
        errors.append(Error(path, 0, f"файл пуст: первая непустая строка должна быть «{DOMAIN_TITLE}»"))
        return
    first_number, first_line = first
    if first_line != DOMAIN_TITLE:
        errors.append(Error(path, first_number, f"первая непустая строка должна быть «{DOMAIN_TITLE}»"))

    sections: dict[str, tuple[int, list[tuple[int, str]]]] = {}
    current: str | None = None
    for number, line in enumerate(lines, start=1):
        stripped = line.strip()
        if stripped.startswith("## "):
            current = stripped
            sections.setdefault(current, (number, []))
            continue
        if current is None:
            continue
        match = LIST_ITEM_RE.match(stripped)
        if match:
            sections[current][1].append((number, match.group(1).strip()))

    sources = sections.get(DOMAIN_SOURCES_HEADING)
    if sources is None:
        errors.append(Error(path, 0, f"нет раздела «{DOMAIN_SOURCES_HEADING}»"))
    else:
        items = sources[1]
        for source in DOMAIN_SOURCES:
            if not any(source in text for _line, text in items):
                errors.append(Error(path, sources[0], f"в разделе «{DOMAIN_SOURCES_HEADING}» нет пункта с путём «{source}»"))

    rules = sections.get(DOMAIN_RULES_HEADING)
    if rules is None:
        errors.append(Error(path, 0, f"нет раздела «{DOMAIN_RULES_HEADING}»"))
    elif len(rules[1]) < 2:
        errors.append(Error(path, rules[0], f"в разделе «{DOMAIN_RULES_HEADING}» меньше двух пунктов списка ({len(rules[1])})"))


def is_table_separator(cells: list[str]) -> bool:
    """Признак строки-разделителя Markdown-таблицы."""
    return bool(cells) and all(TABLE_SEPARATOR_CELL_RE.match(cell.strip()) for cell in cells)


def check_agents_table(root: Path, errors: list[Error]) -> None:
    """Проверяет пути таблицы «Read before changing» в AGENTS.md, если таблица есть."""
    path = root / AGENTS_FILE
    if not path.is_file():
        return
    lines = path.read_text(encoding="utf-8").splitlines()
    heading_index = next((index for index, line in enumerate(lines) if line.strip() == AGENTS_TABLE_HEADING), None)
    if heading_index is None:
        return
    heading_number = heading_index + 1
    index = heading_index + 1
    while index < len(lines) and not lines[index].strip():
        index += 1
    if index >= len(lines) or not lines[index].strip().startswith("|"):
        errors.append(Error(path, heading_number, f"под заголовком «{AGENTS_TABLE_HEADING}» нет таблицы"))
        return
    header_cells = split_journal_cells(lines[index].strip())
    if tuple(header_cells) != AGENTS_TABLE_COLUMNS:
        errors.append(Error(path, index + 1, "таблица «Read before changing» должна иметь колонки «Change area» и «Read first»"))
        return
    index += 1
    if index < len(lines) and lines[index].strip().startswith("|") and is_table_separator(split_journal_cells(lines[index].strip())):
        index += 1
    while index < len(lines):
        stripped = lines[index].strip()
        if not stripped.startswith("|"):
            break
        cells = split_journal_cells(stripped)
        if len(cells) != len(AGENTS_TABLE_COLUMNS):
            errors.append(Error(path, index + 1, f"в строке таблицы «Read before changing» {len(cells)} ячеек вместо {len(AGENTS_TABLE_COLUMNS)}"))
            index += 1
            continue
        paths = BACKTICK_RE.findall(cells[1])
        outside = BACKTICK_RE.sub("", cells[1]).replace(",", "").strip()
        if outside:
            errors.append(Error(path, index + 1, f"в ячейке «Read first» текст вне обратных кавычек: {outside!r}"))
        if not paths:
            errors.append(Error(path, index + 1, "в ячейке «Read first» нет путей в обратных кавычках"))
        for raw_path in paths:
            value = raw_path.strip()
            if not value:
                errors.append(Error(path, index + 1, "пустой путь в ячейке «Read first»"))
                continue
            candidate = Path(value)
            if candidate.is_absolute():
                errors.append(Error(path, index + 1, f"путь «{value}» должен быть относительным от корня репозитория"))
                continue
            if not (root / candidate).exists():
                errors.append(Error(path, index + 1, f"путь «{value}» не найден относительно корня репозитория"))
        index += 1


# --- Точка входа ---


def parse_args(argv: list[str]) -> argparse.Namespace:
    """Разбирает аргументы командной строки; без --root требует каталог agent на два уровня выше скрипта."""
    default_root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(description="Проверка документов каталога agent/")
    parser.add_argument("--root", type=Path, default=None, help="корень репозитория (по умолчанию — на два уровня выше скрипта)")
    parser.add_argument("--agent-dir", type=Path, default=None, help="каталог agent (по умолчанию <root>/agent)")
    parser.add_argument("--adr", default=None, metavar="ADR-NNNN/Qn[,Qm]", help="напечатать исходное решение и поправки по вопросам ADR; проверка документов не выполняется")
    parser.add_argument("--rotate", action="store_true", help="до проверки перенести строки предыдущих месяцев JOURNAL.md в journal/YYYY-MM.md при превышении порога")
    parser.add_argument("--move-stage", type=int, default=None, metavar="N", help="перенести блок этапа N из PLAN.md в ARCHIVE.md, обновить PROGRESS.md и выполнить проверку документов")
    parser.add_argument("--date", default=None, metavar="YYYY-MM-DD", help="дата завершения для --move-stage (по умолчанию текущая дата)")
    parser.add_argument("--cancelled", action="store_true", help="для --move-stage: статус «отменён» вместо «выполнен»")
    args = parser.parse_args(argv)
    if args.root is None:
        if args.agent_dir is None and not (default_root / "agent").is_dir():
            parser.error(f"каталог agent не найден в {default_root}; передайте --root <корень проекта>")
        args.root = default_root
    return args


def main(argv: list[str] | None = None) -> int:
    """Выполняет проверки и возвращает код 0 при успехе, 1 при ошибках."""
    args = parse_args(argv or sys.argv[1:])
    root = args.root.resolve()
    agent_dir = args.agent_dir
    if agent_dir is None:
        agent_dir = root / "agent"
    elif not agent_dir.is_absolute():
        agent_dir = root / agent_dir

    if args.adr:
        return print_adr_questions(agent_dir, args.adr, root)
    if args.move_stage is not None and not move_stage(agent_dir, args.move_stage, args.date or date.today().isoformat(), args.cancelled):
        return 1
    if args.rotate:
        rotate_journal(agent_dir, root)

    errors: list[Error] = []
    plan_path = agent_dir / PLAN_FILE
    progress_path = agent_dir / PROGRESS_FILE
    archive_path = agent_dir / ARCHIVE_FILE
    adr_dir = agent_dir / ADR_DIR

    plan_lines = read_lines(plan_path, errors)
    progress_lines = read_lines(progress_path, errors)
    archive_lines = read_lines(archive_path, errors)

    plan_stages = parse_stage_headers(plan_lines, plan_path, PLAN_FILE, errors)
    archive_stages = parse_stage_headers(archive_lines, archive_path, ARCHIVE_FILE, errors)
    plan_tasks = parse_plan_tasks(plan_lines)
    archive_tasks = parse_archive_tasks(archive_lines, errors, archive_path)
    progress_statuses = parse_progress_statuses(progress_lines, errors, progress_path)
    progress_tasks = parse_progress_tasks(progress_lines, errors, progress_path)
    progress_stage_headers = parse_progress_stage_headers(progress_lines)

    check_required_fields(progress_lines, progress_path, errors)
    check_current_stage(progress_lines, progress_statuses, progress_path, errors)
    check_stage_table(progress_statuses, progress_path, errors)
    check_stages_consistency(plan_stages, progress_statuses, plan_path, progress_path, errors)
    check_tasks(
        plan_tasks,
        progress_tasks,
        progress_stage_headers,
        archive_stages,
        archive_tasks,
        progress_statuses,
        plan_path,
        progress_path,
        archive_path,
        errors,
    )
    journal_rows = check_journal(agent_dir, progress_lines, progress_path, errors)
    check_task_journal_links(progress_tasks, progress_statuses, journal_rows, progress_path, errors)
    adr_files = check_adr_files(adr_dir, errors)
    check_adr_links(agent_dir, adr_files, adr_dir, errors)
    check_backlog(agent_dir, errors)
    check_context(agent_dir, errors)
    check_domain(agent_dir, errors)
    check_agents_table(root, errors)

    if errors:
        for error in errors:
            print(error.format(root))
        print(f"Ошибок: {len(errors)}")
        return 1
    print("OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
