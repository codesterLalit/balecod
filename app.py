import re

import matplotlib.pyplot as plt
import pandas as pd
import streamlit as st

from audit import benford
from audit.parsing import (
    LedgerError, amounts_from_text, guess_columns, load_csv, load_xlsx, parse_amount,
    prepare_ledger, sheet_names, text_from_docx, text_from_pdf,
)
from audit.scoring import review, to_csv, vendor_benford
from sample_data import make_sample

st.set_page_config(page_title="Ledger review", page_icon="🔎", layout="wide")

DECIMALS = {"1,234.56 (point)": ".", "1.234,56 (comma)": ","}
NOT_MAPPED = "(none)"


def plot_benford_comparison(result):
    fig, ax = plt.subplots(figsize=(8, 3.5))
    width = 0.38
    ax.bar([d - width / 2 for d in benford.DIGITS], result.expected, width, label="Expected (Benford)", color="#9aa0a6")
    ax.bar([d + width / 2 for d in benford.DIGITS], result.observed, width, label="Your data", color="#00796b")
    ax.set_xticks(list(benford.DIGITS))
    ax.set_xlabel("First digit")
    ax.set_ylabel("Share of amounts")
    ax.yaxis.set_major_formatter(lambda y, _: f"{y:.0%}")
    ax.spines[["top", "right"]].set_visible(False)
    ax.legend(frameon=False)
    fig.tight_layout()
    return fig


def show_benford(result):
    if result.verdict == benford.INSUFFICIENT:
        st.info(
            f"Not enough data: {result.n:,} non-zero amounts, and at least {benford.MIN_SAMPLE} are needed. "
            "With fewer, even normal data often looks unusual."
        )
        return
    if result.narrow:
        st.warning(
            "Most of these amounts cover less than two powers of ten (for example 100 to 9,999), "
            "so Benford's law may not apply and a difference here may mean nothing."
        )
    if result.verdict == benford.DEVIATES:
        digits = ", ".join(map(str, result.over_digits))
        st.warning(
            "First digits differ from the Benford pattern."
            + (f" More common than expected: {digits}." if digits else "")
            + " There are many ordinary causes, such as fixed prices or spending limits."
        )
    else:
        st.success("No notable difference from the Benford pattern. This does not prove the data is correct.")
    fig = plot_benford_comparison(result)
    st.pyplot(fig)
    plt.close(fig)
    with st.expander("Statistics"):
        st.write(
            f"Amounts tested: {result.n:,}. Mean absolute deviation (MAD): {result.mad:.4f} "
            f"({result.band.lower()}). Chi-square p-value: {result.p_value:.4f}."
        )
        st.caption(
            f"A difference is reported only when MAD is above {benford.NONCONFORMITY} "
            f"and the p-value is below {benford.MAX_P_VALUE}."
        )
        st.dataframe(
            pd.DataFrame({
                "First digit": list(benford.DIGITS),
                "Count": result.counts,
                "Observed": [f"{x:.1%}" for x in result.observed],
                "Expected": [f"{x:.1%}" for x in result.expected],
            }),
            hide_index=True,
        )


def choose_ledger():
    """Return (table, is_sample) or None."""
    source = st.radio("Ledger", ["Upload a file", "Try sample data"], horizontal=True)
    if source == "Try sample data":
        st.caption("1,206 invented transactions with known problems planted in them.")
        return load_csv(make_sample.PATH.read_bytes()), True
    upload = st.file_uploader("CSV or Excel (.xlsx), with column names in the first row", type=["csv", "xlsx"])
    st.caption(
        "Files are kept in memory, not saved, and not sent to other services. "
        "Processing happens on the computer running this app."
    )
    if upload is None:
        return None
    data = upload.getvalue()
    if upload.name.lower().endswith(".csv"):
        return load_csv(data), False
    sheets = sheet_names(data)
    sheet = st.selectbox("Sheet", sheets) if len(sheets) > 1 else sheets[0]
    return load_xlsx(data, sheet), False


def choose_columns(table):
    guesses = guess_columns(table.columns)
    names = list(table.columns)
    mapping = {}
    labels = {"amount": "Amount", "vendor": "Vendor or payee", "date": "Date", "invoice": "Invoice number"}
    for box, (field, label) in zip(st.columns(4), labels.items()):
        options = names if field == "amount" else [NOT_MAPPED, *names]
        index = options.index(guesses[field]) if guesses[field] else 0
        choice = box.selectbox(label, options, index=index, key=f"map_{field}_{'|'.join(names)}")
        mapping[field] = None if choice == NOT_MAPPED else choice
    if guesses["amount"] is None:
        st.warning("No column looked like an amount, so please check that choice.")
    return mapping


def choose_settings(is_sample):
    with st.expander("Settings", expanded=True):
        a, b, c = st.columns(3)
        decimal = DECIMALS[a.selectbox("Number format", list(DECIMALS))]
        day_first = a.selectbox("Dates like 03/04/2025 are", ["Month first", "Day first"]) == "Day first"
        raw_limits = b.text_input(
            "Approval limits", value=str(make_sample.APPROVAL_LIMIT) if is_sample else "",
            placeholder="5000; 10000", help="Separate several limits with a semicolon.",
            key=f"limits_{is_sample}",
        )
        margin = b.number_input("Flag amounts within this % below a limit", 1, 50, 5)
        days = c.number_input("Repeat payments within (days)", 0, 60, 7)
        multiple = c.number_input("Round amounts: multiples of", 10, 1_000_000, 1000)
    limits = []
    for part in filter(None, map(str.strip, raw_limits.split(";"))):
        try:
            limits.append(parse_amount(part, decimal))
        except ValueError:
            st.error(f"Approval limit not understood: {part}")
    return decimal, day_first, dict(limits=limits, margin_percent=margin, days=days, multiple=multiple)


