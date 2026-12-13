"""Наповнює базу демонстраційними даними для показу.

Запуск (з активним venv, з папки проєкту):  python seed_demo.py
Створює користувача  demo  з паролем  demo123  і додає події та завдання.
Повторний запуск нічого не дублює.
"""
from datetime import date, datetime, time, timedelta

import auth
import db

db.init_db()

user = db.get_user("demo")
if user is None:
    user = db.create_user("demo", auth.hash_password("demo123"))
user_id = user["id"]

if db.get_open_tasks(user_id):
    print("Демо-дані вже є. Логін: demo, пароль: demo123.")
    raise SystemExit

today = date.today()


def at(day, hour, minute=0):
    return datetime.combine(day, time(hour, minute))


def in_days(n):
    return today + timedelta(days=n)


# ---- події ----
meeting = db.add_event(user_id, "Зустріч із науковим керівником",
                       "Показати прототип і обговорити структуру курсової.",
                       at(in_days(1), 14), at(in_days(1), 15))
db.add_event(user_id, "Пара: Бази даних", "", at(today, 10, 10), at(today, 11, 30))
defense = db.add_event(user_id, "Захист лабораторної", "",
                       at(in_days(3), 12), at(in_days(3), 13))
db.add_event(user_id, "Спортзал", "", at(in_days(2), 18), at(in_days(2), 19, 30))

# ---- активні завдання: прострочене, термінові, середнє, далеке ----
db.add_task(user_id, "Підготувати звіт до лабораторної", "Описати хід роботи",
            in_days(-2), 3, 90, defense)
db.add_task(user_id, "Підготувати демо застосунку", "Заповнити дані, перевірити ключ ШІ",
            in_days(1), 3, 60, meeting)
db.add_task(user_id, "Написати вступ курсової", "", in_days(2), 3, 120)
db.add_task(user_id, "Вивчити тему з англійської", "", in_days(4), 2, 60)
db.add_task(user_id, "Прибрати на столі", "", in_days(7), 1, 20)

# ---- виконане завдання з враженнями ----
done_id = db.add_task(user_id, "Здати практичну роботу",
                      "Було легше, ніж здавалось. Далі менше хвилюватимусь!",
                      today, 2, 45)
db.set_task_done(user_id, done_id, True)

print("Готово. Логін: demo, пароль: demo123.")
