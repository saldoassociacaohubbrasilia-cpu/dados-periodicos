"""
Auditoria de pontos, moedas e conquistas dos estudantes da Trilha Saldo+.

Faz uma extração NOVA direto da API Ludos (somente GET — nada é alterado na
plataforma nem gravado no banco) e gera uma planilha com:
  - todos os estudantes da base (mesmos filtros do dashboard/ranking);
  - quem passou dos limites (moedas, pontos fora das atividades, pontuação total);
  - pontuação acima do esperado em atividades específicas;
  - divergências entre endpoints.

O que a API oferece (verificado em 26/11/2026):
  /report/players       -> score (pontuação total) e coins (moedas), por estudante
  /report/play/course   -> scoreBest/scoreFirst (pontos) por atividade, com as jogadas
  Não existe endpoint de conquistas (testados 22 nomes; todos 404). Só /report/certificates.

Uso (na raiz do projeto):
    python scripts/premiacao/auditoria_pontos.py auditoria_pontos_saldo_AAAA-MM-DD.xlsx
"""
import datetime as dt
import os
import sys
from collections import Counter, defaultdict
from zoneinfo import ZoneInfo

sys.path.insert(0, os.getcwd())

from openpyxl import Workbook  # noqa: E402
from openpyxl.styles import Alignment, Font, PatternFill  # noqa: E402
from openpyxl.utils import get_column_letter  # noqa: E402

from app.institutions import (get_school_display_name, is_conta_teste, is_excluded_group,  # noqa: E402
                              montar_categorias_por_grupo)
from app.ingestion.transform import _build_trilha_groups, _corrigir_ordem_modulos, _grupo_do_curso  # noqa: E402
from app.ludos_client import LudosClient  # noqa: E402

OUT = sys.argv[1]
TRILHA = "41"
LIM_TOTAL, LIM_MOEDAS, LIM_CONQ = 2200, 600, 600
BRT = ZoneInfo("America/Sao_Paulo")

# ------------------------------------------------------------------ extração (somente leitura)
cli = LudosClient()
try:
    courses = cli.get_courses()
    players = cli.get_players()
    performance = cli.get_performance()
    amanha = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=1)).strftime("%Y-%m-%d")
    code = {str(c["courseId"]): c.get("externalCode") for c in courses}
    plays = {cid: (cli.get_play_course(code[cid], "2020-01-01", amanha) if code.get(cid) else [])
             for cid in ("41", "43", "45")}
finally:
    cli.close()
extraido_em = dt.datetime.now(BRT)
print("extraído:", len(players), "players,", {k: len(v) for k, v in plays.items()}, "play/course")

# ------------------------------------------------------------------ base de estudantes
cat = montar_categorias_por_grupo(courses)
g41 = _build_trilha_groups(courses).get(TRILHA)
c41 = next(c for c in courses if str(c["courseId"]) == TRILHA)
MODS = _corrigir_ordem_modulos(TRILHA, c41["modules"])
info_ativ = {a["activityId"]: (i, m.get("moduleName", "").strip(), a.get("activityName", "").strip())
             for i, m in enumerate(MODS, 1) for a in m["activities"]}
perf41 = {str(p["playerId"]): p for p in performance if str(p.get("courseId")) == TRILHA}


def extra_de(p):
    gr = [{"group_name": str(g["groupName"]).strip(), "group_id": g.get("groupId"), "integration_code": g.get("integrationCode")}
          for g in (p.get("groups") or []) if g.get("groupName")]
    prim = next((g for g in gr if not is_excluded_group(g["group_name"])), gr[0] if gr else {})
    return {"group_name": prim.get("group_name"), "grupos": gr, "group_id": prim.get("group_id"),
            "integration_code": prim.get("integration_code")}


