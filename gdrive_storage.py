import base64
import io
import os
import pandas as pd
import streamlit as st
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseDownload, MediaIoBaseUpload

SCOPES = [base64.b64decode("aHR0cHM6Ly93d3cuZ29vZ2xlYXBpcy5jb20vYXV0aC9kcml2ZQ==").decode()]
XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _get_drive_service():
    cfg = st.secrets["gdrive_oauth"]
    creds = Credentials(
        token=None,
        refresh_token=cfg["refresh_token"],
        token_uri=cfg["token_uri"],
        client_id=cfg["client_id"],
        client_secret=cfg["client_secret"],
        scopes=SCOPES,
    )
    return build("drive", "v3", credentials=creds, cache_discovery=False)


def _buscar_id_arquivo(service, nome_arquivo: str, folder_id: str) -> str | None:
    nome_escapado = nome_arquivo.replace("'", "\\'")
    query = (
        f"name = '{nome_escapado}' "
        f"and '{folder_id}' in parents "
        f"and trashed = false"
    )
    res = (
        service.files()
        .list(
            q=query,
            fields="files(id, name)",
            pageSize=1,
            supportsAllDrives=True,
            includeItemsFromAllDrives=True,
        )
        .execute()
    )
    arquivos = res.get("files", [])
    return arquivos[0]["id"] if arquivos else None


def ler_excel_drive(
    nome_arquivo: str,
    sheet_name: str | int = 0,
    folder_id: str | None = None,
) -> pd.DataFrame:
    service = _get_drive_service()
    pasta = folder_id or st.secrets["gdrive_folder_id"]
    file_id = _buscar_id_arquivo(service, nome_arquivo, pasta)
    if not file_id:
        raise FileNotFoundError(f"Arquivo '{nome_arquivo}' nao encontrado na pasta do Drive.")

    request = service.files().get_media(fileId=file_id, supportsAllDrives=True)
    buffer = io.BytesIO()
    downloader = MediaIoBaseDownload(buffer, request)
    done = False
    while not done:
        _, done = downloader.next_chunk()

    buffer.seek(0)
    return pd.read_excel(
        buffer,
        sheet_name=sheet_name,
        engine="openpyxl",
        dtype=str,
        keep_default_na=False,
    )


def salvar_excel_drive(
    df: pd.DataFrame,
    nome_arquivo: str,
    sheet_name: str = "Sheet1",
    folder_id: str | None = None,
) -> None:
    service = _get_drive_service()
    pasta = folder_id or st.secrets["gdrive_folder_id"]

    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name=sheet_name)
    buffer.seek(0)

    media = MediaIoBaseUpload(buffer, mimetype=XLSX_MIME, resumable=True)
    file_id = _buscar_id_arquivo(service, nome_arquivo, pasta)

    if file_id:
        service.files().update(
            fileId=file_id,
            media_body=media,
            supportsAllDrives=True,
        ).execute()
    else:
        service.files().create(
            body={"name": nome_arquivo, "parents": [pasta]},
            media_body=media,
            fields="id",
            supportsAllDrives=True,
        ).execute()


def sincronizar_drive_para_local(pasta_local: str, folder_id: str | None = None) -> int:
    os.makedirs(pasta_local, exist_ok=True)
    service = _get_drive_service()
    pasta = folder_id or st.secrets["gdrive_folder_id"]

    query = f"'{pasta}' in parents and trashed = false"
    arquivos = []
    page_token = None
    while True:
        res = (
            service.files()
            .list(
                q=query,
                fields="nextPageToken, files(id, name)",
                pageSize=100,
                pageToken=page_token,
                supportsAllDrives=True,
                includeItemsFromAllDrives=True,
            )
            .execute()
        )
        arquivos.extend(res.get("files", []))
        page_token = res.get("nextPageToken")
        if not page_token:
            break

    baixados = 0
    for arq in arquivos:
        nome = arq["name"]
        if not nome.lower().endswith(".xlsx"):
            continue
        destino_csv = os.path.join(pasta_local, nome[:-5] + ".csv")
        if os.path.exists(destino_csv):
            continue

        req = service.files().get_media(fileId=arq["id"], supportsAllDrives=True)
        buf = io.BytesIO()
        downloader = MediaIoBaseDownload(buf, req)
        done = False
        while not done:
            _, done = downloader.next_chunk()
        buf.seek(0)
        pd.read_excel(
            buf,
            engine="openpyxl",
            dtype=str,
            keep_default_na=False,
        ).to_csv(destino_csv, index=False, encoding="utf-8-sig")
        baixados += 1
    return baixados
