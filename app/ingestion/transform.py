import datetime as dt
import logging
from collections import Counter, defaultdict

from sqlalchemy import select, delete
from sqlalchemy.orm import Session

from app.config import settings
from app.models import RawLudosSnapshot, Student, School, Turma, StudentProgress, MetricSnapshot
from app.institutions import (
    CURSOS, curso_usa_escola, get_institution, get_school_display_name,
    is_conta_equipe, is_excluded_group, montar_categorias_por_grupo,
)

logger = logging.getLogger("transform")

# Trilhas acompanhadas pelo dashboard. Chave = CourseId na Ludos,
# valor = nome de exibição. Vem de app/institutions.py:CURSOS (que também
# guarda a categoria de cada curso) — pra adicionar uma trilha nova, inclua
# lá; rebuild_metrics já processa todas sozinho.
TRILHAS: dict[str, str] = {course_id: c["nome"] for course_id, c in CURSOS.items()}

# Sistema de Alertas: aluno entra em alerta se nunca fez login
# (last_access nulo) OU se já passaram mais de DIAS_LIMITE_INATIVIDADE
# dias desde o último acesso (Student.last_access, vindo do log de login).
DIAS_LIMITE_INATIVIDADE = 10

# /report/courses às vezes devolve os módulos de um curso fora da ordem
# real que aparece pro aluno/gestor no painel da Ludos (confirmado por
# print do painel: na Trilha Saldo+, "3. Dinheiro, e agora?" vem ANTES
# de "4. Grana com propósito: decisões inteligentes", mas a API devolve
# esses dois na ordem inversa — moduleId 44 antes do 45). Sem essa
# correção, a numeração 1/2/3... calculada aqui não batia com a Ludos, e
# a distribuição por módulo do dashboard saía com o "Módulo 3" errado
# (ninguém nunca estava nele, porque era na real o módulo 4). Cada par é
# trocado de posição relativa antes de numerar; módulos não listados
# aqui mantêm a ordem que a API já devolve.
# Os cursos do CVP (45 e 46) são cópias da Saldo+ e vêm com a mesma troca.
CORRECAO_ORDEM_MODULOS: dict[str, list[tuple[int, int]]] = {
    "41": [(44, 45)],
    "45": [(107, 108)],
    "46": [(127, 128)],
}


def _corrigir_ordem_modulos(course_id: str, modules: list) -> list:
    swaps = CORRECAO_ORDEM_MODULOS.get(course_id)
    if not swaps:
        return modules
    modules = list(modules)
    for id_a, id_b in swaps:
        indices = {m.get("moduleId"): i for i, m in enumerate(modules)}
        if id_a in indices and id_b in indices:
            ia, ib = indices[id_a], indices[id_b]
            modules[ia], modules[ib] = modules[ib], modules[ia]
    return modules


def _latest_payload(db: Session, endpoint: str):
    row = db.execute(
        select(RawLudosSnapshot)
        .where(RawLudosSnapshot.endpoint == endpoint)
        .order_by(RawLudosSnapshot.fetched_at.desc())
        .limit(1)
    ).scalar_one_or_none()
    return row.payload if row else None


def ids_existentes_na_ludos(db: Session) -> set[str] | None:
    """playerIds do último /report/players: quem ainda existe na Ludos.
    Conta excluída na Ludos continua na tabela student (o sync não apaga
    ninguém), então os relatórios usam isto pra não listá-la. None quando
    ainda não há nenhum /report/players sincronizado (aí não filtra)."""
    players = _latest_payload(db, "/report/players")
    if not players:
        return None
    return {str(_field(p, "playerId", "id", "player_id", default="")) for p in players} - {""}


# Em 30/11/2026, no fim do programa, os estudantes da SEEDF foram bloqueados
# na Ludos (entre 17h e 18h UTC em lastStatusChange). Esse bloqueio só encerra
# o acesso: eles continuam contando nos números do semestre 2026/2.
# NOVO SEMESTRE: trocar para None, senão as contas de 2026/2 que ainda
# estiverem em turma vinculada ao curso seguem contando mesmo bloqueadas.
BLOQUEIO_FIM_PROGRAMA: dt.datetime | None = dt.datetime(2026, 11, 30, 17, 0, tzinfo=dt.timezone.utc)


def ids_liberados_antes_do_encerramento(db: Session) -> set[str]:
    """playerIds que não estavam BLOCKED no último /report/players anterior
    ao bloqueio de fim de programa: o BLOCKED deles é ignorado nas contagens.
    Quem já estava bloqueado antes, ou foi criado depois, segue a regra normal.
    Vazio se não houver snapshot daquela época (todo BLOCKED fica de fora)."""
    if BLOQUEIO_FIM_PROGRAMA is None:
        return set()
    players = db.execute(
        select(RawLudosSnapshot.payload)
        .where(
            RawLudosSnapshot.endpoint == "/report/players",
            RawLudosSnapshot.fetched_at < BLOQUEIO_FIM_PROGRAMA,
        )
        .order_by(RawLudosSnapshot.fetched_at.desc())
        .limit(1)
    ).scalar_one_or_none() or []
    return {
        str(_field(p, "playerId", "id", "player_id", default=""))
        for p in players if _field(p, "status") != "BLOCKED"
    } - {""}


