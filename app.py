from datetime import date, datetime, time, timedelta
from pathlib import Path

import pandas as pd
import streamlit as st

import ai_advisor
import auth
import db
import ics_import
import priority

st.set_page_config(page_title="Ваш улюблений календарик", page_icon="⭐", layout="wide")

DAY_NAMES = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Нд"]
PRIORITY_LABELS = {1: "Низька", 2: "Середня", 3: "Висока"}

IMAGES_DIR = Path(__file__).parent / "images"
IMAGE_TYPES = {".jpg", ".jpeg", ".png", ".webp", ".jfif"}


def get_daily_image(day):
    """Обирає картинку дня: щодня інша, а протягом дня та сама."""
    if not IMAGES_DIR.exists():
        return None
    files = sorted(p for p in IMAGES_DIR.iterdir() if p.suffix.lower() in IMAGE_TYPES)
    if not files:
        return None
    return files[day.toordinal() % len(files)]


@st.cache_resource
def setup_database():
    db.init_db()
    return True


def start_of_week(day):
    return day - timedelta(days=day.weekday())


def day_bounds(first_day, last_day):
    """Початок першого дня і початок дня після останнього."""
    return (datetime.combine(first_day, time.min),
            datetime.combine(last_day + timedelta(days=1), time.min))


def short(text, limit=80):
    """Скорочує довгий текст для показу в тісних місцях."""
    text = text or ""
    return text if len(text) <= limit else text[:limit].rstrip() + "…"


def event_label(e):
    return f"{e['start_time']:%d.%m %H:%M}  {e['title']}"


def event_when(e):
    """Час події; для подій на весь день (бувають у .ics) пише «весь день»."""
    if e["start_time"].time() == time.min and e["end_time"].time() == time.min:
        return "весь день"
    return f"{e['start_time']:%H:%M}–{e['end_time']:%H:%M}"


def group_by_event(tasks):
    """{id події: [завдання]}, щоб показувати завдання під їхніми подіями."""
    result = {}
    for t in tasks:
        result.setdefault(t["event_id"], []).append(t)
    return result


def show_event(e, linked_tasks, desc_limit=80, show_calendar=False):
    """Подія: час, назва, опис і прив'язані до неї завдання."""
    icon = "💗" if not e["calendar_id"] else ""
    prefix = f"{icon} " if icon else ""
    st.markdown(f"{prefix}**{event_when(e)}** {e['title']}")
    if e["description"]:
        st.caption(short(e["description"], desc_limit))
    if show_calendar and e["calendar_name"]:
        st.caption(f"з календаря «{e['calendar_name']}»")
    for t in linked_tasks:
        mark = "✅" if t["is_done"] else "🔸"
        st.caption(f"↳ {mark} {t['title']}")


def tasks_to_table(tasks):
    rows = []
    for t in tasks:
        rows.append({
            "Завдання": t["title"],
            "Дедлайн": t["due_date"].strftime("%d.%m.%Y"),
            "Важливість": PRIORITY_LABELS[t["priority"]],
            "Хв": t["estimated_minutes"],
            "Подія": t.get("event_title") or "",
            "Бал": t.get("score", ""),
        })
    return pd.DataFrame(rows)


# ---------- Підключення до бази ----------
try:
    setup_database()
except Exception as error:
    st.error("Не вдалося підключитися до бази даних. Перевірте файл .env і чи запущено PostgreSQL.")
    st.code(str(error))
    st.stop()

# ---------- Вхід / реєстрація ----------
if "user" not in st.session_state:
    auth.show_auth_page()
    st.stop()

user_id = st.session_state["user"]["id"]

with st.sidebar:
    st.markdown(f"👤 Ви увійшли як **{st.session_state['user']['username']}**")
    if st.button("Вийти"):
        st.session_state.clear()
        st.rerun()

st.title("✨ Ваш улюблений календарик ✨")

