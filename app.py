import sqlite3
import pandas as pd
import streamlit as st

st.set_page_config(page_title="Live Sales Dashboard", layout="wide")

# ---------- 1. Where the data comes from ----------
# Paste your "Publish to web" CSV link here, or put it in .streamlit/secrets.toml as SHEET_CSV = "..."
SHEET_CSV = ""
try:
    SHEET_CSV = st.secrets.get("SHEET_CSV", SHEET_CSV)
except Exception:
    pass


@st.cache_data(ttl=60)  # re-reads the Google Sheet at most once a minute
def load_from_sheet(url: str) -> pd.DataFrame:
    return pd.read_csv(url)


def prepare(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df.columns = [c.strip().replace(" ", "_") for c in df.columns]
    if "Order_Date" in df.columns:
        df["Order_Date"] = pd.to_datetime(df["Order_Date"], errors="coerce")
        df["Year"] = df["Order_Date"].dt.year
    return df


st.title("Live Sales Dashboard")

with st.sidebar:
    st.header("Data source")
    url = st.text_input("Google Sheet CSV link", value=SHEET_CSV)
    up = st.file_uploader("...or upload a file", type=["xlsx", "csv"])
    if st.button("Refresh now"):
        st.cache_data.clear()

if up is not None:
    raw = pd.read_excel(up) if up.name.endswith("xlsx") else pd.read_csv(up)
elif url:
    try:
        raw = load_from_sheet(url)
    except Exception as e:
        st.error(f"Could not read the Google Sheet link: {e}")
        st.stop()
else:
    st.info("Paste your published Google Sheet CSV link in the sidebar, or upload a file.")
    st.stop()

df = prepare(raw)
need = {"Order_Date", "Revenue", "Profit", "Category", "Region"}
missing = need - set(df.columns)
if missing:
    st.error(f"These columns are missing in your data: {sorted(missing)}")
    st.stop()

# ---------- 2. Filters ----------
with st.sidebar:
    st.header("Filters")
    for col in ["Year", "Region", "Category"]:
        opts = sorted(df[col].dropna().unique().tolist())
        pick = st.multiselect(col, opts)
        if pick:
            df = df[df[col].isin(pick)]

if df.empty:
    st.warning("No rows match these filters.")
    st.stop()

# ---------- 3. Put the data in a SQL database ----------
con = sqlite3.connect(":memory:")
df.to_sql("sales", con, index=False, if_exists="replace")


def sql(q: str) -> pd.DataFrame:
    return pd.read_sql(q, con)


# ---------- 4. KPIs (SQL) ----------
k = sql("""SELECT COUNT(*) AS orders, SUM(Revenue) AS revenue, SUM(Profit) AS profit,
                  AVG(Revenue) AS avg_order FROM sales""").iloc[0]
c1, c2, c3, c4 = st.columns(4)
c1.metric("Orders", f"{int(k.orders):,}")
c2.metric("Revenue", f"{k.revenue:,.0f}")
c3.metric("Profit", f"{k.profit:,.0f}", f"{k.profit / k.revenue:.1%} margin", delta_color="off")
c4.metric("Avg order value", f"{k.avg_order:,.0f}")

# ---------- 5. Charts (SQL) ----------
st.subheader("Revenue and profit by month")
monthly = sql("""SELECT strftime('%Y-%m', Order_Date) AS month,
                        SUM(Revenue) AS revenue, SUM(Profit) AS profit
                 FROM sales GROUP BY month ORDER BY month""")
st.line_chart(monthly.set_index("month"))

left, right = st.columns(2)
with left:
    st.subheader("Revenue by category")
    st.bar_chart(sql("""SELECT Category, SUM(Revenue) AS revenue FROM sales
                        GROUP BY Category ORDER BY revenue DESC""").set_index("Category"))
with right:
    st.subheader("Profit margin by region")
    st.bar_chart(sql("""SELECT Region, ROUND(100.0*SUM(Profit)/SUM(Revenue),2) AS margin_pct
                        FROM sales GROUP BY Region ORDER BY margin_pct DESC""").set_index("Region"))

# ---------- 6. Python analysis ----------
st.subheader("Python analysis")
a, b = st.columns(2)
with a:
    loss = df[df["Profit"] < 0]
    st.write(f"**Loss-making orders:** {len(loss):,} ({len(loss) / len(df):.1%} of orders), "
             f"total loss {loss['Profit'].sum():,.0f}")
    if "Discount" in df.columns:
        by_disc = df.groupby("Discount")["Profit"].mean().round(2).reset_index()
        st.write("Average profit by discount level")
        st.bar_chart(by_disc.set_index("Discount"))
with b:
    z = (df["Revenue"] - df["Revenue"].mean()) / df["Revenue"].std()
    odd = df.loc[z.abs() > 3, ["Order_ID", "Order_Date", "Category", "Revenue", "Profit"]] \
        if "Order_ID" in df.columns else df.loc[z.abs() > 3]
    st.write(f"**Unusually large or small orders** (more than 3 standard deviations): {len(odd):,}")
    st.dataframe(odd.head(15), use_container_width=True)

# ---------- 7. Free SQL box ----------
st.subheader("Try your own SQL")
q = st.text_area("The table is called sales", "SELECT Category, COUNT(*) AS orders FROM sales GROUP BY Category")
try:
    st.dataframe(sql(q), use_container_width=True)
except Exception as e:
    st.error(f"SQL error: {e}")
