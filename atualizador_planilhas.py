import streamlit as st
import pandas as pd
import io
import os

# ==============================================================================
# ⚙️ CONFIGURAÇÕES PERSONALIZADAS
# ==============================================================================
TITULO_SISTEMA = "ATUALIZAÇÃO DE CADASTRO E GEORREFERENCIAMENTO DOS PONTOS DE TELEGESTÃO"
SUBTITULO_SISTEMA = "Acesso Restrito • Desenvolvido por GRS Soluções"
ARQUIVO_LOGO = "logo.png"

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
    label[data-testid="stWidgetLabel"] p {
        color: #f8fafc !important;
        font-weight: 600 !important;
    }
    .stTextInput > div > div > input {
        background-color: #1e2530 !important;
        color: #ffffff !important;
        border: 1px solid #334155 !important;
        border-radius: 8px !important;
    }
    /* Estilo dos botões (Entrar e Sair) */
    .stButton > button, div[data-testid="stFormSubmitButton"] > button {
        background-color: #2563eb !important;
        color: #ffffff !important;
        border: none !important;
        font-weight: 600 !important;
        border-radius: 8px !important;
    }
    .stButton > button:hover, div[data-testid="stFormSubmitButton"] > button:hover {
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

            # Verifica se a planilha tem pelo menos 14 colunas (até a coluna N)
            if len(df.columns) < 14:
                st.error(f"A planilha precisa ter pelo menos 14 colunas (até a coluna N). Ela tem apenas {len(df.columns)}.")
            else:
                # Pega os dados pela posição exata das colunas do Excel:
                # Coluna D (índice 3) = Horário
                # Coluna E (índice 4) = Número de Série Atual (Base)
                # Coluna G (índice 6) = Referência
                # Coluna N (índice 13) = Número de Série a Buscar
                col_horario = df.iloc[:, 3].astype(str).str.strip()
                col_serie_base = df.iloc[:, 4].astype(str).str.strip()
                col_referencia = df.iloc[:, 6].astype(str).str.strip()
                col_serie_busca = df.iloc[:, 13].astype(str).str.strip()

                # Monta o dicionário de busca ignorando vazios ('nan' ou '')
                mapa_horario = {}
                mapa_referencia = {}
                mapa_linha = {}

                for idx in range(len(df)):
                    serie = col_serie_base.iloc[idx]
                    if serie and serie.lower() != "nan":
                        mapa_horario[serie] = col_horario.iloc[idx]
                        mapa_referencia[serie] = col_referencia.iloc[idx]
                        mapa_linha[serie] = f"Linha {idx + 2}"

                # Preenche os resultados nas colunas O, P e Q (índices 14, 15, 16) ou cria se não existirem
                res_horario = []
                res_linha = []
                res_ref = []

                for idx in range(len(df)):
                    s_busca = col_serie_busca.iloc[idx]
                    if s_busca and s_busca.lower() != "nan":
                        if s_busca in mapa_horario:
                            res_horario.append(mapa_horario[s_busca])
                            res_linha.append(mapa_linha[s_busca])
                            res_ref.append(mapa_referencia[s_busca])
                        else:
                            res_horario.append("Não encontrado")
                            res_linha.append("")
                            res_ref.append("")
                    else:
                        res_horario.append("")
                        res_linha.append("")
                        res_ref.append("")

                df["Horario (Correspondente)"] = res_horario
                df["Serie na Coluna E"] = res_linha
                df["Referencia (Correspondente)"] = res_ref

                st.success("✅ Planilha processada e atualizada com sucesso!")
                st.dataframe(df.head(15), use_container_width=True)

                # Gera arquivo Excel para download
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
            st.error(f"Erro inesperado ao processar o arquivo: {e}")