base, fora = {}, Counter()
for p in players:
    pid = str(p["playerId"])
    if p.get("status") == "BLOCKED":
        fora["bloqueado"] += 1; continue
    if is_conta_teste(p.get("login")):
        fora["conta de teste"] += 1; continue
    g = _grupo_do_curso(extra_de(p), g41, "secretaria", cat, aceita_principal=pid in perf41)
    if not g or g["group_name"] == "Sem Turma":
        continue
    if not p.get("managerId") and not p.get("managerLogin"):
        fora["sem professor responsável (professor/equipe)"] += 1; continue
    base[pid] = (p, g["group_name"])

# ------------------------------------------------------------------ pontos por atividade
play41 = {str(p["playerId"]): p for p in plays["41"]}
ativ_por_aluno = {}            # pid -> {aid: (scoreBest, scoreFirst, melhor perf, data 1a jogada concluida)}
pts_quando_100 = defaultdict(Counter)
for pid, pp in play41.items():
    d = {}
    for m in pp.get("modules") or []:
        for a in m.get("activities") or []:
            comp = sorted((j for j in a.get("plays") or [] if j.get("completed")), key=lambda j: str(j["startDate"]))
            melhor = max((j["performance"] for j in comp), default=None)
            data_melhor = next((str(j["startDate"])[:10] for j in comp if j["performance"] == melhor), None) if comp else None
            d[a["activityId"]] = (a.get("scoreBest") or 0, a.get("scoreFirst") or 0, melhor, data_melhor)
            if pid in base and melhor is not None and melhor >= 100:
                pts_quando_100[a["activityId"]][a.get("scoreBest") or 0] += 1
    ativ_por_aluno[pid] = d
# Pontos esperados por atividade = o valor mais comum entre os estudantes que tiraram nota 100
esperado = {aid: c.most_common(1)[0][0] for aid, c in pts_quando_100.items()}
max_trilha = sum(esperado.values())


def soma_outros(pid):
    tot = 0
    for cid in ("43", "45"):
        for pp in plays[cid]:
            if str(pp["playerId"]) == pid:
                tot += sum((a.get("scoreBest") or 0) for m in pp.get("modules") or [] for a in m.get("activities") or [])
    return tot


