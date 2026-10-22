import asyncio
import io
import os
from src.logger import logger

import src.shared


class RClone:
    def __init__(self):
        self.remote_path = src.shared.RCLONE_REMOTE_PATH.rstrip("/")

        if ":" not in self.remote_path:
            raise ValueError(
                "RCLONE_REMOTE_PATH must look like 'remote:path'"
            )

        self.remote_name = self.remote_path.split(":", 1)[0]
        self.proxy = src.shared.RCLONE_PROXY

    async def _run(
            self,
            *args: str,
            input_data: bytes | None = None,
    ) -> bytes:
        env = os.environ.copy()

        proxy_vars = (
            "HTTP_PROXY",
            "HTTPS_PROXY",
            "http_proxy",
            "https_proxy",
            "NO_PROXY",
            "no_proxy",
        )

        for name in proxy_vars:
            env.pop(name, None)

        if self.proxy:
            env["HTTP_PROXY"] = self.proxy
            env["HTTPS_PROXY"] = self.proxy
            env["http_proxy"] = self.proxy
            env["https_proxy"] = self.proxy

        proc = await asyncio.create_subprocess_exec(
            "rclone",
            *args,
            stdin=(
                asyncio.subprocess.PIPE
                if input_data is not None
                else asyncio.subprocess.DEVNULL
            ),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=env,
        )

        stdout, stderr = await proc.communicate(input=input_data)

        if proc.returncode != 0:
            raise RuntimeError(
                f"Rclone command failed: {' '.join(args)}\n"
                f"{stderr.decode(errors='replace').strip()}"
            )

        return stdout

    async def check(self) -> bool:
        try:
            logger.info(f"checking: {self.remote_name}")
            await self._run("lsd", f"{self.remote_name}:")
            return True
        except (FileNotFoundError, RuntimeError):
            return False

    async def create_folders(self):
        await self._run("mkdir", self.remote_path)

    async def upload(self, file: io.BytesIO, filename: str):
        if not filename or filename.startswith("/"):
            raise ValueError("Expected a relative filename")

        if ".." in filename.split("/"):
            raise ValueError("Parent-directory traversal is not allowed")

        file.seek(0)

        if self.remote_path.endswith(":"):
            target_path = f"{self.remote_path}{filename}"
        else:
            target_path = f"{self.remote_path}/{filename}"

        await self._run(
            "rcat",
            target_path,
            input_data=file.read(),
        )

rclone = RClone()