# Свято після виконання завдання
if st.session_state.pop("celebrate", False):
    st.balloons()
    st.toast("Молодець! Завдання виконано 🎉")

# Коротке повідомлення після збереження змін
flash = st.session_state.pop("flash", None)
if flash:
    st.toast(flash)

tab_today, tab_calendar, tab_tasks, tab_summary, tab_import = st.tabs(
    ["🌸 Сьогодні", "📅 Календар", "💖 Завдання", "🌟 Підсумок і поради", "📥 Інші календарі"]
)

# ======================= Вкладка «Сьогодні» =======================
with tab_today:
    today = date.today()
    st.subheader(f"Сьогодні, {today:%d.%m.%Y} ({DAY_NAMES[today.weekday()]})")

    main_col, side_col = st.columns([3, 1])

    # Маленька картинка дня збоку
    with side_col:
        st.markdown("**🌷 Мотивація цього дня 🌷**")
        picture = get_daily_image(today)
        if picture:
            st.image(str(picture), width=200)
        else:
            st.caption("Картинок нема :(")

    with main_col:
        left, right = st.columns(2)

        with left:
            st.markdown("#### Події")
            t_start, t_end = day_bounds(today, today)
            todays_events = db.get_events(user_id, t_start, t_end)
            today_links = group_by_event(
                db.get_tasks_for_events(user_id, [e["id"] for e in todays_events]))
            if not todays_events:
                st.caption("Подій на сьогодні немає.")
            for e in todays_events:
                show_event(e, today_links.get(e["id"], []), 120, show_calendar=True)

        with right:
            st.markdown("#### Що робити першим")
            ranked_today = priority.rank_tasks(db.get_open_tasks(user_id))
            if not ranked_today:
                st.caption("Активних завдань немає.")
            for t in ranked_today[:5]:
                if t["due_date"] < today:
                    note = "🔴 прострочено"
                else:
                    note = f"до {t['due_date']:%d.%m}"
                st.write(f"🌸 **{t['title']}** ({note}, бал {t['score']})")
                if t["event_title"]:
                    st.caption(f"🔗 {t['event_title']}")

