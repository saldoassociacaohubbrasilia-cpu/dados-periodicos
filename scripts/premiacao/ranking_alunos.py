"""Ranking de premiação — Trilha Saldo+ (curso 41). Somente leitura no banco.
Fonte: últimos retornos crus da API Ludos gravados pelo sync."""
import sys, os, re, unicodedata, datetime as dt
from collections import Counter, defaultdict
from zoneinfo import ZoneInfo
sys.path.insert(0, os.getcwd())

from sqlalchemy import text, select
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo

from app.database import SessionLocal
from app.models import Student
from app.institutions import get_school_display_name, montar_categorias_por_grupo, is_excluded_group, is_conta_teste
from app.ingestion.transform import _build_trilha_groups, _grupo_do_curso, _corrigir_ordem_modulos
from _status_bloqueio import status_antes_do_bloqueio  # noqa: E402

TRILHA, TOP = "41", 100
BRT = ZoneInfo("America/Sao_Paulo")
OUT = sys.argv[1]

db = SessionLocal(); db.execute(text("SET TRANSACTION READ ONLY"))
def latest(ep):
    return db.execute(text("SELECT payload, fetched_at FROM raw_ludos_snapshot WHERE endpoint=:e "
                           "ORDER BY fetched_at DESC LIMIT 1"), {"e": ep}).one()
players, f_pl = latest("/report/players")
perf_all, f_pf = latest("/report/performance")
courses, _ = latest("/report/courses")
play, f_play = latest(f"/report/play/course/{TRILHA}")
from types import SimpleNamespace
students = {r[0]: SimpleNamespace(is_staff=r[1], account_status=r[2]) for r in db.execute(select(Student.external_id, Student.is_staff, Student.account_status)).all()}
restaurados = status_antes_do_bloqueio(db, players)  # bloqueio de fim de programa não exclui ninguém
print(f"Status antes do bloqueio restaurado para {len(restaurados)} conta(s) BLOCKED.")
db.rollback(); db.close()

categorias = montar_categorias_por_grupo(courses)
grupos_41 = _build_trilha_groups(courses).get(TRILHA)
curso = next(c for c in courses if str(c["courseId"]) == TRILHA)
MODS = _corrigir_ordem_modulos(TRILHA, curso["modules"])
N_MOD = len(MODS)
assert N_MOD == 20, N_MOD
mod_pos = {m["moduleId"]: i for i, m in enumerate(MODS, 1)}
mod_nome = {i: m["moduleName"].strip() for i, m in enumerate(MODS, 1)}
acts = [(i, a["activityId"], a["activityName"].strip()) for i, m in enumerate(MODS, 1) for a in m["activities"]]
act_mod = {aid: i for i, aid, _ in acts}
N_ACT = len(acts)

pl_by = {str(p["playerId"]): p for p in players}
perf = {}
perf_dup = Counter(str(x["playerId"]) for x in perf_all if str(x.get("courseId")) == TRILHA)
for x in perf_all:
    if str(x.get("courseId")) == TRILHA: perf[str(x["playerId"])] = x
play_by = {}
play_dup = Counter(str(p.get("playerId")) for p in play)
for p in play: play_by[str(p.get("playerId"))] = p

def extra_de(p):
    grupos = [{"group_name": str(g["groupName"]).strip(), "group_id": g.get("groupId"),
               "integration_code": g.get("integrationCode")} for g in (p.get("groups") or []) if g.get("groupName")]
    prim = next((g for g in grupos if not is_excluded_group(g["group_name"])), grupos[0] if grupos else {})
    return {"group_name": prim.get("group_name"), "grupos": grupos,
            "group_id": prim.get("group_id"), "integration_code": prim.get("integration_code")}

def turma_de(pid):
    p = pl_by.get(pid)
    if not p: return None
    g = _grupo_do_curso(extra_de(p), grupos_41, "secretaria", categorias, aceita_principal=True)
    return g["group_name"] if g else None

