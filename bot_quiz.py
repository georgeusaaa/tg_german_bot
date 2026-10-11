# bot_quiz.py
import html
import random
import sqlite3
from aiogram import Router, F
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import StatesGroup, State
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton, Message
import database as db
from config import DB_NAME

router = Router()


class QuizStates(StatesGroup):
    answering = State()


def get_quiz_options(correct_russian: str, count=4) -> list:
    """Генерирует 3 ложных варианта ответа из базы и перемешивает с правильным"""
    with sqlite3.connect(DB_NAME) as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT DISTINCT russian FROM words WHERE russian != ? ORDER BY RANDOM() LIMIT ?",
                       (correct_russian, count - 1))
        wrong_options = [row[0] for row in cursor.fetchall()]

    # Если недостаточно вариантов, добавляем дубликаты
    while len(wrong_options) < count - 1:
        wrong_options.append("???")

    options = wrong_options + [correct_russian]
    random.shuffle(options)
    return options


def make_quiz_keyboard(options: list, correct_answer: str, question_index: int) -> InlineKeyboardMarkup:
    """Создает инлайн-кнопки вариантов ответов.

    Номер вопроса в callback_data защищает от нажатия кнопок старых вопросов.
    """
    buttons = []
    for opt in options:
        is_correct = "yes" if opt == correct_answer else "no"
        buttons.append([InlineKeyboardButton(text=opt, callback_data=f"quiz_ans:{question_index}:{is_correct}")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


@router.callback_query(F.data.startswith("start_quiz:"))
async def start_quiz_handler(callback: CallbackQuery, state: FSMContext):
    user_id = callback.from_user.id
    quiz_type = callback.data.split(":")[1]

    # Сбор пула слов в зависимости от типа теста
    if quiz_type == "daily":
        words = db.get_daily_words(user_id)
    elif quiz_type == "weekly":
        words = db.get_weekly_words(user_id)
    else:  # "all"
        words = db.get_all_learned_words(user_id)

    if not words or len(words) < 2:
        await callback.message.answer(
            "⚠️ Недостаточно изученных слов для теста. Продолжай учить новые слова ежедневно!")
        await callback.answer()
        return

    # Перемешиваем слова
    shuffled_words = words.copy()
    random.shuffle(shuffled_words)

    # Инициализация FSM-хранилища сессии теста
    await state.update_data(
        words_pool=shuffled_words,
        current_index=0,
        score=0,
        total=len(shuffled_words),
        show_examples=False  # По умолчанию не показываем примеры
    )

    await callback.answer()
    await send_next_question(callback.message, state)


async def send_next_question(message: Message, state: FSMContext):
    data = await state.get_data()
    pool = data.get('words_pool', [])
    idx = data.get('current_index', 0)
    total = data.get('total', 0)

    # Если ответили на все вопросы
    if idx >= total or not pool:
        score = data.get('score', 0)
        total = data.get('total', 0)
        user_id = message.chat.id

        if total > 0:
            # Обновляем стрик
            new_streak = db.update_streak(user_id)

            # Получаем статистику пользователя
            stats = db.get_user_stats(user_id)

            await message.answer(
                f"🏁 <b>Тест завершен!</b>\n\n"
                f"📊 Результат: {score} из {total} правильных ответов.\n"
                f"🔥 Твой стрик: <b>{new_streak} дней</b> непрерывных занятий!\n"
                f"📚 Всего изучено слов: {stats.get('total_words', 0)}\n"
                f"🎯 Точность: {round(stats.get('correct_answers', 0) / max(1, stats.get('total_answers', 1)) * 100)}%"
            )
        else:
            await message.answer("Тест завершен!")

        await state.clear()
        return

    german_word, correct_russian, example = pool[idx]
    options = get_quiz_options(correct_russian)
    kb = make_quiz_keyboard(options, correct_answer=correct_russian, question_index=idx)

    await state.set_state(QuizStates.answering)

    # Формируем сообщение
    question_text = f"❓ Вопрос {idx + 1} из {total}\n\n"
    question_text += f"🇩🇪 <b>{html.escape(german_word)}</b>\n\n"
    question_text += "Как переводится это слово?"

    # Добавляем подсказку с примером, если включено
    if data.get('show_examples', False) and example:
        question_text += f"\n\n💡 Пример: {html.escape(example)}"

    await message.answer(question_text, reply_markup=kb)


@router.callback_query(QuizStates.answering, F.data.startswith("quiz_ans:"))
async def handle_answer(callback: CallbackQuery, state: FSMContext):
    _, question_index, is_correct = callback.data.split(":")
    data = await state.get_data()

    score = data.get('score', 0)
    idx = data.get('current_index', 0)
    pool = data.get('words_pool', [])

    # Кнопка от уже отвеченного вопроса — игнорируем, чтобы не сбить счёт
    if int(question_index) != idx or idx >= len(pool):
        await callback.answer("Этот вопрос уже отвечен")
        return

    german_word, correct_russian, example = pool[idx]
    db.record_answer(callback.from_user.id, is_correct == "yes")

    if is_correct == "yes":
        score += 1
        await callback.message.answer("✅ <b>Правильно!</b> 🎉")
    else:
        response = "❌ <b>Неверно.</b>\n\n"
        response += f"Правильно: <b>{html.escape(german_word)}</b> — это <b>{html.escape(correct_russian)}</b>"
        if example:
            response += f"\n\n📝 Пример: {html.escape(example)}"
        await callback.message.answer(response)

    await state.update_data(score=score, current_index=idx + 1)

    await callback.answer()
    await send_next_question(callback.message, state)


@router.callback_query(F.data == "toggle_examples")
async def toggle_examples(callback: CallbackQuery, state: FSMContext):
    """Переключает показ примеров в тесте"""
    data = await state.get_data()
    current = data.get('show_examples', False)
    await state.update_data(show_examples=not current)

    status = "включен" if not current else "выключен"
    await callback.message.answer(f"💡 Показ примеров {status}")
    await callback.answer()