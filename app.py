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


def generate_time_slots():
    slots = []
    for h in range(24):
        slots.append(f"{h:02d}:00")
        slots.append(f"{h:02d}:30")
    return slots


def format_duration_from_slots(slot_count):
    total_minutes = slot_count * 30
    hours = total_minutes // 60
    minutes = total_minutes % 60

    if hours == 0:
        return f"{minutes}분"

    if minutes == 0:
        return f"{hours}시간"

    return f"{hours}시간 {minutes}분"


def is_row_filled(row):
    activity = clean_cell(row["한 일"])
    category = clean_cell(row["분류"])
    focus = clean_cell(row["집중도"])
    memo = clean_cell(row["메모"])

    return bool(activity or category or focus or memo)


# =========================
# DB 함수
# =========================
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

    for slot in generate_time_slots():
        if slot in saved:
            data.append(
                {
                    "시간": slot,
                    "한 일": saved[slot]["activity"] or "",
                    "분류": saved[slot]["category"] or "",
                    "집중도": saved[slot]["focus"] or "",
                    "메모": saved[slot]["memo"] or "",
                }
            )
        else:
            data.append(
                {
                    "시간": slot,
                    "한 일": "",
                    "분류": "",
                    "집중도": "",
                    "메모": "",
                }
            )

    return pd.DataFrame(data)