# ---------- Notas por atividade (a partir das tentativas reais) ----------
def detalhe_atividades(pid):
    """{activityId: dict(best, first, n_tent, n_concl)} — só tentativas concluídas têm nota."""
    out = {}
    p = play_by.get(pid)
    for m in (p or {}).get("modules") or []:
        for a in m.get("activities") or []:
            aid = a.get("activityId")
            if aid not in act_mod: continue
            plays = a.get("plays") or []
            concl = sorted((j for j in plays if j.get("completed")), key=lambda j: str(j.get("startDate")))
            out[aid] = {
                "best": max(j.get("performance") or 0 for j in concl) if concl else None,
                "first": concl[0].get("performance") if concl else None,
                "first_date": str(concl[0].get("startDate"))[:19] if concl else None,
                "n_tent": len(plays), "n_concl": len(concl),
            }
    return out

def nome_norm(s):
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", s).strip()

# ---------- Universo analisado: todos com registro na Trilha Saldo+ ----------
analisados, excluidos, desclass, elegiveis, inconsist = [], [], [], [], []
detalhes = {}
for pid, pf in perf.items():
    p = pl_by.get(pid); s = students.get(pid)
    prog = float(pf.get("progression") or 0)
    nome = (p or {}).get("playerName") or (p or {}).get("login") or f"(id {pid})"
    turma = turma_de(pid)
    base = {"pid": pid, "nome": nome, "login": (p or {}).get("login"), "turma": turma,
            "escola": get_school_display_name(turma) if turma else None, "prog": prog,
            "moedas": (p or {}).get("coins") or 0}
    analisados.append(base)
    motivo = None
    if p is None: motivo = "Não encontrado em /report/players (sem nome/turma)"
    elif is_conta_teste(p.get("login")): motivo = "Conta de teste da equipe"
    elif p.get("status") == "BLOCKED": motivo = "Conta bloqueada na Ludos"
    elif s is not None and s.is_staff: motivo = "Conta de professor/equipe (sem professor responsável)"
    elif turma is None or is_excluded_group(turma): motivo = "Sem turma da SEEDF vinculada à trilha"
    if motivo:
        excluidos.append({**base, "motivo": motivo}); continue

    det = detalhe_atividades(pid); detalhes[pid] = det
    concl_acts = {aid for aid, d in det.items() if d["n_concl"] > 0}
    mods_concl = {m for m in range(1, N_MOD + 1)
                  if all(aid in concl_acts for i, aid, _ in acts if i == m)}
    sem_tentativa = [m for m in range(1, N_MOD + 1)
                     if not any(det.get(aid, {}).get("n_tent") for i, aid, _ in acts if i == m)]
    base.update(n_acts_concl=len(concl_acts), n_mods_concl=len(mods_concl), sem_tentativa=sem_tentativa)

    completo = len(mods_concl) == N_MOD
    if prog >= 100 and not completo:
        inconsist.append({**base, "tipo": "Progressão 100% mas módulos incompletos nos registros",
                          "detalhe": f"{len(mods_concl)}/20 módulos e {len(concl_acts)}/{N_ACT} atividades concluídas; "
                                     f"módulos sem tentativa: {sem_tentativa or '—'}"})
    if prog < 100 and completo:
        inconsist.append({**base, "tipo": "Todos os módulos concluídos nos registros mas progressão < 100%",
                          "detalhe": f"progressão {prog:.1f}%"})
    if prog >= 100 and completo:
        notas_mod, max1 = {}, 0
        for m in range(1, N_MOD + 1):
            ats = [aid for i, aid, _ in acts if i == m]
            notas_mod[m] = sum(det[a]["best"] for a in ats) / len(ats)
            if all(det[a]["first"] is not None and det[a]["first"] >= 100 for a in ats): max1 += 1
        nota = sum(notas_mod.values()) / N_MOD
        elegiveis.append({**base, "notas_mod": notas_mod, "nota": nota, "nota_r": round(nota, 2), "max1": max1})
    else:
        desclass.append({**base, "motivo": ("Progressão < 100%" if prog < 100 else
                                            "Progressão 100% na plataforma, mas registros não comprovam os 20 módulos (ver Validação)")})

