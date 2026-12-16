import streamlit as st
import pandas as pd
import io, os

TITULO = "ATUALIZAÇÃO DE CADASTRO E GEORREFERENCIAMENTO DOS PONTOS DE TELEGESTÃO"
SUBTITULO = "Acesso Restrito • Desenvolvido por GRS Soluções"
PASTA = "planilhas_salvas"
USUARIOS = {"admin": "admin123", "wallyson.lima": "manaus2026", "operador": "grs2026"}

st.set_page_config(page_title="Telegestão - Manaus Luz", page_icon="💡", layout="wide")
os.makedirs(PASTA, exist_ok=True)

st.markdown("""<style>
.stApp { background-color: #0b111e; color: #ffffff; }
.login-card { background-color: #131c31; padding: 25px; border-radius: 12px; border: 1px solid #1e293b; text-align: center; margin-bottom: 20px; }
.login-title { font-size: 19px; font-weight: 700; color: #ffffff; margin-bottom: 6px; }
.login-sub { font-size: 13px; color: #94a3b8; }
.header-int { font-size: 18px; font-weight: 700; color: #ffffff; }
label[data-testid="stWidgetLabel"] p { color: #f8fafc !important; font-weight: 600 !important; }
.stTextInput > div > div > input { background-color: #1e2530 !important; color: #ffffff !important; border: 1px solid #334155 !important; }
.stButton > button, div[data-testid="stFormSubmitButton"] > button, div[data-testid="stDownloadButton"] > button {
    background-color: #2563eb !important; color: #ffffff !important; border: none !important; font-weight: 600 !important;
}
</style>""", unsafe_allow_html=True)

if "logado" not in st.session_state: st.session_state.logado = False
if "up_key" not in st.session_state: st.session_state.up_key = 0

def tratar_planilha(df):
    df = df.copy()
    for c in df.columns:
        df[c] = df[c].astype(str).str.strip().replace({"nan": "", "None": "", "NaN": "", "<NA>": ""})

    # Garante as 12 colunas exatas da sua planilha padrão (A até L)
    colunas_oficiais = [
        "Usuario",
        "Operacao",
        "Data",
        "horario",
        "Numero de Serie Atual",
        "Referencia",
        "Referencia do Local",
        "Concentrador",
        "Ativo",
        "Modelo da Lampada",
        "Referencia Antiga",
        "Numero de Serie Pareado"
    ]
    df = df.iloc[:, :12]
    df.columns = colunas_oficiais
    return df

if not st.session_state.logado:
    _, col_l, _ = st.columns([1, 1.5, 1])
    with col_l:
        if os.path.exists("logo.png"):
            _, c_img, _ = st.columns([1.2, 1, 1.2])
            c_img.image("logo.png", use_container_width=True)
        st.markdown(f'<div class="login-card"><div class="login-title">💡 {TITULO}</div><div class="login-sub">{SUBTITULO}</div></div>', unsafe_allow_html=True)
        with st.form("login"):
            u = st.text_input("Usuário")
            p = st.text_input("Senha", type="password")
            if st.form_submit_button("Entrar", use_container_width=True):
                if USUARIOS.get(u.strip()) == p:
                    st.session_state.logado, st.session_state.user = True, u.strip()
                    st.rerun()
                else: st.error("❌ Usuário ou senha incorretos.")
else:
    c1, c2 = st.columns([8, 1])
    c1.markdown(f'<div class="header-int">💡 {TITULO}</div><span style="color:#94a3b8;font-size:13px;">Conectado: <b>{st.session_state.user}</b></span>', unsafe_allow_html=True)
    if c2.button("Sair", use_container_width=True):
        st.session_state.logado = False
        st.rerun()
    st.divider()

    with st.expander("➕ Anexar Nova Planilha na Ferramenta", expanded=True):
        arq = st.file_uploader("Envie a planilha (.csv ou .xlsx):", type=["csv", "xlsx"], key=f"up_{st.session_state.up_key}")
        if arq:
            df_raw = pd.read_csv(arq, dtype=str) if arq.name.endswith(".csv") else pd.read_excel(arq, dtype=str)
            if len(df_raw.columns) < 12:
                st.error(f"A planilha precisa ter pelo menos 12 colunas. Ela tem {len(df_raw.columns)}.")
            else:
                df_ok = tratar_planilha(df_raw)
                nome = os.path.splitext(arq.name)[0]
                df_ok.to_csv(os.path.join(PASTA, f"{nome}.csv"), index=False, encoding="utf-8-sig")
                st.success(f"✅ Planilha '{nome}' padronizada e salva!")

    salvos = sorted([f for f in os.listdir(PASTA) if f.endswith(".csv")], key=lambda x: os.path.getmtime(os.path.join(PASTA, x)), reverse=True)
    if not salvos:
        st.info("📂 Nenhuma planilha anexada ainda. Envie um arquivo acima.")
    else:
        cs, cb, cd = st.columns([3, 5, 1])
        sel = cs.selectbox("📁 Planilha selecionada:", salvos, format_func=lambda x: x.replace(".csv", ""))
        busca = cb.text_input("🔍 Pesquisar Série ou Plaqueta:", placeholder="Digite o número e aperte Enter...")
        cd.write("")
        cd.write("")
        if cd.button("🗑️ Excluir", use_container_width=True):
            os.remove(os.path.join(PASTA, sel))
            st.session_state.up_key += 1
            st.rerun()

        df_show = pd.read_csv(os.path.join(PASTA, sel), dtype=str).fillna("")
        if busca.strip():
            t = busca.strip().lower()
            df_show = df_show[df_show.apply(lambda r: r.astype(str).str.lower().str.contains(t, regex=False).any(), axis=1)]

        st.caption(f"📋 Exibindo **{len(df_show)}** registros:")
        st.dataframe(df_show, use_container_width=True, height=520, hide_index=True)

        buf = io.BytesIO()
        with pd.ExcelWriter(buf, engine="openpyxl") as w:
            df_show.to_excel(w, index=False, sheet_name="Atualizado")
        st.download_button("📥 Baixar Planilha em Excel (.xlsx)", buf.getvalue(), f"atualizado_{sel.replace('.csv','')}.xlsx", use_container_width=True)
# FIM
