# agent-workflow

Скилл ведения документов агента в каталоге `agent/` проекта: взять задачу, закрыть задачу, новый ADR, спланировать этап, проверить план, проверить документы, инициализировать структуру в новом проекте, мигрировать структуру 1.x → 2.0.

Формат — Agent Skills (`SKILL.md` в корне), без привязки к конкретному агенту. Pi читает стандартный каталог `~/.agents/skills/`.

## Состав

- `SKILL.md` — процедуры и правила.
- `assets/` — шаблоны документов `agent/` (включая `CONTEXT.md`, `DOMAIN.md`, `AGENTS-workflow-section.md`) и `assets/check_docs.py`.
- `references/plan-review.md` — процедура «Проверить план»: предмет проверки, отчёт, текст запуска свежей сессии.
- `references/one-time.md` — одноразовые процедуры (инициализация, миграция).
- `scripts/init_agent_docs.py` — инициализация и синхронизация структуры `agent/`.
- `tests/` — тесты `check_docs.py` и `init_agent_docs.py`.

## Установка

```bash
git clone git@github.com:<USER>/agent-workflow.git ~/.agents/skills/agent-workflow
```

Для одного проекта — клон в `.agents/skills/agent-workflow`.

## Обновление

```bash
git -C ~/.agents/skills/agent-workflow pull --ff-only
```

Закреплённая версия:

```bash
git -C ~/.agents/skills/agent-workflow fetch --tags
git -C ~/.agents/skills/agent-workflow checkout vX.Y.Z
```

После обновления в открытой сессии агента выполнить перезагрузку (`/reload` в Pi).

## Версии

Версия хранится в `metadata.version` файла `SKILL.md` и дублируется тегом git `vX.Y.Z`.

## Проверка

```bash
python3 -m unittest discover -s tests
```
