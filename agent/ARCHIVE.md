# Архив завершённых этапов

Хранит замысел завершённых и отменённых этапов: блок этапа переносится из `agent/PLAN.md` целиком — Цель, задачи с основанием и проверкой, Проверка, Критерий приёмки. Заголовок — `## Этап N — <название>` без статуса и даты: статусы и даты этапов — в `agent/PROGRESS.md`, даты выполнения задач и результаты проверки — в `agent/JOURNAL.md`.

## Этап 1 — Практики рабочего процесса агента

Цель: внедрить в скилл `agent-workflow` глоссарий `CONTEXT.md`, таблицу «Read before changing», правила чтения доменных документов `DOMAIN.md` и процедуру проверки плана `plan-review`; выпустить версию 2.3.0.

- 1.1 Обновить `SKILL.md` (описание скилла и краткий вход «Проверить план» со ссылкой на `references/plan-review.md`, шаги обновления `CONTEXT.md`, `DOMAIN.md` и таблицы «Read before changing» в «Новый ADR» и «Спланировать этап», ссылки на `DOMAIN.md` в «Взять задачу»), создать `references/plan-review.md` (процедура, отчёт `.scratch/plan-review-N.md`, текст запуска свежей сессии), обновить шаблоны `assets/` (`CONTEXT.md`, `DOMAIN.md`, `AGENTS-workflow-section.md`, `PLAN.md`), `references/one-time.md` и `README.md` — основание: ADR-0001/Q1–Q3, Q5–Q9, Q11–Q19, Q21–Q25, Q27; проверка: `python3 agent/scripts/check_docs.py && python3 -m unittest discover -s tests`.
- 1.2 Обновить `assets/check_docs.py`, копию `agent/scripts/check_docs.py` и `tests/test_check_docs.py`: проверки структуры `agent/CONTEXT.md` и `agent/DOMAIN.md` при наличии по `agent/specs/0001-context-domain.md`, проверка путей таблицы «Read before changing» в `<root>/AGENTS.md` — основание: ADR-0001/Q5, Q9, Q13, Q20, Q24, Q25; проверка: `python3 agent/scripts/check_docs.py && python3 -m unittest discover -s tests`.
- 1.3 Обновить `scripts/init_agent_docs.py` (создаёт `agent/CONTEXT.md` при отсутствии и не создаёт `agent/DOMAIN.md`) и добавить `tests/test_init_agent_docs.py` — основание: ADR-0001/Q5, Q13, Q20, Q24; проверка: `python3 -m unittest discover -s tests`.
- 1.4 Выпустить версию 2.3.0: `metadata.version` в `SKILL.md`, проверить совпадение `agent/scripts/check_docs.py` с `assets/check_docs.py`, выполнить проверки; по команде пользователя — коммит и тег `v2.3.0` — основание: ADR-0001/Q20, Q26; проверка: `python3 agent/scripts/check_docs.py && python3 -m unittest discover -s tests`.

Проверка: `python3 agent/scripts/check_docs.py`; `python3 -m unittest discover -s tests`.

Критерий приёмки: скилл 2.3.0 содержит процедуру «Проверить план» (полный текст в `references/plan-review.md`) и шаги работы с `CONTEXT.md`, `DOMAIN.md` и таблицей «Read before changing»; валидатор проверяет структуру необязательных файлов по `agent/specs/0001-context-domain.md` и пути таблицы при их наличии; `init_agent_docs.py` создаёт `CONTEXT.md` и не создаёт `DOMAIN.md`; тесты и `check_docs.py` проходят; коммит и тег `v2.3.0` созданы по команде пользователя.

## Этап 2 — Сокращение SKILL.md

Цель: сократить `SKILL.md` устранением дублирования без изменений кода, шаблонов и тестов; выпустить версию 2.3.1.

- 2.1 Сократить `SKILL.md` по решениям ADR-0002: вводный абзац — правила чтения `agent/DOMAIN.md` перед каждой процедурой и чтения `agent/JOURNAL.md` первыми 10 строками; убрать дубли в шаге 1 «Взять задачу», шагах 3, 4 и 6 «Закрыть задачу», шаге 4 «Новый ADR», шагах 4–6 «Спланировать этап», разделах «Проверить план» и «Проверить документы»; шаг 5 «Спланировать этап» — ссылка на шаг 6 «Новый ADR» — основание: ADR-0002/Q1, Q5–Q7; проверка: `python3 agent/scripts/check_docs.py && python3 -m unittest discover -s tests && test $(wc -c < SKILL.md) -le 9600 && test $(grep -c "правилам чтения доменных документов" SKILL.md) -eq 1 && test $(grep -c "AGENTS-workflow-section.md" SKILL.md) -eq 1 && test $(grep -c 'limit. 10' SKILL.md) -eq 1`.
- 2.2 Выпустить версию 2.3.1: `metadata.version` в `SKILL.md`, проверить совпадение `agent/scripts/check_docs.py` с `assets/check_docs.py`, выполнить проверки; по команде пользователя — коммит и тег `v2.3.1` — основание: ADR-0002/Q9; проверка: `python3 agent/scripts/check_docs.py && python3 -m unittest discover -s tests`.

Проверка: `python3 agent/scripts/check_docs.py`; `python3 -m unittest discover -s tests`.

Критерий приёмки: `SKILL.md` ≤ 9 600 байт (было 10 961), три строки-правила встречаются по одному разу; `metadata.version` — 2.3.1; `check_docs.py` и 33 теста проходят; коммит и тег `v2.3.1` созданы по команде пользователя.
