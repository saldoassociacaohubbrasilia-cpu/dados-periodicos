"""O bloqueio de fim de programa (30/11/2026) não tira estudante da contagem."""
from types import SimpleNamespace

import app.ingestion.transform as t


def _conta(external_id, status, is_staff=False):
    return SimpleNamespace(external_id=external_id, account_status=status, is_staff=is_staff)


def test_bloqueado_no_encerramento_conta():
    assert not t._fora_da_contagem(_conta("1", "BLOCKED"), {"1"})


def test_bloqueado_antes_do_encerramento_fica_fora():
    assert t._fora_da_contagem(_conta("2", "BLOCKED"), {"1"})


def test_equipe_fica_fora_mesmo_liberada():
    assert t._fora_da_contagem(_conta("1", "BLOCKED", is_staff=True), {"1"})


def test_ativo_e_desconhecido_contam():
    assert not t._fora_da_contagem(_conta("3", "ACTIVE"), set())
    assert not t._fora_da_contagem(None, set())


def test_le_apenas_quem_estava_liberado(monkeypatch):
    payload = [{"playerId": 1, "status": "ACTIVE"}, {"playerId": 2, "status": "BLOCKED"},
               {"playerId": 3, "status": "INACTIVE"}]
    db = SimpleNamespace(execute=lambda q: SimpleNamespace(scalar_one_or_none=lambda: payload))
    assert t.ids_liberados_antes_do_encerramento(db) == {"1", "3"}
    monkeypatch.setattr(t, "BLOQUEIO_FIM_PROGRAMA", None)
    assert t.ids_liberados_antes_do_encerramento(db) == set()