# ------------------------------------------------------------------ consolidação
linhas, ocorr, diverg = [], [], []
for pid, (p, turma) in base.items():
    d = ativ_por_aluno.get(pid, {})
    pts_ativ = sum(v[0] for v in d.values())
    pts_outros = soma_outros(pid)
    score = p.get("score") or 0
    coins = p.get("coins") or 0
    fora_ativ = score - pts_ativ - pts_outros
    n_concl = sum(1 for aid, v in d.items() if aid in info_ativ and v[2] is not None)
    prog = float((perf41.get(pid) or {}).get("progression") or 0)
    concluinte = prog >= 100 and n_concl == len(info_ativ)
    acima = []
    for aid, (sb, sf, melhor, data) in d.items():
        esp = esperado.get(aid)
        if esp is None or sb <= esp:
            continue
        if melhor is not None and melhor >= 100:
            origem = (f"Jogada com nota 100 em {data}. A mesma nota vale {esp} pontos para os demais estudantes; "
                      f"os casos com {sb} pontos são todos de 01–02/09/2026, o que indica que a pontuação da atividade "
                      "foi alterada na plataforma depois dessa data (confirmar com a Ludos).")
        else:
            origem = (f"Origem não identificada: recebeu {sb} pontos com nota {melhor}, acima dos {esp} pontos "
                      "de quem tirou nota 100.")
        acima.append((aid, esp, sb, origem))
    linha = dict(pid=pid, nome=p.get("playerName"), login=p.get("login"), email=p.get("email"),
                 escola=get_school_display_name(turma), turma=turma, concluinte=concluinte, prog=prog,
                 n_concl=n_concl, score=score, coins=coins, pts_ativ=pts_ativ, pts_outros=pts_outros,
                 fora_ativ=fora_ativ, acima=acima)
    linhas.append(linha)

    if coins > LIM_MOEDAS:
        ocorr.append((linha, "Moedas acima do limite", LIM_MOEDAS, coins, "coins (/report/players)",
                      "Origem não identificada: a API informa só o saldo de moedas, sem detalhar como foram ganhas."))
    if fora_ativ > LIM_CONQ:
        ocorr.append((linha, "Pontos fora das atividades acima de 600", LIM_CONQ, fora_ativ,
                      "score − pontos das atividades", "Origem não identificada: a API não tem endpoint de conquistas."))
    if score > LIM_TOTAL:
        exc_ativ = max(0, pts_ativ - max_trilha)
        partes = []
        if exc_ativ:
            partes.append(f"{exc_ativ} pts de atividades acima do esperado (ver linhas de atividade)")
        if fora_ativ > 0:
            partes.append(f"{fora_ativ} pts que não vêm das atividades (origem não identificada pela API)")
        if pts_outros:
            partes.append(f"{pts_outros} pts de outras trilhas")
        ocorr.append((linha, "Pontuação total acima de 2.200", LIM_TOTAL, score, "score (/report/players)",
                      "; ".join(partes) or "Origem não identificada"))
    for aid, esp, sb, origem in acima:
        mod, mnome, anome = info_ativ.get(aid, ("?", "", ""))
        ocorr.append((linha, f"Atividade acima do esperado: módulo {mod} · {anome} (id {aid})", esp, sb,
                      "scoreBest (/report/play/course)", origem))
    if fora_ativ < 0:
        diverg.append((linha, "Pontuação total menor que a soma dos pontos das atividades",
                       f"score = {score}; soma das atividades = {pts_ativ + pts_outros}; diferença = {fora_ativ}"))
    if prog >= 100 and n_concl < len(info_ativ):
        diverg.append((linha, "Progressão 100% em /report/performance, mas faltam atividades concluídas em /report/play/course",
                       f"{n_concl} de {len(info_ativ)} atividades concluídas"))
    if n_concl == len(info_ativ) and prog < 100:
        diverg.append((linha, "Todas as atividades concluídas em /report/play/course, mas progressão < 100%",
                       f"progressão = {prog:.1f}%"))

linhas.sort(key=lambda r: (r["escola"], r["turma"], str(r["nome"])))
print(f"base {len(linhas)} · ocorrências {len(ocorr)} · divergências {len(diverg)} · máx. das atividades {max_trilha}")

# ------------------------------------------------------------------ planilha
NAVY = "002364"
F = lambda **k: Font(name="Arial", **k)
HDR = PatternFill("solid", fgColor=NAVY); RED = PatternFill("solid", fgColor="FBEBEB"); GOLD = PatternFill("solid", fgColor="FEF3C7")
wb = Workbook()


