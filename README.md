# 📊 Benford's Law Compliance Checker

This is a simple Streamlit app I made to check if a dataset follows **Benford’s Law** — the idea that in naturally occurring numbers, the first digit is more likely to be small (like 1 or 2) than large (like 8 or 9). It’s often used for detecting anomalies or even fraud in things like accounting data or election numbers.

---

## 🔧 What it does

You can either upload a file (PDF, DOCX, CSV, Excel) or paste raw numbers into the app. It’ll extract the numbers, analyze the frequency of the first digits, and compare that to what Benford’s Law expects.

It shows:
- A bar chart comparing actual vs expected first-digit frequencies
- A few statistical test results (Chi-square, KS test)
- A MAD score (mean absolute deviation)
- A confidence level to give you a general sense of how compliant the data is

---

## 📂 What you can upload or paste

- `.pdf` (text-based, not scanned images)
- `.docx`
- `.csv`
- `.xlsx`
- Or just paste in a bunch of numbers/text manually

---

## 🚀 How to run it locally

```bash
poetry install
streamlit run app.py
```

---

## 💡 Why I made this

I was curious about Benford’s Law and wanted a quick way to test different kinds of data — especially text-heavy stuff like PDFs or Word docs — without doing all the parsing manually. So I built this little app.

---

## ⚠️ Limitations / Things to Keep in Mind

This tool isn’t meant to be a definitive test for fraud or anything like that. A few things to be aware of:

- Benford’s Law doesn’t apply to every dataset. It works best when the data spans multiple orders of magnitude and isn’t artificially limited (like prices ending in .99 or percentages).
- Small datasets can give weird results — so take the output with a grain of salt.
- If the numbers have already been processed, rounded, or manipulated, that can mess with the distribution too.
- This is more of a quick check / curiosity tool than something you’d use in a formal investigation.

> Use it as a starting point, not a final conclusion.

---

## 🛠 Tech used

- **Streamlit** for the UI  
- **pandas**, **numpy** for number crunching  
- **matplotlib** for plots  
- **PyMuPDF**, **python-docx** for reading files  
- **scipy.stats** for the statistical tests  

---

## 📬 Feedback / contributions

Totally open to suggestions or improvements. If you find a bug or want to add something, feel free to open an issue or send a PR.