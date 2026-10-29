import datetime as dt
from datetime import date, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.config import settings
from app.database import get_db
from app.ingestion.ga4_sync import ENDPOINT_LABEL as GA4_SYNC_LABEL
from app.models import Ga4MetricaDiaria, SyncLog, User

router = APIRouter(prefix="/api/v1", tags=["uso-plataforma"], dependencies=[Depends(get_current_user)])

DIAS_SEMANA = ["Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado", "Domingo"]
PERIODO_PADRAO_DIAS = 30
PERIODO_MAXIMO_DIAS = 366
# Datas do GA4 seguem o fuso da propriedade (Brasília) — "hoje" também.
FUSO_GA4 = dt.timezone(dt.timedelta(hours=-3))


def _hoje_ga4() -> date:
    return dt.datetime.now(FUSO_GA4).date()


def resumir_totais(linhas_total: list, inicio: date, fim: date) -> dict:
    """KPIs do período a partir do recorte 'total' (uma linha por dia).
    `inicio` já deve vir limitado ao começo da coleta — dia antes da tag
    existir não é "dia sem acesso" e não pode entrar na média.

    usuarios_dia soma usuários ativos de cada dia — quem acessou em 3 dias
    conta 3 vezes; o GA4 não deixa somar dias pra ter pessoas únicas.
    Por isso a média diária e o pico vêm junto, que se comparam entre
    períodos sem esse problema. novos_usuarios pode ser somado: cada
    pessoa só é "nova" no dia do primeiro acesso."""
    dias_periodo = max(0, (fim - inicio).days + 1)
    usuarios_dia = sum(l.usuarios_ativos for l in linhas_total)
    sessoes = sum(l.sessoes for l in linhas_total)
    tempo_seg = sum(l.tempo_engajamento_seg for l in linhas_total)
    pico = max(linhas_total, key=lambda l: l.usuarios_ativos, default=None)
    return {
        "dias_periodo": dias_periodo,
        "dias_com_acesso": sum(1 for l in linhas_total if l.usuarios_ativos > 0),
        "usuarios_dia": usuarios_dia,
        "media_usuarios_por_dia": round(usuarios_dia / dias_periodo, 1) if dias_periodo else 0.0,
        "pico_usuarios_dia": {"data": pico.data.isoformat(), "usuarios": pico.usuarios_ativos} if pico and pico.usuarios_ativos else None,
        "novos_usuarios": sum(l.novos_usuarios for l in linhas_total),
        "sessoes": sessoes,
        "visualizacoes": sum(l.visualizacoes for l in linhas_total),
        "eventos": sum(l.eventos for l in linhas_total),
        "tempo_engajado_medio_sessao_min": round(tempo_seg / sessoes / 60, 1) if sessoes else 0.0,
    }


def _inicio_do_balde(dia: date, agrupamento: str) -> date:
    if agrupamento == "semana":
        return dia - timedelta(days=dia.weekday())
    if agrupamento == "mes":
        return dia.replace(day=1)
    return dia


def montar_serie(linhas_total: list, inicio: date, fim: date, agrupamento: str, hoje: date) -> list[dict]:
    """Série do recorte 'total' por dia, semana (segunda a domingo) ou mês.
    Dia sem nenhuma linha entra com zero — sem acesso também é dado —
    mas só a partir de `inicio` (que o chamador já limita ao começo da
    coleta, pra não inventar zeros de antes da tag existir). Balde que
    ainda não terminou (inclui hoje) sai com parcial=True."""
    por_dia = {l.data: l for l in linhas_total}
    baldes: dict[date, dict] = {}
    dia = inicio
    while dia <= fim:
        chave = _inicio_do_balde(dia, agrupamento)
        b = baldes.setdefault(chave, {"usuarios_dia": 0, "novos_usuarios": 0, "sessoes": 0, "visualizacoes": 0, "eventos": 0})
        l = por_dia.get(dia)
        if l is not None:
            b["usuarios_dia"] += l.usuarios_ativos
            b["novos_usuarios"] += l.novos_usuarios
            b["sessoes"] += l.sessoes
            b["visualizacoes"] += l.visualizacoes
            b["eventos"] += l.eventos
        dia += timedelta(days=1)

    def fim_do_balde(chave: date) -> date:
        if agrupamento == "semana":
            return chave + timedelta(days=6)
        if agrupamento == "mes":
            proximo = (chave.replace(day=28) + timedelta(days=4)).replace(day=1)
            return proximo - timedelta(days=1)
        return chave

    return [
        {"inicio": chave.isoformat(), "parcial": fim_do_balde(chave) >= hoje, **valores}
        for chave, valores in sorted(baldes.items())
    ]


