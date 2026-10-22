import aiogram
import src.shared
from src.logger import logger

from aiogram.utils.formatting import Text


router = aiogram.Router()


class Telegram:
    def __init__(self):
        self.bot: aiogram.Bot = aiogram.Bot(src.shared.TELEGRAM_TOKEN)
        self.dp = aiogram.Dispatcher()
        self.dp.include_router(router)
        self._initialized = False

    async def send_log(self, message: Text):
        if not self._initialized:
            return

        try:
            await self.bot.send_message(
                src.shared.TELEGRAM_CHAT_ID,
                **message.as_kwargs()
            )
        except SystemExit:
            raise SystemExit
        except SystemError:
            raise SystemError
        except KeyboardInterrupt:
            raise KeyboardInterrupt
        except Exception as e:
            logger.warning(f"an excpetion occurred on sending message: {e}", exc_info=True)
