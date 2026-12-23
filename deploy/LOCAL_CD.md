# Локальний CD в Ubuntu VM

Це тестове розгортання AgentHub на власному ПК, а не публічний production-сервер.
GitHub-hosted runners виконують тести, збирають образи й публікують їх у GHCR.
Окремий job `deploy-local` отримує точні digests цих образів і запускає їх на
Ubuntu VM через self-hosted runner з міткою `agenthub-local`.

## Що змінилося

- `.github/workflows/release.yml`: додано `deploy-local`. У цьому workflow він
  працює лише для `main`, після `images`, якщо repository variable
  `LOCAL_CD_ENABLED=true`. PR-перевірки залишаються на GitHub-hosted runners.
  Застарілий запуск не деплоїться, якщо SHA вже не відповідає актуальному `main`.
  Паралельні локальні деплої серіалізовані. Попередній production job збережено.
- `compose.local-cd.yml`: окремі volumes `agenthub-local_*`, образи замість
  bind mounts вихідного коду, readiness API та heartbeat worker. PostgreSQL,
  Redis, Qdrant і SearXNG доступні лише всередині Docker network.
- Моніторинг та GPU judge не запускаються за замовчуванням. Експорт Phoenix
  вимкнено. Це зменшує кількість сервісів для VM з обмеженою пам'яттю; embedding
  та reranking усе ще потребують RAM і завантаження моделей.
- Frontend доступний тільки на `127.0.0.1:18080` VM. Mailpit приймає тестові
  листи замість реального SMTP; UI пошти — `127.0.0.1:18025`. Листи не
  доставляються зовнішнім адресатам і не зберігаються після пересоздання Mailpit.
- `init-local-env.py`: створює `.env.staging` з окремими випадковими секретами
  та правами 0600. Повторний запуск не перезаписує файл. Провайдерські ключі
  користувач додає вручну. Секрети не потрапляють у Git.
- `local-release.sh`: перевіряє конфігурацію, завантажує обидва образи,
  виконує preflight, зупиняє writers, запускає міграції, запускає застосунок,
  перевіряє frontend, `/api/ready` та worker. `.local-deployed-sha` записується
  тільки після успіху. Токен GHCR зберігається у тимчасовому Docker config,
  який workflow видаляє після завершення.

## Підготовка VM

Runner уже має працювати як служба під користувачем із доступом до Docker.
Потрібні також `git`, `python3`, `curl`. Репозиторій — `/srv/agenthub`.
Після merge цих змін виконайте у VM:

```bash
cd /srv/agenthub
git switch main
git pull --ff-only origin main
python3 deploy/init-local-env.py
nano .env.staging
```

Заповніть `MODEL_API_KEY` ключем Groq (основний LLM client використовує Groq),
а `JUDGE_BASE_URL`, `JUDGE_MODEL`, `JUDGE_API_KEY` — значеннями доступного
OpenAI-compatible endpoint. Для endpoint без авторизації ключ може бути `none`.
Це має бути реальний endpoint, доступний із контейнерів VM; `localhost` у
контейнері не означає Windows. `llama-judge` у цій конфігурації не запущений.
Хмарний judge може мати ліміти та плату за використання. Значення `CHANGE_ME`
зупиняють деплой до завантаження образів.

SMTP та локальні паролі вже згенеровані. `DEMO_ADMIN_PASSWORD` знадобиться
після явного запуску seed; конфігурація сама не створює акаунт.
Не копіюйте файл або його вміст у публічні логи.

## Налаштування GitHub

1. Settings → Environments → створіть `local-vm`. Дозвольте deployment лише
   з гілки `main` через deployment branch rules.
2. Settings → Secrets and variables → Actions → Variables:
   `LOCAL_CD_ENABLED=true`. `PRODUCTION_CD_ENABLED` залиште невстановленою.
3. Перевірте, що runner має labels `self-hosted`, `linux`, `x64`,
   `agenthub-local` і статус Idle.
4. Обидва пакети GHCR повинні дозволяти Actions цього репозиторію читання.
   Існуючого Admin доступу достатньо. PAT або SSH secrets для цього job не потрібні.
5. Actions → AgentHub CI/CD → Run workflow → main.

Після увімкнення змінної нові push/merge у `main` також запускають локальний CD.
Якщо VM вимкнена, job чекатиме runner. Для паузи встановіть `LOCAL_CD_ENABLED=false`.

### Межа довіри runner

Runner має доступ до Docker та локальних секретів VM. У публічному репозиторії
не схвалюйте запуск сторонніх PR, що змінюють workflows або виконують код на
self-hosted runner. Обмеження нашого job не захищає від іншого зміненого workflow.
У Settings → Actions увімкніть approval для всіх зовнішніх contributors.
Не використовуйте цю VM для особистих файлів або реальних production-даних.
Для постійної експлуатації GitHub рекомендує self-hosted runners у приватних
репозиторіях: https://docs.github.com/en/actions/how-tos/manage-runners/self-hosted-runners/add-runners

## Доступ із Windows

VirtualBox NAT forwarding SSH `127.0.0.1:2222 → VM:22` залишається як раніше.
У PowerShell відкрийте тунель, підставивши свого користувача Ubuntu:

