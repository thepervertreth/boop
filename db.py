import json
from datetime import datetime
from pathlib import Path

DB_DIR = Path(__file__).parent / "database"
DATE_FORMAT = "%d.%m.%Y %H:%M"



def load(name):
    """Прочитать database/<name>.json. Если файла нет, вернуть пустой список."""
    path = DB_DIR / f"{name}.json"
    if not path.exists():
        return []
    text = path.read_text(encoding="utf-8").strip()
    if not text:
        return []
    return json.loads(text)


def save(name, data):
    """Записать список в database/<name>.json."""
    DB_DIR.mkdir(exist_ok=True)
    path = DB_DIR / f"{name}.json"
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=4),
        encoding="utf-8"
    )


def next_id(items):
    """Следующий свободный номер: максимальный id + 1."""
    return max((item["id"] for item in items), default=0) + 1



def slot_datetime(date, time):
    """Превратить текст '26.11.2026' и '14:30' в настоящую дату и время."""
    return datetime.strptime(f"{date} {time}", DATE_FORMAT)


def add_slot(date, time):
    """Добавить время. Вернуть False, если такое время уже есть."""
    slots = load("slots")
    new_time = slot_datetime(date, time)
    for slot in slots:
        if slot_datetime(slot["date"], slot["time"]) == new_time:
            return False

    slots.append({
        "id": next_id(slots),
        "date": date,
        "time": time,
        "booked": False
    })
    save("slots", slots)
    return True


def get_free_slots():
    """Свободное время, которое ещё не прошло, по порядку от раннего к позднему."""
    now = datetime.now()
    free = [
        s for s in load("slots")
        if not s["booked"] and slot_datetime(s["date"], s["time"]) > now
    ]
    return sorted(free, key=lambda s: slot_datetime(s["date"], s["time"]))


def set_booked(slot_id, booked):
    """booked=True занимает слот, booked=False освобождает.
    Возвращает слот, если состояние изменилось, иначе None."""
    slots = load("slots")
    for slot in slots:
        if slot["id"] == slot_id and slot["booked"] != booked:
            slot["booked"] = booked
            save("slots", slots)
            return slot
    return None



def add_application(user, slot):
    applications = load("applications")
    applications.append({
        "id": next_id(applications),
        "user_id": user.id,
        "user_name": user.full_name,
        "slot_id": slot["id"],
        "date": slot["date"],
        "time": slot["time"],
        "status": "active"
    })
    save("applications", applications)


def get_user_applications(user_id):
    return [
        a for a in load("applications")
        if a["user_id"] == user_id and a["status"] == "active"
    ]


def cancel_application(application_id, user_id):
    applications = load("applications")
    for a in applications:
        if (a["id"] == application_id
                and a["user_id"] == user_id
                and a["status"] == "active"):
            a["status"] = "cancelled"
            save("applications", applications)
            return a
    return None