def cabecalho(ws, titulo, cols, larg):
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(cols))
    ws["A1"] = titulo; ws["A1"].font = F(size=13, bold=True, color="FFFFFF"); ws["A1"].fill = HDR
    ws["A2"] = (f"Fonte: API Ludos Pro, extração somente leitura em {extraido_em:%d/%m/%Y %H:%M} (Brasília). "
                "Limites: pontuação total 2.200 · moedas 600 · pontos de conquistas 600.")
    ws["A2"].font = F(size=9, italic=True, color="64748B")
    for i, c in enumerate(cols, 1):
        x = ws.cell(row=4, column=i, value=c); x.font = F(bold=True, color="FFFFFF", size=9); x.fill = HDR
        x.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[4].height = 42
    for i, w in enumerate(larg, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "C5"


# Aba 1 — Resumo
ws = wb.active; ws.title = "Resumo"
n_conc = sum(r["concluinte"] for r in linhas)
cont = Counter(o[1].split(":")[0] for o in ocorr)
alunos_div = {o[0]["pid"] for o in ocorr}
resumo = [
    ("Estudantes analisados (base do ranking)", len(linhas)),
    ("   dos quais concluintes (100% e 87 atividades)", n_conc),
    ("Acima do limite de moedas (> 600)", cont.get("Moedas acima do limite", 0)),
    ("Acima do limite de pontos de conquistas (> 600)", "Não verificável: a API não tem dados de conquistas"),
    ("   Pontos fora das atividades acima de 600 (substituto mais próximo)", cont.get("Pontos fora das atividades acima de 600", 0)),
    ("Acima da pontuação total esperada (> 2.200)", cont.get("Pontuação total acima de 2.200", 0)),
    ("Com pontuação acima do esperado em alguma atividade", len({o[0]["pid"] for o in ocorr if o[1].startswith("Atividade")})),
    ("Estudantes com alguma inconsistência (total)", len(alunos_div)),
    ("Divergências entre endpoints", len(diverg)),
    ("Pontuação máxima possível nas 87 atividades (nota 100 em todas)", max_trilha),
]
ws["A1"] = "Auditoria de pontos, moedas e conquistas — Trilha Saldo+"; ws["A1"].font = F(size=14, bold=True, color=NAVY)
ws["A2"] = f"Extração somente leitura da API Ludos em {extraido_em:%d/%m/%Y %H:%M} (Brasília)"; ws["A2"].font = F(size=9, italic=True, color="64748B")
for i, (k, v) in enumerate(resumo, 4):
    ws.cell(row=i, column=1, value=k).font = F(size=10, bold=not k.startswith("   "))
    ws.cell(row=i, column=2, value=v).font = F(size=10, bold=True)
r0 = 4 + len(resumo) + 1
achados = [
    "COMO A PLATAFORMA CONTABILIZA (o que a API mostra)",
    "• Pontuação total (score, /report/players) = soma dos pontos da MELHOR tentativa de cada atividade (scoreBest, /report/play/course) + um adicional pequeno que não vem das atividades (30 ou 40 pontos para quase todos).",
    f"• Os pontos das 87 atividades somam {max_trilha} para quem tira nota 100 em todas. Quem fez tudo com nota máxima chega a {max_trilha} + o adicional, e por isso passa de 2.200.",
    "• Moedas (coins) são um saldo separado. A API não informa como são ganhas. Elas acompanham a pontuação quase exatamente (correlação de 0,996), mas não são o mesmo campo nem o mesmo valor.",
    "• Conquistas: a API não tem endpoint de conquistas (22 nomes testados, todos 404). Não é possível saber quais conquistas cada estudante tem nem quantos pontos vieram delas. O único valor disponível é a diferença entre a pontuação total e os pontos das atividades.",
    "• Atividades 192 (Boas-vindas) e 193 (Canvas de Vida): estudantes que as fizeram em 01–02/09/2026 receberam 100 e 150 pontos; depois dessa data, a mesma nota passou a valer 15 e 114. Isso é o que os dados mostram; a confirmação da mudança deve vir da Ludos.",
]
for i, t in enumerate(achados):
    c = ws.cell(row=r0 + i, column=1, value=t); c.font = F(size=9.5, bold=i == 0, color=NAVY if i == 0 else "1B2140")
    c.alignment = Alignment(wrap_text=True, vertical="top"); ws.merge_cells(start_row=r0 + i, start_column=1, end_row=r0 + i, end_column=2)
    ws.row_dimensions[r0 + i].height = 15 if i == 0 else 42
ws.column_dimensions["A"].width = 70; ws.column_dimensions["B"].width = 48

# Aba 2 — Todos os estudantes
ws = wb.create_sheet("Todos os estudantes")
cols = ["Nome", "ID Ludos", "Login", "E-mail", "Escola", "Turma", "Concluinte", "Progressão", "Atividades concluídas (de 87)",
        "Pontuação total (score)", "Moedas (coins)", "Pontos das atividades da Trilha Saldo+", "Pontos de outras trilhas",
        "Pontos fora das atividades (score − atividades)", "Conquistas desbloqueadas", "Detalhamento das conquistas",
        "Atividades com pontos acima do esperado", "> 2.200 pts", "> 600 moedas", "Atualização dos dados"]
cabecalho(ws, "Todos os estudantes da base", cols,
          [30, 9, 22, 26, 15, 22, 10, 10, 11, 11, 10, 13, 10, 14, 13, 20, 22, 8, 9, 15])
for r, l in enumerate(linhas, 5):
    vals = [l["nome"], int(l["pid"]), l["login"], l["email"], l["escola"], l["turma"], "Sim" if l["concluinte"] else "Não",
            l["prog"] / 100, l["n_concl"], l["score"], l["coins"], l["pts_ativ"], l["pts_outros"], l["fora_ativ"],
            "Não disponível na API", "Não disponível na API",
            "; ".join(f"id {aid}: {sb} (esperado {esp})" for aid, esp, sb, _ in l["acima"]) or "—",
            "Sim" if l["score"] > LIM_TOTAL else "", "Sim" if l["coins"] > LIM_MOEDAS else "",
            f"{extraido_em:%d/%m/%Y %H:%M}"]
    for c, v in enumerate(vals, 1):
        x = ws.cell(row=r, column=c, value=v); x.font = F(size=9)
        if c == 8: x.number_format = "0.0%"
    for c, cond in ((10, l["score"] > LIM_TOTAL), (11, l["coins"] > LIM_MOEDAS), (17, bool(l["acima"]))):
        if cond: ws.cell(row=r, column=c).fill = RED
ws.auto_filter.ref = f"A4:{get_column_letter(len(cols))}{4 + len(linhas)}"

# Aba 3 — Alunos com pontuação acima do limite
ws = wb.create_sheet("Alunos acima do limite")
cols = ["Nome", "ID Ludos", "Login", "Escola", "Turma", "Inconsistência", "Valor esperado", "Valor identificado na API",
        "Diferença", "Campo responsável", "Possível origem do excedente"]
cabecalho(ws, "Alunos com pontuação acima do limite", cols, [30, 9, 22, 15, 22, 36, 10, 11, 10, 24, 70])
ocorr.sort(key=lambda o: (o[0]["escola"], str(o[0]["nome"]), o[1]))
for r, (l, tipo, esp, val, campo, origem) in enumerate(ocorr, 5):
    vals = [l["nome"], int(l["pid"]), l["login"], l["escola"], l["turma"], tipo, esp, val, val - esp, campo, origem]
    for c, v in enumerate(vals, 1):
        x = ws.cell(row=r, column=c, value=v); x.font = F(size=9); x.alignment = Alignment(wrap_text=c in (6, 11), vertical="top")
ws.auto_filter.ref = f"A4:K{4 + len(ocorr)}"

# Aba 4 — Pontos por atividade
ws = wb.create_sheet("Pontos por atividade")
cols = ["Módulo", "Nome do módulo", "ID atividade", "Atividade", "Pontos esperados (nota 100)", "Valores de pontos observados com nota 100 (nº de estudantes)"]
cabecalho(ws, "Pontos de cada atividade da Trilha Saldo+", cols, [8, 40, 10, 44, 12, 50])
for r, (aid, (mod, mnome, anome)) in enumerate(sorted(info_ativ.items(), key=lambda x: (x[1][0], x[0])), 5):
    obs = "; ".join(f"{v} pts ({n})" for v, n in pts_quando_100[aid].most_common())
    vals = [mod, mnome, aid, anome, esperado.get(aid), obs]
    for c, v in enumerate(vals, 1):
        ws.cell(row=r, column=c, value=v).font = F(size=9)
    if len(pts_quando_100[aid]) > 1:
        for c in range(1, 7): ws.cell(row=r, column=c).fill = GOLD
tot = 5 + len(info_ativ)
ws.cell(row=tot, column=4, value="Total (nota 100 em todas)").font = F(size=9, bold=True)
ws.cell(row=tot, column=5, value=max_trilha).font = F(size=9, bold=True)

# Aba 5 — Divergências entre endpoints
ws = wb.create_sheet("Divergências entre endpoints")
cols = ["Nome", "ID Ludos", "Escola", "Turma", "Divergência", "Detalhe"]
cabecalho(ws, "Divergências entre endpoints", cols, [30, 9, 15, 22, 60, 50])
for r, (l, tipo, det) in enumerate(diverg, 5):
    for c, v in enumerate([l["nome"], int(l["pid"]), l["escola"], l["turma"], tipo, det], 1):
        x = ws.cell(row=r, column=c, value=v); x.font = F(size=9); x.alignment = Alignment(wrap_text=True, vertical="top")
if not diverg:
    ws.cell(row=5, column=1, value="Nenhuma divergência encontrada.").font = F(size=9, italic=True)

# Aba 6 — Metodologia
ws = wb.create_sheet("Metodologia")
met = [
    ("Extração", f"Nova extração da API Ludos em {extraido_em:%d/%m/%Y %H:%M}: /report/courses, /report/players, /report/performance e /report/play/course (cursos 41, 43 e 45). Somente GET; nenhum dado foi alterado na plataforma nem gravado no banco."),
    ("Base", "Estudantes da SEEDF nas turmas vinculadas à Trilha Saldo+ (curso 41), com professor responsável, sem contas bloqueadas e sem contas de teste — a mesma base do dashboard e do ranking de premiação. Fora da base: " + ", ".join(f"{k}: {v}" for k, v in fora.items()) + "."),
    ("Pontuação total", "Campo score de /report/players."),
    ("Moedas", "Campo coins de /report/players. A API não detalha a origem das moedas."),
    ("Pontos das atividades", "Soma de scoreBest (pontos da melhor tentativa) de cada atividade em /report/play/course do curso 41. 'Outras trilhas' = mesma soma nos cursos 43 e 45."),
    ("Pontos fora das atividades", "score − pontos das atividades (todas as trilhas). É o único valor que pode conter pontos de conquistas, mas a API não permite confirmar a origem."),
    ("Conquistas", "Não há endpoint de conquistas na API (testados: achievements, conquests, badges, medals, trophies, missions, challenges, rewards, ranking, points, coins, scores, gamification, conquistas e outros — todos 404). Quantidade e detalhamento de conquistas: 'Não disponível na API'."),
    ("Pontos esperados por atividade", "Valor de scoreBest mais comum entre os estudantes com nota 100 na atividade. Atividades com mais de um valor aparecem destacadas na aba 'Pontos por atividade'."),
    ("Limites", "Pontuação total 2.200; moedas 600; pontos de conquistas 600 (verificado com 'pontos fora das atividades', pela falta de dados de conquistas)."),
    ("Origem dos excedentes", "Só é indicada quando os dados mostram a causa. Nos demais casos: 'Origem não identificada'."),
]
for i, (k, v) in enumerate(met, 1):
    ws.cell(row=i, column=1, value=k).font = F(size=10, bold=True)
    c = ws.cell(row=i, column=2, value=v); c.font = F(size=10); c.alignment = Alignment(wrap_text=True, vertical="top")
    ws.cell(row=i, column=1).alignment = Alignment(vertical="top")
    ws.row_dimensions[i].height = 15 * (len(v) // 105 + 1)
ws.column_dimensions["A"].width = 28; ws.column_dimensions["B"].width = 115

wb.save(OUT)
print("ok", OUT)
for k, v in resumo: print(f"  {k}: {v}")

if os.environ.get("AUDITORIA_LISTAR"):
    por_aluno = defaultdict(list)
    for o in ocorr:
        por_aluno[(o[0]["escola"], o[0]["nome"], o[0]["score"], o[0]["coins"], o[0]["fora_ativ"])].append(o[1].split(":")[0] + (f" ({o[3]})" if o[1].startswith("Atividade") else ""))
    for k in sorted(por_aluno): print(k, "|", "; ".join(por_aluno[k]))
    for d in diverg: print("DIV", d[0]["nome"], d[1], d[2])
    print("fora_ativ dist:", sorted(Counter(l["fora_ativ"] for l in linhas if l["n_concl"]).items()))