def _fora_da_contagem(student: Student | None, liberados: set[str]) -> bool:
    """Equipe nunca conta; BLOCKED só conta se o bloqueio foi o de fim de programa."""
    if student is None:
        return False
    return student.is_staff or (
        student.account_status == "BLOCKED" and student.external_id not in liberados
    )


def _field(record: dict, *candidates, default=None):
    """Tenta múltiplas chaves possíveis para o mesmo dado."""
    for key in candidates:
        if key in record:
            return record[key]
    return default


def _build_module_positions(courses_payload: list) -> dict[str, dict[int, tuple[int, str]]]:
    """A partir de /report/courses, monta pra cada courseId um mapa
    {moduleId: (posicao, nome)} na mesma ordem que a Ludos lista os
    módulos — é a posição (1, 2, 3...) que aparece no painel deles em
    "Meus cursos > Conteúdo", não o moduleId cru (que pula números).
    Usado por _modulo_mais_avancado pra nomear o módulo mais avançado que
    cada aluno já completou, a partir do moduleId cru de /report/play/course."""
    positions: dict[str, dict[int, tuple[int, str]]] = {}
    for course in courses_payload or []:
        course_id = str(_field(course, "courseId", default=""))
        if not course_id:
            continue
        modulos_ordenados = _corrigir_ordem_modulos(course_id, course.get("modules") or [])
        modulo_map: dict[int, tuple[int, str]] = {}
        for posicao, modulo in enumerate(modulos_ordenados, start=1):
            module_id = modulo.get("moduleId")
            if module_id is None:
                continue
            nome = modulo.get("moduleName") or f"Módulo {module_id}"
            modulo_map[module_id] = (posicao, f"{posicao}. {nome}")
        positions[course_id] = modulo_map
    return positions


def _build_module_by_student(play_course_payload: list, modulo_map: dict[int, tuple[int, str]]) -> dict[str, str]:
    """A partir de /report/play/course (jogadas reais por aluno/módulo/
    atividade) e do mapa de posição de módulo (_build_module_positions),
    devolve {external_id: nome_do_modulo_mais_avancado} — dado real, não
    mais estimativa por contagem de atividades (essa não é confiável: o
    total que a Ludos usa pra calcular "progression" varia por aluno/hora,
    não é fixo por curso, ver histórico de commits).

    "Mais avançado" = maior posição entre TODOS os módulos onde o aluno
    tem pelo menos uma jogada registrada, concluída ou não. Antes disso
    olhava só módulo CONCLUÍDO (e só caía pra "em andamento" quando não
    havia nenhum concluído ainda) — um aluno que já concluiu os módulos 1
    e 2 e está jogando o 3 sem ainda terminar nenhuma atividade dele
    ficava "preso" no módulo 2 pra sempre, e o módulo 3 sumia da
    distribuição mesmo tendo aluno nele. "Onde o aluno está" é o módulo
    mais avançado que ele já tocou, não o mais avançado que já terminou."""
    resultado: dict[str, str] = {}
    for player in play_course_payload or []:
        external_id = str(_field(player, "playerId", "player_id", default=""))
        if not external_id:
            continue

        mais_avancado: tuple[int, str] | None = None
        for modulo in player.get("modules") or []:
            info = modulo_map.get(modulo.get("moduleId"))
            if info is None:
                continue
            posicao, nome = info
            atividades = modulo.get("activities") or []
            tem_jogada = any(atividade.get("plays") for atividade in atividades)
            if tem_jogada and (mais_avancado is None or posicao > mais_avancado[0]):
                mais_avancado = (posicao, nome)

        if mais_avancado:
            resultado[external_id] = mais_avancado[1]
    return resultado


def _build_trilha_groups(courses_payload: list) -> dict[str, set[str]]:
    """Pra cada courseId, o conjunto de GroupNames (normalizados) que a
    Ludos associa oficialmente a esse curso via /report/courses[].groups[].
    É a fonte de verdade de "quais turmas pertencem a essa trilha" — sem
    isso, o rollup de uma trilha contava TODO aluno ativo, mesmo quando a
    turma dele nunca foi vinculada àquele curso na Ludos (ex: a Trilha
    Pocket só tem uma turma associada lá, mas o dashboard mostrava as 22
    turmas da Secretaria inteiras nela)."""
    grupos: dict[str, set[str]] = {}
    for course in courses_payload or []:
        course_id = str(_field(course, "courseId", default=""))
        if not course_id:
            continue
        grupos[course_id] = {
            str(g.get("groupName", "")).strip().lower()
            for g in (course.get("groups") or [])
            if g.get("groupName")
        }
    return grupos


