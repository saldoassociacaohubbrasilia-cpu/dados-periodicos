from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from fastapi import APIRouter, Depends
from sqlalchemy import select, func, or_
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import MetricSnapshot, Student, School, Turma, StudentProgress
from app.schemas import OverviewOut, TrailShareOut
from app.institutions import (
    normalize_institution, get_institution, SCHOOL_COORDINATES,
    get_school_display_name, is_excluded_group, curso_usa_escola, is_conta_equipe,
)
from app.ingestion.transform import (
    calcular_alerta_aluno, carregar_categorias_por_grupo, DIAS_LIMITE_INATIVIDADE,
    _latest_payload, ids_existentes_na_ludos, ids_liberados_antes_do_encerramento,
)
from app.auth import get_current_user, require_role

# dependencies=[...] no nível do router protege TODO endpoint aqui —
# nenhuma função individual precisou mudar de assinatura. Sem token
# válido (ver app/auth.py:get_current_user), a API já devolve 401 antes
# de qualquer cálculo rodar; o frontend também bloqueia a tela, mas
# quem garante de verdade é essa proteção aqui, não a do JS.
router = APIRouter(prefix="/api/v1", tags=["dashboard"], dependencies=[Depends(get_current_user)])

# Trilhas disponíveis pro parâmetro `trilha` dos endpoints abaixo. Ver
# app/ingestion/transform.py:TRILHAS — precisa bater com as mesmas chaves.
TRILHA_PADRAO = "41"

EMPTY_DASHBOARD = {
    "kpis": {
        "escolas": 0, "inscritos": 0, "engajados": 0,
        "taxa_engajamento": 0.0, "taxa_retencao": 0.0, "pontuacao_media": 0.0,
    },
    "escolas": [], "modulos": [], "turmas": [], "destaque": {},
    "atualizado_em": None,
}


def _latest_date_for_trilha(db: Session, trilha_id: str, institution: str):
    """Data do snapshot mais recente PARA ESSA TRILHA E INSTITUIÇÃO
    específicas — nunca usar max(snapshot_date) sem filtrar por
    trilha_id nem por institution.

    Motivo 1 (trilha): uma trilha processada por último (ex: Pocket
    depois de Saldo+ na mesma rodada de sync) "esconde" os dados da
    outra por ter timestamp maior.

    Motivo 2 (instituição): dentro de rebuild_metrics, o rollup "geral"
    grava uma linha por institution (todas/secretaria/cvp) todas com o
    MESMO datetime.now() — mas se aquela rodada de sync for interrompida
    logo depois (ex: o Render mata o processo pra subir um novo deploy
    bem na hora em que o "sync de resgate" do scheduler está rodando —
    ver scheduler.py), só a linha 'geral'/'todas' chega a ser
    commitada e as linhas de escola/turma/trilha por instituição real
    (secretaria/cvp) daquela rodada nunca existem. Sem filtrar por
    institution aqui, esse timestamp mais novo (só de 'todas') vira o
    "mais recente" pra QUALQUER instituição — inclusive secretaria/cvp,
    que não têm nenhuma linha nesse timestamp — e o dashboard filtrado
    por instituição específica volta tudo zerado.

    Isso também acontecia pra institution='todas': o rollup "geral"
    grava uma linha 'todas' isolada nesse timestamp quebrado, então só
    filtrar por institution não bastava. Por isso o filtro exige
    também que exista uma linha scope_type='escola' nesse timestamp:
    dentro de rebuild_metrics, 'escola' é o último rollup gravado por
    trilha (depois de geral, módulo e turma), então só sobrevive numa
    rodada que realmente terminou — nunca num lote interrompido no
    meio.

    Curso sem escola (CVP) não grava rollup 'escola' — nele o marcador de
    lote completo é o rollup 'turma', o último gravado nesse caso."""
    scope_final = "escola" if curso_usa_escola(trilha_id) else "turma"
    return db.execute(
        select(func.max(MetricSnapshot.snapshot_date))
        .where(
            MetricSnapshot.trilha_id == trilha_id,
            MetricSnapshot.institution == institution,
            MetricSnapshot.scope_type == scope_final,
        )
    ).scalar()


