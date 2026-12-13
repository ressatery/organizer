from datetime import datetime, time, timedelta

import icalendar
import recurring_ical_events


def to_local_datetime(value):
    """Дата або час з .ics -> звичайний datetime без часового поясу, як у базі."""
    if isinstance(value, datetime):
        if value.tzinfo is not None:
            value = value.astimezone()  # переводимо в час цього комп'ютера
        return value.replace(tzinfo=None)
    # у події на весь день є тільки дата
    return datetime.combine(value, time.min)


def parse_ics(file_bytes, first_day, last_day):
    """Повертає події з файлу, які потрапляють у проміжок днів (включно).
    Повторювані події (наприклад, щотижневі пари) розгортаються в окремі.
    """
    calendar = icalendar.Calendar.from_ical(file_bytes)
    range_start = datetime.combine(first_day, time.min)
    range_end = datetime.combine(last_day + timedelta(days=1), time.min)
    # UID подій, які повторюються (у всіх повторів UID однаковий)
    repeating = {str(c.get("UID")) for c in calendar.walk("VEVENT")
                 if "RRULE" in c or "RDATE" in c}

    events = []
    for item in recurring_ical_events.of(calendar).between(range_start, range_end):
        if str(item.get("STATUS", "")).upper() == "CANCELLED":
            continue  # скасовану пару не показуємо
        start_value = item["DTSTART"].dt
        all_day = not isinstance(start_value, datetime)
        start_time = to_local_datetime(start_value)

        if "DTEND" in item:
            end_time = to_local_datetime(item["DTEND"].dt)
        elif "DURATION" in item:
            end_time = start_time + item["DURATION"].dt
        else:
            end_time = start_time
        # у .ics кінця може не бути, а в базі кінець має бути пізніше за початок
        if end_time <= start_time:
            end_time = start_time + (timedelta(days=1) if all_day else timedelta(hours=1))

        title = str(item.get("SUMMARY", "")).strip() or "Без назви"
        description = str(item.get("DESCRIPTION", "")).strip()
        location = str(item.get("LOCATION", "")).strip()
        if location:
            description = (description + "\n" if description else "") + f"Місце: {location}"

        # ключ, за яким подію знайдемо при повторному імпорті
        uid = str(item.get("UID", ""))
        if not uid or uid in repeating:
            # повтор відрізняємо за його початковим часом за розкладом (RECURRENCE-ID):
            # він не змінюється, навіть якщо саму пару перенесли
            key_time = to_local_datetime(item.get("RECURRENCE-ID", item["DTSTART"]).dt)
            uid = f"{key_time:%Y%m%d%H%M}_{uid or title}"
        events.append({
            "title": title[:200],
            "description": description,
            "start_time": start_time,
            "end_time": end_time,
            "uid": uid[:255],
        })
    return events