# Alunos SEEDF da trilha que nunca iniciaram (não aparecem em /report/performance) também são desclassificados.
for pid, p in pl_by.items():
    if pid in perf: continue
    s = students.get(pid)
    if s is None or p.get("status") == "BLOCKED" or s.is_staff or is_conta_teste(p.get("login")): continue
    g = _grupo_do_curso(extra_de(p), grupos_41, "secretaria", categorias, aceita_principal=False)
    if not g: continue
    t = g["group_name"]
    desclass.append({"pid": pid, "nome": p.get("playerName") or p.get("login"), "login": p.get("login"),
                     "turma": t, "escola": get_school_display_name(t), "prog": 0.0, "moedas": p.get("coins") or 0,
                     "n_mods_concl": 0, "motivo": "Não iniciou a trilha (0%)"})

# ---------- Ordenação e desempate ----------
elegiveis.sort(key=lambda e: (-e["nota_r"], -e["prog"], -e["max1"], -e["moedas"], nome_norm(e["nome"])))
grupo_nota = Counter(e["nota_r"] for e in elegiveis)
chave = lambda e: (e["nota_r"], e["prog"], e["max1"], e["moedas"])
grupo_total = Counter(chave(e) for e in elegiveis)
pos = 0; prev = None
for i, e in enumerate(elegiveis, 1):
    k = chave(e)
    if k != prev: pos = i; prev = k
    e["pos"] = pos
    if grupo_nota[e["nota_r"]] == 1: e["desempate"] = "—"
    else:
        # qual critério separou?
        same_nota = [x for x in elegiveis if x["nota_r"] == e["nota_r"]]
        if len({x["prog"] for x in same_nota}) > 1 and sum(1 for x in same_nota if x["prog"] == e["prog"]) == 1: e["desempate"] = "1. Progressão"
        elif grupo_total[k] > 1: e["desempate"] = "EMPATE NÃO RESOLVIDO (critérios esgotados)"
        elif sum(1 for x in same_nota if (x["prog"], x["max1"]) == (e["prog"], e["max1"])) == 1: e["desempate"] = "2. Módulos nota máx. 1ª tentativa"
        else: e["desempate"] = "3. Moedas"
empates_nota = {n: c for n, c in grupo_nota.items() if c > 1}
empates_finais = {k: c for k, c in grupo_total.items() if c > 1}
corte_empate = [e for e in elegiveis if e["pos"] <= TOP and any(x["pos"] == e["pos"] for x in elegiveis[TOP:])] if len(elegiveis) > TOP else []

# ---------- Duplicidade ----------
dup_ids = [k for k, v in perf_dup.items() if v > 1] + [k for k, v in play_dup.items() if v > 1]
por_nome = defaultdict(list)
for a in analisados: por_nome[nome_norm(a["nome"])].append(a)
dup_nomes = {n: v for n, v in por_nome.items() if len(v) > 1}

# ======================= PLANILHA =======================
NAVY, GOLD = "002364", "FEF3C7"
F = lambda **k: Font(name="Arial", **k)
HDR = PatternFill("solid", fgColor=NAVY); TOPF = PatternFill("solid", fgColor=GOLD)
fonte = (f"Fonte: API Ludos Pro — /report/performance, /report/players, /report/courses e /report/play/course "
         f"(sync de {f_play.astimezone(BRT):%d/%m/%Y %H:%M}, horário de Brasília) · Trilha Saldo+ (curso 41)")

def titulo(ws, t, ncols, sub=fonte):
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=max(ncols, 2))
    ws["A1"] = t; ws["A1"].font = F(size=14, bold=True, color="FFFFFF"); ws["A1"].fill = HDR
    ws.row_dimensions[1].height = 26; ws["A1"].alignment = Alignment(vertical="center")
    ws["A2"] = sub; ws["A2"].font = F(size=9, italic=True, color="64748B")

def tabela(ws, row, cols, dados, nome, larg, fmts=None, destaque=None):
    fmts = fmts or {}
    for ci, c in enumerate(cols, 1):
        x = ws.cell(row=row, column=ci, value=c); x.font = F(bold=True, color="FFFFFF"); x.fill = HDR
        x.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[row].height = 34
    for r, linha in enumerate(dados, row + 1):
        for ci, v in enumerate(linha, 1):
            x = ws.cell(row=r, column=ci, value=v); x.font = F(size=10)
            if ci in fmts: x.number_format = fmts[ci]
            if destaque and destaque(r - row - 1): x.fill = TOPF
    if dados:
        t = Table(displayName=nome, ref=f"A{row}:{get_column_letter(len(cols))}{row + len(dados)}")
        t.tableStyleInfo = TableStyleInfo(name="TableStyleLight1", showRowStripes=not destaque)
        ws.add_table(t)
    for ci, w in enumerate(larg, 1): ws.column_dimensions[get_column_letter(ci)].width = w
    ws.freeze_panes = ws.cell(row=row + 1, column=1)
    return row + len(dados)

