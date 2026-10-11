# main.py
import asyncio
import html
import logging
import sqlite3
from datetime import datetime
from aiogram import Bot, Dispatcher, F
from aiogram.types import (
    Message,
    ReplyKeyboardMarkup,
    KeyboardButton,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    CallbackQuery
)
from aiogram.filters import CommandStart
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.aiohttp import AiohttpSession
from apscheduler.schedulers.asyncio import AsyncIOScheduler

import config
import database as db
from bot_quiz import router as quiz_router

logging.basicConfig(level=getattr(logging, config.LOG_LEVEL, logging.INFO))

dp = Dispatcher()
dp.include_router(quiz_router)
scheduler = AsyncIOScheduler()


def get_main_keyboard():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="🔥 Мой Стрик"), KeyboardButton(text="📊 Статистика")],
            [KeyboardButton(text="📚 Все изученные слова"), KeyboardButton(text="📖 Сменить уровень")]
        ],
        resize_keyboard=True
    )


def get_quiz_inline_keyboard(quiz_type: str):
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="✍️ Пройти тест", callback_data=f"start_quiz:{quiz_type}")]
        ]
    )


@dp.message(CommandStart())
async def cmd_start(message: Message):
    try:
        db.register_user(message.from_user.id)
        stats = db.get_user_stats(message.from_user.id)
        level = stats.get('level', 'A1')
        level_name = config.LEVELS.get(level, level)

        await message.answer(
            f"Привет, {html.escape(message.from_user.first_name)}! 🇩🇪\n"
            f"Я твой тренажер немецкого языка.\n\n"
            f"📊 Твой текущий уровень: <b>{level} ({level_name})</b>\n"
            f"📚 Изучено слов: {stats.get('total_words', 0)}\n"
            f"🔥 Стрик: {stats.get('streak', 0)} дней\n\n"
            f"📋 Расписание:\n"
            f"• Пн - Сб: {config.WORDS_PER_DAY.get(level, 15)} новых слов в день + тест\n"
            f"• Вс: День повторения, тест за неделю\n\n"
            f"Используй кнопки ниже для управления!",
            reply_markup=get_main_keyboard()
        )
    except Exception as e:
        logging.error(f"Ошибка в cmd_start: {e}")
        await message.answer("Произошла ошибка при запуске. Попробуйте позже.")


@dp.message(F.text == "🔥 Мой Стрик")
async def show_streak(message: Message):
    try:
        stats = db.get_user_stats(message.from_user.id)
        if stats:
            await message.answer(
                f"🔥 <b>Твой стрик:</b> {stats['streak']} дней непрерывных занятий!\n"
                f"📚 <b>Всего слов:</b> {stats['total_words']}"
            )
        else:
            await message.answer("Начни заниматься, чтобы увидеть статистику!")
    except Exception as e:
        logging.error(f"Ошибка в show_streak: {e}")
        await message.answer("Произошла ошибка. Попробуйте позже.")


@dp.message(F.text == "📊 Статистика")
async def show_stats(message: Message):
    try:
        stats = db.get_user_stats(message.from_user.id)
        if stats:
            await message.answer(
                f"📊 <b>Твоя статистика:</b>\n\n"
                f"📚 Всего изучено слов: {stats['total_words']}\n"
                f"🔥 Стрик: {stats['streak']} дней\n"
                f"📖 Уровень: {stats['level']} ({config.LEVELS.get(stats['level'], stats['level'])})\n"
                f"✅ Правильных ответов: {stats['correct_answers']}\n"
                f"❌ Неправильных ответов: {stats['total_answers'] - stats['correct_answers']}"
            )
        else:
            await message.answer("Начни заниматься, чтобы увидеть статистику!")
    except Exception as e:
        logging.error(f"Ошибка в show_stats: {e}")
        await message.answer("Произошла ошибка. Попробуйте позже.")


@dp.message(F.text == "📚 Все изученные слова")
async def show_all_words(message: Message):
    try:
        words = db.get_all_learned_words(message.from_user.id)
        if not words:
            await message.answer("Ты еще не изучил ни одного слова. Дождись первой утренней рассылки!")
            return

        limit = config.MAX_WORDS_PER_MESSAGE
        text = "📚 <b>Твой изученный словарь:</b>\n\n"
        for g, r, example in words[:limit]:
            text += f"• 🇩🇪 {html.escape(g)} — 🇷🇺 {html.escape(r)}\n"
            if example:
                text += f"  📝 {html.escape(example)}\n"

        if len(words) > limit:
            text += f"\n... и еще {len(words) - limit} слов."

        await message.answer(text, reply_markup=get_quiz_inline_keyboard("all"))
    except Exception as e:
        logging.error(f"Ошибка в show_all_words: {e}")
        await message.answer("Произошла ошибка. Попробуйте позже.")


