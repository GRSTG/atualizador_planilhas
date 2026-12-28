    import io
    import json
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
    GOOGLE_MAPS_API_KEY = st.secrets.get("google_maps", {}).get("api_key", "")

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

    CORES_STATUS = {
        "Comunicando": "#28A745",                # Verde (<= 6h)
        "6h sem comunicar": "#007BFF",           # Azul (> 6h e <= 24h)
        "Mais de 24h sem comunicar": "#9B59B6",  # Lilás (> 24h)
        "Nunca transmitiu": "#FF0000",           # Vermelho
        "Sem equipamentos": "#000000",           # Preto
    }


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
