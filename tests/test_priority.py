from datetime import date, timedelta

from priority import (urgency_score, quick_win_score,
                      calculate_score, rank_tasks)

TODAY = date(2026, 11, 16)


def make_task(days, prio=2, minutes=60, done=False, title="t"):
    return {
        "title": title,
        "due_date": TODAY + timedelta(days=days),
        "priority": prio,
        "estimated_minutes": minutes,
        "is_done": done,
    }


def test_urgency_today_is_max():
    assert urgency_score(TODAY, TODAY) == 100


def test_urgency_overdue_is_max():
    assert urgency_score(TODAY - timedelta(days=3), TODAY) == 100


def test_urgency_far_deadline_is_zero():
    assert urgency_score(TODAY + timedelta(days=15), TODAY) == 0


def test_quick_win_thresholds():
    assert quick_win_score(30) == 100
    assert quick_win_score(90) == 50
    assert quick_win_score(180) == 0


def test_known_scores():
    assert calculate_score(make_task(1, 3, 30), TODAY) == 94.0
    assert calculate_score(make_task(5, 2, 180), TODAY) == 48.0


def test_ranking_puts_urgent_first():
    urgent = make_task(0, prio=3, minutes=30, title="urgent")
    later = make_task(9, prio=1, minutes=240, title="later")
    ranked = rank_tasks([later, urgent], TODAY)
    assert [t["title"] for t in ranked] == ["urgent", "later"]


def test_done_tasks_are_excluded():
    tasks = [make_task(0, done=True), make_task(1)]
    assert len(rank_tasks(tasks, TODAY)) == 1
