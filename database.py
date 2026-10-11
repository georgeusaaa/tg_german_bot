# database.py
import sqlite3
from datetime import date, timedelta
from config import DB_NAME


def init_db():
    """Инициализация базы данных и создание таблиц"""
    with sqlite3.connect(DB_NAME) as conn:
        cursor = conn.cursor()

        # Таблица пользователей
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                streak INTEGER DEFAULT 0,
                last_activity_date TEXT
            )
        ''')

        # Проверяем и добавляем столбец level если его нет
        cursor.execute("PRAGMA table_info(users)")
        columns = [column[1] for column in cursor.fetchall()]
        if 'level' not in columns:
            cursor.execute('ALTER TABLE users ADD COLUMN level TEXT DEFAULT "A1"')
            print("✅ Добавлен столбец level в таблицу users")

        # Таблица слов (с примерами)
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS words (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                german TEXT NOT NULL,
                russian TEXT NOT NULL,
                level TEXT NOT NULL,
                example TEXT
            )
        ''')

        # Проверяем, существует ли столбец example, если нет - добавляем
        cursor.execute("PRAGMA table_info(words)")
        columns = [column[1] for column in cursor.fetchall()]
        if 'example' not in columns:
            cursor.execute('ALTER TABLE words ADD COLUMN example TEXT')
            print("✅ Добавлен столбец example в таблицу words")

        # Таблица связи пользователей и полученных слов
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS user_words (
                user_id INTEGER,
                word_id INTEGER,
                assigned_date TEXT,
                PRIMARY KEY (user_id, word_id),
                FOREIGN KEY (user_id) REFERENCES users(user_id),
                FOREIGN KEY (word_id) REFERENCES words(id)
            )
        ''')

        # Таблица для статистики пользователя
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS user_stats (
                user_id INTEGER PRIMARY KEY,
                total_words INTEGER DEFAULT 0,
                correct_answers INTEGER DEFAULT 0,
                total_answers INTEGER DEFAULT 0,
                FOREIGN KEY (user_id) REFERENCES users(user_id)
            )
        ''')

        _deduplicate_words(cursor)

        # Уникальный индекс: повторный запуск add_words.py больше не создаёт дубликаты
        cursor.execute('''
            CREATE UNIQUE INDEX IF NOT EXISTS ux_words_german_russian_level
            ON words (german, russian, level)
        ''')

        conn.commit()


def _deduplicate_words(cursor):
    """Удаляет дубликаты слов, оставшиеся от старых запусков add_words.py.

    Выданные пользователям слова переносятся на сохраняемую копию,
    чтобы не потерять историю изучения.
    """
    cursor.execute('''
        SELECT COUNT(*) FROM words
        WHERE id NOT IN (SELECT MIN(id) FROM words GROUP BY german, russian, level)
    ''')
    duplicates = cursor.fetchone()[0]
    if not duplicates:
        return

    cursor.execute('''
        UPDATE OR IGNORE user_words SET word_id = (
            SELECT MIN(w2.id) FROM words w1
            JOIN words w2
              ON w1.german = w2.german AND w1.russian = w2.russian AND w1.level = w2.level
            WHERE w1.id = user_words.word_id
        )
    ''')
    cursor.execute('''
        DELETE FROM user_words
        WHERE word_id NOT IN (SELECT MIN(id) FROM words GROUP BY german, russian, level)
    ''')
    cursor.execute('''
        DELETE FROM words
        WHERE id NOT IN (SELECT MIN(id) FROM words GROUP BY german, russian, level)
    ''')
    print(f"✅ Удалено дубликатов слов: {duplicates}")


def register_user(user_id: int):
    """Регистрация нового пользователя"""
    with sqlite3.connect(DB_NAME) as conn:
        cursor = conn.cursor()
        cursor.execute('INSERT OR IGNORE INTO users (user_id) VALUES (?)', (user_id,))
        cursor.execute('INSERT OR IGNORE INTO user_stats (user_id) VALUES (?)', (user_id,))
        conn.commit()