def agregar_eventos(linhas_evento: list) -> list[dict]:
    """Eventos do GA4 por nome. usuarios_dia segue a mesma regra do
    resumo (soma por dia, não pessoas únicas)."""
    eventos: dict[str, dict] = {}
    for l in linhas_evento:
        e = eventos.setdefault(l.dimensao, {"eventos": 0, "usuarios_dia": 0})
        e["eventos"] += l.eventos
        e["usuarios_dia"] += l.usuarios_ativos
    return sorted(({"evento": nome, **v} for nome, v in eventos.items()), key=lambda e: e["eventos"], reverse=True)


def _status_sincronizacao(db: Session, usuario: User) -> dict | None:
    log = db.execute(
        select(SyncLog).where(SyncLog.endpoint == GA4_SYNC_LABEL).order_by(SyncLog.started_at.desc()).limit(1)
    ).scalar_one_or_none()
    if log is None:
        return None
    return {
        "status": log.status,
        "iniciado_em": log.started_at,
        "finalizado_em": log.finished_at,
        "registros": log.records_ingested,
        # Mensagem crua do Google pode citar propriedade/credencial — só admin vê.
        "erro": log.error_message if usuario.role == "admin" else None,
    }


@router.get("/uso-plataforma")
def get_uso_plataforma(
    inicio: date | None = None,
    fim: date | None = None,
    agrupamento: Literal["dia", "semana", "mes"] = "dia",
    db: Session = Depends(get_db),
    usuario: User = Depends(get_current_user),
):
    """
    Uso da plataforma (Google Analytics 4, sincronizado a cada sync — ver
    app/ingestion/ga4_sync.py), no período [inicio, fim] (padrão: últimos
    30 dias). Só cobre o site saldo.ludos.pro: acesso pelo app de celular
    não passa pela tag do GA4. O GA4 não identifica o estudante — tudo
    aqui é agregado; dado por estudante vem da Ludos (outras rotas).

    "usuarios" aqui é soma de usuários por dia (usuários-dia): quem acessou
    em 3 dias diferentes conta 3 vezes. Sessões, visualizações, eventos e
    tempo podem ser somados normalmente.

    comparacao: mesmos KPIs do período imediatamente anterior, de mesmo
    tamanho (ex: 30 dias -> os 30 dias antes de `inicio`).
    """
    hoje = _hoje_ga4()
    fim = fim or hoje
    inicio = inicio or fim - timedelta(days=PERIODO_PADRAO_DIAS - 1)
    if inicio > fim:
        raise HTTPException(status_code=400, detail="inicio precisa ser antes de fim.")
    if (fim - inicio).days + 1 > PERIODO_MAXIMO_DIAS:
        raise HTTPException(status_code=400, detail=f"Período máximo: {PERIODO_MAXIMO_DIAS} dias.")

    dias = (fim - inicio).days + 1
    inicio_anterior = inicio - timedelta(days=dias)
    fim_anterior = inicio - timedelta(days=1)
    coleta_inicio = date.fromisoformat(settings.ga4_data_inicio)

    todas = db.execute(
        select(Ga4MetricaDiaria).where(Ga4MetricaDiaria.data >= inicio_anterior, Ga4MetricaDiaria.data <= fim)
    ).scalars().all()
    linhas = [l for l in todas if l.data >= inicio]
    total_anterior = [l for l in todas if l.data <= fim_anterior and l.recorte == "total"]
    por_recorte: dict[str, list[Ga4MetricaDiaria]] = {}
    for linha in linhas:
        por_recorte.setdefault(linha.recorte, []).append(linha)
    linhas_total = por_recorte.get("total", [])
    ultimo_dia_com_dados = db.execute(
        select(Ga4MetricaDiaria.data).where(Ga4MetricaDiaria.recorte == "total", Ga4MetricaDiaria.usuarios_ativos > 0)
        .order_by(Ga4MetricaDiaria.data.desc()).limit(1)
    ).scalar_one_or_none()

    # --- Horários de pico: grade dia da semana x hora (sessões) ---
    grade = {(dia, hora): {"sessoes": 0, "usuarios": 0} for dia in range(7) for hora in range(24)}
    for l in por_recorte.get("dia_hora", []):
        celula = grade[(l.data.weekday(), int(l.dimensao))]
        celula["sessoes"] += l.sessoes
        celula["usuarios"] += l.usuarios_ativos
    horarios_pico = [
        {"dia_semana": DIAS_SEMANA[dia], "dia_semana_idx": dia, "hora": hora, **valores}
        for (dia, hora), valores in grade.items()
    ]

    # --- Computador x celular ---
    dispositivos: dict[str, dict] = {}
    for l in por_recorte.get("dispositivo", []):
        d = dispositivos.setdefault(l.dimensao, {"sessoes": 0, "usuarios": 0, "tempo_engajamento_seg": 0.0})
        d["sessoes"] += l.sessoes
        d["usuarios"] += l.usuarios_ativos
        d["tempo_engajamento_seg"] += l.tempo_engajamento_seg
    total_sessoes = sum(d["sessoes"] for d in dispositivos.values())
    dispositivos_out = sorted(
        (
            {
                "dispositivo": nome,
                "sessoes": d["sessoes"],
                "usuarios": d["usuarios"],
                "percentual_sessoes": round(100 * d["sessoes"] / total_sessoes, 1) if total_sessoes else 0.0,
                # Tempo com a tela aberta e em primeiro plano — menor que a
                # "duração da sessão" do painel do GA4, que conta o tempo parado.
                "tempo_engajado_medio_sessao_min": round(d["tempo_engajamento_seg"] / d["sessoes"] / 60, 1) if d["sessoes"] else 0.0,
            }
            for nome, d in dispositivos.items()
        ),
        key=lambda d: d["sessoes"], reverse=True,
    )

    # --- Telas mais usadas e tempo em cada uma ---
    telas: dict[str, dict] = {}
    for l in por_recorte.get("tela", []):
        t = telas.setdefault(l.dimensao, {"visualizacoes": 0, "usuarios": 0, "tempo_engajamento_seg": 0.0})
        t["visualizacoes"] += l.visualizacoes
        t["usuarios"] += l.usuarios_ativos
        t["tempo_engajamento_seg"] += l.tempo_engajamento_seg
    telas_out = sorted(
        (
            {
                "tela": nome,
                "visualizacoes": t["visualizacoes"],
                "usuarios": t["usuarios"],
                "tempo_total_min": round(t["tempo_engajamento_seg"] / 60, 1),
                "tempo_medio_por_visualizacao_seg": round(t["tempo_engajamento_seg"] / t["visualizacoes"], 1) if t["visualizacoes"] else 0.0,
            }
            for nome, t in telas.items()
        ),
        key=lambda t: t["visualizacoes"], reverse=True,
    )

    # --- Novos x recorrentes por semana (segunda a domingo) ---
    semanas: dict[date, dict] = {}
    for l in por_recorte.get("novos_recorrentes", []):
        segunda = l.data - timedelta(days=l.data.weekday())
        s = semanas.setdefault(segunda, {"novos": 0, "recorrentes": 0})
        if l.dimensao == "new":
            s["novos"] += l.usuarios_ativos
        elif l.dimensao == "returning":
            s["recorrentes"] += l.usuarios_ativos
    novos_recorrentes_out = [
        {"semana_inicio": segunda.isoformat(), **valores} for segunda, valores in sorted(semanas.items())
    ]

    # Período anterior só compara se cair inteiro depois do começo da
    # coleta — senão "queda/subida" seria só falta de dado antes da tag.
    comparacao = None
    if inicio_anterior >= coleta_inicio:
        comparacao = {
            "periodo": {"inicio": inicio_anterior.isoformat(), "fim": fim_anterior.isoformat()},
            **resumir_totais(total_anterior, inicio_anterior, fim_anterior),
        }

    return {
        "periodo": {"inicio": inicio.isoformat(), "fim": fim.isoformat()},
        "coleta_inicio": coleta_inicio.isoformat(),
        "ultimo_dia_com_dados": ultimo_dia_com_dados.isoformat() if ultimo_dia_com_dados else None,
        "sincronizacao": _status_sincronizacao(db, usuario),
        "resumo": resumir_totais(linhas_total, max(inicio, coleta_inicio), fim),
        "comparacao": comparacao,
        "serie": montar_serie(linhas_total, max(inicio, coleta_inicio), fim, agrupamento, hoje) if fim >= coleta_inicio else [],
        "eventos": agregar_eventos(por_recorte.get("evento", [])),
        "atualizado_em": max((l.atualizado_em for l in linhas), default=None),
        "horarios_pico": horarios_pico,
        "dispositivos": dispositivos_out,
        "telas": telas_out,
        "novos_recorrentes_semana": novos_recorrentes_out,
    }