# ======================= Вкладка «Календар» =======================
with tab_calendar:
    with st.expander("➕ Додати подію"):
        with st.form("event_form", clear_on_submit=True):
            ev_title = st.text_input("Назва події")
            ev_desc = st.text_area("Опис (необов'язково)")
            c1, c2 = st.columns(2)
            with c1:
                ev_sd = st.date_input("Дата початку", value=date.today(), key="ev_sd")
                ev_st = st.time_input("Час початку", value=time(9, 0), key="ev_st")
            with c2:
                ev_ed = st.date_input("Дата завершення", value=date.today(), key="ev_ed")
                ev_et = st.time_input("Час завершення", value=time(10, 0), key="ev_et")
            ev_submit = st.form_submit_button("Додати подію")

        if ev_submit:
            start_dt = datetime.combine(ev_sd, ev_st)
            end_dt = datetime.combine(ev_ed, ev_et)
            if not ev_title.strip():
                st.error("Введіть назву події.")
            elif end_dt <= start_dt:
                st.error("Завершення має бути пізніше за початок.")
            else:
                db.add_event(user_id, ev_title.strip(), ev_desc.strip(), start_dt, end_dt)
                st.session_state["flash"] = "Подію додано 💗"
                st.rerun()

    chosen = st.date_input("Показати тиждень, що містить дату",
                           value=date.today(), key="cal_day")
    monday = start_of_week(chosen)
    sunday = monday + timedelta(days=6)
    st.caption(f"Тиждень: {monday:%d.%m.%Y} – {sunday:%d.%m.%Y}   ")

    w_start, w_end = day_bounds(monday, sunday)
    week_events = db.get_events(user_id, w_start, w_end)
    week_tasks = db.get_tasks_due(user_id, monday, sunday)
    week_links = group_by_event(
        db.get_tasks_for_events(user_id, [e["id"] for e in week_events]))

    columns = st.columns(7)
    for i, col in enumerate(columns):
        day = monday + timedelta(days=i)
        d_start, d_end = day_bounds(day, day)
        day_events = [e for e in week_events
                      if e["start_time"] < d_end and e["end_time"] > d_start]
        # завдання, які вже показані під подією цього дня, не повторюємо
        shown_ids = {t["id"] for e in day_events for t in week_links.get(e["id"], [])}
        day_tasks = [t for t in week_tasks
                     if t["due_date"] == day and t["id"] not in shown_ids]
        with col:
            title = f"**{DAY_NAMES[i]} {day:%d.%m}**"
            if day == date.today():
                title += " 📍"
            st.markdown(title)
            if not day_events and not day_tasks:
                st.caption("—")
            for e in day_events:
                show_event(e, week_links.get(e["id"], []))
            for t in day_tasks:
                icon = "✅" if t["is_done"] else "🌸"
                st.markdown(f"{icon} {t['title']}")

    if week_events:
        by_id = {e["id"]: e for e in week_events}

        with st.expander("✏️ Редагувати подію"):
            edit_ev_id = st.selectbox("Оберіть подію", options=list(by_id.keys()),
                                      format_func=lambda i: event_label(by_id[i]),
                                      key="ev_edit_select")
            ev = by_id[edit_ev_id]
            # id події у ключах: при виборі іншої події поля заповнюються її даними
            with st.form(f"edit_event_form_{edit_ev_id}"):
                n_title = st.text_input("Назва", value=ev["title"],
                                        key=f"ee_title_{edit_ev_id}")
                n_desc = st.text_area("Опис / враження", value=ev["description"] or "",
                                      key=f"ee_desc_{edit_ev_id}")
                c1, c2 = st.columns(2)
                with c1:
                    n_sd = st.date_input("Дата початку", value=ev["start_time"].date(),
                                         key=f"ee_sd_{edit_ev_id}")
                    n_st = st.time_input("Час початку",
                                         value=ev["start_time"].time().replace(second=0, microsecond=0),
                                         key=f"ee_st_{edit_ev_id}")
                with c2:
                    n_ed = st.date_input("Дата завершення", value=ev["end_time"].date(),
                                         key=f"ee_ed_{edit_ev_id}")
                    n_et = st.time_input("Час завершення",
                                         value=ev["end_time"].time().replace(second=0, microsecond=0),
                                         key=f"ee_et_{edit_ev_id}")
                ev_save = st.form_submit_button("Зберегти зміни")

            if ev_save:
                new_start = datetime.combine(n_sd, n_st)
                new_end = datetime.combine(n_ed, n_et)
                if not n_title.strip():
                    st.error("Назва не може бути порожньою.")
                elif new_end <= new_start:
                    st.error("Завершення має бути пізніше за початок.")
                else:
                    db.update_event(user_id, edit_ev_id, n_title.strip(), n_desc.strip(),
                                    new_start, new_end)
                    st.session_state["flash"] = "Подію оновлено ✨"
                    st.rerun()

        with st.expander("🗑️ Видалити подію"):
            del_ev_id = st.selectbox("Оберіть подію", options=list(by_id.keys()),
                                     format_func=lambda i: event_label(by_id[i]),
                                     key="ev_del_select")
            st.caption("Прив'язані до події завдання залишаться, але вже без події.")
            if st.button("Видалити", key="ev_del_btn"):
                db.delete_event(user_id, del_ev_id)
                st.rerun()

