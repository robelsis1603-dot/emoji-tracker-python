import streamlit as st
import sqlite3, json, csv, io
from datetime import date, datetime
from decimal import Decimal

st.set_page_config(page_title="EMOJI Tracker", page_icon="🍽️", layout="wide")
DB = "emoji_tracker.db"

def db_connect():
    c = sqlite3.connect(DB, check_same_thread=False)
    c.row_factory = sqlite3.Row
    c.executescript("""
    CREATE TABLE IF NOT EXISTS transactions(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      kind TEXT NOT NULL, cents INTEGER NOT NULL,
      tx_date TEXT NOT NULL, description TEXT DEFAULT '',
      created_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS menu(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      name TEXT UNIQUE NOT NULL, price_cents INTEGER NOT NULL);
    """)
    c.commit()
    return c

db = db_connect()

def cents(v):
    n = int((Decimal(str(v))*100).quantize(Decimal("1")))
    if n <= 0: raise ValueError("Amount must be greater than zero.")
    return n

def fmt(n): return f"ETB {n/100:,.2f}"

def calculate():
    credit = debt = 0
    out = []
    rows = db.execute("SELECT * FROM transactions ORDER BY tx_date,created_at,id").fetchall()
    for r in rows:
        n = r["cents"]
        if r["kind"] == "Deposit":
            credit += n
        elif r["kind"] == "Purchase":
            used = min(credit, n)
            credit -= used
            debt += n-used
        else:
            if n > debt:
                raise ValueError(f"Debt payment #{r['id']} is greater than the debt available on {r['tx_date']}.")
            debt -= n
        out.append((r, credit, debt))
    return out, credit, debt

def add_tx(kind, amount, day, desc):
    db.execute("INSERT INTO transactions(kind,cents,tx_date,description,created_at) VALUES(?,?,?,?,?)",
      (kind,cents(amount),day.isoformat(),desc,datetime.now().isoformat(timespec="seconds")))
    db.commit()
    try: calculate()
    except Exception:
        db.execute("DELETE FROM transactions WHERE id=last_insert_rowid()")
        db.commit()
        raise

st.title("🍽️ EMOJI Tracker")
st.caption("Restaurant accounting · Ethiopian birr (ETB)")
page = st.sidebar.radio("Pages", ["Dashboard","Add transaction","History","Menu","Reports & backup"])

try:
    history, credit, debt = calculate()
except Exception as e:
    st.error(f"Your transaction ledger needs attention: {e}")
    st.stop()

if page == "Dashboard":
    st.header("Dashboard")
    a,b,c = st.columns(3)
    a.metric("Prepaid credit", fmt(credit))
    b.metric("Outstanding debt", fmt(debt))
    purchases = db.execute("SELECT COALESCE(SUM(cents),0) FROM transactions WHERE kind='Purchase'").fetchone()[0]
    c.metric("Total purchases", fmt(purchases))
    st.subheader("Recent transactions")
    recent = db.execute("SELECT * FROM transactions ORDER BY tx_date DESC,id DESC LIMIT 10").fetchall()
    if recent:
        st.dataframe([{"Date":r["tx_date"],"Type":r["kind"],"Amount":fmt(r["cents"]),"Description":r["description"]} for r in recent], hide_index=True, use_container_width=True)
    else: st.info("No transactions yet. Add your first one.")

elif page == "Add transaction":
    st.header("Add transaction")
    with st.form("add", clear_on_submit=True):
        kind = st.selectbox("Type", ["Purchase","Deposit","Debt payment"])
        amount = st.number_input("Amount (ETB)", min_value=0.01, step=1.0, format="%.2f")
        day = st.date_input("Date", date.today())
        desc = st.text_input("Description (optional)")
        go = st.form_submit_button("Save transaction", type="primary")
    if go:
        try:
            add_tx(kind, amount, day, desc.strip())
            st.success("Saved successfully.")
            st.rerun()
        except Exception as e: st.error(str(e))
    st.markdown("**Accounting rules**\n- Purchases use prepaid credit first; the remainder becomes debt.\n- Deposits increase prepaid credit only.\n- Debt payments reduce debt only.")

