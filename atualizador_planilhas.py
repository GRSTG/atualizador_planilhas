import argparse
import csv
import json
import re
import unicodedata
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from string import Template

FUSO_MANAUS = timezone(timedelta(hours=-4))

STATUS_META = [
    {
        "key": "sem_equipamento",
        "label": "Sem equipamento",
        "color": "#111827",
        "text_color": "#FFFFFF",
    },
    {
        "key": "nunca_comunicou",
        "label": "Nunca comunicou",
        "color": "#DC2626",
        "text_color": "#FFFFFF",
    },
    {
        "key": "mais_24h",
        "label": "Mais de 24h sem comunicar",
        "color": "#A855F7",
        "text_color": "#FFFFFF",
    },
    {
        "key": "entre_6h_24h",
        "label": "6h a 24h sem comunicar",
        "color": "#2563EB",
        "text_color": "#FFFFFF",
    },
    {
        "key": "comunicando",
        "label": "Comunicando (< 6h)",
        "color": "#16A34A",
        "text_color": "#FFFFFF",
    },
]

META_BY_KEY = {item["key"]: item for item in STATUS_META}

ALIASES_COLUNAS = {
    "referencia": ["referencia", "plaqueta atual", "local da instalacao", "nome", "id"],
    "serial": ["serial de cadastro", "numero de serie", "numero de serie atual", "numero serial", "serial"],
    "data_geracao": ["data geracao", "data recebimento", "ultima transmissao", "ultima_transmissao", "data de transmissao", "data"],
    "latitude": ["latitude", "lat"],
    "longitude": ["longitude", "long", "lon", "lng"],
    "rota_cadastro_ns": ["rota de cadastro (ns)"],
    "rota_cadastro_ref": ["rota de cadastro (ref)", "rota de cadastro", "concentrador"],
    "rota_comunicacao_ns": ["rota de comunicacao (ns)"],
    "rota_comunicacao_ref": ["rota de comunicacao (ref)"],
    "data_cadastro": ["data de instalacao", "data cadastro", "data_cadastro"],
}


def normalizar_chave(nome):
    texto = unicodedata.normalize("NFKD", str(nome or "").strip())
    texto = "".join(ch for ch in texto if not unicodedata.combining(ch))
    return " ".join(texto.lower().split())


def limpar_serial(valor):
    if valor is None:
        return ""
    texto = str(valor).strip()
    if not texto or texto.lower() in {"nan", "none", "null", "<na>"}:
        return ""
    return re.sub(r"[.,]0+$", "", texto)


def buscar_campo(registro, campo_logico):
    mapa = {normalizar_chave(k): v for k, v in registro.items()}
    for candidato in ALIASES_COLUNAS.get(campo_logico, [campo_logico]):
        if candidato in mapa:
            return mapa[candidato]
    return None


def converter_coord(valor, limite):
    if valor is None:
        return None
    texto = str(valor).strip().replace(",", ".")
    if not texto:
        return None
    try:
        num = float(texto)
    except ValueError:
        return None
    if num == 0 or abs(num) > limite:
        return None
    return num


def parse_data_hora(valor):
    if valor is None:
        return None
    texto = str(valor).strip()
    if not texto:
        return None
    baixo = texto.lower()
    if baixo in {"null", "none", "nan"} or "nunca transmit" in baixo:
        return None

    texto_limpo = re.sub(r"\s*\([^)]*\)", "", texto).strip()
    for fmt in (
        "%d/%m/%Y %H:%M:%S",
        "%d/%m/%Y %H:%M",
        "%d/%m/%Y",
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%Y-%m-%d",
    ):
        try:
            dt = datetime.strptime(texto_limpo, fmt)
            return dt.replace(tzinfo=FUSO_MANAUS)
        except ValueError:
            continue

    iso = texto_limpo[:-1] + "+00:00" if texto_limpo.endswith("Z") else texto_limpo
    try:
        dt = datetime.fromisoformat(iso)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=FUSO_MANAUS)
        return dt.astimezone(FUSO_MANAUS)
    except ValueError:
        return None