# ======================= Вкладка «Завдання» =======================
with tab_tasks:
    # Події, до яких можна прив'язати завдання: від місяця тому до двох місяців наперед
    link_start, link_end = day_bounds(date.today() - timedelta(days=30),
                                      date.today() + timedelta(days=60))
    link_events = {e["id"]: e for e in db.get_events(user_id, link_start, link_end)}

    def link_label(event_id):
        if event_id is None:
            return "— без події —"
        return event_label(link_events[event_id])

    # --- Форма редагування ---
    edit_id = st.session_state.get("edit_task_id")
    if edit_id:
        task_to_edit = db.get_task(user_id, edit_id)
        if task_to_edit is None:
            st.session_state.pop("edit_task_id", None)
        else:
            # якщо пов'язана подія поза списком (давня або далека), додаємо її
            linked_id = task_to_edit["event_id"]
            if linked_id and linked_id not in link_events:
                linked_event = db.get_event(user_id, linked_id)
                if linked_event:
                    link_events[linked_id] = linked_event
            event_options = [None] + list(link_events.keys())
            event_index = event_options.index(linked_id) if linked_id in event_options else 0

            with st.form(f"edit_task_form_{edit_id}"):
                st.markdown("### ✏️ Редагування завдання")
                e_title = st.text_input("Назва", value=task_to_edit["title"],
                                        key=f"et_title_{edit_id}")
                e_desc = st.text_area("Опис / враження", value=task_to_edit["description"] or "",
                                      key=f"et_desc_{edit_id}")
                c1, c2, c3 = st.columns(3)
                with c1:
                    e_due = st.date_input("Дедлайн", value=task_to_edit["due_date"],
                                          key=f"et_due_{edit_id}")
                with c2:
                    e_prio = st.selectbox("Важливість", options=[1, 2, 3],
                                          index=task_to_edit["priority"] - 1,
                                          format_func=lambda p: PRIORITY_LABELS[p],
                                          key=f"et_prio_{edit_id}")
                with c3:
                    e_min = st.number_input("Тривалість, хв", min_value=5, max_value=1440,
                                            value=max(5, task_to_edit["estimated_minutes"]),
                                            step=5, key=f"et_min_{edit_id}")
                e_event = st.selectbox("Пов'язана подія", options=event_options,
                                       index=event_index, format_func=link_label,
                                       key=f"et_event_{edit_id}")
                b_save, b_cancel = st.columns(2)
                save_clicked = b_save.form_submit_button("Зберегти")
                cancel_clicked = b_cancel.form_submit_button("Скасувати")

            if save_clicked:
                if not e_title.strip():
                    st.error("Назва не може бути порожньою.")
                else:
                    db.update_task(user_id, edit_id, e_title.strip(), e_desc.strip(),
                                   e_due, e_prio, int(e_min), e_event)
                    st.session_state.pop("edit_task_id", None)
                    st.session_state["flash"] = "Завдання оновлено ✨"
                    st.rerun()
            if cancel_clicked:
                st.session_state.pop("edit_task_id", None)
                st.rerun()

    with st.expander("➕ Додати завдання", expanded=not edit_id):
        with st.form("task_form", clear_on_submit=True):
            t_title = st.text_input("Назва завдання")
            t_desc = st.text_area("Опис (необов'язково)")
            c1, c2, c3 = st.columns(3)
            with c1:
                t_due = st.date_input("Дедлайн", value=date.today(), key="t_due")
            with c2:
                t_prio = st.selectbox("Важливість", options=[1, 2, 3], index=1,
                                      format_func=lambda p: PRIORITY_LABELS[p],
                                      key="t_prio")
            with c3:
                t_min = st.number_input("Тривалість, хв", min_value=5, max_value=1440,
                                        value=30, step=5, key="t_min")
            t_event = st.selectbox("Пов'язана подія (необов'язково)",
                                   options=[None] + list(link_events.keys()),
                                   format_func=link_label, key="t_event")
            t_submit = st.form_submit_button("Додати завдання")

        if t_submit:
            if not t_title.strip():
                st.error("Введіть назву завдання.")
            else:
                db.add_task(user_id, t_title.strip(), t_desc.strip(), t_due, t_prio,
                            int(t_min), t_event)
                st.session_state["flash"] = "Завдання додано 💖"
                st.rerun()

    st.subheader("Активні завдання (від найважливіших)")
    ranked_open = priority.rank_tasks(db.get_open_tasks(user_id))
    if not ranked_open:
        st.info("Активних завдань немає. Додайте перше!")
    for t in ranked_open:
        c_title, c_due, c_score, c_done, c_edit, c_del = st.columns([5, 2, 1, 1, 1, 1])
        overdue = t["due_date"] < date.today()
        c_title.markdown(f"**{t['title']}**  \n{PRIORITY_LABELS[t['priority']]} важливість, {t['estimated_minutes']} хв")
        if t["event_title"]:
            c_title.caption(f"🔗 {t['event_title']} ({t['event_start']:%d.%m %H:%M})")
        if t["description"]:
            c_title.caption(short(t["description"], 120))
        c_due.write(("🔴 " if overdue else "") + f"{t['due_date']:%d.%m.%Y}")
        c_score.write(f"Бал {t['score']}")
        if c_done.button("✅", key=f"done_{t['id']}", help="Позначити виконаним"):
            db.set_task_done(user_id, t["id"], True)
            st.session_state["celebrate"] = True
            st.rerun()
        if c_edit.button("✏️", key=f"edit_{t['id']}", help="Редагувати"):
            st.session_state["edit_task_id"] = t["id"]
            st.rerun()
        if c_del.button("🗑️", key=f"del_{t['id']}", help="Видалити"):
            db.delete_task(user_id, t["id"])
            st.rerun()

    with st.expander("Виконані за останні 7 днів"):
        recent_done = db.get_done_tasks(user_id, date.today() - timedelta(days=6), date.today())
        if not recent_done:
            st.caption("Поки нічого.")
        for t in recent_done:
            c_t, c_edit, c_undo = st.columns([6, 1, 1])
            c_t.write(f"✅ {t['title']} ({t['completed_at']:%d.%m %H:%M})")
            if t["description"]:
                c_t.caption(f"💭 {short(t['description'], 200)}")
            if c_edit.button("✏️", key=f"edit_done_{t['id']}",
                             help="Редагувати / дописати враження"):
                st.session_state["edit_task_id"] = t["id"]
                st.rerun()
            if c_undo.button("↩️", key=f"undo_{t['id']}", help="Повернути в активні"):
                db.set_task_done(user_id, t["id"], False)
                st.rerun()

