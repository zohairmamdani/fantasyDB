import io
import sqlite3
from typing import Dict, List

import pandas as pd
import streamlit as st

# ---- App config (must be the first Streamlit call) ----
st.set_page_config(page_title="NFL 2025 Offseason Board", page_icon="🏈", layout="wide")

# Display names used in your CSV
PRETTY_COLS = [
    "Team",
    "Significant player changes (adds/departures/draft)",
    "Effect of player changes (Offense / Defense / Special Teams)",
    "Coaching changes (HC/OC/DC)",
    "Effect of coaching changes (Offense / Defense)",
    "Fantasy outlook (Team Offense)",
    "Fantasy outlook (Team Defense)",
    "Net vs. 2024 (Pos/Neu/Neg)",
    "Sources (high level)",
    "Waiver/Late-Round Targets",
    "Early-season Start/Sit (Weeks 1–3)",
]

# Mapping from snake_case (SQLite) -> pretty names (CSV)
SNAKE_TO_PRETTY: Dict[str, str] = {
    "team": "Team",
    "significant_player_changes_adds_departures_draft": "Significant player changes (adds/departures/draft)",
    "effect_of_player_changes_offense__defense__special_teams": "Effect of player changes (Offense / Defense / Special Teams)",
    "coaching_changes_hc_oc_dc": "Coaching changes (HC/OC/DC)",
    "effect_of_coaching_changes_offense__defense": "Effect of coaching changes (Offense / Defense)",
    "fantasy_outlook_team_offense": "Fantasy outlook (Team Offense)",
    "fantasy_outlook_team_defense": "Fantasy outlook (Team Defense)",
    "net_vs__2024_pos_neu_neg": "Net vs. 2024 (Pos/Neu/Neg)",
    "sources_high_level": "Sources (high level)",
    "waiver_late_round_targets": "Waiver/Late-Round Targets",
    "early_season_start_sit_weeks_1_3": "Early-season Start/Sit (Weeks 1–3)",
}

# ---- Helpers ----
def text_filter(df: pd.DataFrame, query: str, cols: List[str]) -> pd.DataFrame:
    if not query:
        return df
    q = query.strip().lower()
    mask = pd.Series(False, index=df.index)
    for c in cols:
        if c in df.columns:
            mask |= df[c].fillna("").astype(str).str.lower().str.contains(q, na=False)
    return df[mask]

# ---- Data loaders ----
@st.cache_data(show_spinner=False)
def load_from_csv(path: str) -> pd.DataFrame:
    df = pd.read_csv(path)
    try:
        df = df[[c for c in PRETTY_COLS if c in df.columns]]
    except Exception:
        pass
    return df

@st.cache_data(show_spinner=False)
def load_from_sqlite(path: str) -> pd.DataFrame:
    con = sqlite3.connect(path)
    df = pd.read_sql_query("SELECT * FROM team_changes;", con)
    con.close()
    remap = {k: v for k, v in SNAKE_TO_PRETTY.items() if k in df.columns}
    df = df.rename(columns=remap)
    ordered = [c for c in PRETTY_COLS if c in df.columns]
    return df[ordered] if ordered else df

@st.cache_data(show_spinner=False)
def load_from_supabase(table_name: str = "team_changes") -> pd.DataFrame:
    if "supabase" not in st.secrets:
        st.error('Missing [supabase] in .streamlit/secrets.toml')
        return pd.DataFrame()
    try:
        from supabase import create_client
    except Exception:
        st.error("Supabase client not installed. `pip install supabase>=2.5` in this env.")
        return pd.DataFrame()

    url = st.secrets["supabase"].get("url")
    key = st.secrets["supabase"].get("key")
    if not url or not key:
        st.error("Supabase URL/key not set in secrets.")
        return pd.DataFrame()

    try:
        client = create_client(url, key)
        resp = client.table(table_name).select("*").execute()
        df = pd.DataFrame(resp.data or [])
    except Exception as e:
        st.error(f"Supabase query failed: {e}")
        return pd.DataFrame()

    remap = {k: v for k, v in SNAKE_TO_PRETTY.items() if k in df.columns}
    if remap:
        df = df.rename(columns=remap)
    ordered = [c for c in PRETTY_COLS if c in df.columns]
    return df[ordered] if ordered else df

