"""Planilha de progressão e performance de todos os estudantes do CVP (cursos com
categoria "cvp" em app/institutions.py:CURSOS — hoje o "CVP 46", turma "CVP - 46").
Mesmo formato de performance_por_escola.py (SEEDF), sem o nível escola.
Lê (somente leitura) os últimos retornos crus da API Ludos gravados pelo sync.

Uso: python scripts/premiacao/performance_cvp.py SAIDA.xlsx"""
import sys, os, datetime as dt
from zoneinfo import ZoneInfo
sys.path.insert(0, os.getcwd())

from sqlalchemy import text, select
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter
from openpyxl.formatting.rule import DataBarRule
from openpyxl.worksheet.table import Table, TableStyleInfo

from app.database import SessionLocal
from app.models import Student
from app.institutions import CURSOS, montar_categorias_por_grupo, is_conta_equipe
from app.ingestion.transform import (
    _corrigir_ordem_modulos, _build_trilha_groups, _build_module_positions,
    _build_module_by_student, _grupo_do_curso, calcular_alerta_aluno,
)

BRT = ZoneInfo("America/Sao_Paulo")
OUT = sys.argv[1]
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _status_bloqueio import status_antes_do_bloqueio  # noqa: E402

db = SessionLocal()
db.execute(text("SET TRANSACTION READ ONLY"))

def latest(ep):
    return db.execute(text("SELECT payload, fetched_at FROM raw_ludos_snapshot WHERE endpoint=:e "
                           "ORDER BY fetched_at DESC LIMIT 1"), {"e": ep}).first() or (None, None)

players, f_players = latest("/report/players")
perf_all, _ = latest("/report/performance")
courses, _ = latest("/report/courses")
status_antes_do_bloqueio(db, players)  # bloqueio de fim de programa não tira ninguém da lista

categorias = montar_categorias_por_grupo(courses)
trilha_groups = _build_trilha_groups(courses)
module_positions = _build_module_positions(courses)
students = {s.external_id: s for s in db.execute(select(Student)).scalars()}
ids_curso = {str(c["courseId"]) for c in courses}
CURSOS_CVP = [cid for cid, c in CURSOS.items() if c["categoria"] == "cvp" and cid in ids_curso]

def extra_de(p):
    grupos = [{"group_name": str(g["groupName"]).strip(), "group_id": g.get("groupId"),
               "integration_code": g.get("integrationCode")}
              for g in (p.get("groups") or []) if g.get("groupName")]
    from app.institutions import is_excluded_group
    prim = next((g for g in grupos if not is_excluded_group(g["group_name"])), grupos[0] if grupos else {})
    return {"group_name": prim.get("group_name"), "group_id": prim.get("group_id"),
            "integration_code": prim.get("integration_code"), "grupos": grupos}

def data_local(v):
    if not v: return None
    d = dt.datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    if d.tzinfo: d = d.astimezone(BRT)
    return d.replace(tzinfo=None)

