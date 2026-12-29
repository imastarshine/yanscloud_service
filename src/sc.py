import asyncio
import base64
import io
import json
import random
import re
from io import BytesIO
from typing import Any, cast
from urllib.parse import unquote, urljoin

import aiohttp
import curl_cffi
import soundcloudpy
from bs4 import BeautifulSoup
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from curl_cffi import Response
from curl_cffi.requests.exceptions import RequestException

from src.logger import logger
import src.shared

BASE_URL = "https://soundloadmate.com"
BASE_PAGE = f"{BASE_URL}/zh-cnAB"
PAGE_HEADERS = {
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
}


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

    @staticmethod
    def _create_key_pair() -> tuple[rsa.RSAPrivateKey, str]:
        private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        public_der = private_key.public_key().public_bytes(
            serialization.Encoding.DER,
            serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        return private_key, base64.b64encode(public_der).decode()

    @staticmethod
    def _sign_ticket(private_key: rsa.RSAPrivateKey, ticket: str) -> str:
        signature = private_key.sign(
            ticket.encode("utf-8"),
            padding.PKCS1v15(),
            hashes.SHA256(),
        )
        return base64.b64encode(signature).decode()

    async def _request_ticket(self, public_key: str) -> str | None:
        try:
            res = await self.download_session.post(
                f"{BASE_URL}/action/token",
                data={"verification_key": public_key},
                headers={
                    "Referer": BASE_PAGE,
                    "Origin": BASE_URL,
                    "Accept": "application/json",
                },
                timeout=45,
            )
        except RequestException as e:
            logger.exception(f"failed to request download token: {e}", exc_info=e)
            return None

        if not res.ok:
            logger.warning(f"an {res.status_code} code has occurred on token request: {res.text[:500]}")
            return None

        try:
            payload = res.json()
        except Exception as e:
            logger.error(f"invalid json from token request: {e}")
            return None

        ticket = payload.get("ticket") if isinstance(payload, dict) else None
        if not ticket:
            logger.error(f"token response has no ticket: {payload}")
            return None
        return str(ticket)

    async def _post_json(
        self,
        path: str,
        data: dict[str, str],
        private_key: rsa.RSAPrivateKey,
        ticket: str,
        timeout: int = 45,
    ) -> dict[str, Any] | None:
        try:
            res = await self.download_session.post(
                f"{BASE_URL}{path}",
                data=data,
                headers={
                    "Referer": BASE_PAGE,
                    "Origin": BASE_URL,
                    "Accept": "application/json",
                    "X-Download-Ticket": ticket,
                    "X-Download-Proof": self._sign_ticket(private_key, ticket),
                },
                timeout=timeout,
            )
        except RequestException as e:
            logger.exception(f"request to {path} failed: {e}", exc_info=e)
            return None

        if not res.ok:
            logger.warning(f"an {res.status_code} code has occurred on {path}: {res.text[:500]}")
            return None

        try:
            payload = res.json()
        except Exception as e:
            logger.error(f"invalid json from {path}: {e}")
            return None

        if not isinstance(payload, dict):
            logger.error(f"unexpected response from {path}: {payload}")
            return None
        return payload

    async def _lookup(
        self,
        sc_url: str,
        private_key: rsa.RSAPrivateKey,
        public_key: str,
    ) -> dict[str, Any] | None:
        ticket = await self._request_ticket(public_key)
        if not ticket:
            return None
        return await self._post_json("/action", {"url": sc_url}, private_key, ticket, timeout=60)

    @staticmethod
    def _parse_track_form(form) -> dict[str, str] | None:
        data_input = form.find("input", {"name": "data"})
        base_input = form.find("input", {"name": "base"})
        if not data_input or not base_input:
            return None

        data_value = data_input.get("value")
        base_value = base_input.get("value")
        track_ticket = data_input.get("data-track")
        if not data_value or not base_value or not track_ticket:
            return None

        return {
            "data": str(data_value),
            "base": str(base_value),
            "ticket": str(track_ticket),
        }

    @staticmethod
    def _decode_track_id(data_value: str) -> str | None:
        try:
            padded = data_value + "=" * (-len(data_value) % 4)
            payload = json.loads(base64.b64decode(padded))
            track_id = payload.get("id")
            return str(track_id) if track_id is not None else None
        except Exception:
            return None

    @classmethod
    def _find_track_form(cls, html: str, track_id: str | None = None) -> dict[str, str] | None:
        soup = BeautifulSoup(html, "html.parser")
        forms = soup.find_all("form", {"name": "submitapurl"})

        if track_id is not None:
            for form in forms:
                data_input = form.find("input", {"name": "data"})
                if not data_input:
                    continue
                if cls._decode_track_id(str(data_input.get("value") or "")) == track_id:
                    parsed = cls._parse_track_form(form)
                    if parsed:
                        return parsed

        for form in forms:
            parsed = cls._parse_track_form(form)
            if parsed:
                return parsed
        return None

    async def _submit_track(
        self,
        form: dict[str, str],
        private_key: rsa.RSAPrivateKey,
    ) -> dict[str, Any] | None:
        return await self._post_json(
            "/action/track",
            {"data": form["data"], "base": form["base"]},
            private_key,
            form["ticket"],
        )

    @staticmethod
    def _find_mp3_link(html: str) -> str | None:
        soup = BeautifulSoup(html, "html.parser")
        for link in soup.find_all("a", href=True):
            text = link.get_text(" ", strip=True)
            if "mp3" in text.lower() or "mp3" in str(link.get("href")).lower():
                return str(link.get("href"))
        return None

    async def download_track(self, sc_url: str) -> tuple[None, None] | tuple[None, str] | tuple[BytesIO, str]:
        try:
            # step 1: Load page and get a signed download ticket
            logger.info(f"{sc_url} | step 1 : getting token")
            r = await self._retry_get(BASE_PAGE, timeout=60, headers=PAGE_HEADERS)
            if not r:
                logger.warning(f"response is empty")
                return None, "failed download"
            if not r.ok:
                logger.warning(f"an {r.status_code} code has occurred")
                return None, "failed download"

            private_key, public_key = await asyncio.to_thread(self._create_key_pair)

            # step 2: Look up the track and get the signed track form
            logger.info(f"{sc_url} | step 2 : authorizing lookup")
            action_data = await self._lookup(sc_url, private_key, public_key)
            if not action_data:
                return None, "failed download"
            if action_data.get("error") or not action_data.get("success"):
                logger.error(
                    f"{sc_url} | lookup failed: "
                    f"{action_data.get('error_code')} {action_data.get('message')}"
                )
                return None, "failed download"
            if "html" not in action_data:
                logger.error(f"{sc_url} | unexpected action response: {action_data}")
                return None, "failed download"

            form = self._find_track_form(str(action_data["html"]))
            if not form:
                logger.error(f"{sc_url} | track form not found")
                return None, "failed download"

            # step 3: Submit the track form
            logger.info(f"{sc_url} | step 3 : posting track")
            track_data = await self._submit_track(form, private_key)
            if track_data and track_data.get("error_code") == "expired_ticket":
                logger.info(f"{sc_url} | ticket expired, renewing lookup")
                track_id = self._decode_track_id(form["data"])
                renewed = await self._lookup(form["base"], private_key, public_key)
                renewed_form = None
                if renewed and renewed.get("html"):
                    renewed_form = self._find_track_form(str(renewed["html"]), track_id)
                if not renewed_form:
                    logger.error(f"{sc_url} | failed to renew ticket")
                    return None, "failed download"
                form = renewed_form
                track_data = await self._submit_track(form, private_key)

            if not track_data:
                return None, "failed download"
            if track_data.get("error"):
                logger.error(
                    f"{sc_url} | track request failed: "
                    f"{track_data.get('error_code')} {track_data.get('message')}"
                )
                return None, "failed download"
            if "data" not in track_data:
                logger.error(f"{sc_url} | no data in track response: {track_data}")
                return None, "failed download"

            download_link = self._find_mp3_link(str(track_data["data"]))
            if not download_link:
                logger.error(f"{sc_url} | download link not found")
                return None, "failed download"
            download_link = urljoin(BASE_URL, download_link)

            # step 4: Download file
            logger.info(f"{sc_url} | step 4 : downloading file")
            res_file = await self._retry_get(download_link, timeout=85)

            if not res_file:
                return None, "failed download"

            file_content = cast(bytes, res_file.content)
            if not file_content:
                logger.error(f"{sc_url} | downloaded file is empty")
                return None, "failed download"

            content_disp = res_file.headers.get('content-disposition')
            filename = "track.mp3"
            if content_disp:
                match = re.search(r"filename\*\s*=\s*(?:UTF-8|utf-8)''([^;]+)", content_disp)
                if not match:
                    match = re.search(r'filename="?([^";]+)"?', content_disp)
                if match:
                    filename = unquote(match.group(1).strip().strip('"'))
            filename = re.sub(r'[\\/*?:"<>|]', "", filename).strip() or "track.mp3"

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