@dp.message(F.text == "📖 Сменить уровень")
async def change_level(message: Message):
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🇩🇪 A1 (Начальный)", callback_data="set_level:A1")],
            [InlineKeyboardButton(text="🇩🇪 A2 (Базовый)", callback_data="set_level:A2")],
            [InlineKeyboardButton(text="🇩🇪 B1 (Средний)", callback_data="set_level:B1")],
            [InlineKeyboardButton(text="🇩🇪 B2 (Продвинутый)", callback_data="set_level:B2")],
        ]
    )

    try:
        current_stats = db.get_user_stats(message.from_user.id)
        current_level = current_stats.get('level', 'A1') if current_stats else 'A1'

        await message.answer(
            f"📖 <b>Смена уровня</b>\n\n"
            f"Твой текущий уровень: <b>{current_level}</b>\n\n"
            f"Выбери новый уровень:",
            reply_markup=kb
        )
    except Exception as e:
        logging.error(f"Ошибка в change_level: {e}")
        await message.answer("Произошла ошибка. Попробуйте позже.")


@dp.callback_query(F.data.startswith("set_level:"))
async def handle_level_change(callback: CallbackQuery):
    try:
        new_level = callback.data.split(":")[1]
        user_id = callback.from_user.id

        if new_level not in config.LEVELS:
            await callback.answer("Неизвестный уровень", show_alert=True)
            return

        db.update_user_level(user_id, new_level)

        await callback.message.answer(
            f"✅ Уровень изменен на <b>{new_level}</b> ({config.LEVELS.get(new_level, new_level)})!\n"
            f"Завтра утром ты получишь слова нового уровня."
        )
        await callback.answer()
    except Exception as e:
        logging.error(f"Ошибка в handle_level_change: {e}")
        await callback.message.answer("Произошла ошибка. Попробуйте позже.")
        await callback.answer()


async def send_daily_distribution(bot: Bot):
    try:
        current_day = datetime.now().weekday()
        active_users = db.get_all_users()

        for user_id in active_users:
            try:
                if current_day in config.DAYS_WITH_NEW_WORDS:
                    level = db.get_user_stats(user_id).get('level', 'A1')
                    words = db.get_daily_words(user_id, count=config.WORDS_PER_DAY.get(level, 15))
                    if not words:
                        await bot.send_message(
                            user_id,
                            "📚 Поздравляю! Ты выучил все доступные слова!\n"
                            "Попробуй сменить уровень для изучения новых слов."
                        )
                        continue

                    msg_text = "✨ <b>Новые слова на сегодня:</b>\n\n"
                    for g, r, example in words:
                        msg_text += f"🇩🇪 <b>{html.escape(g)}</b> — 🇷🇺 {html.escape(r)}\n"
                        if example:
                            msg_text += f"📝 {html.escape(example)}\n"
                        msg_text += "\n"

                    msg_text += "\nГотов проверить себя? 👇"
                    await bot.send_message(user_id, msg_text, reply_markup=get_quiz_inline_keyboard("daily"))

                elif current_day == config.REPEAT_DAY:
                    weekly_words = db.get_weekly_words(user_id)
                    if not weekly_words:
                        await bot.send_message(
                            user_id,
                            "📚 На этой неделе ты еще не изучал новые слова.\n"
                            "Начни с понедельника! 💪"
                        )
                        continue

                    await bot.send_message(
                        user_id,
                        "🛎 <b>Воскресное повторение!</b>\n\n"
                        f"На этой неделе ты изучил {len(weekly_words)} слов.\n"
                        "Пора закрепить материал! 👇",
                        reply_markup=get_quiz_inline_keyboard("weekly")
                    )
            except Exception as e:
                logging.error(f"Ошибка отправки пользователю {user_id}: {e}")
    except Exception as e:
        logging.error(f"Ошибка в send_daily_distribution: {e}")


async def main():
    if not config.check_config():
        return

    bot = Bot(
        token=config.TOKEN,
        default=DefaultBotProperties(parse_mode="HTML"),
        session=AiohttpSession(timeout=config.CONNECTION_TIMEOUT)
    )

    try:
        db.init_db()

        # Проверяем наличие слов
        with sqlite3.connect(config.DB_NAME) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*) FROM words")
            count = cursor.fetchone()[0]
            if count == 0:
                print("⚠️ ВНИМАНИЕ: База данных слов пуста!")
                print("Запустите скрипт add_words.py для добавления слов.")
                return

        # Проверка подключения
        try:
            me = await bot.me()
            print(f"✅ Бот подключен: @{me.username}")
        except Exception as e:
            print(f"❌ Ошибка подключения: {e}")
            return

        scheduler.add_job(
            send_daily_distribution, 'cron',
            hour=config.SCHEDULE_HOUR, minute=config.SCHEDULE_MINUTE,
            args=[bot]
        )
        scheduler.start()
        print("🤖 Бот запущен!")
        await dp.start_polling(bot)
    except Exception as e:
        logging.error(f"Ошибка в main: {e}")
        print(f"❌ Ошибка: {e}")
    finally:
        await bot.session.close()


if __name__ == '__main__':
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n👋 Бот остановлен")
    except Exception as e:
        print(f"❌ Критическая ошибка: {e}")