import json
from pathlib import Path
from html import escape

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import requests
import streamlit as st
from streamlit_autorefresh import st_autorefresh

# =========================================================
# PAGE CONFIGURATION
# =========================================================
st.set_page_config(
    page_title="Market Echo | Market Intelligence",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="expanded",
)

BASE_DIR = Path(__file__).resolve().parent
RESULTS_FILE = BASE_DIR / "data" / "sentiment_results.json"

# =========================================================
# DESIGN SYSTEM
# =========================================================
BG = "#080D18"
PANEL = "#101827"
BORDER = "#202C40"
TEXT = "#F1F5F9"
MUTED = "#91A0B7"
BLUE = "#60A5FA"
PURPLE = "#A78BFA"
GREEN = "#34D399"
RED = "#FB7185"
YELLOW = "#FBBF24"

SENTIMENT_COLORS = {
    "positive": GREEN,
    "neutral": YELLOW,
    "negative": RED,
}

st.markdown(
    f"""
    <style>
    @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');
    :root {{ color-scheme: dark; }}
    html, body, [data-testid="stAppViewContainer"] {{
        background: {BG}; color: {TEXT}; font-family: 'Inter', sans-serif;
    }}
    [data-testid="stHeader"] {{ background: rgba(8, 13, 24, 0.85); }}
    [data-testid="stSidebar"] {{ background: #0C1321; border-right: 1px solid {BORDER}; }}
    [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p {{ color: {MUTED}; }}
    .block-container {{ padding-top: 1.7rem; padding-bottom: 3rem; max-width: 1600px; }}
    h1, h2, h3 {{ color: {TEXT} !important; letter-spacing: -0.5px; }}
    .brand {{ font-size: 27px; font-weight: 800; letter-spacing: -1.1px; color: {TEXT}; }}
    .brand-accent {{ color: {BLUE}; }}
    .subtitle {{ color: {MUTED}; font-size: 13px; margin-top: 5px; }}
    .eyebrow {{ color: {BLUE}; font-size: 11px; font-weight: 700; letter-spacing: 2px; text-transform: uppercase; }}
    .section-title {{ font-size: 18px; font-weight: 700; color: {TEXT}; margin-bottom: 4px; }}
    .section-subtitle {{ font-size: 12px; color: {MUTED}; margin-bottom: 14px; }}
    .kpi-card {{
        background: linear-gradient(145deg, #121D2F, #0D1523);
        border: 1px solid {BORDER}; border-radius: 14px;
        padding: 19px 20px; min-height: 126px;
    }}
    .kpi-label {{ color: {MUTED}; font-size: 12px; font-weight: 500; }}
    .kpi-value {{ color: {TEXT}; font-size: 29px; font-weight: 800; letter-spacing: -1px; margin-top: 12px; }}
    .kpi-note {{ font-size: 11px; color: {MUTED}; margin-top: 6px; }}
    .panel, .news-card {{
        background: {PANEL}; border: 1px solid {BORDER}; border-radius: 14px; padding: 19px;
    }}
    .news-card {{ border-radius: 12px; padding: 15px 17px; margin-bottom: 10px; }}
    .news-meta {{ color: {MUTED}; font-size: 11px; margin-bottom: 8px; }}
    .sentiment-pill {{
        display: inline-block; padding: 4px 9px; border-radius: 20px;
        font-size: 10px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.5px;
    }}
    div[data-testid="stMetric"] {{ background: transparent; }}
    [data-testid="stMetricValue"] {{ color: {TEXT}; }}
    [data-testid="stMetricLabel"] {{ color: {MUTED}; }}
    div[data-testid="stPlotlyChart"] {{
        border: 1px solid {BORDER}; border-radius: 12px; overflow: hidden;
        padding: 5px; background: {PANEL};
    }}
    div[data-testid="stDataFrame"] {{ border: 1px solid {BORDER}; border-radius: 10px; }}
    .stButton button, .stLinkButton a {{ border-radius: 8px; }}
    hr {{ border-color: {BORDER}; }}
    </style>
    """,
    unsafe_allow_html=True,
)

