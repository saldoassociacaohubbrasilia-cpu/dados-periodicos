"""Planilha de performance dos estudantes da SEEDF (Trilha Saldo+), por escola:
todos os logins, a nota final da premiação de quem concluiu e onde parou quem não concluiu.
Lê (somente leitura) os últimos retornos crus da API Ludos gravados pelo sync.

Uso: python scripts/premiacao/performance_por_escola.py SAIDA.xlsx [RANKING.xlsx]
  RANKING.xlsx (opcional) = planilha do ranking_alunos.py, para trazer a posição oficial."""
import sys, os, datetime as dt
from collections import defaultdict
from zoneinfo import ZoneInfo
sys.path.insert(0, os.getcwd())

from sqlalchemy import text
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter
from openpyxl.formatting.rule import DataBarRule
from openpyxl.worksheet.table import Table, TableStyleInfo

from app.database import SessionLocal
from app.models import Student
from app.institutions import get_school_display_name, montar_categorias_por_grupo, is_conta_teste
from app.ingestion.transform import (
    _corrigir_ordem_modulos, _upsert_students, _build_trilha_groups, _build_module_positions,
    _build_module_by_student, _grupo_do_curso, calcular_alerta_aluno,
)

TRILHA = "41"
BRT = ZoneInfo("America/Sao_Paulo")
OUT = sys.argv[1]
RANKING = sys.argv[2] if len(sys.argv) > 2 else None
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _status_bloqueio import status_antes_do_bloqueio  # noqa: E402

db = SessionLocal()
db.execute(text("SET TRANSACTION READ ONLY"))

def latest(ep):
    return db.execute(text("SELECT payload, fetched_at FROM raw_ludos_snapshot WHERE endpoint=:e "
                           "ORDER BY fetched_at DESC LIMIT 1"), {"e": ep}).one()

players, f_players = latest("/report/players")
perf_all, _ = latest("/report/performance")
courses, _ = latest("/report/courses")
play, _ = latest(f"/report/play/course/{TRILHA}")
status_antes_do_bloqueio(db, players)  # bloqueio de fim de programa (30/11/2026) não tira ninguém da lista

categorias = montar_categorias_por_grupo(courses)
grupos_41 = _build_trilha_groups(courses).get(TRILHA)
modulo_map = _build_module_positions(courses).get(TRILHA, {})
modulo_por_aluno = _build_module_by_student(play, modulo_map)
total_modulos = len(modulo_map)

# Mesma regra de "aluno de verdade" do dashboard: status/is_staff do banco.
students = {s.external_id: s for s in db.execute(
    __import__("sqlalchemy").select(Student)).scalars()}

# player_extra igual ao transform, sem gravar nada (reconstruído aqui).
def extra_de(p):
    grupos = [{"group_name": str(g["groupName"]).strip(), "group_id": g.get("groupId"),
               "integration_code": g.get("integrationCode")}
              for g in (p.get("groups") or []) if g.get("groupName")]
    from app.institutions import is_excluded_group
    prim = next((g for g in grupos if not is_excluded_group(g["group_name"])), grupos[0] if grupos else {})
    return {"group_name": prim.get("group_name"), "group_id": prim.get("group_id"),
            "integration_code": prim.get("integration_code"), "grupos": grupos}

perf = {str(x["playerId"]): x for x in perf_all if str(x.get("courseId")) == TRILHA}

# Jogadas por aluno: atividades concluídas, tempo, última atividade.
jog = {}
for p in play:
    pid = str(p.get("playerId"))
    concl, tempo, ultima, ultima_aid, best = set(), 0, None, None, {}
    for m in p.get("modules") or []:
        for a in m.get("activities") or []:
            for j in a.get("plays") or []:
                tempo += j.get("duration") or 0
                if j.get("completed"):
                    concl.add(a.get("activityId"))
                    best[a.get("activityId")] = max(best.get(a.get("activityId"), 0), j.get("performance") or 0)
                d = str(j.get("startDate") or "")[:19]
                if d and (ultima is None or d > ultima):
                    ultima, ultima_aid = d, a.get("activityId")
    jog[pid] = {"concluidas": len(concl), "tempo_min": round(tempo / 60, 1), "best": best, "ultima_aid": ultima_aid,
                "ultima": dt.datetime.fromisoformat(ultima) if ultima else None}

