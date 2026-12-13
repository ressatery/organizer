from datetime import date, datetime, timedelta

import pytest

import ai_advisor

TODAY = date.today()


class FakeBlock:
    type = "text"
    text = "Тестова відповідь моделі"


class FakeUsage:
    input_tokens = 10
    output_tokens = 5


class FakeResponse:
    content = [FakeBlock()]
    usage = FakeUsage()


def make_fake_client(counter):
    class FakeMessages:
        def create(self, **kwargs):
            counter["calls"] += 1
            return FakeResponse()

    class FakeClient:
        def __init__(self, *args, **kwargs):
            self.messages = FakeMessages()

    return FakeClient


def task(title, days=0, minutes=60):
    return {
        "title": title, "due_date": TODAY + timedelta(days=days), "priority": 2,
        "estimated_minutes": minutes, "score": 70.0, "event_title": None,
        "event_start": None, "description": "", "is_done": False,
    }


def event(h1, h2, day=TODAY):
    base = datetime.combine(day, datetime.min.time())
    return {"title": "Подія", "start_time": base.replace(hour=h1), "end_time": base.replace(hour=h2)}


@pytest.fixture(autouse=True)
def clean_cache():
    ai_advisor._CACHE.clear()


def test_no_key_gives_clear_error(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(ai_advisor.AdvisorError) as err:
        ai_advisor.generate_advice("День", TODAY, TODAY, [], [], [task("a")], [])
    assert "ANTHROPIC_API_KEY" in str(err.value)


def test_nothing_to_analyse_does_not_call_model(monkeypatch):
    counter = {"calls": 0}
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setattr("anthropic.Anthropic", make_fake_client(counter))
    with pytest.raises(ai_advisor.AdvisorError):
        ai_advisor.generate_advice("День", TODAY, TODAY, [], [], [], [])
    assert counter["calls"] == 0


def test_same_request_is_taken_from_cache(monkeypatch):
    counter = {"calls": 0}
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setattr("anthropic.Anthropic", make_fake_client(counter))
    args = ("День", TODAY, TODAY, [], [task("a")], [task("a")], [])
    first = ai_advisor.generate_advice(*args)
    second = ai_advisor.generate_advice(*args)
    assert first == second == "Тестова відповідь моделі"
    assert counter["calls"] == 1


def test_overlapping_events_are_merged():
    events = [event(10, 12), event(11, 13)]
    assert ai_advisor._busy_minutes(events, TODAY) == 180


def test_prompt_marks_overloaded_day():
    heavy = [task("велике", days=0, minutes=900)]
    text = ai_advisor.build_prompt("День", TODAY, TODAY, [], heavy, heavy, [])
    assert "ПЕРЕВАНТАЖЕНО" in text
