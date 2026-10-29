"""Cliente do Google Analytics 4 (Data API) — só leitura.

Mesmas consultas do scripts/ga4_relatorio.py, mas devolvendo linhas por
dia em vez de uma planilha, pra gravar em Ga4MetricaDiaria.
"""
import json
from datetime import date, datetime

import google.auth
import google.auth.exceptions
from google.analytics.data_v1beta import BetaAnalyticsDataClient
from google.analytics.data_v1beta.types import DateRange, Dimension, Metric, RunReportRequest
from google.oauth2 import credentials as user_credentials
from google.oauth2 import service_account

from app.config import settings

SCOPES = ["https://www.googleapis.com/auth/analytics.readonly"]

# recorte -> (dimensão do GA4 além de "date", métricas do GA4).
# Métrica que não faz sentido no recorte fica de fora e entra como 0 (ver
# _COLUNAS). Dimensão None = só "date": uma linha por dia com o total do
# site, gravada com dimensao = DIMENSAO_TOTAL.
RECORTES = {
    "dia_hora": ("hour", ["activeUsers", "sessions"]),
    "dispositivo": ("deviceCategory", ["activeUsers", "sessions", "userEngagementDuration"]),
    "tela": ("unifiedScreenName", ["activeUsers", "screenPageViews", "userEngagementDuration"]),
    "novos_recorrentes": ("newVsReturning", ["activeUsers", "sessions"]),
    "total": (None, ["activeUsers", "newUsers", "sessions", "screenPageViews", "eventCount", "userEngagementDuration"]),
    "evento": ("eventName", ["activeUsers", "eventCount"]),
}

DIMENSAO_TOTAL = "total"

_COLUNAS = {
    "activeUsers": "usuarios_ativos",
    "newUsers": "novos_usuarios",
    "sessions": "sessoes",
    "screenPageViews": "visualizacoes",
    "eventCount": "eventos",
    "userEngagementDuration": "tempo_engajamento_seg",
}

# Máximo de linhas por chamada do runReport (o GA4 aceita até 250 mil) —
# acima disso buscar_recorte pagina com offset até cobrir row_count.
LINHAS_POR_PAGINA = 100000


class Ga4NaoConfigurado(Exception):
    """Nenhuma credencial do GA4 disponível — o sync do GA4 é pulado."""


def _credenciais():
    if settings.ga4_credentials_json.strip():
        info = json.loads(settings.ga4_credentials_json)
        if info.get("type") == "service_account":
            return service_account.Credentials.from_service_account_info(info, scopes=SCOPES)
        return user_credentials.Credentials.from_authorized_user_info(info, scopes=SCOPES)
    try:
        creds, _ = google.auth.default(scopes=SCOPES)
    except google.auth.exceptions.DefaultCredentialsError as exc:
        raise Ga4NaoConfigurado(str(exc)) from exc
    return creds


class Ga4Client:
    def __init__(self):
        self._client = BetaAnalyticsDataClient(credentials=_credenciais())
        self._property = f"properties/{settings.ga4_property_id}"

    def buscar_recorte(self, recorte: str, inicio: date, fim: date) -> list[dict]:
        """Linhas {data, dimensao, usuarios_ativos, novos_usuarios, sessoes,
        visualizacoes, eventos, tempo_engajamento_seg} do recorte, uma por
        dia x valor da dimensão."""
        dimensao, metricas = RECORTES[recorte]
        dimensoes = [Dimension(name="date")] + ([Dimension(name=dimensao)] if dimensao else [])
        linhas = []
        offset = 0
        while True:
            resposta = self._client.run_report(RunReportRequest(
                property=self._property,
                dimensions=dimensoes,
                metrics=[Metric(name=m) for m in metricas],
                date_ranges=[DateRange(start_date=inicio.isoformat(), end_date=fim.isoformat())],
                limit=LINHAS_POR_PAGINA,
                offset=offset,
            ))
            for row in resposta.rows:
                linhas.append(_linha(row, metricas, tem_dimensao=bool(dimensao)))
            offset += len(resposta.rows)
            if not resposta.rows or offset >= resposta.row_count:
                return linhas


def _linha(row, metricas: list[str], tem_dimensao: bool) -> dict:
    linha = {
        "data": datetime.strptime(row.dimension_values[0].value, "%Y%m%d").date(),
        "dimensao": row.dimension_values[1].value[:200] if tem_dimensao else DIMENSAO_TOTAL,
        "usuarios_ativos": 0, "novos_usuarios": 0, "sessoes": 0, "visualizacoes": 0, "eventos": 0,
        "tempo_engajamento_seg": 0.0,
    }
    for metrica, valor in zip(metricas, row.metric_values):
        coluna = _COLUNAS[metrica]
        linha[coluna] = float(valor.value) if coluna == "tempo_engajamento_seg" else int(float(valor.value))
    return linha
