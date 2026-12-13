"""Створює файл demo_schedule.ics для демонстрації імпорту.

Запуск:  python make_demo_ics.py
У файлі: дві щотижневі пари (повторювані події), одна скасована пара
(її імпорт має пропустити) і одна подія на весь день.
Дати рахуються від понеділка поточного тижня, тому файл завжди потрапляє в період імпорту.
"""
from datetime import date, timedelta

today = date.today()
monday = today - timedelta(days=today.weekday())  # понеділок поточного тижня


def stamp(day, hour, minute):
    return f"{day:%Y%m%d}T{hour:02d}{minute:02d}00"


lines = [
    "BEGIN:VCALENDAR",
    "VERSION:2.0",
    "PRODID:-//Calendar Demo//UA",
    # щопонеділка 10:10-11:30, 8 разів
    "BEGIN:VEVENT",
    "UID:demo-db-lecture@example.com",
    "SUMMARY:Бази даних (лекція)",
    f"DTSTART:{stamp(monday, 10, 10)}",
    f"DTEND:{stamp(monday, 11, 30)}",
    "RRULE:FREQ=WEEKLY;COUNT=8",
    "LOCATION:ауд. 201",
    "END:VEVENT",
    # щосереди 11:50-13:10, 8 разів
    "BEGIN:VEVENT",
    "UID:demo-python-practice@example.com",
    "SUMMARY:Практика з Python",
    f"DTSTART:{stamp(monday + timedelta(days=2), 11, 50)}",
    f"DTEND:{stamp(monday + timedelta(days=2), 13, 10)}",
    "RRULE:FREQ=WEEKLY;COUNT=8",
    "LOCATION:ауд. 305",
    "END:VEVENT",
    # скасована пара: імпорт її пропускає
    "BEGIN:VEVENT",
    "UID:demo-cancelled@example.com",
    "SUMMARY:Консультація (скасована)",
    "STATUS:CANCELLED",
    f"DTSTART:{stamp(monday + timedelta(days=3), 15, 0)}",
    f"DTEND:{stamp(monday + timedelta(days=3), 16, 0)}",
    "END:VEVENT",
    # подія на весь день
    "BEGIN:VEVENT",
    "UID:demo-faculty-day@example.com",
    "SUMMARY:День факультету",
    f"DTSTART;VALUE=DATE:{monday + timedelta(days=4):%Y%m%d}",
    f"DTEND;VALUE=DATE:{monday + timedelta(days=5):%Y%m%d}",
    "END:VEVENT",
    "END:VCALENDAR",
]

with open("demo_schedule.ics", "w", encoding="utf-8", newline="") as f:
    f.write("\r\n".join(lines) + "\r\n")

print("Створено demo_schedule.ics. Понеділок поточного тижня:", monday.strftime("%d.%m.%Y"))
