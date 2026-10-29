from datetime import date, datetime
from typing import Optional

from sqlalchemy import String, Integer, Float, Date, DateTime, ForeignKey, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy import Table, Column

from app.database import Base

# Associação many-to-many entre turmas e gestores (students que são gestores)
turma_manager = Table(
    "turma_manager",
    Base.metadata,
    Column("turma_id", ForeignKey("turma.id"), primary_key=True),
    Column("manager_id", ForeignKey("student.id"), primary_key=True),
)


# ======================================================================
# CAMADA 1 — RAW (aterrissagem): guarda a resposta crua da Ludos em JSONB.
# Nada é descartado aqui; serve de auditoria e permite reprocessar
# métricas sem bater na API de novo caso a regra de negócio mude.
# ======================================================================

class RawLudosSnapshot(Base):
    __tablename__ = "raw_ludos_snapshot"

    id: Mapped[int] = mapped_column(primary_key=True)
    endpoint: Mapped[str] = mapped_column(String(120), index=True)  # ex: "/report/players"
    params: Mapped[dict] = mapped_column(JSONB, default=dict)
    payload: Mapped[dict] = mapped_column(JSONB)
    fetched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )


class SyncLog(Base):
    """Log operacional de cada rodada de sincronização, por endpoint."""
    __tablename__ = "sync_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    endpoint: Mapped[str] = mapped_column(String(120))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(20))  # "sucesso" | "erro" | "em_andamento"
    records_ingested: Mapped[int] = mapped_column(Integer, default=0)
    error_message: Mapped[Optional[str]] = mapped_column(String(1000), nullable=True)


# ======================================================================
# CAMADA 2 — PROCESSADA: tabelas tipadas, alimentadas a partir do RAW.
# É o que os endpoints REST leem — leitura rápida, sem reprocessar JSON
# a cada requisição do dashboard.
# ======================================================================

class School(Base):
    __tablename__ = "school"

    id: Mapped[int] = mapped_column(primary_key=True)
    external_id: Mapped[str] = mapped_column(String(60), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(200))
    regional: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)

    turmas: Mapped[list["Turma"]] = relationship(back_populates="school")


class Turma(Base):
    __tablename__ = "turma"

    id: Mapped[int] = mapped_column(primary_key=True)
    # external_id continua sendo o GroupName (nome da turma na Ludos) —
    # é a chave usada pra ACHAR a turma (compatibilidade com o que já
    # existe no banco). ludos_group_id/integration_code abaixo são a
    # identidade estável por ID: sobrevivem a um rename de turma na
    # Ludos, o nome não. Nullable porque turmas criadas antes dessas
    # colunas existirem só ganham o valor no próximo sync que as citar.
    external_id: Mapped[str] = mapped_column(String(60), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(120))
    school_id: Mapped[int] = mapped_column(ForeignKey("school.id"))
    ludos_group_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    integration_code: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)

    school: Mapped["School"] = relationship(back_populates="turmas")
    # gestores/teachers linked to this turma (many-to-many with Student)
    managers: Mapped[list["Student"]] = relationship(
        "Student",
        secondary="turma_manager",
        back_populates="managed_turmas",
    )


class Student(Base):
    __tablename__ = "student"

    id: Mapped[int] = mapped_column(primary_key=True)
    external_id: Mapped[str] = mapped_column(String(60), unique=True, index=True)  # player id na Ludos
    login: Mapped[str] = mapped_column(String(150))
    name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    school_id: Mapped[Optional[int]] = mapped_column(ForeignKey("school.id"), nullable=True)
    turma_id: Mapped[Optional[int]] = mapped_column(ForeignKey("turma.id"), nullable=True)
    enrolled_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    # Status da CONTA do aluno na Ludos: "ACTIVE" | "BLOCKED" | "INACTIVE".
    # Vem de /report/players (campo "status"). Não confundir com o
    # status de progresso em StudentProgress, que é sobre a trilha, não
    # sobre a conta. Quando um semestre termina, a Ludos costuma marcar
    # os alunos antigos como BLOCKED — é esse campo que o dashboard usa
    # pra mostrar só quem está ativo no período corrente.
    account_status: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    # Pontuação e moedas individuais (campos "score"/"coins" da Ludos,
    # em /report/players) — usados pro ranking de alunos por turma.
    pontos: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    moedas: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    # Último login (campo "dtLog" do log de acesso da Ludos — ver
    # app/ludos_client.py:LOGIN_LOG_PATH). Usado pelo Sistema de Alertas
    # pra calcular dias sem acessar. None = nunca fez login.
    last_access: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    # True quando a conta não tem gestor acima dela na Ludos (managerId
    # 0/ausente e managerLogin nulo em /report/players) — sinal de que é
    # uma conta de professor/coordenador/staff, não de aluno de verdade
    # (aluno real sempre tem o professor responsável como managerId).
    # Usado pra excluir essas contas do Sistema de Alertas e dos KPIs.
    is_staff: Mapped[bool] = mapped_column(default=False)

    progress_records: Mapped[list["StudentProgress"]] = relationship(back_populates="student")
    # turmas que este gestor gerencia (many-to-many com Turma)
    managed_turmas: Mapped[list["Turma"]] = relationship(
        "Turma",
        secondary="turma_manager",
        back_populates="managers",
    )


