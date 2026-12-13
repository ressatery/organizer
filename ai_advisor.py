import hashlib
import os
from datetime import date, datetime, time, timedelta

from dotenv import load_dotenv

load_dotenv()

DAY_NAMES = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Нд"]
PRIORITY_LABELS = {1: "низька", 2: "середня", 3: "висока"}

DAY_START_HOUR = 8
DAY_END_HOUR = 22

# Обмеження розміру запиту (щоб він лишався дешевим)
MAX_DONE = 20
MAX_TASKS = 25
MAX_EVENTS_PER_DAY = 10
MAX_NOTE_LEN = 300
MAX_OUTPUT_TOKENS = 5000

SYSTEM_PROMPT = """Ти \u2014 Сонечко, лагідний і практичний асистент із планування часу в застосунку-органайзері.
Звертайся до користувачки на «ти», тепло, але без води. Додавай 1\u20132 доречні емодзі на розділ.
Відповідай українською.

Правила:
1. Використовуй лише дані з повідомлення. Нічого не вигадуй: ні завдань, ні подій, ні часу.
2. Нічого не рахуй сама: години, вільний час і прострочення вже пораховані.
3. Порядок завдань пораховано алгоритмом за балом, тримайся його. Відступай лише тоді, коли завдання \u00ab\u0437\u0432'язане з близькою подією або день позначено як перевантажений, і коротко поясни чому.
4. Не пропонуй на день більше роботи, ніж влізає у вільний час цього дня.
5. Якщо серед виконаних завдань є нотатки-враження, дружньо відреагуй хоча б на одну.
6. Якщо справ мало, так і скажи й порадь відпочити."""

_CACHE = {}  # однаковий запит двічі не оплачується
_CACHE_LIMIT = 20


class AdvisorError(Exception):
    """Помилка, текст якої безпечно показати користувачу."""


# ----------------------- допоміжне

def _short(text, limit):
    text = (text or "").strip().replace("\n", " ")
    return text if len(text) <= limit else text[:limit].rstrip() + "\u2026"


def _is_all_day(event):
    return (event["start_time"].time() == time.min
            and event["end_time"].time() == time.min)


