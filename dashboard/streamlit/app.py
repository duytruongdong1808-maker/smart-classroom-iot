"""N06 event dashboard (read-only, port 8501).

Reads the `events` table written by the rule-based detector plus gateway telemetry,
through dashboard/event-detector/queries.py. No control actions live here: device
control belongs to the Gateway UI (T10).

Run from the repo root:
    streamlit run dashboard/streamlit/app.py --server.port 8501
"""
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

DETECTOR_DIR = Path(__file__).resolve().parents[1] / "event-detector"
sys.path.insert(0, str(DETECTOR_DIR))
import queries  # noqa: E402  (lives in a hyphenated folder, so it is imported by path)
from detector import db_path  # noqa: E402

RANGES = {
    "Last hour": timedelta(hours=1),
    "Last 6 hours": timedelta(hours=6),
    "Last 24 hours": timedelta(hours=24),
    "Last 7 days": timedelta(days=7),
    "All time": None,
}
SEVERITY_COLORS = {"CRITICAL": "#c0392b", "WARNING": "#d08a2c", "INFO": "#3f7f9f"}
SEVERITY_ORDER = ["CRITICAL", "WARNING", "INFO"]
TYPE_LABELS = {
    "HIGH_TEMPERATURE": "High temperature",
    "NODE_OFFLINE": "Node offline",
    "FAN_RUNNING_TOO_LONG": "Fan running too long",
    "OCCUPIED_BUT_LIGHT_OFF": "Occupied, light off",
}

st.set_page_config(page_title="Classroom Events", page_icon="📋", layout="wide")
st.markdown(
    """
    <style>
      .block-container { padding-top: 1.6rem; max-width: 1280px; }
      [data-testid="stMetricValue"] { font-variant-numeric: tabular-nums; }
      h1 { letter-spacing: .01em; }
    </style>
    """,
    unsafe_allow_html=True,
)


def fmt_duration(seconds):
    if seconds is None or pd.isna(seconds):
        return "—"
    seconds = int(seconds)
    if seconds < 60:
        return f"{seconds} s"
    minutes, sec = divmod(seconds, 60)
    if minutes < 60:
        return f"{minutes} min {sec} s"
    hours, minutes = divmod(minutes, 60)
    return f"{hours} h {minutes} min"


def sidebar():
    st.sidebar.header("Filters")
    default_db = str(db_path())
    path = st.sidebar.text_input("Database", value=default_db, help="SQLite file shared with the gateway (SQLITE_PATH).")
    range_label = st.sidebar.selectbox("Time range", list(RANGES), index=2)
    node_list = queries.nodes(path)["node_id"].tolist()
    node_ids = st.sidebar.multiselect("Nodes", node_list, placeholder="All nodes")
    types = st.sidebar.multiselect(
        "Event types", list(TYPE_LABELS), format_func=TYPE_LABELS.get, placeholder="All types"
    )
    severities = st.sidebar.multiselect("Severity", SEVERITY_ORDER, placeholder="All severities")
    statuses = st.sidebar.multiselect("Status", ["OPEN", "CLOSED"], placeholder="Open and closed")
    live = st.sidebar.toggle("Refresh every 5 s", value=True)
    st.sidebar.caption("Read-only view. Use the Gateway UI on port 8000 to control the room.")
    return {
        "path": path,
        "range": RANGES[range_label],
        "range_label": range_label,
        "node_ids": node_ids or None,
        "types": types or None,
        "severities": severities or None,
        "statuses": statuses or None,
        "live": live,
    }


def time_window(span):
    end = datetime.now(timezone.utc)
    return (end - span if span else None), end


