import io
import json
from urllib.parse import quote
import os
import re
import unicodedata
from datetime import datetime
from zoneinfo import ZoneInfo

import matplotlib.pyplot as plt
import pandas as pd
import streamlit as st
import streamlit.components.v1 as components
from gdrive_storage import ler_excel_drive, salvar_excel_drive, sincronizar_drive_para_local


TITULO = "Telegestão | Manaus Luz"
SUBTITULO = "Cadastro operacional • Manaus Luz • Desenvolvido por GRS Soluções"
PASTA = "planilhas_salvas"
if "drive_sincronizado" not in st.session_state:
    sincronizar_drive_para_local(PASTA)
    st.session_state["drive_sincronizado"] = True


def fmt_br(valor) -> str:
    return f"{int(valor):,}".replace(",", ".")


def fmt_pct(valor: float) -> str:
    return f"{valor:.2f}%".replace(".", ",")


COLUNAS_BASESG = [
    "Referencia",
    "Latitude",
    "Longitude",
    "Numero de serie",
    "Endereco Mac",
    "Tipo de equipamento",
    "Rota de Cadastro",
    "Usuario",
    "Data",
    "Horário",
]

COLUNAS_OFICIAIS = [
    "Usuário", "Operação", "Data", "Horário", "Número de Série Atual",
    "Plaqueta Atual", "Local da Instalação", "Concentrador", "Ativo",
    "Modelo da Lâmpada", "Observação", "Plaqueta Antiga", "Número de Série Antigo",
]

EXTENSOES_EXCEL = {
    ".xlsx": "openpyxl",
    ".xlsm": "openpyxl",
    ".xls": "xlrd",
    ".xlsb": "pyxlsb",
    ".ods": "odf",
}
EXTENSOES_ACEITAS = ["csv", "xlsx", "xlsm", "xls", "xlsb", "ods"]

CHAVES_NUMERO_SERIE = {
    "numero de serie",
    "numero de serie atual",
    "numero de serie antigo",
    "numero serial",
    "serial de cadastro",
    "serial",
    "n de serie",
    "num serie",
}

ANOS_INDICADOR = (2023, 2024, 2025, 2026)


def eh_planilha_basesg(nome_arquivo: str) -> bool:
    return os.path.basename(nome_arquivo).lower().startswith("basesg")


def _normalizar_nome_coluna(nome: str) -> str:
    texto = unicodedata.normalize("NFKD", str(nome).strip())
    texto = "".join(ch for ch in texto if not unicodedata.combining(ch))
    return " ".join(texto.lower().split())


def limpar_numero_serie_valor(valor) -> str:
    if pd.isna(valor):
        return ""
    texto = str(valor).strip()
    if not texto or texto.lower() in {"nan", "none", "null", "<na>"}:
        return ""
    return re.sub(r"[.,]0+$", "", texto)


def limpar_colunas_numero_serie(df: pd.DataFrame) -> pd.DataFrame:
    df_out = df.copy()
    for col in df_out.columns:
        if _normalizar_nome_coluna(col) in CHAVES_NUMERO_SERIE:
            df_out[col] = df_out[col].apply(limpar_numero_serie_valor)
    return df_out


def _separar_data_horario_amt(serie: pd.Series) -> tuple[pd.Series, pd.Series]:
    texto = serie.fillna("").astype(str).str.strip()
    dt = pd.to_datetime(texto, errors="coerce", utc=True)
    dt_manaus = dt.dt.tz_convert(ZoneInfo("America/Manaus"))

    datas = dt_manaus.dt.strftime("%d/%m/%Y").fillna("")
    horarios = dt_manaus.dt.strftime("%H:%M:%S (AMT)").fillna("")

    falhou = dt.isna() & (texto != "")
    datas = datas.where(~falhou, texto)
    return datas, horarios


