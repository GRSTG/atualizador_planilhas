import streamlit as st
import pandas as pd
import io, os
from datetime import datetime
from zoneinfo import ZoneInfo
import streamlit.components.v1 as components
from gdrive_storage import ler_excel_drive, salvar_excel_drive, sincronizar_drive_para_local


TITULO = "Telegestão | Manaus Luz"
SUBTITULO = "Cadastro operacional • Manaus Luz • Desenvolvido por GRS Soluções"
PASTA = "planilhas_salvas"
if "drive_sincronizado" not in st.session_state:
    sincronizar_drive_para_local(PASTA)
    st.session_state["drive_sincronizado"] = True
COLUNAS_BASESG = [
    "Referência",
    "Lat",
    "Long",
    "Numero de Série",
    "Endereco Mac",
    "Tipo de Equipamento",
    "Rota de Cadastro",
    "Usuário",
    "Data de Instalação",
]
def eh_planilha_basesg(nome_arquivo: str) -> bool:
    limpo = (
        os.path.basename(nome_arquivo)
        .lower()
        .replace(" ", "")
        .replace("_", "")
        .replace("-", "")
    )
    return limpo.startswith("basesg")

SINONIMOS_BASESG = {
    "Referência": ["Referência", "Referencia", "Plaqueta Atual"],
    "Lat": ["Lat", "Latitude"],
    "Long": ["Long", "Longitude"],
    "Numero de Série": ["Numero de Série", "Numero de serie", "Número de Série", "Número de Série Atual"],
    "Endereco Mac": ["Endereco Mac", "Endereço Mac", "Endereço MAC", "MAC"],
    "Tipo de Equipamento": ["Tipo de Equipamento", "Tipo de equipamento"],
    "Rota de Cadastro": ["Rota de Cadastro", "Rota de cadastro"],
    "Usuário": ["Usuário", "Usuario"],
    "Data de Instalação": ["Data de Instalação", "Data de instalação", "Data de Instalacao"],
}

def ajustar_colunas_basesg(df: pd.DataFrame) -> pd.DataFrame:
    df_out = df.copy()
    mapa_lower = {str(c).strip().lower(): c for c in df_out.columns}
    resultado = {}
    for alvo in COLUNAS_BASESG:
        candidatos = SINONIMOS_BASESG.get(alvo, [alvo])
        serie_escolhida = None
        for cand in candidatos:
            col_real = mapa_lower.get(cand.lower())
            if col_real is not None:
                serie = df_out[col_real].fillna("").astype(str)
                if serie_escolhida is None or serie.str.strip().ne("").any():
                    serie_escolhida = serie
                    if serie.str.strip().ne("").any():
                        break
        if serie_escolhida is not None:
            resultado[alvo] = serie_escolhida
    return pd.DataFrame(resultado)

def organizar_colunas_planilha(df: pd.DataFrame, nome_arquivo: str) -> pd.DataFrame:
    df_out = df.copy()
    df_out.columns = [str(c).strip() for c in df_out.columns]
    if eh_planilha_basesg(nome_arquivo) or "Referência" in df_out.columns or "Referencia" in df_out.columns:
        return ajustar_colunas_basesg(df_out)
    colunas_com_dados = [
        c for c in df_out.columns
        if df_out[c].fillna("").astype(str).str.strip().ne("").any()
    ]
    return df_out[colunas_com_dados] if colunas_com_dados else df_out


def nome_base_planilha(nome_arquivo: str) -> str:
    base = os.path.splitext(os.path.basename(nome_arquivo))[0].strip()
    return base.removeprefix("atualizado_")
    
USUARIOS = dict(st.secrets["usuarios"]) if "usuarios" in st.secrets else {}
ADMINS = ["admin", "gerente"]

ARQUIVO_LOGS = os.path.join(PASTA, "_logs_acesso.csv")
ARQUIVO_LOGS_ACOES = os.path.join(PASTA, "_logs_acoes.csv")