def timeline_figure(frame, start, end):
    """One lane per event type; bars span start_ts..end_ts (open events run to now)."""
    fig = go.Figure()
    now = pd.Timestamp(end)
    for severity in SEVERITY_ORDER:
        part = frame[frame["severity"] == severity]
        if part.empty:
            continue
        finish = part["end_ts"].fillna(now)
        duration_ms = (finish - part["start_ts"]).dt.total_seconds() * 1000
        fig.add_trace(go.Bar(
            base=part["start_ts"],
            x=duration_ms.clip(lower=20_000),  # keep instant events visible
            y=part["type"].map(TYPE_LABELS).fillna(part["type"]),
            orientation="h",
            name=severity.title(),
            marker_color=SEVERITY_COLORS[severity],
            marker_line_width=0,
            opacity=0.9,
            customdata=list(zip(
                part["node_id"],
                part["status"],
                part["start_ts"].dt.strftime("%H:%M:%S"),
                part["end_ts"].dt.strftime("%H:%M:%S").fillna("still open"),
                part["value"].round(1).astype(str),
            )),
            hovertemplate="%{y}<br>%{customdata[0]} · %{customdata[1]}<br>"
                          "%{customdata[2]} → %{customdata[3]}<br>value %{customdata[4]}<extra></extra>",
        ))
    # Zoom to where events actually are, but never past the selected window.
    first = frame["start_ts"].min()
    span = max(now - first, pd.Timedelta(minutes=10))
    left = first - span * 0.05
    if start is not None:
        left = max(left, pd.Timestamp(start))
    fig.update_layout(
        barmode="overlay",
        height=90 + 46 * max(1, frame["type"].nunique()),
        margin=dict(l=10, r=10, t=10, b=10),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0),
        xaxis=dict(type="date", range=[left, now], showgrid=True),
        yaxis=dict(title=None, categoryorder="category descending"),
    )
    return fig


def telemetry_figure(tele, ev, fan_on_c=30.0):
    fig = go.Figure()
    tele = tele.sort_values("gateway_received_at")
    fig.add_trace(go.Scatter(
        x=tele["gateway_received_at"], y=tele["temperature"], name="Temperature (°C)",
        mode="lines", line=dict(color="#c56a1c", width=1.8),
    ))
    fig.add_trace(go.Scatter(
        x=tele["gateway_received_at"], y=tele["humidity"], name="Humidity (%RH)",
        mode="lines", line=dict(color="#3f7f9f", width=1.4), yaxis="y2",
    ))
    fig.add_hline(y=fan_on_c, line_dash="dot", line_color="#c56a1c", opacity=0.6,
                  annotation_text=f"fan on {fan_on_c:g} °C", annotation_position="top left")
    hot = ev[ev["type"] == "HIGH_TEMPERATURE"]
    now = pd.Timestamp.now(tz="UTC")
    for _, row in hot.iterrows():
        fig.add_vrect(x0=row["start_ts"], x1=row["end_ts"] if pd.notna(row["end_ts"]) else now,
                      fillcolor="#c56a1c", opacity=0.08, line_width=0)
    fig.update_layout(
        height=320, margin=dict(l=10, r=10, t=10, b=10),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0),
        yaxis=dict(title="°C"),
        yaxis2=dict(title="%RH", overlaying="y", side="right", showgrid=False),
    )
    return fig


def event_stats(frame):
    columns = ["type", "count", "mean_duration_seconds", "open_count"]
    if frame.empty:
        return pd.DataFrame(columns=columns)
    data = frame.copy()
    data["duration"] = (data["end_ts"] - data["start_ts"]).dt.total_seconds().where(data["status"] == "CLOSED")
    data["is_open"] = data["status"] == "OPEN"
    return data.groupby("type", as_index=False).agg(
        count=("id", "size"), mean_duration_seconds=("duration", "mean"),
        open_count=("is_open", "sum"))[columns]