@router.get("/dashboard")
def get_full_dashboard(instituicao: str = "todas", trilha: str = TRILHA_PADRAO, db: Session = Depends(get_db)):
    """
    Painel unificado de uma trilha (default: Saldo+, CourseId 41),
    filtrado pela instituição selecionada ('todas' | 'secretaria' | 'cvp').
    Passe ?trilha=43 para ver a Trilha Pocket.
    """
    inst = normalize_institution(instituicao)

    latest_date = _latest_date_for_trilha(db, trilha, inst)
    if not latest_date:
        return EMPTY_DASHBOARD

    kpi_row = db.execute(
        select(MetricSnapshot).where(
            MetricSnapshot.snapshot_date == latest_date,
            MetricSnapshot.scope_type == "geral",
            MetricSnapshot.institution == inst,
            MetricSnapshot.trilha_id == trilha,
        )
    ).scalar_one_or_none()

    escola_rows = db.execute(
        select(MetricSnapshot)
        .where(
            MetricSnapshot.snapshot_date == latest_date,
            MetricSnapshot.scope_type == "escola",
            MetricSnapshot.institution == inst,
            MetricSnapshot.trilha_id == trilha,
        )
        .order_by(MetricSnapshot.inscritos.desc())
    ).scalars().all()

    modulo_rows = db.execute(
        select(MetricSnapshot)
        .where(
            MetricSnapshot.snapshot_date == latest_date,
            MetricSnapshot.scope_type == "trilha",
            MetricSnapshot.institution == inst,
            MetricSnapshot.trilha_id == trilha,
        )
        .order_by(MetricSnapshot.engajados.desc())
    ).scalars().all()

    turma_rows = db.execute(
        select(MetricSnapshot)
        .where(
            MetricSnapshot.snapshot_date == latest_date,
            MetricSnapshot.scope_type == "turma",
            MetricSnapshot.institution == inst,
            MetricSnapshot.trilha_id == trilha,
        )
        .order_by(MetricSnapshot.inscritos.desc())
    ).scalars().all()

    kpis = {
        "escolas": len(escola_rows),
        "inscritos": kpi_row.inscritos if kpi_row else 0,
        "engajados": kpi_row.engajados if kpi_row else 0,
        "taxa_engajamento": kpi_row.taxa_ativacao if kpi_row else 0.0,
        "taxa_retencao": kpi_row.taxa_retencao if kpi_row else 0.0,
        "pontuacao_media": kpi_row.pontuacao_media if kpi_row else 0.0,
    }

    escolas = []
    for r in escola_rows:
        item = {
            "nome": r.scope_label,
            "inscritos": r.inscritos,
            "engajados": r.engajados,
            "engajamento_pct": r.taxa_ativacao,
            "pontuacao_media": r.pontuacao_media,
        }
        coords = SCHOOL_COORDINATES.get(r.scope_label)
        if coords:
            item["lat"], item["lng"] = coords
        escolas.append(item)

    modulos = [
        {"nome": r.scope_label.replace("Módulo ", "", 1), "total_alunos": r.engajados}
        for r in modulo_rows
    ]

    usa_escola = curso_usa_escola(trilha)
    turmas = [
        {
            "nome": r.scope_label,
            # CVP não tem escola — None, nunca o nome do grupo no lugar.
            "escola": get_school_display_name(r.scope_label) if usa_escola else None,
            "total_alunos": r.inscritos,
            "alunos_engajados": r.engajados,
            "progresso_medio": r.taxa_ativacao,
        }
        for r in turma_rows
    ]

    destaque = {
        "escola_mais_inscritos": escolas[0]["nome"] if escolas else None,
        "escola_mais_engajados": max(escolas, key=lambda e: e["engajados"])["nome"] if escolas else None,
        "modulo_destaque": modulos[0]["nome"] if modulos else None,
    }

    return {
        "kpis": kpis,
        "escolas": escolas,
        "modulos": modulos,
        "turmas": turmas,
        "destaque": destaque,
        # Data do lote mostrado (não a hora da requisição) — o frontend
        # exibe isso no topo pra dar pra saber se o número é de hoje.
        "atualizado_em": latest_date.isoformat(),
    }