class StudentProgress(Base):
    """
    Estado atual (não histórico) de um aluno em uma trilha/módulo.
    Sobrescrita a cada sincronização. Para série histórica agregada,
    use MetricSnapshot abaixo.
    """
    __tablename__ = "student_progress"

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("student.id"), index=True)
    trail_external_id: Mapped[str] = mapped_column(String(60), index=True)
    trail_name: Mapped[str] = mapped_column(String(200))
    progress_pct: Mapped[float] = mapped_column(Float, default=0.0)
    status: Mapped[str] = mapped_column(String(40))  # campo cru da Ludos — não usar sozinho como engajamento
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    # Módulo mais avançado do aluno nessa trilha, já formatado ("1. Boas-
    # vindas...") — mesmo dado real de /report/play/course usado na
    # distribuição por módulo do dashboard (ver
    # app/ingestion/transform.py:_build_module_by_student). Null quando
    # ainda não sincronizamos nenhuma jogada dele nesse curso.
    modulo_atual: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    student: Mapped["Student"] = relationship(back_populates="progress_records")


class MetricSnapshot(Base):
    """
    Rollup agregado, recalculado a cada sincronização — é o que a API
    lê diretamente para responder rápido ao dashboard.

    scope_type: 'geral' | 'escola' | 'turma' | 'trilha'
    scope_id:   external_id do escopo (ou 'geral')
    """
    __tablename__ = "metric_snapshot"

    id: Mapped[int] = mapped_column(primary_key=True)
    snapshot_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    scope_type: Mapped[str] = mapped_column(String(20), index=True)
    scope_id: Mapped[str] = mapped_column(String(60), index=True)
    scope_label: Mapped[str] = mapped_column(String(200))

    # 'todas' | 'secretaria' | 'cvp' — ver app/institutions.py para o
    # mapeamento de GroupName -> instituição. Toda linha (geral, escola
    # ou módulo) é gravada tanto para "todas" quanto para a instituição
    # real do registro, permitindo filtrar sem reprocessar o JSON bruto.
    institution: Mapped[str] = mapped_column(String(20), default="todas", index=True)

    # ID da trilha na Ludos (ex: "41" = Trilha Saldo+, "43" = Trilha
    # Pocket) — cada trilha é um curso separado na Ludos, com seus
    # próprios inscritos/engajados. Ver app/ingestion/transform.py:TRILHAS.
    trilha_id: Mapped[str] = mapped_column(String(20), default="41", index=True)

    inscritos: Mapped[int] = mapped_column(Integer, default=0)
    engajados: Mapped[int] = mapped_column(Integer, default=0)
    concluintes: Mapped[int] = mapped_column(Integer, default=0)

    taxa_ativacao: Mapped[float] = mapped_column(Float, default=0.0)
    taxa_conclusao: Mapped[float] = mapped_column(Float, default=0.0)
    taxa_retencao: Mapped[float] = mapped_column(Float, default=0.0)
    pontuacao_media: Mapped[float] = mapped_column(Float, default=0.0)


class Ga4MetricaDiaria(Base):
    """
    Uso da plataforma vindo do Google Analytics 4 (tag da Ludos em
    saldo.ludos.pro), uma linha por dia x recorte x valor da dimensão.
    Recalculada a cada sync pros últimos dias (ver
    app/ingestion/ga4_sync.py) — o GA4 ainda ajusta os números de dias
    recentes, então nunca dá pra gravar um dia uma vez só e esquecer.

    recorte:  'dia_hora'          -> dimensao = hora ("00".."23")
              'dispositivo'       -> dimensao = desktop | mobile | tablet
              'tela'              -> dimensao = nome da tela ("Cursos - Saldo+")
              'novos_recorrentes' -> dimensao = new | returning
              'total'             -> dimensao = "total" (o site inteiro no dia)
              'evento'            -> dimensao = nome do evento ("page_view")

    usuarios_ativos é por dia: somar vários dias conta a mesma pessoa
    uma vez por dia em que ela acessou (usuários-dia), não pessoas únicas.
    novos_usuarios (primeiro acesso no dia), sessões, visualizações,
    eventos e tempo de engajamento podem ser somados.
    """
    __tablename__ = "ga4_metrica_diaria"
    __table_args__ = (UniqueConstraint("data", "recorte", "dimensao", name="uq_ga4_metrica_diaria"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    data: Mapped[date] = mapped_column(Date, index=True)
    recorte: Mapped[str] = mapped_column(String(30), index=True)
    dimensao: Mapped[str] = mapped_column(String(200))
    usuarios_ativos: Mapped[int] = mapped_column(Integer, default=0)
    sessoes: Mapped[int] = mapped_column(Integer, default=0)
    visualizacoes: Mapped[int] = mapped_column(Integer, default=0)
    novos_usuarios: Mapped[int] = mapped_column(Integer, default=0)
    eventos: Mapped[int] = mapped_column(Integer, default=0)
    tempo_engajamento_seg: Mapped[float] = mapped_column(Float, default=0.0)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# ======================================================================
# CAMADA 3 — ACESSO: quem pode logar no dashboard e com qual papel.
# Não tem relação nenhuma com os dados da Ludos — é só controle de
# acesso à própria aplicação.
# ======================================================================

class User(Base):
    # "users", não "user" — "user" é palavra reservada no Postgres.
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    # "admin" | "gestor" | "usuario" — sem enum no banco de propósito:
    # criar um papel novo no futuro é só usar a string, sem migration.
    # A validação de quais papéis existem fica no código (app/auth.py).
    role: Mapped[str] = mapped_column(String(20), default="usuario")
    is_active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_login: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)