def render(f):
    start, end = time_window(f["range"])
    ev = queries.events(f["path"], start, end, f["node_ids"], f["types"], f["severities"], f["statuses"])
    # Events that started before the window but are still open matter too.
    if start is not None and (f["statuses"] is None or "OPEN" in f["statuses"]):
        still_open = queries.events(f["path"], None, start, f["node_ids"], f["types"], f["severities"], ["OPEN"])
        ev = pd.concat([ev, still_open], ignore_index=True).drop_duplicates("id")
    stats = event_stats(ev)
    tele = queries.telemetry(f["path"], start, end, None, limit=5000)
    state = queries.device_state(f["path"], None, None, limit=1)

    st.title("Classroom events")
    st.caption(
        f"{f['range_label']} · rule-based detector (N06) · data from `{Path(f['path']).name}` · "
        f"updated {datetime.now().strftime('%H:%M:%S')}"
    )

    if ev.empty and tele.empty:
        st.info(
            "No data in this range yet. Start the gateway and the detector, or create a demo database with "
            "`python dashboard/event-detector/seed_demo_db.py` and point the Database field at `data/demo.db`."
        )
        return

    open_now = int((ev["status"] == "OPEN").sum()) if not ev.empty else 0
    critical = int((ev["severity"] == "CRITICAL").sum()) if not ev.empty else 0
    closed = ev[ev["status"] == "CLOSED"] if not ev.empty else ev
    mean_dur = (closed["end_ts"] - closed["start_ts"]).dt.total_seconds().mean() if not closed.empty else None
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Events", len(ev))
    c2.metric("Open now", open_now)
    c3.metric("Critical", critical)
    c4.metric("Mean duration (closed)", fmt_duration(mean_dur))

    st.subheader("Timeline")
    if ev.empty:
        st.write("No events match these filters.")
    else:
        st.plotly_chart(timeline_figure(ev, start, end), use_container_width=True)

    left, right = st.columns([3, 2], gap="large")
    with left:
        st.subheader("Temperature and humidity")
        if tele.empty:
            st.write("No telemetry in this range.")
        else:
            fan_on = float(state["fan_on_c"].iloc[0]) if not state.empty and pd.notna(state["fan_on_c"].iloc[0]) else 30.0
            st.plotly_chart(telemetry_figure(tele, ev, fan_on), use_container_width=True)
            st.caption("Shaded spans are HIGH_TEMPERATURE events.")
    with right:
        st.subheader("By type")
        if stats.empty:
            st.write("No events match these filters.")
        else:
            table = stats.assign(
                type=stats["type"].map(TYPE_LABELS).fillna(stats["type"]),
                mean_duration=stats["mean_duration_seconds"].map(fmt_duration),
            )[["type", "count", "open_count", "mean_duration"]]
            st.dataframe(
                table, hide_index=True, use_container_width=True,
                column_config={
                    "type": "Event type", "count": "Events", "open_count": "Open",
                    "mean_duration": "Mean duration",
                },
            )

    st.subheader("Event log")
    if not ev.empty:
        log = ev.sort_values("start_ts", ascending=False).assign(
            type=lambda d: d["type"].map(TYPE_LABELS).fillna(d["type"]),
            duration=lambda d: ((d["end_ts"].fillna(pd.Timestamp(end)) - d["start_ts"]).dt.total_seconds()).map(fmt_duration),
        )[["start_ts", "end_ts", "type", "severity", "status", "node_id", "value", "duration"]]
        st.dataframe(
            log, hide_index=True, use_container_width=True, height=360,
            column_config={
                "start_ts": st.column_config.DatetimeColumn("Started", format="YYYY-MM-DD HH:mm:ss"),
                "end_ts": st.column_config.DatetimeColumn("Ended", format="YYYY-MM-DD HH:mm:ss"),
                "type": "Event", "severity": "Severity", "status": "Status", "node_id": "Node",
                "value": st.column_config.NumberColumn("Value", format="%.1f"), "duration": "Duration",
            },
        )


filters = sidebar()
if filters["live"]:
    st.fragment(run_every=5)(render)(filters)
else:
    render(filters)
