from dotenv import load_dotenv
import os

load_dotenv()

# Soundcloud
AUTH_TOKEN = os.getenv("AUTH_TOKEN")
CLIENT_ID = os.getenv("CLIENT_ID")

# Track hits
MIN_TRACK_HITS_TO_DOWNLOAD = int(os.getenv("MIN_TRACK_HITS_TO_DOWNLOAD") or 3)
MIN_TRACK_MISSES_TO_FORGET = int(os.getenv("MIN_TRACK_MISSES_TO_FORGET") or 30)

# Track download
SAVE_TRACKS_IN_SYSTEM = os.getenv("SAVE_TRACKS_IN_SYSTEM") == "1"
PROXY_URL = os.getenv("PROXY_URL") or ""
DOWNLOAD_TIMEOUT_RETRY = int(os.getenv("DOWNLOAD_TIMEOUT_RETRY") or 3)
DOWNLOAD_TIMEOUT = int(os.getenv("DOWNLOAD_TIMEOUT") or 180)

# Rclone
RCLONE_REMOTE_PATH = os.getenv("RCLONE_REMOTE_PATH") or ""
RCLONE_PROXY = os.getenv("RCLONE_PROXY") or ""

# Telegram
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")
