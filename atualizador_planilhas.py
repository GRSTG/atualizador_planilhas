import streamlit as st
import pandas as pd
import io, os
from datetime import datetime
from zoneinfo import ZoneInfo
import streamlit.components.v1 as components

TITULO = "Telegestão | Manaus Luz"
SUBTITULO = "Cadastro operacional • Manaus Luz • Desenvolvido por GRS Soluções"
PASTA = "planilhas_salvas"

USUARIOS = dict(st.secrets["usuarios"]) if "usuarios" in st.secrets else {}
ADMINS = ["admin", "gerente"]  # Logins exatos que podem excluir

ARQUIVO_LOGS = os.path.join(PASTA, "_logs_acesso.csv")
ARQUIVO_LOGS_ACOES = os.path.join(PASTA, "_logs_acoes.csv")


def registrar_acesso(usuario, ip_publico="", ip_local=""):
    try:
        headers = st.context.headers
        xff = headers.get("X-Forwarded-For", "")
        ips_header = [i.strip() for i in xff.split(",") if i.strip()]
        ip_servidor = next(
            (i for i in ips_header if not i.startswith(("10.", "172.", "192.168."))),
            ips_header[0] if ips_header else "Não identificado",
        )
    except Exception:
        ip_servidor = "Não identificado"

    ip_pub_final = ip_publico.strip() if ip_publico.strip() else ip_servidor
    ip_loc_final = ip_local.strip() if ip_local.strip() else "Bloqueado pelo navegador"

    agora = datetime.now(ZoneInfo("America/Manaus")).strftime("%d/%m/%Y %H:%M:%S")
    novo_log = pd.DataFrame(
        [
            {
                "Data/Hora": agora,
                "Usuário": usuario,
                "IP Público": ip_pub_final,
                "IP Rede Local": ip_loc_final,
            }
        ]
    )

    if os.path.exists(ARQUIVO_LOGS):
        df_logs = pd.read_csv(ARQUIVO_LOGS, dtype=str)
        df_logs = pd.concat([novo_log, df_logs], ignore_index=True)
    else:
        df_logs = novo_log

    df_logs.to_csv(ARQUIVO_LOGS, index=False, encoding="utf-8-sig")


def registrar_acao_planilha(usuario, acao, planilha):
    agora = datetime.now(ZoneInfo("America/Manaus")).strftime("%d/%m/%Y %H:%M:%S")
    novo_log = pd.DataFrame(
        [
            {
                "Data/Hora": agora,
                "Usuário": usuario,
                "Ação": acao,
                "Planilha": planilha,
            }
        ]
    )
    if os.path.exists(ARQUIVO_LOGS_ACOES):
        df_logs = pd.read_csv(ARQUIVO_LOGS_ACOES, dtype=str)
        df_logs = pd.concat([novo_log, df_logs], ignore_index=True)
    else:
        df_logs = novo_log
    df_logs.to_csv(ARQUIVO_LOGS_ACOES, index=False, encoding="utf-8-sig")


def descrever_alteracoes(df_antes, df_depois):
    antes = df_antes.fillna("").astype(str).reset_index(drop=True)
    depois = df_depois.fillna("").astype(str).reset_index(drop=True)
    detalhes = []

    if len(depois) > len(antes):
        novas = depois.iloc[len(antes) :]
        for _, row in novas.iterrows():
            vals = [f"{c}: {v}" for c, v in row.items() if str(v).strip() != ""]
            resumo = ", ".join(vals[:4]) if vals else "linha em branco"
            detalhes.append(f"Criou linha ({resumo})")
    elif len(depois) < len(antes):
        detalhes.append(f"Excluiu {len(antes) - len(depois)} linha(s)")

    min_len = min(len(antes), len(depois))
    for i in range(min_len):
        for col in antes.columns:
            if col in depois.columns:
                v_ant = str(antes.at[i, col]).strip()
                v_nov = str(depois.at[i, col]).strip()
                if v_ant != v_nov:
                    if v_nov == "":
                        detalhes.append(f"Apagou célula [{col}] (era '{v_ant}')")
                    elif v_ant == "":
                        detalhes.append(f"Preencheu [{col}]: '{v_nov}'")
                    else:
                        detalhes.append(f"Alterou [{col}]: '{v_ant}' ➔ '{v_nov}'")

    if not detalhes:
        return "Salvou sem alterações de conteúdo"
    return " | ".join(detalhes[:5]) + (" ..." if len(detalhes) > 5 else "")


st.set_page_config(page_title="Telegestão - Manaus Luz", page_icon="💡", layout="wide")
os.makedirs(PASTA, exist_ok=True)