def formatar_duracao(horas):
    if horas is None:
        return "Sem registro de transmissao"
    total_minutos = max(0, int(round(horas * 60)))
    dias, rem_minutos = divmod(total_minutos, 1440)
    hrs, mins = divmod(rem_minutos, 60)
    if days_val := dias:
        return f"{days_val}d {hrs}h {mins}min"
    return f"{hrs}h {mins}min"


def classificar_registro(registro, idx, reference_dt):
    lat = converter_coord(buscar_campo(registro, "latitude"), 90.0)
    lon = converter_coord(buscar_campo(registro, "longitude"), 180.0)
    if lat is None or lon is None:
        return None

    serial = limpar_serial(buscar_campo(registro, "serial"))
    referencia = str(buscar_campo(registro, "referencia") or "").strip()
    rota_cad_ref = str(buscar_campo(registro, "rota_cadastro_ref") or "").strip()
    rota_cad_ns = limpar_serial(buscar_campo(registro, "rota_cadastro_ns"))
    rota_com_ref = str(buscar_campo(registro, "rota_comunicacao_ref") or "").strip()
    rota_com_ns = limpar_serial(buscar_campo(registro, "rota_comunicacao_ns"))

    bruto_tx = str(buscar_campo(registro, "data_geracao") or "").strip()
    dt_tx = parse_data_hora(bruto_tx)
    dt_cad = parse_data_hora(buscar_campo(registro, "data_cadastro"))

    possui_equip = serial != ""
    diff_hours = None
    if dt_tx is not None:
        diff_hours = (reference_dt - dt_tx).total_seconds() / 3600.0

    if not possui_equip:
        status_key = "sem_equipamento"
    elif "nunca transmit" in bruto_tx.lower() or dt_tx is None:
        status_key = "nunca_comunicou"
    elif diff_hours > 24.0:
        status_key = "mais_24h"
    elif diff_hours >= 6.0:
        status_key = "entre_6h_24h"
    else:
        status_key = "comunicando"

    meta = META_BY_KEY[status_key]
    data_ref = dt_tx or dt_cad
    ano_label = str(data_ref.year) if data_ref else "Sem registro de transmissao"
    mes_label = f"{data_ref.month:02d}" if data_ref else "Sem mes"
    dia_label = f"{data_ref.day:02d}" if data_ref else "Sem dia"

    identificador = referencia or serial or f"PT-{idx + 1:05d}"
    nome_exibicao = rota_cad_ref or rota_com_ref or (f"Serial {serial}" if serial else "Sem equipamento")

    return {
        "uid": f"{idx}_{identificador}",
        "id": identificador,
        "serial": serial or "Sem equipamento",
        "nome": nome_exibicao,
        "rota_cadastro_ns": rota_cad_ns,
        "rota_cadastro_ref": rota_cad_ref,
        "rota_comunicacao_ns": rota_com_ns,
        "rota_comunicacao_ref": rota_com_ref,
        "latitude": lat,
        "longitude": lon,
        "possui_equipamento": possui_equip,
        "status_key": status_key,
        "status_label": meta["label"],
        "color": meta["color"],
        "text_color": meta["text_color"],
        "ultima_transmissao": dt_tx.isoformat() if dt_tx else None,
        "ultima_transmissao_fmt": (
            dt_tx.strftime("%d/%m/%Y %H:%M")
            if dt_tx
            else "nunca transmitiu"
        ),
        "tempo_sem_comunicar": formatar_duracao(diff_hours),
        "horas_sem_comunicar": round(diff_hours, 2) if diff_hours is not None else None,
        "ano": ano_label,
        "mes": mes_label,
        "dia_mes": dia_label,
    }