wb = Workbook()
ws_exe = wb.active; ws_exe.title = "Resumo Executivo"
ws_rk = wb.create_sheet("Ranking")
ws_nm = wb.create_sheet("Notas por Módulo")
ws_at = wb.create_sheet("Notas por Atividade")
ws_ds = wb.create_sheet("Desclassificados")
ws_va = wb.create_sheet("Validação")
ws_me = wb.create_sheet("Metodologia")

# --- Notas por Atividade (base auditável) ---
rows_at = []
for e in elegiveis:
    for i, aid, an in acts:
        d = detalhes[e["pid"]][aid]
        rows_at.append([e["pid"], e["nome"], i, mod_nome[i], aid, an, d["n_tent"], d["n_concl"],
                        d["first"] / 100, d["best"] / 100, d["first_date"]])
titulo(ws_at, "Notas por atividade — elegíveis (melhor tentativa e 1ª tentativa concluída)", 11)
end_at = tabela(ws_at, 4, ["ID Ludos", "Estudante", "Nº módulo", "Módulo", "ID atividade", "Atividade",
                           "Tentativas", "Tentativas concluídas", "Nota 1ª tentativa concluída", "Melhor nota", "Data 1ª tentativa concluída"],
                rows_at, "NotasAtividade", [10, 32, 9, 30, 10, 40, 10, 11, 12, 11, 18], {9: "0.0%", 10: "0.0%"})
A_ID = f"'Notas por Atividade'!$A$5:$A${end_at}"; A_MOD = f"'Notas por Atividade'!$C$5:$C${end_at}"
A_BEST = f"'Notas por Atividade'!$J$5:$J${end_at}"

# --- Notas por Módulo: cada módulo = AVERAGEIFS das melhores notas das atividades; Nota final = média dos 20 ---
titulo(ws_nm, "Nota por módulo (média das melhores notas das atividades do módulo) e Nota final", 3 + N_MOD + 1)
cols_nm = ["ID Ludos", "Estudante", "Escola"] + [f"M{m}" for m in range(1, N_MOD + 1)] + ["Nota final (média M1–M20)"]
for ci, c in enumerate(cols_nm, 1):
    x = ws_nm.cell(row=4, column=ci, value=c); x.font = F(bold=True, color="FFFFFF"); x.fill = HDR
    x.alignment = Alignment(horizontal="center", wrap_text=True)
for m in range(1, N_MOD + 1):  # linha 3: nome do módulo
    x = ws_nm.cell(row=3, column=3 + m, value=mod_nome[m]); x.font = F(size=8, color="475569")
    x.alignment = Alignment(wrap_text=True, vertical="bottom", text_rotation=90)
ws_nm.row_dimensions[3].height = 150
linha_nm = {}
for r, e in enumerate(sorted(elegiveis, key=lambda e: e["pos"]), 5):
    linha_nm[e["pid"]] = r
    ws_nm.cell(row=r, column=1, value=e["pid"]).font = F(size=10)
    ws_nm.cell(row=r, column=2, value=e["nome"]).font = F(size=10)
    ws_nm.cell(row=r, column=3, value=e["escola"]).font = F(size=10)
    for m in range(1, N_MOD + 1):
        x = ws_nm.cell(row=r, column=3 + m, value=f'=AVERAGEIFS({A_BEST},{A_ID},$A{r},{A_MOD},{m})')
        x.number_format = "0.0%"; x.font = F(size=9)
    fc = get_column_letter(4); lc = get_column_letter(3 + N_MOD)
    x = ws_nm.cell(row=r, column=4 + N_MOD, value=f"=AVERAGE({fc}{r}:{lc}{r})")
    x.number_format = "0.00%"; x.font = F(size=10, bold=True)
