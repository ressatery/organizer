import hashlib
import secrets

import streamlit as st

import db

HASH_ITERATIONS = 100_000


def make_hash(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(),
                               HASH_ITERATIONS).hex()


def hash_password(password):
    salt = secrets.token_hex(16)
    return f"{salt}${make_hash(password, salt)}"


def check_password(password, stored_hash):
    salt, saved = stored_hash.split("$")
    return secrets.compare_digest(make_hash(password, salt), saved)


def show_auth_page():
    st.title("✨ Ваш улюблений календарик ✨")
    tab_login, tab_register = st.tabs(["🔑 Вхід", "📝 Реєстрація"])

    with tab_login:
        with st.form("login_form"):
            username = st.text_input("Логін")
            password = st.text_input("Пароль", type="password")
            login_clicked = st.form_submit_button("Увійти")

        if login_clicked:
            user = db.get_user(username.strip())
            if user and check_password(password, user["password_hash"]):
                st.session_state["user"] = {"id": user["id"], "username": user["username"]}
                st.rerun()
            else:
                st.error("Неправильний логін або пароль.")

    with tab_register:
        with st.form("register_form"):
            new_name = st.text_input("Логін", max_chars=50)
            new_pass = st.text_input("Пароль (щонайменше 6 символів)", type="password")
            new_pass2 = st.text_input("Повторіть пароль", type="password")
            register_clicked = st.form_submit_button("Зареєструватися")

        if register_clicked:
            name = new_name.strip()
            if len(name) < 3:
                st.error("Логін має містити щонайменше 3 символи.")
            elif len(new_pass) < 6:
                st.error("Пароль має містити щонайменше 6 символів.")
            elif new_pass != new_pass2:
                st.error("Паролі не збігаються.")
            elif db.get_user(name):
                st.error("Такий логін уже зайнятий.")
            else:
                user = db.create_user(name, hash_password(new_pass))
                db.claim_old_records(user["id"])
                st.session_state["user"] = user
                st.session_state["flash"] = "Реєстрація успішна. Вітаємо! 🎉"
                st.rerun()