def dados_exemplo_tela_hoje():
    return [
        {
            "Referencia": "205810-A",
            "Serial de cadastro": "210549112224",
            "Data geracao": "28/12/2026 17:47",
            "Data recebimento": "28/12/2026 17:47",
            "Latitude": "-3,046463",
            "Longitude": "-60,011661",
            "Rota de cadastro (NS)": "2103461128501.0",
            "Rota de cadastro (REF)": "Rede 10 - 205810",
            "Rota de comunicacao (NS)": "2103461128501.0",
            "Rota de comunicacao (REF)": "Rede 10 - 205810",
        },
        {
            "Referencia": "219493-B",
            "Serial de cadastro": "2119496180104",
            "Data geracao": "28/12/2026 17:26",
            "Data recebimento": "28/12/2026 17:26",
            "Latitude": "-3,036314",
            "Longitude": "-59,99006",
            "Rota de cadastro (NS)": "2139461284252.0",
            "Rota de cadastro (REF)": "Rede 167 - 219493",
            "Rota de comunicacao (NS)": "2327531505278.0",
            "Rota de comunicacao (REF)": "Rede 94 - 235604",
        },
        {
            "Referencia": "204174-C",
            "Serial de cadastro": "2101496085031",
            "Data geracao": "28/12/2026 17:08",
            "Data recebimento": "28/12/2026 17:08",
            "Latitude": "-3,038044664681989",
            "Longitude": "-60,00234762883608",
            "Rota de cadastro (NS)": "2615574943511.0",
            "Rota de cadastro (REF)": "Rede 02 - 204174",
            "Rota de comunicacao (NS)": "2615574943511.0",
            "Rota de comunicacao (REF)": "Rede 02 - 204174",
        },
        {
            "Referencia": "310478-D",
            "Serial de cadastro": "2105491112375",
            "Data geracao": "28/12/2026 17:24",
            "Data recebimento": "28/12/2026 17:24",
            "Latitude": "-3,053637",
            "Longitude": "-60,015171",
            "Rota de cadastro (NS)": "2015451057172.0",
            "Rota de cadastro (REF)": "Rede 09 - 310478",
            "Rota de comunicacao (NS)": "2015451057172.0",
            "Rota de comunicacao (REF)": "Rede 09 - 310478",
        },
        {
            "Referencia": "204174-E",
            "Serial de cadastro": "2101496085157",
            "Data geracao": "28/12/2026 17:06",
            "Data recebimento": "28/12/2026 17:07",
            "Latitude": "-3,0366",
            "Longitude": "-60,000371",
            "Rota de cadastro (NS)": "2615574943511.0",
            "Rota de cadastro (REF)": "Rede 02 - 204174",
            "Rota de comunicacao (NS)": "2615574943511.0",
            "Rota de comunicacao (REF)": "Rede 02 - 204174",
        },
        {
            "Referencia": "205810-F",
            "Serial de cadastro": "2101496086094",
            "Data geracao": "28/12/2026 17:46",
            "Data recebimento": "28/12/2026 17:46",
            "Latitude": "-3,049613",
            "Longitude": "-60,009057",
            "Rota de cadastro (NS)": "2103461128501.0",
            "Rota de cadastro (REF)": "Rede 10 - 205810",
            "Rota de comunicacao (NS)": "2103461128501.0",
            "Rota de comunicacao (REF)": "Rede 10 - 205810",
        },
        {
            "Referencia": "204174-NUNCA",
            "Serial de cadastro": "2101496085103",
            "Data geracao": "nunca transmitiu",
            "Data recebimento": "",
            "Latitude": "-3,039766",
            "Longitude": "-59,997116",
            "Rota de cadastro (NS)": "2615574943511.0",
            "Rota de cadastro (REF)": "Rede 02 - 204174",
            "Rota de comunicacao (NS)": "",
            "Rota de comunicacao (REF)": "",
        },
        {
            "Referencia": "310478-G",
            "Serial de cadastro": "2105491112328",
            "Data geracao": "28/12/2026 17:00",
            "Data recebimento": "28/12/2026 17:03",
            "Latitude": "-3,050807",
            "Longitude": "-60,014556",
            "Rota de cadastro (NS)": "2015451057172.0",
            "Rota de cadastro (REF)": "Rede 09 - 310478",
            "Rota de comunicacao (NS)": "2015451057172.0",
            "Rota de comunicacao (REF)": "Rede 09 - 310478",
        },
        {
            "Referencia": "205810-H",
            "Serial de cadastro": "2101496085967",
            "Data geracao": "28/12/2026 17:29",
            "Data recebimento": "28/12/2026 17:29",
            "Latitude": "-3,050088",
            "Longitude": "-60,008857",
            "Rota de cadastro (NS)": "2103461128501.0",
            "Rota de cadastro (REF)": "Rede 10 - 205810",
            "Rota de comunicacao (NS)": "2103461128501.0",
            "Rota de comunicacao (REF)": "Rede 10 - 205810",
        },
        {
            "Referencia": "TESTE-6H",
            "Serial de cadastro": "2105491199001",
            "Data geracao": "28/12/2026 11:30",
            "Data recebimento": "28/12/2026 11:30",
            "Latitude": "-3,042500",
            "Longitude": "-60,005100",
            "Rota de cadastro (NS)": "2103461128501.0",
            "Rota de cadastro (REF)": "Rede 10 - 205810",
            "Rota de comunicacao (NS)": "2103461128501.0",
            "Rota de comunicacao (REF)": "Rede 10 - 205810",
        },
        {
            "Referencia": "TESTE-24H",
            "Serial de cadastro": "2105491199002",
            "Data geracao": "26/12/2026 15:10",
            "Data recebimento": "26/12/2026 15:10",
            "Latitude": "-3,031200",
            "Longitude": "-60,019800",
            "Rota de cadastro (NS)": "2015451057172.0",
            "Rota de cadastro (REF)": "Rede 09 - 310478",
            "Rota de comunicacao (NS)": "2015451057172.0",
            "Rota de comunicacao (REF)": "Rede 09 - 310478",
        },
        {
            "Referencia": "TESTE-SEM-EQUIP",
            "Serial de cadastro": "",
            "Data geracao": "",
            "Data recebimento": "",
            "Latitude": "-3,048900",
            "Longitude": "-59,993500",
            "Rota de cadastro (NS)": "",
            "Rota de cadastro (REF)": "Rede 02 - 204174",
            "Rota de comunicacao (NS)": "",
            "Rota de comunicacao (REF)": "",
        },
    ]