st.markdown(
    """<style>
.stApp { background-color: #0b111e; color: #ffffff; }
.block-container { padding-left: 1rem !important; padding-right: 1rem !important; max-width: 100% !important; }
    
.login-card { background-color: #131c31; padding: 25px; border-radius: 12px; border: 1px solid #1e293b; text-align: center; margin-bottom: 20px; }
.login-title { font-size: 19px; font-weight: 700; color: #ffffff; margin-bottom: 6px; }
.login-sub { font-size: 13px; color: #94a3b8; }
.header-int { font-size: 18px; font-weight: 700; color: #ffffff; }
label[data-testid="stWidgetLabel"] p { color: #f8fafc !important; font-weight: 700 !important; }

/* Inputs de texto e texto de exemplo (placeholder) */
.stTextInput > div > div > input { 
    background-color: #1e2530 !important; 
    color: #ffffff !important; 
    border: 1px solid #334155 !important; 
    font-weight: 700 !important;
}
.stTextInput > div > div > input::placeholder {
    color: #cbd5e1 !important;
    font-weight: 600 !important;
    opacity: 1 !important;
}

/* Todos os botões */
.stButton > button, div[data-testid="stFormSubmitButton"] > button, div[data-testid="stDownloadButton"] > button, [data-testid="stFileUploaderDropzone"] button {
    background-color: #2563eb !important; 
    color: #ffffff !important; 
    border: none !important; 
    font-weight: 700 !important;
}

/* Quadro do Expander (➕ Anexar Nova Planilha) */
[data-testid="stExpander"] {
    background-color: #131c31 !important;
    border: 1px solid #334155 !important;
    border-radius: 8px !important;
}
[data-testid="stExpander"] summary, [data-testid="stExpander"] summary p {
    background-color: #1e293b !important;
    color: #ffffff !important;
    font-weight: 700 !important;
    border-radius: 8px !important;
}

/* Quadro de Upload (200MB per file...) */
[data-testid="stFileUploaderDropzone"] {
    background-color: #1e2530 !important;
    border: 1px dashed #475569 !important;
    color: #ffffff !important;
}
[data-testid="stFileUploaderDropzone"] span, [data-testid="stFileUploaderDropzone"] small {
    color: #ffffff !important;
    font-weight: 700 !important;
}

/* Quadro de Seleção (Planilha selecionada) e texto interno */
[data-testid="stSelectbox"] > div > div {
    background-color: #1e2530 !important;
    border: 1px solid #334155 !important;
}
[data-testid="stSelectbox"] div, [data-testid="stSelectbox"] span {
    color: #ffffff !important;
    font-weight: 700 !important;
}
[data-testid="stSelectbox"] svg {
    fill: #ffffff !important;
}
/* Corrige o texto interno e a lista suspensa da Planilha selecionada */
div[data-baseweb="select"] * {
    color: #ffffff !important;
    font-weight: 700 !important;
}
div[data-baseweb="select"] > div {
    background-color: #1e2530 !important;
    border: 1px solid #334155 !important;
}
ul[data-baseweb="menu"] {
    background-color: #1e2530 !important;
}
ul[data-baseweb="menu"] li {
    color: #ffffff !important;
    font-weight: 600 !important;
}
ul[data-baseweb="menu"] li:hover {
    background-color: #2563eb !important;
}
</style>""",
    unsafe_allow_html=True,
)

if "logado" not in st.session_state:
    st.session_state.logado = False
if "up_key" not in st.session_state:
    st.session_state.up_key = 0


def ler_arquivo_flexivel(arq):
    if arq.name.lower().endswith(".csv"):
        conteudo = arq.getvalue()
        for enc in ["utf-8-sig", "utf-8", "latin1", "cp1252"]:
            try:
                texto = conteudo.decode(enc)
                return pd.read_csv(
                    io.StringIO(texto), sep=None, engine="python", dtype=str, index_col=False
                )
            except Exception:
                continue
        return pd.read_csv(arq, dtype=str, index_col=False)
    return pd.read_excel(arq, dtype=str)


def tratar_planilha(df):
    df = df.copy()
    df.columns = [str(c).strip() for c in df.columns]
    for c in df.columns:
        df[c] = (
            df[c]
            .astype(str)
            .str.strip()
            .replace({"nan": "", "None": "", "NaN": "", "<NA>": ""})
        )

    # Remove colunas totalmente vazias sem nome (ex: Unnamed: 15)
    df = df.loc[:, ~(df.columns.str.startswith("Unnamed") & (df == "").all())]

    # Corrige o deslocamento causado pela vírgula entre Data e Horário no CSV
    if (
        "Número de Série Atual" in df.columns
        and df["Número de Série Atual"]
        .astype(str)
        .str.contains(r"\d{2}:\d{2}:\d{2}", na=False)
        .any()
    ):
        colunas_originais = list(df.columns)
        idx_data = colunas_originais.index("Data")
        novos_nomes = (
            colunas_originais[: idx_data + 1] + ["Horário"] + colunas_originais[idx_data + 1 : -1]
        )
        df.columns = novos_nomes

    mapa_colunas = {
        "Referência": "Plaqueta Atual",
        "Referência do Local": "Local da Instalação",
        "Número de Série Anterior": "Número de Série Antigo",
    }
    df = df.rename(columns=mapa_colunas)

    colunas_oficiais = [
        "Usuário",
        "Operação",
        "Data",
        "Horário",
        "Número de Série Atual",
        "Plaqueta Atual",
        "Local da Instalação",
        "Concentrador",
        "Ativo",
        "Modelo da Lâmpada",
        "Observação",
        "Plaqueta Antiga",
        "Número de Série Antigo",
    ]

    if len(df.columns) >= 12:
        if "Número de Série Antigo" in df.columns and (df["Número de Série Antigo"] == "").all():
            df = df.drop(columns=["Número de Série Antigo"])

    if len(df.columns) >= 13:
        novas_colunas = colunas_oficiais + list(df.columns[13:])
        df.columns = novas_colunas
    else:
        for col in colunas_oficiais:
            if col not in df.columns:
                df[col] = ""
        extras = [c for c in df.columns if c not in colunas_oficiais]
        df = df[colunas_oficiais + extras]

    # Remove duplicados apenas quando o campo não estiver vazio