# ================== Вкладка «Підсумок і поради» ==================
with tab_summary:
    period = st.radio("Період", ["День", "Тиждень"], horizontal=True, key="sum_period")
    today = date.today()
    if period == "День":
        first_day, last_day = today, today
    else:
        first_day = start_of_week(today)
        last_day = first_day + timedelta(days=6)
    st.caption(f"Період: {first_day:%d.%m.%Y} – {last_day:%d.%m.%Y}")

    done = db.get_done_tasks(user_id, first_day, last_day)
    ranked_all = priority.rank_tasks(db.get_open_tasks(user_id))
    unfinished = [t for t in ranked_all if t["due_date"] <= last_day]

    total = len(done) + len(unfinished)
    percent = round(len(done) / total * 100) if total else 0
    m1, m2, m3 = st.columns(3)
    m1.metric("Виконано", len(done))
    m2.metric("Не виконано", len(unfinished))
    m3.metric("Виконання", f"{percent}%")

    col_a, col_b = st.columns(2)
    with col_a:
        st.markdown("#### ✅ Виконано")
        if done:
            st.dataframe(tasks_to_table(done).drop(columns=["Бал"]), hide_index=True)
        else:
            st.caption("Поки нічого.")
    with col_b:
        st.markdown("#### ⏳ Не виконано")
        if unfinished:
            st.dataframe(tasks_to_table(unfinished), hide_index=True)
        else:
            st.caption("Усе вчасно!")

    st.subheader("Рекомендований порядок виконання")
    if ranked_all:
        st.dataframe(tasks_to_table(ranked_all), hide_index=True)
    else:
        st.caption("Активних завдань немає.")

    st.subheader("Поради від Сонечка")
    if st.button("Згенерувати поради", key="ai_btn"):
        up_start, up_end = day_bounds(today, today + timedelta(days=7))
        upcoming = db.get_events(user_id, up_start, up_end)
        with st.spinner("Сонечко аналізує ваш розклад..."):
            try:
                text = ai_advisor.generate_advice(
                    period, first_day, last_day, done, unfinished, ranked_all, upcoming)
                st.markdown(text)
            except ai_advisor.AdvisorError as err:
                st.warning(str(err))