def registrar_acesso(usuario, ip_publico="", ip_local=""):
    try:
        headers = st.context.headers
        xff = headers.get("X-Forwarded-For", "")
        ips_header = [i.strip() for i in xff.split(",") if i.strip()]
        ip_servidor = next((i for i in ips_header if not i.startswith(("10.", "172.", "192.168."))), ips_header[0] if ips_header else "Não identificado")
    except Exception:
        ip_servidor = "Não identificado"

    ip_pub_final = ip_publico.strip() if ip_publico.strip() else ip_servidor
    ip_loc_final = ip_local.strip() if ip_local.strip() else "Bloqueado pelo navegador"

    agora = datetime.now(ZoneInfo("America/Manaus")).strftime("%d/%m/%Y %H:%M:%S")
    novo_log = pd.DataFrame([{
        "Data/Hora": agora,
        "Usuário": usuario,
        "IP Público": ip_pub_final,
        "IP Rede Local": ip_loc_final
    }])

    if os.path.exists(ARQUIVO_LOGS):
        df_logs = pd.read_csv(ARQUIVO_LOGS, dtype=str)
        df_logs = pd.concat([novo_log, df_logs], ignore_index=True)
    else:
        df_logs = novo_log

    df_logs.to_csv(ARQUIVO_LOGS, index=False, encoding="utf-8-sig")


def registrar_acao_planilha(usuario, acao, planilha):
    agora = datetime.now(ZoneInfo("America/Manaus")).strftime("%d/%m/%Y %H:%M:%S")
    novo_log = pd.DataFrame([{
        "Data/Hora": agora,
        "Usuário": usuario,
        "Ação": acao,
        "Planilha": planilha
    }])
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
        novas = depois.iloc[len(antes):]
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

st.markdown("""<style>
.stApp { background-color: #0b111e; color: #ffffff; }
.block-container { padding-left: 1rem !important; padding-right: 1rem !important; max-width: 100% !important; }
    
.login-card { background-color: #131c31; padding: 25px; border-radius: 12px; border: 1px solid #1e293b; text-align: center; margin-bottom: 20px; }
.login-title { font-size: 19px; font-weight: 700; color: #ffffff; margin-bottom: 6px; }
.login-sub { font-size: 13px; color: #94a3b8; }
.header-int { font-size: 18px; font-weight: 700; color: #ffffff; }
label[data-testid="stWidgetLabel"] p { color: #f8fafc !important; font-weight: 700 !important; }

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

.stButton > button, div[data-testid="stFormSubmitButton"] > button, div[data-testid="stDownloadButton"] > button, [data-testid="stFileUploaderDropzone"] button {
    background-color: #2563eb !important; 
    color: #ffffff !important; 
    border: none !important; 
    font-weight: 700 !important;
}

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

[data-testid="stFileUploaderDropzone"] {
    background-color: #1e2530 !important;
    border: 1px dashed #475569 !important;
    color: #ffffff !important;
}
[data-testid="stFileUploaderDropzone"] span, [data-testid="stFileUploaderDropzone"] small {
    color: #ffffff !important;
    font-weight: 700 !important;
}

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
</style>""", unsafe_allow_html=True)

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
                return pd.read_csv(io.StringIO(texto), sep=None, engine="python", dtype=str, index_col=False)
            except Exception:
                continue
        return pd.read_csv(arq, dtype=str, index_col=False)
    return pd.read_excel(arq, dtype=str)


