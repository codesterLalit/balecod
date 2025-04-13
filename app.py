import streamlit as st
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import fitz
import docx
import re
from io import BytesIO
from scipy.stats import chisquare, ks_2samp

st.set_page_config(page_title="Benford's Law Checker", layout="centered")

st.title("📊 Benford's Law Compliance Checker")
st.write("Choose to either **upload a file** or **paste text** below to analyze number patterns with **Benford's Law**.")

input_mode = st.radio("Select Input Method:", ["📁 Upload a File", "📝 Paste Text"])

uploaded_file = None
pasted_text = ""

if input_mode == "📁 Upload a File":
    uploaded_file = st.file_uploader("Upload PDF, Word, Excel or CSV", type=["pdf", "docx", "xlsx", "csv"])
elif input_mode == "📝 Paste Text":
    pasted_text = st.text_area("Paste your text here", height=200)

def extract_numbers_from_text(text):
    return [int(match) for match in re.findall(r'\b\d+\b', text)]

def extract_from_pdf(file):
    text = ""
    with fitz.open(stream=file.read(), filetype="pdf") as doc:
        for page in doc:
            text += page.get_text()
    return extract_numbers_from_text(text)

def extract_from_docx(file):
    doc = docx.Document(file)
    text = "\n".join(p.text for p in doc.paragraphs)
    return extract_numbers_from_text(text)

def extract_from_excel(file):
    xls = pd.ExcelFile(file)
    numbers = []
    for sheet_name in xls.sheet_names:
        df = xls.parse(sheet_name)
        df_numeric = df.select_dtypes(include=[np.number])
        numbers.extend(df_numeric.stack().dropna().astype(int).tolist())
    return numbers

def extract_from_csv(file):
    df = pd.read_csv(file)
    numbers = []
    df_numeric = df.select_dtypes(include=[np.number])
    numbers.extend(df_numeric.stack().dropna().astype(int).tolist())
    return numbers

def benford_distribution():
    return [np.log10(1 + 1/d) for d in range(1, 10)]

def leading_digit_analysis(numbers):
    digits = [int(str(abs(num))[0]) for num in numbers if num != 0]
    digit_counts = pd.Series(digits).value_counts().sort_index()
    total = digit_counts.sum()
    digit_frequencies = digit_counts / total
    return digit_frequencies, digit_counts

def calculate_benford_deviation(observed, expected):
    mad = np.mean([abs(observed.get(d,0) - expected[d-1]) for d in range(1,10)])
    return mad

def calculate_confidence_estimate(mad, p_value, ks_p):
    if mad < 0.015:
        base_confidence = 75
    elif mad < 0.03:
        base_confidence = 50
    else:
        base_confidence = 25
    
    p_value_adjustment = 0
    if p_value < 0.01 and ks_p < 0.01:
        p_value_adjustment = -15
    elif p_value > 0.1 and ks_p > 0.1:
        p_value_adjustment = 15
    
    return min(max(base_confidence + p_value_adjustment, 5), 95)

def get_confidence_interpretation(confidence):
    if confidence >= 70:
        return ("High confidence this is original/natural data following Benford's Law.", "success")
    elif confidence >= 40:
        return ("Results are inconclusive. Some aspects follow Benford's Law while others deviate.", "warning")
    else:
        return ("Data shows significant deviation from Benford's Law, suggesting potential manipulation or naturally non-conforming data.", "error")

def plot_benford_comparison(observed, expected, mad, confidence):
    fig, ax = plt.subplots(figsize=(10,6))
    width = 0.35
    digits = range(1,10)
    
    ax.bar([d - width/2 for d in digits], expected, width, 
           label='Benford', color='gray', alpha=0.7)
    ax.bar([d + width/2 for d in digits], [observed.get(d,0) for d in digits], width,
           label='Your Data', color='teal', alpha=0.7)
    
    for d in digits:
        diff = observed.get(d,0) - expected[d-1]
        if abs(diff) > 0.02:
            ax.annotate(f"{diff:+.3f}", xy=(d, max(observed.get(d,0), expected[d-1])), 
                        ha='center', va='bottom', color='red')
    
    ax.set_xticks(digits)
    ax.set_xlabel("Leading Digit")
    ax.set_ylabel("Frequency")
    ax.set_title(f"Benford's Law Analysis (MAD: {mad:.4f})")
    ax.legend()
    
    if confidence >= 70:
        confidence_text = f"Confidence estimate: {confidence}% likely original data"
        text_color = 'green'
    elif confidence >= 40:
        confidence_text = f"Confidence estimate: {confidence}% (inconclusive)"
        text_color = 'orange'
    else:
        confidence_text = f"Confidence estimate: {confidence}% likely manipulated/non-conforming data"
        text_color = 'red'
    
    plt.figtext(0.5, 0.01, confidence_text, ha="center", fontsize=12, 
                bbox={"facecolor":"white", "alpha":0.5, "pad":5}, color=text_color)
    
    return fig