def _upsert_students(
    db: Session, players: list, school_turma_cache: dict, categorias: dict[str, str],
) -> tuple[dict[str, Student], dict[str, dict]]:
    """Cria/atualiza os alunos a partir de /report/players. Devolve dois
    dicionários indexados por external_id (playerId):
    - {external_id: Student} já com .id definido, pra não reconsultar o
      banco aluno a aluno mais adiante;
    - {external_id: {"group_name": str|None, "pontuacao": float|None}} —
      turma e pontuação só existem aqui (a Ludos não manda isso em
      /report/performance), então o loop de performance consulta esse
      dicionário casando pelo mesmo playerId.

    Já vincula escola/turma aqui mesmo (não só no laço de performance) —
    assim um aluno que nunca jogou nada (por isso aparece em alerta de
    inatividade) ainda fica com a turma certa, em vez de "Sem Turma".
    """
    external_ids = []
    extra_by_id: dict[str, dict] = {}
    # Evita criar 2x o mesmo aluno se a Ludos repetir o playerId na mesma
    # busca (páginas sobrepostas) — sem isso, o segundo INSERT do mesmo
    # external_id quebra com "duplicate key" ao comitar.
    seen_this_run: dict[str, Student] = {}
    for p in players:
        external_id = str(_field(p, "playerId", "id", "player_id", default=""))
        if not external_id:
            continue
        login = _field(p, "login", "username", default="")
        student = seen_this_run.get(external_id)
        if student is None:
            student = db.execute(
                select(Student).where(Student.external_id == external_id)
            ).scalar_one_or_none()
        if student is None:
            student = Student(external_id=external_id, login=login)
            db.add(student)
        seen_this_run[external_id] = student
        student.login = login
        student.name = _field(p, "playerName", "name", "nome")
        student.account_status = _field(p, "status", default=None)
        student.pontos = _field(p, "score", default=None)
        student.moedas = _field(p, "coins", default=None)
        manager_id = _field(p, "managerId", default=None)
        manager_login = _field(p, "managerLogin", default=None)
        external_ids.append(external_id)

        grupos = [
            {
                "group_name": str(g["groupName"]).strip(),
                "group_id": g.get("groupId"),
                "integration_code": g.get("integrationCode"),
            }
            for g in (_field(p, "groups", default=[]) or [])
            if g.get("groupName")
        ]
        eh_cvp = any(get_institution(g["group_name"], categorias) == "cvp" for g in grupos)
        # Quem é "equipe" (fica fora de todos os números):
        #   - conta de teste ou da equipe (CONTAS_TESTE / CONTAS_EQUIPE), em
        #     qualquer categoria;
        #   - SEEDF: sem managerId nem managerLogin -> não tem professor
        #     responsável acima -> é professor/gestor/staff, não aluno.
        # No CVP não existe professor responsável: não ter gestor é o normal
        # e não diz nada — usuário de grupo do CVP conta como usuário.
        if is_conta_equipe(login):
            student.is_staff = True
        elif eh_cvp:
            student.is_staff = False
        else:
            student.is_staff = not manager_id and not manager_login

        # Grupo "principal" (o que fica em Student.turma_id): o primeiro que
        # não seja grupo de teste/gestão. O rollup de cada curso escolhe o
        # grupo daquele curso por conta própria (ver _grupo_do_curso).
        primeiro_grupo = next(
            (g for g in grupos if not is_excluded_group(g["group_name"])),
            grupos[0] if grupos else {},
        )
        group_name = primeiro_grupo.get("group_name")
        group_id = primeiro_grupo.get("group_id")
        integration_code = primeiro_grupo.get("integration_code")
        pontuacao = _field(p, "coins", "score", "points", "Pontuacao", default=None)
        extra_by_id[external_id] = {
            "group_name": group_name, "pontuacao": pontuacao,
            "group_id": group_id, "integration_code": integration_code,
            "grupos": grupos,
        }

        # Vincula escola/turma já aqui — mesmo que esse aluno nunca
        # apareça no /report/performance (ex: nunca jogou nada), ele
        # ainda fica com a turma certa, não "Sem Turma".
        school, turma = _get_or_create_school_turma(
            db, school_turma_cache, group_name or "Sem Turma", group_id, integration_code,
        )
        student.school_id = school.id
        student.turma_id = turma.id
        # Se este aluno tem um manager (gestor/professor), garanta que
        # o gestor exista como Student(is_staff=True) e vincule-o à turma
        # via a relação many-to-many `turma.managers`.
        if manager_id:
            mgr_ext = str(manager_id)
            mgr = db.execute(select(Student).where(Student.external_id == mgr_ext)).scalar_one_or_none()
            if mgr is None:
                mgr = Student(external_id=mgr_ext, login=manager_login or "")
                db.add(mgr)
                db.flush()
            mgr.is_staff = True
            # opcionalmente, associe escola do gestor
            mgr.school_id = school.id
            if mgr not in turma.managers:
                turma.managers.append(mgr)
    db.commit()

    if not external_ids:
        return {}, {}
    rows = db.execute(
        select(Student).where(Student.external_id.in_(external_ids))
    ).scalars().all()
    return {s.external_id: s for s in rows}, extra_by_id


