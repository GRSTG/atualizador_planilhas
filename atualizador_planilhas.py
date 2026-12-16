import streamlit as st
import pandas as pd
import io

# Configuração da página
st.set_page_config(
    page_title="Atualizador de Planilhas - Telegestão",
    page_icon="💡",
    layout="centered"
)

# Estilo visual escuro (similar ao modelo)
st.markdown("""
    <style>
    .stApp {
        background-color: #0e1117;
        color: #ffffff;
    }
    .login-box {
        background-color: #161b22;
        padding: 25px;
        border-radius: 10px;
        border: 1px solid #30363d;
        text-align: center;
        margin-bottom: 20px;
    }
    </style>
""", unsafe_allow_html=True)

# Controle de sessão para o Login
if "logado" not in st.session_state:
    st.session_state.logado = False

def verificar_login(usuario, senha):
    # Defina aqui os usuários e senhas permitidos
    usuarios_validos = {
        "admin": "1234",
        "wallyson.lima": "manaus2026"
    }
    if usuario in usuarios_validos and usuarios_validos[usuario] == senha:
        st.session_state.logado = True
        st.session_state.usuario_atual = usuario
        st.rerun()
    else:
        st.error("Usuário ou senha incorretos.")

# --- TELA DE LOGIN ---
if not st.session_state.logado:
    st.markdown("""
        <div class="login-box">
            <h2>💡 ATUALIZADOR DE PLANILHAS</h2>
            <p style="color: #8b949e;">Acesso Restrito • Sistema de Telegestão</p>
        </div>
    """, unsafe_allow_html=True)

    with st.form("form_login"):
        user = st.text_input("Usuário", placeholder="Digite seu usuário")
        pwd = st.text_input("Senha", type="password", placeholder="Digite sua senha")
        btn_entrar = st.form_submit_button("Entrar", use_container_width=True)
        
        if btn_entrar:
            verificar_login(user, pwd)

# --- TELA PRINCIPAL (APÓS LOGIN) ---
else:
    col1, col2 = st.columns([4, 1])
    with col1:
        st.title("💡 Atualizador Automático")
        st.caption(f"Conectado como: **{st.session_state.usuario_atual}**")
    with col2:
        if st.button("Sair"):
            st.session_state.logado = False
            st.rerun()

    st.divider()

    # Upload do arquivo
    arquivo = st.file_uploader(
        "Envie a planilha bruta (.csv ou .xlsx)", 
        type=["csv", "xlsx"]
    )

    if arquivo is not None:
        try:
            # Lê o arquivo enviado
            if arquivo.name.endswith(".csv"):
                df = pd.read_csv(arquivo, dtype=str)
            else:
                df = pd.read_excel(arquivo, dtype=str)

            # Limpeza e cruzamento dos dados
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

            # Preenche as colunas correspondentes
            df["Horario (Correspondente)"] = df["Numero de Serie Atual_N"].map(mapa_horario).fillna("Não encontrado")
            df["Serie na Coluna E"] = df["Numero de Serie Atual_N"].map(mapa_linha).fillna("")
            df["Referencia (Correspondente)"] = df["Numero de Serie Atual_N"].map(mapa_referencia).fillna("")

            st.success("Planilha processada com sucesso!")
            
            # Mostra uma prévia na tela
            st.dataframe(df.head(15), use_container_width=True)

            # Prepara o arquivo Excel para download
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
            st.error(f"Erro ao processar a planilha. Verifique se as colunas estão corretas. Detalhe: {e}")
