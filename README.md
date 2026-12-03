# AI-CodeAssess

Веб-платформа: написание и выполнение Python-кода в браузере → AI-проверка и оценка →
аналитика успеваемости (платформа, OULAD, загруженные CSV/XLSX) → AI-выводы для преподавателя.

Архитектура и модель данных: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Структура

```
backend/            FastAPI + SQLite
  app/main.py       REST API (+ раздача собранного фронтенда)
  app/reviewer.py   AI-ревью кода: Claude API → fallback на AST-эвристики
  app/insights.py   AI-заключение для преподавателя: Claude API → fallback на правила
  app/analytics.py  метрики, уровни, динамика, группа риска
  app/oulad.py      адаптер OULAD (реальные CSV или демо-срез)
  app/uploads.py    разбор и проверка .csv/.xlsx
  app/seed.py       демо-задания, студенты, попытки
  app/routes.py     редактор заданий, группы, журнал, экспорт, подсказки, черновики, прогресс
  app/grading.py    итоговая оценка: AI-балл, штраф за подсказки, ручная оценка, сроки
  app/similarity.py поиск похожих решений (AST-нормализация)
  app/hints.py      AI-подсказки без готового решения
  tests/            pytest (запуск: .venv\Scripts\python -m pytest)
  data/oulad/       сюда кладутся CSV реального OULAD
frontend/           React + Vite + TypeScript
  public/pyodide-worker.js   CPython (WebAssembly) в Web Worker
  src/pages/        Практикум, Мой прогресс, Задания, Журнал, Результаты, Аналитика
.github/workflows/  ci.yml — тесты и сборка; keepalive.yml — будит Render каждые 10 минут
```

## Возможности

- **Преподаватель**: редактор заданий (условие, шаблон, тесты, заполнение ожидаемых значений по эталону,
  срок сдачи, лимит попыток, группа, черновик/публикация); журнал с итоговыми оценками, ручной оценкой
  и комментарием, отметками «после срока» и «не сдано»; выгрузка в Excel/CSV; поиск похожих решений;
  профиль прогресса любого студента.
- **Студент**: «Мой прогресс» (оценки, график, типичные ошибки, рекомендации); до 3 AI-подсказок на
  задание (−5 баллов за каждую); черновики сохраняются на сервере и доступны с любого устройства.
- Итог = последняя AI-оценка − 5 × подсказки; ручная оценка преподавателя заменяет итог.

## Запуск

Первый раз:

```powershell
cd backend; python -m venv .venv; .\.venv\Scripts\python -m pip install -r requirements.txt; cd ..
```

```powershell
cd frontend; npm install; npm run build; cd ..
```

Запуск (бэкенд раздаёт и API, и собранный интерфейс): http://localhost:8000

```powershell
backend\.venv\Scripts\python -m uvicorn app.main:app --app-dir backend --port 8000
```

Режим разработки фронтенда с hot reload (http://localhost:5173, `/api` проксируется на 8000):

```powershell
cd frontend; npm run dev
```

## Подключение LLM

Без ключа платформа работает полностью: ревью кода строится AST-эвристиками, заключение —
аналитическими правилами (режим показан в интерфейсе). Поддерживаются два провайдера
(`backend/app/llm.py`), оба отвечают структурированным JSON:

- **Gemini** — `GEMINI_API_KEY` (бесплатный ключ: aistudio.google.com → Get API key). Модель
  `GEMINI_MODEL` (по умолчанию `gemini-3.5-flash`), при перегрузке/квоте — запасные из `GEMINI_FALLBACK_MODELS`.
- **Claude** — `ANTHROPIC_API_KEY`, модель `CODEASSESS_MODEL` (по умолчанию `claude-opus-5-5`), с серверным
  fallback при отказе модели.

`LLM_PROVIDER=auto|gemini|anthropic|off` (auto: Claude, если есть его ключ, иначе Gemini). Локально ключи
кладутся в `backend/.env` (образец — `backend/.env.example`), на хостинге — в переменные окружения.
Балл за корректность всегда привязан к реальному прогону тестов.

## Хостинг, база и вход

GitHub Pages (интерфейс, https://bekarus9966-dot.github.io/AI-grading-assist/) + Render (API) + Supabase (Postgres и вход с ролями студент/преподаватель) —
пошагово в [DEPLOY.md](DEPLOY.md). Локально без переменных Supabase используется SQLite и вход отключён.

## OULAD

Скачайте датасет (https://analyse.kmi.open.ac.uk/open_dataset) и положите в `backend/data/oulad/`
как минимум `studentInfo.csv`, `assessments.csv`, `studentAssessment.csv` (опционально
`studentVle.csv` — клики будут агрегированы один раз и закэшированы). Перезапустите бэкенд —
в разделе «Результаты и датасеты → OULAD» режим сменится с «демо» на «реальный».

## Ограничения каркаса

- Код выполняется только в браузере (Pyodide); тесты для оценки присылает клиент. Для экзаменов
  нужен серверный перезапуск тестов в изолированном контейнере.
- `input()` в песочнице не поддерживается; данные передаются через аргументы функции.