def _get_or_create_school_turma(
    db: Session, cache: dict, group_name: str,
    group_id: int | None = None, integration_code: str | None = None,
) -> tuple[School, Turma]:
    """A Ludos usa GroupName pra representar escola e turma ao mesmo tempo —
    então criamos/reaproveitamos uma School e uma Turma com esse nome.
    `cache` evita reconsultar o banco pra cada registro do mesmo GroupName.

    Quando `group_id` vem preenchido (de /report/players[].groups[] ou
    /report/courses[].groups[]), grava também o ludos_group_id e o
    integration_code na Turma — identidade estável por ID, não só pelo
    nome (que quebraria se a Ludos renomeasse a turma). A turma ainda é
    ENCONTRADA pelo nome (compatibilidade com as turmas já existentes no
    banco, criadas antes dessas colunas existirem), só o ID/código fica
    registrado como identidade adicional."""
    if group_name in cache:
        return cache[group_name]

    school = db.execute(select(School).where(School.external_id == group_name)).scalar_one_or_none()
    if school is None:
        school = School(external_id=group_name, name=group_name)
        db.add(school)
        db.flush()

    turma = db.execute(select(Turma).where(Turma.external_id == group_name)).scalar_one_or_none()
    if turma is None:
        turma = Turma(
            external_id=group_name, name=group_name, school_id=school.id,
            ludos_group_id=group_id, integration_code=integration_code,
        )
        db.add(turma)
        db.flush()
    else:
        if group_id is not None:
            turma.ludos_group_id = group_id
        if integration_code is not None:
            turma.integration_code = integration_code

    cache[group_name] = (school, turma)
    return school, turma


def _parse_iso(valor) -> "dt.datetime | None":
    """Converte a data ISO da Ludos em datetime. Aceita tanto o formato
    com offset ('2026-05-07T17:24:01.61+00:00', usado em startDate/endDate)
    quanto com sufixo 'Z' ('2026-09-15T10:30:00Z', usado no log de acesso)
    — 'Z' vira '+00:00' antes de converter, pra funcionar em qualquer
    versão do Python, não só 3.11+. Devolve None se vier vazio ou em
    formato inesperado — nesse caso quem chamou usa 'agora' como aproximação.

    Sempre devolve um datetime com timezone (UTC quando a string não traz
    offset nenhum) — nunca naive. calcular_alerta_aluno() subtrai o valor
    devolvido aqui de um datetime.now(timezone.utc); se algum dia a Ludos
    mandar uma data sem offset, fromisoformat() devolveria naive e essa
    subtração quebraria com TypeError."""
    if not valor:
        return None
    texto = str(valor)
    if texto.endswith("Z"):
        texto = texto[:-1] + "+00:00"
    try:
        parsed = dt.datetime.fromisoformat(texto)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
    return parsed


def _upsert_progress(
    db: Session, student_id: int, trilha_id: str, trilha_nome: str,
    progress_pct: float, status: str,
    started_at: "dt.datetime | None" = None, completed_at: "dt.datetime | None" = None,
    modulo_atual: str | None = None,
) -> None:
    row = db.execute(
        select(StudentProgress).where(
            StudentProgress.student_id == student_id,
            StudentProgress.trail_external_id == trilha_id,
        )
    ).scalar_one_or_none()

    now = dt.datetime.now(dt.timezone.utc)
    if row is None:
        row = StudentProgress(
            student_id=student_id,
            trail_external_id=trilha_id,
            trail_name=trilha_nome,
            progress_pct=progress_pct,
            status=status,
            started_at=started_at or now,
            modulo_atual=modulo_atual,
        )
        if status == "concluido":
            row.completed_at = completed_at or now
        db.add(row)
    else:
        row.progress_pct = progress_pct
        row.status = status
        row.modulo_atual = modulo_atual
        if started_at is not None:
            row.started_at = started_at
        if status == "concluido" and row.completed_at is None:
            row.completed_at = completed_at or now


def _grupo_do_curso(
    extra: dict, grupos_da_trilha: set[str] | None, categoria_curso: str,
    categorias: dict[str, str], aceita_principal: bool,
) -> dict | None:
    """Em qual grupo (turma) esse usuário conta pra esse curso — ou None
    se ele não conta nele. Usuário em vários grupos (ex: SEEDF + CVP)
    conta no grupo que pertence àquele curso, não no primeiro da lista.

    Um grupo só vale pra um curso da MESMA categoria: na Ludos as turmas
    da SEEDF também estão vinculadas aos cursos do CVP (45/46), e sem
    essa trava todo aluno da SEEDF viraria inscrito do CVP.

    `aceita_principal`: se nenhum grupo do usuário está vinculado ao curso,
    cai no grupo principal (ou "Sem Turma") — é como o laço de performance
    sempre funcionou (quem jogou o curso conta, mesmo se a turma dele não
    estiver vinculada lá), mantido igual pra não mudar os números da SEEDF."""
    for g in extra.get("grupos") or []:
        nome = g["group_name"]
        if is_excluded_group(nome) or get_institution(nome, categorias) != categoria_curso:
            continue
        if grupos_da_trilha is None or nome.lower() in grupos_da_trilha:
            return g
    if not aceita_principal:
        return None
    nome = str(extra.get("group_name") or "Sem Turma")
    if is_excluded_group(nome) or get_institution(nome, categorias) != categoria_curso:
        return None
    return {"group_name": nome, "group_id": extra.get("group_id"),
            "integration_code": extra.get("integration_code")}


