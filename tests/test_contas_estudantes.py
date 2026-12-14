"""Quem entra como estudante nos relatórios de turma (sem banco: o filtro
recebe a lista de alunos e só consulta quem ainda existe na Ludos)."""
from types import SimpleNamespace

import app.routers.turma_report as tr
from app.institutions import is_conta_equipe


def _aluno(external_id, login, is_staff=False):
    return SimpleNamespace(external_id=external_id, login=login, is_staff=is_staff)


def test_conta_equipe_e_teste_sem_diferenciar_maiusculas():
    assert is_conta_equipe("Diego.Covo@caixavidaeprevidencia.com.br")
    assert is_conta_equipe("Danielle")
    assert not is_conta_equipe("cvp180298.bianca.costa")
    assert not is_conta_equipe(None)


def test_tira_equipe_staff_e_conta_excluida_da_ludos(monkeypatch):
    monkeypatch.setattr(tr, "ids_existentes_na_ludos", lambda db: {"1", "2", "3", "4"})
    alunos = [
        _aluno("1", "cvp180298.bianca.costa"),                    # estudante
        _aluno("2", "Diego.Covo@caixavidaeprevidencia.com.br"),   # coordenador
        _aluno("3", "marcelo.fsa.simon@gmail.com", is_staff=True),  # professor
        _aluno("4", "danielle"),                                  # conta de teste
        _aluno("9", "cvp141105.karen.souza"),                     # excluída na Ludos
    ]
    assert [a.login for a in tr._so_estudantes(None, alunos)] == ["cvp180298.bianca.costa"]


def test_sem_players_sincronizado_nao_filtra_por_existencia(monkeypatch):
    monkeypatch.setattr(tr, "ids_existentes_na_ludos", lambda db: None)
    alunos = [_aluno("9", "cvp141105.karen.souza")]
    assert tr._so_estudantes(None, alunos) == alunos