def build_downloads(df: pd.DataFrame):
    csv_bytes = df.to_csv(index=False).encode("utf-8")
    st.download_button("⬇️ Download filtered CSV", data=csv_bytes,
                       file_name="offseason_board_filtered.csv", mime="text/csv")
    bio = io.BytesIO()
    with pd.ExcelWriter(bio, engine="xlsxwriter") as writer:
        df.to_excel(writer, index=False, sheet_name="Team Changes")
    st.download_button("⬇️ Download filtered Excel", data=bio.getvalue(),
                       file_name="offseason_board_filtered.xlsx",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

# ---- Sidebar (data source + filters) ----
st.sidebar.header("Data Source")
source = st.sidebar.selectbox(
    "Choose how to load data",
    ["CSV (repo file)", "SQLite (repo file)", "Supabase (cloud)"],
    help="Start with CSV for easiest setup. SQLite is portable. Supabase gives you cloud access + REST."
)

sb_table = None
if source == "Supabase (cloud)":
    # 👇 You can set your actual table/view name here (e.g., fantasyTable)
    sb_table = st.sidebar.text_input("Supabase table/view", "fantasyTable")

if source == "CSV (repo file)":
    csv_path = st.sidebar.text_input("CSV path", "NFL_2025_offseason_board_v2.csv")
    df = load_from_csv(csv_path)
elif source == "SQLite (repo file)":
    db_path = st.sidebar.text_input("SQLite path", "nfl2025_offseason.db")
    df = load_from_sqlite(db_path)
else:
    df = load_from_supabase(sb_table or "team_changes")

# ---- Supabase diagnostics (now uses the same table/view you selected) ----
with st.expander("🔧 Supabase diagnostics"):
    has = "supabase" in st.secrets
    st.write("Has [supabase] in secrets:", has)
    if has:
        url = st.secrets["supabase"].get("url", "<missing>")
        key = st.secrets["supabase"].get("key", "")
        st.write("URL:", url)
        st.write("Key length:", len(key))
        probe_table = sb_table or "team_changes"
        try:
            from supabase import create_client
            client = create_client(url, key)
            probe = client.table(probe_table).select("*").limit(3).execute()
            st.success(f"Probe rows from {probe_table}: {len(probe.data or [])}")
            st.write(probe.data)
        except Exception as e:
            st.error(f"Probe failed for {probe_table}: {e}")
    if st.button("Clear cache"):
        st.cache_data.clear()
        st.success("Cache cleared.")

# ---- Guard ----
if df.empty:
    st.warning("No data found. Make sure your file/connection is correct.")
    st.stop()

# ---- Filters ----
st.sidebar.header("Filters")
teams = sorted(df["Team"].dropna().unique().tolist()) if "Team" in df.columns else []
selected_teams = st.sidebar.multiselect("Teams", teams)

net_choices = []
if "Net vs. 2024 (Pos/Neu/Neg)" in df.columns:
    net_vals = sorted(df["Net vs. 2024 (Pos/Neu/Neg)"].dropna().unique().tolist())
    net_choices = st.sidebar.multiselect("Net vs 2024", net_vals, default=[])

off_pos = st.sidebar.checkbox("Only teams with positive OFF outlook")
def_pos = st.sidebar.checkbox("Only teams with positive DEF outlook")
search = st.sidebar.text_input("Search text", help="Searches across team and notes columns")

columns_to_show = st.sidebar.multiselect(
    "Columns to display",
    PRETTY_COLS,
    default=[c for c in PRETTY_COLS if c in df.columns],
)

# ---- Filtering logic ----
df_f = df.copy()
if selected_teams:
    df_f = df_f[df_f["Team"].isin(selected_teams)]
if net_choices and "Net vs. 2024 (Pos/Neu/Neg)" in df_f.columns:
    df_f = df_f[df_f["Net vs. 2024 (Pos/Neu/Neg)"].isin(net_choices)]
if off_pos and "Fantasy outlook (Team Offense)" in df_f.columns:
    df_f = df_f[df_f["Fantasy outlook (Team Offense)"].str.lower().str.contains("up|positive", na=False)]
if def_pos and "Fantasy outlook (Team Defense)" in df_f.columns:
    df_f = df_f[df_f["Fantasy outlook (Team Defense)"].str.lower().str.contains("up|positive", na=False)]
search_cols = [c for c in PRETTY_COLS if c in df_f.columns]
df_f = text_filter(df_f, search, search_cols)
if columns_to_show:
    df_f = df_f[[c for c in columns_to_show if c in df_f.columns]]

# ---- Main header ----
st.title("🏈 NFL 2025 Offseason Changes — Draft & Strategy Board")
st.caption("Filter by team, compare outlooks, and export your filtered view. Source can be CSV, SQLite, or Supabase.")

# ---- Metrics row ----
col1, col2, col3, col4 = st.columns(4)
with col1:
    st.metric("Teams", len(df_f))
with col2:
    if "Net vs. 2024 (Pos/Neu/Neg)" in df_f.columns:
        st.metric("Positive vs 2024", int((df_f["Net vs. 2024 (Pos/Neu/Neg)"] == "Positive").sum()))
with col3:
    if "Fantasy outlook (Team Offense)" in df_f.columns:
        st.metric("Offense ↑", int(df_f["Fantasy outlook (Team Offense)"].str.lower().str.contains("up|positive", na=False).sum()))
with col4:
    if "Fantasy outlook (Team Defense)" in df_f.columns:
        st.metric("Defense ↑", int(df_f["Fantasy outlook (Team Defense)"].str.lower().str.contains("up|positive", na=False).sum()))

# ---- Table & downloads ----
st.dataframe(df_f, use_container_width=True, hide_index=True)
st.divider()
st.subheader("Export your current view")
build_downloads(df_f)

with st.expander("How do I change data sources?"):
    st.markdown("""
- **CSV**: keep `NFL_2025_offseason_board_v2.csv` beside this app file.
- **SQLite**: keep `nfl2025_offseason.db` beside this app file. The table must be named `team_changes`.
- **Supabase**: set your table/view name in the sidebar (e.g., `team_changes` or `"fantasyTable"`), and ensure an anon SELECT policy is enabled.
""")