def _process_trilha(
    db: Session, performance: list, trilha_id: str, trilha_nome: str,
    player_extra: dict, students_by_id: dict, school_turma_cache: dict,
    module_by_student: dict[str, str], grupos_da_trilha: set[str] | None,
    todos_modulos: list[str] | None = None,
    categorias: dict[str, str] | None = None,
    liberados: set[str] = frozenset(),
) -> None:
    """Processa uma trilha (CourseId) inteira: filtra o /report/performance
    pra esse curso, calcula os rollups (geral, módulo, escola/turma) e
    grava tudo em MetricSnapshot já marcado com esse trilha_id — sem
    misturar números de trilhas diferentes.

    `grupos_da_trilha`: GroupNames (normalizados, minúsculo/sem espaço nas
    pontas) que a Ludos associa de fato a esse curso, via
    /report/courses[].groups[] (ver _build_trilha_groups). Só turma
    listada ali conta pra essa trilha — sem isso, TODO aluno ativo virava
    "inscrito" em QUALQUER trilha (ex: a Trilha Pocket, que só tem uma
    turma de teste associada na Ludos, aparecia com as 22 turmas da
    Secretaria inteiras). None (curso ainda não sincronizado em
    /report/courses) = sem filtro, mantém o comportamento anterior.

    `todos_modulos`: nomes ("1. Boas-vindas...") de todos os módulos do
    curso, na ordem — entram no rollup por módulo mesmo com 0 estudantes,
    pra o gráfico de distribuição mostrar a trilha inteira (os 20 módulos)
    e não só os que já têm alguém.

    `categorias`: categoria de cada grupo (montar_categorias_por_grupo).
    A categoria do curso (CURSOS) decide em que instituição tudo entra."""
    categorias = categorias or {}
    categoria_curso = CURSOS.get(trilha_id, {}).get("categoria", "secretaria")
    usa_escola = curso_usa_escola(trilha_id)
    inscritos_ids: dict[str, set] = defaultdict(set)
    engaged_ids: dict[str, set] = defaultdict(set)
    completed_ids: dict[str, set] = defaultdict(set)
    module_counts: dict[str, Counter] = defaultdict(Counter)
    # turma_stats: por GroupName exato (o que a Ludos manda) — vira a
    # tabela de turmas do dashboard, uma linha por turma.
    # escola_stats: turma_stats agrupado pelo nome real da escola via
    # GROUPNAME_TO_SCHOOL (app/institutions.py) — vira o KPI "Total de
    # Escolas", o mapa e o ranking. Sem entrada na tabela, cada turma
    # continua sendo sua própria "escola" (mesmo valor nos dois dicts).
    def _nova_stat():
        return {"inscritos": set(), "engajados": set(), "concluintes": set(),
                "pontuacao_total": 0.0, "pontuacao_n": 0}
    turma_stats: dict[str, dict] = defaultdict(_nova_stat)
    escola_stats: dict[str, dict] = defaultdict(_nova_stat)
    # Uma escola real pode agregar turmas de instituições diferentes só se
    # o cadastro em GROUPNAME_TO_INSTITUTION estiver inconsistente — rastreia
    # de fato em qual(is) instituição(ões) cada escola apareceu, em vez de
    # tentar recalcular get_institution() em cima do nome já agregado da
    # escola (que não é um GroupName válido pra bater no mapeamento).
    escola_institutions: dict[str, set] = defaultdict(set)
    # Garante que 'todas' sempre existe, mesmo com payload vazio — assim
    # o rollup geral sempre grava um snapshot fresco (ainda que zerado)
    # e o /overview nunca mostra um sync antigo como se fosse o mais recente.
    inscritos_ids["todas"]

    # --- Base de "inscritos": TODO aluno ativo do /report/players conta,
    # mesmo que ainda não tenha tocado na trilha. A Ludos só cria uma linha
    # em /report/performance quando o aluno JÁ iniciou o curso (progression
    # > 0 sempre) — não existe ali um estado "atribuído com 0% de progresso".
    # Sem esta base, "inscritos" ficava, na prática, igual a "engajados"
    # (daí a taxa de engajamento aparecer sempre 100%), e turmas inteiras
    # que ainda não começaram a trilha sumiam do rollup por escola/turma.
    # Restrita às turmas de fato associadas a essa trilha em
    # /report/courses[].groups[] (grupos_da_trilha) — sem isso, um aluno
    # de qualquer turma da Secretaria virava "inscrito" até na Pocket.
    for external_id, extra in player_extra.items():
        student_account = students_by_id.get(external_id)
        if _fora_da_contagem(student_account, liberados):
            continue
        # Sem vínculo de curso conhecido (courses ainda não sincronizado),
        # vale o grupo principal, como antes.
        grupo = _grupo_do_curso(
            extra, grupos_da_trilha, categoria_curso, categorias,
            aceita_principal=grupos_da_trilha is None,
        )
        if grupo is None:
            continue
        group_name = grupo["group_name"]
        inst = categoria_curso
        for scope in (inst, "todas"):
            inscritos_ids[scope].add(external_id)
        turma_stats[group_name]["inscritos"].add(external_id)
        # "Sem Turma" (aluno real, mas ainda sem turma cadastrada na Ludos)
        # não é uma escola — não entra no KPI "Total de Escolas" nem no
        # mapa/ranking. O aluno continua contando nos totais gerais acima.
        # Curso sem escola (CVP) não tem esse nível.
        if usa_escola and group_name != "Sem Turma":
            escola_nome = get_school_display_name(group_name)
            escola_stats[escola_nome]["inscritos"].add(external_id)
            escola_institutions[escola_nome].add(inst)

    for perf in performance:
        course_id = _field(perf, "courseId", "CourseId", "course_id", "id_curso")
        if course_id is not None and str(course_id) != trilha_id:
            continue

        external_id = str(_field(perf, "playerId", "player_id", "id", "PlayerId", default=""))
        if not external_id:
            continue

        # Só exclui aluno BLOQUEADO na Ludos (menos o bloqueio de fim de
        # programa, ver BLOQUEIO_FIM_PROGRAMA). INACTIVE (nunca logou, mas
        # ainda não foi bloqueado) continua contando — ele é "cadastrado
        # mas sem primeiro acesso", não um aluno de semestre encerrado.
        # Conta de professor/gestor (is_staff) também nunca conta como
        # aluno, mesmo tendo algum registro de "performance" na trilha.
        student_account = students_by_id.get(external_id)
        if _fora_da_contagem(student_account, liberados):
            continue

        # Turma (GroupName) e pontuação não vêm no /report/performance — a
        # Ludos só manda isso no /report/players, casado pelo mesmo playerId.
        extra = player_extra.get(external_id, {})
        grupo = _grupo_do_curso(
            extra, grupos_da_trilha, categoria_curso, categorias, aceita_principal=True,
        )
        if grupo is None:
            continue
        group_name = grupo["group_name"]
        inst = categoria_curso

        progress = float(_field(perf, "progression", "progress", "progress_pct", "Complete", default=0) or 0)
        # Dado real de /report/play/course (ver rebuild_metrics) — None
        # quando ainda não sincronizamos jogada nenhuma pra esse aluno
        # nesse curso; nesse caso ele não entra na distribuição por módulo
        # (mas continua contando em inscritos/engajados normalmente).
        module_name = module_by_student.get(external_id)
        pontuacao = extra.get("pontuacao")
        status = "concluido" if progress >= 100 else ("engajado" if progress > 0 else "inscrito")

        # startDate/endDate reais da Ludos, quando existem, são mais confiáveis
        # que "agora" pra marcar quando o aluno começou/terminou.
        started_raw = _field(perf, "startDate", "started_at")
        completed_raw = _field(perf, "endDate", "completed_at")

        for scope in (inst, "todas"):
            # Já foi contado como inscrito no laço de player_extra acima —
            # exceto quando este external_id só existe aqui por causa do
            # fallback de "missing_ids" em rebuild_metrics (payload de
            # /report/players cortado pela cota nesta rodada). O .add()
            # é idempotente (é um set), então repetir não tem custo.
            inscritos_ids[scope].add(external_id)
            if progress > 0:
                engaged_ids[scope].add(external_id)
                if module_name:
                    module_counts[scope][module_name] += 1
            if progress >= 100:
                completed_ids[scope].add(external_id)

        gs_alvo = [turma_stats[group_name]]
        if usa_escola and group_name != "Sem Turma":
            escola_nome = get_school_display_name(group_name)
            escola_institutions[escola_nome].add(inst)
            gs_alvo.append(escola_stats[escola_nome])
        for gs in gs_alvo:
            gs["inscritos"].add(external_id)
            if progress > 0:
                gs["engajados"].add(external_id)
            if progress >= 100:
                gs["concluintes"].add(external_id)
            if pontuacao is not None:
                gs["pontuacao_total"] += float(pontuacao)
                gs["pontuacao_n"] += 1

        # Vincula o aluno à escola/turma e grava o progresso individual dele
        school, turma = _get_or_create_school_turma(
            db, school_turma_cache, group_name,
            grupo.get("group_id"), grupo.get("integration_code"),
        )
        student = students_by_id.get(external_id)
        if student is not None:
            student.school_id = school.id
            student.turma_id = turma.id
            _upsert_progress(
                db, student.id, trilha_id, trilha_nome, progress, status,
                started_at=_parse_iso(started_raw), completed_at=_parse_iso(completed_raw),
                modulo_atual=module_name,
            )

    now = dt.datetime.now(dt.timezone.utc)

    # --- Rollup geral (por instituição + 'todas') ---
    for scope in inscritos_ids:
        total_inscritos = len(inscritos_ids[scope])
        total_engajados = len(engaged_ids[scope] & inscritos_ids[scope])
        total_concluintes = len(completed_ids[scope] & inscritos_ids[scope])

        db.add(MetricSnapshot(
            snapshot_date=now,
            scope_type="geral",
            scope_id=f"trilha_{trilha_id}",
            scope_label=trilha_nome,
            institution=scope,
            trilha_id=trilha_id,
            inscritos=total_inscritos,
            engajados=total_engajados,
            concluintes=total_concluintes,
            taxa_ativacao=round(100 * total_engajados / total_inscritos, 2) if total_inscritos else 0.0,
            taxa_conclusao=round(100 * total_concluintes / total_inscritos, 2) if total_inscritos else 0.0,
            taxa_retencao=round(100 * total_concluintes / total_engajados, 2) if total_engajados else 0.0,
        ))

    # --- Rollup por módulo (por instituição + 'todas') ---
    for scope in inscritos_ids:
        for mod_name in todos_modulos or []:
            module_counts[scope].setdefault(mod_name, 0)
    for scope, counts in module_counts.items():
        total_com_modulo = sum(counts.values()) or 1
        for mod_name, count in counts.items():
            db.add(MetricSnapshot(
                snapshot_date=now,
                scope_type="trilha",
                scope_id=mod_name,
                scope_label=f"Módulo {mod_name}",
                institution=scope,
                trilha_id=trilha_id,
                inscritos=len(inscritos_ids[scope]),
                engajados=count,
                concluintes=0,
                taxa_ativacao=round(100 * count / total_com_modulo, 2),
                taxa_conclusao=0.0,
                taxa_retencao=0.0,
            ))

    # --- Rollup por turma (instituição real da turma + 'todas') — uma
    # linha por GroupName exato, usada na tabela de turmas do dashboard. ---
    for group_name, gs in turma_stats.items():
        inst = categoria_curso
        n_inscritos = len(gs["inscritos"])
        n_engajados = len(gs["engajados"])
        n_concluintes = len(gs["concluintes"])
        pontuacao_media = round(gs["pontuacao_total"] / gs["pontuacao_n"], 2) if gs["pontuacao_n"] else 0.0

        for scope in {inst, "todas"}:
            db.add(MetricSnapshot(
                snapshot_date=now,
                scope_type="turma",
                scope_id=group_name,
                scope_label=group_name,
                institution=scope,
                trilha_id=trilha_id,
                inscritos=n_inscritos,
                engajados=n_engajados,
                concluintes=n_concluintes,
                taxa_ativacao=round(100 * n_engajados / n_inscritos, 2) if n_inscritos else 0.0,
                taxa_conclusao=round(100 * n_concluintes / n_inscritos, 2) if n_inscritos else 0.0,
                taxa_retencao=round(100 * n_concluintes / n_engajados, 2) if n_engajados else 0.0,
                pontuacao_media=pontuacao_media,
            ))

    # --- Rollup por escola real (turmas agregadas via GROUPNAME_TO_SCHOOL)
    # — usada no KPI "Total de Escolas", mapa e ranking. ---
    for escola_nome, gs in escola_stats.items():
        n_inscritos = len(gs["inscritos"])
        n_engajados = len(gs["engajados"])
        n_concluintes = len(gs["concluintes"])
        pontuacao_media = round(gs["pontuacao_total"] / gs["pontuacao_n"], 2) if gs["pontuacao_n"] else 0.0

        for scope in escola_institutions[escola_nome] | {"todas"}:
            db.add(MetricSnapshot(
                snapshot_date=now,
                scope_type="escola",
                scope_id=escola_nome,
                scope_label=escola_nome,
                institution=scope,
                trilha_id=trilha_id,
                inscritos=n_inscritos,
                engajados=n_engajados,
                concluintes=n_concluintes,
                taxa_ativacao=round(100 * n_engajados / n_inscritos, 2) if n_inscritos else 0.0,
                taxa_conclusao=round(100 * n_concluintes / n_inscritos, 2) if n_inscritos else 0.0,
                taxa_retencao=round(100 * n_concluintes / n_engajados, 2) if n_engajados else 0.0,
                pontuacao_media=pontuacao_media,
            ))

    logger.info(
        "%s recalculada: %s inscritos únicos, %s engajados, %s turmas, %s escolas",
        trilha_nome,
        len(inscritos_ids.get("todas", set())),
        len(engaged_ids.get("todas", set()) & inscritos_ids.get("todas", set())),
        len(turma_stats),
        len(escola_stats),
    )


