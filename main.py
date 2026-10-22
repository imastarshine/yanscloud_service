import asyncio
import random
from pathlib import Path

from aiogram.utils.formatting import Text, BlockQuote
import os

import src.sc
import src.db
import src.shared
import src.telegram
import src.rclone
from src.logger import cleanup_old_logs, logger
from src.classes import ExitCode


track_hits: dict[str, int] = {}
track_misses: dict[str, int] = {}

music = Path("music")
music.mkdir(parents=True, exist_ok=True)


def lock_script():
    with open("app.lock", "w") as f:
        f.write("lock")
    exit(ExitCode.LOCKED_NOW)


def check_lock():
    if os.path.exists("app.lock"):
        exit(ExitCode.ALREADY_LOCKED)


def truncate_filename(filename, max_length=150):
    # ~Yandex.Disk~ can't handle paths longer than ~255 characters. Legacy code for safety on OS that can't handle 255 characters, or 1 character handles 2 characters instead
    if len(filename) <= max_length:
        return filename

    name, ext = os.path.splitext(filename)
    available_space = max_length - len(ext) - 3

    if available_space < 10:
        return filename[:max_length - len(ext)] + ext

    half = available_space // 2

    new_name = f"{name[:half]}...{name[-half:]}{ext}"

    return new_name


async def send_with(telegram: src.telegram.Telegram, message: Text | str):
    if telegram:
        await telegram.send_log(message)


async def remote_path_unavailable(telegram: src.telegram.Telegram):
    logger.critical(f"RCLONE({src.shared.RCLONE_REMOTE_PATH}) is not available. Locking script")
    await send_with(telegram, Text(
        BlockQuote("[yanscloud_service] 🚫"),
        BlockQuote("🖋️ | Remote Path is not available. Locking script"),
    ))
    lock_script()


async def soundcloud_unavailable(telegram: src.telegram.Telegram):
    logger.critical(f"failed to init SoundCloud account. Locking script")
    await send_with(telegram, Text(
        BlockQuote("[yanscloud_service] 🚫"),
        BlockQuote(f"🖋️ | SoundCloud failed to connect. Locking script"),
    ))
    lock_script()


