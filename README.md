# CraftHearth — свой сервер Minecraft с управлением в браузере

**Русский** · [English](#english)

CraftHearth поднимает на вашем сервере или домашнем компьютере мир Minecraft и небольшую веб-панель рядом с ним: запуск и остановка, настройки мира, игроки, резервные копии, журнал и обновления — в браузере, без редакторов конфигов и ручных команд.

Поддерживаются два движка: **Bedrock Dedicated Server (BDS)** для Bedrock Edition и **Java Edition на Paper**. Движок выбирается в мастере первого запуска, мир и данные лежат в томе Docker и переживают пересборку контейнера.

Проект в разработке (v0.1): основные сценарии — установка движка, запуск, настройки, бэкапы, задачи и мониторинг — уже работают, но интерфейс и часть функций ещё меняются. Лаунчер и поддержка аддонов/датапаков в планах.

[Быстрый старт](#быстрый-старт) · [Возможности](#что-умеет-crafthearth) · [Порты и данные](#порты-и-папки-данных) · [Руководство](docs/administration.ru.md) · [Сообщить о проблеме](https://github.com/serya1c/minecraft-server/issues)

## Быстрый старт

Нужны **Docker с Compose** и Linux x86-64 (или Docker Desktop в режиме Linux containers). Для старта достаточно примерно **2 CPU, 4 ГБ RAM и 10 ГБ свободного места**; большой мир с десятком игроков и частыми копиями потребует больше.

```bash
git clone https://github.com/serya1c/minecraft-server.git
cd minecraft-server
docker compose up -d --build
```

Откройте **http://localhost:8093**, на удалённом хосте — `http://IP_СЕРВЕРА:8093`. Копировать `.env` и править конфиги перед запуском не нужно.

Мастер первого запуска проводит по трём шагам:

1. **Мир.** Название мира и пароль администратора панели (не короче 8 символов).
2. **Движок.** Bedrock (BDS) или Java (Paper). Для Bedrock понадобится версия BDS, для Java — версия Paper; панель подскажет доступные.
3. **Адрес и запуск.** Публичный адрес для игроков (можно оставить пустым до настройки DNS) и первая установка движка. Дальше сервер запускается кнопкой, а ход установки виден в журнале.

До завершения мастера движок не скачивается и не запускается. Данные лежат в томе Docker `minecraft` (каталог `/data` внутри контейнера), поэтому `docker compose down` без `-v` их не удаляет.

Для игры откройте на хосте **UDP 19132** (Bedrock) или **TCP 25565** (Java). Веб-панель использует **TCP 8093**. Домен, HTTPS и firewall настраиваются отдельно; панель нормально работает за reverse proxy.

## Что умеет CraftHearth

| Для чего | Что есть в панели |
|---|---|
| Мир | Мастер первого запуска, название мира и публичный адрес, настройки `server.properties` с подсказками и границами значений |
| Движки | Bedrock Dedicated Server и Java Paper в одном образе, установка нужной версии из панели |
| Игроки | Онлайн-список, allowlist/whitelist, операторы, кик и бан; для Bedrock — по XUID |
| Мониторинг | Состояние сервера, журнал и консоль, CPU, память и свободное место, лента событий |
| Бэкапы | Копия мира в `tar.gz` по кнопке, список копий, восстановление |
| Задачи | Повторяющиеся бэкапы, перезапуски и команды по расписанию, ожидание выхода игроков |
| Обновления | Проверка доступных версий BDS и Paper и установка обновления из панели |

## Порты и папки данных

| Порт | Протокол | Зачем | Переменная хоста |
|---|---|---|---|
| 8093 | TCP | Веб-панель и `/health` | `PANEL_PORT` |
| 19132 | UDP | Bedrock Edition | `BEDROCK_PORT` (публикуемый порт хоста) |
| 25565 | TCP | Java Edition | `JAVA_PORT` (публикуемый порт хоста) |
| 25575 | TCP | RCON для Java | `RCON_PORT` (публикуемый порт хоста) |

Переменные задаются в `.env` рядом с `compose.yaml` или в окружении перед `docker compose up`. Внутри контейнера порты движков остаются стандартными (19132/udp и 25565/tcp); если игровой порт нужно изменить по существу, это делается в настройках сервера в панели, а публикация на хосте — переменными выше.

| Путь в контейнере | Что там |
|---|---|
| `/data/panel.json` | Конфиг панели: название, движок, хеш пароля, публичный адрес |
| `/data/server/` | Файлы движка и мир (`server.properties`, `world*`, `allowlist.json`, …) |
| `/data/backups/` | Резервные копии мира, `*.tar.gz` |
| `/data/logs/` | `server.log` и `console.log` |
| `/data/tasks.json` | Задачи по расписанию |
| `/data/events.jsonl` | Лента событий панели |

Подробности — в [руководстве по администрированию](docs/administration.ru.md): смена пароля, перенос мира, бэкапы, задачи, обновление движка и типовые проблемы.

## Разработка

Код панели — Python 3.12 на стандартной библиотеке, без внешних зависимостей.

```bash
python -m compileall app
python -m unittest discover -s tests -v
```

Тесты не требуют сети, Docker и установленных движков: они работают с временными каталогами. CI прогоняет их на каждый push и pull request; деплой на self-hosted ранер запускается при изменениях в `app/`, `Dockerfile` или `compose.yaml`.

## English

CraftHearth is a small self-hosted web panel for Minecraft servers: Bedrock Dedicated Server (BDS) and Java Edition on Paper, both in one Docker image.

```bash
git clone https://github.com/serya1c/minecraft-server.git
cd minecraft-server
docker compose up -d --build
```

Open `http://YOUR_IP:8093` and follow the three-step setup: world name and admin password, engine (Bedrock or Java), public address and first install. Data lives in the `minecraft` Docker volume (`/data`): `server/`, `backups/`, `logs/`, `panel.json`, `tasks.json`.

The panel covers world settings, engine install and updates, player lists (allowlist/whitelist, ops, bans), logs, CPU/RAM/disk stats, manual and scheduled backups, and scheduled restarts or commands. Ports: TCP 8093 for the panel, UDP 19132 for Bedrock, TCP 25565 for Java, TCP 25575 for RCON. Host-side ports can be changed with `PANEL_PORT`, `BEDROCK_PORT`, `JAVA_PORT` and `RCON_PORT`.

The project is in development (v0.1): the core flows work, the UI and some features are still changing. A launcher and addon/datapack support are planned. Administration guide (Russian): [docs/administration.ru.md](docs/administration.ru.md).
