from datetime import date
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.auth import get_current_user
from app.database import get_db
from app.main import app
from app.routers.uso_plataforma import agregar_eventos, montar_serie, resumir_totais


def _dia(d, usuarios=0, novos=0, sessoes=0, visualizacoes=0, eventos=0, tempo=0.0, dimensao="total"):
    return SimpleNamespace(
        data=d, dimensao=dimensao, usuarios_ativos=usuarios, novos_usuarios=novos, sessoes=sessoes,
        visualizacoes=visualizacoes, eventos=eventos, tempo_engajamento_seg=tempo,
    )


# ---------- resumir_totais ----------

def test_resumo_sem_dados_zera_tudo_sem_dividir_por_zero():
    r = resumir_totais([], date(2026, 10, 1), date(2026, 10, 10))
    assert r["usuarios_dia"] == 0 and r["media_usuarios_por_dia"] == 0.0
    assert r["pico_usuarios_dia"] is None
    assert r["tempo_engajado_medio_sessao_min"] == 0.0
    assert r["dias_periodo"] == 10


def test_resumo_soma_usuarios_dia_e_media_usa_todos_os_dias_do_periodo():
    linhas = [
        _dia(date(2026, 10, 1), usuarios=4, novos=4, sessoes=5, tempo=600),
        _dia(date(2026, 10, 3), usuarios=6, novos=1, sessoes=7, tempo=840),
    ]
    r = resumir_totais(linhas, date(2026, 10, 1), date(2026, 10, 4))
    assert r["usuarios_dia"] == 10
    assert r["media_usuarios_por_dia"] == 2.5  # 10 ÷ 4 dias, não ÷ 2 dias com acesso
    assert r["dias_com_acesso"] == 2
    assert r["novos_usuarios"] == 5
    assert r["pico_usuarios_dia"] == {"data": "2026-10-03", "usuarios": 6}
    assert r["tempo_engajado_medio_sessao_min"] == round(1440 / 12 / 60, 1)


def test_resumo_periodo_antes_da_coleta_nao_quebra():
    r = resumir_totais([], date(2026, 10, 9), date(2026, 10, 1))
    assert r["dias_periodo"] == 0 and r["media_usuarios_por_dia"] == 0.0


# ---------- montar_serie ----------

def test_serie_diaria_preenche_dia_sem_acesso_com_zero():
    linhas = [_dia(date(2026, 10, 1), usuarios=3), _dia(date(2026, 10, 3), usuarios=5)]
    serie = montar_serie(linhas, date(2026, 10, 1), date(2026, 10, 3), "dia", hoje=date(2026, 10, 29))
    assert [(s["inicio"], s["usuarios_dia"]) for s in serie] == [
        ("2026-10-01", 3), ("2026-10-02", 0), ("2026-10-03", 5),
    ]
    assert not any(s["parcial"] for s in serie)


def test_serie_semanal_agrupa_de_segunda_a_domingo_e_marca_semana_atual():
    # 2026-10-26 é segunda-feira
    linhas = [_dia(date(2026, 10, 25), sessoes=2), _dia(date(2026, 10, 26), sessoes=3), _dia(date(2026, 10, 28), sessoes=4)]
    serie = montar_serie(linhas, date(2026, 10, 25), date(2026, 10, 28), "semana", hoje=date(2026, 10, 28))
    assert [(s["inicio"], s["sessoes"], s["parcial"]) for s in serie] == [
        ("2026-10-19", 2, False), ("2026-10-26", 7, True),
    ]


def test_serie_mensal_agrupa_por_mes():
    linhas = [_dia(date(2026, 9, 30), eventos=1), _dia(date(2026, 10, 1), eventos=2), _dia(date(2026, 10, 31), eventos=3)]
    serie = montar_serie(linhas, date(2026, 9, 30), date(2026, 10, 31), "mes", hoje=date(2026, 11, 5))
    assert [(s["inicio"], s["eventos"], s["parcial"]) for s in serie] == [
        ("2026-09-01", 1, False), ("2026-10-01", 5, False),
    ]


# ---------- agregar_eventos ----------

def test_eventos_somam_por_nome_e_ordenam_pelo_mais_frequente():
    linhas = [
        _dia(date(2026, 10, 1), usuarios=1, eventos=10, dimensao="page_view"),
        _dia(date(2026, 10, 2), usuarios=2, eventos=5, dimensao="page_view"),
        _dia(date(2026, 10, 1), usuarios=1, eventos=20, dimensao="scroll"),
    ]
    assert agregar_eventos(linhas) == [
        {"evento": "scroll", "eventos": 20, "usuarios_dia": 1},
        {"evento": "page_view", "eventos": 15, "usuarios_dia": 3},
    ]


# ---------- rota: autenticação e validação ----------

@pytest.fixture
def cliente_logado():
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(role="usuario", is_active=True)
    app.dependency_overrides[get_db] = lambda: None  # as validações abaixo falham antes de tocar no banco
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_rota_exige_login():
    assert TestClient(app).get("/api/v1/uso-plataforma").status_code == 401


def test_rota_rejeita_inicio_depois_do_fim(cliente_logado):
    r = cliente_logado.get("/api/v1/uso-plataforma?inicio=2026-10-20&fim=2026-10-10")
    assert r.status_code == 400


def test_rota_rejeita_periodo_maior_que_um_ano(cliente_logado):
    r = cliente_logado.get("/api/v1/uso-plataforma?inicio=2025-01-01&fim=2026-10-10")
    assert r.status_code == 400


def test_rota_rejeita_agrupamento_invalido(cliente_logado):
    r = cliente_logado.get("/api/v1/uso-plataforma?agrupamento=ano")
    assert r.status_code == 422