def calcular_alerta_aluno(last_access: "dt.datetime | None", agora: "dt.datetime | None" = None) -> tuple:
    """
    Calcula o alerta de inatividade de UM aluno a partir do último acesso.
    Devolve (dias_sem_acesso, alerta: bool, motivo: str|None):
      - last_access nulo -> aluno nunca logou -> sempre em alerta
      - dias_sem_acesso > DIAS_LIMITE_INATIVIDADE -> em alerta
      - caso contrário -> sem alerta (motivo None)
    """
    agora = agora or dt.datetime.now(dt.timezone.utc)
    if last_access is None:
        return None, True, "Nunca acessou"
    dias = (agora - last_access).days
    if dias > DIAS_LIMITE_INATIVIDADE:
        return dias, True, f"Sem acesso há {dias} dias"
    return dias, False, None


def _aplicar_ultimo_acesso(db: Session, students_by_id: dict[str, Student], login_log: list) -> None:
    """
    Recebe o log de acesso cru ([{idPlayer, dtLog, txData}, ...]) e grava
    em cada Student o dtLog MAIS RECENTE (um mesmo aluno aparece uma vez
    por login que já fez, então precisa pegar o máximo por idPlayer).
    Assume que o endpoint devolve o histórico completo a cada chamada —
    se um dia a Ludos passar a mandar só os logins novos, essa lógica
    de "pega o maior" deixa de ser suficiente e precisaria acumular
    entre sincronizações em vez de substituir.
    """
    ultimo_por_aluno: dict[str, "dt.datetime"] = {}
    for registro in login_log:
        external_id = str(_field(registro, "idPlayer", "playerId", "player_id", default=""))
        if not external_id:
            continue
        dt_log = _parse_iso(_field(registro, "dtLog", "dt_log", "logDate"))
        if dt_log is None:
            continue
        atual = ultimo_por_aluno.get(external_id)
        if atual is None or dt_log > atual:
            ultimo_por_aluno[external_id] = dt_log

    for external_id, ultimo_acesso in ultimo_por_aluno.items():
        student = students_by_id.get(external_id)
        if student is not None:
            student.last_access = ultimo_acesso