@router.get("/overview", response_model=OverviewOut)
def get_overview(instituicao: str = "todas", trilha: str = TRILHA_PADRAO, db: Session = Depends(get_db)):
    inst = normalize_institution(instituicao)
    # Reaproveita _latest_date_for_trilha (já exige lote completo, com
    # escola/turma/trilha — ver comentário lá) em vez de pegar o
    # scope_type='geral' mais recente puro: um lote quebrado no meio de
    # uma rodada de sync ainda grava uma linha 'geral' isolada (com
    # inscritos/engajados às vezes até zerados de verdade, quando o
    # /report/performance daquela rodada também falhou) — sem essa
    # checagem, /overview devolveria esse número errado em vez de cair
    # pro último snapshot bom.
    latest_date = _latest_date_for_trilha(db, trilha, inst)
    latest = db.execute(
        select(MetricSnapshot)
        .where(
            MetricSnapshot.scope_type == "geral",
            MetricSnapshot.institution == inst,
            MetricSnapshot.trilha_id == trilha,
            MetricSnapshot.snapshot_date == latest_date,
        )
    ).scalar_one_or_none() if latest_date else None

    if latest is None:
        return OverviewOut(
            inscritos=0, engajados=0, concluintes=0,
            taxa_ativacao=0, taxa_conclusao=0, taxa_retencao=0,
            atualizado_em=datetime.now(timezone.utc).isoformat(),
        )

    return OverviewOut(
        inscritos=latest.inscritos,
        engajados=latest.engajados,
        concluintes=latest.concluintes,
        taxa_ativacao=latest.taxa_ativacao,
        taxa_conclusao=latest.taxa_conclusao,
        taxa_retencao=latest.taxa_retencao,
        atualizado_em=latest.snapshot_date.isoformat(),
    )


@router.get("/trails", response_model=list[TrailShareOut])
def get_trail_shares(instituicao: str = "todas", trilha: str = TRILHA_PADRAO, db: Session = Depends(get_db)):
    inst = normalize_institution(instituicao)
    latest_date = _latest_date_for_trilha(db, trilha, inst)
    if latest_date is None:
        return []

    rows = db.execute(
        select(MetricSnapshot)
        .where(
            MetricSnapshot.snapshot_date == latest_date,
            MetricSnapshot.scope_type == "trilha",
            MetricSnapshot.institution == inst,
            MetricSnapshot.trilha_id == trilha,
        )
    ).scalars().all()

    return [
        TrailShareOut(trilha=r.scope_label or "Trilha Saldo+", total_alunos=r.engajados or 0, percentual=r.taxa_ativacao or 0.0)
        for r in rows
    ]


@router.get("/ranking")
def get_ranking(instituicao: str = "todas", trilha: str = TRILHA_PADRAO, db: Session = Depends(get_db)):
    """
    Ranking de escolas/turmas ordenado por taxa de engajamento (não por
    quantidade de inscritos, como o /dashboard). Pensado pra apresentação
    à Secretaria: mostra quem está engajando bem e quem está patinando.
    Passe ?trilha=43 para ver o ranking da Trilha Pocket.
    """
    inst = normalize_institution(instituicao)
    latest_date = _latest_date_for_trilha(db, trilha, inst)
    if not latest_date:
        return {"ranking": []}

    rows = db.execute(
        select(MetricSnapshot)
        .where(
            MetricSnapshot.snapshot_date == latest_date,
            MetricSnapshot.scope_type == "escola",
            MetricSnapshot.institution == inst,
            MetricSnapshot.trilha_id == trilha,
        )
        .order_by(MetricSnapshot.taxa_ativacao.desc())
    ).scalars().all()

    return {
        "ranking": [
            {
                "posicao": i + 1,
                "nome": r.scope_label,
                "inscritos": r.inscritos,
                "engajados": r.engajados,
                "engajamento_pct": r.taxa_ativacao,
                "pontuacao_media": r.pontuacao_media,
            }
            for i, r in enumerate(rows)
        ]
    }


