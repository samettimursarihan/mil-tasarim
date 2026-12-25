"""Mil ve dişli çifti arayüzünün girişi: streamlit run app.py

Yalnızca sayfa düzenini kurar; sayfalar ui klasöründedir.
"""

import streamlit as st

from ui.ortak import GEAR_PAGE, SHAFT_PAGE

# Streamlit'in yükleme kutusundaki İngilizce yazıları Türkçeleştirir; yedi sekmeyi panele, üstteki dört sayıyı sütunlarına
# sığdırır.
CSS = """<style>
[data-testid="stFileUploaderDropzone"] button p {font-size: 0;}
[data-testid="stFileUploaderDropzone"] button p::after {content: "Dosya seç"; font-size: .875rem;}
[data-testid="stFileUploaderDropzoneInstructions"] span {font-size: 0;}
[data-testid="stFileUploaderDropzoneInstructions"] span::after {content: "ya da buraya sürükleyin"; font-size: .875rem;}
[data-testid="stSidebar"] [role="tablist"] {gap: .4rem;}
[data-testid="stSidebar"] [role="tab"] p {font-size: .7rem;}
[data-testid="stSidebar"] [data-testid="stTabs"] {container: sekmeler / inline-size;}
@container sekmeler (min-width: 32.5rem) {[data-testid="stTabsScrollRight"] {display: none;}}
[data-testid="stMetricValue"] {font-size: 1.4rem;}
</style>"""

# Sekme başlığı sayfanın adıdır; page_title verilirse iki sayfada da o görünür.
st.set_page_config(layout="wide", initial_sidebar_state=620)
st.html(CSS)
st.navigation([st.Page(SHAFT_PAGE, title="Mil", default=True), st.Page(GEAR_PAGE, title="Dişli çifti", url_path="disli")],
              position="top").run()
