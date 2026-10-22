import asyncio
import io
import random
import re
from io import BytesIO
from typing import Any, cast
from urllib.parse import unquote

import aiohttp
import curl_cffi
import soundcloudpy
from bs4 import BeautifulSoup
from curl_cffi import Response
from curl_cffi.requests.exceptions import RequestException

from src.logger import logger
import src.shared

BASE_URL = "https://soundcloudmate.com"
BASE_PAGE = f"{BASE_URL}/en1"


def clamp(value: int, min_val: int, max_val: int):
    return max(min_val, min(value, max_val))


class SC:
    def __init__(self):
        self.session: aiohttp.ClientSession | None = None
        self.api: soundcloudpy.SoundcloudAsyncAPI | None = None
        self.me: dict | None = None

        self.download_session: curl_cffi.AsyncSession | None = None

    async def init(self):
        self.session = aiohttp.ClientSession()
        self.api = soundcloudpy.SoundcloudAsyncAPI(src.shared.AUTH_TOKEN, src.shared.CLIENT_ID, self.session)

        await self.api.login()

        self.me = await self.api.get_account_details()

        if src.shared.PROXY_URL.startswith("socks5://") or src.shared.PROXY_URL.startswith("socks5h://"):
            proxies = {
                "http": src.shared.PROXY_URL,
                "https": src.shared.PROXY_URL
            }
            self.download_session = curl_cffi.AsyncSession(impersonate="chrome", proxies=proxies, timeout=src.shared.DOWNLOAD_TIMEOUT)
        else:
            self.download_session = curl_cffi.AsyncSession(impersonate="chrome", timeout=src.shared.DOWNLOAD_TIMEOUT)

    async def get_tracks(self) -> list[dict[str, Any]]:
        return [item async for item in self.api.get_track_details_liked(self.me["id"])]

    async def close(self):
        if self.download_session is not None:
            await self.download_session.close()
            self.download_session = None

        if self.session is not None:
            await self.session.close()
            self.session = None

    async def _retry_get(self, url: str, **kwargs) -> Response | None:
        for attempt in range(clamp(src.shared.DOWNLOAD_TIMEOUT_RETRY, 1, 100)):
            try:
                logger.info(f"trying to get {url} with {attempt} attempt")
                response: Response = await self.download_session.get(url, **kwargs)
                if response.status_code not in [200, 201, 202, 203, 204, 205, 206]:
                    logger.error(f"got {response.status_code} from {url}")
                    await asyncio.sleep(random.uniform(4, 8))
                    continue
                return response
            except RequestException as e:
                error_msg = str(e)
                if getattr(e, "code", None) == 28 or "curl: (28)" in error_msg or "ErrCode: 28" in error_msg:
                    logger.error(f"received timeout ({e}) for {url} on {attempt} attempt")
                else:
                    logger.exception(f"something went wrong on downloading {url}", exc_info=e)
                await asyncio.sleep(random.uniform(15, 30))
            except KeyboardInterrupt:
                return None
            except SystemExit:
                return None
            except Exception as e:
                logger.exception(f"received {e} on {attempt} for {url}", exc_info=e)
                await asyncio.sleep(random.uniform(4, 8))
        return None

    async def download_track(self, sc_url: str) -> tuple[None, None] | tuple[None, str] | tuple[BytesIO, str]:
        try:
            # step 1: Get token
            logger.info(f"{sc_url} | step 1 : getting token")
            r = await self._retry_get(BASE_PAGE, timeout=60)
            if not r:
                logger.warning(f"response is empty")
                return None, "failed download"
            if not r.ok:
                logger.warning(f"an {r.status_code} code has occurred")
                return None, "failed download"
            soup = BeautifulSoup(r.text, 'html.parser')
            form = soup.find('form', {'name': 'formurl'})

            hidden_input = form.find('input', {'type': 'hidden'})
            token_name = hidden_input.get('name')
            token_value = hidden_input.get('value')

            # step 2: Action POST
            logger.info(f"{sc_url} | step 2 : posting action")

            multipart = curl_cffi.CurlMime.from_list([
                {'name': 'url', 'data': sc_url.encode()},
                {'name': token_name, 'data': token_value.encode()}
            ])

            try:
                res_action = await self.download_session.post(
                    f"{BASE_URL}/action",
                    multipart=multipart,
                    headers={'Referer': BASE_PAGE, 'Origin': BASE_URL},
                    timeout=45
                )
                if not res_action.ok:
                    logger.warning(f"an {res_action.status_code} code has occurred")
                    return None, "failed download"
            finally:
                multipart.close()

            action_data = res_action.json()

            if 'html' not in action_data:
                logger.error(f"{sc_url} | unexpected action response: {action_data}")
                return None, "failed download"

            inner_soup = BeautifulSoup(action_data['html'], 'html.parser')
            form_track = inner_soup.find('form', {'name': 'submitapurl'})

            payload = {
                'data': form_track.find('input', {'name': 'data'}).get('value'),
                'base': form_track.find('input', {'name': 'base'}).get('value'),
                'token': form_track.find('input', {'name': 'token'}).get('value')
            }

            # step 3: Track POST
            logger.info(f"{sc_url} | step 3 : posting track")

            multipart = curl_cffi.CurlMime.from_list([
                {'name': name, 'data': value.encode()}
                for name, value in payload.items()
            ])

            try:
                res_track = await self.download_session.post(
                    f"{BASE_URL}/action/track",
                    multipart=multipart,
                    headers={'Referer': BASE_PAGE, 'Origin': BASE_URL},
                    timeout=45
                )
                if not res_track.ok:
                    logger.warning(f"an {res_track.status_code} code has occurred")
                    return None, "failed download"
            finally:
                multipart.close()

            track_data = res_track.json()

            if 'data' not in track_data:
                return None, "failed download"

            final_soup = BeautifulSoup(track_data['data'], 'html.parser')
            download_button = final_soup.find(name='a', string=re.compile("Download Mp3", re.I))

            if not download_button:
                logger.error(f"{sc_url} | download link not found")
                return None, "failed download"

            download_link = download_button.get('href')
            if not download_link:
                return None, "failed download"

            # step 4: Download file
            logger.info(f"{sc_url} | step 4 : downloading file")
            res_file = await self._retry_get(download_link, timeout=85)

            if not res_file:
                return None, "failed download"

            file_content = cast(bytes, res_file.content)

            content_disp = res_file.headers.get('content-disposition')
            match = re.search(r'filename="(.+)"', content_disp) if content_disp else None
            filename = unquote(match.group(1)) if match else "track.mp3"
            filename = re.sub(r'[\\/*?:"<>|]', "", filename)

            file_io = io.BytesIO(file_content)
            file_io.name = filename
            file_io.seek(0)

            return file_io, filename
        except KeyboardInterrupt:
            return None, None
        except SystemExit:
            return None, None
        except Exception as e:
            logger.exception(f"exception on download {sc_url}", exc_info=e)
            return None, None


soundcloud = SC()
