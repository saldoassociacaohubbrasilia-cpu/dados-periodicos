from datetime import date, timedelta
from types import SimpleNamespace

from app.config import settings
from app.ga4_client import RECORTES
from app.ingestion.ga4_sync import _inicio_da_janela


class FakeDb:
    def __init__(self, ultimo_por_recorte):
        self.linhas = list(ultimo_por_recorte.items())

    def execute(self, _consulta):
        return SimpleNamespace(all=lambda: self.linhas)


HOJE = date(2026, 10, 29)
INICIO_TAG = date.fromisoformat(settings.ga4_data_inicio)


def test_primeiro_sync_busca_desde_o_inicio_da_coleta():
    assert _inicio_da_janela(FakeDb({}), HOJE) == INICIO_TAG


def test_recorte_novo_sem_linhas_volta_pro_inicio_da_coleta():
    quase_todos = {r: HOJE for r in RECORTES if r != "evento"}
    assert _inicio_da_janela(FakeDb(quase_todos), HOJE) == INICIO_TAG


def test_sync_normal_reprocessa_os_ultimos_dias_do_recorte_mais_atrasado():
    ultimos = {r: HOJE for r in RECORTES}
    ultimos["tela"] = date(2026, 10, 25)
    esperado = date(2026, 10, 25) - timedelta(days=settings.ga4_dias_reprocessar)
    assert _inicio_da_janela(FakeDb(ultimos), HOJE) == esperado
