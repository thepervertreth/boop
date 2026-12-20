"""Тесты бота записи на консультации (pytest).
Запуск из папки bot:  python -m pytest tests -v
"""
import asyncio
import sys
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

import db
import main

TEACHER = main.TEACHER_ID
STUDENT = 111
STUDENT2 = 222


# ---------- вспомогательные функции ----------

def run(coro):
    return asyncio.run(coro)


def future(days):
    """Дата и время в будущем в формате бота: 26.11.2026 14:30"""
    d = datetime.now() + timedelta(days=days)
    return d.strftime("%d.%m.%Y"), "14:30"


def make_message(text, user_id=STUDENT, name="Иван Студент"):
    m = MagicMock()
    m.text = text
    m.from_user.id = user_id
    m.from_user.full_name = name
    m.answer = AsyncMock()
    return m


def make_callback(data, user_id=STUDENT, name="Иван Студент"):
    cb = MagicMock()
    cb.data = data
    cb.from_user.id = user_id
    cb.from_user.full_name = name
    cb.message.edit_text = AsyncMock()
    cb.answer = AsyncMock()
    cb.bot.send_message = AsyncMock()
    return cb


def last_answer(mock):
    """Текст последнего ответа бота (первый аргумент вызова)."""
    return mock.call_args.args[0]


@pytest.fixture(autouse=True)
def clean_state(tmp_path, monkeypatch):
    """Каждый тест работает с пустой временной базой."""
    monkeypatch.setattr(db, "DB_DIR", tmp_path / "database")
    main.waiting_for_slot.clear()


# ---------- белый ящик: модуль db.py ----------

def test_T01_add_slot_creates_free_slot():
    date, time = future(10)
    db.add_slot(date, time)
    slots = db.load("slots")
    assert slots == [{"id": 1, "date": date, "time": time, "booked": False}]


def test_T02_ids_are_unique_and_grow():
    db.add_slot(*future(10))
    db.add_slot(*future(11))
    assert [s["id"] for s in db.load("slots")] == [1, 2]


def test_T03_booked_slot_is_not_in_free_list():
    db.add_slot(*future(10))
    db.set_booked(1, True)
    assert db.get_free_slots() == []


def test_T04_cannot_book_already_booked_slot():
    db.add_slot(*future(10))
    assert db.set_booked(1, True) is not None
    assert db.set_booked(1, True) is None


def test_T05_release_makes_slot_free_again():
    db.add_slot(*future(10))
    db.set_booked(1, True)
    db.set_booked(1, False)
    assert len(db.get_free_slots()) == 1


def test_T06_user_cannot_cancel_foreign_application():
    db.add_slot(*future(10))
    slot = db.set_booked(1, True)
    user = MagicMock(id=STUDENT, full_name="Иван")
    db.add_application(user, slot)
    assert db.cancel_application(1, STUDENT2) is None
    assert db.get_user_applications(STUDENT)[0]["status"] == "active"


def test_T07_missing_file_gives_empty_list():
    assert db.load("slots") == []


def test_T08_empty_file_does_not_crash():
    db.DB_DIR.mkdir(parents=True)
    (db.DB_DIR / "slots.json").write_text("", encoding="utf-8")
    assert db.load("slots") == []


def test_T09_duplicate_slot_is_not_added():
    date, time = future(10)
    db.add_slot(date, time)
    db.add_slot(date, time)
    assert len(db.load("slots")) == 1


def test_T10_free_slots_are_sorted_by_date():
    later = future(20)
    sooner = future(10)
    db.add_slot(*later)
    db.add_slot(*sooner)
    assert db.get_free_slots()[0]["date"] == sooner[0]


def test_T11_past_slots_are_hidden():
    db.add_slot("01.01.2020", "10:00")
    assert db.get_free_slots() == []


# ---------- чёрный ящик: сценарии работы с ботом ----------

def test_T12_start_for_teacher():
    m = make_message("/start", TEACHER)
    run(main.start(m))
    assert last_answer(m.answer) == "Панель преподавателя."