@router.get("/alertas")
def get_alertas(instituicao: str = "todas", db: Session = Depends(get_db)):
    """
    Sistema de Alertas: lista os alunos ATIVOS/INATIVOS (nunca Bloqueados)
    sem acesso há mais de DIAS_LIMITE_INATIVIDADE dias (ou que nunca
    acessaram), de todas as turmas, filtrável por instituição. Depende
    de Student.last_access, preenchido pelo log de login sincronizado
    em /report/logs (ver app/ludos_client.py:LOGIN_LOG_PATH).
    """
    inst_filtro = normalize_institution(instituicao)
    categorias = carregar_categorias_por_grupo(db)

    # Join único com Turma em vez de um db.get(Turma, ...) por aluno dentro
    # do loop — evita N+1 queries (uma por aluno) nessa listagem.
    rows = db.execute(
        select(Student, Turma).outerjoin(Turma, Turma.id == Student.turma_id)
    ).all()

    alertas = []
    for aluno, turma in rows:
        # Mesma regra do resto do dashboard: Bloqueado nunca entra,
        # mesmo que ele também esteja sem acesso há muito tempo — ele
        # já não conta como aluno ativo do programa. Conta de professor/
        # gestor (is_staff) também não é aluno — nunca entra no alerta.
        if aluno.account_status == "BLOCKED" or aluno.is_staff:
            continue

        nome_turma = turma.name if turma else "Sem Turma"
        inst_aluno = get_institution(nome_turma, categorias)

        if inst_filtro != "todas" and inst_aluno != inst_filtro:
            continue

        # CVP: conta INACTIVE = cadastrada mas ainda não ativada ("aguardando
        # ativação") — não é abandono, então não entra no alerta.
        if inst_aluno == "cvp" and aluno.account_status == "INACTIVE":
            continue

        dias_sem_acesso, alerta, motivo = calcular_alerta_aluno(aluno.last_access)
        if not alerta:
            continue

        escola_aluno = get_school_display_name(nome_turma) if inst_aluno != "cvp" else None

        alertas.append({
            "nome": aluno.name or aluno.login,
            "login": aluno.login,
            "turma": nome_turma,
            "escola": escola_aluno,
            "instituicao": inst_aluno,
            "dias_sem_acesso": dias_sem_acesso,
            "motivo_alerta": motivo,
        })

    alertas.sort(key=lambda a: (a["dias_sem_acesso"] is None, a["dias_sem_acesso"] or 0), reverse=True)

    # Agregado por escola — "essa escola está em alerta porque X de Y
    # alunos estão sem acesso" precisa de nunca_acessou/inativo_recente
    # separados (nunca_acessou não tem "dias_sem_acesso" pra comparar
    # com o limite, então não dá pra derivar um do outro). No CVP (sem
    # escola) o agrupamento é pelo grupo/turma.
    por_escola: dict[str, dict] = {}
    for a in alertas:
        resumo = por_escola.setdefault(
            a["escola"] or a["turma"], {"total_em_alerta": 0, "nunca_acessou": 0, "inativo_recente": 0}
        )
        resumo["total_em_alerta"] += 1
        if a["motivo_alerta"] == "Nunca acessou":
            resumo["nunca_acessou"] += 1
        else:
            resumo["inativo_recente"] += 1

    return {
        "total_em_alerta": len(alertas),
        "dias_limite_inatividade": DIAS_LIMITE_INATIVIDADE,
        "alertas": alertas,
        "por_escola": por_escola,
    }