def ajustar_colunas_basesg(df: pd.DataFrame) -> pd.DataFrame:
    df_out = df.copy()
    df_out.columns = [str(c).strip() for c in df_out.columns]

    mapa_norm = {_normalizar_nome_coluna(c): c for c in df_out.columns}

    lat_sep = pd.Series("", index=df_out.index)
    lon_sep = pd.Series("", index=df_out.index)
    col_geo = mapa_norm.get("geoposicao")
    if col_geo is not None:
        coords = (
            df_out[col_geo]
            .fillna("")
            .astype(str)
            .str.strip()
            .str.extract(r"^\s*([+-]?\d+(?:[.,]\d+)?)\s*[,;\s]\s*([+-]?\d+(?:[.,]\d+)?)")
        )
        lat_sep = coords[0].fillna("").str.replace(",", ".", regex=False)
        lon_sep = coords[1].fillna("").str.replace(",", ".", regex=False)

    data_sep = pd.Series("", index=df_out.index)
    hora_sep = pd.Series("", index=df_out.index)
    col_dt_inst = mapa_norm.get("data de instalacao")
    if col_dt_inst is not None:
        data_sep, hora_sep = _separar_data_horario_amt(df_out[col_dt_inst])

    aliases = {
        "referencia": ["referencia", "plaqueta atual"],
        "latitude": ["latitude", "lat"],
        "longitude": ["longitude", "long", "lon"],
        "numero de serie": ["numero de serie", "numero de serie atual", "numero serial", "serial de cadastro"],
        "endereco mac": ["endereco mac", "mac"],
        "tipo de equipamento": ["tipo de equipamento"],
        "rota de cadastro": ["rota de cadastro"],
        "usuario": ["usuario"],
        "data": ["data"],
        "horario": ["horario"],
    }

    resultado = pd.DataFrame(index=df_out.index)
    usadas = {c for c in (col_geo, col_dt_inst) if c is not None}

    for col_alvo in COLUNAS_BASESG:
        chave = _normalizar_nome_coluna(col_alvo)
        col_encontrada = None
        for candidato in aliases.get(chave, [chave]):
            if candidato in mapa_norm:
                col_encontrada = mapa_norm[candidato]
                break

        if col_encontrada is not None:
            serie = df_out[col_encontrada].fillna("").astype(str).str.strip()
            if chave == "latitude":
                serie = serie.where(serie != "", lat_sep)
            elif chave == "longitude":
                serie = serie.where(serie != "", lon_sep)
            elif chave == "data":
                serie = serie.where(serie != "", data_sep)
            elif chave == "horario":
                serie = serie.where(serie != "", hora_sep)
            elif chave == "numero de serie":
                serie = serie.apply(limpar_numero_serie_valor)
            resultado[col_alvo] = serie
            usadas.add(col_encontrada)
        elif chave == "latitude":
            resultado[col_alvo] = lat_sep
        elif chave == "longitude":
            resultado[col_alvo] = lon_sep
        elif chave == "data":
            resultado[col_alvo] = data_sep
        elif chave == "horario":
            resultado[col_alvo] = hora_sep
        else:
            resultado[col_alvo] = ""

    for c in df_out.columns:
        if c not in usadas:
            resultado[c] = df_out[c]

    return limpar_colunas_numero_serie(resultado)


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
        ip_servidor = next(
            (i for i in ips_header if not i.startswith(("10.", "172.", "192.168."))),
            ips_header[0] if ips_header else "Não identificado",
        )
    except Exception:
        ip_servidor = "Não identificado"

    ip_pub_final = ip_publico.strip() if ip_publico.strip() else ip_servidor
    ip_loc_final = ip_local.strip() if ip_local.strip() else "Bloqueado pelo navegador"

    agora = datetime.now(ZoneInfo("America/Manaus")).strftime("%d/%m/%Y %H:%M:%S")
    novo_log = pd.DataFrame([{
        "Data/Hora": agora,
        "Usuário": usuario,
        "IP Público": ip_pub_final,
        "IP Rede Local": ip_loc_final,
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
        "Planilha": planilha,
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


def _encontrar_coluna(df: pd.DataFrame, candidatos: list[str]) -> str | None:
    mapa_norm = {_normalizar_nome_coluna(c): c for c in df.columns}
    for cand in candidatos:
        if cand in mapa_norm:
            return mapa_norm[cand]
    return None


def _extrair_datetimes_transmissao(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    col_data = _encontrar_coluna(
        df,
        ["data geracao", "data recebimento", "ultima transmissao", "data de transmissao", "data de instalacao", "data"],
    )
    if col_data is None:
        vazio_dt = pd.Series(pd.NaT, index=df.index, dtype="datetime64[ns]")
        vazio_txt = pd.Series("", index=df.index, dtype="object")
        return vazio_dt, vazio_txt

    bruto = df[col_data].fillna("").astype(str).str.strip()
    col_hora = _encontrar_coluna(df, ["horario", "hora"])
    if col_hora is not None and _normalizar_nome_coluna(col_data) == "data":
        hora_limpa = (
            df[col_hora]
            .fillna("")
            .astype(str)
            .str.replace(r"\s*\([^)]*\)", "", regex=True)
            .str.strip()
        )
        combinado = bruto.where(hora_limpa == "", bruto + " " + hora_limpa)
    else:
        combinado = bruto

    dt = pd.to_datetime(combinado, dayfirst=True, errors="coerce")
    return dt, bruto


def _formatar_data_hora(valor_dt) -> str:
    if pd.isna(valor_dt):
        return "Sem registro"
    ts = pd.Timestamp(valor_dt)
    if ts.hour == 0 and ts.minute == 0 and ts.second == 0:
        return ts.strftime("%d/%m/%Y 00:00")
    if ts.second == 0:
        return ts.strftime("%d/%m/%Y %H:%M")
    return ts.strftime("%d/%m/%Y %H:%M:%S")


def _converter_coordenada(serie: pd.Series, limite: float) -> pd.Series:
    limpa = (
        serie.fillna("")
        .astype(str)
        .str.strip()
        .str.replace(",", ".", regex=False)
    )
    num = pd.to_numeric(limpa, errors="coerce")
    return num.where((num.abs() <= limite) & (num != 0))


STATUS_COMUNICANDO = "Comunicando nas últimas 48h"
STATUS_SEM_6H = "Sem comunicar nas últimas 6h"
STATUS_SEM_24H = "Mais de 24h sem comunicar (2023 a 2026)"
STATUS_NUNCA = "Nunca comunicou"
STATUS_SEM_EQUIP = "Sem equipamentos"

MAPA_CORES_STATUS = {
    STATUS_COMUNICANDO: "#16a34a",
    STATUS_SEM_6H: "#2563eb",
    STATUS_SEM_24H: "#a855f7",
    STATUS_NUNCA: "#dc2626",
    STATUS_SEM_EQUIP: "#111827",
}

def classificar_status_linhas(df: pd.DataFrame):
    col_serial = _encontrar_coluna(
        df,
        ["serial de cadastro", "numero de serie", "numero de serie atual", "numero serial", "serial"],
    )
    seriais = (
        df[col_serial].apply(limpar_numero_serie_valor)
        if col_serial is not None
        else pd.Series("", index=df.index)
    )
    dt_transm, texto_transm = _extrair_datetimes_transmissao(df)
    texto_norm = texto_transm.str.lower().str.strip()

    sem_equip = seriais == ""
    nunca_transm = (~sem_equip) & (
        texto_norm.str.contains("nunca transmit", na=False)
        | (dt_transm.isna() & (texto_norm == ""))
    )

    dt_validas = dt_transm[~sem_equip & ~nunca_transm].dropna()
    ref_planilha = dt_validas.max() if not dt_validas.empty else pd.Timestamp.now(tz=ZoneInfo("America/Manaus")).tz_localize(None)
    horas = (ref_planilha - dt_transm).dt.total_seconds() / 3600.0

    desde_2023 = dt_transm.notna() & (dt_transm >= pd.Timestamp("2023-01-01")) & (dt_transm.dt.year <= 2026)
    sem_6h = (~sem_equip) & (~nunca_transm) & dt_transm.notna() & (horas > 6.0) & (horas <= 24.0)
    mais_24h_2023_2026 = (~sem_equip) & (~nunca_transm) & desde_2023 & (horas > 24.0)

    status = pd.Series(STATUS_COMUNICANDO, index=df.index)
    status = status.mask(sem_6h, STATUS_SEM_6H)
    status = status.mask(mais_24h_2023_2026, STATUS_SEM_24H)
    status = status.mask(nunca_transm, STATUS_NUNCA)
    status = status.mask(sem_equip, STATUS_SEM_EQUIP)
    texto_limpo = texto_transm.fillna("").astype(str).str.strip()
    eh_traco_nunca = texto_limpo.isin(["-", "–", "—"])
    # Aplica apenas onde há equipamento (não sobrescreve "Sem equipamentos")
    mask_nunca_traco = eh_traco_nunca & (status != "Sem equipamentos")
    status.loc[mask_nunca_traco] = "Nunca comunicou"
    return status, dt_transm, texto_transm
 
def _extrair_datas_cadastro(df: pd.DataFrame) -> pd.Series:
    col_cad = _encontrar_coluna(df, ["data de instalacao", "data cadastro", "data"])
    if col_cad is None:
        return pd.Series(pd.NaT, index=df.index, dtype="datetime64[ns]")
    bruto = df[col_cad].fillna("").astype(str).str.strip()
    return pd.to_datetime(bruto, dayfirst=True, errors="coerce")
    
def detalhar_todos_anos_e_dias(df: pd.DataFrame) -> pd.DataFrame:
    status, dt_transm, _ = classificar_status_linhas(df)
    dt_ref = dt_transm.fillna(_extrair_datas_cadastro(df))

    dt_validas = dt_transm[(status != STATUS_SEM_EQUIP) & (status != STATUS_NUNCA)].dropna()
    ref_planilha = dt_validas.max() if not dt_validas.empty else pd.Timestamp.now(tz=ZoneInfo("America/Manaus")).tz_localize(None)
    horas = (ref_planilha - dt_transm).dt.total_seconds() / 3600.0
    mais_48h = (
        (status != STATUS_SEM_EQUIP)
        & (status != STATUS_NUNCA)
        & dt_transm.notna()
        & (horas > 48.0)
    )
    com_ate_48h = (status == STATUS_COMUNICANDO) & (~mais_48h)

    col_ref = _encontrar_coluna(
        df,
        [
            "plaqueta atual",
            "plaqueta",
            "numero da plaqueta",
            "numero_plaqueta",
            "num_plaqueta",
            "referencia",
            "local da instalacao",
            "ref",
        ],
    )
    refs = df[col_ref].fillna("").astype(str).str.strip() if col_ref else pd.Series("", index=df.index)

    calendario = pd.date_range("2023-01-01", "2026-12-31", freq="D")
    grade = pd.DataFrame({
        "chave_data": calendario.strftime("%Y-%m-%d"),
        "Ano": calendario.year.astype(str),
        "Mês": calendario.strftime("%m/%Y"),
        "Dia/Mês": calendario.strftime("%d/%m"),
    })

    base = pd.DataFrame({
        "chave_data": dt_ref.dt.strftime("%Y-%m-%d").fillna("Sem data"),
        "status": status,
        "com_ate_48h": com_ate_48h,
        "mais_48h": mais_48h,
        "ref": refs,
    })

    linhas_agrup = []
    for chave_data, grupo in base.groupby("chave_data", sort=False):
        refs_validas = [r for r in grupo["ref"].tolist() if r]
        linhas_agrup.append({
            "chave_data": chave_data,
            "Comunicando 48h": int(grupo["com_ate_48h"].sum()),
            "Pararam 6h": int((grupo["status"] == STATUS_SEM_6H).sum()),
            "Pararam 24h": int((grupo["status"] == STATUS_SEM_24H).sum()),
            "Mais de 48h": int(grupo["mais_48h"].sum()),
            "Nunca comunicou": int((grupo["status"] == STATUS_NUNCA).sum()),
            "Sem equipamentos": int((grupo["status"] == STATUS_SEM_EQUIP).sum()),
            "Total do dia": int(len(grupo)),
            "Pontos": ", ".join(refs_validas),
        })

    df_agrup = pd.DataFrame(linhas_agrup)
    completo = grade.merge(df_agrup, on="chave_data", how="left")
    cols_num = [
        "Comunicando 48h",
        "Pararam 6h",
        "Pararam 24h",
        "Mais de 48h",
        "Nunca comunicou",
        "Sem equipamentos",
        "Total do dia",
    ]
    for col in cols_num:
        completo[col] = completo[col].fillna(0).astype(int)
    completo["Pontos"] = completo["Pontos"].fillna("")

    sem_data = df_agrup[df_agrup["chave_data"] == "Sem data"].copy()
    if not sem_data.empty:
        sem_data["Ano"] = "Sem data"
        sem_data["Mês"] = "Sem data"
        sem_data["Dia/Mês"] = "Sem data"
        completo = pd.concat([completo, sem_data[completo.columns]], ignore_index=True)

    return completo.drop(columns=["chave_data"])
    
def extrair_pontos_mapa(df: pd.DataFrame) -> pd.DataFrame:
    col_lat = _encontrar_coluna(df, ["latitude", "lat"])
    col_lon = _encontrar_coluna(df, ["longitude", "long", "lon", "lng"])
    colunas = ["lat", "lon", "status", "cor", "referencia", "serial", "ultima_data", "rota", "ano", "dia_mes"]
    if col_lat is None or col_lon is None:
        return pd.DataFrame(columns=colunas)
        
    col_lat = _encontrar_coluna(df, ["latitude", "lat"])
    col_lon = _encontrar_coluna(df, ["longitude", "long", "lon", "lng"])
    colunas = ["lat", "lon", "status", "cor", "referencia", "serial", "ultima_data", "rota", "ano", "dia_mes"]

    if col_lat is None or col_lon is None:
        col_coord = _encontrar_coluna(df, ["coordenada", "coordenadas", "coord", "gps", "localizacao", "posicao"])
        if col_coord is None:
            return pd.DataFrame(columns=colunas)
        pares = (
            df[col_coord]
            .astype(str)
            .str.extract(r"(-?\d+[.,]\d+)\s*[,;/\s]\s*(-?\d+[.,]\d+)")
        )
        df = df.copy()
        df["_lat_extraida"] = pares[0]
        df["_lon_extraida"] = pares[1]
        col_lat = "_lat_extraida"
        col_lon = "_lon_extraida"


    lat = _converter_coordenada(df[col_lat], 90.0)
    lon = _converter_coordenada(df[col_lon], 180.0)
    validos = lat.notna() & lon.notna()
    if not validos.any():
        return pd.DataFrame(columns=colunas)

    col_serial = _encontrar_coluna(
        df,
        ["serial de cadastro", "numero de serie", "numero de serie atual", "numero serial", "serial"],
    )
    col_ref = _encontrar_coluna(
        df,
        [
            "plaqueta atual",
            "plaqueta",
            "numero da plaqueta",
            "numero_plaqueta",
            "num_plaqueta",
            "referencia",
            "local da instalacao",
            "ref",
        ],
    )
    col_rota = _encontrar_coluna(
        df,
        [
            "rede",
            "rota de cadastro (ref)",
            "rota de cadastro (ns)",
            "rota de cadastro",
            "concentrador",
        ],
    )
    col_potencia = _encontrar_coluna(df, ["potencia", "potência"])
    col_logradouro = _encontrar_coluna(df, ["logradouro", "endereco", "endereço", "rua"])
    col_bairro = _encontrar_coluna(df, ["bairro"])


    status, dt_transm, texto_transm = classificar_status_linhas(df)
    dt_ref = dt_transm.fillna(_extrair_datas_cadastro(df))
    seriais = (
        df[col_serial].apply(limpar_numero_serie_valor)
        if col_serial is not None
        else pd.Series("", index=df.index)
    )

    pontos = pd.DataFrame({
        "lat": lat[validos].astype(float),
        "lon": lon[validos].astype(float),
        "status": status[validos],
        "cor": status[validos].map(MAPA_CORES_STATUS),
        "referencia": df.loc[validos, col_ref].astype(str) if col_ref else "",
        "serial": seriais[validos],
        "ultima_data": texto_transm[validos],
        "rota": df.loc[validos, col_rota].astype(str) if col_rota else "",
        "potencia": (
            df.loc[validos, col_potencia].fillna("").astype(str).str.strip()
            if col_potencia is not None
            else ""
        ),
        "logradouro": (
            df.loc[validos, col_logradouro].fillna("").astype(str).str.strip()
            if col_logradouro is not None
            else ""
        ),
        "bairro": (
            df.loc[validos, col_bairro].fillna("").astype(str).str.strip()
            if col_bairro is not None
            else ""
        ),

        "ano": dt_ref[validos].dt.year.fillna(0).astype(int).astype(str).replace("0", "Sem data"),
        "dia_mes": dt_ref[validos].dt.strftime("%d/%m").fillna("Sem data"),
    })
    return pontos.reset_index(drop=True)

def calcular_indicadores_planilha(df: pd.DataFrame) -> dict:
    total = len(df)
    status, dt_transm, _ = classificar_status_linhas(df)
    mask_sem_equip = status == STATUS_SEM_EQUIP
    mask_nunca = status == STATUS_NUNCA
    dt_validas = dt_transm[~mask_sem_equip & ~mask_nunca].dropna().sort_values(ascending=False)
    ultima_dt = dt_validas.iloc[0] if not dt_validas.empty else pd.NaT
    anteriores_dt = dt_validas.drop_duplicates().iloc[1:7].tolist()

    por_ano = {}
    for ano in ANOS_INDICADOR:
        serie_ano = dt_validas[dt_validas.dt.year == ano]
        qtd_ano = int(len(serie_ano))
        por_ano[ano] = {
            "qtd": qtd_ano,
            "pct": (qtd_ano / total * 100.0) if total > 0 else 0.0,
            "ultima": _formatar_data_hora(serie_ano.iloc[0]) if not serie_ano.empty else "Sem registro",
            "primeira": _formatar_data_hora(serie_ano.iloc[-1]) if not serie_ano.empty else "Sem registro",
        }

    if not pd.isna(ultima_dt):
        ref_ts = pd.Timestamp(ultima_dt)
        inicio_janela = ref_ts - pd.Timedelta(days=30)
        dt_ultimo_mes = dt_validas[(dt_validas >= inicio_janela) & (dt_validas <= ref_ts)]
        qtd_ultimo_mes = int(len(dt_ultimo_mes))
        pct_ultimo_mes = (qtd_ultimo_mes / total * 100.0) if total > 0 else 0.0
        periodo_ultimo_mes = f"{inicio_janela.strftime('%d/%m/%Y')} a {ref_ts.strftime('%d/%m/%Y')}"
        detalhes_dias = []
        for dia_ts, qtd_dia in dt_ultimo_mes.dt.floor("D").value_counts().sort_index(ascending=False).items():
            registros_dia = dt_ultimo_mes[dt_ultimo_mes.dt.floor("D") == dia_ts]
            detalhes_dias.append({
                "Data": dia_ts.strftime("%d/%m/%Y"),
                "Transmissões": fmt_br(int(qtd_dia)),
                "% sobre a Planilha": fmt_pct((int(qtd_dia) / total * 100.0) if total > 0 else 0.0),
                "% no Último Mês": fmt_pct((int(qtd_dia) / qtd_ultimo_mes * 100.0) if qtd_ultimo_mes > 0 else 0.0),
                "Primeiro Horário": registros_dia.min().strftime("%H:%M:%S"),
                "Último Horário": registros_dia.max().strftime("%H:%M:%S"),
            })
        df_ultimo_mes = pd.DataFrame(detalhes_dias)
    else:
        qtd_ultimo_mes = 0
        pct_ultimo_mes = 0.0
        periodo_ultimo_mes = "Sem transmissões registradas"
        df_ultimo_mes = pd.DataFrame(
            columns=["Data", "Transmissões", "% sobre a Planilha", "% no Último Mês", "Primeiro Horário", "Último Horário"]
        )

    return {
        "total": int(total),
        "comunicando": int((status == STATUS_COMUNICANDO).sum()),
        "sem_6h": int((status == STATUS_SEM_6H).sum()),
        "sem_24h": int((status == STATUS_SEM_24H).sum()),
        "nunca_transmitiu": int(mask_nunca.sum()),
        "sem_equipamentos": int(mask_sem_equip.sum()),
        "transmitindo": int(len(dt_validas)),
        "ultima_transmissao": _formatar_data_hora(ultima_dt),
        "transmissoes_anteriores": [_formatar_data_hora(v) for v in anteriores_dt],
        "por_ano": por_ano,
        "qtd_ultimo_mes": qtd_ultimo_mes,
        "pct_ultimo_mes": pct_ultimo_mes,
        "periodo_ultimo_mes": periodo_ultimo_mes,
        "df_ultimo_mes": df_ultimo_mes,
        "df_paradas_ano_dia": detalhar_todos_anos_e_dias(df),
    }
def renderizar_google_maps_html(pontos_df: pd.DataFrame, api_key: str = "") -> str:
    ordem_camada = {
        "#16a34a": 0,
        "#2563eb": 1,
        "#a855f7": 2,
        "#dc2626": 3,
        "#111827": 4,
    }
    colunas = ["lat", "lon", "cor", "referencia", "serial", "status", "ultima_data", "ano", "dia_mes"]
    compacto = [
        [
            round(float(r.lat), 6),
            round(float(r.lon), 6),
            str(r.cor),
            str(r.referencia),
            str(r.serial),
            str(r.status),
            str(r.ultima_data),
            str(r.ano),
            str(r.dia_mes),
        ]
        for r in pontos_df[colunas].itertuples(index=False)
    ]
    compacto.sort(key=lambda item: ordem_camada.get(item[2], 1))
    dados_json = json.dumps(compacto, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")

    cdn_leaflet = "https://" + "unpkg.com" + "/leaflet@1.9.4/dist/"
    css_leaflet = cdn_leaflet + "leaflet.css"
    js_leaflet = cdn_leaflet + "leaflet.js"

    esri_host = "server." + "arcgisonline.com"
    esri_base = "https://" + esri_host + "/ArcGIS/rest/services/"
    url_sat = esri_base + "World_Imagery/MapServer/tile/{z}/{y}/{x}"
    url_rotulos = esri_base + "Reference/World_Transportation/MapServer/tile/{z}/{y}/{x}"
    url_lugares = esri_base + "Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}"
    url_ruas = "https://" + "{s}.tile.openstreetmap.org" + "/{z}/{x}/{y}.png"

    linhas = [
        "<!DOCTYPE html><html lang='pt-BR'><head><meta charset='utf-8'/>",
        "<link rel='stylesheet' href='" + css_leaflet + "'/>",
        "<script src='" + js_leaflet + "'></script>",
        "<style>",
        "html,body,#gmap{margin:0;padding:0;width:100%;height:460px;background:#0b111e;font-family:Arial,sans-serif;}",
        "#gmap.mapa-cheio{position:fixed !important;inset:0 !important;width:100vw !important;height:100vh !important;z-index:9999;}",
        ".btn-tela-cheia{background:#fff;color:#0f172a;border:2px solid rgba(0,0,0,0.2);border-radius:4px;padding:5px 9px;font-size:12px;font-weight:700;cursor:pointer;box-shadow:0 1px 4px rgba(0,0,0,0.25);}",
        ".btn-tela-cheia:hover{background:#f1f5f9;}",
        ".busca-poste{background:#fff;padding:6px;border-radius:6px;box-shadow:0 1px 5px rgba(0,0,0,0.4);display:flex;gap:4px;align-items:center;}",
        ".busca-poste input{width:170px;padding:4px 6px;border:1px solid #cbd5e1;border-radius:4px;font-size:12px;color:#111827;}",
        ".busca-poste button{padding:4px 8px;border:none;border-radius:4px;background:#2563eb;color:#fff;font-size:12px;font-weight:700;cursor:pointer;}",
        ".busca-nav{display:none;align-items:center;justify-content:space-between;gap:6px;margin-top:4px;background:#fff;padding:4px 6px;border-radius:6px;box-shadow:0 1px 4px rgba(0,0,0,0.35);font-size:11px;color:#111827;font-weight:700;}",
        ".busca-nav button{padding:2px 7px;border:1px solid #cbd5e1;border-radius:4px;background:#f1f5f9;color:#0f172a;font-size:11px;font-weight:700;cursor:pointer;}",
        ".busca-msg{font-size:11px;color:#dc2626;margin-top:3px;background:#fff;padding:3px 6px;border-radius:4px;display:none;}",
        ".anel-wrap{position:relative;width:34px;height:34px;pointer-events:none;}",
        ".anel-pulso{position:absolute;left:0;top:0;width:34px;height:34px;border-radius:50%;border:3px solid #facc15;box-shadow:0 0 10px rgba(250,204,21,0.9);box-sizing:border-box;animation:pulsarPoste 1.25s ease-out infinite;}",
        "@keyframes pulsarPoste{0%{transform:scale(0.45);opacity:1;}100%{transform:scale(1.65);opacity:0;}}",
        "</style>",
        "</head><body><div id='gmap'></div><script>",
        "const PONTOS = " + dados_json + ";",
        "function esc(v){return String(v??'').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/\"/g,'&quot;');}",
        "const ruas = L.tileLayer('" + url_ruas + "',{maxZoom:19,attribution:'© OpenStreetMap'});",
        "const sat = L.tileLayer('" + url_sat + "',{maxZoom:19,attribution:'© Esri'});",
        "const rotulos = L.tileLayer('" + url_rotulos + "',{maxZoom:19});",
        "const lugares = L.tileLayer('" + url_lugares + "',{maxZoom:19});",
        "const hibrido = L.layerGroup([sat, rotulos, lugares]);",
        "const camadaVerde = L.layerGroup();",
        "const camadaAzul = L.layerGroup();",
        "const camadaLilas = L.layerGroup();",
        "const camadaVermelho = L.layerGroup();",
        "const camadaPreto = L.layerGroup();",
        "const camadasPorCor = {'#16a34a':camadaVerde,'#2563eb':camadaAzul,'#a855f7':camadaLilas,'#dc2626':camadaVermelho,'#111827':camadaPreto};",
        "const map = L.map('gmap',{center:[-3.105,-60.015],zoom:12,preferCanvas:true,layers:[ruas,camadaVerde,camadaAzul,camadaLilas,camadaVermelho,camadaPreto]});",
        "const overlays = {",
        "'🟢 Verde (Comunicando)': camadaVerde,",
        "'🔵 Azul (6h sem comunicar)': camadaAzul,",
        "'🟣 Lilás (>24h sem comunicar)': camadaLilas,",
        "'🔴 Vermelho (Nunca comunicou)': camadaVermelho,",
        "'⚫ Preto (Sem equipamentos)': camadaPreto",
        "};",
        "L.control.layers({'Mapa de Ruas (Gratuito)':ruas,'Satélite Híbrido (Gratuito)':hibrido}, overlays, {collapsed:true}).addTo(map);",
        "const ControleTelaCheia = L.Control.extend({options:{position:'topright'},onAdd:function(){",
        "const btn=L.DomUtil.create('button','btn-tela-cheia');btn.type='button';btn.textContent='⛶ Tela cheia';",
        "L.DomEvent.disableClickPropagation(btn);",
        "function atualizarRotulo(ativo){btn.textContent=ativo?'✕ Sair da tela cheia':'⛶ Tela cheia';setTimeout(()=>map.invalidateSize(),120);}",
        "btn.addEventListener('click',()=>{",
        "const el=document.getElementById('gmap');",
        "if(document.fullscreenElement){document.exitFullscreen().catch(()=>{});return;}",
        "if(el.classList.contains('mapa-cheio')){el.classList.remove('mapa-cheio');atualizarRotulo(false);return;}",
        "if(el.requestFullscreen){el.requestFullscreen().then(()=>atualizarRotulo(true)).catch(()=>{el.classList.add('mapa-cheio');atualizarRotulo(true);});}",
        "else{el.classList.add('mapa-cheio');atualizarRotulo(true);}});",
        "document.addEventListener('fullscreenchange',()=>atualizarRotulo(Boolean(document.fullscreenElement)));",
        "return btn;}});",
        "new ControleTelaCheia().addTo(map);",
        "let marcadorDestaque = null;",
        "const iconePulso = L.divIcon({className:'',html:'<div class=\"anel-wrap\"><div class=\"anel-pulso\"></div></div>',iconSize:[34,34],iconAnchor:[17,17]});",
        "function destacarPonto(p){",
        "if(marcadorDestaque){map.removeLayer(marcadorDestaque);}",
        "marcadorDestaque = L.marker([p[0],p[1]],{icon:iconePulso,interactive:false,zIndexOffset:1000}).addTo(map);}",
        "function abrirPopupPonto(p){",
        "destacarPonto(p);",
        "L.popup({offset:[0,-6]}).setLatLng([p[0],p[1]]).setContent(",
        "'<div style=\"color:#111827;font-size:13px;line-height:1.45;\"><b>Ref:</b> '+esc(p[3]||'-')+",
        "'<br><b>Serial:</b> '+esc(p[4]||'Sem equipamento')+'<br><b>Status:</b> <b style=\"color:'+esc(p[2])+'\">'+esc(p[5])+'</b>'+",
        "'<br><b>Data:</b> '+esc(p[6]||'Sem registro')+'<br><b>Ano/Dia:</b> '+esc(p[7])+' • '+esc(p[8])+'</div>').openOn(map);}",
        "const renderer = L.canvas({padding:0.5});",
        "const bounds = [];",
        "const passo = Math.max(1, Math.floor(PONTOS.length / 1500));",
        "for(let i=0;i<PONTOS.length;i+=passo){bounds.push([PONTOS[i][0],PONTOS[i][1]]);}",
        "if(bounds.length>0){map.fitBounds(bounds);}",
        "const marcadores = [];",
        "function raioAtual(parado){const z=map.getZoom();if(z>=16){return parado?6.0:4.8;}if(z>=15){return parado?5.0:3.8;}if(z>=13){return parado?3.6:2.4;}return parado?2.8:1.5;}",
        "for(let i=0;i<PONTOS.length;i++){const p=PONTOS[i];const parado=p[2]!=='#16a34a';",
        "const corSolida=parado?p[2]:'#15803d';",
        "const destino=camadasPorCor[p[2]]||camadaAzul;",
        "const m=L.circleMarker([p[0],p[1]],{renderer:renderer,radius:raioAtual(parado),fillColor:corSolida,fillOpacity:1,stroke:true,color:'#ffffff',weight:parado?1.1:0.35}).addTo(destino);",
        "m.on('click',()=>abrirPopupPonto(p));",
        "marcadores.push([m,parado]);}",
        "map.on('zoomend',()=>{for(let i=0;i<marcadores.length;i++){marcadores[i][0].setRadius(raioAtual(marcadores[i][1]));}});",
        "const ControleBusca = L.Control.extend({options:{position:'topleft'},onAdd:function(){",
        "const wrap=L.DomUtil.create('div');",
        "const box=L.DomUtil.create('div','busca-poste',wrap);",
        "const inp=L.DomUtil.create('input','',box);inp.type='text';inp.placeholder='Buscar ref. ou serial...';",
        "const btn=L.DomUtil.create('button','',box);btn.type='button';btn.textContent='Ir';",
        "const nav=L.DomUtil.create('div','busca-nav',wrap);",
        "const btnAnt=L.DomUtil.create('button','',nav);btnAnt.type='button';btnAnt.textContent='Anterior';",
        "const cont=L.DomUtil.create('span','',nav);",
        "const btnProx=L.DomUtil.create('button','',nav);btnProx.type='button';btnProx.textContent='Próximo';",
        "const msg=L.DomUtil.create('div','busca-msg',wrap);",
        "L.DomEvent.disableClickPropagation(wrap);L.DomEvent.disableScrollPropagation(wrap);",
        "let resultados=[];let indiceAtual=0;",
        "function focarResultado(idx){",
        "if(resultados.length===0)return;",
        "indiceAtual=(idx+resultados.length)%resultados.length;",
        "const p=resultados[indiceAtual];",
        "const cam=camadasPorCor[p[2]];if(cam&&!map.hasLayer(cam)){map.addLayer(cam);}",
        "map.setView([p[0],p[1]],18);abrirPopupPonto(p);",
        "cont.textContent=(indiceAtual+1)+' de '+resultados.length+' resultado(s)';}",
        "function buscar(){const q=inp.value.trim().toLowerCase();msg.style.display='none';nav.style.display='none';resultados=[];",
        "if(!q){if(marcadorDestaque){map.removeLayer(marcadorDestaque);marcadorDestaque=null;}return;}",
        "const exatos = new Array(); const parciais = new Array();",
        "for(let i=0;i<PONTOS.length;i++){const p=PONTOS[i];const ref=String(p[3]||'').trim().toLowerCase();const ser=String(p[4]||'').trim().toLowerCase();",
        "if(ref===q||ser===q){exatos.push(p);}else if(ref.includes(q)||ser.includes(q)){parciais.push(p);}}",
        "resultados=exatos.concat(parciais);",
        "if(resultados.length===0){if(marcadorDestaque){map.removeLayer(marcadorDestaque);marcadorDestaque=null;}msg.textContent='Referência não encontrada.';msg.style.display='block';return;}",
        "nav.style.display='flex';",
        "btnAnt.style.display=resultados.length>1?'inline-block':'none';",
        "btnProx.style.display=resultados.length>1?'inline-block':'none';",
        "focarResultado(0);}",
        "btn.addEventListener('click',buscar);",
        "btnAnt.addEventListener('click',()=>focarResultado(indiceAtual-1));",
        "btnProx.addEventListener('click',()=>focarResultado(indiceAtual+1));",
        "inp.addEventListener('keydown',(ev)=>{if(ev.key==='Enter'){ev.preventDefault();buscar();}});",
        "return wrap;}});",
        "new ControleBusca().addTo(map);",
        "</script></body></html>",
    ]
    return "".join(linhas)

        
def gerar_grafico_indicadores(df: pd.DataFrame, nome_planilha: str):
    ind = calcular_indicadores_planilha(df)
    fig, (ax_status, ax_anos) = plt.subplots(1, 2, figsize=(11.2, 4.3), dpi=140)
    fig.patch.set_facecolor("#0b111e")

    valores_status = [
        ind["comunicando"],
        ind["sem_6h"],
        ind["sem_24h"],
        ind["nunca_transmitiu"],
        ind["sem_equipamentos"],
    ]
    labels_status = [
        STATUS_COMUNICANDO,
        STATUS_SEM_6H,
        STATUS_SEM_24H,
        STATUS_NUNCA,
        STATUS_SEM_EQUIP,
    ]
    
    cores_status = [
        MAPA_CORES_STATUS[STATUS_COMUNICANDO],
        MAPA_CORES_STATUS[STATUS_SEM_6H],
        MAPA_CORES_STATUS[STATUS_SEM_24H],
        MAPA_CORES_STATUS[STATUS_NUNCA],
        MAPA_CORES_STATUS[STATUS_SEM_EQUIP],
    ]
    pares_s = [(l, v, c) for l, v, c in zip(labels_status, valores_status, cores_status) if v > 0]
    ax_status.set_facecolor("#0b111e")
    if pares_s:
        ls, vs, cs = zip(*pares_s)
        total_s = sum(vs)
        wedges_s, _ = ax_status.pie(
            vs,
            colors=cs,
            radius=0.88,
            startangle=135,
            counterclock=False,
            wedgeprops={"width": 0.36, "linewidth": 1.8},
        )
        for w, c in zip(wedges_s, cs):
            w.set_edgecolor("#94a3b8" if c == "#111827" else "#0b111e")
        ax_status.text(0, 0.06, fmt_br(total_s), ha="center", va="center", color="#ffffff", fontsize=12.5, fontweight="bold")
        ax_status.text(0, -0.16, "pontos totais", ha="center", va="center", color="#94a3b8", fontsize=8)
        leg_s = [f"{l}: {fmt_br(v)} ({fmt_pct(v / total_s * 100)})" for l, v in zip(ls, vs)]
        ax_status.legend(
            wedges_s,
            leg_s,
            loc="center left",
            bbox_to_anchor=(0.98, 0.5),
            frameon=False,
            labelcolor="#e2e8f0",
            fontsize=7.3,
        )

    ax_status.set_title("Status Geral (5 Faixas)", color="#f8fafc", fontsize=10.5, fontweight="bold", pad=6)

    cores_anos = ["#38bdf8", "#818cf8", "#a855f7", "#2563eb"]
    pares_a = [(str(a), ind["por_ano"][a]["qtd"], c) for a, c in zip(ANOS_INDICADOR, cores_anos) if ind["por_ano"][a]["qtd"] > 0]
    ax_anos.set_facecolor("#0b111e")
    if pares_a:
        la, va, ca = zip(*pares_a)
        total_a = sum(va)
        wedges_a, _ = ax_anos.pie(
            va,
            colors=ca,
            radius=0.88,
            startangle=135,
            counterclock=False,
            wedgeprops={"width": 0.36, "edgecolor": "#0b111e", "linewidth": 2.0},
        )
        ax_anos.text(0, 0.06, fmt_pct(ind["pct_ultimo_mes"]), ha="center", va="center", color="#38bdf8", fontsize=12, fontweight="bold")
        ax_anos.text(0, -0.16, "no último mês", ha="center", va="center", color="#94a3b8", fontsize=8)
        leg_a = [f"{l}: {fmt_br(v)} ({fmt_pct(v / total_a * 100)})" for l, v in zip(la, va)]
        ax_anos.legend(
            wedges_a,
            leg_a,
            loc="center left",
            bbox_to_anchor=(0.98, 0.5),
            frameon=False,
            labelcolor="#e2e8f0",
            fontsize=8.3,
        )
    ax_anos.set_title("Transmissões por Ano (2023 a 2026)", color="#f8fafc", fontsize=10.5, fontweight="bold", pad=6)

    fig.suptitle(
        f"Indicador Completo — {nome_planilha} ({fmt_br(ind['total'])} registros)",
        color="#ffffff",
        fontsize=11.5,
        fontweight="bold",
        y=0.97,
    )
    fig.subplots_adjust(left=0.02, right=0.73, top=0.84, bottom=0.06, wspace=0.82)
    return fig

def gerar_grafico_indicadores(df: pd.DataFrame, nome_planilha: str):
    ind = calcular_indicadores_planilha(df)
    fig, (ax_status, ax_anos) = plt.subplots(1, 2, figsize=(13.2, 6.6), dpi=160)
    fig.patch.set_facecolor("#0b111e")

    valores_status = [ind["comunicando"], ind["sem_6h"], ind["sem_24h"], ind["nunca_transmitiu"], ind["sem_equipamentos"]]
    labels_status = ["Comunicando", "6h sem comunicar", "Mais de 24h sem comunicar", "Nunca comunicou", "Sem equipamentos"]
    cores_status = [
        MAPA_CORES_STATUS[STATUS_COMUNICANDO],
        MAPA_CORES_STATUS[STATUS_SEM_6H],
        MAPA_CORES_STATUS[STATUS_SEM_24H],
        MAPA_CORES_STATUS[STATUS_NUNCA],
        MAPA_CORES_STATUS[STATUS_SEM_EQUIP],
    ]
    pares_s = [(l, v, c) for l, v, c in zip(labels_status, valores_status, cores_status) if v > 0]
    ax_status.set_facecolor("#0b111e")
    if pares_s:
        ls, vs, cs = zip(*pares_s)
        total_s = sum(vs)
        wedges_s, _ = ax_status.pie(vs, colors=cs, startangle=135, counterclock=False, wedgeprops={"width": 0.42, "linewidth": 2.2})
        for w, c in zip(wedges_s, cs):
            w.set_edgecolor("#94a3b8" if c == "#111827" else "#0b111e")
        ax_status.text(0, 0.05, fmt_br(total_s), ha="center", va="center", color="#ffffff", fontsize=15, fontweight="bold")
        ax_status.text(0, -0.16, "pontos totais", ha="center", va="center", color="#94a3b8", fontsize=8.5)
        leg_s = [f"{l}: {fmt_br(v)} ({fmt_pct(v / total_s * 100)})" for l, v in zip(ls, vs)]
        ax_status.legend(wedges_s, leg_s, loc="upper center", bbox_to_anchor=(0.5, -0.02), frameon=False, labelcolor="#e2e8f0", fontsize=8.6)
    ax_status.set_title("Status Geral da Planilha (5 Faixas)", color="#f8fafc", fontsize=11.5, fontweight="bold", pad=12)

    cores_anos = ["#38bdf8", "#818cf8", "#a855f7", "#2563eb"]
    pares_a = [(str(a), ind["por_ano"][a]["qtd"], c) for a, c in zip(ANOS_INDICADOR, cores_anos) if ind["por_ano"][a]["qtd"] > 0]
    ax_anos.set_facecolor("#0b111e")
    if pares_a:
        la, va, ca = zip(*pares_a)
        total_a = sum(va)
        wedges_a, _ = ax_anos.pie(va, colors=ca, startangle=135, counterclock=False, wedgeprops={"width": 0.42, "edgecolor": "#0b111e", "linewidth": 2.5})
        ax_anos.text(0, 0.06, fmt_pct(ind["pct_ultimo_mes"]), ha="center", va="center", color="#38bdf8", fontsize=14, fontweight="bold")
        ax_anos.text(0, -0.16, "no último mês", ha="center", va="center", color="#94a3b8", fontsize=8.5)
        leg_a = [f"{l}: {fmt_br(v)} ({fmt_pct(v / total_a * 100)})" for l, v in zip(la, va)]
        ax_anos.legend(wedges_a, leg_a, loc="upper center", bbox_to_anchor=(0.5, -0.02), frameon=False, labelcolor="#e2e8f0", fontsize=9)
    ax_anos.set_title("Transmissões por Ano (2023 a 2026)", color="#f8fafc", fontsize=11.5, fontweight="bold", pad=12)

    fig.suptitle(f"Indicador Completo — {nome_planilha} ({fmt_br(ind['total'])} registros)", color="#ffffff", fontsize=13, fontweight="bold", y=0.97)
    fig.tight_layout(rect=[0, 0.08, 1, 0.92])
    return fig

def figura_para_pdf(fig) -> bytes:
    buffer = io.BytesIO()
    fig.savefig(buffer, format="pdf", bbox_inches="tight", facecolor=fig.get_facecolor())
    buffer.seek(0)
    return buffer.getvalue()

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


def limpar_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df.columns = [str(c).strip() for c in df.columns]
    for c in df.columns:
        df[c] = (
            df[c]
            .fillna("")
            .astype(str)
            .str.strip()
            .replace({"nan": "", "None": "", "NaN": "", "<NA>": ""})
        )
    df = df.loc[:, ~(df.columns.str.startswith("Unnamed") & (df == "").all())]
    return limpar_colunas_numero_serie(df)


def ler_arquivo_flexivel(arq) -> pd.DataFrame:
    ext = os.path.splitext(arq.name)[1].lower()
    conteudo = arq.getvalue()

    if ext == ".csv":
        for enc in ("utf-8-sig", "utf-8", "latin1", "cp1252"):
            for sep in (None, ";", ",", "\t"):
                try:
                    texto = conteudo.decode(enc)
                    df = pd.read_csv(
                        io.StringIO(texto),
                        sep=sep,
                        engine="python" if sep is None else "c",
                        dtype=str,
                        keep_default_na=False,
                        index_col=False,
                    )
                    if df.shape[1] >= 1 and not (df.shape[1] == 1 and ";" in str(df.columns[0])):
                        return df
                except Exception:
                    continue
        return pd.read_csv(io.BytesIO(conteudo), dtype=str, keep_default_na=False, index_col=False)

    if ext in EXTENSOES_EXCEL:
        return pd.read_excel(
            io.BytesIO(conteudo),
            sheet_name=0,
            engine=EXTENSOES_EXCEL[ext],
            dtype=str,
            keep_default_na=False,
        )

    raise ValueError(f"Formato não suportado: {arq.name}")


def eh_planilha_tratada(df: pd.DataFrame, nome_arquivo: str) -> bool:
    cols = set(df.columns)
    cols_norm = {_normalizar_nome_coluna(c) for c in cols}
    nome_lower = os.path.basename(nome_arquivo).lower()

    if nome_lower.startswith("atualizado_"):
        return True

    if set(COLUNAS_OFICIAIS).issubset(cols):
        return True

    if ("endereco mac" in cols_norm) and ("rota de cadastro" in cols_norm):
        return True

    sinais_bruta = {"Operação", "Data", "Referência do Local", "Número de Série Anterior"}
    if not (sinais_bruta & cols):
        return True

    return False


def remover_duplicatas_padrao(df: pd.DataFrame) -> pd.DataFrame:
    for col_dup in ["Número de Série Atual", "Plaqueta Atual"]:
        if col_dup in df.columns:
            vazios = df[df[col_dup].astype(str).str.strip() == ""]
            preenchidos = (
                df[df[col_dup].astype(str).str.strip() != ""]
                .drop_duplicates(subset=[col_dup], keep="first")
            )
            df = pd.concat([preenchidos, vazios], ignore_index=True)
    return df


def tratar_planilha(df: pd.DataFrame, nome_arquivo: str = "") -> pd.DataFrame:
    df = limpar_dataframe(df)

    if eh_planilha_tratada(df, nome_arquivo):
        return limpar_colunas_numero_serie(remover_duplicatas_padrao(df))

    if eh_planilha_basesg(nome_arquivo):
        return ajustar_colunas_basesg(df)

    if (
        "Número de Série Atual" in df.columns
        and "Data" in df.columns
        and df["Número de Série Atual"].astype(str).str.contains(r"\d{2}:\d{2}:\d{2}", na=False).any()
    ):
        colunas_originais = list(df.columns)
        idx_data = colunas_originais.index("Data")
        novos_nomes = colunas_originais[:idx_data + 1] + ["Horário"] + colunas_originais[idx_data + 1:-1]
        if len(novos_nomes) == len(df.columns):
            df.columns = novos_nomes

    mapa_colunas = {
        "Referência": "Plaqueta Atual",
        "Referência do Local": "Local da Instalação",
        "Número de Série Anterior": "Número de Série Antigo",
    }
    df = df.rename(columns=mapa_colunas)

    if len(df.columns) >= 12:
        if "Número de Série Antigo" in df.columns and (df["Número de Série Antigo"] == "").all():
            df = df.drop(columns=["Número de Série Antigo"])

    if len(df.columns) >= 13:
        novas_colunas = COLUNAS_OFICIAIS + list(df.columns[13:])
        df.columns = novas_colunas
    else:
        for col in COLUNAS_OFICIAIS:
            if col not in df.columns:
                df[col] = ""
        extras = [c for c in df.columns if c not in COLUNAS_OFICIAIS]
        df = df[COLUNAS_OFICIAIS + extras]

    return limpar_colunas_numero_serie(remover_duplicatas_padrao(df))


if not st.session_state.logado:
    _, col_l, _ = st.columns([1, 1.5, 1])
    with col_l:
        if os.path.exists("logo_grs.png"):
            _, c_img, _ = st.columns([1.2, 1, 1.2])
            c_img.image("logo_grs.png", use_container_width=True)
        st.markdown(
            f'<div class="login-card"><div class="login-title">💡 {TITULO}</div>'
            f'<div class="login-sub">{SUBTITULO}</div></div>',
            unsafe_allow_html=True,
        )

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
    c1.markdown(
        f'<div class="header-int">💡 {TITULO}</div>'
        f'<span style="color:#94a3b8;font-size:13px;"> Relatorio de Indicador e Consulta dos Pontos de telegestão • Conectado: '
        f'<b>{st.session_state.user}</b></span>',
        unsafe_allow_html=True,
    )
    if c2.button("Sair", use_container_width=True):
        st.session_state.logado = False
        st.rerun()
    st.divider()

    with st.expander("➕ Anexar Nova Planilha na Ferramenta", expanded=False):
        arquivos = st.file_uploader(
            "Envie qualquer planilha bruta ou já tratada (.csv, .xlsx, .xlsm, .xls, .xlsb ou .ods):",
            type=EXTENSOES_ACEITAS,
            accept_multiple_files=True,
            key=f"up_{st.session_state.up_key}",
        )
        if arquivos:
            salvos_agora = []
            for arq in arquivos:
                try:
                    df_raw = ler_arquivo_flexivel(arq)
                    nome = nome_base_planilha(arq.name)
                    df_ok = tratar_planilha(df_raw, arq.name)
                    df_ok.to_csv(os.path.join(PASTA, f"{nome}.csv"), index=False, encoding="utf-8-sig")
                    salvar_excel_drive(df_ok, nome_arquivo=f"{nome}.xlsx", sheet_name="Atualizado")
                    registrar_acao_planilha(
                        st.session_state.get("user", ""),
                        "Anexou Nova Planilha",
                        f"{nome}.csv",
                    )
                    salvos_agora.append(f"{nome} ({df_ok.shape[0]} linhas e {df_ok.shape[1]} colunas)")
                except Exception as e:
                    st.error(f"Erro ao ler {arq.name}: {e}")

            if salvos_agora:
                st.success("Tudo certo! Salvo com sucesso: " + " | ".join(salvos_agora))
                st.session_state.up_key += 1
                st.rerun()

    salvos = sorted(
        [f for f in os.listdir(PASTA) if f.endswith(".csv") and not f.startswith("_")],
        key=lambda x: os.path.getmtime(os.path.join(PASTA, x)),
        reverse=True,
    )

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
            st.metric("📄 Última Planilha Salva", f"{f'{registros_atual:,}'.replace(',', '.')} registros")

        cs, cb, cd = st.columns([3, 5, 1])
        sel = cs.selectbox("📁 Planilha selecionada:", salvos, format_func=lambda x: x.replace(".csv", ""))
        busca = cb.text_input(
            "🔍 Pesquisar por Usuário, Número de Série, Plaqueta ou Concentrador:",
            placeholder="Digite e aperte Enter...",
        )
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
        df_completo = limpar_colunas_numero_serie(
            pd.read_csv(caminho_arquivo, dtype=str, keep_default_na=False).fillna("")
        )
        if eh_planilha_basesg(sel):
            df_completo = ajustar_colunas_basesg(df_completo)

        mask = pd.Series(True, index=df_completo.index)
        if busca.strip():
            t = busca.strip().lower()
            mask = mask & df_completo.apply(
                lambda r: r.astype(str).str.lower().str.contains(t, regex=False).any(),
                axis=1,
            )

        filtros_ativos = []
        with st.expander("🎛️ Filtros por Coluna do Quadro", expanded=False):
            colunas_para_filtrar = st.multiselect(
                "Escolha as colunas que deseja filtrar:",
                options=list(df_completo.columns),
                key=f"cols_filtro_{sel}",
                placeholder="Selecione uma ou mais colunas...",
            )
            if colunas_para_filtrar:
                grade_filtros = st.columns(min(3, len(colunas_para_filtrar)))
                for idx_col, col_nome in enumerate(colunas_para_filtrar):
                    slot = grade_filtros[idx_col % len(grade_filtros)]
                    serie_col = df_completo[col_nome].fillna("").astype(str).str.strip()
                    valores_unicos = sorted(serie_col.unique().tolist())
                    rotulo_vazio = "(Vazio)"
                    opcoes = [rotulo_vazio if v == "" else v for v in valores_unicos]

                    if len(opcoes) <= 300:
                        selecionados = slot.multiselect(
                            f"Coluna: {col_nome}",
                            options=opcoes,
                            key=f"fval_{sel}_{col_nome}",
                            placeholder="Todos os valores",
                        )
                        if selecionados:
                            reais = {"" if s == rotulo_vazio else s for s in selecionados}
                            mask = mask & serie_col.isin(reais)
                            filtros_ativos.append(f"{col_nome}: {len(selecionados)}")
                    else:
                        termo_col = slot.text_input(
                            f"Filtrar texto em {col_nome} ({fmt_br(len(opcoes))} valores):",
                            key=f"ftxt_{sel}_{col_nome}",
                            placeholder="Contém...",
                        )
                        if termo_col.strip():
                            mask = mask & serie_col.str.lower().str.contains(termo_col.strip().lower(), regex=False)
                            filtros_ativos.append(f"{col_nome} ~ '{termo_col.strip()}'")

        df_show = limpar_colunas_numero_serie(df_completo[mask].copy())
        tem_filtro = bool(busca.strip() or filtros_ativos)
        sufixo_filtro = f" • Filtros ativos: {', '.join(filtros_ativos)}" if filtros_ativos else ""

        st.caption(
            f"📋 Exibindo **{fmt_br(len(df_show))}** de **{fmt_br(len(df_completo))}** registros "
            f"({len(df_show.columns)} colunas){sufixo_filtro} • "
            f"*Clique duplo para editar ou use o '+' no final da tabela para incluir:*"
        )

        altura_tabela = min(520, max(180, (len(df_show) + 2) * 38))
        chave_editor = f"editor_{sel}_{busca}_{'|'.join(filtros_ativos)}"

        df_editado = st.data_editor(
            df_show,
            num_rows="dynamic",
            use_container_width=True,
            height=altura_tabela,
            hide_index=True,
            key=chave_editor,
            column_config={
                "Numero de serie": st.column_config.TextColumn(width=130),
                "Serial de cadastro": st.column_config.TextColumn(width=140),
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
            },
        )
        df_editado = limpar_colunas_numero_serie(df_editado)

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
                f"atualizado_{sel.replace('.csv', '')}.xlsx",
                use_container_width=True,
            )
        with col_salvar:
            if st.button("Salvar Edição", use_container_width=True, type="primary"):
                _df_limpo = limpar_colunas_numero_serie(df_editado.fillna("").astype(str))
                if tem_filtro:
                    _df_final = pd.concat([df_completo[~mask].copy(), _df_limpo], ignore_index=True)
                else:
                    _df_final = _df_limpo
                _df_final = limpar_colunas_numero_serie(_df_final)
                _df_final.to_csv(caminho_arquivo, index=False, encoding="utf-8-sig")
                _resumo = f"Planilha {sel} atualizada ({len(_df_final)} registros)"
                registrar_acao_planilha(st.session_state.get("user", ""), _resumo, sel)
                _base = nome_base_planilha(sel)
                if eh_planilha_basesg(_base):
                    with st.spinner(f"Enviando {_base}.xlsx para o Google Drive..."):
                        salvar_excel_drive(
                            ajustar_colunas_basesg(_df_final),
                            nome_arquivo=f"{_base}.xlsx",
                            sheet_name="Atualizado",
                        )
                    st.toast(f"{_base}.xlsx salva no Google Drive!")
                else:
                    salvar_excel_drive(_df_final, nome_arquivo=f"{_base}.xlsx", sheet_name="Atualizado")
                st.toast("Alterações salvas com sucesso!")
                st.rerun()

        df_planilha_inteira = (
            limpar_colunas_numero_serie(pd.concat([df_completo[~mask].copy(), df_editado], ignore_index=True))
            if tem_filtro
            else df_editado
        )
        indicadores = calcular_indicadores_planilha(df_planilha_inteira)

        st.divider()
        nome_exibicao = sel.replace(".csv", "")
        st.subheader(f"📊Indicadores de Transmissão ({fmt_br(indicadores['total'])} registros)")

        ci1, ci2, ci3, ci4 = st.columns(4)
        with ci1.container(border=True):
            st.metric("🚫 Nunca transmitiu", fmt_br(indicadores["nunca_transmitiu"]))
        with ci2.container(border=True):
            st.metric("⚠️ Sem equipamentos", fmt_br(indicadores["sem_equipamentos"]))
        with ci3.container(border=True):
            st.metric("🕒 Última transmissão", indicadores["ultima_transmissao"])
        with ci4.container(border=True):
            st.metric(
                "📈 Último mês (30 dias)",
                fmt_pct(indicadores["pct_ultimo_mes"]),
                f"{fmt_br(indicadores['qtd_ultimo_mes'])} reg.",
            )

        if indicadores["transmissoes_anteriores"]:
            st.caption(
                "**Datas e horários das transmissões anteriores:** "
                + " • ".join(indicadores["transmissoes_anteriores"])
            )
        else:
            st.caption("**Datas e horários das transmissões anteriores:** Sem transmissões anteriores")

        cols_ano = st.columns(len(ANOS_INDICADOR))
        for col_card, ano in zip(cols_ano, ANOS_INDICADOR):
            dados_ano = indicadores["por_ano"][ano]
            with col_card.container(border=True):
                st.metric(
                    f"📅 Ano {ano}",
                    f"{fmt_br(dados_ano['qtd'])} reg.",
                    fmt_pct(dados_ano["pct"]),
                )
                st.caption(
                    f"Última: **{dados_ano['ultima']}**\n\n"
                    f"Primeira: **{dados_ano['primeira']}**"
                )

        fig_indicadores = gerar_grafico_indicadores(df_planilha_inteira, nome_exibicao)
        st.pyplot(fig_indicadores, use_container_width=True)
        pdf_bytes = figura_para_pdf(fig_indicadores)
        plt.close(fig_indicadores)

        _, col_pdf = st.columns([6, 2])
        with col_pdf:
            st.download_button(
                "📄 Baixar Gráfico em PDF",
                data=pdf_bytes,
                file_name=f"indicadores_{nome_exibicao}.pdf",
                mime="application/pdf",
                use_container_width=True,
            )

        with st.expander(
            f"📆 Detalhamento diário do último mês ({indicadores['periodo_ultimo_mes']})",
            expanded=True,
        ):
            if not indicadores["df_ultimo_mes"].empty:
                st.dataframe(indicadores["df_ultimo_mes"], use_container_width=True, hide_index=True)
            else:
                st.info("Nenhuma transmissão encontrada no período do último mês.")

        st.divider()
        st.subheader("🗺️ Mapa de Pontos Geolocalizados")
        pontos_mapa = extrair_pontos_mapa(df_planilha_inteira)
        if sel != "Gerencial_de_Instalações":
            df_gerencial = None
            # Busca a planilha Gerencial_de_Instalações no dicionário de abas em memória
            for _nome_var in ("planilhas", "abas", "dfs", "dados_planilhas"):
                _obj = globals().get(_nome_var)
                if isinstance(_obj, dict) and "Gerencial_de_Instalações" in _obj:
                    df_gerencial = _obj["Gerencial_de_Instalações"]
                    break
        
            if df_gerencial is not None and not df_gerencial.empty:
                pontos_gerencial = extrair_pontos_mapa(df_gerencial)
            if "pontos_gerencial" in locals() and pontos_gerencial is not None and not pontos_gerencial.empty:
                pg_validos = pontos_gerencial.copy()
                pg_validos["_serial_chave"] = pg_validos["serial"].fillna("").astype(str).str.strip()
                pg_lookup = (
                    pg_validos[pg_validos["_serial_chave"] != ""]
                    .drop_duplicates(subset=["_serial_chave"], keep="first")
                    .set_index("_serial_chave")
                )
            
                pontos_mapa["_serial_chave"] = pontos_mapa["serial"].fillna("").astype(str).str.strip()
                for _col_extra in ("potencia", "logradouro", "bairro"):
                    if _col_extra not in pontos_mapa.columns:
                        pontos_mapa[_col_extra] = ""
                    _vazio = pontos_mapa[_col_extra].fillna("").astype(str).str.strip().isin(["", "-"])
                    pontos_mapa.loc[_vazio, _col_extra] = (
                        pontos_mapa.loc[_vazio, "_serial_chave"]
                        .map(pg_lookup[_col_extra])
                        .fillna("")
                    )
                pontos_mapa = pontos_mapa.drop(columns=["_serial_chave"])
            
                pontos_mapa = pd.concat(
                    [pontos_mapa, pontos_gerencial],
                    ignore_index=True,
                ).drop_duplicates(subset=["referencia", "serial", "lat", "lon"], keep="first")
    
    
        if pontos_mapa.empty:
            st.info("Esta planilha não possui colunas válidas de Latitude e Longitude para exibir no mapa.")
        else:
            cm_busca, cm_status, cm_ano = st.columns([5, 3, 2])
            pesquisa_mapa = cm_busca.text_input(
                "🔎 Pesquisar no mapa (Referência, Serial, Rota, Data, Coordenada, Logradouro, Bairro ou Rede):",
                placeholder="Ex.: 292465, 2608568934917, Rede 95...",
                key=f"busca_mapa_{sel}",
            )
            filtro_status = cm_status.selectbox(
                "Filtrar status no mapa:",
                [
                    "Todos",
                    STATUS_COMUNICANDO,
                    STATUS_SEM_6H,
                    STATUS_SEM_24H,
                    STATUS_NUNCA,
                    STATUS_SEM_EQUIP,
                ],
                key=f"status_mapa_{sel}",
            )
            anos_disponiveis = (
                ["Todos"]
                + sorted(
                    [a for a in pontos_mapa["ano"].unique().tolist() if a != "Sem data"],
                    reverse=True,
                )
                + (["Sem data"] if "Sem data" in pontos_mapa["ano"].values else [])
            )
            filtro_ano_mapa = cm_ano.selectbox("Ano:", anos_disponiveis, key=f"ano_mapa_{sel}")
        
            pontos_filtrados = pontos_mapa.copy()
            if filtro_status != "Todos":
                pontos_filtrados = pontos_filtrados[pontos_filtrados["status"] == filtro_status]
            if filtro_ano_mapa != "Todos":
                pontos_filtrados = pontos_filtrados[pontos_filtrados["ano"] == filtro_ano_mapa]
            if pesquisa_mapa.strip():
                termo = pesquisa_mapa.strip().lower()
                mask_mapa = (
                    pontos_filtrados["referencia"].str.lower().str.contains(termo, regex=False)
                    | pontos_filtrados["serial"].str.lower().str.contains(termo, regex=False)
                    | pontos_filtrados["rota"].str.lower().str.contains(termo, regex=False)
                    | pontos_filtrados["ultima_data"].str.lower().str.contains(termo, regex=False)
                    | pontos_filtrados["ano"].str.lower().str.contains(termo, regex=False)
                    | pontos_filtrados["potencia"].fillna("").astype(str).str.lower().str.contains(termo, regex=False)
                    | pontos_filtrados["logradouro"].fillna("").astype(str).str.lower().str.contains(termo, regex=False)
                    | pontos_filtrados["bairro"].fillna("").astype(str).str.lower().str.contains(termo, regex=False)
                    | pontos_filtrados["dia_mes"].str.lower().str.contains(termo, regex=False)
                    | pontos_filtrados["lat"].astype(str).str.contains(termo, regex=False)
                    | pontos_filtrados["lon"].astype(str).str.contains(termo, regex=False)
                )
                pontos_filtrados = pontos_filtrados[mask_mapa]
        
            st.caption(
                f"Exibindo **{fmt_br(len(pontos_filtrados))}** ponto(s) geolocalizado(s) • "
                f"🟢 Comunicando <=48h • 🔵 <=6h sem comunicar • 🟣 >=24h sem comunicar • "
                f"🔴 Nunca comunicou • ⚫ Sem equipamentos"
            )
            
            with st.expander(
                "📅 Detalhamento completo por ano (2023 a 2026) e todos os dias do mês",
                expanded=False,
            ):
                df_det = indicadores["df_paradas_ano_dia"].copy()
                cd1, cd2 = st.columns(2)
                ano_det = cd1.selectbox(
                    "Ano do detalhamento:",
                    ["Todos", "2026", "2025", "2024", "2023", "Sem data"],
                    key=f"det_ano_{sel}",
                )
                meses_det = ["Todos"] + [f"{m:02d}" for m in range(1, 13)]
                mes_det = cd2.selectbox(
                    "Mês (01 a 12):",
                    meses_det,
                    key=f"det_mes_{sel}",
                )
                if ano_det != "Todos":
                    df_det = df_det[df_det["Ano"] == ano_det]

                cols_soma = [
                    "Comunicando 48h",
                    "Pararam 6h",
                    "Pararam 24h",
                    "Mais de 48h",
                    "Nunca comunicou",
                    "Sem equipamentos",
                    "Total do dia",
                ]

                anos_resumo = (
                    ["2026", "2025", "2024", "2023"]
                    if ano_det == "Todos"
                    else ([ano_det] if ano_det in {"2026", "2025", "2024", "2023"} else [])
                )
                if anos_resumo:
                    grade_meses = pd.DataFrame([
                        {"Ano": a, "Mês": f"{m:02d}/{a}", "ordem_mes": m}
                        for a in anos_resumo
                        for m in range(1, 13)
                    ])
                    agrup_mes = (
                        df_det[df_det["Ano"].isin(anos_resumo)]
                        .groupby(["Ano", "Mês"], as_index=False)[cols_soma]
                        .sum()
                    )
                    resumo_mensal = grade_meses.merge(agrup_mes, on=["Ano", "Mês"], how="left")
                    for col_s in cols_soma:
                        resumo_mensal[col_s] = resumo_mensal[col_s].fillna(0).astype(int)
                    resumo_mensal = (
                        resumo_mensal.sort_values(by=["Ano", "ordem_mes"], ascending=[False, True])
                        .drop(columns=["ordem_mes"])
                        .reset_index(drop=True)
                    )
                    resumo_mensal["% Comunicando"] = [
                        fmt_pct((c / t * 100.0) if t > 0 else 0.0)
                        for c, t in zip(resumo_mensal["Comunicando 48h"], resumo_mensal["Total do dia"])
                    ]
                    total_mensal = {"Ano": "TOTAL", "Mês": f"{len(resumo_mensal)} mês(es)"}
                    for col_s in cols_soma:
                        total_mensal[col_s] = int(resumo_mensal[col_s].sum())
                    total_mensal["% Comunicando"] = fmt_pct(
                        (total_mensal["Comunicando 48h"] / total_mensal["Total do dia"] * 100.0)
                        if total_mensal["Total do dia"] > 0
                        else 0.0
                    )
                    resumo_mensal = pd.concat(
                        [resumo_mensal, pd.DataFrame([total_mensal])[resumo_mensal.columns]],
                        ignore_index=True,
                    )
                    st.markdown("**Resumo mensal consolidado (12 meses por ano)**")
                    st.dataframe(resumo_mensal, use_container_width=True, hide_index=True)

                if mes_det != "Todos":
                    df_det = df_det[df_det["Dia/Mês"].str.endswith(f"/{mes_det}")]

                linha_total = {
                    "Ano": "TOTAL",
                    "Mês": mes_det if mes_det != "Todos" else "Todos",
                    "Dia/Mês": f"{len(df_det)} dia(s)",
                    "Pontos": "",
                }
                for col_s in cols_soma:
                    linha_total[col_s] = int(df_det[col_s].sum()) if not df_det.empty else 0

                df_det_com_total = pd.concat(
                    [df_det, pd.DataFrame([linha_total])[df_det.columns]],
                    ignore_index=True,
                )
                st.markdown("**Detalhamento diário**")
                st.dataframe(df_det_com_total, use_container_width=True, hide_index=True)
                buf_det = io.BytesIO()
                with pd.ExcelWriter(buf_det, engine="openpyxl") as writer:
                    df_det_com_total.to_excel(writer, index=False, sheet_name="Detalhamento")
                _, col_dl_det = st.columns([6, 2])
                with col_dl_det:
                    st.download_button(
                        "📥 Baixar detalhamento filtrado (.xlsx)",
                        data=buf_det.getvalue(),
                        file_name=f"detalhamento_{ano_det}_{mes_det}.xlsx",
                        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        use_container_width=True,
                        key=f"dl_det_{sel}",
                    )


            if pontos_filtrados.empty:
                st.warning("Nenhum ponto encontrado no mapa para o filtro informado.")
            else:
                gmaps_key = st.secrets.get("google_maps", {}).get("api_key", "")
                if gmaps_key:
                    components.html(
                        renderizar_google_maps_html(pontos_filtrados, ""),
                        height=460,
                    )
                else:
                    st.warning("Chave `[google_maps] api_key` não encontrada nos Secrets do Streamlit.")
    if pesquisa_mapa.strip():
        cols_mapa_export = [
            c
            for c in [
                "referencia",
                "serial",
                "potencia",
                "status",
                "ultima_data",
                "rota",
                "logradouro",
                "bairro",
                "lat",
                "lon",
            ]
    if c in pontos_filtrados.columns
        ]
        df_mapa_export = (
            pontos_filtrados[cols_mapa_export]
            .rename(
                columns={
                    "referencia": "Referência",
                    "serial": "Serial",
                    "potencia": "Potência",
                    "status": "Status",
                    "ultima_data": "Data",
                    "rota": "Rota",
                    "logradouro": "Logradouro",
                    "bairro": "Bairro",
                    "lat": "Latitude",
                    "lon": "Longitude",
                }
            )
        )
        st.dataframe(df_mapa_export, use_container_width=True, hide_index=True)
        import io
        from datetime import datetime
        
        _slug_busca = re.sub(
        r"[^a-zA-Z0-9À-ÿ]+", "_", pesquisa_mapa.strip()
        ).strip("_")
        _data_hoje = datetime.now().strftime("%Y-%m-%d")
        _nome_arquivo = (
        f"pontos_{_slug_busca}_{_data_hoje}.xlsx"
        if _slug_busca
        else f"pontos_mapa_filtrados_{_data_hoje}.xlsx"
        )
        
        _buffer_xlsx = io.BytesIO()
        df_mapa_export.to_excel(_buffer_xlsx, index=False, engine="openpyxl")
        _, _col_btn_dl = st.columns([4, 1])
        with _col_btn_dl:
            st.download_button(
            label="Baixar planilha (.xlsx)",
            data=_buffer_xlsx.getvalue(),
            file_name=_nome_arquivo,
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            use_container_width=True,
        )

    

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