# =========================================================
# FIREBASE AUTHENTICATION
# =========================================================
FIREBASE_AUTH_URL = "https://identitytoolkit.googleapis.com/v1/accounts"


def firebase_auth_request(endpoint, payload):
    """Call Firebase Authentication REST API."""
    response = requests.post(
        f"{FIREBASE_AUTH_URL}:{endpoint}",
        params={"key": st.secrets["firebase"]["apiKey"]},
        json=payload,
        timeout=15,
    )
    try:
        result = response.json()
    except ValueError:
        result = {}

    if not response.ok:
        message = result.get("error", {}).get("message", "Authentication failed")
        raise ValueError(message)

    return result


def friendly_auth_error(message, registering=False):
    """Return a user-friendly Firebase authentication error."""
    messages = {
        "EMAIL_EXISTS": "An account already exists for this email.",
        "EMAIL_NOT_FOUND": "No account was found for this email.",
        "INVALID_PASSWORD": "The email or password is incorrect.",
        "INVALID_LOGIN_CREDENTIALS": "The email or password is incorrect.",
        "INVALID_EMAIL": "Enter a valid email address.",
        "WEAK_PASSWORD": "Choose a stronger password with at least 6 characters.",
        "USER_DISABLED": "This account has been disabled.",
        "OPERATION_NOT_ALLOWED": "Email/password authentication is not enabled in Firebase.",
        "TOO_MANY_ATTEMPTS_TRY_LATER": "Too many attempts. Please wait and try again.",
    }
    return messages.get(message, "Registration failed. Please check your details and try again."
                       if registering else "Login failed. Please check your details and try again.")


# Streamlit reruns the script after interactions, so keep auth state in session.
if "firebase_user" not in st.session_state:
    st.session_state.firebase_user = None
if "firebase_id_token" not in st.session_state:
    st.session_state.firebase_id_token = None
if "firebase_refresh_token" not in st.session_state:
    st.session_state.firebase_refresh_token = None


