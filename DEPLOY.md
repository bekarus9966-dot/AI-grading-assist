# Развёртывание: GitHub Pages + Render + Supabase (бесплатно)

```
Браузер ──► GitHub Pages (React, статика)
   │  Pyodide выполняет Python прямо в браузере
   ├──► Supabase Auth (вход, регистрация) ──► JWT
   └──► Render (FastAPI, Authorization: Bearer <JWT>) ──► Supabase Postgres
                                                     └──► Gemini API (ключ только здесь)
```

GitHub Pages и Render собирают код из GitHub, поэтому сначала залейте проект в репозиторий
(файлы `.env` и `.venv` исключены через `.gitignore` — проверьте, что ключ не попал в коммит).

## 1. Supabase — база данных и вход

1. Зарегистрируйтесь на https://supabase.com → **New project**. Придумайте и сохраните пароль базы.
2. **Project Settings → API** (или **Connect**): скопируйте
   - **Project URL** — `https://<ref>.supabase.co` → это `SUPABASE_URL` / `VITE_SUPABASE_URL`;
   - **Publishable key** (`sb_publishable_…`, в старых проектах — `anon` key) → `VITE_SUPABASE_PUBLISHABLE_KEY`.
     Этот ключ публичный, его можно отдавать в браузер. **Secret / service_role key никуда не копируйте.**
3. **Connect → Connection string → Session pooler** — скопируйте URI и подставьте пароль базы.
   Это `DATABASE_URL`. Нужен именно pooler: прямое подключение работает только по IPv6, а Render — IPv4.
4. **Authentication → URL Configuration**: в **Site URL** укажите адрес сайта на GitHub Pages (шаг 3),
   иначе ссылки подтверждения email будут вести на localhost.
5. Таблицы создаст сам бэкенд при первом запуске (и включит на них RLS, чтобы их не было видно через
   REST API Supabase по публичному ключу).

Ограничения бесплатного плана: 500 МБ базы, 50 000 активных пользователей в месяц; проект ставится на
паузу после ~7 дней без запросов — тогда нажмите **Restore** в панели Supabase.

## 2. Render — бэкенд (FastAPI)

1. https://render.com → вход через GitHub → **New → Blueprint** → выберите репозиторий.
   Render прочитает `render.yaml` и попросит значения переменных:

   | Переменная | Значение |
   |---|---|
   | `DATABASE_URL` | Session pooler URI из Supabase (шаг 1.3) |
   | `SUPABASE_URL` | Project URL (шаг 1.2) |
   | `TEACHER_EMAILS` | email преподавателей через запятую — они получат роль «преподаватель» |
   | `CORS_ORIGINS` | адреса сайта через запятую, без пути: `https://bekarus9966-dot.github.io` (и старый `https://ai-grading-assist.netlify.app`) |
   | `GEMINI_API_KEY` | ключ из Google AI Studio |

2. После деплоя откройте `https://<имя>.onrender.com/api/health` — должно быть
   `"database": "postgres"`, `"auth_enabled": true`, `"llm": {"available": true, "provider": "gemini"}`.

