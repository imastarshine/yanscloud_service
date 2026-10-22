# yanscloud_service ☁️

[English version](README_EN.md)

Этот проект автоматически скачивает ваши лайки из Soundcloud и загружает их в удалённое хранилище через rclone. В примерах ниже используется Яндекс.Диск, но подойдёт любой remote, который поддерживает rclone.

Скрипт следит за вашим аккаунтом Soundcloud. Когда появляется трек, которого ещё нет в базе проекта, скрипт скачивает его и загружает через rclone.

Опционально можно получать уведомления в Telegram об успешных загрузках и ошибках.

---

## Подготовка данных 🛠️

Для работы нужны настроенный remote в rclone и токены Soundcloud. Telegram по желанию.

### 1. rclone

Скрипт не обращается к Яндекс.Диску напрямую, он вызывает rclone. Поэтому rclone должен быть установлен и настроен.

Установка на Linux:

```bash
sudo -s
curl https://rclone.org/install.sh | sudo bash -s beta
```

Параметр `beta` нужен для опции `app_folder = true`, которая появилась в свежих версиях rclone. Если она вам не нужна, ставьте стабильную версию:

```bash
curl https://rclone.org/install.sh | sudo bash
```

Самый простой способ настроить Яндекс.Диск: создать конфиг вручную.

```bash
mkdir -p ~/.config/rclone
nano ~/.config/rclone/rclone.conf
```

Вставьте:

```ini
[yadisk_soundcloud]
type = yandex
client_id = 18d5b110a4914b40a0dcd6ada14292ed
app_folder = true
token = {"access_token":"y0__","token_type":"OAuth","refresh_token":"unused","expiry":"2099-01-01T00:00:00Z"}
```