# atividades da trilha por módulo (ordem oficial) — para a nota final da premiação
_curso = next(c for c in courses if str(c["courseId"]) == TRILHA)
ATIV_POR_MOD = [[a["activityId"] for a in m["activities"]] for m in _corrigir_ordem_modulos(TRILHA, _curso["modules"])]
N_ATIV = sum(len(x) for x in ATIV_POR_MOD)
NOME_ATIV = {a["activityId"]: (pos, a["activityName"].strip()) for pos, m in enumerate(_corrigir_ordem_modulos(TRILHA, _curso["modules"]), 1) for a in m["activities"]}

def nota_final(best):
    """Premissa 1: média dos 20 módulos (cada um = média das melhores notas das atividades). Só com as 87 concluídas."""
    if any(a not in best for mod in ATIV_POR_MOD for a in mod): return None
    return sum(sum(best[a] for a in mod) / len(mod) for mod in ATIV_POR_MOD) / len(ATIV_POR_MOD)

posicao_oficial = {}
if RANKING:
    from openpyxl import load_workbook
    _rows = list(load_workbook(RANKING, read_only=True)["Ranking"].iter_rows(values_only=True))
    _h = next(i for i, r in enumerate(_rows) if r and "ID Ludos" in r)
    _c = _rows[_h]
    for r in _rows[_h + 1:]:
        if r and r[_c.index("ID Ludos")] is not None:
            posicao_oficial[str(r[_c.index("ID Ludos")])] = (int(r[_c.index("Posição")]), r[_c.index("Status")])

def data_local(v):
    if not v: return None
    t = str(v).replace("Z", "+00:00")
    d = dt.datetime.fromisoformat(t)
    if d.tzinfo: d = d.astimezone(BRT)
    return d.replace(tzinfo=None)

linhas = []
for p in players:
    pid = str(p["playerId"])
    s = students.get(pid)
    # status de /report/players já sem o bloqueio de fim de programa (ver _status_bloqueio.py)
    if s is None or p.get("status") == "BLOCKED" or s.is_staff or is_conta_teste(p.get("login")):
        continue
    grupo = _grupo_do_curso(extra_de(p), grupos_41, "secretaria", categorias,
                            aceita_principal=pid in perf)
    if grupo is None or grupo["group_name"] == "Sem Turma":
        continue
    turma = grupo["group_name"]
    pf = perf.get(pid, {})
    prog = float(pf.get("progression") or 0)
    j = jog.get(pid, {})
    situacao = "Concluiu" if prog >= 100 else ("Em andamento" if prog > 0 else "Não iniciou")
    dias, alerta, motivo = calcular_alerta_aluno(s.last_access)
    linhas.append({
        "Escola": get_school_display_name(turma),
        "Turma": turma,
        "Estudante": p.get("playerName") or p.get("login"),
        "Login": p.get("login"),
        "Status da conta": {"ACTIVE": "Ativa", "INACTIVE": "Nunca ativou"}.get(p.get("status"), p.get("status")),
        "Situação na trilha": situacao,
        "Progresso": prog / 100,
        "Nota final (premiação)": (nf / 100) if (nf := nota_final(j.get("best", {}))) is not None and prog >= 100 else None,
        "Posição no ranking": posicao_oficial.get(pid, (None, None))[0],
        "Resultado no ranking": posicao_oficial.get(pid, (None, None))[1] or ("Não concluiu as 87 atividades" if prog > 0 else "Não iniciou"),
        "Módulo atual": modulo_por_aluno.get(pid, "—"),
        "Onde parou (última atividade jogada)": (f"Módulo {NOME_ATIV[j['ultima_aid']][0]} · {NOME_ATIV[j['ultima_aid']][1]}" if j.get("ultima_aid") in NOME_ATIV else "—"),
        "Atividades jogadas": pf.get("activitiesPlayed") or 0,
        "Atividades concluídas": j.get("concluidas", 0),
        "Desempenho 1ª tentativa": (pf["performanceFirst"] / 100) if pf.get("performanceFirst") is not None else None,
        "Melhor desempenho": (pf["performanceBest"] / 100) if pf.get("performanceBest") is not None else None,
        "Tempo na trilha (min)": j.get("tempo_min", 0),
        "Pontos (Ludos)": p.get("score") or 0,
        "Moedas": p.get("coins") or 0,
        "Início na trilha": data_local(pf.get("startDate")),
        "Conclusão": data_local(pf.get("endDate")),
        "Última atividade": j.get("ultima"),
        "Último acesso": s.last_access.astimezone(BRT).replace(tzinfo=None) if s.last_access else None,
        "Alerta": motivo or "—",
    })
