import sqlite3
from pathlib import Path
from datetime import date, timedelta

import pandas as pd
import streamlit as st


# =========================
# 기본 설정
# =========================
st.set_page_config(
    page_title="TimeSheet24",
    page_icon="🕒",
    layout="wide",
)

DB_PATH = Path(__file__).with_name("daily_logs.db")


# =========================
# DB 연결
# =========================
def get_conn():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


conn = get_conn()
cur = conn.cursor()


# =========================
# DB 초기화
# =========================
def init_db():
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS time_logs (
            log_date TEXT NOT NULL,
            hour TEXT NOT NULL,
            activity TEXT,
            category TEXT,
            focus TEXT,
            memo TEXT,
            PRIMARY KEY (log_date, hour)
        )
        """
    )

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS daily_notes (
            log_date TEXT PRIMARY KEY,
            note TEXT
        )
        """
    )

    conn.commit()


init_db()


# =========================
# 옵션
# =========================
CATEGORY_OPTIONS = [
    "",
    "수면",
    "공부",
    "과제",
    "일",
    "과외",
    "투자",
    "코딩",
    "운동",
    "식사",
    "휴식",
    "이동",
    "데이트",
    "집안일",
    "낭비",
    "기타",
]

FOCUS_OPTIONS = ["", "1", "2", "3", "4", "5"]


# =========================
# 보조 함수
# =========================
def clean_cell(value):
    if pd.isna(value):
        return ""
    return str(value).strip()


def load_day_logs(log_date_str):
    rows = cur.execute(
        """
        SELECT hour, activity, category, focus, memo
        FROM time_logs
        WHERE log_date = ?
        ORDER BY hour ASC
        """,
        (log_date_str,),
    ).fetchall()

    saved = {row["hour"]: dict(row) for row in rows}

    data = []

    for h in range(24):
        hour = f"{h:02d}:00"

        if hour in saved:
            data.append(
                {
                    "시간": hour,
                    "한 일": saved[hour]["activity"] or "",
                    "분류": saved[hour]["category"] or "",
                    "집중도": saved[hour]["focus"] or "",
                    "메모": saved[hour]["memo"] or "",
                }
            )
        else:
            data.append(
                {
                    "시간": hour,
                    "한 일": "",
                    "분류": "",
                    "집중도": "",
                    "메모": "",
                }
            )

    return pd.DataFrame(data)


def save_day_logs(log_date_str, df):
    for _, row in df.iterrows():
        hour = clean_cell(row["시간"])
        activity = clean_cell(row["한 일"])
        category = clean_cell(row["분류"])
        focus = clean_cell(row["집중도"])
        memo = clean_cell(row["메모"])

        cur.execute(
            """
            INSERT OR REPLACE INTO time_logs
            (log_date, hour, activity, category, focus, memo)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (log_date_str, hour, activity, category, focus, memo),
        )

    conn.commit()


def load_daily_note(log_date_str):
    row = cur.execute(
        """
        SELECT note
        FROM daily_notes
        WHERE log_date = ?
        """,
        (log_date_str,),
    ).fetchone()

    if row:
        return row["note"] or ""

    return ""


def save_daily_note(log_date_str, note):
    cur.execute(
        """
        INSERT OR REPLACE INTO daily_notes
        (log_date, note)
        VALUES (?, ?)
        """,
        (log_date_str, note),
    )
    conn.commit()


def clear_day(log_date_str):
    cur.execute("DELETE FROM time_logs WHERE log_date = ?", (log_date_str,))
    cur.execute("DELETE FROM daily_notes WHERE log_date = ?", (log_date_str,))
    conn.commit()


def copy_from_previous_day(current_date_str):
    current = date.fromisoformat(current_date_str)
    previous = current - timedelta(days=1)
    previous_str = str(previous)

    prev_logs = cur.execute(
        """
        SELECT hour, activity, category, focus, memo
        FROM time_logs
        WHERE log_date = ?
        """,
        (previous_str,),
    ).fetchall()

    for row in prev_logs:
        cur.execute(
            """
            INSERT OR REPLACE INTO time_logs
            (log_date, hour, activity, category, focus, memo)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                current_date_str,
                row["hour"],
                row["activity"],
                row["category"],
                row["focus"],
                row["memo"],
            ),
        )

    prev_note = load_daily_note(previous_str)

    if prev_note:
        save_daily_note(current_date_str, prev_note)

    conn.commit()
    return len(prev_logs)


def get_week_summary(start_date):
    end_date = start_date + timedelta(days=6)

    rows = cur.execute(
        """
        SELECT log_date, hour, activity, category, focus, memo
        FROM time_logs
        WHERE log_date BETWEEN ? AND ?
        ORDER BY log_date ASC, hour ASC
        """,
        (str(start_date), str(end_date)),
    ).fetchall()

    return pd.DataFrame([dict(row) for row in rows])


# =========================
# 화면 시작
# =========================
st.title("🕒 TimeSheet24")
st.caption("하루 24시간을 엑셀처럼 기록하는 일지 앱입니다.")

st.divider()


# =========================
# 상단 컨트롤
# =========================
top1, top2, top3, top4 = st.columns([1.4, 1, 1, 1])

