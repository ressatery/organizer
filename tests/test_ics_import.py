from datetime import date, datetime

import ics_import

CALENDAR = """BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//Test//UA
BEGIN:VEVENT
UID:weekly@example.com
SUMMARY:Лекція
DTSTART:20261207T101000
DTEND:20261207T113000
RRULE:FREQ=WEEKLY;COUNT=4
LOCATION:ауд. 201
END:VEVENT
BEGIN:VEVENT
UID:cancelled@example.com
SUMMARY:Скасована пара
STATUS:CANCELLED
DTSTART:20261208T150000
DTEND:20261208T160000
END:VEVENT
BEGIN:VEVENT
UID:allday@example.com
SUMMARY:День факультету
DTSTART;VALUE=DATE:20261211
DTEND;VALUE=DATE:20261212
END:VEVENT
BEGIN:VEVENT
UID:noend@example.com
SUMMARY:Без кінця
DTSTART:20261209T120000
END:VEVENT
END:VCALENDAR
""".replace("\n", "\r\n").encode("utf-8")


def parse():
    return ics_import.parse_ics(CALENDAR, date(2026, 12, 1), date(2027, 1, 31))


def titles(events):
    return [e["title"] for e in events]


def test_recurring_event_is_expanded():
    assert titles(parse()).count("Лекція") == 4


def test_cancelled_event_is_skipped():
    assert "Скасована пара" not in titles(parse())


def test_all_day_event_covers_whole_day():
    event = next(e for e in parse() if e["title"] == "День факультету")
    assert event["start_time"] == datetime(2026, 12, 11, 0, 0)
    assert event["end_time"] == datetime(2026, 12, 12, 0, 0)


def test_event_without_end_lasts_one_hour():
    event = next(e for e in parse() if e["title"] == "Без кінця")
    assert (event["end_time"] - event["start_time"]).seconds == 3600


def test_every_repeat_has_its_own_key():
    keys = [e["uid"] for e in parse() if e["title"] == "Лекція"]
    assert len(set(keys)) == 4


def test_location_goes_to_description():
    event = next(e for e in parse() if e["title"] == "Лекція")
    assert "ауд. 201" in event["description"]