db.rollback(); db.close()

ordem_sit = {"Concluiu": 0, "Em andamento": 1, "Não iniciou": 2}
linhas.sort(key=lambda l: (l["Escola"], l["Turma"], -l["Progresso"], l["Estudante"] or ""))
escolas = sorted({l["Escola"] for l in linhas})
turmas = sorted({(l["Escola"], l["Turma"]) for l in linhas})

# ---------------- estilos ----------------
NAVY, GREEN, GREY = "002364", "10B981", "F1F5F9"
F = lambda **k: Font(name="Arial", **k)
HDR_FILL = PatternFill("solid", fgColor=NAVY)
TOT_FILL = PatternFill("solid", fgColor="E2E8F0")
thin = Side(style="thin", color="CBD5E1")
COLS = list(linhas[0].keys())
FMT = {"Nota final (premiação)": "0.00%", "Pontos (Ludos)": "#,##0", "Progresso": "0.0%", "Desempenho 1ª tentativa": "0.0%", "Melhor desempenho": "0.0%",
       "Tempo na trilha (min)": "#,##0.0", "Pontos": "#,##0", "Moedas": "#,##0",
       "Início na trilha": "dd/mm/yyyy", "Conclusão": "dd/mm/yyyy",
       "Última atividade": "dd/mm/yyyy", "Último acesso": "dd/mm/yyyy hh:mm"}
WID = {"Nota final (premiação)": 12, "Posição no ranking": 10, "Resultado no ranking": 26, "Onde parou (última atividade jogada)": 48, "Escola": 16, "Turma": 24, "Estudante": 34, "Login": 32, "Status da conta": 14,
       "Situação na trilha": 16, "Progresso": 11, "Módulo atual": 38, "Atividades jogadas": 11,
       "Atividades concluídas": 12, "Desempenho 1ª tentativa": 13, "Melhor desempenho": 12,
       "Tempo na trilha (min)": 12, "Pontos": 9, "Moedas": 9, "Início na trilha": 12,
       "Conclusão": 12, "Última atividade": 12, "Último acesso": 16, "Alerta": 22}

def titulo(ws, texto, sub, ncols):
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=ncols)
    ws["A1"] = texto
    ws["A1"].font = F(size=14, bold=True, color="FFFFFF"); ws["A1"].fill = HDR_FILL
    ws["A1"].alignment = Alignment(vertical="center"); ws.row_dimensions[1].height = 26
    ws["A2"] = sub; ws["A2"].font = F(size=9, italic=True, color="64748B")

def cabecalho(ws, row, nomes):
    for i, n in enumerate(nomes, 1):
        c = ws.cell(row=row, column=i, value=n)
        c.font = F(bold=True, color="FFFFFF"); c.fill = HDR_FILL
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[row].height = 32