def _busy_minutes(events, day):
    win_start = datetime.combine(day, time(DAY_START_HOUR))
    win_end = datetime.combine(day, time(DAY_END_HOUR))
    intervals = []
    for e in events:
        if _is_all_day(e):
            continue
        start = max(e["start_time"], win_start)
        end = min(e["end_time"], win_end)
        if end > start:
            intervals.append((start, end))
    intervals.sort()
    merged = []
    for start, end in intervals:
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return sum(int((end - start).total_seconds() // 60) for start, end in merged)


def _when(due, today):
    delta = (due - today).days
    if delta < 0:
        return f"прострочено на {-delta} дн."
    if delta == 0:
        return "сьогодні"
    return f"через {delta} дн."


def _task_line(t, today):
    parts = [
        t["title"],
        f"дедлайн {t['due_date']:%d.%m} ({_when(t['due_date'], today)})",
        f"важливість {PRIORITY_LABELS[t['priority']]}",
        f"{t['estimated_minutes']} хв",
    ]
    if "score" in t:
        parts.append(f"бал {t['score']}")
    if t.get("event_title"):
        parts.append(f"до події \u00ab{_short(t['event_title'], 40)}\u00bb {t['event_start']:%d.%m %H:%M}")
    if t.get("description"):
        parts.append(f"нотатка: {_short(t['description'], MAX_NOTE_LEN)}")
    return "- " + " | ".join(parts)


def _done_line(t):
    parts = [t["title"]]
    if t.get("completed_at"):
        parts.append(f"виконано {t['completed_at']:%d.%m}")
    if t.get("description"):
        parts.append(f"враження: {_short(t['description'], MAX_NOTE_LEN)}")
    return "- " + " | ".join(parts)


def _week_lines(ranked, upcoming, today, days=7):
    """По днях: зайнятість, вільний час і обсяг завдань із дедлайном."""
    window = (DAY_END_HOUR - DAY_START_HOUR) * 60
    lines = []
    for i in range(days):
        day = today + timedelta(days=i)
        day_start = datetime.combine(day, time.min)
        day_end = day_start + timedelta(days=1)
        events = [e for e in upcoming
                  if e["start_time"] < day_end and e["end_time"] > day_start]
        busy = _busy_minutes(events, day)
        free = max(0, window - busy)
        due = [t for t in ranked if t["due_date"] == day]
        due_minutes = sum(t["estimated_minutes"] for t in due)

        line = (f"{DAY_NAMES[day.weekday()]} {day:%d.%m}: події {busy / 60:.1f} год, "
                f"вільно \u2248 {free / 60:.1f} год, завдань із дедлайном цього дня "
                f"{len(due)} ({due_minutes} хв)")
        if due_minutes > free:
            line += " \u2014 ПЕРЕВАНТАЖЕНО"
        shown = [f"{e['start_time']:%H:%M} {_short(e['title'], 35)}"
                 if not _is_all_day(e) else f"весь день: {_short(e['title'], 35)}"
                 for e in events[:MAX_EVENTS_PER_DAY]]
        if shown:
            line += "; події: " + "; ".join(shown)
            if len(events) > MAX_EVENTS_PER_DAY:
                line += f" (+ще {len(events) - MAX_EVENTS_PER_DAY})"
        lines.append("- " + line)
    return "\n".join(lines)


# ---------------------запит

def build_prompt(period, first_day, last_day, done, unfinished, ranked, upcoming):
    today = date.today()
    overdue = [t for t in ranked if t["due_date"] < today]
    overdue_minutes = sum(t["estimated_minutes"] for t in overdue)
    total = len(done) + len(unfinished)
    percent = round(len(done) / total * 100) if total else 0

    done_text = "\n".join(_done_line(t) for t in done[:MAX_DONE]) or "- (немає)"
    open_text = "\n".join(_task_line(t, today) for t in ranked[:MAX_TASKS]) or "- (немає)"
    hidden = len(ranked) - MAX_TASKS
    if hidden > 0:
        open_text += f"\n- (ще {hidden} менш пріоритетних завдань не показано)"

    focus = ("План склади на сьогодні й завтра." if period == "День"
             else "План склади по днях на найближчі 7 днів.")

    return (
        f"Сьогодні {DAY_NAMES[today.weekday()]} {today:%d.%m.%Y}. "
        f"Підсумок за період: {period.lower()} ({first_day:%d.%m}\u2013{last_day:%d.%m}).\n\n"
        f"ЦИФРИ ПЕРІОДУ: виконано {len(done)}, не виконано {len(unfinished)}, "
        f"виконання {percent}%. Прострочених завдань: {len(overdue)} "
        f"(разом {overdue_minutes} хв).\n\n"
        f"ВИКОНАНО В ПЕРІОДІ:\n{done_text}\n\n"
        f"АКТИВНІ ЗАВДАННЯ (від найважливіших за алгоритмом):\n{open_text}\n\n"
        f"НАЙБЛИЖЧІ ДНІ (робоче вікно {DAY_START_HOUR}:00\u2013{DAY_END_HOUR}:00):\n"
        f"{_week_lines(ranked, upcoming, today)}\n\n"
        "Відповідь має містити розділи:\n"
        "### \U0001F31E Підсумок\n"
        "### \u26A0\uFE0F На що звернути увагу\n"
        "### \U0001F4CB План дій\n"
        "### \U0001F4A1 Порада\n"
        f"{focus} Якщо розділ порожній, пропусти його."
    )


def _friendly_error(err):
    """Перетворює помилку API на зрозумілий текст."""
    import anthropic

    text = str(err).lower()
    if isinstance(err, anthropic.AuthenticationError):
        return "Ключ API не підійшов. Перевір ANTHROPIC_API_KEY у файлі .env."
    if isinstance(err, anthropic.PermissionDeniedError):
        return "Для цього ключа немає доступу до моделі або регіону."
    if isinstance(err, anthropic.NotFoundError):
        return ("Модель не знайдена. Перевір назву в ANTHROPIC_MODEL ")
    if isinstance(err, anthropic.RateLimitError):
        return "Забагато запитів. Зачекай хвилинку й спробуй знову."
    if isinstance(err, anthropic.APIConnectionError):
        return "Немає зв'язку з сервісом ШІ. Перевір інтернет."
    if isinstance(err, anthropic.BadRequestError) and "credit" in text:
        return "На рахунку Anthropic закінчились кошти. Поповни баланс."
    return f"Не вдалося отримати відповідь від ШІ: {err}"


def generate_advice(period, first_day, last_day, done, unfinished, ranked, upcoming):
    api_key = os.getenv("ANTHROPIC_API_KEY")
    if not api_key:
        raise AdvisorError(
            "Не знайдено ANTHROPIC_API_KEY у файлі .env. "
            "Додай ключ, і Сонечко зможе давати поради."
        )

    # Нема що аналізувати \u2014 не витрачаємо гроші
    if not (done or ranked or upcoming):
        raise AdvisorError("Поки немає ні завдань, ні подій. Додай щось, і Сонечко допоможе \U0001F337")

    prompt = build_prompt(period, first_day, last_day, done, unfinished, ranked, upcoming)

    key = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
    if key in _CACHE:
        return _CACHE[key]

    try:
        import anthropic

        client = anthropic.Anthropic(api_key=api_key, timeout=45)
        response = client.messages.create(
            model=os.getenv("ANTHROPIC_MODEL", "claude-haiku-5-5"),
            max_tokens=MAX_OUTPUT_TOKENS,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": prompt}],
        )
    except Exception as err:
        raise AdvisorError(_friendly_error(err)) from err

    # Витрата токенів видна в терміналі, де запущено Streamlit
    usage = response.usage
    print(f"[ШІ] токенів: вхід {usage.input_tokens}, вихід {usage.output_tokens}")

    text = "".join(b.text for b in response.content if b.type == "text").strip()
    if not text:
        raise AdvisorError("ШІ повернув порожню відповідь. Спробуй ще раз.")

    if len(_CACHE) >= _CACHE_LIMIT:
        _CACHE.pop(next(iter(_CACHE)))
    _CACHE[key] = text
    return text