def rebuild_metrics(db: Session) -> None:
    """
    Recalcula os agregados de TODAS as trilhas em TRILHAS (hoje: Saldo+ e
    Pocket): extrai dinamicamente escolas/turmas (GroupName) por trilha,
    vincula cada aluno à sua turma e grava o progresso individual dele —
    além dos rollups gerais, por módulo e por escola/turma (cada um
    também por instituição), usados no dashboard, com trilha_id marcado
    em cada linha pra não misturar números de trilhas diferentes.

    A distribuição por módulo vem de /report/play/course (jogadas reais
    por aluno/módulo/atividade, sincronizado por trilha em
    sync_job.py:_sync_play_course) — /report/performance não tem módulo,
    só o progresso da trilha inteira. Ver _build_module_by_student.
    """
    players = _latest_payload(db, "/report/players") or []
    performance = _latest_payload(db, "/report/performance") or []
    login_log = _latest_payload(db, "/report/logs") or []
    courses = _latest_payload(db, "/report/courses") or []
    module_positions_por_trilha = _build_module_positions(courses)
    # None quando /report/courses ainda não foi sincronizado nenhuma vez —
    # nesse caso _process_trilha não filtra por turma (comportamento antigo),
    # em vez de zerar tudo por falta desse dado auxiliar.
    grupos_por_trilha = _build_trilha_groups(courses) if courses else None
    categorias = montar_categorias_por_grupo(courses)
    module_por_aluno_por_trilha = {
        trilha_id: _build_module_by_student(
            _latest_payload(db, f"/report/play/course/{trilha_id}") or [],
            module_positions_por_trilha.get(trilha_id, {}),
        )
        for trilha_id in TRILHAS
    }

    # Um cache só, criado antes e reaproveitado tanto pra vincular turma
    # de cada aluno (mesmo que ele nunca apareça em performance) quanto
    # pro laço de cada trilha depois — evita School/Turma duplicada pro
    # mesmo GroupName.
    school_turma_cache: dict = {}
    students_by_id, player_extra = _upsert_students(db, players, school_turma_cache, categorias)

    # Se /report/players veio cortado pela cota da Ludos nesta rodada (ver
    # LudosClient._get_single), students_by_id só cobre quem apareceu no
    # payload parcial. Sem isso, um aluno BLOCKED/staff de uma sincronização
    # anterior que não caiu nesse recorte ficaria de fora do dict e
    # _process_trilha deixaria de filtrá-lo (a checagem lá só exclui quando
    # encontra o Student), voltando a contar como ativo/engajado por engano.
    # Complementamos com quem já existe no banco, usando o último status
    # conhecido, pra manter o filtro "fail closed" em vez de "fail open".
    performance_ids = {
        str(_field(perf, "playerId", "player_id", "id", "PlayerId", default=""))
        for perf in performance
    }
    missing_ids = performance_ids - students_by_id.keys()
    missing_ids.discard("")
    if missing_ids:
        rows_existentes = db.execute(
            select(Student).where(Student.external_id.in_(missing_ids))
        ).scalars().all()
        for s in rows_existentes:
            students_by_id[s.external_id] = s

    _aplicar_ultimo_acesso(db, students_by_id, login_log)
    liberados = ids_liberados_antes_do_encerramento(db)

    for trilha_id, trilha_nome in TRILHAS.items():
        _process_trilha(
            db, performance, trilha_id, trilha_nome,
            player_extra, students_by_id, school_turma_cache,
            module_por_aluno_por_trilha.get(trilha_id, {}),
            grupos_por_trilha.get(trilha_id, set()) if grupos_por_trilha is not None else None,
            [nome for _, nome in sorted(module_positions_por_trilha.get(trilha_id, {}).values())],
            categorias, liberados,
        )

    _limpar_snapshots_antigos(db)
    db.commit()