# ================== Вкладка «Інші календарі» ==================
with tab_import:
    st.markdown("Підключіть інший календар за допомогою файлу **.ics**.")
    with st.expander("Де взяти файл .ics?"):
        st.markdown(
            "- **Google Calendar**: Налаштування → Імпорт і експорт → Експорт "
            "(завантажиться архів .zip, усередині файли .ics).\n"
            "- **Outlook**: Файл → Зберегти календар.\n"
            "- **Розклад університету**: шукайте на сторінці розкладу кнопку "
            "«Експорт», «iCal» або «.ics»."
        )

    with st.form("ics_form", clear_on_submit=True):
        ics_file = st.file_uploader("Файл календаря", type=["ics"])
        cal_name = st.text_input("Назва календаря",
                                 placeholder="Наприклад: Розклад університету "
                                             "(якщо залишити порожнім, буде назва файлу)")
        c1, c2 = st.columns(2)
        with c1:
            imp_from = st.date_input("Імпортувати події з",
                                     value=date.today() - timedelta(days=30), key="imp_from")
        with c2:
            imp_to = st.date_input("по", value=date.today() + timedelta(days=180), key="imp_to")
        imp_submit = st.form_submit_button("Імпортувати")

    if imp_submit:
        if ics_file is None:
            st.error("Оберіть файл .ics.")
        elif imp_to < imp_from:
            st.error("Кінцева дата не може бути раніше за початкову.")
        else:
            name = (cal_name.strip() or Path(ics_file.name).stem)[:100]
            try:
                found = ics_import.parse_ics(ics_file.getvalue(), imp_from, imp_to)
            except Exception as error:
                st.error("Не вдалося прочитати файл. Перевірте, що це календар у форматі .ics.")
                st.code(str(error))
            else:
                if not found:
                    st.warning("У файлі немає подій у вибраному періоді.")
                else:
                    calendar_id = db.save_calendar(user_id, name, ics_file.name[:255])
                    db.save_calendar_events(user_id, calendar_id, found, imp_from, imp_to)
                    # перезапуск, щоб нові події одразу з'явились на всіх вкладках
                    st.session_state["flash"] = f"Календар «{name}»: імпортовано подій — {len(found)} 📥"
                    st.rerun()

    st.subheader("Підключені календарі")
    calendars = db.get_calendars(user_id)
    if not calendars:
        st.caption("Поки що немає підключених календарів.")
    for c in calendars:
        c_name, c_info, c_del = st.columns([4, 3, 1])
        c_name.markdown(f"** {c['name']}**  \n{c['file_name'] or ''}")
        c_info.write(f"Подій: {c['events_count']}, оновлено {c['imported_at']:%d.%m.%Y %H:%M}")
        if c_del.button("🗑️", key=f"cal_del_{c['id']}",
                        help="Видалити календар разом з його подіями"):
            db.delete_calendar(user_id, c["id"])
            st.rerun()
    st.caption("Щоб оновити календар, імпортуйте новий файл з тією ж назвою календаря: "
               "нові події додадуться, змінені оновляться, а ті, яких уже нема у файлі, "
               "зникнуть (лише у вибраному періоді). Скасовані пари не імпортуються.")
