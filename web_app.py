import asyncio
import logging
from contextlib import asynccontextmanager

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import MenuButtonDefault
from fastapi import FastAPI

from bot import (
    BOT_TOKEN,
    WHEEL_APP_URL,
    battle_watcher_loop,
    init_db,
    reminder_loop,
    router,
    sprint_watcher_loop,
)
from wheel_app.main import app as wheel_fastapi_app, init_db as init_wheel_db

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    init_wheel_db()

    bot = Bot(
        token=BOT_TOKEN,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = Dispatcher(storage=MemoryStorage())
    dp.include_router(router)

    await bot.delete_webhook(drop_pending_updates=True)
    try:
        import bot as bot_mod

        me = await bot.get_me()
        bot_mod.BOT_USERNAME = me.username or ""
    except Exception:
        pass
    try:
        await bot.set_chat_menu_button(menu_button=MenuButtonDefault())
    except Exception as e:
        logger.warning("Menu button o'rnatilmadi: %s", e)
    polling_task = asyncio.create_task(
        dp.start_polling(
            bot,
            handle_signals=False,
            allowed_updates=dp.resolve_used_update_types(),
        )
    )
    reminder_task = asyncio.create_task(reminder_loop(bot))
    sprint_task = asyncio.create_task(sprint_watcher_loop(bot))
    battle_task = asyncio.create_task(battle_watcher_loop(bot))
    logger.info("Bot va Omad Charxpalagi Mini App ishga tushdi!")
    try:
        yield
    finally:
        polling_task.cancel()
        reminder_task.cancel()
        sprint_task.cancel()
        battle_task.cancel()
        await bot.session.close()


app = FastAPI(title="Giveaway Bot & Omad Charxpalagi Mini App", lifespan=lifespan)
app.mount("/", wheel_fastapi_app)