def save_day_logs(log_date_str, df):
    # 해당 날짜를 먼저 지우고, 내용이 있는 칸만 다시 저장합니다.
    # 이렇게 해야 빈 칸까지 DB에 쌓이지 않고, "작성 시작일"도 정확해집니다.
    cur.execute("DELETE FROM time_logs WHERE log_date = ?", (log_date_str,))

    for _, row in df.iterrows():
        hour = clean_cell(row["시간"])
        activity = clean_cell(row["한 일"])
        category = clean_cell(row["분류"])
        focus = clean_cell(row["집중도"])
        memo = clean_cell(row["메모"])

        if not (activity or category or focus or memo):
            continue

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
    note = clean_cell(note)

    if note:
        cur.execute(
            """
            INSERT OR REPLACE INTO daily_notes
            (log_date, note)
            VALUES (?, ?)
            """,
            (log_date_str, note),
        )
    else:
        cur.execute(
            """
            DELETE FROM daily_notes
            WHERE log_date = ?
            """,
            (log_date_str,),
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

    # 현재 날짜 기록을 지우고 어제 기록으로 덮어씁니다.
    cur.execute("DELETE FROM time_logs WHERE log_date = ?", (current_date_str,))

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

    cur.execute("DELETE FROM daily_notes WHERE log_date = ?", (current_date_str,))

    if prev_note:
        save_daily_note(current_date_str, prev_note)

    conn.commit()
    return len(prev_logs)


def get_first_record_date():
    row = cur.execute(
        """
        SELECT MIN(log_date) AS first_date
        FROM (
            SELECT log_date
            FROM time_logs
            WHERE TRIM(COALESCE(activity, '')) <> ''
               OR TRIM(COALESCE(category, '')) <> ''
               OR TRIM(COALESCE(focus, '')) <> ''
               OR TRIM(COALESCE(memo, '')) <> ''

            UNION

            SELECT log_date
            FROM daily_notes
            WHERE TRIM(COALESCE(note, '')) <> ''
        ) AS all_records
        """
    ).fetchone()

    if row and row["first_date"]:
        return row["first_date"]

    return "-"


def get_total_recorded_slots():
    row = cur.execute(
        """
        SELECT COUNT(*) AS cnt
        FROM time_logs
        WHERE TRIM(COALESCE(activity, '')) <> ''
           OR TRIM(COALESCE(category, '')) <> ''
           OR TRIM(COALESCE(focus, '')) <> ''
           OR TRIM(COALESCE(memo, '')) <> ''
        """
    ).fetchone()

    return int(row["cnt"] or 0)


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


def get_scope_condition(scope, selected_date_str, range_start, range_end):
    if scope == "현재 선택한 날짜만":
        return " AND log_date = ? ", [selected_date_str]

    if scope == "날짜 범위":
        return " AND log_date BETWEEN ? AND ? ", [str(range_start), str(range_end)]

    return "", []


def search_keyword_logs(keyword, scope, selected_date_str, range_start, range_end):
    keyword = clean_cell(keyword)

    if not keyword:
        return pd.DataFrame()

    scope_sql, scope_params = get_scope_condition(
        scope,
        selected_date_str,
        range_start,
        range_end,
    )

    like_keyword = f"%{keyword}%"

    rows = cur.execute(
        f"""
        SELECT log_date, hour, activity, category, focus, memo
        FROM time_logs
        WHERE (
            activity LIKE ?
            OR category LIKE ?
            OR memo LIKE ?
        )
        {scope_sql}
        ORDER BY log_date ASC, hour ASC
        """,
        [like_keyword, like_keyword, like_keyword] + scope_params,
    ).fetchall()

    return pd.DataFrame([dict(row) for row in rows])


def delete_keyword_logs(keyword, scope, selected_date_str, range_start, range_end):
    keyword = clean_cell(keyword)

    if not keyword:
        return 0

    scope_sql, scope_params = get_scope_condition(
        scope,
        selected_date_str,
        range_start,
        range_end,
    )

    like_keyword = f"%{keyword}%"

    before = search_keyword_logs(
        keyword,
        scope,
        selected_date_str,
        range_start,
        range_end,
    )

    cur.execute(
        f"""
        DELETE FROM time_logs
        WHERE (
            activity LIKE ?
            OR category LIKE ?
            OR memo LIKE ?
        )
        {scope_sql}
        """,
        [like_keyword, like_keyword, like_keyword] + scope_params,
    )

    conn.commit()
    return len(before)


def search_keyword_notes(keyword, scope, selected_date_str, range_start, range_end):
    keyword = clean_cell(keyword)

    if not keyword:
        return pd.DataFrame()

    scope_sql, scope_params = get_scope_condition(
        scope,
        selected_date_str,
        range_start,
        range_end,
    )

    like_keyword = f"%{keyword}%"

    rows = cur.execute(
        f"""
        SELECT log_date, note
        FROM daily_notes
        WHERE note LIKE ?
        {scope_sql}
        ORDER BY log_date ASC
        """,
        [like_keyword] + scope_params,
    ).fetchall()

    return pd.DataFrame([dict(row) for row in rows])


def delete_keyword_notes(keyword, scope, selected_date_str, range_start, range_end):
    keyword = clean_cell(keyword)

    if not keyword:
        return 0

    before = search_keyword_notes(
        keyword,
        scope,
        selected_date_str,
        range_start,
        range_end,
    )

    scope_sql, scope_params = get_scope_condition(
        scope,
        selected_date_str,
        range_start,
        range_end,
    )

    like_keyword = f"%{keyword}%"

    cur.execute(
        f"""
        DELETE FROM daily_notes
        WHERE note LIKE ?
        {scope_sql}
        """,
        [like_keyword] + scope_params,
    )

    conn.commit()
    return len(before)


# =========================
# 화면 시작
# =========================
st.title("🕒 TimeSheet24")
st.caption("하루 24시간을 30분 단위, 총 48칸으로 기록하는 일지 앱입니다.")

st.divider()


# =========================
# 상단 정보
# =========================
info1, info2, info3 = st.columns(3)

first_date = get_first_record_date()
total_slots = get_total_recorded_slots()

with info1:
    st.metric("작성 시작일", first_date)

with info2:
    st.metric("누적 기록 칸", f"{total_slots}칸")

with info3:
    st.metric("누적 기록 시간", format_duration_from_slots(total_slots))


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
        st.success(f"어제 기록 {copied_count}개 칸을 복사했습니다.")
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
# 30분 단위 기록표
# =========================
st.subheader("30분 단위 기록표")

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
    st.rerun()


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

filled_df = summary_df[summary_df.apply(is_row_filled, axis=1)]

recorded_slots = len(filled_df)
empty_slots = 48 - recorded_slots

metric1, metric2, metric3 = st.columns(3)

with metric1:
    st.metric("기록된 칸", f"{recorded_slots}칸")

with metric2:
    st.metric("빈 칸", f"{empty_slots}칸")

with metric3:
    st.metric("기록 시간", format_duration_from_slots(recorded_slots))


if filled_df.empty:
    st.info("아직 기록된 시간이 없습니다.")
else:
    focus_values = pd.to_numeric(filled_df["집중도"], errors="coerce").dropna()

    if len(focus_values) > 0:
        st.metric("평균 집중도", round(focus_values.mean(), 2))

    st.markdown("### 분류별 시간")

    category_df = filled_df[filled_df["분류"] != ""]

    if category_df.empty:
        st.info("분류가 입력된 기록이 없습니다.")
    else:
        category_hours = category_df["분류"].value_counts() * 0.5
        category_hours.name = "시간"

        st.bar_chart(category_hours)

        category_table = category_hours.rename_axis("분류").reset_index()
        st.dataframe(
            category_table,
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
# 키워드 삭제
# =========================
st.divider()
st.subheader("키워드로 기록 삭제")

with st.expander("단어 / 키워드가 포함된 기록 삭제하기"):
    st.warning("삭제는 되돌릴 수 없습니다. 먼저 미리보기로 확인한 뒤 삭제하세요.")

    keyword = st.text_input(
        "삭제할 키워드",
        placeholder="예: 공부, 잠, 과외, 데이트, 낭비",
    )

    scope = st.radio(
        "삭제 범위",
        ["전체 기간", "현재 선택한 날짜만", "날짜 범위"],
        horizontal=True,
    )

    range_start = selected_date
    range_end = selected_date

    if scope == "날짜 범위":
        c1, c2 = st.columns(2)

        with c1:
            range_start = st.date_input("시작일", value=selected_date)

        with c2:
            range_end = st.date_input("종료일", value=selected_date)

    include_notes = st.checkbox("하루 회고에서도 해당 키워드 삭제")

    if keyword.strip():
        matched_logs = search_keyword_logs(
            keyword,
            scope,
            selected_date_str,
            range_start,
            range_end,
        )

        matched_notes = pd.DataFrame()

        if include_notes:
            matched_notes = search_keyword_notes(
                keyword,
                scope,
                selected_date_str,
                range_start,
                range_end,
            )

        st.markdown("### 삭제 대상 미리보기")

        st.write(f"시간 기록 삭제 대상: {len(matched_logs)}개")

        if not matched_logs.empty:
            st.dataframe(
                matched_logs.rename(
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

        if include_notes:
            st.write(f"하루 회고 삭제 대상: {len(matched_notes)}개")

            if not matched_notes.empty:
                st.dataframe(
                    matched_notes.rename(
                        columns={
                            "log_date": "날짜",
                            "note": "하루 회고",
                        }
                    ),
                    use_container_width=True,
                    hide_index=True,
                )

        delete_confirm = st.checkbox("위 기록을 삭제하겠습니다.")

        if delete_confirm:
            if st.button("키워드 포함 기록 삭제", type="primary"):
                deleted_logs = delete_keyword_logs(
                    keyword,
                    scope,
                    selected_date_str,
                    range_start,
                    range_end,
                )

                deleted_notes = 0

                if include_notes:
                    deleted_notes = delete_keyword_notes(
                        keyword,
                        scope,
                        selected_date_str,
                        range_start,
                        range_end,
                    )

                st.warning(
                    f"삭제 완료: 시간 기록 {deleted_logs}개, 하루 회고 {deleted_notes}개"
                )
                st.rerun()
    else:
        st.info("삭제할 키워드를 입력하면 미리보기가 표시됩니다.")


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

    week_filled = week_df[
        (week_df["activity"] != "")
        | (week_df["category"] != "")
        | (week_df["focus"].fillna("").astype(str).str.strip() != "")
        | (week_df["memo"].fillna("").astype(str).str.strip() != "")
    ]

    week_slots = len(week_filled)

    st.metric("이번 주 기록 시간", format_duration_from_slots(week_slots))

    if not week_filled.empty:
        week_category = week_filled[week_filled["category"] != ""]["category"].value_counts() * 0.5

        if not week_category.empty:
            st.markdown("### 이번 주 분류별 시간")
            st.bar_chart(week_category)

            week_category_table = week_category.rename_axis("분류").reset_index(name="시간")
            st.dataframe(
                week_category_table,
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