def show_data_problems(ledger):
    if len(ledger.skipped):
        st.warning(f"{len(ledger.skipped):,} rows were left out because their amount could not be read.")
        with st.expander("Rows left out"):
            st.dataframe(ledger.skipped.rename(columns=str.capitalize), hide_index=True)
    if ledger.bad_dates:
        shown = ", ".join(map(str, ledger.bad_dates[:20])) + (" and more" if len(ledger.bad_dates) > 20 else "")
        st.warning(
            f"{len(ledger.bad_dates):,} dates could not be read, so those rows were not checked for repeat "
            f"payments. Check the date order setting. Rows: {shown}"
        )


def show_ranked(ranked):
    st.subheader("Transactions worth reviewing")
    if ranked.empty:
        st.info("None of the checks that ran flagged a transaction.")
        return
    a, b = st.columns([1, 2])
    priorities = a.multiselect("Priority", ["High", "Medium", "Low"], default=["High", "Medium", "Low"])
    search = b.text_input("Filter by vendor or reason")
    view = ranked[ranked["Priority"].isin(priorities)]
    if search:
        text = view["Vendor"] + " " + view["Reasons"]
        view = view[text.str.contains(re.escape(search), case=False)]
    st.dataframe(
        view.drop(columns="Score").assign(Amount=view["Amount"].astype(float)),
        hide_index=True, use_container_width=True,
        column_order=["Priority", "Row", "Amount", "Reasons", "Vendor", "Date", "Invoice"],
        column_config={"Amount": st.column_config.NumberColumn(format="%.2f"),
                       "Reasons": st.column_config.TextColumn(width="large")},
    )
    st.download_button(f"Download these {len(view):,} rows (CSV)", to_csv(view), "review_list.csv", "text/csv")
    st.caption(
        "Row is the row number in your file. Priority adds up the checks a row triggered; "
        "it is not a probability. A flag is a reason to look, not evidence of wrongdoing."
    )


def ledger_page():
    st.title("Ledger review")
    st.write("Find the transactions in a ledger that most deserve a second look, and see why.")
    chosen = choose_ledger()
    if chosen is None:
        return
    table, is_sample = chosen
    mapping = choose_columns(table)
    decimal, day_first, options = choose_settings(is_sample)
    ledger = prepare_ledger(table, mapping, decimal, day_first)
    show_data_problems(ledger)
    if ledger.rows.empty:
        st.error("No amounts could be read. Check the amount column and number format.")
        return
    result = review(ledger, **options)

    counts = result.ranked["Priority"].value_counts()
    boxes = st.columns(4)
    boxes[0].metric("Transactions checked", f"{len(ledger.rows):,}")
    for box, level in zip(boxes[1:], ("High", "Medium", "Low")):
        box.metric(f"{level} priority", f"{counts.get(level, 0):,}")

    show_ranked(result.ranked)

    st.subheader("Checks")
    st.dataframe(
        pd.DataFrame({
            "Check": [c.title for c in result.checks],
            "Result": [f"Not run: {c.not_run}" if c.not_run else f"{len(c.flags):,} rows" for c in result.checks],
        }),
        hide_index=True, use_container_width=True,
    )

    st.subheader("First digits across the ledger")
    show_benford(result.benford)
    vendors = vendor_benford(ledger)
    if vendors:
        with st.expander(f"Vendors with at least {benford.MIN_SAMPLE} transactions"):
            st.dataframe(
                pd.DataFrame([
                    {"Vendor": name, "Amounts": r.n, "MAD": round(r.mad, 4),
                     "Result": "Range too narrow to judge" if r.narrow
                     else "Differs from Benford" if r.verdict == benford.DEVIATES else "No notable difference"}
                    for name, r in vendors.items()
                ]),
                hide_index=True,
            )


def quick_page():
    st.title("Quick check")
    st.write("Compare the first digits of the numbers in a document or pasted text with Benford's law.")
    decimal = DECIMALS[st.selectbox("Number format", list(DECIMALS))]
    source = st.radio("Input", ["Paste text", "Upload a PDF or Word file"], horizontal=True)
    if source == "Paste text":
        text = st.text_area("Text or numbers (put each number on its own line)", height=200)
    else:
        upload = st.file_uploader("PDF (with selectable text) or .docx", type=["pdf", "docx"])
        text = ""
        if upload:
            read = text_from_pdf if upload.name.lower().endswith(".pdf") else text_from_docx
            try:
                text = read(upload.getvalue())
            except Exception:
                st.error("This file could not be read. It may be damaged or password-protected.")
                return
            if not text.strip():
                st.warning("No text found. Scanned documents are not supported.")
                return
    if not text.strip():
        return
    amounts = amounts_from_text(text, decimal)
    st.write(f"Found {len(amounts):,} numbers. Dates and codes like INV-0012 are ignored.")
    st.caption("Page numbers, years and phone numbers may still be counted.")
    show_benford(benford.analyse(amounts))


page = st.sidebar.radio("Tool", ["Ledger review", "Quick check"])
try:
    if page == "Ledger review":
        ledger_page()
    else:
        quick_page()
except LedgerError as exc:
    st.error(str(exc))
