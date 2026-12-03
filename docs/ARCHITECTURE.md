# AI-CodeAssess — архитектура и модель данных

## 1. Архитектура

```
┌──────────────────────────── Браузер (React + Vite + TS) ─────────────────────────────┐
│  Практикум            │  Результаты и датасеты        │  Аналитический модуль          │
│  CodeMirror-редактор  │  платформа / OULAD / CSV-XLSX │  KPI, уровни, графики Recharts │
│  Pyodide (WebWorker)  │  предпросмотр и маппинг       │  AI-заключение и рекомендации  │
│  run + тест-кейсы     │                               │                                │
└──────────┬────────────┴──────────────┬────────────────┴───────────────┬────────────────┘
           │ POST /api/submissions     │ /api/upload/*  /api/oulad/*    │ POST /api/analytics
           ▼                           ▼                                ▼ POST /api/insights
┌──────────────────────────────── FastAPI (Python) ─────────────────────────────────────┐
│ reviewer.py   AI-ревью: Claude API (structured JSON) → fallback: AST-эвристики        │
│ oulad.py      адаптер OULAD: реальные CSV из data/oulad/ или встроенный демо-срез     │
│ uploads.py    парсинг .csv/.xlsx, автоопределение long/wide формата, валидация        │
│ analytics.py  единый движок метрик над ScoreRecord (любой источник)                   │
│ insights.py   AI-заключение: Claude API → fallback: правила                           │
│ db.py         SQLite (stdlib sqlite3), seed демо-данных                               │
└────────────────────────────────────────────────────────────────────────────────────────┘
```

**Почему так**

| Задача | Решение | Обоснование |
|---|---|---|
| Фронтенд | React 18 + Vite + TypeScript | быстрый dev-цикл, типобезопасность, богатая экосистема |
| Редактор | CodeMirror 6 (`@uiw/react-codemirror`) | лёгкий, подсветка Python, без тяжёлого Monaco |
| Эмуляция Python | Pyodide (CPython → WebAssembly) в Web Worker | код студента не исполняется на сервере (безопасность «из коробки»), таймаут = `worker.terminate()` |
| Бэкенд | FastAPI + SQLite | Python-экосистема нужна для AST-анализа и данных; SQLite — ноль настройки, переход на PostgreSQL заменой `db.py` |
| LLM | Anthropic Claude API, structured outputs (`json_schema`) | ответ гарантированно валидный JSON → сразу пишется в БД |
| Без ключа | детерминированный эвристический ревьюер и генератор выводов | платформа полностью работает офлайн, режим явно помечен в UI |
| Excel/CSV | `openpyxl` + `csv` на сервере | единая точка валидации, предпросмотр до импорта |
| Графики | Recharts | декларативные интерактивные диаграммы |

**Безопасность исполнения кода.** Код выполняется только в браузере пользователя (песочница WASM). Оценка
строится по результатам тестов, присланным клиентом, поэтому для экзаменационного режима
предусмотрена точка расширения: серверный перезапуск тестов в изолированном контейнере
(`reviewer.py → verify_on_server`, не реализовано в каркасе).

## 2. Единая модель данных

```
students(id, name, group_name)
tasks(id, title, topic, description, function_name, starter_code, tests_json, max_score)
   tests_json: [{"args": [...], "expected": ..., "kind": "basic|edge"}]
submissions(id, task_id → tasks, student_id → students, code, stdout, stderr,
            tests_passed, tests_total, test_results_json, created_at)
reviews(id, submission_id → submissions, mode 'llm'|'heuristic', score 0..100,
        correctness, quality, style, edge_cases (0..100 каждая),
        summary, issues_json [{severity, line, message, tag}], error_tags_json, created_at)
datasets(id, name, source 'upload', format 'long'|'wide', meta_json, created_at)
score_records(id, dataset_id → datasets, student_key, student_name,
              assessment_key, assessment_name, assessment_order, score)
```

**ScoreRecord — общий «факт» для аналитики.** Все три источника приводятся к одной форме:

| поле | Платформа | OULAD | CSV/XLSX |
|---|---|---|---|
| student_key | students.id | id_student | колонка студента |
| assessment_key | tasks.id | id_assessment | колонка/заголовок работы |
| assessment_order | tasks.id | date (день сдачи) | порядок появления |
| score (0–100) | последний review.score | studentAssessment.score | значение |
| extra | error_tags | final_result, code_module, clicks (VLE) | — |

Аналитический движок (`analytics.py`) работает только с ScoreRecord, поэтому новый источник =
новый адаптер, без изменений в метриках и UI.

**Метрики:** средний балл, медиана, % успеваемости (score ≥ порога сдачи, по умолчанию 40 — как в
OULAD), уровни: высокий ≥ 70, средний 40–69, низкий < 40 (пороги настраиваются), матрица
студент × работа, средние по работам, гистограмма, тренд (наклон линейной регрессии балла по
порядку работ) для каждого студента, группа риска (низкий средний балл или падающий тренд).