Регион — **Oregon** (сервис `codeassess-api-us`, https://codeassess-api-us.onrender.com). Из Сингапура Gemini
отвечает `User location is not supported`, и ревью уходило в эвристический режим; регион у существующего
сервиса Render не меняется, поэтому сервис был создан заново; старый `codeassess-api` (Singapore) удалён.

Бесплатный сервис засыпает через 15 минут без запросов; первый запрос после этого ждёт до минуты
(сайт в это время показывает экран «Сервер просыпается»). Чтобы этого не было, workflow
`.github/workflows/keepalive.yml` каждые 10 минут запрашивает `/api/health` (он же делает `SELECT 1`, так что
Supabase тоже не уходит на паузу). Адрес можно переопределить переменной репозитория `HEALTH_URL`
(**Settings → Secrets and variables → Actions → Variables**). GitHub отключает расписание в репозиториях
без коммитов 60 дней — тогда включите workflow снова во вкладке **Actions**.

Сервис привязан к GitHub (**Settings → Build & Deploy**: репозиторий, ветка `main`, Root Directory `backend`,
Auto-Deploy **On Commit**): после push в `main` Render пересобирает бэкенд сам. Пересборка запускается только
при изменениях внутри `backend/` — правки фронтенда и документации её не вызывают. Если автодеплой выключен,
нажмите **Manual Deploy → Deploy latest commit**. Новые таблицы и столбцы бэкенд создаёт сам при запуске.

## 3. GitHub Pages — интерфейс

Сайт: https://bekarus9966-dot.github.io/AI-grading-assist/

1. В репозитории **Settings → Pages → Build and deployment → Source: GitHub Actions**.
2. Workflow `.github/workflows/pages.yml` собирает `frontend/` и публикует его при каждом push в `main`,
   если менялась папка `frontend/` (или сам workflow). Вручную: **Actions → Pages → Run workflow**.
   Сайт живёт в подпапке `/<имя репозитория>/`, поэтому сборка идёт с `VITE_BASE=/<имя репозитория>/`.
3. Адреса API и Supabase встроены в workflow как значения по умолчанию. Чтобы их сменить, задайте
   переменные репозитория (**Settings → Secrets and variables → Actions → Variables**) и перезапустите workflow:

   | Переменная | Значение |
   |---|---|
   | `VITE_API_URL` | `https://<имя>.onrender.com` (без `/` в конце) |
   | `VITE_SUPABASE_URL` | Project URL |
   | `VITE_SUPABASE_PUBLISHABLE_KEY` | Publishable key (публичный, не secret) |

4. Адрес сайта (`https://<логин>.github.io`, без пути) должен быть в `CORS_ORIGINS` на Render, а полный адрес
   с подпапкой — в **Site URL** в Supabase.

Раньше интерфейс жил на Netlify (`netlify.toml` остался в репозитории). Бесплатные кредиты Netlify
закончились, и публикация там остановлена: старый адрес отдаёт последнюю собранную версию, но обновления
идут только на GitHub Pages.

## 4. Первый вход

1. Откройте сайт → «Регистрация» → войдите. Подтверждение email отключено
   (Supabase → **Authentication → Sign In / Providers → Email → Confirm email**); если его включить,
   пользователь сначала подтверждает адрес по ссылке из письма.
2. Аккаунт с email из `TEACHER_EMAILS` видит все разделы; остальные — студенты: только «Практикум»,
   свои попытки и свои оценки.
3. Чтобы сделать кого-то преподавателем позже — добавьте email в `TEACHER_EMAILS` на Render;
   роль обновится при следующем входе.

## Письма: восстановление пароля

Ссылка «Забыли пароль?» на странице входа отправляет письмо со ссылкой; по ней пользователь попадает на сайт
и задаёт новый пароль. Ссылка ведёт на адрес сайта (с подпапкой), он должен совпадать с **Site URL** или быть в
**Authentication → URL Configuration → Redirect URLs**.

Встроенная почта Supabase отправляет письма **только участникам команды проекта** и всего несколько в час.
Чтобы письма доходили студентам, подключите свой SMTP: **Authentication → Emails → SMTP Settings → Enable
custom SMTP** (подойдёт бесплатный Brevo, Resend или Gmail с паролем приложения), затем поднимите лимит в
**Authentication → Rate Limits**. Текст письма меняется в **Authentication → Emails → Templates → Reset password**.

## Уведомления на почту (оценки, комментарии, дедлайны)

Сайт сам пишет студентам: о новой оценке преподавателя, о комментарии к решению и за 24 часа до дедлайна, если
решение ещё не сдано. Студент может отключить письма в профиле (клик по своему имени вверху). Пока SMTP не
настроен, всё работает без писем.

1. Возьмите SMTP-доступ (тот же, что для Supabase, подойдёт: Brevo, Resend, Gmail с паролем приложения).
2. **Render → codeassess-api-us → Environment** — добавьте:
   `SMTP_HOST`, `SMTP_PORT` (587, или 465 для SSL), `SMTP_USER`, `SMTP_PASSWORD`,
   `SMTP_FROM` (например `AI-CodeAssess <noreply@ваш-домен>`) и `CRON_SECRET` — любая длинная случайная строка.
3. **GitHub → репозиторий → Settings → Secrets and variables → Actions → New repository secret**:
   `CRON_SECRET` с тем же значением. Workflow «Deadline reminders» раз в час просит API разослать напоминания;
   каждое напоминание уходит один раз. Без секрета workflow просто пропускается.

## OULAD на хостинге

Без файлов используется встроенный демо-срез. Полный `studentVle.csv` (~450 МБ) в бесплатные лимиты не
помещается; для реальных данных положите в `backend/data/oulad/` три небольших файла
(`studentInfo.csv`, `assessments.csv`, `studentAssessment.csv`) и, если нужны клики VLE, локально
сгенерированный кэш `_vle_clicks_cache.csv`, затем уберите строку `backend/data/oulad/*.csv` из
`.gitignore` и закоммитьте их.

## Локальный запуск (как раньше)

Без переменных Supabase вход отключён, база — локальный SQLite, все действуют как преподаватель.
Секреты для локального запуска — в `backend/.env` (образец: `backend/.env.example`).