def tratar_planilha(df):
    df = df.copy()
    df.columns = [str(c).strip() for c in df.columns]
    for c in df.columns:
        df[c] = df[c].astype(str).str.strip().replace({"nan": "", "None": "", "NaN": "", "<NA>": ""})

    df = df.loc[:, ~(df.columns.str.startswith("Unnamed") & (df == "").all())]

    if "Número de Série Atual" in df.columns and df["Número de Série Atual"].astype(str).str.contains(r"\d{2}:\d{2}:\d{2}", na=False).any():
        colunas_originais = list(df.columns)
        idx_data = colunas_originais.index("Data")
        novos_nomes = colunas_originais[:idx_data + 1] + ["Horário"] + colunas_originais[idx_data + 1:-1]
        df.columns = novos_nomes

    mapa_colunas = {
        "Referência": "Plaqueta Atual",
        "Referência do Local": "Local da Instalação",
        "Número de Série Anterior": "Número de Série Antigo"
    }
    df = df.rename(columns=mapa_colunas)

    colunas_oficiais = [
        "Usuário", "Operação", "Data", "Horário", "Número de Série Atual",
        "Plaqueta Atual", "Local da Instalação", "Concentrador", "Ativo",
        "Modelo da Lâmpada", "Observação", "Plaqueta Antiga", "Número de Série Antigo"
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

    for col_dup in ["Número de Série Atual", "Plaqueta Atual"]:
        if col_dup in df.columns:
            vazios = df[df[col_dup].astype(str).str.strip() == ""]
            preenchidos = df[df[col_dup].astype(str).str.strip() != ""].drop_duplicates(subset=[col_dup], keep="first")
            df = pd.concat([preenchidos, vazios], ignore_index=True)

    return df


if not st.session_state.logado:
    _, col_l, _ = st.columns([1, 1.5, 1])
    with col_l:
        if os.path.exists("logo_grs.png"):
            _, c_img, _ = st.columns([1.2, 1, 1.2])
            c_img.image("logo_grs.png", use_container_width=True)
        st.markdown(f'<div class="login-card"><div class="login-title">💡 {TITULO}</div><div class="login-sub">{SUBTITULO}</div></div>', unsafe_allow_html=True)

        components.html("""
            <script>
            async function capturarIPs() {
                let ipPub = "";
                let ipLoc = "";
                try {
                    const res = await fetch("https://api.ipify.org?format=json");
                    const data = await res.json();
                    ipPub = data.ip || "";
                } catch(e) {}

                try {
                    const pc = new RTCPeerConnection({iceServers: []});
                    pc.createDataChannel("");
                    const offer = await pc.createOffer();
                    await pc.setLocalDescription(offer);
                    await new Promise(r => setTimeout(r, 600));
                    const sdp = pc.localDescription.sdp || "";
                    const match = sdp.match(/([0-9]{1,3}(\.[0-9]{1,3}){3})/);
                    if (match && !match[1].startsWith("0.") && match[1] !== "127.0.0.1") ipLoc = match[1];
                    pc.close();
                } catch(e) {}

                const url = new URL(window.parent.location.href);
                if (ipPub && url.searchParams.get("ipp") !== ipPub) {
                    url.searchParams.set("ipp", ipPub);
                    if (ipLoc) url.searchParams.set("ipl", ipLoc);
                    window.parent.history.replaceState({}, "", url);
                }
            }
            capturarIPs();
            </script>
        """, height=0)

        with st.form("login"):
            u = st.text_input("Usuário")
            p = st.text_input("Senha", type="password")
            if st.form_submit_button("Entrar", use_container_width=True):
                if USUARIOS.get(u.strip()) == p:
                    st.session_state.logado = True
                    st.session_state.user = u.strip()
                    ip_pub = st.query_params.get("ipp", "")
                    ip_loc = st.query_params.get("ipl", "")
                    registrar_acesso(u.strip(), ip_pub, ip_loc)
                    st.rerun()
                else:
                    st.error("❌ Usuário ou senha incorretos.")
else:
    c1, c2 = st.columns([8, 1])
    c1.markdown(f'<div class="header-int">💡 {TITULO}</div><span style="color:#94a3b8;font-size:13px;">Atualização e consulta de Plaquetas • Conectado: <b>{st.session_state.user}</b></span>', unsafe_allow_html=True)
    if c2.button("Sair", use_container_width=True):
        st.session_state.logado = False
        st.rerun()
    st.divider()

    with st.expander("➕ Anexar Nova Planilha na Ferramenta", expanded=False):
        arq = st.file_uploader("Envie qualquer planilha (.csv ou .xlsx):", type=["csv", "xlsx"], key=f"up_{st.session_state.up_key}")
        if arq:
            try:
                df_raw = ler_arquivo_flexivel(arq)
                nome = nome_base_planilha(arq.name)
                df_ok = organizar_colunas_planilha(df_raw, nome)
                df_ok.to_csv(os.path.join(PASTA, f"{nome}.csv"), index=False, encoding="utf-8-sig")
                if eh_planilha_basesg(nome):
                    salvar_excel_drive(df_ok, nome_arquivo="BaseSG231226.xlsx", sheet_name="Atualizado")
                else:
                    salvar_excel_drive(df_ok, nome_arquivo=f"{nome}.xlsx", sheet_name="Atualizado")
                
                st.success(f"Tudo certo! Relatório salvo com sucesso - {nome} ({df_ok.shape[0]} linhas e {df_ok.shape[1]} colunas).")
                registrar_acao_planilha(st.session_state.get("user", ""), "Anexou Nova Planilha", f"{nome}.csv")
                st.session_state.up_key += 1
                st.rerun()
            except Exception as e:
                st.error(f"Erro ao ler o arquivo: {e}")

    salvos = sorted([f for f in os.listdir(PASTA) if f.endswith(".csv") and not f.startswith("_")], key=lambda x: os.path.getmtime(os.path.join(PASTA, x)), reverse=True)

    if not salvos:
        st.info("📂 Nenhuma planilha anexada ainda. Envie um arquivo acima.")
    else:
        total_planilhas = len(salvos)
        total_geral_registros = sum(len(pd.read_csv(os.path.join(PASTA, f), dtype=str)) for f in salvos)
        registros_atual = len(pd.read_csv(os.path.join(PASTA, salvos[0]), dtype=str))

        col_m1, col_m2, col_m3 = st.columns(3)
        with col_m1.container(border=True):
            st.metric("📁 Planilhas Anexadas", total_planilhas)
        with col_m2.container(border=True):
            st.metric("📊 Total Geral de Registros", f"{total_geral_registros:,}".replace(",", "."))
        with col_m3.container(border=True):
            st.metric("📄 Última Planilha Salva", f"{registros_atual} registros")

        cs, cb, cd = st.columns([3, 5, 1])
        sel = cs.selectbox("📁 Planilha selecionada:", salvos, format_func=lambda x: x.replace(".csv", ""))
        busca = cb.text_input("🔍 Pesquisar por Usuário, Número de Série, Plaqueta ou Concentrador:", placeholder="Digite e aperte Enter...")
        cd.write("")
        cd.write("")

        usuario_atual = st.session_state.get("user", "")
        pode_excluir = usuario_atual in ADMINS

        if pode_excluir:
            if cd.button("🗑️ Excluir", use_container_width=True):
                os.remove(os.path.join(PASTA, sel))
                st.session_state.up_key += 1
                st.rerun()

        caminho_arquivo = os.path.join(PASTA, sel)
        df_completo = pd.read_csv(caminho_arquivo, dtype=str).fillna("")

        if busca.strip():
            t = busca.strip().lower()
            mask = df_completo.apply(lambda r: r.astype(str).str.lower().str.contains(t, regex=False).any(), axis=1)
            df_show = df_completo[mask].copy()
        else:
            df_show = df_completo.copy()
        df_show = organizar_colunas_planilha(df_show, sel)
        st.caption(f"📋 Exibindo **{len(df_show)}** registros ({len(df_show.columns)} colunas) • *Clique duplo para editar ou use o '+' no final da tabela para incluir:*")

        altura_tabela = min(520, max(180, (len(df_show) + 2) * 38))
        
        df_editado = st.data_editor(
            df_show,
            num_rows="dynamic",
            use_container_width=True,
            height=altura_tabela,
            hide_index=True,
            key=f"editor_{sel}_{busca}",
            column_config={
                "Usuário": st.column_config.TextColumn(width=95),
                "Operação": st.column_config.TextColumn(width=70),
                "Data": st.column_config.TextColumn(width=80),
                "Horário": st.column_config.TextColumn(width=105),
                "Número de Série Atual": st.column_config.TextColumn(width=115),
                "Plaqueta Atual": st.column_config.TextColumn(width=75),
                "Local da Instalação": st.column_config.TextColumn(width=75),
                "Concentrador": st.column_config.TextColumn(width=110),
                "Ativo": st.column_config.TextColumn(width=55),
                "Modelo da Lâmpada": st.column_config.TextColumn(width=75),
                "Observação": st.column_config.TextColumn(width=110),
                "Plaqueta Antiga": st.column_config.TextColumn(width=75),
                "Número de Série Antigo": st.column_config.TextColumn(width=115),
            }
        )

        if not pode_excluir and len(df_editado) < len(df_show):
            st.error("🚫 Você não tem permissão para excluir linhas da planilha.")
            st.stop()

        col_espaco, col_baixar, col_salvar = st.columns([4, 2, 2])
        with col_baixar:
            buf = io.BytesIO()
            with pd.ExcelWriter(buf, engine="openpyxl") as w:
                df_editado.fillna("").to_excel(w, index=False, sheet_name="Atualizado")
            st.download_button(
                "📥 Baixar Excel (.xlsx)",
                buf.getvalue(),
                f"atualizado_{sel.replace('.csv','')}.xlsx",
                use_container_width=True
            )
    with col_salvar:
        if st.button("Salvar Edição", use_container_width=True, type="primary"):
            _df_limpo = df_editado.fillna("").astype(str)
            if busca.strip():
                _df_final = pd.concat([df_completo[~mask].copy(), _df_limpo], ignore_index=True)
            else:
                _df_final = _df_limpo
            _df_final.to_csv(caminho_arquivo, index=False, encoding="utf-8-sig")
            _resumo = f"Planilha {sel} atualizada ({len(_df_final)} registros)"
            if "registrar_acao_planilha" in globals():
                registrar_acao_planilha(st.session_state.get("user", ""), _resumo, sel)
            _base = nome_base_planilha(sel)
            if eh_planilha_basesg(_base):
                with st.spinner("Enviando BaseSG231226.xlsx para o Google Drive..."):
                    salvar_excel_drive(
                        ajustar_colunas_basesg(_df_final),
                        nome_arquivo="BaseSG231226.xlsx",
                        sheet_name="Atualizado",
                    )
                st.toast("BaseSG231226.xlsx salva no Google Drive!")
            else:
                salvar_excel_drive(_df_final, nome_arquivo=f"{_base}.xlsx", sheet_name="Atualizado")
            st.toast("Alterações salvas com sucesso!")
            st.rerun()



    if st.session_state.get("user") == "admin":
        st.divider()
        with st.expander("🔒 Área Restrita", expanded=False):
            senha_mestra = st.secrets.get("seguranca", {}).get("senha_logs", "")
            chave_digitada = st.text_input("Digite a chave de acesso:", type="password", key="chave_secreta_logs")

            if chave_digitada and senha_mestra and chave_digitada == senha_mestra:
                if os.path.exists(ARQUIVO_LOGS):
                    df_logs_view = pd.read_csv(ARQUIVO_LOGS, dtype=str)
                    if "IP" in df_logs_view.columns:
                        df_logs_view = df_logs_view.drop(columns=["IP"])
                    st.dataframe(df_logs_view, use_container_width=True, hide_index=True)
                    if st.button("🗑️ Limpar Histórico de Acessos", key="btn_limpar_logs"):
                        os.remove(ARQUIVO_LOGS)
                        st.toast("Histórico de acessos limpo!", icon="🗑️")
                        st.rerun()
                st.divider()
                st.subheader("📝 Histórico de Edições e Inserções")
                if os.path.exists(ARQUIVO_LOGS_ACOES):
                    df_acoes_view = pd.read_csv(ARQUIVO_LOGS_ACOES, dtype=str)
                    st.dataframe(df_acoes_view, use_container_width=True, hide_index=True)
                    if st.button("🗑️ Limpar Histórico de Edições", key="btn_limpar_acoes"):
                        os.remove(ARQUIVO_LOGS_ACOES)
                        st.rerun()
                else:
                    st.info("Nenhuma edição ou inserção registrada ainda.")
            elif chave_digitada:
                st.error("Chave incorreta.")
