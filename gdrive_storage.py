import io
import pandas as pd
import streamlit as st
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseDownload, MediaIoBaseUpload

import base64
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
    return pd.read_excel(buffer, sheet_name=sheet_name, engine="openpyxl")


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
