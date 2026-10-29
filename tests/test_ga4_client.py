from datetime import date
from types import SimpleNamespace

from app import ga4_client
from app.ga4_client import DIMENSAO_TOTAL, Ga4Client


def _row(dimensoes, metricas):
    return SimpleNamespace(
        dimension_values=[SimpleNamespace(value=v) for v in dimensoes],
        metric_values=[SimpleNamespace(value=v) for v in metricas],
    )


class FakeDataClient:
    """Devolve as páginas na ordem e guarda os pedidos recebidos."""

    def __init__(self, paginas, row_count):
        self.paginas = list(paginas)
        self.row_count = row_count
        self.pedidos = []

    def run_report(self, pedido):
        self.pedidos.append(pedido)
        rows = self.paginas.pop(0) if self.paginas else []
        return SimpleNamespace(rows=rows, row_count=self.row_count)


def _cliente(fake):
    c = Ga4Client.__new__(Ga4Client)
    c._client = fake
    c._property = "properties/1"
    return c


def test_resposta_vazia_devolve_lista_vazia():
    fake = FakeDataClient([[]], row_count=0)
    assert _cliente(fake).buscar_recorte("dispositivo", date(2026, 10, 9), date(2026, 10, 10)) == []
    assert len(fake.pedidos) == 1


def test_recorte_total_usa_so_a_dimensao_data_e_preenche_todas_as_colunas():
    fake = FakeDataClient([[_row(["20261010"], ["5", "2", "7", "30", "120", "600.5"])]], row_count=1)
    [linha] = _cliente(fake).buscar_recorte("total", date(2026, 10, 10), date(2026, 10, 10))
    assert [d.name for d in fake.pedidos[0].dimensions] == ["date"]
    assert linha == {
        "data": date(2026, 10, 10), "dimensao": DIMENSAO_TOTAL,
        "usuarios_ativos": 5, "novos_usuarios": 2, "sessoes": 7, "visualizacoes": 30,
        "eventos": 120, "tempo_engajamento_seg": 600.5,
    }


def test_metrica_fora_do_recorte_entra_como_zero():
    fake = FakeDataClient([[_row(["20261010", "page_view"], ["3", "40"])]], row_count=1)
    [linha] = _cliente(fake).buscar_recorte("evento", date(2026, 10, 10), date(2026, 10, 10))
    assert linha["dimensao"] == "page_view"
    assert (linha["usuarios_ativos"], linha["eventos"]) == (3, 40)
    assert (linha["sessoes"], linha["novos_usuarios"], linha["tempo_engajamento_seg"]) == (0, 0, 0.0)


def test_pagina_ate_cobrir_row_count(monkeypatch):
    monkeypatch.setattr(ga4_client, "LINHAS_POR_PAGINA", 2)
    paginas = [
        [_row(["20261010", "mobile"], ["1", "1", "10"]), _row(["20261010", "desktop"], ["2", "2", "20"])],
        [_row(["20261011", "mobile"], ["3", "3", "30"])],
    ]
    fake = FakeDataClient(paginas, row_count=3)
    linhas = _cliente(fake).buscar_recorte("dispositivo", date(2026, 10, 10), date(2026, 10, 11))
    assert len(linhas) == 3
    assert [p.offset for p in fake.pedidos] == [0, 2]
