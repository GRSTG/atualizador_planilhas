import streamlit as st
import pandas as pd
import io
import os

# ==============================================================================
# ⚙️ CONFIGURAÇÕES PERSONALIZADAS
# ==============================================================================
TITULO_SISTEMA = "ATUALIZAÇÃO DE CADASTRO E GEORREFERENCIAMENTO DOS PONTOS DE TELEGESTÃO"
SUBTITULO_SISTEMA = "Acesso Restrito • Desenvolvido por GRS Soluções"
ARQUIVO_LOGO = "logo.png"  # Nome exato da imagem que você subiu no GitHub

# Cadastre aqui quantos usuários e senhas quiser ("usuario": "senha")
USUARIOS_CADASTRADOS = {
    "admin": "admin123",
    "wallyson.lima": "manaus2026",
    "operador": "grs2026"
}
# ==============================================================================

st.set_page_config(
    page_title="Atualização e Georreferenciamento - Telegestão",
    page_icon="💡",
    layout="centered"
)

# Estilo visual escuro com contraste corrigido nos textos e botões
st.markdown("""
    <style>
    .stApp {
        background-color: #0b111e;
        color: #ffffff;
    }
    .login-card {
        background-color: #131c31;
        padding: 30px 25px;
        border-radius: 12px;
        border: 1px solid #1e293b;
        text-align: center;
        margin-bottom: 20px;
        box-shadow: 0 4px 12px rgba(0, 0, 0, 0.3);
    }
    .login-title {
        font-size: 20px;
        font-weight: 700;
        color: #ffffff;
        line-height: 1.4;
        margin-bottom: 8px;
    }
    .login-subtitle {
        font-size: 13px;
        color: #94a3b8;
    }
    /* Corrige a cor dos rótulos "Usuário" e "Senha" para branco */
    label[data-testid="stWidgetLabel"] p {
        color: #f8fafc !important;
        font-weight: 600 !important;
    }
    /* Estilo dos campos de texto */
    .stTextInput > div > div > input {
        background-color: #1e2530 !important;
        color: #ffffff !important;
        border: 1px solid #334155 !important;
        border-radius: 8px !important;
    }
    /* Corrige o botão "Entrar" para ficar azul vibrante com texto branco */
    div[data-testid="stFormSubmitButton"] > button {
        background-color: #2563eb !important;
        color: #ffffff !important;
        border: none !important;
        font-weight: 600 !important;
        padding: 10px !important;
        border-radius: 8px !important;
    }
    div[data-testid="stFormSubmitButton"] > button:hover {
        background-color: #1d4ed8 !important;
    }
    </style>
""", unsafe_allow_html=True)

if "logado" not in st.session_state:
    st.session_state.logado = False

def verificar_login(usuario, senha):
    usuario_limpo = usuario.strip()
    if usuario_limpo in USUARIOS_CADASTRADOS and USUARIOS_CADASTRADOS[usuario_limpo] == senha:
        st.session_state.logado = True
        st.session_state.usuario_atual = usuario_limpo
        st.rerun()
    else:
        st.error("❌ Usuário ou senha incorretos.")

# ==============================================================================
# 🔒 TELA DE LOGIN
# ==============================================================================
if not st.session_state.logado:
    if os.path.exists(ARQUIVO_LOGO):
        col_esq, col_centro, col_dir = st.columns([1.3, 1, 1.3])
        with col_centro:
            st.image(ARQUIVO_LOGO, use_container_width=True)

    st.markdown(f"""
        <div class="login-card">
            <div class="login-title">💡 {TITULO_SISTEMA}</div>
            <div class="login-subtitle">{SUBTITULO_SISTEMA}</div>
        </div>
    """, unsafe_allow_html=True)

    with st.form("form_login"):
        user = st.text_input("Usuário", placeholder="Digite seu usuário")
        pwd = st.text_input("Senha", type="password", placeholder="Digite sua senha")
        btn_entrar = st.form_submit_button("Entrar", use_container_width=True)
        
        if btn_entrar:
            verificar_login(user, pwd)

# ==============================================================================
# 📊 TELA PRINCIPAL DO SISTEMA (APÓS LOGIN)
# ==============================================================================
else:
    col1, col2 = st.columns([4, 1])
    with col1:
        st.subheader(f"💡 {TITULO_SISTEMA}")
        st.caption(f"Usuário conectado: **{st.session_state.usuario_atual}**")
    with col2:
        if st.button("Sair", use_container_width=True):
            st.session_state.logado = False
            st.rerun()

    st.divider()

    arquivo = st.file_uploader(
        "Selecione a planilha bruta (.csv ou .xlsx)", 
        type=["csv", "xlsx"]
    )

    if arquivo is not None:
        try:
            if arquivo.name.endswith(".csv"):
                df = pd.read_csv(arquivo, dtype=str)
            else:
                df = pd.read_excel(arquivo, dtype=str)

            df.columns = df.columns.str.strip()
            df["Numero de Serie Atual"] = df["Numero de Serie Atual"].str.strip()
            df["Numero de Serie Atual_N"] = df["Numero de Serie Atual_N"].str.strip()
            df["horario"] = df["horario"].str.strip()

            base_busca = df.dropna(subset=["Numero de Serie Atual"])
            mapa_horario = base_busca.set_index("Numero de Serie Atual")["horario"].to_dict()
            mapa_referencia = base_busca.set_index("Numero de Serie Atual")["Referencia"].to_dict()
            mapa_linha = {
                serie: f"Linha {idx + 2}"
                for idx, serie in df["Numero de Serie Atual"].dropna().items()
            }

            df["Horario (Correspondente)"] = df["Numero de Serie Atual_N"].map(mapa_horario).fillna("Não encontrado")
            df["Serie na Coluna E"] = df["Numero de Serie Atual_N"].map(mapa_linha).fillna("")
            df["Referencia (Correspondente)"] = df["Numero de Serie Atual_N"].map(mapa_referencia).fillna("")

            st.success("✅ Planilha atualizada com sucesso!")
            st.dataframe(df.head(15), use_container_width=True)

            buffer = io.BytesIO()
            with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
                df.to_excel(writer, index=False, sheet_name="Atualizado")

            st.download_button(
                label="📥 Baixar Planilha Atualizada (.xlsx)",
                data=buffer.getvalue(),
                file_name=f"atualizado_{arquivo.name.split('.')[0]}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                use_container_width=True
            )

        except Exception as e:
            st.error(f"Erro ao processar o arquivo. Verifique o formato das colunas. Detalhe: {e}")