@router.get("/usuarios-ativos-semana")
def get_usuarios_ativos_semana(instituicao: str = "todas", db: Session = Depends(get_db)):
    """
    Quantos alunos acessaram a plataforma nos últimos 7 dias, a partir de
    Student.last_access (vem do log de login /report/logs — ver
    app/ludos_client.py:LOGIN_LOG_PATH). Não é por trilha: last_access é
    o último login na Ludos como um todo, não em um curso específico.

    Também devolve os 7 dias anteriores a esses, pra dar uma noção de
    tendência (variação %) sem precisar guardar histórico à parte, e o
    total de "Alunos Ativos" — quem já entrou na plataforma pelo menos
    uma vez (last_access preenchido), sem limite de data — diferente do
    "ativos na última semana" acima, que é só quem acessou nos últimos
    7 dias.
    """
    inst_filtro = normalize_institution(instituicao)
    categorias = carregar_categorias_por_grupo(db)
    agora = datetime.now(timezone.utc)
    limite_semana_atual = agora - timedelta(days=7)
    limite_semana_anterior = agora - timedelta(days=14)

    # Mesmo filtro de "aluno de verdade" do resto do dashboard: nunca
    # Bloqueado, nunca staff/gestor — e nunca um grupo de teste/piloto
    # (Trilha Pocket, Equipe Gestão) que ainda não é da Secretaria/CVP.
    # Também fora: conta da equipe/teste e conta que não existe mais na
    # Ludos (excluída lá, mas ainda guardada na tabela student).
    existentes = ids_existentes_na_ludos(db)
    liberados = ids_liberados_antes_do_encerramento(db)
    rows = [
        (last_access, turma_nome)
        for last_access, turma_nome, external_id, login in db.execute(
            select(Student.last_access, Turma.name, Student.external_id, Student.login)
            .outerjoin(Turma, Turma.id == Student.turma_id)
            .where(
                # BLOCKED só conta se foi o bloqueio de fim de programa.
                or_(Student.account_status != "BLOCKED", Student.external_id.in_(liberados)),
                Student.is_staff.is_(False),
            )
        ).all()
        if not is_conta_equipe(login) and (existentes is None or external_id in existentes)
    ]

    ativos_semana_atual = 0
    ativos_semana_anterior = 0
    # "Alunos Ativos" = já entrou na plataforma pelo menos uma vez (tem
    # algum last_access registrado) — diferente de "ativos na última
    # semana", que é só quem acessou nos últimos 7 dias. Todo aluno
    # nessa contagem já passou pelo cadastro (é um Student sincronizado).
    ja_acessou_alguma_vez = 0
    total_considerados = 0
    # Por escola: independente de trilha (login na Ludos não é por curso)
    # — mostra quem já acessou a plataforma mesmo antes de começar a
    # trilha de verdade, algo que o Ranking de Engajamento (baseado em
    # progresso na trilha) não capta. "Sem Turma" não é uma escola, fica
    # de fora, igual ao resto do dashboard.
    por_escola: dict[str, dict] = {}
    for last_access, turma_nome in rows:
        if is_excluded_group(turma_nome):
            continue
        inst_aluno = get_institution(turma_nome, categorias)
        if inst_filtro != "todas" and inst_aluno != inst_filtro:
            continue
        total_considerados += 1
        ativo = last_access is not None
        if ativo:
            ja_acessou_alguma_vez += 1
            if last_access >= limite_semana_atual:
                ativos_semana_atual += 1
            elif last_access >= limite_semana_anterior:
                ativos_semana_anterior += 1

        # Ranking por escola é só da SEEDF — CVP não tem escola.
        if inst_aluno != "cvp" and turma_nome and turma_nome != "Sem Turma":
            escola_nome = get_school_display_name(turma_nome)
            stat = por_escola.setdefault(escola_nome, {"inscritos": 0, "ativos": 0})
            stat["inscritos"] += 1
            if ativo:
                stat["ativos"] += 1

    variacao_pct = None
    if ativos_semana_anterior > 0:
        variacao_pct = round(
            100 * (ativos_semana_atual - ativos_semana_anterior) / ativos_semana_anterior, 1
        )

    ranking_ativos = sorted(
        (
            {
                "escola": nome,
                "inscritos": stat["inscritos"],
                "ativos": stat["ativos"],
                "ativos_pct": round(100 * stat["ativos"] / stat["inscritos"], 2) if stat["inscritos"] else 0.0,
            }
            for nome, stat in por_escola.items()
        ),
        key=lambda item: item["ativos_pct"],
        reverse=True,
    )

    return {
        "ativos_ultima_semana": ativos_semana_atual,
        "ativos_semana_anterior": ativos_semana_anterior,
        "variacao_pct": variacao_pct,
        "alunos_ativos": ja_acessou_alguma_vez,
        "total_considerados": total_considerados,
        "ranking_ativos_por_escola": ranking_ativos,
    }


