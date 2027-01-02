#!/usr/bin/env python3
"""Инициализация структуры документов агента в проекте.

Создаёт отсутствующие файлы из assets/ (включая agent/CONTEXT.md) и каталог agent/specs/,
не перезаписывает существующие; agent/DOMAIN.md не создаёт. AGENTS.md собирается из заголовка assets/AGENTS.md и раздела
assets/AGENTS-workflow-section.md; если файл существует без раздела «## Workflow»,
показывает unified diff и запрашивает подтверждение. Существующий
agent/scripts/check_docs.py сверяется с assets/check_docs.py: при расхождении
показывает diff и обновляет только с --sync-scripts. Аргумент --yes применяет
изменение AGENTS.md без вопроса, --dry-run показывает действия без записи;
закрытый stdin считается отказом.
"""

from __future__ import annotations

import argparse
import difflib
import shutil
import sys
from pathlib import Path

ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets"
WORKFLOW_HEADING = "## Workflow"
CHECK_DOCS_TARGET = "scripts/check_docs.py"
CHECK_DOCS_SOURCE = "check_docs.py"
SPECS_DIR = "specs"

# Целевой путь относительно каталога agent -> файл шаблона в assets.
TEMPLATE_FILES = {
    "PLAN.md": "PLAN.md",
    "PROGRESS.md": "PROGRESS.md",
    "JOURNAL.md": "JOURNAL.md",
    "ARCHIVE.md": "ARCHIVE.md",
    "BACKLOG.md": "BACKLOG.md",
    "CONTEXT.md": "CONTEXT.md",
    "adr/README.md": "adr/README.md",
    CHECK_DOCS_TARGET: CHECK_DOCS_SOURCE,
}


def parse_args(argv: list[str]) -> argparse.Namespace:
    """Разбирает аргументы командной строки."""
    parser = argparse.ArgumentParser(description="Инициализация структуры документов агента")
    parser.add_argument("--root", type=Path, default=Path.cwd(), help="корень проекта")
    parser.add_argument("--agent-dir", type=Path, default=None, help="каталог agent (по умолчанию <root>/agent)")
    parser.add_argument("--dry-run", action="store_true", help="показать действия без записи")
    parser.add_argument("--yes", action="store_true", help="применить изменение AGENTS.md без вопроса")
    parser.add_argument("--sync-scripts", action="store_true", help="обновить agent/scripts/check_docs.py при расхождении с assets/check_docs.py")
    return parser.parse_args(argv)


def read_asset(name: str) -> str:
    """Возвращает текст шаблона из assets/."""
    source = ASSETS_DIR / name
    if not source.is_file():
        raise FileNotFoundError(f"шаблон не найден: {source}")
    return source.read_text(encoding="utf-8")


def print_diff(old: str, new: str, fromfile: str, tofile: str) -> None:
    """Печатает unified diff двух текстов."""
    diff = difflib.unified_diff(old.splitlines(keepends=True), new.splitlines(keepends=True), fromfile=fromfile, tofile=tofile)
    print("".join(diff), end="")


def confirm(prompt: str) -> bool:
    """Задаёт вопрос и возвращает True при согласии; закрытый stdin — отказ."""
    try:
        answer = input(prompt).strip().lower()
    except EOFError:
        print("stdin недоступен: ответ считается отказом; используйте --yes или --dry-run")
        return False
    return answer in ("y", "yes", "д", "да")


def sync_existing(target: Path, source_name: str, dry_run: bool, sync: bool) -> None:
    """Сверяет существующий файл с шаблоном: при расхождении показывает diff; обновляет только при sync=True."""
    current = target.read_text(encoding="utf-8")
    expected = read_asset(source_name)
    if current == expected:
        return
    print_diff(current, expected, str(target), f"assets/{source_name}")
    if not sync:
        print(f"расхождение: {target} отличается от assets/{source_name}; для обновления запустите с --sync-scripts")
        return
    if dry_run:
        print(f"dry-run: {target} не изменён")
        return
    shutil.copyfile(ASSETS_DIR / source_name, target)
    print(f"обновлён: {target}")


def create_missing(agent_dir: Path, dry_run: bool, sync: bool) -> None:
    """Создаёт отсутствующие файлы структуры, не перезаписывая существующие."""
    for target_rel, source_rel in TEMPLATE_FILES.items():
        source = ASSETS_DIR / source_rel
        if not source.is_file():
            raise FileNotFoundError(f"шаблон не найден: {source}")
        target = agent_dir / target_rel
        if target.exists():
            if target_rel == CHECK_DOCS_TARGET:
                sync_existing(target, source_rel, dry_run, sync)
            else:
                print(f"пропуск: {target} уже существует")
            continue
        if dry_run:
            print(f"будет создан: {target}")
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        print(f"создан: {target}")
    specs_dir = agent_dir / SPECS_DIR
    if not specs_dir.is_dir():
        if dry_run:
            print(f"будет создан каталог: {specs_dir}")
        else:
            specs_dir.mkdir(parents=True, exist_ok=True)
            print(f"создан каталог: {specs_dir}")


def ensure_agents_md(root: Path, dry_run: bool, assume_yes: bool) -> None:
    """Создаёт AGENTS.md из заголовка и раздела Workflow либо дописывает раздел после подтверждения."""
    agents = root / "AGENTS.md"
    if not agents.exists():
        new = read_asset("AGENTS.md").rstrip("\n") + "\n\n" + read_asset("AGENTS-workflow-section.md").strip() + "\n"
        if dry_run:
            print(f"будет создан: {agents} (заголовок + раздел Workflow)")
            return
        agents.write_text(new, encoding="utf-8")
        print(f"создан: {agents}")
        return

    current = agents.read_text(encoding="utf-8")
    if any(line.strip() == WORKFLOW_HEADING for line in current.splitlines()):
        print(f"пропуск: {agents} уже содержит раздел Workflow")
        return

    new = current.rstrip("\n") + "\n\n" + read_asset("AGENTS-workflow-section.md").strip() + "\n"
    print_diff(current, new, "AGENTS.md", "AGENTS.md")
    if dry_run:
        print("dry-run: AGENTS.md не изменён")
        return
    if not assume_yes and not confirm("Добавить раздел Workflow в AGENTS.md? [y/N] "):
        print("пропуск: AGENTS.md не изменён")
        return
    agents.write_text(new, encoding="utf-8")
    print(f"обновлён: {agents}")


def main(argv: list[str] | None = None) -> int:
    """Выполняет инициализацию и возвращает код 0 при успехе, 1 при ошибке."""
    args = parse_args(argv or sys.argv[1:])
    root = args.root.resolve()
    agent_dir = args.agent_dir
    if agent_dir is None:
        agent_dir = root / "agent"
    elif not agent_dir.is_absolute():
        agent_dir = root / agent_dir
    try:
        create_missing(agent_dir, args.dry_run, args.sync_scripts)
        ensure_agents_md(root, args.dry_run, args.yes)
    except (FileNotFoundError, OSError) as error:
        print(f"ошибка: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