def carregar_registros(input_path):
    if not input_path:
        return dados_exemplo_tela_hoje()

    caminho = Path(input_path)
    ext = caminho.suffix.lower()
    if ext == ".json":
        with caminho.open("r", encoding="utf-8") as fh:
            dados = json.load(fh)
        if isinstance(dados, dict) and "pontos" in dados:
            return dados["pontos"]
        return dados

    if ext == ".csv":
        for enc in ("utf-8-sig", "utf-8", "latin1", "cp1252"):
            try:
                texto = caminho.read_text(encoding=enc)
                amostra = texto[:4096]
                sep = ";" if amostra.count(";") > amostra.count(",") else ","
                return list(csv.DictReader(texto.splitlines(), delimiter=sep))
            except UnicodeDecodeError:
                continue
        raise ValueError("Nao foi possivel decodificar o arquivo CSV.")

    if ext in {".xlsx", ".xlsm", ".xls"}:
        import pandas as pd

        df = pd.read_excel(caminho, dtype=str, keep_default_na=False)
        return df.to_dict(orient="records")

    raise ValueError("Formato nao suportado. Use .csv, .xlsx ou .json.")


def montar_resumo_temporal(pontos):
    alvos = ("entre_6h_24h", "mais_24h", "nunca_comunicou")
    resumo = {}
    for chave in alvos:
        agrupado = defaultdict(lambda: defaultdict(list))
        for item in pontos:
            if item["status_key"] == chave:
                agrupado[item["ano"]][item["dia_mes"]].append(
                    {
                        "uid": item["uid"],
                        "id": item["id"],
                        "serial": item["serial"],
                        "nome": item["nome"],
                        "mes": item["mes"],
                        "ultima_transmissao_fmt": item["ultima_transmissao_fmt"],
                    }
                )
        resumo[chave] = {
            ano: dict(sorted(dias.items()))
            for ano, dias in sorted(agrupado.items(), reverse=True)
        }
    return resumo