async def main():
    check_lock()
    cleanup_old_logs()

    telegram: src.telegram.Telegram | None = None

    if not src.shared.TELEGRAM_TOKEN or not src.shared.TELEGRAM_CHAT_ID:
        logger.warning("telegram bot is not setup")
    else:
        logger.info("creating telegram bot")
        try:
            telegram = src.telegram.Telegram()
            telegram._initialized = True
        except Exception as telegram_bot_create:
            logger.exception("failed to create telegram bot", exc_info=telegram_bot_create)
            telegram = None

    logger.info("checking rclone remote path")
    if not await src.rclone.rclone.check():
        await remote_path_unavailable(telegram)

    try:
        await src.rclone.rclone.create_folders()
    except Exception as create_folders:
        logger.exception(f"failed to create folders in remote: {create_folders}", exc_info=True)
        await remote_path_unavailable(telegram)
    logger.info("rclone is available")
    logger.info("initializing soundcloud")

    try:
        await src.sc.soundcloud.init()
    except Exception as e:
        logger.critical(f"got an error when initializing SoundCloud: {e}", exc_info=e)
        await soundcloud_unavailable(telegram)

    await src.db.database.connect()
    await src.db.database.init()

    logger.info("starting main loop")
    loop_fails = 0

    while True:

        try:
            tracks = await src.sc.soundcloud.get_tracks()
            permalink_urls = [track.get("permalink_url") for track in tracks]
            db_tracks = await src.db.database.check_many(permalink_urls)
            new_tracks = [track for track in tracks if track.get("permalink_url") not in db_tracks]
            new_tracks_permalinks = {ptrack.get("permalink_url") for ptrack in new_tracks}

            if len(new_tracks) > 0:
                logger.info(f"found {len(new_tracks)} new tracks")

            to_forget = []
            for plink in track_hits:
                if plink not in new_tracks_permalinks:
                    not_seen = track_misses.get(plink, 0)
                    track_misses[plink] = not_seen + 1

                    if not_seen + 1 >= src.shared.MIN_TRACK_MISSES_TO_FORGET:
                        logger.info(f"forgetting {plink} because it hit {not_seen + 1} hits to forget")
                        to_forget.append(plink)
                else:
                    track_misses.pop(plink, None)

            for forget in to_forget:
                track_misses.pop(forget, None)
                track_hits.pop(forget, None)

            for index, track in enumerate(new_tracks):
                permalink = track.get("permalink_url")

                if not permalink:
                    continue

                hits_count = track_hits.get(permalink, 0)
                if hits_count < src.shared.MIN_TRACK_HITS_TO_DOWNLOAD:
                    logger.info(f"track {permalink} does not have enough hits to be downloaded."
                                f" hits_count: {hits_count + 1}/{src.shared.MIN_TRACK_HITS_TO_DOWNLOAD}")
                    track_hits[permalink] = hits_count + 1
                    continue
                track_hits.pop(permalink)

                logger.info(f"downloading {permalink} | {index + 1}/{len(new_tracks)}")
                file, path = await src.sc.soundcloud.download_track(permalink)

                if path is None or path == "failed download":
                    logger.error(f"failed to download {permalink}. {path=}")
                    if path == "failed download":
                        path = "failed to download, maybe this track is geo blocked"

                    await send_with(telegram, Text(
                        BlockQuote("[yanscloud_service] ⚠️"),
                        BlockQuote(f"🖋️ | Failed to download track ({index + 1}/{len(new_tracks)}). "
                                   f"This track will be ignored on next scanning\n"
                                   f"🏷️ | {track.get('title')}\n"
                                   f"🔗 | {permalink}\n"
                                   f"⚠️ | {path}")
                    ))
                    await src.db.database.add_music(permalink, is_failed=True)
                    continue

                logger.info(f"downloaded {permalink}. uploading to {path} ({type(file)})")

                if not await src.rclone.rclone.check():
                    await remote_path_unavailable(telegram)

                if len(path) > 190:
                    old_path = path
                    path = truncate_filename(path, 160)
                    logger.warning(
                        f"path too long! Changed from '{old_path}' -> '{path}' for {permalink} and {track.get('title')}")

                if src.shared.SAVE_TRACKS_IN_SYSTEM:
                    (music / path).write_bytes(file.getvalue())
                    logger.info(f"saved track {permalink} on music folder")

                uploaded = True
                try:
                    await src.rclone.rclone.upload(file, path)
                except Exception as e:
                    logger.exception(f"an exception occurred on uploading {permalink} to rclone remote path: {e}", exc_info=True)
                    uploaded = False

                if not uploaded:
                    await send_with(telegram, Text(
                        BlockQuote("[yanscloud_service] ⚠️"),
                        BlockQuote(f"🖋️ | Failed to upload track ({index + 1}/{len(new_tracks)}). "
                                   f"This track will be ignored on next scanning\n"
                                   f"🏷️ | {track.get('title')}\n"
                                   f"🔗 | {permalink}\n"
                                   f"⚠️ | {path}")
                    ))
                    await src.db.database.add_music(permalink, is_failed=True)
                    continue

                logger.info(f"uploaded {permalink} - {path}")
                await send_with(telegram, Text(
                    BlockQuote("[yanscloud_service] 📥"),
                    BlockQuote(f"🖋️ | Downloaded track ({index + 1}/{len(new_tracks)})\n"
                               f"🏷️ | {track.get('title')}\n"
                               f"📁 | {path}\n"
                               f"🔗 | {permalink}"),
                ))

                await src.db.database.add_music(permalink, track.get('title'), path, False)
                await asyncio.sleep(random.uniform(5, 8))

            await asyncio.sleep(random.uniform(880, 960))
        except KeyboardInterrupt:
            break
        except SystemExit:
            break
        except asyncio.exceptions.CancelledError:
            break
        except Exception as e:
            loop_fails += 1
            logger.exception(f"an exception occurred on loop: {e}", exc_info=e)
            if loop_fails > 20:
                if telegram:
                    await telegram.send_log(Text(
                        BlockQuote("[yanscloud_service] 😱"),
                        BlockQuote("🖋️ | Script catches more than 20 times exception on main loop. Locking script"),
                    ))
                lock_script()

        await asyncio.sleep(25)


if __name__ == "__main__":
    asyncio.run(main())