linhas, por_modulo = [], {}   # por_modulo[(curso, pos)] = {"nome", "notas": [], "concluiram": set, "iniciaram": set}
for cid in CURSOS_CVP:
    curso_nome = CURSOS[cid]["nome"]
    play, _ = latest(f"/report/play/course/{cid}")
    play = play or []
    modulo_por_aluno = _build_module_by_student(play, module_positions.get(cid, {}))
    _curso = next(c for c in courses if str(c["courseId"]) == cid)
    mods = _corrigir_ordem_modulos(cid, _curso["modules"])
    ativ_por_mod = [[a["activityId"] for a in m["activities"]] for m in mods]
    nome_ativ = {a["activityId"]: (pos, a["activityName"].strip()) for pos, m in enumerate(mods, 1) for a in m["activities"]}
    n_ativ = sum(len(x) for x in ativ_por_mod)
    for pos, m in enumerate(mods, 1):
        por_modulo[(curso_nome, pos)] = {"nome": f"{pos}. {m['moduleName'].strip()}", "n_ativ": len(m["activities"]),
                                         "notas": [], "concluiram": set(), "iniciaram": set()}
    perf = {str(x["playerId"]): x for x in perf_all if str(x.get("courseId")) == cid}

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

    for p in players:
        pid = str(p["playerId"])
        s = students.get(pid)
        if s is None or p.get("status") == "BLOCKED" or s.is_staff or is_conta_equipe(p.get("login")):
            continue
        grupo = _grupo_do_curso(extra_de(p), trilha_groups.get(cid), "cvp", categorias, aceita_principal=pid in perf)
        if grupo is None or grupo["group_name"] == "Sem Turma":
            continue
        pf = perf.get(pid, {})
        prog = float(pf.get("progression") or 0)
        j = jog.get(pid, {})
        best = j.get("best", {})
        # nota de cada módulo = média das melhores notas das atividades (só módulo completo)
        notas_mod = []
        for pos, ids in enumerate(ativ_por_mod, 1):
            pm = por_modulo[(curso_nome, pos)]
            feitas = [a for a in ids if a in best]
            if feitas: pm["iniciaram"].add(pid)
            if ids and len(feitas) == len(ids):
                nm = sum(best[a] for a in ids) / len(ids)
                notas_mod.append(nm); pm["notas"].append(nm); pm["concluiram"].add(pid)
        mods_concl = len(notas_mod)
        nota_final = (sum(notas_mod) / len(ativ_por_mod)) if mods_concl == len(ativ_por_mod) and ativ_por_mod else None
        situacao = "Concluiu" if prog >= 100 else ("Em andamento" if prog > 0 else "Não iniciou")
        _, _, motivo = calcular_alerta_aluno(s.last_access)
        linhas.append({
            "Curso": curso_nome,
            "Turma": grupo["group_name"],
            "Estudante": p.get("playerName") or p.get("login"),
            "Login": p.get("login"),
            "Status da conta": {"ACTIVE": "Ativa", "INACTIVE": "Nunca ativou"}.get(p.get("status"), p.get("status")),
            "Situação na trilha": situacao,
            "Progresso": prog / 100,
            "Módulos concluídos": mods_concl,
            "Nota final (média dos módulos)": nota_final / 100 if nota_final is not None else None,
            "Média dos módulos concluídos": (sum(notas_mod) / mods_concl / 100) if mods_concl else None,
            "Módulo atual": modulo_por_aluno.get(pid, "—"),
            "Onde parou (última atividade jogada)": (f"Módulo {nome_ativ[j['ultima_aid']][0]} · {nome_ativ[j['ultima_aid']][1]}" if j.get("ultima_aid") in nome_ativ else "—"),
            "Atividades jogadas": pf.get("activitiesPlayed") or 0,
            "Atividades concluídas": j.get("concluidas", 0),
            f"Total de atividades": n_ativ,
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

if not linhas:
    sys.exit("Nenhum estudante do CVP encontrado no último sync.")
linhas.sort(key=lambda l: (l["Curso"], l["Turma"], -l["Progresso"], l["Estudante"] or ""))
cursos = sorted({l["Curso"] for l in linhas})

# ---------------- estilos ----------------
NAVY, GREEN = "002364", "10B981"
F = lambda **k: Font(name="Arial", **k)
HDR_FILL = PatternFill("solid", fgColor=NAVY)
TOT_FILL = PatternFill("solid", fgColor="E2E8F0")
COLS = list(linhas[0].keys())
PCT = ("Progresso", "Nota final (média dos módulos)", "Média dos módulos concluídos", "Desempenho 1ª tentativa", "Melhor desempenho")
FMT = {**{k: "0.0%" for k in PCT}, "Pontos (Ludos)": "#,##0", "Moedas": "#,##0", "Tempo na trilha (min)": "#,##0.0",
       "Início na trilha": "dd/mm/yyyy", "Conclusão": "dd/mm/yyyy", "Última atividade": "dd/mm/yyyy",
       "Último acesso": "dd/mm/yyyy hh:mm"}
WID = {"Curso": 12, "Turma": 14, "Estudante": 34, "Login": 34, "Status da conta": 14, "Situação na trilha": 16,
       "Progresso": 11, "Módulo atual": 40, "Onde parou (última atividade jogada)": 48, "Último acesso": 16,
       "Alerta": 22, "Nota final (média dos módulos)": 13, "Média dos módulos concluídos": 13}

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

gerado = (f"Fonte: API Ludos (sync de {f_players.astimezone(BRT):%d/%m/%Y %H:%M}, horário de Brasília) · "
          f"CVP · {', '.join(cursos)}")
HR = 4
wb = Workbook()
ws_res = wb.active; ws_res.title = "Resumo"
ws_all = wb.create_sheet("Todos os Estudantes")
ws_mod = wb.create_sheet("Por Módulo")

# ---- Todos os Estudantes (base das fórmulas do Resumo) ----
titulo(ws_all, "Todos os estudantes do CVP — progressão e performance", gerado, len(COLS))
cabecalho(ws_all, HR, COLS)
for r, l in enumerate(linhas, HR + 1):
    for ci, k in enumerate(COLS, 1):
        c = ws_all.cell(row=r, column=ci, value=l[k]); c.font = F(size=10)
        if k in FMT: c.number_format = FMT[k]
        if k == "Alerta" and l[k] != "—": c.font = F(size=10, color="DC2626")
        if k == "Situação na trilha":
            c.font = F(size=10, bold=True, color={"Concluiu": "047857", "Em andamento": "1D4ED8"}.get(l[k], "64748B"))
first, last = HR + 1, HR + len(linhas)
t = Table(displayName="EstudantesCVP", ref=f"A{HR}:{get_column_letter(len(COLS))}{last}")
t.tableStyleInfo = TableStyleInfo(name="TableStyleLight9", showRowStripes=True)
ws_all.add_table(t)
pc = get_column_letter(COLS.index("Progresso") + 1)
ws_all.conditional_formatting.add(f"{pc}{first}:{pc}{last}",
    DataBarRule(start_type="num", start_value=0, end_type="num", end_value=1, color=GREEN))
for ci, k in enumerate(COLS, 1):
    ws_all.column_dimensions[get_column_letter(ci)].width = WID.get(k, 12)
ws_all.freeze_panes = ws_all.cell(row=HR + 1, column=4)

def col(nome):
    L = get_column_letter(COLS.index(nome) + 1)
    return f"'Todos os Estudantes'!${L}${first}:${L}${last}"
cCu, cS, cP, cC = col("Curso"), col("Situação na trilha"), col("Progresso"), col("Atividades concluídas")
cD, cM, cTm, cA = col("Melhor desempenho"), col("Desempenho 1ª tentativa"), col("Tempo na trilha (min)"), col("Alerta")
cMc, cNf = col("Módulos concluídos"), col("Nota final (média dos módulos)")

# ---- Resumo ----
RES = [
    ("Estudantes", "=COUNTIFS({cs})", "#,##0"),
    ("Iniciaram", '=COUNTIFS({cs},%s,"<>Não iniciou")' % cS, "#,##0"),
    ("Em andamento", '=COUNTIFS({cs},%s,"Em andamento")' % cS, "#,##0"),
    ("Concluíram", '=COUNTIFS({cs},%s,"Concluiu")' % cS, "#,##0"),
    ("Não iniciaram", '=COUNTIFS({cs},%s,"Não iniciou")' % cS, "#,##0"),
    ("% Engajamento (iniciaram)", "=IF(B{e}=0,0,B{i}/B{e})", "0.0%"),
    ("% Conclusão", "=IF(B{e}=0,0,B{c}/B{e})", "0.0%"),
    ("Progresso médio (todos)", "=IFERROR(AVERAGEIFS(%s,{cs}),0)" % cP, "0.0%"),
    ("Progresso médio (quem iniciou)", '=IFERROR(AVERAGEIFS(%s,{cs},%s,"<>Não iniciou"),0)' % (cP, cS), "0.0%"),
    ("Módulos concluídos (média, quem iniciou)", '=IFERROR(AVERAGEIFS(%s,{cs},%s,"<>Não iniciou"),0)' % (cMc, cS), "0.0"),
    ("Atividades concluídas (média, quem iniciou)", '=IFERROR(AVERAGEIFS(%s,{cs},%s,"<>Não iniciou"),0)' % (cC, cS), "0.0"),
    ("Desempenho 1ª tentativa (média)", '=IFERROR(AVERAGEIFS(%s,{cs},%s,"<>Não iniciou"),0)' % (cM, cS), "0.0%"),
    ("Melhor desempenho (média)", '=IFERROR(AVERAGEIFS(%s,{cs},%s,"<>Não iniciou"),0)' % (cD, cS), "0.0%"),
    ("Nota final média (quem concluiu)", '=IFERROR(AVERAGEIFS(%s,{cs},%s,"Concluiu"),"—")' % (cNf, cS), "0.0%"),
    ("Tempo médio na trilha (min, quem iniciou)", '=IFERROR(AVERAGEIFS(%s,{cs},%s,"<>Não iniciou"),0)' % (cTm, cS), "#,##0.0"),
    ("Em alerta (sem acesso > 10 dias ou nunca acessou)", '=COUNTIFS({cs},%s,"<>—")' % cA, "#,##0"),
]
titulo(ws_res, "Progressão e performance — CVP", gerado, 1 + len(cursos) + (len(cursos) > 1))
colunas_res = cursos + (["TOTAL CVP"] if len(cursos) > 1 else [])
cabecalho(ws_res, HR, ["Indicador"] + colunas_res)
for j, nome in enumerate(colunas_res, 2):
    L = get_column_letter(j)
    cs = f'{cCu},"<>"' if nome == "TOTAL CVP" else f"{cCu},{L}${HR}"
    for i, (rot, f, fmt) in enumerate(RES):
        r = HR + 1 + i
        ws_res.cell(row=r, column=1, value=rot).font = F(size=10, bold=True)
        v = f.replace("{cs}", cs).replace("B{e}", f"{L}{HR+1}").replace("B{i}", f"{L}{HR+2}").replace("B{c}", f"{L}{HR+4}")
        c = ws_res.cell(row=r, column=j, value=v); c.number_format = fmt; c.font = F(size=10)
        c.alignment = Alignment(horizontal="right")
ws_res.column_dimensions["A"].width = 46
for j in range(2, 2 + len(colunas_res)): ws_res.column_dimensions[get_column_letter(j)].width = 16
nota = HR + len(RES) + 2
notas = [
    "Como ler:",
    "• Estudantes = alunos das turmas do CVP vinculadas ao curso na Ludos (mesma base do dashboard). Fora: equipe/coordenação e contas de teste.",
    "  O bloqueio de fim de programa não tira ninguém da lista (vale o status de antes do bloqueio).",
    "• Iniciaram = progresso > 0%. Concluíram = progresso 100%.",
    "• Desempenho = nota das atividades na Ludos (performanceFirst / performanceBest), média só de quem iniciou.",
    "• Nota de um módulo = média das melhores notas das atividades do módulo (só módulo com todas as atividades concluídas).",
    "  Nota final = média dos 20 módulos, só para quem concluiu tudo (mesma regra da premiação da SEEDF).",
    "• Atividades concluídas e Tempo vêm das jogadas registradas (/report/play/course).",
    "• Os números deste resumo são fórmulas sobre a aba 'Todos os Estudantes'.",
]
for i, t_ in enumerate(notas):
    ws_res.cell(row=nota + i, column=1, value=t_).font = F(size=9, bold=(i == 0), color="475569")

# ---- Por Módulo ----
MCOLS = ["Curso", "Módulo", "Atividades", "Estudantes no módulo agora", "Iniciaram o módulo",
         "Concluíram o módulo", "% da turma que concluiu", "Nota média do módulo (quem concluiu)"]
titulo(ws_mod, "Progressão e nota por módulo — CVP", gerado, len(MCOLS))
cabecalho(ws_mod, HR, MCOLS)
r = HR + 1
for (curso_nome, pos), pm in sorted(por_modulo.items()):
    total = sum(1 for l in linhas if l["Curso"] == curso_nome)
    if not total: continue
    agora = sum(1 for l in linhas if l["Curso"] == curso_nome and str(l["Módulo atual"]).startswith(f"{pos}."))
    vals = [curso_nome, pm["nome"], pm["n_ativ"], agora, len(pm["iniciaram"]), len(pm["concluiram"]),
            len(pm["concluiram"]) / total, (sum(pm["notas"]) / len(pm["notas"]) / 100) if pm["notas"] else None]
    for ci, v in enumerate(vals, 1):
        c = ws_mod.cell(row=r, column=ci, value=v); c.font = F(size=10)
        if ci in (7, 8): c.number_format = "0.0%"
    r += 1
ws_mod.conditional_formatting.add(f"G{HR+1}:G{r-1}",
    DataBarRule(start_type="num", start_value=0, end_type="num", end_value=1, color=GREEN))
for ci, w in enumerate([12, 52, 11, 14, 13, 13, 13, 16], 1):
    ws_mod.column_dimensions[get_column_letter(ci)].width = w
ws_mod.freeze_panes = f"C{HR+1}"
ws_mod.cell(row=r + 1, column=1, value="Estudantes no módulo agora = módulo atual do aluno (mesma definição do dashboard).").font = F(size=9, color="475569")

wb.save(OUT)
ini = sum(1 for l in linhas if l["Progresso"] > 0)
con = sum(1 for l in linhas if l["Progresso"] >= 1)
print(f"OK: {len(linhas)} estudantes do CVP | iniciaram {ini} | concluíram {con} -> {OUT}")