numbers = []

try:
    if input_mode == "📁 Upload a File" and uploaded_file:
        ext = uploaded_file.name.split('.')[-1].lower()
        if ext == "pdf":
            numbers = extract_from_pdf(uploaded_file)
        elif ext == "docx":
            numbers = extract_from_docx(uploaded_file)
        elif ext == "xlsx":
            numbers = extract_from_excel(uploaded_file)
        elif ext == "csv":
            numbers = extract_from_csv(uploaded_file)

    elif input_mode == "📝 Paste Text" and pasted_text.strip():
        numbers = extract_numbers_from_text(pasted_text)

    if numbers:
        st.success(f"✅ Extracted {len(numbers)} numbers.")
        
        st.subheader("🔢 Data Summary")
        col1, col2 = st.columns(2)
        with col1:
            st.metric("Total Numbers", len(numbers))
        with col2:
            st.metric("Non-Zero Numbers", len([n for n in numbers if n != 0]))

        observed_freqs, observed_counts = leading_digit_analysis(numbers)
        expected_probs = benford_distribution()

        mad = calculate_benford_deviation(observed_freqs, expected_probs)
        
        total_count = sum(observed_counts)
        expected_counts = [p * total_count for p in expected_probs]
        obs_counts_ordered = [observed_counts.get(d, 0) for d in range(1, 10)]
        chi_stat, p_value = chisquare(f_obs=obs_counts_ordered, f_exp=expected_counts)
        
        observed_dist = [observed_freqs.get(d,0) for d in range(1,10)]
        ks_stat, ks_p = ks_2samp(observed_dist, expected_probs)
        
        confidence = calculate_confidence_estimate(mad, p_value, ks_p)
        
        st.subheader("📊 Distribution Comparison")
        fig = plot_benford_comparison(observed_freqs, expected_probs, mad, confidence)
        st.pyplot(fig)

        st.subheader("📈 Statistical Analysis")
        
        col1, col2, col3, col4 = st.columns(4)
        with col1:
            st.metric("Chi-square p-value", f"{p_value:.4f}", 
                     "Normal" if p_value > 0.05 else "Anomalous")
        with col2:
            st.metric("KS p-value", f"{ks_p:.4f}",
                     "Normal" if ks_p > 0.05 else "Anomalous")
        with col3:
            st.metric("MAD Score", f"{mad:.4f}",
                     "Good fit" if mad < 0.015 else "Moderate" if mad < 0.03 else "Poor fit")
        with col4:
            st.metric("Confidence Estimate", f"{confidence}%",
                     "Original data" if confidence >= 70 else "Inconclusive" if confidence >= 40 else "Possible manipulation")
        
        st.subheader("🔍 Interpretation")
        
        if mad < 0.015:
            st.success("""
            **Excellent fit to Benford's Law**  
            - Mean Absolute Deviation (MAD) < 0.015  
            - Data shows strong conformity with expected distribution
            """)
        elif mad < 0.03:
            st.warning("""
            **Moderate fit to Benford's Law**  
            - 0.015 ≤ MAD < 0.03  
            - Minor deviations present but generally follows the pattern
            """)
        else:
            st.error("""
            **Significant deviation from Benford's Law**  
            - MAD ≥ 0.03  
            - Data shows substantial departure from expected distribution
            """)
        
        confidence_text, status_type = get_confidence_interpretation(confidence)
        
        st.subheader("🔒 Confidence Estimation")
        if status_type == "success":
            st.success(f"**{confidence}% confidence this is original/natural data**\n{confidence_text}")
        elif status_type == "warning":
            st.warning(f"**{confidence}% confidence assessment (inconclusive)**\n{confidence_text}")
        else:
            st.error(f"**{confidence}% confidence this is original data**\n{confidence_text}")
            
        with st.expander("📝 Digit-by-Digit Analysis"):
            digit_df = pd.DataFrame({
                'Digit': range(1,10),
                'Observed %': [observed_freqs.get(d,0)*100 for d in range(1,10)],
                'Expected %': [p*100 for p in expected_probs],
                'Difference': [observed_freqs.get(d,0)-expected_probs[d-1] for d in range(1,10)]
            })
            st.dataframe(digit_df.style.format({
                'Observed %': '{:.2f}%',
                'Expected %': '{:.2f}%',
                'Difference': '{:.4f}'
            }).applymap(lambda x: 'color: red' if isinstance(x, float) and abs(x) > 0.03 else '', 
                          subset=['Difference']))

    elif input_mode == "📁 Upload a File" and not uploaded_file:
        st.info("📂 Please upload a file to begin.")
    elif input_mode == "📝 Paste Text" and not pasted_text.strip():
        st.info("✍️ Please paste some text to analyze.")
    elif not numbers:
        st.warning("⚠️ No numeric data found.")
except Exception as e:
    st.error(f"❌ An error occurred while processing the input: {e}")