HTML_TEMPLATE = Template(
    """<!DOCTYPE html>
<html lang="pt-BR">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Telegestao Manaus Luz - Google Maps</title>
  <style>
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: Arial, sans-serif;
      background: #0b111e;
      color: #f8fafc;
    }
    header {
      background: #131c31;
      border-bottom: 1px solid #1e293b;
      padding: 14px 20px;
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 10px;
    }
    header h1 {
      margin: 0;
      font-size: 18px;
    }
    .ref-info {
      font-size: 12px;
      color: #94a3b8;
    }
    .toolbar {
      padding: 12px 20px;
      background: #0f172a;
      border-bottom: 1px solid #1e293b;
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      align-items: center;
    }
    .filter-btn {
      border: 1px solid #334155;
      background: #1e293b;
      color: #f8fafc;
      padding: 6px 12px;
      border-radius: 999px;
      cursor: pointer;
      font-size: 13px;
      display: inline-flex;
      align-items: center;
      gap: 6px;
    }
    .filter-btn.active {
      border-color: #38bdf8;
      background: #2563eb;
      color: #ffffff;
    }
    .dot {
      width: 10px;
      height: 10px;
      border-radius: 50%;
      display: inline-block;
      border: 1px solid #ffffff;
    }
    .layout {
      display: grid;
      grid-template-columns: 1.45fr 1fr;
      gap: 16px;
      padding: 16px 20px;
    }
    @media (max-width: 960px) {
      .layout { grid-template-columns: 1fr; }
    }
    .map-card, .panel-card {
      background: #131c31;
      border-radius: 8px;
      border: 1px solid #334155;
      overflow: hidden;
    }
    #map {
      width: 100%;
      height: 540px;
    }
    .legend {
      padding: 10px 14px;
      border-top: 1px solid #334155;
      display: flex;
      flex-wrap: wrap;
      gap: 12px;
      font-size: 12px;
      color: #e2e8f0;
    }
    .panel-card {
      padding: 14px;
      max-height: 600px;
      overflow-y: auto;
    }
    .group-block {
      margin-bottom: 16px;
      border: 1px solid #334155;
      border-radius: 6px;
      padding: 10px;
      background: #0f172a;
    }
    .group-block h2 {
      margin: 0 0 8px 0;
      font-size: 15px;
      display: flex;
      align-items: center;
      gap: 8px;
    }
    .year-title {
      font-weight: bold;
      font-size: 13px;
      margin: 8px 0 4px 0;
      color: #38bdf8;
    }
    .day-row {
      font-size: 12px;
      margin: 4px 0 8px 10px;
      color: #e2e8f0;
    }
    .point-link {
      background: #1e293b;
      color: #93c5fd;
      border: 1px solid #3b82f6;
      border-radius: 4px;
      padding: 2px 6px;
      margin: 2px 4px 2px 0;
      cursor: pointer;
      font-size: 12px;
      display: inline-block;
    }
  </style>
</head>
<body>
  <header>
    <h1>Telegestao | Manaus Luz — Mapa Google Maps</h1>
    <div class="ref-info">Referencia: $reference_str</div>
  </header>

  <div class="toolbar" id="filters"></div>

  <div class="layout">
    <div class="map-card">
      <div id="map"></div>
      <div class="legend" id="legend"></div>
    </div>
    <div class="panel-card" id="summaryPanel"></div>
  </div>

  <script>
    const STATUS_META = $status_meta_json;
    const POINTS = $points_json;
    const TEMPORAL_SUMMARY = $summary_json;
    const META_BY_KEY = Object.fromEntries(STATUS_META.map((m) => [m.key, m]));

    let map;
    let infoWindow;
    let activeFilter = "todos";
    const markerByUid = {};

    function countByStatus() {
      const counts = { todos: POINTS.length };
      for (const m of STATUS_META) counts[m.key] = 0;
      for (const p of POINTS) counts[p.status_key] = (counts[p.status_key] || 0) + 1;
      return counts;
    }

    function renderFiltersAndLegend() {
      const counts = countByStatus();
      const filtersEl = document.getElementById("filters");
      filtersEl.innerHTML = "";

      const allBtn = document.createElement("button");
      allBtn.className = "filter-btn" + (activeFilter === "todos" ? " active" : "");
      allBtn.textContent = "Todos (" + counts.todos + ")";
      allBtn.onclick = () => applyFilter("todos");
      filtersEl.appendChild(allBtn);

      for (const m of STATUS_META) {
        const btn = document.createElement("button");
        btn.className = "filter-btn" + (activeFilter === m.key ? " active" : "");
        btn.innerHTML = '<span class="dot" style="background:' + m.color + '"></span>' +
          m.label + " (" + counts[m.key] + ")";
        btn.onclick = () => applyFilter(m.key);
        filtersEl.appendChild(btn);
      }

      const legendEl = document.getElementById("legend");
      legendEl.innerHTML = STATUS_META.map(
        (m) => '<span><span class="dot" style="background:' + m.color + '"></span> ' +
          m.label + ": <strong>" + counts[m.key] + "</strong></span>"
      ).join("");
    }

    function openPointInfo(point) {
      const marker = markerByUid[point.uid];
      if (!marker || !map) return;
      map.panTo(marker.getPosition());
      map.setZoom(Math.max(map.getZoom(), 15));
      infoWindow.setContent(
        '<div style="color:#0f172a;font-size:13px;line-height:1.45;">' +
          '<strong>Ponto: ' + point.id + '</strong><br/>' +
          'Serial de cadastro: ' + point.serial + '<br/>' +
          'Rota cadastro (REF): ' + (point.rota_cadastro_ref || 'N/A') + '<br/>' +
          'Rota comunicacao (REF): ' + (point.rota_comunicacao_ref || 'N/A') + '<br/>' +
          'Status: <span style="color:' + point.color + ';font-weight:bold;">' + point.status_label + '</span><br/>' +
          'Data geracao: ' + point.ultima_transmissao_fmt + '<br/>' +
          'Tempo sem comunicar: ' + point.tempo_sem_comunicar + '<br/>' +
          'Coordenadas: ' + point.latitude.toFixed(6) + ', ' + point.longitude.toFixed(6) +
        '</div>'
      );
      infoWindow.open(map, marker);
    }

    function applyFilter(filterKey) {
      activeFilter = filterKey;
      renderFiltersAndLegend();
      if (!map) return;
      const bounds = new google.maps.LatLngBounds();
      let visibleCount = 0;
      for (const p of POINTS) {
        const marker = markerByUid[p.uid];
        const show = filterKey === "todos" || p.status_key === filterKey;
        marker.setVisible(show);
        if (show) {
          bounds.extend(marker.getPosition());
          visibleCount += 1;
        }
      }
      if (visibleCount > 0) {
        map.fitBounds(bounds);
      }
    }

    function renderTemporalSummary() {
      const panel = document.getElementById("summaryPanel");
      const order = ["entre_6h_24h", "mais_24h", "nunca_comunicou"];
      panel.innerHTML = "";

      for (const key of order) {
        const meta = META_BY_KEY[key];
        const block = document.createElement("div");
        block.className = "group-block";

        const title = document.createElement("h2");
        title.innerHTML = '<span class="dot" style="background:' + meta.color + '"></span>' + meta.label;
        block.appendChild(title);

        const years = TEMPORAL_SUMMARY[key] || {};
        const yearKeys = Object.keys(years);
        if (yearKeys.length === 0) {
          const empty = document.createElement("div");
          empty.style.fontSize = "12px";
          empty.textContent = "Nenhum ponto neste grupo.";
          block.appendChild(empty);
        } else {
          for (const year of yearKeys) {
            const yearDiv = document.createElement("div");
            yearDiv.className = "year-title";
            yearDiv.textContent = "Ano: " + year;
            block.appendChild(yearDiv);

            const days = years[year];
            for (const day of Object.keys(days)) {
              const items = days[day];
              const dayDiv = document.createElement("div");
              dayDiv.className = "day-row";
              const label = document.createElement("div");
              label.textContent = "Dia " + day + " (" + items.length + " ponto(s)):";
              dayDiv.appendChild(label);

              for (const entry of items) {
                const fullPoint = POINTS.find((p) => p.uid === entry.uid);
                const btn = document.createElement("button");
                btn.className = "point-link";
                btn.textContent = entry.id + " (" + entry.serial + ")";
                btn.onclick = () => {
                  if (fullPoint) openPointInfo(fullPoint);
                };
                dayDiv.appendChild(btn);
              }
              block.appendChild(dayDiv);
            }
          }
        }
        panel.appendChild(block);
      }
    }

    function initMap() {
      map = new google.maps.Map(document.getElementById("map"), {
        center: { lat: -3.046463, lng: -60.011661 },
        zoom: 13,
      });
      infoWindow = new google.maps.InfoWindow();
      const bounds = new google.maps.LatLngBounds();

      for (const p of POINTS) {
        const marker = new google.maps.Marker({
          position: { lat: p.latitude, lng: p.longitude },
          map,
          title: p.id + " | Serial: " + p.serial + " (" + p.status_label + ")",
          icon: {
            path: google.maps.SymbolPath.CIRCLE,
            scale: 8,
            fillColor: p.color,
            fillOpacity: 0.96,
            strokeColor: "#ffffff",
            strokeWeight: 1.8,
          },
        });
        marker.addListener("click", () => openPointInfo(p));
        markerByUid[p.uid] = marker;
        bounds.extend(marker.getPosition());
      }

      if (POINTS.length > 0) {
        map.fitBounds(bounds);
      }
    }

    renderFiltersAndLegend();
    renderTemporalSummary();
  </script>
  <script async defer src="https://maps.googleapis.com/maps/api/js?key=$api_key&callback=initMap"></script>
</body>
</html>
"""
)


