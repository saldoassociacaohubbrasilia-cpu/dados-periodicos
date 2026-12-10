"""Ignora o bloqueio de fim de programa nos scripts de premiação.

Em 30/11/2026, fim do Programa Saldo+, os estudantes da SEEDF foram
bloqueados na Ludos (status = BLOCKED). As premissas da premiação usam o
status para duas coisas:
  - excluir contas bloqueadas do Top 100;
  - % Engajamento das escolas = contas ACTIVE (já acessaram) ÷ cadastrados.
Com todo mundo BLOCKED, o ranking ficaria vazio e o engajamento iria a 0.

Este módulo troca o status BLOCKED pelo último status que o estudante tinha
ANTES de ser bloqueado (snapshots anteriores de /report/players). Quem já
estava bloqueado em todos os snapshots guardados continua BLOCKED e
continua fora, como mandam as premissas. O status real da Ludos fica em
`statusLudos`.
"""
from sqlalchemy import text

MAX_SNAPSHOTS = 30


def status_antes_do_bloqueio(db, players: list) -> dict:
    """Altera `players` no lugar e devolve {playerId: status_restaurado}."""
    pendentes = {str(p["playerId"]) for p in players if p.get("status") == "BLOCKED"}
    if not pendentes:
        return {}
    restaurado = {}
    rows = db.execute(text(
        "SELECT payload FROM raw_ludos_snapshot WHERE endpoint='/report/players' "
        "ORDER BY fetched_at DESC LIMIT :n"), {"n": MAX_SNAPSHOTS}).all()
    for (payload,) in rows[1:]:  # o primeiro é o próprio snapshot atual
        for p in payload or []:
            pid = str(p.get("playerId"))
            if pid in pendentes and pid not in restaurado and p.get("status") not in (None, "BLOCKED"):
                restaurado[pid] = p["status"]
        if len(restaurado) == len(pendentes):
            break
    for p in players:
        pid = str(p["playerId"])
        p["statusLudos"] = p.get("status")
        if pid in restaurado:
            p["status"] = restaurado[pid]
    return restaurado