def get_all_users() -> list:
    """Возвращает список ID всех зарегистрированных пользователей для рассылки"""
    with sqlite3.connect(DB_NAME) as conn:
        cursor = conn.cursor()
        cursor.execute('SELECT user_id FROM users')
        return [row[0] for row in cursor.fetchall()]


def get_words_by_level(user_id: int, level: str, count: int = 15) -> list:
    """Получает слова определенного уровня для пользователя"""
    today = str(date.today())
    with sqlite3.connect(DB_NAME) as conn:
        cursor = conn.cursor()

        # Проверяем, выдавали ли уже слова на сегодня
        cursor.execute('''
            SELECT w.german, w.russian, w.example FROM words w
            JOIN user_words uw ON w.id = uw.word_id
            WHERE uw.user_id = ? AND uw.assigned_date = ?
        ''', (user_id, today))
        already_assigned = cursor.fetchall()

        if already_assigned:
            return already_assigned

        # Берем новые слова нужного уровня
        cursor.execute('''
            SELECT id, german, russian, example FROM words
            WHERE level = ? 
            AND id NOT IN (SELECT word_id FROM user_words WHERE user_id = ?)
            LIMIT ?
        ''', (level, user_id, count))
        new_words = cursor.fetchall()

        if not new_words:
            return []

        # Записываем их в историю пользователя
        for word_id, _, _, _ in new_words:
            cursor.execute('''
                INSERT INTO user_words (user_id, word_id, assigned_date)
                VALUES (?, ?, ?)
            ''', (user_id, word_id, today))
        conn.commit()

        return [(w[1], w[2], w[3]) for w in new_words]


def get_daily_words(user_id: int, count: int = 15) -> list:
    """Получает слова для пользователя на основе его уровня"""
    with sqlite3.connect(DB_NAME) as conn:
        cursor = conn.cursor()
        cursor.execute('SELECT level FROM users WHERE user_id = ?', (user_id,))
        result = cursor.fetchone()
        level = result[0] if result else 'A1'

    return get_words_by_level(user_id, level, count)


def get_weekly_words(user_id: int) -> list:
    """Возвращает слова, полученные пользователем за последние 7 дней"""
    today = date.today()
    week_ago = today - timedelta(days=7)

    with sqlite3.connect(DB_NAME) as conn:
        cursor = conn.cursor()
        cursor.execute('''
            SELECT w.german, w.russian, w.example FROM words w
            JOIN user_words uw ON w.id = uw.word_id
            WHERE uw.user_id = ? AND uw.assigned_date >= ?
        ''', (user_id, str(week_ago)))
        return cursor.fetchall()


def get_all_learned_words(user_id: int) -> list:
    """Возвращает все слова, которые пользователь уже получал"""
    with sqlite3.connect(DB_NAME) as conn:
        cursor = conn.cursor()
        cursor.execute('''
            SELECT w.german, w.russian, w.example FROM words w
            JOIN user_words uw ON w.id = uw.word_id
            WHERE uw.user_id = ?
            ORDER BY uw.assigned_date DESC
        ''', (user_id,))
        return cursor.fetchall()


def update_streak(user_id: int) -> int:
    """Обновляет стрик при успешном окончании теста"""
    today = date.today()
    yesterday = today - timedelta(days=1)

    with sqlite3.connect(DB_NAME) as conn:
        cursor = conn.cursor()
        cursor.execute('SELECT streak, last_activity_date FROM users WHERE user_id = ?', (user_id,))
        res = cursor.fetchone()

        if not res:
            return 0

        streak, last_date_str = res

        # Обновляем количество изученных слов
        cursor.execute('''
            UPDATE user_stats 
            SET total_words = (
                SELECT COUNT(*) FROM user_words WHERE user_id = ?
            )
            WHERE user_id = ?
        ''', (user_id, user_id))

        if last_date_str == str(today):
            return streak

        if last_date_str == str(yesterday):
            new_streak = streak + 1
        else:
            new_streak = 1

        cursor.execute('''
            UPDATE users 
            SET streak = ?, last_activity_date = ? 
            WHERE user_id = ?
        ''', (new_streak, str(today), user_id))
        conn.commit()
        return new_streak


