"""Алгоритм пріоритизації завдань"""
from datetime import date

W_URGENCY = 0.6
W_IMPORTANCE = 0.3
W_QUICK = 0.1

IMPORTANCE_SCORE = {1: 20, 2: 60, 3: 100}


def urgency_score(due_date, today=None):
    """0..100: чим ближче дедлайн, тим більше"""
    today = today or date.today()
    days_left = (due_date - today).days
    if days_left <= 0:          # сьогодні або прострочено
        return 100
    return max(0, 100 - days_left * 10)


def quick_win_score(estimated_minutes):
    """Короткі завдання легше закрити, тому вони отримують бонус"""
    if estimated_minutes <= 30:
        return 100
    if estimated_minutes <= 120:
        return 50
    return 0


def calculate_score(task, today=None):
    """Підсумковий бал завдання (0..100)"""
    score = (
        W_URGENCY * urgency_score(task["due_date"], today)
        + W_IMPORTANCE * IMPORTANCE_SCORE[task["priority"]]
        + W_QUICK * quick_win_score(task["estimated_minutes"])
    )
    return round(score, 1)


def rank_tasks(tasks, today=None):
    """Повертає невиконані завдання, відсортовані від найважливіших.
    До кожного додається поле score.
    """
    ranked = []
    for task in tasks:
        if task["is_done"]:
            continue
        item = dict(task)
        item["score"] = calculate_score(task, today)
        ranked.append(item)
    # спершу вищий бал; за однакового балу раніший дедлайн
    ranked.sort(key=lambda t: (-t["score"], t["due_date"]))
    return ranked
