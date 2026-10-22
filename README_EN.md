# yanscloud_service ☁️

[Русская версия](README.md)

This project downloads your Soundcloud likes automatically and uploads them to a remote storage through rclone. The examples use Yandex Disk, but any remote supported by rclone works.

The script watches your Soundcloud account. When a track that is not yet in the project database appears, it downloads the track and uploads it with rclone.

Telegram notifications about successful uploads and errors are optional.

---

## Data preparation 🛠️

You need a configured rclone remote and Soundcloud tokens. Telegram is optional.

### 1. rclone

The script does not talk to Yandex Disk directly. It calls rclone, so rclone must be installed and configured.

Install on Linux:

```bash
sudo -s
curl https://rclone.org/install.sh | sudo bash -s beta
```

The `beta` channel is needed for the `app_folder = true` option, which appeared in recent rclone versions. If you do not need it, install the stable version:

```bash
curl https://rclone.org/install.sh | sudo bash
```

The simplest way to set up Yandex Disk is to create the config by hand.

```bash
mkdir -p ~/.config/rclone
nano ~/.config/rclone/rclone.conf
```

Paste:

```ini
[yadisk_soundcloud]
type = yandex
client_id = 18d5b110a4914b40a0dcd6ada14292ed
app_folder = true
token = {"access_token":"y0__","token_type":"OAuth","refresh_token":"unused","expiry":"2099-01-01T00:00:00Z"}
```

Replace `y0__` with the token you get from this link:
[Get a Yandex Disk token (click)](https://oauth.yandex.ru/authorize?response_type=token&client_id=18d5b110a4914b40a0dcd6ada14292ed)

Leave the rest as is. `refresh_token` is not used with this setup, and the expiry date is set to 2099.

With `app_folder = true` the files go to the app folder on Yandex Disk. The name in square brackets (`yadisk_soundcloud`) is what you put in `RCLONE_REMOTE_PATH`.

For another provider, or if you prefer not to edit the file, run `rclone config` and create the remote with the wizard.

Check the remote:

```bash
rclone lsd yadisk_soundcloud:
```

It should print the folder list without errors.

### 2. Soundcloud (AUTH_TOKEN and CLIENT_ID)

To get these values, open Soundcloud in your browser and open "Developer Tools" (Debugger/Network):

* **Windows/Linux:** `F12` or `Ctrl + Shift + I`
* **macOS:** `Cmd + Option + I`

**Instructions:**

1. Go to the **Network** tab.
2. Refresh the page and select any request.
3. Find the `Authorization` header. The value that starts with `OAuth...` is your **AUTH_TOKEN**.
4. Type `client_id` in the search field of the Network tab. Copy the value. This is your **CLIENT_ID**.

### 3. Telegram bot

If you want notifications in Telegram:

1. Message [@BotFather](https://t.me/BotFather) on Telegram.
2. Use the `/newbot` command and follow the instructions.
3. You will get a token in the format `123456789:ABCdefGhIJKlmNoPQRstuVWxYz`.
4. Send `/start` to the bot, otherwise it cannot message you.

**How to get your TELEGRAM_CHAT_ID (User ID):**

* **With a helper bot:**
Message [@UserInfoToBot](https://www.google.com/search?q=https://t.me/UserInfoToBot). It replies with your data. Use the number from the `Id: 0` line.
* **With Telegram Desktop (developer mode):**
1. Open **Settings** -> **Advanced**.
2. Click "Advanced". The "Experimental settings" section appears at the bottom.
3. Turn on `Show Peer IDs in Profile`.
4. Open your profile and copy your ID.

---

## Environment setup ⚙️

The project keeps its settings in `.env`. Create it from the example.

**Linux / macOS:**

```bash
cp .env-example .env
```

**Windows (PowerShell):**

```powershell
copy .env-example .env
```

### Filling out .env

Open `.env` in any text editor and fill in your values:

```env
AUTH_TOKEN="OAuth your_soundcloud_token"
CLIENT_ID="your_soundcloud_client_id"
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

Variable reference:

* `AUTH_TOKEN`, `CLIENT_ID`: Soundcloud credentials from the section above.
* `MIN_TRACK_HITS_TO_DOWNLOAD`: how many scans in a row a new track must appear in the API response before the script downloads it. Default is `3`.
* `MIN_TRACK_MISSES_TO_FORGET`: how many scans in a row a track must be absent before its accumulated hits are dropped. This protects you from tracks that Soundcloud sometimes returns even though they are not in your library. Default is `30`. One scan takes about 15-16 minutes, so 30 misses is roughly 7.5-8 hours.
* `SAVE_TRACKS_IN_SYSTEM`: `1` also saves a copy to the `music/` folder, `0` only uploads through rclone.
* `PROXY_URL`: proxy for downloading tracks from the downloader site. Leave it empty if you do not need one.
* `DOWNLOAD_TIMEOUT_RETRY`: how many times to retry a failed GET request.
* `DOWNLOAD_TIMEOUT`: request timeout in seconds.
* `RCLONE_PROXY`: proxy for rclone. Leave it empty if you do not need one.
* `RCLONE_REMOTE_PATH`: remote and path in `remote:path` form. `yadisk_soundcloud:` is the remote root, `yadisk_soundcloud:soundcloud` is the `soundcloud` folder inside it.
* `TELEGRAM_TOKEN`, `TELEGRAM_CHAT_ID`: bot credentials. Leave them as is if you do not want notifications.

---

## Installation and launch 🚀

Dependencies are managed with **Poetry**. rclone must also be installed and available in `PATH`.

### 1. Install dependencies

```bash
poetry install
```

### 2. Run the script

The script must be started through `main.py`.

**With the poetry environment:**

```bash
poetry run python main.py
```

**With an activated shell:**

```bash
poetry shell
python main.py
```

### 3. Autostart

1. Create the service file:

```bash
sudo nano /etc/systemd/system/yanscloud.service
```

2. Paste the configuration. Replace `<USER>` with your username and `<PATH>` with the absolute path to the project:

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
# Make sure the paths to venv and main.py are correct
ExecStart=<PATH>/.venv/bin/python <PATH>/main.py
Restart=on-failure
RestartSec=60
RestartPreventExitStatus=45 46

[Install]
WantedBy=multi-user.target
```

If systemd cannot find `rclone`, add its path to the `[Service]` section, for example:

```ini
Environment=PATH=/usr/local/bin:/usr/bin:/bin
```

3. Set the permissions if you do not run as root:

```bash
sudo chown -R <USER>:<USER> <PATH>
```

4. Enable the service:

```bash
sudo systemctl daemon-reload
sudo systemctl enable yanscloud.service
sudo systemctl start yanscloud.service

# Live logs:
sudo journalctl -u yanscloud.service -f -e
```

---

## Good to know 📌

* `music.db`: the database of tracks that were already processed.
* `music/`: local copies when `SAVE_TRACKS_IN_SYSTEM` is on.
* `logs/`: logs. Files older than 7 days are removed on startup.
* `app.lock`: created when the script stops because of an error. Remove it after fixing the cause, otherwise the script will not start again.
* Exit codes `45` and `46` mean the script is locked. That is why systemd uses `RestartPreventExitStatus=45 46`.