def tabela_alunos(ws, dados, start_row, nome_tabela):
    cols = COLS
    cabecalho(ws, start_row, cols)
    for r, l in enumerate(dados, start_row + 1):
        for ci, k in enumerate(cols, 1):
            c = ws.cell(row=r, column=ci, value=l[k]); c.font = F(size=10)
            if k in FMT: c.number_format = FMT[k]
            if k == "Alerta" and l[k] != "—": c.font = F(size=10, color="DC2626")
            if k == "Situação na trilha":
                c.font = F(size=10, bold=True, color={"Concluiu": "047857", "Em andamento": "1D4ED8"}.get(l[k], "64748B"))
    end = start_row + len(dados)
    ref = f"A{start_row}:{get_column_letter(len(cols))}{end}"
    t = Table(displayName=nome_tabela, ref=ref)
    t.tableStyleInfo = TableStyleInfo(name="TableStyleLight9", showRowStripes=True)
    ws.add_table(t)
    pc = get_column_letter(cols.index("Progresso") + 1)
    ws.conditional_formatting.add(f"{pc}{start_row+1}:{pc}{end}",
        DataBarRule(start_type="num", start_value=0, end_type="num", end_value=1, color=GREEN))
    for ci, k in enumerate(cols, 1):
        ws.column_dimensions[get_column_letter(ci)].width = WID.get(k, 12)
    ws.freeze_panes = ws.cell(row=start_row + 1, column=4)
    return end

gerado = f"Fonte: API Ludos (sync de {f_players.astimezone(BRT):%d/%m/%Y %H:%M}, horário de Brasília) · Trilha Saldo+ · SEEDF"

wb = Workbook()
ws_res = wb.active; ws_res.title = "Resumo por Escola"
ws_tur = wb.create_sheet("Resumo por Turma")
ws_all = wb.create_sheet("Todos os Estudantes")

# ---- Todos os Estudantes (base das fórmulas) ----
titulo(ws_all, "Todos os estudantes da SEEDF — Trilha Saldo+", gerado, len(COLS))
HR = 4
end_all = tabela_alunos(ws_all, linhas, HR, "Estudantes")
first, last = HR + 1, end_all
def col(nome):
    L = get_column_letter(COLS.index(nome) + 1)
    return f"'Todos os Estudantes'!${L}${first}:${L}${last}"
cE, cT, cS, cP, cC = col("Escola"), col("Turma"), col("Situação na trilha"), col("Progresso"), col("Atividades concluídas")
cD, cM, cTm, cA = col("Melhor desempenho"), col("Desempenho 1ª tentativa"), col("Tempo na trilha (min)"), col("Alerta")

RES_COLS = ["Estudantes", "Iniciaram", "Concluíram", "Não iniciaram", "% Engajamento", "% Conclusão",
            "Progresso médio", "Progresso médio (quem iniciou)", "Desempenho 1ª tentativa (média)",
            "Melhor desempenho (média)", "Atividades concluídas (média)", "Tempo médio na trilha (min)", "Em alerta"]
RES_FMT = ["#,##0", "#,##0", "#,##0", "#,##0", "0.0%", "0.0%", "0.0%", "0.0%", "0.0%", "0.0%", "0.0", "#,##0.0", "#,##0"]

def linha_resumo(ws, r, crit, crit_val_cell, first_col):
    """crit: lista de (range, celula_criterio). Escreve as fórmulas das colunas RES_COLS."""
    cs = ",".join(f"{rng},{cel}" for rng, cel in crit)
    L = lambda i: get_column_letter(first_col + i)
    f = [
        f"=COUNTIFS({cs})",
        f'=COUNTIFS({cs},{cS},"<>Não iniciou")',
        f'=COUNTIFS({cs},{cS},"Concluiu")',
        f"={L(0)}{r}-{L(1)}{r}",
        f"=IF({L(0)}{r}=0,0,{L(1)}{r}/{L(0)}{r})",
        f"=IF({L(0)}{r}=0,0,{L(2)}{r}/{L(0)}{r})",
        f"=IFERROR(AVERAGEIFS({cP},{cs}),0)",
        f'=IFERROR(AVERAGEIFS({cP},{cs},{cS},"<>Não iniciou"),0)',
        f'=IFERROR(AVERAGEIFS({cM},{cs},{cS},"<>Não iniciou"),0)',
        f'=IFERROR(AVERAGEIFS({cD},{cs},{cS},"<>Não iniciou"),0)',
        f'=IFERROR(AVERAGEIFS({cC},{cs},{cS},"<>Não iniciou"),0)',
        f'=IFERROR(AVERAGEIFS({cTm},{cs},{cS},"<>Não iniciou"),0)',
        f'=COUNTIFS({cs},{cA},"<>—")',
    ]
    for i, (v, fmt) in enumerate(zip(f, RES_FMT)):
        c = ws.cell(row=r, column=first_col + i, value=v); c.number_format = fmt; c.font = F(size=10)