def record_answer(user_id: int, is_correct: bool):
    """Учитывает ответ в тесте для статистики точности"""
    with sqlite3.connect(DB_NAME) as conn:
        cursor = conn.cursor()
        cursor.execute('''
            UPDATE user_stats
            SET total_answers = total_answers + 1,
                correct_answers = correct_answers + ?
            WHERE user_id = ?
        ''', (1 if is_correct else 0, user_id))
        conn.commit()


def get_user_streak(user_id: int) -> int:
    """Получает текущий стрик пользователя"""
    with sqlite3.connect(DB_NAME) as conn:
        cursor = conn.cursor()
        cursor.execute('SELECT streak FROM users WHERE user_id = ?', (user_id,))
        res = cursor.fetchone()
        return res[0] if res else 0


def get_user_stats(user_id: int) -> dict:
    """Получает статистику пользователя"""
    with sqlite3.connect(DB_NAME) as conn:
        cursor = conn.cursor()
        try:
            cursor.execute('''
                SELECT u.streak, u.level, s.total_words, s.correct_answers, s.total_answers
                FROM users u
                LEFT JOIN user_stats s ON u.user_id = s.user_id
                WHERE u.user_id = ?
            ''', (user_id,))
            res = cursor.fetchone()
            if res:
                return {
                    'streak': res[0] or 0,
                    'level': res[1] or 'A1',
                    'total_words': res[2] or 0,
                    'correct_answers': res[3] or 0,
                    'total_answers': res[4] or 0
                }
        except sqlite3.OperationalError as e:
            print(f"Ошибка в get_user_stats: {e}")
            # Если столбца нет, возвращаем базовые данные
            cursor.execute('SELECT streak FROM users WHERE user_id = ?', (user_id,))
            res = cursor.fetchone()
            return {
                'streak': res[0] if res else 0,
                'level': 'A1',
                'total_words': 0,
                'correct_answers': 0,
                'total_answers': 0
            }
        return {}


def update_user_level(user_id: int, new_level: str):
    """Обновляет уровень пользователя"""
    with sqlite3.connect(DB_NAME) as conn:
        cursor = conn.cursor()
        try:
            cursor.execute('UPDATE users SET level = ? WHERE user_id = ?', (new_level, user_id))
        except sqlite3.OperationalError:
            # Если столбца нет, добавляем его
            cursor.execute('ALTER TABLE users ADD COLUMN level TEXT DEFAULT "A1"')
            cursor.execute('UPDATE users SET level = ? WHERE user_id = ?', (new_level, user_id))
        conn.commit()


def add_words(words_list: list):
    """Добавляет слова в базу данных"""
    with sqlite3.connect(DB_NAME) as conn:
        cursor = conn.cursor()

        # Проверяем существование столбца example
        cursor.execute("PRAGMA table_info(words)")
        columns = [column[1] for column in cursor.fetchall()]
        has_example = 'example' in columns

        for word in words_list:
            if len(word) == 4:  # (german, russian, level, example)
                german, russian, level, example = word
                if has_example:
                    cursor.execute('''
                        INSERT OR IGNORE INTO words (german, russian, level, example)
                        VALUES (?, ?, ?, ?)
                    ''', (german, russian, level, example))
                else:
                    cursor.execute('''
                        INSERT OR IGNORE INTO words (german, russian, level)
                        VALUES (?, ?, ?)
                    ''', (german, russian, level))
            else:  # (german, russian, level)
                german, russian, level = word
                cursor.execute('''
                    INSERT OR IGNORE INTO words (german, russian, level)
                    VALUES (?, ?, ?)
                ''', (german, russian, level))

        conn.commit()
        print(f"✅ Добавлено {len(words_list)} слов в базу данных!")