def test_T13_start_for_student():
    m = make_message("/start", STUDENT)
    run(main.start(m))
    assert last_answer(m.answer) == "Добро пожаловать."


def test_T14_teacher_adds_time():
    run(main.teacher_add_time(make_message("Добавить время", TEACHER)))
    assert TEACHER in main.waiting_for_slot
    date, time = future(10)
    m = make_message(f"{date} {time}", TEACHER)
    run(main.teacher_receive_time(m))
    assert last_answer(m.answer) == "Время добавлено."
    assert len(db.get_free_slots()) == 1
    assert TEACHER not in main.waiting_for_slot


@pytest.mark.parametrize(
    "bad_text",
    ["завтра", "26.11.2030", "32.13.2030 25:61"],
    ids=["word", "only_date", "impossible_date"],
)
def test_T15_teacher_enters_wrong_format(bad_text):
    main.waiting_for_slot.add(TEACHER)
    m = make_message(bad_text, TEACHER)
    run(main.teacher_receive_time(m))
    assert last_answer(m.answer) == "Пример: 26.11.2026 14:30"
    assert db.load("slots") == []


def test_T16_teacher_enters_past_date():
    main.waiting_for_slot.add(TEACHER)
    m = make_message("01.01.2020 10:00", TEACHER)
    run(main.teacher_receive_time(m))
    assert last_answer(m.answer) == "Нельзя добавить прошедшую дату."
    assert db.load("slots") == []


def test_T17_teacher_adds_same_time_twice():
    date, time = future(10)
    for _ in range(2):
        main.waiting_for_slot.add(TEACHER)
        m = make_message(f"{date} {time}", TEACHER)
        run(main.teacher_receive_time(m))
    assert last_answer(m.answer) == "Такое время уже есть."
    assert len(db.load("slots")) == 1


def test_T18_student_books_free_slot():
    db.add_slot(*future(10))
    cb = make_callback("book:1")
    run(main.book(cb))
    assert db.get_free_slots() == []
    assert len(db.get_user_applications(STUDENT)) == 1
    text = cb.bot.send_message.call_args.args[1]
    assert "Новая запись" in text and "Иван Студент" in text


def test_T19_student_cannot_have_two_active_applications():
    db.add_slot(*future(10))
    db.add_slot(*future(11))
    run(main.book(make_callback("book:1")))
    cb = make_callback("book:2")
    run(main.book(cb))
    assert last_answer(cb.answer) == "У тебя уже есть активная запись."
    assert len(db.get_user_applications(STUDENT)) == 1


def test_T20_second_student_cannot_take_booked_slot():
    db.add_slot(*future(10))
    run(main.book(make_callback("book:1", STUDENT)))
    cb = make_callback("book:1", STUDENT2, "Пётр Другой")
    run(main.book(cb))
    assert last_answer(cb.answer) == "Это время уже занято."
    assert db.get_user_applications(STUDENT2) == []


def test_T21_student_cancels_application():
    db.add_slot(*future(10))
    run(main.book(make_callback("book:1")))
    cb = make_callback("cancel:1")
    run(main.cancel(cb))
    assert len(db.get_free_slots()) == 1
    assert db.get_user_applications(STUDENT) == []
    assert "Отмена записи" in cb.bot.send_message.call_args.args[1]


def test_T22_second_cancel_of_same_application():
    db.add_slot(*future(10))
    run(main.book(make_callback("book:1")))
    run(main.cancel(make_callback("cancel:1")))
    cb = make_callback("cancel:1")
    run(main.cancel(cb))
    assert last_answer(cb.answer) == "Запись уже отменена."


def test_T23_student_sees_no_applications_when_empty():
    m = make_message("Мои записи")
    run(main.my_applications(m))
    assert last_answer(m.answer) == "Нет активных записей."


def test_T24_student_sees_no_slots_when_empty():
    m = make_message("Свободное время")
    run(main.show_free_slots(m))
    assert last_answer(m.answer) == "Свободного времени нет."