# ---- Resumo por Escola ----
nc = 1 + len(RES_COLS)
titulo(ws_res, "Performance por escola — SEEDF · Trilha Saldo+", gerado, nc)
cabecalho(ws_res, HR, ["Escola"] + RES_COLS)
for r, e in enumerate(escolas, HR + 1):
    ws_res.cell(row=r, column=1, value=e).font = F(size=10, bold=True)
    linha_resumo(ws_res, r, [(cE, f"$A{r}")], None, 2)
rt = HR + 1 + len(escolas)
ws_res.cell(row=rt, column=1, value="TOTAL SEEDF").font = F(bold=True)
linha_resumo(ws_res, rt, [(cE, '"<>"')], None, 2)
for ci in range(1, nc + 1):
    c = ws_res.cell(row=rt, column=ci); c.fill = TOT_FILL; c.font = F(size=10, bold=True)
    c.border = Border(top=Side(style="medium", color=NAVY))
ws_res.column_dimensions["A"].width = 20
for ci in range(2, nc + 1): ws_res.column_dimensions[get_column_letter(ci)].width = 14
ws_res.freeze_panes = "B5"
nota = rt + 2
notas = [
    "Como ler:",
    "• Estudantes = alunos ativos das turmas vinculadas à Trilha Saldo+ na Ludos (mesma base do dashboard). Fora: contas bloqueadas, professores/equipe e contas de teste.",
    "• Iniciaram = progresso > 0%. Concluíram = progresso 100%. % Engajamento = Iniciaram ÷ Estudantes.",
    "• Desempenho = nota das atividades na Ludos (performanceFirst / performanceBest), média só de quem iniciou.",
    "• Atividades concluídas e Tempo vêm das jogadas registradas (/report/play/course). Em alerta = nunca acessou ou mais de 10 dias sem acesso.",
    "• Os números do resumo são fórmulas sobre a aba 'Todos os Estudantes'; cada escola também tem sua própria aba com a lista de alunos.",
]
for i, t in enumerate(notas):
    ws_res.cell(row=nota + i, column=1, value=t).font = F(size=9, bold=(i == 0), color="475569")

# ---- Resumo por Turma ----
nc2 = 2 + len(RES_COLS)
titulo(ws_tur, "Performance por turma — SEEDF · Trilha Saldo+", gerado, nc2)
cabecalho(ws_tur, HR, ["Escola", "Turma"] + RES_COLS)
r = HR + 1
for e in escolas:
    for (e2, t) in turmas:
        if e2 != e: continue
        ws_tur.cell(row=r, column=1, value=e).font = F(size=10)
        ws_tur.cell(row=r, column=2, value=t).font = F(size=10, bold=True)
        linha_resumo(ws_tur, r, [(cT, f"$B{r}")], None, 3)
        r += 1
ws_tur.column_dimensions["A"].width = 16; ws_tur.column_dimensions["B"].width = 24
for ci in range(3, nc2 + 1): ws_tur.column_dimensions[get_column_letter(ci)].width = 14
ws_tur.freeze_panes = "C5"
ws_tur.auto_filter.ref = f"A{HR}:{get_column_letter(nc2)}{r-1}"

# ---- Uma aba por escola ----
for i, e in enumerate(escolas):
    ws = wb.create_sheet(e[:31])
    dados = [l for l in linhas if l["Escola"] == e]
    n_ini = sum(1 for l in dados if l["Progresso"] > 0)
    titulo(ws, f"{e} — Trilha Saldo+", gerado, len(COLS))
    tabela_alunos(ws, dados, HR, f"Escola{i+1}")

wb.save(OUT)
print(f"OK: {len(linhas)} estudantes, {len(escolas)} escolas, {len(turmas)} turmas -> {OUT}")
for e in escolas:
    d = [l for l in linhas if l["Escola"] == e]
    print(f"  {e:16} {len(d):4} alunos | iniciaram {sum(1 for l in d if l['Progresso']>0):4} | concluíram {sum(1 for l in d if l['Progresso']>=1):3}")