@router.get("/engajamento-semanal")
def get_engajamento_semanal(instituicao: str = "todas", trilha: str = TRILHA_PADRAO, db: Session = Depends(get_db)):
    """
    Quantos estudantes fizeram pelo menos uma atividade da trilha em cada
    semana (segunda a domingo), da primeira semana com atividade até a
    atual — semana sem ninguém entra com 0, pra queda aparecer no gráfico.

    Vem de /report/play/course, que traz TODAS as jogadas de cada aluno
    com data (não é janela móvel como o /report/logs), então dá pra
    reconstruir semanas passadas sem ter guardado histórico à parte.
    Mesmo filtro de aluno do resto do dashboard: nunca Bloqueado, nunca
    staff/conta de teste, nunca grupo excluído.
    """
    inst_filtro = normalize_institution(instituicao)
    categorias = carregar_categorias_por_grupo(db)
    liberados = ids_liberados_antes_do_encerramento(db)
    alunos = {
        external_id: turma_nome
        for external_id, turma_nome in db.execute(
            select(Student.external_id, Turma.name)
            .outerjoin(Turma, Turma.id == Student.turma_id)
            .where(
                # BLOCKED só conta se foi o bloqueio de fim de programa.
                or_(Student.account_status != "BLOCKED", Student.external_id.in_(liberados)),
                Student.is_staff.is_(False),
            )
        ).all()
        if not is_excluded_group(turma_nome)
        and (inst_filtro == "todas" or get_institution(turma_nome, categorias) == inst_filtro)
    }

    estudantes_por_semana: dict = {}
    atividades_por_semana: dict = {}
    for player in _latest_payload(db, f"/report/play/course/{trilha}") or []:
        external_id = str(player.get("playerId") or "")
        if external_id not in alunos:
            continue
        for modulo in player.get("modules") or []:
            for atividade in modulo.get("activities") or []:
                for jogada in atividade.get("plays") or []:
                    try:
                        # Data local da Ludos (sem fuso), já em horário de Brasília.
                        dia = datetime.fromisoformat(str(jogada.get("startDate"))[:19]).date()
                    except ValueError:
                        continue
                    segunda = dia - timedelta(days=dia.weekday())
                    estudantes_por_semana.setdefault(segunda, set()).add(external_id)
                    atividades_por_semana[segunda] = atividades_por_semana.get(segunda, 0) + 1

    if not estudantes_por_semana:
        return {"semanas": []}

    hoje = datetime.now(ZoneInfo("America/Sao_Paulo")).date()
    semana_atual = hoje - timedelta(days=hoje.weekday())
    semana = min(estudantes_por_semana)
    semanas = []
    while semana <= max(semana_atual, max(estudantes_por_semana)):
        semanas.append({
            "inicio": semana.isoformat(),
            "estudantes": len(estudantes_por_semana.get(semana, ())),
            "atividades": atividades_por_semana.get(semana, 0),
            # Semana corrente ainda não fechou — o frontend avisa que é parcial.
            "parcial": semana == semana_atual,
        })
        semana += timedelta(days=7)
    return {"semanas": semanas}


# Enquetes T0 × T1 (Formulário Inicial × Formulário Final). A API da Ludos
# não tem endpoint de enquetes: o resultado AGREGADO é calculado a partir da
# planilha exportada do painel da Ludos por
# scripts/premiacao/enquetes_t0_t1.py --gravar, que grava no
# raw_ludos_snapshot com este endpoint. Fica no banco (e não num arquivo do
# repositório, que é público) e só sai por aqui, com login.
ENDPOINT_ENQUETES = "/enquetes/t0-t1/{trilha}"


@router.get("/enquetes-t0-t1")
def get_enquetes_t0_t1(trilha: str = TRILHA_PADRAO, db: Session = Depends(get_db)):
    payload = _latest_payload(db, ENDPOINT_ENQUETES.format(trilha=trilha))
    if not payload:
        return {"disponivel": False, "trilha_id": trilha}
    return {"disponivel": True, **payload}


@router.post("/sync/run",dependencies=[Depends(require_role("admin", "gestor"))])
def trigger_manual_sync():
    from app.ingestion.sync_job import run_sync
    executou = run_sync()
    if not executou:
        return {"status": "sincronização já em andamento em outro processo — nada foi feito"}
    return {"status": "sincronização executada"}