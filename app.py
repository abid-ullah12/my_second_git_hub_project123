"""app.py: CampusGuide, a single-file version that runs on Streamlit Cloud.

Everything is in this file: the database, deadline colors, and the page.
Only app.py and requirements.txt are needed in the GitHub repo.
"""
import os
import sqlite3
from datetime import datetime, timedelta

import pandas as pd
import streamlit as st

DB_PATH = "campusguide.db"
ITEM_TYPES = ["Quiz", "Assignment", "Project", "Presentation"]
ITEM_STATUSES = ["Pending", "Done"]
DEADLINE_FORMAT = "%Y-%m-%dT%H:%M"
GROQ_MODEL = "llama-3.3-70b-versatile"  # change here if you switch models later

URGENCY_COLORS = {
    "Done": "#9e9e9e",
    "Overdue": "#e53935",
    "Due within 24h": "#fb8c00",
    "Due within 3 days": "#fdd835",
    "Later": "#43a047",
}


# ---------- Database ----------

def run_sql(sql: str, params: tuple = ()) -> list[dict]:
    """Run one SQL statement and return the rows as dictionaries (empty for writes)."""
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        with conn:  # commits on success, rolls back on error
            rows = conn.execute(sql, params).fetchall()
            return [dict(row) for row in rows]
    finally:
        conn.close()


def init_db() -> None:
    """Create the table if it does not exist yet. Safe to run on every page load."""
    run_sql("""
        CREATE TABLE IF NOT EXISTS academic_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            item_type TEXT NOT NULL,
            title TEXT NOT NULL,
            subject TEXT NOT NULL,
            deadline TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'Pending'
        )
    """)


def load_items() -> list[dict]:
    """Return all items sorted by nearest deadline."""
    return run_sql("SELECT * FROM academic_items ORDER BY deadline")


def save_item(item_type: str, title: str, subject: str, deadline: str) -> None:
    """Insert a new item after checking the title."""
    if not title.strip():
        raise ValueError("Title cannot be empty.")
    run_sql(
        "INSERT INTO academic_items (item_type, title, subject, deadline) VALUES (?, ?, ?, ?)",
        (item_type, title.strip(), subject.strip(), deadline),
    )


def change_item(item_id: int, item_type: str, title: str, subject: str, deadline: str, status: str) -> None:
    """Update every field of one item."""
    if not title.strip():
        raise ValueError("Title cannot be empty.")
    run_sql(
        "UPDATE academic_items SET item_type=?, title=?, subject=?, deadline=?, status=? WHERE id=?",
        (item_type, title.strip(), subject.strip(), deadline, status, item_id),
    )


def remove_item(item_id: int) -> None:
    """Delete one item."""
    run_sql("DELETE FROM academic_items WHERE id = ?", (item_id,))


def set_done(item_id: int) -> None:
    """Mark one item as done."""
    run_sql("UPDATE academic_items SET status = 'Done' WHERE id = ?", (item_id,))


# ---------- Deadline helpers ----------

def parse_deadline(text: str) -> datetime:
    """Turn 'YYYY-MM-DDTHH:MM' text into a datetime."""
    return datetime.strptime(text, DEADLINE_FORMAT)


def urgency_of(deadline: str, status: str, now: datetime) -> str:
    """Return one of: Done, Overdue, Due within 24h, Due within 3 days, Later."""
    if status == "Done":
        return "Done"
    left = parse_deadline(deadline) - now
    if left < timedelta(0):
        return "Overdue"
    if left <= timedelta(hours=24):
        return "Due within 24h"
    if left <= timedelta(days=3):
        return "Due within 3 days"
    return "Later"


