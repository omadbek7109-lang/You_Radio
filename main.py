import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode

import library
from bot import router
from config import CFG
from player import Radio


async def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s: %(message)s")
    if not CFG.bot_token or not CFG.admin_ids:
        raise SystemExit("BOT_TOKEN va ADMIN_IDS .env faylida bo'lishi kerak")

    added = await asyncio.to_thread(library.scan)
    logging.info("music/ skanerlandi: +%s", added)

    radio = Radio()
    bot = Bot(CFG.bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher(radio=radio)  # handlerlarga `radio` argumenti sifatida uzatiladi
    dp.include_router(router)

    player_task = asyncio.create_task(radio.run())
    player_task.add_done_callback(
        lambda t: t.cancelled() or not t.exception() or logging.error("Player xato", exc_info=t.exception())
    )
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
