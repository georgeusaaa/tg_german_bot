import sqlite3

import pytest

import database as db


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    path = str(tmp_path / "test.db")
    monkeypatch.setattr(db, "DB_NAME", path)
    db.init_db()
    return path


def count_words(path):
    with sqlite3.connect(path) as conn:
        return conn.execute("SELECT COUNT(*) FROM words").fetchone()[0]


def test_add_words_twice_does_not_duplicate(temp_db):
    words = [("das Haus", "дом", "A1", "Das Haus ist groß."), ("die Katze", "кошка", "A1", None)]
    db.add_words(words)
    db.add_words(words)
    assert count_words(temp_db) == 2


def test_init_db_removes_legacy_duplicates_and_keeps_history(tmp_path, monkeypatch):
    path = str(tmp_path / "legacy.db")
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE users (user_id INTEGER PRIMARY KEY, streak INTEGER DEFAULT 0, last_activity_date TEXT)")
        conn.execute("CREATE TABLE words (id INTEGER PRIMARY KEY AUTOINCREMENT, german TEXT, russian TEXT, level TEXT, example TEXT)")
        conn.execute("CREATE TABLE user_words (user_id INTEGER, word_id INTEGER, assigned_date TEXT, PRIMARY KEY (user_id, word_id))")
        conn.executemany("INSERT INTO words (german, russian, level) VALUES (?, ?, ?)",
                         [("das Haus", "дом", "A1"), ("das Haus", "дом", "A1")])
        conn.execute("INSERT INTO users (user_id) VALUES (1)")
        # Пользователь получил именно дубликат (id = 2)
        conn.execute("INSERT INTO user_words VALUES (1, 2, '2026-01-01')")

    monkeypatch.setattr(db, "DB_NAME", path)
    db.init_db()

    assert count_words(path) == 1
    assert db.get_all_learned_words(1) == [("das Haus", "дом", None)]


def test_record_answer_updates_accuracy(temp_db):
    db.register_user(42)
    db.record_answer(42, True)
    db.record_answer(42, False)
    stats = db.get_user_stats(42)
    assert stats["total_answers"] == 2
    assert stats["correct_answers"] == 1


def test_daily_words_are_stable_within_a_day(temp_db):
    db.add_words([(f"Wort{i}", f"слово{i}", "A1", None) for i in range(5)])
    db.register_user(7)
    first = db.get_daily_words(7, count=3)
    second = db.get_daily_words(7, count=3)
    assert len(first) == 3
    assert sorted(first) == sorted(second)


def test_word_list_is_well_formed():
    import add_words

    for word in add_words.WORDS + add_words.WORDS_EXTRA:
        assert len(word) == 4
        assert word[2] in {"A1", "A2", "B1", "B2"}
