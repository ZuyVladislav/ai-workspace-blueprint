# AI Workspace Blueprint

[![CI](https://github.com/ZuyVladislav/ai-workspace-blueprint/actions/workflows/ci.yml/badge.svg)](https://github.com/ZuyVladislav/ai-workspace-blueprint/actions/workflows/ci.yml)
[![License: Apache-2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)](pyproject.toml)

[English version](README.md)

**Централизованная организация разнородной работы, контроль бюджета контекста и fail-closed правила для ИИ-агентов** (Codex, Claude Code, Antigravity, Cursor).

Когда разработчик или небольшая студия ведёт через ИИ-агентов сразу 5–10 разных направлений (код продуктов, серверы, клиентские задачи, исследования, операционка), обычная плоская структура папок быстро разваливается: агенты перезаписывают чужие файлы, тащат в контекст мегабайты старых логов, зацикливают пробуждения друг друга или повторно нажимают кнопки после обрыва связи.

Репозиторий содержит **JSON-схему оргструктуры**, **CLI на чистом Python без внешних зависимостей (`awb`)**, **атомарный `ActionLedger`** (Python + Node.js) и **честный разбор опыта**: где структура департаментов реально помогает, а где превращается в лишнюю бюрократию.

---

## Архитектура

```text
workspace-root/
├── workspace-org.json        # Декларативная схема воркспейса (источник правды)
├── Archive/                  # Copy-only архив на 365 дней (automaticDeletion: false)
└── <Department>/
    ├── DEPARTMENT.md         # Зона ответственности и правила записи
    ├── AGENTS.md             # Политика агента: pull-final, max_hops=1, лимиты
    ├── Shared/
    │   └── CONTEXT.md        # Сжатый актуальный контекст (строго <= 12 КБ)
    ├── Center/               # Координатор домена и междепартаментные стыки
    └── <Section>/            # Основная зона записи рабочего чата секции
```

### Пять проверяемых инвариантов

1. **Изоляция записи (`read-wide / write-scoped`):** агент секции читает `DEPARTMENT.md` и `Shared/CONTEXT.md`, но пишет только в папку своей секции. Изменения на стыке секций проходят через `Center`.
2. **Жёсткий бюджет контекста (`CONTEXT.md <= 12 288` байт):** `awb validate` ловит раздутие `CONTEXT.md`, а также попадание секретов (`.env`, `.pem`, `.key`) или сырых логов/БД (`.sqlite`, `.jsonl`) в `Shared/`.
3. **Защита от петель агентов (`pull-final`, `max_hops: 1`):** отказ от бесконечного ACK-обмена и опроса в цикле, дедупликация по `command_id`, запрет цепочечного пробуждения других департаментов и лимит wake-сообщения `< 2500` символов.
4. **Идемпотентный `ActionLedger` (`O_CREAT | O_EXCL` + `fsync`):** один неизменяемый claim-файл на связку `(session, target, intent)`. После обрыва связи или перезапуска повторный вызов падает fail-closed (`action_already_claimed_no_retry` / `action_outcome_uncertain_no_retry`), заставляя агента проверить фактическое состояние вместо двойного списания или повторной отправки.
5. **Безопасный жизненный цикл и bounded-диагностика:** бэкапы строго `copy-only-no-purge` (никаких `/MIR` и `--delete`), архивация с квитанцией `ARCHIVE_RECEIPT.json` на 365 дней без автоудаления и потоковый обход с жёстким лимитом на число файлов и время работы (защита от OOM).

---

## Быстрый старт

Зависимостей нет — нужна только стандартная библиотека Python 3.10+:

```bash
git clone https://github.com/ZuyVladislav/ai-workspace-blueprint.git
cd ai-workspace-blueprint
python -m pip install --no-build-isolation --no-deps -e .
```

```bash
# 1. Развернуть структуру по примеру
awb init --config examples/solo-studio/workspace-org.json --root ./my-workspace

# 2. Проверить структуру, лимит 12 КБ у CONTEXT.md и чистоту Shared/
awb validate --root ./my-workspace --max-items 5000 --timeout 10

# 3. Заархивировать завершённую секцию (copy-only + квитанция на 365 дней)
awb archive --root ./my-workspace --dept Product --section QA --reason "v1_shipped"

# 4. Зафиксировать идемпотентный claim перед внешним действием
awb ledger claim --dir ./claims --session sess-1 --target tab-7 --intent publish_release_v1
```

Реализация `ActionLedger` на Node.js без зависимостей лежит в [`patterns/action-ledger.mjs`](patterns/action-ledger.mjs).

### 5. Глобальный fail-closed `pre-push` страховщик для ИИ-агентов

В [`patterns/git-hooks/`](patterns/git-hooks/) лежит лёгкий глобальный Git-хук без внешних зависимостей: он запрещает ИИ-агентам удалять или делать `force-push` в `main`/`master` в любом репозитории и блокирует прямой `git push` в `main`/`master` на боевых проектах из `protected-repos.txt` (оставляя безопасный путь через ветку + Pull Request):

```bash
mkdir -p ~/.git-hooks
cp patterns/git-hooks/pre-push patterns/git-hooks/pre_push_guard.py ~/.git-hooks/
cp patterns/git-hooks/protected-repos.example.txt ~/.git-hooks/protected-repos.txt
chmod +x ~/.git-hooks/pre-push ~/.git-hooks/pre_push_guard.py
git config --global core.hooksPath ~/.git-hooks
```

Добавьте в `~/.git-hooks/protected-repos.txt` списки `owner/repo`, которые должны обновляться через PR. Для экстренного хотфикса предусмотрен явный флаг `ALLOW_MAIN_PUSH=1 git push origin main`.

---

## Честные выводы из практики

Этот шаблон вырос из реальной системы из 10+ департаментов, которую автор позже **упростил для ежедневной одиночной работы**. Подробный разбор лежит в [`docs/lessons-learned.md`](docs/lessons-learned.md):

* **Когда полная схема департаментов оправдана:** небольшая студия, консалтинг или мультипроектная работа с 5+ разнородными направлениями, где нужно жёстко разводить клиентские задачи, инфраструктуру и чувствительные исследования.
* **Когда она избыточна:** если вы в одиночку ведёте 1–3 кодовых репозитория — без автоматических очередей задач иерархия превращает самого автора в ручного диспетчера.
* **Что точно стоит забрать в любой проект:** даже без департаментов в проде отлично прижились четыре механики — **бюджет `CONTEXT.md <= 12 КБ`**, **атомарный `ActionLedger`**, **политика `copy-only-no-purge` на 365 дней** и **ограниченные по памяти/времени проверки дерева файлов**.

---

## Запуск тестов

```bash
python -m unittest discover -s tests -v
node --test tests/test_action_ledger.mjs
```

## Лицензия

[Apache License 2.0](LICENSE).
