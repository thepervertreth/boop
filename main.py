import asyncio
import os
from datetime import datetime

from aiogram import Bot, Dispatcher, F
from aiogram.exceptions import TelegramForbiddenError
from aiogram.filters import CommandStart
from aiogram.types import (
    Message, CallbackQuery,
    ReplyKeyboardMarkup, KeyboardButton,
    InlineKeyboardMarkup, InlineKeyboardButton
)

import db

TOKEN = os.getenv("BOT_TOKEN")
#токен бота и айди свой на гитхабе не буду оставлять а так вставить сюда айди для учителя и командой $env:BOT_TOKEN="токен"
python main.py
TEACHER_ID = 123456789

dp = Dispatcher()
waiting_for_slot = set()
booking_lock = asyncio.Lock()


def menu(*buttons):
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=b)] for b in buttons],
        resize_keyboard=True
    )


async def notify_teacher(bot, text):
    try:
        await bot.send_message(TEACHER_ID, text)
    except TelegramForbiddenError:
        print("Преподаватель должен сначала открыть бота и нажать Start.")



@dp.message(CommandStart())
async def start(message: Message):
    if message.from_user.id == TEACHER_ID:
        await message.answer(
            "Панель преподавателя.",
            reply_markup=menu("Добавить время", "Посмотреть расписание")
        )
    else:
        await message.answer(
            "Добро пожаловать.",
            reply_markup=menu("Свободное время", "Мои записи")
        )


#преподаватель

@dp.message(F.from_user.id == TEACHER_ID, F.text == "Добавить время")
async def teacher_add_time(message: Message):
    waiting_for_slot.add(message.from_user.id)
    await message.answer("Отправь дату и время: 26.11.2026 14:30")


@dp.message(F.from_user.id == TEACHER_ID, F.text == "Посмотреть расписание")
async def teacher_schedule(message: Message):
    slots = db.get_free_slots()
    if not slots:
        await message.answer("Свободного времени нет.")
        return

    answer = "Свободные консультации:\n\n"
    for slot in slots:
        answer += f"№{slot['id']} - {slot['date']} в {slot['time']}\n"
    await message.answer(answer)


@dp.message(F.text, lambda m: m.from_user.id in waiting_for_slot)
async def teacher_receive_time(message: Message):
    try:
        date_text, time_text = message.text.split()
        date_value = datetime.strptime(
            f"{date_text} {time_text}", "%d.%m.%Y %H:%M"
        )
    except ValueError:
        await message.answer("Пример: 26.11.2026 14:30")
        return

    if date_value <= datetime.now():
        await message.answer("Нельзя добавить прошедшую дату.")
        return

    if not db.add_slot(date_text, time_text):
        await message.answer("Такое время уже есть.")
        return

    waiting_for_slot.discard(message.from_user.id)
    await message.answer("Время добавлено.")


# студент

@dp.message(F.text == "Свободное время")
async def show_free_slots(message: Message):
    slots = db.get_free_slots()
    if not slots:
        await message.answer("Свободного времени нет.")
        return

    buttons = [
        [InlineKeyboardButton(
            text=f"{s['date']} - {s['time']}",
            callback_data=f"book:{s['id']}"
        )]
        for s in slots
    ]
    await message.answer(
        "Выбери время:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons)
    )


@dp.message(F.text == "Мои записи")
async def my_applications(message: Message):
    applications = db.get_user_applications(message.from_user.id)
    if not applications:
        await message.answer("Нет активных записей.")
        return

    for a in applications:
        keyboard = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(
                text="Отменить запись",
                callback_data=f"cancel:{a['id']}"
            )
        ]])
        await message.answer(
            f"Консультация: {a['date']} в {a['time']}",
            reply_markup=keyboard
        )


@dp.message()
async def fallback(message: Message):
    await message.answer("Выбери действие.")




@dp.callback_query(F.data.startswith("book:"))
async def book(callback: CallbackQuery):
    user = callback.from_user
    slot_id = int(callback.data.split(":")[1])

    async with booking_lock:
        if db.get_user_applications(user.id):
            await callback.answer("У тебя уже есть активная запись.", show_alert=True)
            return

        slot = db.set_booked(slot_id, True)
        if slot is None:
            await callback.answer("Это время уже занято.", show_alert=True)
            return

        db.add_application(user, slot)

    await callback.message.edit_text(
        f"Ты записан на консультацию.\nДата: {slot['date']}\nВремя: {slot['time']}"
    )
    await notify_teacher(
        callback.bot,
        f"Новая запись.\nСтудент: {user.full_name}\n"
        f"Дата: {slot['date']}\nВремя: {slot['time']}"
    )
    await callback.answer("Запись оформлена.")


@dp.callback_query(F.data.startswith("cancel:"))
async def cancel(callback: CallbackQuery):
    application_id = int(callback.data.split(":")[1])

    async with booking_lock:
        application = db.cancel_application(application_id, callback.from_user.id)
        if application is None:
            await callback.answer("Запись уже отменена.", show_alert=True)
            return

        db.set_booked(application["slot_id"], False)

    await callback.message.edit_text("Запись отменена. Время свободно.")
    await notify_teacher(
        callback.bot,
        f"Отмена записи!\nСтудент: {application['user_name']}\n"
        f"Дата: {application['date']}\nВремя: {application['time']}"
    )
    await callback.answer("Запись отменена.")



async def main():
    if not TOKEN:
        raise ValueError("Не задан BOT_TOKEN")
    bot = Bot(token=TOKEN)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
