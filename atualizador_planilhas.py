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
PASTA_SALVOS = "planilhas_salvas"

USUARIOS_CADASTRADOS = {
    "admin": "admin123",
    "wallyson.lima": "manaus2026",
    "operador": "grs2026"
}
# ==============================================================================

st.set_page_config(
    page_title="Atualização e Georreferenciamento - Telegestão",
    page_icon="💡",
    layout="wide"
)

os.makedirs(PASTA_SALVOS, exist_ok=True)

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
        font-size: 19px;
        font-weight: 700;
        color: #ffffff;
        line-height: 1.4;
        margin-bottom: 8px;
    }
    .login-subtitle {
        font-size: 13px;
        color: #94a3b8;
    }
    .header-interno {
        font-size: 19px;
        font-weight: 700;
        color: #ffffff;
        margin-bottom: 2px;
    }
    .sub-interno {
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
    .stButton > button, div[data-testid="stFormSubmitButton"] > button, div[data-testid="stDownloadButton"] > button {
        background-color: #2563eb !important;
        color: #ffffff !important;
        border: none !important;
        font-weight: 600 !important;
        border-radius: 8px !important;
    }
    .stButton > button:hover, div[data-testid="stFormSubmitButton"] > button:hover, div[data-testid="stDownloadButton"] > button:hover {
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

def padronizar_e_processar(df_bruto):
    df = df_bruto.copy()

    for col in df.columns:
        df[col] = df[col].astype(str).str.strip()
        df[col] = df[col].replace({"nan": "", "None": "", "NaN": "", "<NA>": ""})

    colunas_12 = [
        "Usuario", "Operacao", "Data", "horario", "Numero de Serie Atual",
        "Numero de Serie Anterior", "Referencia", "Referencia do Local",
        "Concentrador", "Ativo", "Modelo da Lampada", "Divisao"
    ]

    # Se a planilha tiver apenas as 12 colunas padrão (A até L)
    if len(df.columns) < 14:
        df = df.iloc[:, :12]
        df.columns = colunas_12
        return df

    # Se a planilha tiver 14 ou mais colunas, faz também o cruzamento completo (A até Q)
    colunas_17 = colunas_12 + [
        "Referencia Antiga", "Numero de Serie Atual_N",
        "Horario (Correspondente)", "Serie na Coluna E", "Referencia (Correspondente)"
    ]

    while len(df.columns) < 17:
        df[f"Coluna_Extra_{len(df.columns)}"] = ""
    df = df.iloc[:, :17]
    df.columns = colunas_17

    mapa_horario = {}
    mapa_referencia = {}
    mapa_linha = {}

    for idx in range(len(df)):
        serie = df.loc[idx, "Numero de Serie Atual"]
        if serie != "":
            mapa_horario[serie] = df.loc[idx, "horario"]
            mapa_referencia[serie] = df.loc[idx, "Referencia"]
            mapa_linha[serie] = f"Linha {idx + 2}"

    for idx in range(len(df)):
        s_busca = df.loc[idx, "Numero de Serie Atual_N"]
        if s_busca != "":
            if s_busca in mapa_horario:
                df.loc[idx, "Horario (Correspondente)"] = mapa_horario[s_busca]
                df.loc[idx, "Serie na Coluna E"] = mapa_linha[s_busca]
                df.loc[idx, "Referencia (Correspondente)"] = mapa_referencia[s_busca]
            else:
                df.loc[idx, "Horario (Correspondente)"] = "Não encontrado"
                df.loc[idx, "Serie na Coluna E"] = ""
                df.loc[idx, "Referencia (Correspondente)"] = ""
        else:
            df.loc[idx, "Horario (Correspondente)"] = ""
            df.loc[idx, "Serie na Coluna E"] = ""
            df.loc[idx, "Referencia (Correspondente)"] = ""

    return df

# ==============================================================================
# 🔒 TELA DE LOGIN
# ==============================================================================
if not st.session_state.logado:
    _, col_login, _ = st.columns([1, 1.5, 1])
    with col_login:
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
# 📊 TELA PRINCIPAL DO SISTEMA
# ==============================================================================
else:
    col1, col2 = st.columns([8, 1])
    with col1:
        st.markdown(f'<div class="header-interno">💡 {TITULO_SISTEMA}</div>', unsafe_allow_html=True)
        st.markdown(f'<div class="sub-interno">Usuário conectado: <b>{st.session_state.usuario_atual}</b></div>', unsafe_allow_html=True)
    with col2:
        if st.button("Sair", use_container_width=True):
            st.session_state.logado = False
            st.rerun()

    st.divider()

    # --- ÁREA DE ANEXAR NOVA PLANILHA ---
    with st.expander("➕ Anexar Nova Planilha na Ferramenta", expanded=True):
        arquivo = st.file_uploader(
            "Envie a planilha bruta (.csv ou .xlsx) — ela será padronizada e salva automaticamente:",
            type=["csv", "xlsx"]
        )

        if arquivo is not None:
            try:
                if arquivo.name.endswith(".csv"):
                    df_lido = pd.read_csv(arquivo, dtype=str)
                else:
                    df_lido = pd.read_excel(arquivo, dtype=str)

                if len(df_lido.columns) < 12:
                    st.error(f"A planilha precisa ter pelo menos 12 colunas (até a coluna L). Ela tem apenas {len(df_lido.columns)}.")
                else:
                    df_tratado = padronizar_e_processar(df_lido)
                    nome_limpo = os.path.splitext(arquivo.name)[0]
                    caminho_salvo = os.path.join(PASTA_SALVOS, f"{nome_limpo}.csv")
                    df_tratado.to_csv(caminho_salvo, index=False, encoding="utf-8-sig")
                    st.success(f"✅ Planilha **'{nome_limpo}'** padronizada e salva na ferramenta!")

            except Exception as e:
                st.error(f"Erro ao processar o arquivo: {e}")

    # --- ÁREA DE CONSULTA E PESQUISA ---
    arquivos_disponiveis = sorted(
        [f for f in os.listdir(PASTA_SALVOS) if f.endswith(".csv")],
        key=lambda x: os.path.getmtime(os.path.join(PASTA_SALVOS, x)),
        reverse=True
    )

    if not arquivos_disponiveis:
        st.info("📂 Nenhuma planilha anexada ainda. Use a caixa acima para enviar a primeira.")
    else:
        col_sel, col_busca, col_del = st.columns([3, 5, 1])

        with col_sel:
            arquivo_selecionado = st.selectbox(
                "📁 Planilha selecionada:",
                arquivos_disponiveis,
                format_func=lambda x: x.replace(".csv", "")
            )

        with col_busca:
            termo_pesquisa = st.text_input(
                "🔍 Pesquisar Número de Série ou Plaqueta (Referência):",
                placeholder="Ex: 2105491121367 ou 168436 (aperte Enter para filtrar)"
            )

        with col_del:
            st.write("")
            st.write("")
            if st.button("🗑️ Excluir", use_container_width=True, help="Remove esta planilha salva"):
                os.remove(os.path.join(PASTA_SALVOS, arquivo_selecionado))
                st.rerun()

        caminho_atual = os.path.join(PASTA_SALVOS, arquivo_selecionado)
        df_exibir = pd.read_csv(caminho_atual, dtype=str).fillna("")

        if termo_pesquisa.strip() != "":
            termo = termo_pesquisa.strip().lower()
            mascara = df_exibir.apply(
                lambda linha: linha.astype(str).str.lower().str.contains(termo, regex=False).any(),
                axis=1
            )
            df_filtrado = df_exibir[mascara]
            st.caption(f"🔎 Exibindo **{len(df_filtrado)}** de **{len(df_exibir)}** registros encontrados para **'{termo_pesquisa}'**.")
        else:
            df_filtrado = df_exibir