ws_nm.column_dimensions["A"].width = 9; ws_nm.column_dimensions["B"].width = 30; ws_nm.column_dimensions["C"].width = 14
for m in range(1, N_MOD + 1): ws_nm.column_dimensions[get_column_letter(3 + m)].width = 7
ws_nm.column_dimensions[get_column_letter(4 + N_MOD)].width = 13
ws_nm.freeze_panes = "D5"
NOTA_COL = get_column_letter(4 + N_MOD)

# --- Ranking ---
titulo(ws_rk, f"Ranking de premiação — Trilha Saldo+ · {len(elegiveis)} elegíveis · Top {TOP} destacados", 12)
rk_cols = ["Posição", "Nome do estudante", "Escola", "Turma", "Progressão (%)", "Nota final",
           "Módulos com nota máxima na 1ª tentativa", "Moedas acumuladas", "Status", "Critério que definiu a posição",
           "ID Ludos", "Login"]
rk = []
for e in elegiveis:
    status = ("PREMIADO (Top 100)" if e["pos"] <= TOP else "Elegível — fora do Top 100")
    if e["pos"] <= TOP and e in corte_empate: status = "Top 100 — EMPATE NO CORTE"
    rk.append([e["pos"], e["nome"], e["escola"], e["turma"], e["prog"] / 100,
               f"='Notas por Módulo'!{NOTA_COL}{linha_nm[e['pid']]}", e["max1"], e["moedas"], status,
               e["desempate"], e["pid"], e["login"]])
tabela(ws_rk, 4, rk_cols, rk, "Ranking", [8, 34, 15, 24, 11, 10, 14, 11, 24, 26, 9, 30],
       {5: "0.0%", 6: "0.00%", 8: "#,##0"}, destaque=lambda i: elegiveis[i]["pos"] <= TOP)
for i, e in enumerate(elegiveis):
    if e["pos"] <= TOP: ws_rk.cell(row=5 + i, column=9).font = F(size=10, bold=True, color="92400E")

# --- Desclassificados ---
desclass.sort(key=lambda d: (d["escola"] or "", d["turma"] or "", -d["prog"], nome_norm(d["nome"])))
titulo(ws_ds, f"Desclassificados — {len(desclass)} estudantes da SEEDF sem 100% de progressão comprovada", 8)
tabela(ws_ds, 4, ["Nome do estudante", "Escola", "Turma", "Progressão (%)", "Módulos concluídos (registros)",
                  "Motivo", "ID Ludos", "Login"],
       [[d["nome"], d["escola"], d["turma"], d["prog"] / 100, d.get("n_mods_concl", 0), d["motivo"], d["pid"], d["login"]] for d in desclass],
       "Desclassificados", [34, 15, 24, 12, 13, 44, 9, 30], {4: "0.0%"})

# --- Validação ---
titulo(ws_va, "Relatório de validação", 6)
r = 4
def bloco(tit):
    global r
    ws_va.cell(row=r, column=1, value=tit).font = F(size=12, bold=True, color=NAVY); r += 1
def kv(k, v, nota=""):
    global r
    ws_va.cell(row=r, column=1, value=k).font = F(size=10)
    c = ws_va.cell(row=r, column=2, value=v); c.font = F(size=10, bold=True); c.alignment = Alignment(horizontal="right")
    ws_va.cell(row=r, column=3, value=nota).font = F(size=9, color="64748B"); r += 1