def show_authentication():
    """Show login and registration screens; stop before dashboard content."""
    st.markdown(
        """
        <div style="text-align:center;padding:35px 0 15px;">
            <div class="eyebrow">Market Intelligence Platform</div>
            <div class="brand">MARKET <span class="brand-accent">ECHO</span></div>
            <div class="subtitle">Sign in to access your stock market intelligence dashboard.</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    _, center, _ = st.columns([1, 1.2, 1])
    with center:
        login_tab, register_tab = st.tabs(["Login", "Create account"])

        with login_tab:
            with st.form("firebase_login_form"):
                email = st.text_input("Email address", key="login_email").strip()
                password = st.text_input("Password", type="password", key="login_password")
                submitted = st.form_submit_button(
                    "Login", use_container_width=True, type="primary"
                )

            if submitted:
                if not email or not password:
                    st.error("Enter your email and password.")
                else:
                    try:
                        user = firebase_auth_request(
                            "signInWithPassword",
                            {"email": email, "password": password, "returnSecureToken": True},
                        )
                        st.session_state.firebase_user = {
                            "email": user["email"],
                            "localId": user["localId"],
                        }
                        st.session_state.firebase_id_token = user["idToken"]
                        st.session_state.firebase_refresh_token = user.get("refreshToken")
                        st.rerun()
                    except ValueError as error:
                        st.error(friendly_auth_error(str(error)))
                    except requests.RequestException:
                        st.error("Unable to reach Firebase. Check your internet connection and try again.")
                    except KeyError:
                        st.error("Firebase configuration is incomplete. Check .streamlit/secrets.toml.")

        with register_tab:
            with st.form("firebase_register_form"):
                new_email = st.text_input("Email address", key="register_email").strip()
                new_password = st.text_input(
                    "Password", type="password", key="register_password",
                    help="Use at least 6 characters.",
                )
                confirm_password = st.text_input(
                    "Confirm password", type="password", key="register_confirm_password"
                )
                submitted = st.form_submit_button(
                    "Create account", use_container_width=True, type="primary"
                )

            if submitted:
                if not new_email or not new_password:
                    st.error("Enter an email address and password.")
                elif new_password != confirm_password:
                    st.error("The passwords do not match.")
                elif len(new_password) < 6:
                    st.error("Your password must have at least 6 characters.")
                else:
                    try:
                        user = firebase_auth_request(
                            "signUp",
                            {"email": new_email, "password": new_password, "returnSecureToken": True},
                        )
                        st.session_state.firebase_user = {
                            "email": user["email"],
                            "localId": user["localId"],
                        }
                        st.session_state.firebase_id_token = user["idToken"]
                        st.session_state.firebase_refresh_token = user.get("refreshToken")
                        st.rerun()
                    except ValueError as error:
                        st.error(friendly_auth_error(str(error), registering=True))
                    except requests.RequestException:
                        st.error("Unable to reach Firebase. Check your internet connection and try again.")
                    except KeyError:
                        st.error("Firebase configuration is incomplete. Check .streamlit/secrets.toml.")

    st.stop()


# Require a signed-in user before showing the existing dashboard.
if not (st.session_state.firebase_user and st.session_state.firebase_id_token):
    show_authentication()

# =========================================================
# AUTOMATIC REFRESH
# =========================================================
# Rerun the dashboard every 10 seconds so newly saved Kafka results appear automatically.
st_autorefresh(interval=10_000, key="market_echo_auto_refresh")


# =========================================================
# DATA LOADING
# =========================================================
@st.cache_data(show_spinner=False)
def load_results(file_path, modified_time):
    path = Path(file_path)
    if not path.exists():
        return []
    try:
        with path.open("r", encoding="utf-8") as file:
            data = json.load(file)
        return data if isinstance(data, list) else []
    except (json.JSONDecodeError, OSError):
        return []


try:
    file_mtime = RESULTS_FILE.stat().st_mtime if RESULTS_FILE.exists() else 0
except OSError:
    file_mtime = 0

results = load_results(str(RESULTS_FILE), file_mtime)

# =========================================================
# HEADER
# =========================================================
header_left, header_right = st.columns([4, 1])
with header_left:
    st.markdown(
        """
        <div class="eyebrow">Market Intelligence Platform</div>
        <div class="brand">MARKET <span class="brand-accent">ECHO</span></div>
        <div class="subtitle">Real-time stock news analytics · Kafka streaming · VADER NLP</div>
        """,
        unsafe_allow_html=True,
    )
with header_right:
    st.write("")
    if st.button("↻ Refresh data", use_container_width=True):
        st.cache_data.clear()
        st.rerun()

st.write("")

# =========================================================
# NORMALIZE DATA
# =========================================================
df = pd.json_normalize(results)
expected_columns = [
    "ticker", "company", "title", "publisher", "url", "analyzed_at",
    "sentiment.label", "sentiment.compound", "quote.last_price",
]
for column in expected_columns:
    if column not in df.columns:
        df[column] = None

if not df.empty:
    df["ticker"] = df["ticker"].fillna("UNKNOWN").astype(str)
    df["company"] = df["company"].fillna(df["ticker"]).astype(str)
    df["title"] = df["title"].fillna("Untitled article").astype(str)
    df["publisher"] = df["publisher"].fillna("Unknown publisher").astype(str)
    df["url"] = df["url"].fillna("").astype(str)
    df["sentiment.label"] = df["sentiment.label"].fillna("neutral").astype(str).str.lower()
    valid_labels = ["positive", "neutral", "negative"]
    df.loc[~df["sentiment.label"].isin(valid_labels), "sentiment.label"] = "neutral"
    df["sentiment.compound"] = pd.to_numeric(df["sentiment.compound"], errors="coerce")
    df["quote.last_price"] = pd.to_numeric(df["quote.last_price"], errors="coerce")
    df["analyzed_at"] = pd.to_datetime(df["analyzed_at"], errors="coerce", utc=True)

# =========================================================
# SIDEBAR AND ACCOUNT
# =========================================================
st.sidebar.markdown(
    """
    <div class="brand">MARKET <span class="brand-accent">ECHO</span></div>
    <div class="subtitle">Analytics workspace</div>
    """,
    unsafe_allow_html=True,
)
st.sidebar.divider()
st.sidebar.markdown("### Account")
st.sidebar.caption(st.session_state.firebase_user["email"])
if st.sidebar.button("Logout", use_container_width=True):
    st.session_state.firebase_user = None
    st.session_state.firebase_id_token = None
    st.session_state.firebase_refresh_token = None
    st.rerun()

st.sidebar.divider()
st.sidebar.markdown("### Dashboard")
st.sidebar.caption("Filter the data displayed across all sections.")

if df.empty:
    st.sidebar.info("No saved articles are available yet.")
    selected_tickers = []
    selected_sentiments = ["positive", "neutral", "negative"]
else:
    ticker_options = sorted(df["ticker"].unique().tolist())
    selected_tickers = st.sidebar.multiselect("Companies", options=ticker_options, default=ticker_options)
    selected_sentiments = st.sidebar.multiselect(
        "News sentiment",
        options=["positive", "neutral", "negative"],
        default=["positive", "neutral", "negative"],
    )
    st.sidebar.divider()
    st.sidebar.markdown("### Data source")
    st.sidebar.caption("Yahoo Finance → Kafka → VADER → JSON")
    st.sidebar.caption(f"Saved records: {len(df):,}")
    st.sidebar.caption("Local results file detected" if RESULTS_FILE.exists() else "Waiting for results file")
    st.sidebar.caption("Auto-refresh: every 10 seconds")

# =========================================================
# FILTER DATA
# =========================================================
if df.empty:
    filtered = df.copy()
else:
    filtered = df[
        df["ticker"].isin(selected_tickers)
        & df["sentiment.label"].isin(selected_sentiments)
    ].copy()

# =========================================================
# EMPTY STATE
# =========================================================
if filtered.empty:
    st.markdown("## Market overview")
    st.info(
        "No records match the current filters. Start your producer and consumer, "
        "or select more companies and sentiment categories."
    )
    st.caption(f"Results file: {RESULTS_FILE}")
    st.stop()

# =========================================================
# KPI CALCULATIONS
# =========================================================
total_count = len(filtered)
positive_count = int((filtered["sentiment.label"] == "positive").sum())
neutral_count = int((filtered["sentiment.label"] == "neutral").sum())
negative_count = int((filtered["sentiment.label"] == "negative").sum())
avg_sentiment = filtered["sentiment.compound"].mean()

if pd.isna(avg_sentiment):
    sentiment_text = "N/A"
    sentiment_note = "No numeric scores available"
else:
    sentiment_text = f"{avg_sentiment:+.3f}"
    if avg_sentiment >= 0.05:
        sentiment_note = "Average score is positive"
    elif avg_sentiment <= -0.05:
        sentiment_note = "Average score is negative"
    else:
        sentiment_note = "Average score is neutral"

st.markdown("## Market overview")
st.markdown(
    '<div class="section-subtitle">A consolidated view of your selected stocks and analyzed news.</div>',
    unsafe_allow_html=True,
)

def render_kpi(label, value, note, accent):
    st.markdown(
        f"""
        <div class="kpi-card" style="border-top: 2px solid {accent};">
            <div class="kpi-label">{escape(str(label))}</div>
            <div class="kpi-value">{escape(str(value))}</div>
            <div class="kpi-note">{escape(str(note))}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

k1, k2, k3, k4, k5 = st.columns(5)
with k1:
    render_kpi("Analyzed news", f"{total_count:,}", "Matching saved records", BLUE)
with k2:
    render_kpi("Positive", f"{positive_count:,}", "Positive sentiment", GREEN)
with k3:
    render_kpi("Neutral", f"{neutral_count:,}", "Neutral sentiment", YELLOW)
with k4:
    render_kpi("Negative", f"{negative_count:,}", "Negative sentiment", RED)
with k5:
    render_kpi("Avg. sentiment", sentiment_text, sentiment_note, PURPLE)

st.write("")

# =========================================================
# CHART THEME
# =========================================================
def style_figure(fig, height=330):
    fig.update_layout(
        template="plotly_dark",
        height=height,
        paper_bgcolor=PANEL,
        plot_bgcolor=PANEL,
        font=dict(family="Inter, sans-serif", color=TEXT, size=11),
        margin=dict(l=15, r=15, t=25, b=15),
        legend=dict(
            bgcolor="rgba(0,0,0,0)", orientation="h",
            yanchor="bottom", y=1.02, xanchor="left", x=0,
        ),
        hoverlabel=dict(bgcolor="#172338", font_color=TEXT),
    )
    fig.update_xaxes(gridcolor=BORDER, zerolinecolor=BORDER)
    fig.update_yaxes(gridcolor=BORDER, zerolinecolor=BORDER)
    return fig

# =========================================================
# SENTIMENT CHARTS
# =========================================================
st.markdown("## Sentiment intelligence")
chart_left, chart_right = st.columns([1, 1.5])

with chart_left:
    st.markdown("### Sentiment distribution")
    st.markdown('<div class="section-subtitle">Breakdown of the currently selected news.</div>', unsafe_allow_html=True)
    labels = ["Positive", "Neutral", "Negative"]
    values = [positive_count, neutral_count, negative_count]
    colors = [GREEN, YELLOW, RED]
    fig_donut = go.Figure(data=[go.Pie(
        labels=labels, values=values, hole=0.72,
        marker=dict(colors=colors, line=dict(color=PANEL, width=4)),
        textinfo="percent", textfont=dict(size=12),
        hovertemplate="%{label}: %{value} articles<extra></extra>",
    )])
    fig_donut.add_annotation(
        text=f"<b>{total_count:,}</b><br><span style='font-size:11px'>Articles</span>",
        x=0.5, y=0.5, showarrow=False, font=dict(size=21, color=TEXT),
    )
    fig_donut.update_layout(showlegend=True)
    st.plotly_chart(style_figure(fig_donut, 330), use_container_width=True)

with chart_right:
    st.markdown("### Company sentiment comparison")
    st.markdown('<div class="section-subtitle">Compare positive, neutral and negative news across companies.</div>', unsafe_allow_html=True)
    company_counts = pd.crosstab(filtered["ticker"], filtered["sentiment.label"]).reindex(
        columns=["positive", "neutral", "negative"], fill_value=0
    )
    fig_company = go.Figure()
    for label, color in zip(["positive", "neutral", "negative"], [GREEN, YELLOW, RED]):
        fig_company.add_trace(go.Bar(
            x=company_counts.index, y=company_counts[label],
            name=label.title(), marker_color=color,
            hovertemplate="%{x}<br>" + label.title() + ": %{y}<extra></extra>",
        ))
    fig_company.update_layout(barmode="stack", xaxis_title="Ticker", yaxis_title="Number of articles")
    st.plotly_chart(style_figure(fig_company, 330), use_container_width=True)

# =========================================================
# STOCK PRICE ANALYTICS
# =========================================================
price_data = filtered.dropna(subset=["quote.last_price"]).copy()
if not price_data.empty:
    st.markdown("## Stock market analytics")
    st.markdown(
        '<div class="section-subtitle">Prices recorded with your saved news events. These are observed prices, not predicted values.</div>',
        unsafe_allow_html=True,
    )
    price_left, price_right = st.columns([1.5, 1])

    with price_left:
        st.markdown("### Recorded price movement")
        timed_prices = price_data.dropna(subset=["analyzed_at"]).sort_values("analyzed_at")
        if not timed_prices.empty:
            fig_price = px.line(
                timed_prices, x="analyzed_at", y="quote.last_price",
                color="ticker", markers=True,
                labels={
                    "analyzed_at": "Analysis time (UTC)",
                    "quote.last_price": "Price", "ticker": "Ticker",
                },
                color_discrete_sequence=[BLUE, PURPLE, GREEN, YELLOW, RED],
                custom_data=["company"],
            )
            fig_price.update_traces(
                line=dict(width=2), marker=dict(size=5),
                hovertemplate="%{customdata[0]}<br>Time: %{x}<br>Price: %{y:.2f}<extra></extra>",
            )
            st.plotly_chart(style_figure(fig_price, 350), use_container_width=True)
        else:
            st.info("Price values exist, but valid timestamps are unavailable for the selected records.")

    with price_right:
        st.markdown("### Latest recorded prices")
        latest_prices = price_data.sort_values("analyzed_at", na_position="first").drop_duplicates(
            subset=["ticker"], keep="last"
        )
        fig_latest = px.bar(
            latest_prices.sort_values("quote.last_price"),
            x="quote.last_price", y="ticker", orientation="h",
            color="quote.last_price",
            color_continuous_scale=["#2563EB", "#A78BFA", "#34D399"],
            labels={"quote.last_price": "Latest recorded price", "ticker": "Ticker"},
        )
        fig_latest.update_layout(coloraxis_showscale=False)
        st.plotly_chart(style_figure(fig_latest, 350), use_container_width=True)

# =========================================================
# RECENT NEWS FEED
# =========================================================
st.markdown("## News intelligence")
st.markdown(
    '<div class="section-subtitle">Review analyzed headlines, their source, and their VADER sentiment.</div>',
    unsafe_allow_html=True,
)
news = filtered.sort_values("analyzed_at", ascending=False, na_position="last").copy()
news_search = st.text_input(
    "Search news",
    placeholder="Search headlines, companies, tickers or publishers...",
)
if news_search.strip():
    query = news_search.strip()
    searchable = (
        news["title"].astype(str) + " " + news["company"].astype(str) + " "
        + news["ticker"].astype(str) + " " + news["publisher"].astype(str)
    )
    news = news[searchable.str.contains(query, case=False, na=False)]

st.caption(f"{len(news):,} articles match your current filters and search.")
if news.empty:
    st.info("No articles match your search.")
else:
    for _, row in news.head(10).iterrows():
        label = str(row["sentiment.label"]).lower()
        accent = SENTIMENT_COLORS.get(label, MUTED)
        score = row["sentiment.compound"]
        score_text = f"{score:+.4f}" if pd.notna(score) else "N/A"
        timestamp = row["analyzed_at"]
        time_text = timestamp.strftime("%d %b %Y, %H:%M UTC") if pd.notna(timestamp) else "Time unavailable"
        company = escape(str(row["company"]))
        ticker = escape(str(row["ticker"]))
        publisher = escape(str(row["publisher"]))
        title = escape(str(row["title"]))

        st.markdown(
            f"""
            <div class="news-card">
                <div class="news-meta">{company} · {ticker} · {publisher} · {time_text}</div>
                <div style="font-size:14px;font-weight:600;color:{TEXT};line-height:1.6;margin-bottom:10px;">{title}</div>
                <span class="sentiment-pill" style="color:{accent};background:{accent}18;border:1px solid {accent}55;">{escape(label)}</span>
                <span style="color:{MUTED};font-size:11px;margin-left:10px;">VADER compound score: {score_text}</span>
            </div>
            """,
            unsafe_allow_html=True,
        )
        url = str(row["url"]).strip()
        if url.startswith(("https://", "http://")):
            st.link_button("Read original article ↗", url, key=f"article_{row.name}")
        st.write("")

# =========================================================
# FULL DATA TABLE
# =========================================================
with st.expander("View all filtered records"):
    table = news.copy()
    table["Sentiment Score"] = table["sentiment.compound"]
    table["Stock Price"] = table["quote.last_price"]
    table["Analyzed At (UTC)"] = table["analyzed_at"].astype(str)
    table = table[
        [
            "ticker", "company", "title", "publisher", "sentiment.label",
            "Sentiment Score", "Stock Price", "Analyzed At (UTC)", "url",
        ]
    ].rename(columns={
        "ticker": "Ticker", "company": "Company", "title": "Headline",
        "publisher": "Publisher", "sentiment.label": "Sentiment", "url": "Article URL",
    })
    st.dataframe(
        table, use_container_width=True, hide_index=True,
        column_config={
            "Article URL": st.column_config.LinkColumn("Original article"),
            "Sentiment Score": st.column_config.NumberColumn(format="%.4f"),
            "Stock Price": st.column_config.NumberColumn(format="%.2f"),
        },
    )

# =========================================================
# FOOTER
# =========================================================
st.divider()
footer_left, footer_right = st.columns(2)
with footer_left:
    st.caption("MARKET ECHO · Kafka streaming · VADER sentiment analysis")
with footer_right:
    st.caption(f"Showing {len(filtered):,} filtered records from {len(results):,} saved records.")