elif page == "History":
    st.header("Transaction history")
    rows = db.execute("SELECT * FROM transactions ORDER BY tx_date DESC,id DESC").fetchall()
    if rows:
        st.dataframe([{"ID":r["id"],"Date":r["tx_date"],"Type":r["kind"],"Amount":fmt(r["cents"]),"Description":r["description"]} for r in rows], hide_index=True, use_container_width=True)
        selected = st.selectbox("Select transaction ID", [r["id"] for r in rows])
        r = db.execute("SELECT * FROM transactions WHERE id=?", (selected,)).fetchone()
        with st.expander("Edit selected transaction"):
            with st.form("edit"):
                kind2 = st.selectbox("Type", ["Purchase","Deposit","Debt payment"], index=["Purchase","Deposit","Debt payment"].index(r["kind"]))
                amount2 = st.number_input("Amount (ETB)", min_value=0.01, value=r["cents"]/100, step=1.0, format="%.2f")
                day2 = st.date_input("Date", date.fromisoformat(r["tx_date"]))
                desc2 = st.text_input("Description", r["description"])
                save = st.form_submit_button("Save changes")
            if save:
                old = tuple(r)
                try:
                    db.execute("UPDATE transactions SET kind=?,cents=?,tx_date=?,description=? WHERE id=?", (kind2,cents(amount2),day2.isoformat(),desc2,selected))
                    db.commit()
                    calculate()
                    st.success("Updated.")
                    st.rerun()
                except Exception as e:
                    db.execute("UPDATE transactions SET kind=?,cents=?,tx_date=?,description=?,created_at=? WHERE id=?", (old[1],old[2],old[3],old[4],old[5],selected))
                    db.commit()
                    st.error(f"Edit rejected: {e}")
        if st.button("Delete selected transaction"):
            db.execute("DELETE FROM transactions WHERE id=?", (selected,))
            db.commit()
            st.rerun()
    else: st.info("No transactions yet.")

elif page == "Menu":
    st.header("Menu")
    with st.form("menu"):
        name = st.text_input("Menu item")
        price = st.number_input("Price (ETB)", min_value=0.01, step=1.0, format="%.2f")
        add = st.form_submit_button("Add item")
    if add:
        try:
            db.execute("INSERT INTO menu(name,price_cents) VALUES(?,?)", (name.strip(),cents(price)))
            db.commit()
            st.success("Item added.")
            st.rerun()
        except sqlite3.IntegrityError: st.error("That item already exists.")
    items = db.execute("SELECT * FROM menu ORDER BY name").fetchall()
    if items:
        st.dataframe([{"Item":x["name"],"Price":fmt(x["price_cents"])} for x in items], hide_index=True, use_container_width=True)
        choice = st.selectbox("Choose item to delete", [x["id"] for x in items])
        if st.button("Delete menu item"):
            db.execute("DELETE FROM menu WHERE id=?", (choice,))
            db.commit()
            st.rerun()

elif page == "Reports & backup":
    st.header("Reports & backup")
    rows = db.execute("SELECT * FROM transactions ORDER BY tx_date,id").fetchall()
    sums = {k:sum(r["cents"] for r in rows if r["kind"]==k) for k in ["Purchase","Deposit","Debt payment"]}
    a,b,c = st.columns(3)
    a.metric("Purchases",fmt(sums["Purchase"]))
    b.metric("Deposits",fmt(sums["Deposit"]))
    c.metric("Debt payments",fmt(sums["Debt payment"]))
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["ID","Type","Amount ETB","Date","Description"])
    for r in rows: w.writerow([r["id"],r["kind"],f'{r["cents"]/100:.2f}',r["tx_date"],r["description"]])
    st.download_button("Download CSV",buf.getvalue(),"emoji_transactions.csv","text/csv")
    backup = {"format":"emoji-tracker-python-v1",
      "transactions":[dict(r) for r in rows],
      "menu":[dict(r) for r in db.execute("SELECT * FROM menu ORDER BY id").fetchall()]}
    st.download_button("Download JSON backup",json.dumps(backup,ensure_ascii=False,indent=2),
      "emoji_tracker_backup.json","application/json")
    st.info("To make a PDF, use your browser's Print option and choose Save as PDF.")
    st.caption("The SQLite file emoji_tracker.db is stored on the machine running this Python app.")