def carregar_categorias_por_grupo(db: Session) -> dict[str, str]:
    """Categoria de cada grupo a partir do último /report/courses — pros
    endpoints que classificam aluno/turma fora do rebuild (alertas,
    usuários ativos, relatórios)."""
    return montar_categorias_por_grupo(_latest_payload(db, "/report/courses") or [])


def _limpar_snapshots_antigos(db: Session) -> None:
    """Apaga MetricSnapshot mais velho que METRIC_SNAPSHOT_RETENTION_DAYS.
    Só o snapshot_date mais recente por trilha é lido pelo dashboard hoje
    (ver _latest_date_for_trilha em app/routers/dashboard.py) — sem essa
    limpeza, cada sync (geral + módulo + escola/turma, x instituição, x
    trilha) empilha um lote novo de linhas pra sempre. Roda a cada
    rebuild_metrics(), então nunca deixa a tabela crescer além da janela
    de retenção configurada."""
    cutoff = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=settings.metric_snapshot_retention_days)
    resultado = db.execute(delete(MetricSnapshot).where(MetricSnapshot.snapshot_date < cutoff))
    if resultado.rowcount:
        logger.info("Limpeza de metric_snapshot: %s linhas com mais de %sd removidas.",
                     resultado.rowcount, settings.metric_snapshot_retention_days)