with top1:
    selected_date = st.date_input("날짜 선택", value=date.today())

selected_date_str = str(selected_date)

with top2:
    if st.button("어제 기록 복사"):
        copied_count = copy_from_previous_day(selected_date_str)
        st.success(f"어제 기록 {copied_count}개 시간대를 복사했습니다.")
        st.rerun()

with top3:
    clear_check = st.checkbox("삭제 확인")

with top4:
    if clear_check:
        if st.button("이 날짜 기록 삭제"):
            clear_day(selected_date_str)
            st.warning("해당 날짜 기록을 삭제했습니다.")
            st.rerun()


st.divider()


# =========================
# 24시간 기록표
# =========================
st.subheader("24시간 기록표")

df = load_day_logs(selected_date_str)

edited_df = st.data_editor(
    df,
    use_container_width=True,
    hide_index=True,
    num_rows="fixed",
    disabled=["시간"],
    column_config={
        "시간": st.column_config.TextColumn(
            "시간",
            width="small",
        ),
        "한 일": st.column_config.TextColumn(
            "한 일",
            width="large",
            help="이 시간대에 한 일을 적으시면 됩니다.",
        ),
        "분류": st.column_config.SelectboxColumn(
            "분류",
            options=CATEGORY_OPTIONS,
            width="medium",
        ),
        "집중도": st.column_config.SelectboxColumn(
            "집중도",
            options=FOCUS_OPTIONS,
            width="small",
            help="1 낮음 ~ 5 높음",
        ),
        "메모": st.column_config.TextColumn(
            "메모",
            width="large",
        ),
    },
)


# =========================
# 하루 회고
# =========================
st.divider()
st.subheader("하루 회고")

daily_note = st.text_area(
    "오늘 요약 / 느낀 점 / 내일 할 일",
    value=load_daily_note(selected_date_str),
    height=140,
)

if st.button("전체 저장", type="primary"):
    save_day_logs(selected_date_str, edited_df)
    save_daily_note(selected_date_str, daily_note)
    st.success("저장되었습니다.")


# =========================
# 오늘 요약
# =========================
st.divider()
st.subheader("오늘 요약")

summary_df = edited_df.copy()

summary_df["한 일"] = summary_df["한 일"].apply(clean_cell)
summary_df["분류"] = summary_df["분류"].apply(clean_cell)
summary_df["집중도"] = summary_df["집중도"].apply(clean_cell)
summary_df["메모"] = summary_df["메모"].apply(clean_cell)

filled_df = summary_df[summary_df["한 일"] != ""]

recorded_hours = len(filled_df)
empty_hours = 24 - recorded_hours

metric1, metric2, metric3 = st.columns(3)

with metric1:
    st.metric("기록된 시간", f"{recorded_hours}시간")

with metric2:
    st.metric("빈 시간", f"{empty_hours}시간")

with metric3:
    focus_values = pd.to_numeric(filled_df["집중도"], errors="coerce").dropna()

    if len(focus_values) > 0:
        st.metric("평균 집중도", round(focus_values.mean(), 2))
    else:
        st.metric("평균 집중도", "-")


if filled_df.empty:
    st.info("아직 기록된 시간이 없습니다.")
else:
    st.markdown("### 분류별 시간")

    category_df = filled_df[filled_df["분류"] != ""]

    if category_df.empty:
        st.info("분류가 입력된 기록이 없습니다.")
    else:
        category_count = category_df["분류"].value_counts()

        st.bar_chart(category_count)

        st.dataframe(
            category_count.rename_axis("분류").reset_index(name="시간"),
            use_container_width=True,
            hide_index=True,
        )

    st.markdown("### 기록된 내용")

    st.dataframe(
        filled_df,
        use_container_width=True,
        hide_index=True,
    )


# =========================
# 주간 요약
# =========================
st.divider()
st.subheader("주간 요약")

week_start = selected_date - timedelta(days=selected_date.weekday())
week_end = week_start + timedelta(days=6)

st.caption(f"{week_start} ~ {week_end}")

week_df = get_week_summary(week_start)

if week_df.empty:
    st.info("이번 주 기록이 없습니다.")
else:
    week_df["activity"] = week_df["activity"].fillna("").astype(str).str.strip()
    week_df["category"] = week_df["category"].fillna("").astype(str).str.strip()

    week_filled = week_df[week_df["activity"] != ""]

    st.metric("이번 주 기록 시간", f"{len(week_filled)}시간")

    if not week_filled.empty:
        week_category = week_filled[week_filled["category"] != ""]["category"].value_counts()

        if not week_category.empty:
            st.markdown("### 이번 주 분류별 시간")
            st.bar_chart(week_category)

            st.dataframe(
                week_category.rename_axis("분류").reset_index(name="시간"),
                use_container_width=True,
                hide_index=True,
            )

        with st.expander("이번 주 전체 기록 보기"):
            st.dataframe(
                week_filled.rename(
                    columns={
                        "log_date": "날짜",
                        "hour": "시간",
                        "activity": "한 일",
                        "category": "분류",
                        "focus": "집중도",
                        "memo": "메모",
                    }
                ),
                use_container_width=True,
                hide_index=True,
            )