def gerar_painel(
    input_path=None,
    output_html="painel_pontos_mapa.html",
    api_key="SUA_CHAVE_API_GOOGLE_MAPS",
    reference_str="28/12/2026 19:45",
):
    reference_dt = parse_data_hora(reference_str) or datetime.now(FUSO_MANAUS)
    registros = carregar_registros(input_path)
    classificados = []
    for idx, reg in enumerate(registros):
        item = classificar_registro(reg, idx, reference_dt)
        if item is not None:
            classificados.append(item)

    resumo = montar_resumo_temporal(classificados)
    html = HTML_TEMPLATE.substitute(
        reference_str=reference_dt.strftime("%d/%m/%Y %H:%M (AMT)"),
        status_meta_json=json.dumps(STATUS_META, ensure_ascii=False),
        points_json=json.dumps(classificados, ensure_ascii=False),
        summary_json=json.dumps(resumo, ensure_ascii=False),
        api_key=api_key,
    )
    out_path = Path(output_html)
    out_path.write_text(html, encoding="utf-8")
    return out_path, classificados, resumo


def main():
    parser = argparse.ArgumentParser(
        description="Gera painel Google Maps para as colunas reais do Telegestao Manaus Luz."
    )
    parser.add_argument("--input", help="Arquivo .csv, .xlsx ou .json exportado.", default=None)
    parser.add_argument("--output", help="Arquivo HTML de saida.", default="painel_pontos_mapa.html")
    parser.add_argument("--api-key", help="Chave da Google Maps JavaScript API.", default="SUA_CHAVE_API_GOOGLE_MAPS")
    parser.add_argument(
        "--referencia",
        help="Data/hora de referencia em AMT (padrao: 28/12/2026 19:45).",
        default="28/12/2026 19:45",
    )
    args = parser.parse_args()

    out_path, classificados, _ = gerar_painel(
        input_path=args.input,
        output_html=args.output,
        api_key=args.api_key,
        reference_str=args.referencia,
    )
    print(f"Painel gerado em: {out_path} ({len(classificados)} pontos)")


if __name__ == "__main__":
    main()