Вместо `y0__` подставьте токен, который получите по ссылке:
[Получить токен Яндекс.Диска (ТЫК)](https://oauth.yandex.ru/authorize?response_type=token&client_id=18d5b110a4914b40a0dcd6ada14292ed)

Остальное оставьте как есть. `refresh_token` в этой схеме не используется, а срок действия выставлен в 2099 год.

С `app_folder = true` файлы попадут в папку приложения на Яндекс.Диске. Имя в квадратных скобках (`yadisk_soundcloud`) понадобится в `RCLONE_REMOTE_PATH`.

Если у вас другой провайдер или не хочется править файл руками, запустите `rclone config` и создайте remote через мастер.

Проверка:

```bash
rclone lsd yadisk_soundcloud:
```

Команда должна вывести список папок без ошибок.

### 2. Soundcloud (AUTH_TOKEN и CLIENT_ID)

Чтобы получить эти данные, откройте Soundcloud в браузере и вызовите «Инструменты разработчика» (Debugger/Network):

* **Windows/Linux:** `F12` или `Ctrl + Shift + I`
* **macOS:** `Cmd + Option + I`

**Инструкция:**

1. Перейдите на вкладку **Network** (Сеть).
2. Обновите страницу и выберите любой запрос.
3. Найдите заголовок `Authorization`. Значение, начинающееся с `OAuth...`, это ваш **AUTH_TOKEN**.
4. В поле поиска во вкладке Network введите `client_id`. Скопируйте значение этого параметра, это ваш **CLIENT_ID**.

### 3. Telegram бот

Если вы хотите получать уведомления через телеграм то:

1. Напишите боту [@BotFather](https://t.me/BotFather) в Telegram.
2. Используйте команду `/newbot` и следуйте инструкциям.
3. Вы получите токен в формате `123456789:ABCdefGhIJKlmNoPQRstuVWxYz`.
4. Не забудьте отправить боту `/start` иначе он не сможет отправлять вам сообщения.

**Как получить ваш TELEGRAM_CHAT_ID (User ID):**

* **Через специального бота:**
Напишите боту [@UserInfoToBot](https://www.google.com/search?q=https://t.me/UserInfoToBot). В ответ он пришлет сообщение с вашими данными. Используйте число из строки `Id: 0`.
* **Через Telegram Desktop (Режим разработчика):**
1. Зайдите в **Настройки** -> **Продвинутые настройки**.
2. Нажмите на «Продвинутые настройки». Внизу появится пункт «Экспериментальные настройки».
3. Включаем: `Show Peer IDs in Profile`
4. Теперь перейдите в свой профиль. И скопируйте ваш ID.

---

## Настройка окружения ⚙️

Проект хранит настройки в файле `.env`. Создайте его на основе примера.

**Linux / macOS:**

```bash
cp .env-example .env
```

**Windows (PowerShell):**

```powershell
copy .env-example .env
```

### Заполнение .env

Откройте файл `.env` любым текстовым редактором и вставьте ваши данные:

```env
AUTH_TOKEN="OAuth ваш_токен_soundcloud"
CLIENT_ID="ваш_client_id_soundcloud"
MIN_TRACK_HITS_TO_DOWNLOAD=3
MIN_TRACK_MISSES_TO_FORGET=30
SAVE_TRACKS_IN_SYSTEM=0
PROXY_URL="socks5h://user:pass@ip:port"
DOWNLOAD_TIMEOUT_RETRY=3
DOWNLOAD_TIMEOUT=180
RCLONE_PROXY="socks5h://user:pass@ip:port"
RCLONE_REMOTE_PATH="yadisk_soundcloud:"
TELEGRAM_TOKEN=""
TELEGRAM_CHAT_ID=0
```

Описание переменных:

* `AUTH_TOKEN`, `CLIENT_ID`: данные Soundcloud из раздела выше.
* `MIN_TRACK_HITS_TO_DOWNLOAD`: сколько раз подряд трек должен появиться в ответе API, прежде чем скрипт начнёт его скачивать. По умолчанию `3`.
* `MIN_TRACK_MISSES_TO_FORGET`: сколько раз подряд трек должен отсутствовать, чтобы его накопленные хиты сбросились. Это защита от треков, которые Soundcloud иногда отдаёт, хотя в медиатеке их нет. По умолчанию `30`. Один цикл занимает около 15-16 минут, поэтому 30 промахов это примерно 7.5-8 часов.
* `SAVE_TRACKS_IN_SYSTEM`: `1` дополнительно сохраняет копию в папку `music/`, `0` только загружает через rclone.
* `PROXY_URL`: прокси для скачивания треков с сайта-загрузчика. Если не нужен, оставьте строку пустой.
* `DOWNLOAD_TIMEOUT_RETRY`: сколько раз повторять GET-запрос при ошибке.
* `DOWNLOAD_TIMEOUT`: таймаут запросов в секундах.
* `RCLONE_PROXY`: прокси для rclone. Если не нужен, оставьте строку пустой.
* `RCLONE_REMOTE_PATH`: remote и путь в формате `remote:path`. `yadisk_soundcloud:` это корень remota, `yadisk_soundcloud:soundcloud` это папка `soundcloud` внутри него.
* `TELEGRAM_TOKEN`, `TELEGRAM_CHAT_ID`: данные бота. Если уведомления не нужны, оставьте как есть.

---

## Установка и запуск 🚀

Зависимостями управляет **Poetry**. Кроме того, rclone должен быть установлен и доступен в `PATH`.

### 1. Установка зависимостей

```bash
poetry install
```

### 2. Запуск скрипта

Запускать нужно именно `main.py`.

**Через окружение poetry:**

```bash
poetry run python main.py
```

**Через активированную оболочку:**

```bash
poetry shell
python main.py
```

### 3. Автозапуск

1. Создайте файл службы:

```bash
sudo nano /etc/systemd/system/yanscloud.service
```

2. Вставьте конфигурацию. Замените `<USER>` на ваше имя пользователя, а `<PATH>` на полный путь к проекту:

```ini
[Unit]
Description=Yanscloud Service
After=network.target
StartLimitIntervalSec=360
StartLimitBurst=5

[Service]
Type=simple
User=<USER>
WorkingDirectory=<PATH>
# Убедитесь, что путь к venv и main.py указан верно
ExecStart=<PATH>/.venv/bin/python <PATH>/main.py
Restart=on-failure
RestartSec=60
RestartPreventExitStatus=45 46

[Install]
WantedBy=multi-user.target
```

Если systemd не находит `rclone`, добавьте в секцию `[Service]` путь к нему, например:

```ini
Environment=PATH=/usr/local/bin:/usr/bin:/bin
```

3. Настройте права доступа, если запускаете не от root:

```bash
sudo chown -R <USER>:<USER> <PATH>
```

4. Включите службу:

```bash
sudo systemctl daemon-reload
sudo systemctl enable yanscloud.service
sudo systemctl start yanscloud.service

# Логи в реальном времени:
sudo journalctl -u yanscloud.service -f -e
```

---

## Полезно знать 📌

* `music.db`: база уже обработанных треков.
* `music/`: локальные копии, если включён `SAVE_TRACKS_IN_SYSTEM`.
* `logs/`: логи. Файлы старше 7 дней удаляются при запуске.
* `app.lock`: создаётся, когда скрипт останавливается из-за ошибки. После устранения причины удалите файл, иначе скрипт не запустится снова.
* Коды выхода `45` и `46` означают, что скрипт уже залочен. Поэтому в systemd стоит `RestartPreventExitStatus=45 46`.