```powershell
ssh -N -p 2222 -L 18080:127.0.0.1:18080 -L 18025:127.0.0.1:18025 USER@127.0.0.1
```

Поки цей термінал відкритий:

- застосунок: http://localhost:18080
- тестова пошта: http://localhost:18025

Не потрібні домен, HTTPS-сертифікат або публічні порти. HTTP тут лише для
локального тестового доступу через SSH-тунель.

## Перевірка результату

У VM після успішного CD:

```bash
cd /srv/agenthub
export RELEASE_TAG="$(git rev-parse HEAD)"
dc() { docker compose -p agenthub-local --env-file .env.staging -f docker-compose.yml -f compose.local-cd.yml "$@"; }
dc ps -a
cat .local-deployed-sha
curl --fail http://127.0.0.1:18080/api/ready
dc exec -T app python -m scripts.seed_demo
dc exec -T app python -m scripts.smoke_demo
```

Seed/smoke створюють тестові дані. Smoke використовує LLM та зовнішній пошук:
йому потрібні робочі ключі та доступні ліміти. Це окрема перевірка від health
checks CD. У браузері також перевірте вхід, створення draft, завершення job,
bundle та експорт; для реєстрації відкрийте лист у Mailpit.

Для перевірки оновлення зробіть невелику зміну, merge у main і перевірте,
що `.local-deployed-sha` змінився, а створений bundle зберігся.

## Тести та обмеження

### Легкий heartbeat healthcheck worker

На VM `arq --check src.worker.arq_worker.WorkerSettings` повертав успіх,
але займав 24 секунди. Docker переривав його після 10 секунд і позначав
працюючий worker як unhealthy. Причина зайвої роботи: імпорт повного модуля
worker тягне ML-бібліотеки навіть для перевірки heartbeat.

Новий `src.worker.healthcheck.HealthCheckSettings` імпортує лише ARQ Redis
settings та спільну назву черги. Стандартний механізм ARQ перевіряє той самий
heartbeat у Redis; відсутній heartbeat як і раніше дає ненульовий exit code.
Healthcheck у двох Compose-конфігураціях і фінальні перевірки release-скриптів
використовують цей модуль. Таймаут не збільшено. Тести запускають окремий
Python-процес, перевіряють обидва результати heartbeat й відсутність ML-імпортів.
Це перевірка стандартного heartbeat ARQ, а не виконання тестового LLM-job.

### Перевірка Nginx перед публікацією

Зайва закривальна дужка у `frontend/nginx.conf` спричиняла
`unexpected "}" in /etc/nginx/conf.d/default.conf:40`. Контейнер frontend
перезапускався і не приймав HTTP-запити. Дужку прибрано. `RUN nginx -t`
тепер перевіряє конфігурацію під час збірки frontend-образу; CI додатково
запускає `nginx -t` через штатний entrypoint готового образу перед публікацією.
Для вже зібраного образу потрібен новий реліз: звичайний restart не оновить
конфігурацію всередині образу. Це окрема помилка від повільного старту API.

### Виправлення MAIL_FROM для вже створеної конфігурації

Ранні версії генератора записували `demo@agenthub.test`. Валідатор FastAPI-Mail
відхиляє `.test`, тому API завершувався ще під час імпорту mail configuration,
а healthcheck отримував `Connection refused`. Тепер використовуються
`MAIL_FROM=demo@example.org` і `DEMO_ADMIN_EMAIL=demo-admin@example.org`.
Листи, як і раніше, перехоплює Mailpit; реальна доставка не потрібна.
CI перевіряє згенеровану конфігурацію через справжній `ConnectionConfig`
всередині backend-образу (`deploy/check_local_mail.py`).

Існуючий `.env.staging` автоматично не перезаписується. У VM виправте лише
ці два старі значення, зберігши паролі та ключі:

```bash
cd /srv/agenthub
sed -i 's/^MAIL_FROM=demo@agenthub\.test$/MAIL_FROM=demo@example.org/; s/^DEMO_ADMIN_EMAIL=demo-admin@agenthub\.test$/DEMO_ADMIN_EMAIL=demo-admin@example.org/' .env.staging
```

Потім у невдалому запуску Actions виберіть **Re-run failed jobs**. Для
виправлення вже запущеного релізу достатньо цієї зміни конфігурації на VM;
зміни генератора та CI слід окремо провести через PR.

```bash
python3 -m unittest discover -s deploy -p 'test_*.py' -v
```

Тести запускають справжній Compose parser без Docker daemon та моделюють
Docker-команди для перевірки порядку й відмов: pull, міграція, health check,
незаповнена конфігурація, mutable image tag. Вони не замінюють deployment у VM.
Ці перевірки також додані до CI job `images`.

Реліз має downtime. Автоматичного rollback схеми немає: після невдалої міграції
застосунок залишається зупиненим до виправлення. Дивіться `dc ps -a` та
`dc logs --tail=100 app worker postgres`; помилку одноразової міграції видно
в логах Actions. `.local-deployed-sha` при невдачі може залишатися від попереднього
успішного релізу, тому перевіряйте також поточний job.
Скрипт не видаляє старі образи чи volumes: контролюйте `docker system df` і
`df -h /`. 67 ГБ вільного місця не гарантують запасу для багатьох релізів.
Не запускайте `docker system prune --volumes` для очищення цього середовища.