n_seedf_sem_registro = sum(1 for d in desclass if d["motivo"].startswith("Não iniciou"))
bloco("Contagens")
kv("Registros de estudantes na trilha (/report/performance, curso 41)", len(perf))
kv("Estudantes da SEEDF que nunca iniciaram (sem registro de performance)", n_seedf_sem_registro, "Entram como desclassificados (0%)")
kv("Total de estudantes analisados", len(perf) + n_seedf_sem_registro)
kv("Excluídos da análise (não são estudantes válidos)", len(excluidos), "Ver lista abaixo, com justificativa")
kv("Elegíveis (100% e 20 módulos comprovados)", len(elegiveis))
kv("Desclassificados", len(desclass))
kv("IDs duplicados (mesmo playerId repetido)", len(dup_ids), "Verificado em performance e play/course")
kv("Possíveis duplicados por nome (contas diferentes, mesmo nome)", len(dup_nomes), "Sinalizados, NÃO removidos")
kv("Registros inconsistentes (progressão x módulos)", len(inconsist))
kv("Módulos da trilha / atividades", f"{N_MOD} / {N_ACT}")
kv("Empates de nota final (grupos)", len(empates_nota), f"{sum(empates_nota.values())} estudantes envolvidos")
kv("Empates não resolvidos após os 3 critérios (grupos)", len(empates_finais), f"{sum(empates_finais.values())} estudantes envolvidos")
r += 1
bloco("Checagens")
kv("Todos os 20 módulos considerados na nota de cada elegível", "SIM", "Nota final = média de exatamente 20 notas de módulo")
kv("Elegíveis com módulo sem registro de tentativa", sum(1 for e in elegiveis if e["sem_tentativa"]))
kv("Melhor nota = maior 'performance' entre as tentativas concluídas", "SIM", "Campo scoreBest/scoreFirst da API são PONTOS, não nota — não usados")
kv("Tentativas não concluídas (abandonadas)", "Ignoradas", "Na Ludos sempre registram performance 0")
mods_sem_nota = [m for m in range(1, N_MOD + 1)
                 if all(all((d[a]["best"] or 0) >= 100 for d in detalhes.values() if a in d and d[a]["n_concl"])
                        for i, a, _ in acts if i == m)]
kv("Módulos sem nenhuma atividade avaliativa (todos tiram 100)", ", ".join(f"M{m}" for m in mods_sem_nota) or "—",
   "Não alteram a ordem (todo elegível concluiu os 20), mas elevam todas as notas igualmente")
r += 1
def lista(tit, cols, dados, larg=None):
    global r
    bloco(tit)
    if not dados:
        ws_va.cell(row=r, column=1, value="Nenhum.").font = F(size=10, italic=True); r += 2; return
    for ci, c in enumerate(cols, 1):
        x = ws_va.cell(row=r, column=ci, value=c); x.font = F(bold=True, color="FFFFFF"); x.fill = HDR
    r += 1
    for linha in dados:
        for ci, v in enumerate(linha, 1):
            x = ws_va.cell(row=r, column=ci, value=v); x.font = F(size=10)
            if isinstance(v, float) and ci == 4: x.number_format = "0.0%"
        r += 1
    r += 1
lista("Inconsistências entre progressão da plataforma e registros dos módulos", ["Estudante", "Escola", "Turma", "Progressão", "Tipo", "Detalhe"],
      [[i["nome"], i["escola"], i["turma"], i["prog"] / 100, i["tipo"], i["detalhe"]] for i in inconsist])
lista("Excluídos da análise (justificativa)", ["Estudante", "Escola", "Turma", "Progressão", "Motivo", "ID Ludos"],
      [[x["nome"], x["escola"], x["turma"], x["prog"] / 100, x["motivo"], x["pid"]] for x in excluidos])
lista("Possíveis duplicados por nome (conferir manualmente)", ["Estudante", "Escola", "Turma", "Progressão", "IDs Ludos", "Logins"],
      [[v[0]["nome"], " / ".join(str(a["escola"]) for a in v), " / ".join(str(a["turma"]) for a in v),
        max(a["prog"] for a in v) / 100, " / ".join(a["pid"] for a in v), " / ".join(str(a["login"]) for a in v)] for v in dup_nomes.values()])
lista("Empates não resolvidos pelos 3 critérios", ["Posição", "Estudante", "Escola", "Nota final", "Mód. nota máx. 1ª", "Moedas"],
      [[e["pos"], e["nome"], e["escola"], e["nota_r"] / 100, e["max1"], e["moedas"]] for e in elegiveis if grupo_total[chave(e)] > 1])
for ci, w in enumerate([58, 22, 26, 12, 48, 40], 1): ws_va.column_dimensions[get_column_letter(ci)].width = w
for row in ws_va.iter_rows(min_row=4):
    for c in row:
        if c.column == 4 and isinstance(c.value, float): c.number_format = "0.0%"
        if c.column == 4 and c.value is not None and ws_va.cell(row=c.row, column=1).value and "Empates não" in str(ws_va.cell(row=c.row, column=1).value): pass