def time_left_text(deadline: str, now: datetime) -> str:
    """Return text such as '1d 12h 0m left' or 'Overdue by 4h 0m'."""
    seconds = (parse_deadline(deadline) - now).total_seconds()
    minutes = int(abs(seconds) // 60)
    days, rest = divmod(minutes, 1440)
    hours, mins = divmod(rest, 60)
    text = f"{days}d {hours}h {mins}m"
    return f"Overdue by {text}" if seconds < 0 else f"{text} left"


def combine_date_time(day, clock) -> str:
    """Join a date and a time into the text format used for deadlines."""
    return f"{day.isoformat()}T{clock.strftime('%H:%M')}"


def split_deadline(text: str):
    """Split stored deadline text back into a date and a time for the form widgets."""
    parsed = parse_deadline(text)
    return parsed.date(), parsed.time().replace(second=0, microsecond=0)


def get_groq_key() -> str | None:
    """Read the Groq key from Streamlit Secrets, or from the environment as a fallback."""
    try:
        key = st.secrets.get("GROQ_API_KEY")
    except Exception:
        key = None
    return key or os.environ.get("GROQ_API_KEY")


def flash(message: str) -> None:
    """Store a success message, then refresh so the table shows the new data."""
    st.session_state["flash"] = message
    st.rerun()


# ---------- Page ----------
st.set_page_config(page_title="CampusGuide", page_icon="🎓", layout="wide")
init_db()

with st.sidebar:
    st.header("Settings")
    if get_groq_key():
        st.success("Groq key found. AI features are ready.")
    else:
        st.warning("No GROQ_API_KEY set. AI features stay off until you add one.")
    st.caption(f"Groq model: {GROQ_MODEL}")

st.title("🎓 CampusGuide")
st.header("Academic Tracker")

if "flash" in st.session_state:
    st.success(st.session_state.pop("flash"))

# 1. Add a new item
with st.expander("➕ Add a new item", expanded=True):
    with st.form("add_form", clear_on_submit=True):
        col1, col2 = st.columns(2)
        new_type = col1.selectbox("Type", ITEM_TYPES)
        new_title = col1.text_input("Title", placeholder="e.g. Chapter 4 quiz")
        new_subject = col2.text_input("Subject", placeholder="e.g. Math")
        new_date = col2.date_input("Deadline date")
        new_time = col2.time_input("Deadline time")
        add_clicked = st.form_submit_button("Save item")

    if add_clicked:
        try:
            save_item(new_type, new_title, new_subject, combine_date_time(new_date, new_time))
            flash("Item saved.")
        except ValueError as error:
            st.error(str(error))

# 2. Show items with color labels
st.subheader("Your items")
now = datetime.now()
items = load_items()

if not items:
    st.info("No items yet. Add your first quiz, assignment, project, or presentation above.")
else:
    rows = []
    for item in items:
        urgency = urgency_of(item["deadline"], item["status"], now)
        rows.append({
            "ID": item["id"],
            "Type": item["item_type"],
            "Title": item["title"],
            "Subject": item["subject"],
            "Deadline": parse_deadline(item["deadline"]).strftime("%a, %b %d %Y at %I:%M %p"),
            "Time left": "Completed" if urgency == "Done" else time_left_text(item["deadline"], now),
            "Status": item["status"],
            "Urgency": urgency,
        })
    df = pd.DataFrame(rows)

    def color_rows(row):
        color = URGENCY_COLORS.get(row["Urgency"], "#9e9e9e")
        return [f"background-color: {color}; color: black"] * len(row)

    st.dataframe(df.style.apply(color_rows, axis=1), hide_index=True)

    # 3. Edit, mark done, or delete one item
    st.subheader("Edit, finish, or delete")
    options = {f"#{i['id']} - {i['title']} ({i['item_type']})": i for i in items}
    choice = st.selectbox("Choose an item", list(options.keys()))
    selected = options[choice]
    sel_date, sel_time = split_deadline(selected["deadline"])

    with st.form("edit_form"):
        col1, col2 = st.columns(2)
        edit_type = col1.selectbox("Type", ITEM_TYPES, index=ITEM_TYPES.index(selected["item_type"]))
        edit_title = col1.text_input("Title", value=selected["title"])
        edit_status = col1.selectbox("Status", ITEM_STATUSES, index=ITEM_STATUSES.index(selected["status"]))
        edit_subject = col2.text_input("Subject", value=selected["subject"])
        edit_date = col2.date_input("Deadline date", value=sel_date)
        edit_time = col2.time_input("Deadline time", value=sel_time)
        save_clicked = st.form_submit_button("Save changes")

    if save_clicked:
        try:
            change_item(selected["id"], edit_type, edit_title, edit_subject,
                        combine_date_time(edit_date, edit_time), edit_status)
            flash("Changes saved.")
        except ValueError as error:
            st.error(str(error))

    col_done, col_delete = st.columns(2)
    if col_done.button("✅ Mark as done", use_container_width=True):
        set_done(selected["id"])
        flash(f"'{selected['title']}' marked as done.")

    confirm_delete = col_delete.checkbox("I want to delete this item")
    if col_delete.button("🗑️ Delete item", use_container_width=True, disabled=not confirm_delete):
        remove_item(selected["id"])
        flash(f"'{selected['title']}' deleted.")