# --- Metodologia ---
titulo(ws_me, "Metodologia", 2)
met = [
    ("Fonte", "API Ludos Pro, último sync: /report/performance (progressão), /report/players (nome, turma, moedas, status), /report/courses (20 módulos e 87 atividades da trilha, ordem oficial), /report/play/course (cada tentativa de cada atividade, com nota 'performance' 0–100)."),
    ("Bloqueio de fim de programa", "Em 30/11/2026 os estudantes da SEEDF foram bloqueados na Ludos (fim do programa). Esse bloqueio é ignorado: cada conta BLOCKED volta ao último status que tinha antes de ser bloqueada (snapshots anteriores de /report/players). Só continua excluída a conta que já estava bloqueada antes disso."),
    ("Elegibilidade", "Progressão = 100% em /report/performance E as 87 atividades dos 20 módulos com pelo menos uma tentativa concluída em /report/play/course. Quem falhar em qualquer uma das duas é desclassificado; divergências entre as duas fontes são listadas na aba Validação."),
    ("Estudantes válidos", "Mesma base do dashboard: turmas da SEEDF vinculadas à Trilha Saldo+. Excluídos (com justificativa na aba Validação): contas bloqueadas, contas de professor/equipe e contas de teste."),
    ("Melhor desempenho da atividade", "Maior nota ('performance') entre as tentativas CONCLUÍDAS da atividade. Não é média de tentativas nem soma de pontos."),
    ("Melhor desempenho do módulo", "Média das melhores notas de todas as atividades do módulo (a Ludos não informa nota por módulo; ela é composta pelas atividades). Fórmula auditável na aba 'Notas por Módulo' (AVERAGEIFS sobre 'Notas por Atividade')."),
    ("Nota final", "Média aritmética das 20 notas de módulo: (M1 + M2 + … + M20) / 20. Conhecimento = 100% da nota. Moedas, pontos, conquistas e engajamento NÃO entram na nota."),
    ("1ª tentativa", "Primeira tentativa CONCLUÍDA de cada atividade (tentativas abandonadas sempre registram nota 0 e não são avaliação). Um módulo conta como 'nota máxima na 1ª tentativa' quando TODAS as suas atividades tiveram 100% na 1ª tentativa concluída."),
    ("Desempate", "1º Maior progressão (todos os elegíveis têm 100%, então não desempata ninguém); 2º Mais módulos com nota máxima na 1ª tentativa; 3º Mais moedas. A nota final é comparada com 2 casas decimais (como exibida). Persistindo o empate, os estudantes recebem a MESMA posição e são sinalizados."),
    ("Campos NÃO usados", "scoreBest/scoreFirst (são pontos, ex.: 500, 1400), performanceBest/performanceFirst do /report/performance (médias da plataforma, não por módulo), ranking nativo de pontos."),
    ("Atenção", "Os módulos " + ", ".join(f"M{m}" for m in mods_sem_nota) + " não têm atividade avaliativa (toda tentativa concluída vale 100%). Eles elevam a nota de todos os elegíveis igualmente e não alteram a ordem do ranking."),
]
for i, (k, v) in enumerate(met, 4):
    ws_me.cell(row=i, column=1, value=k).font = F(size=10, bold=True)
    c = ws_me.cell(row=i, column=2, value=v); c.font = F(size=10); c.alignment = Alignment(wrap_text=True, vertical="top")
    ws_me.cell(row=i, column=1).alignment = Alignment(vertical="top")
    ws_me.row_dimensions[i].height = 15 * (len(v) // 95 + 1)
ws_me.column_dimensions["A"].width = 28; ws_me.column_dimensions["B"].width = 110

# --- Resumo Executivo ---
top = [e for e in elegiveis if e["pos"] <= TOP]
dist = Counter(e["escola"] for e in top)
titulo(ws_exe, "Resumo executivo — Premiação Trilha Saldo+", 4)
r = 4
def ex(k, v, fmt=None):
    global r
    ws_exe.cell(row=r, column=1, value=k).font = F(size=11)
    c = ws_exe.cell(row=r, column=2, value=v); c.font = F(size=11, bold=True); c.alignment = Alignment(horizontal="right")
    if fmt: c.number_format = fmt
    r += 1
ex("Estudantes analisados", len(perf) + n_seedf_sem_registro)
ex("Elegíveis (100% e 20 módulos)", len(elegiveis))
ex("Desclassificados", len(desclass))
ex("Excluídos da análise (bloqueados, equipe, teste)", len(excluidos))
ex("Registros inconsistentes", len(inconsist))
ex(f"Premiados (Top {TOP})", len(top))
ex(f"Escolas participantes no Top {TOP}", len(dist))
if top:
    ex("Nota do 1º colocado", f"='Notas por Módulo'!{NOTA_COL}{linha_nm[top[0]['pid']]}", "0.00%")
    ex(f"Nota do {top[-1]['pos']}º colocado (último do Top {TOP})", f"='Notas por Módulo'!{NOTA_COL}{linha_nm[top[-1]['pid']]}", "0.00%")
ex("Empates de nota final identificados (grupos)", len(empates_nota))
ex("Estudantes envolvidos em empate de nota", sum(empates_nota.values()))
ex("Empates não resolvidos após os 3 critérios", len(empates_finais))
r += 1
ws_exe.cell(row=r, column=1, value=f"Distribuição do Top {TOP} por escola").font = F(size=12, bold=True, color=NAVY); r += 1
for ci, c in enumerate(["Escola", f"No Top {TOP}", "% do Top", "Elegíveis da escola"], 1):
    x = ws_exe.cell(row=r, column=ci, value=c); x.font = F(bold=True, color="FFFFFF"); x.fill = HDR
r += 1; r0 = r
eleg_esc = Counter(e["escola"] for e in elegiveis)
for esc in sorted(set(eleg_esc), key=lambda s: (-dist.get(s, 0), s)):
    ws_exe.cell(row=r, column=1, value=esc).font = F(size=10)
    ws_exe.cell(row=r, column=2, value=f'=COUNTIFS(Ranking!$C$5:$C${4+len(elegiveis)},A{r},Ranking!$A$5:$A${4+len(elegiveis)},"<="&{TOP})').font = F(size=10)
    c = ws_exe.cell(row=r, column=3, value=f"=IF(SUM($B${r0}:$B${r0+len(eleg_esc)-1})=0,0,B{r}/SUM($B${r0}:$B${r0+len(eleg_esc)-1}))")
    c.number_format = "0.0%"; c.font = F(size=10)
    ws_exe.cell(row=r, column=4, value=f"=COUNTIFS(Ranking!$C$5:$C${4+len(elegiveis)},A{r})").font = F(size=10)
    r += 1
if len(elegiveis) < TOP:
    r += 1
    ws_exe.cell(row=r, column=1, value=f"ATENÇÃO: há apenas {len(elegiveis)} estudantes elegíveis — menos que as {TOP} vagas de premiação.").font = F(size=11, bold=True, color="DC2626")
ws_exe.column_dimensions["A"].width = 52
for col in "BCD": ws_exe.column_dimensions[col].width = 18

wb.save(OUT)

# ---------- saída para conferência ----------
print(f"analisados={len(perf)+n_seedf_sem_registro} perf={len(perf)} elegíveis={len(elegiveis)} desclass={len(desclass)} "
      f"excluídos={len(excluidos)} inconsist={len(inconsist)} dup_ids={len(dup_ids)} dup_nomes={len(dup_nomes)}")
print("excluídos:", Counter(x["motivo"] for x in excluidos))
print("inconsistências:", [(i["nome"], i["tipo"], i["detalhe"]) for i in inconsist])
print("dup nomes:", [[(a["nome"], a["pid"], a["turma"], a["prog"]) for a in v] for v in dup_nomes.values()])
print("empates nota:", len(empates_nota), sum(empates_nota.values()), "| não resolvidos:", empates_finais)
print("corte empate:", [(e["pos"], e["nome"]) for e in corte_empate])
print("mods sem nota:", mods_sem_nota)
print("Top distribuição:", dist)
for e in elegiveis[:5] + elegiveis[TOP-3:TOP+2]:
    print(f"  {e['pos']:3} {e['nota']:.4f} max1={e['max1']:2} moedas={e['moedas']:6} {e['escola']:14} {e['nome']} [{e['desempate']}]")
print("último:", elegiveis[-1]["pos"], round(elegiveis[-1]["nota"], 3))
