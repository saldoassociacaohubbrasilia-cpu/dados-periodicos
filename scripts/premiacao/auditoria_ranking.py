"""Auditoria do ranking de premiação: ninguém ficou de fora? Somente leitura.

Recalcula a elegibilidade e a ordem DIRETO dos dados crus da Ludos (último
sync), sem usar a lógica de ranking_alunos.py, e confere contra a planilha
gerada. Também cruza com o cadastro da SEEDF e com o ranking anterior.

Uso:
    python scripts/premiacao/auditoria_ranking.py RANKING.xlsx SAIDA.xlsx \
        [--anterior RANKING_ANTERIOR.xlsx] [--cadastro PLANILHA.xlsx ...]
"""
import argparse, os, re, sys, unicodedata
from collections import Counter, defaultdict
sys.path.insert(0, os.getcwd())

import pandas as pd
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from sqlalchemy import text

from app.database import SessionLocal
from app.institutions import CONTAS_TESTE, EXCLUDED_GROUPS, GROUPNAME_TO_INSTITUTION, GROUPNAME_TO_SCHOOL

TRILHA = "41"
ap = argparse.ArgumentParser()
ap.add_argument("ranking"); ap.add_argument("saida"); ap.add_argument("--anterior")
ap.add_argument("--cadastro", nargs="*", default=[])
args = ap.parse_args()

# ---------------- dados crus ----------------
db = SessionLocal(); db.execute(text("SET TRANSACTION READ ONLY"))
def ultimo(ep):
    return db.execute(text("SELECT payload, fetched_at FROM raw_ludos_snapshot WHERE endpoint=:e "
                           "ORDER BY fetched_at DESC LIMIT 1"), {"e": ep}).one()
players, f_pl = ultimo("/report/players")
perf_all, _ = ultimo("/report/performance")
courses, _ = ultimo("/report/courses")
play, f_play = ultimo(f"/report/play/course/{TRILHA}")
hist = db.execute(text("SELECT payload, fetched_at FROM raw_ludos_snapshot WHERE endpoint='/report/players' "
                       "ORDER BY fetched_at DESC")).all()
db.rollback(); db.close()

def norm(s):
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", s).strip()

curso = next(c for c in courses if str(c["courseId"]) == TRILHA)
act_mod = {a["activityId"]: m["moduleId"] for m in curso["modules"] for a in m["activities"]}
mods = [m["moduleId"] for m in curso["modules"]]
N_ACT, N_MOD = len(act_mod), len(mods)
excl = {norm(g) for g in EXCLUDED_GROUPS} | {norm(g) for g, v in GROUPNAME_TO_INSTITUTION.items() if v == "cvp"}
grupos_41 = {norm(g["groupName"]) for g in curso.get("groups") or []} - excl
teste = {norm(l) for l in CONTAS_TESTE}

pl = {str(p["playerId"]): p for p in players}
perf = {str(x["playerId"]): x for x in perf_all if str(x.get("courseId")) == TRILHA}
pb = {str(p.get("playerId")): p for p in play}

# status antes do bloqueio de 30/11 (primeiro status não-BLOCKED, do mais recente ao mais antigo)
status_antes, bloqueado_desde_sempre = {}, set()
for payload, _ in hist:
    for p in payload or []:
        pid = str(p["playerId"])
        if pid not in status_antes and p.get("status") != "BLOCKED":
            status_antes[pid] = p.get("status")
ja_bloqueado_antes = {pid for pid, p in pl.items() if p.get("status") == "BLOCKED" and pid not in status_antes}

def turma_seedf(p):
    gs = [str(g["groupName"]).strip() for g in (p or {}).get("groups") or [] if g.get("groupName")]
    return next((g for g in gs if norm(g) in grupos_41), None), gs

# ---------------- universo: qualquer um ligado à trilha 41 ----------------
U = set(perf) | set(pb) | {pid for pid, p in pl.items() if turma_seedf(p)[0]}
linhas = {}
for pid in U:
    p = pl.get(pid); turma, grupos = turma_seedf(p)
    best, first, tent = {}, {}, Counter()
    for m in (pb.get(pid) or {}).get("modules") or []:
        for a in m.get("activities") or []:
            aid = a.get("activityId")
            if aid not in act_mod: continue
            plays = a.get("plays") or []; tent[aid] += len(plays)
            c = sorted((j for j in plays if j.get("completed")), key=lambda j: str(j.get("startDate")))
            if c:
                best[aid] = max(j.get("performance") or 0 for j in c); first[aid] = c[0].get("performance") or 0
    faltam = [aid for aid in act_mod if aid not in best]
    completo = not faltam
    mod_nota = {m: sum(best[a] for a in act_mod if act_mod[a] == m) / sum(1 for a in act_mod if act_mod[a] == m)
                for m in mods} if completo else {}
    prog = float((perf.get(pid) or {}).get("progression") or 0)
    gestor = bool(p and (p.get("managerId") or p.get("managerLogin")))
    login = (p or {}).get("login")
    motivo = None
    if p is None: motivo = "Sem cadastro em /report/players"
    elif norm(login) in teste: motivo = "Conta de teste"
    elif pid in ja_bloqueado_antes: motivo = "Já estava bloqueada antes do fim do programa"
    elif not gestor: motivo = "Sem professor responsável (tratada como equipe)"
    elif turma is None: motivo = "Sem turma da SEEDF vinculada à trilha"
    elif not completo and prog < 100: motivo = f"Não concluiu ({N_ACT - len(faltam)}/{N_ACT} atividades, progressão {prog:.0f}%)"
    elif not completo: motivo = f"Progressão 100%, mas faltam {len(faltam)} atividade(s) concluída(s)"
    elif prog < 100: motivo = f"Concluiu as {N_ACT} atividades, mas progressão {prog:.0f}%"
    linhas[pid] = dict(pid=pid, nome=(p or {}).get("playerName"), login=login, turma=turma,
        escola=GROUPNAME_TO_SCHOOL.get(turma, turma) if turma else None, grupos=", ".join(grupos),
        gestor=(p or {}).get("managerLogin"), status_ludos=(p or {}).get("status"), status_antes=status_antes.get(pid),
        prog=prog, n_concl=N_ACT - len(faltam), faltam=faltam, tent_faltantes=sum(tent[a] for a in faltam),
        completo=completo, nota=(sum(mod_nota.values()) / N_MOD) if completo else None,
        max1=sum(1 for m in mods if all(first.get(a, 0) >= 100 for a in act_mod if act_mod[a] == m)) if completo else 0,
        moedas=(p or {}).get("coins") or 0, motivo=motivo, elegivel=motivo is None)

# ordem independente: nota (2 casas) → módulos 100 na 1ª tentativa → moedas
eleg = sorted((l for l in linhas.values() if l["elegivel"]), key=lambda l: (-round(l["nota"], 2), -l["max1"], -l["moedas"]))
pos, chave_ant = 0, None
for i, l in enumerate(eleg, 1):
    ch = (round(l["nota"], 2), l["max1"], l["moedas"])
    if ch != chave_ant: pos = i
    l["pos_audit"], chave_ant = pos, ch

# ---------------- planilha gerada ----------------
def ler_aba(path, aba, col_id="ID Ludos"):
    ws = load_workbook(path, read_only=True)[aba]
    rows = list(ws.iter_rows(values_only=True))
    h = next(i for i, r in enumerate(rows) if r and col_id in r)
    cols = rows[h]
    return [dict(zip(cols, r)) for r in rows[h + 1:] if r and r[cols.index(col_id)] is not None]

rk = {str(r["ID Ludos"]): r for r in ler_aba(args.ranking, "Ranking")}
dq = {str(r["ID Ludos"]): r for r in ler_aba(args.ranking, "Desclassificados")}

achados = []  # (gravidade, verificação, pid, detalhe)
def achado(g, v, pid, d): achados.append((g, v, pid, d))

exp_ids = {l["pid"] for l in eleg}
for pid in exp_ids - set(rk):
    achado("CRÍTICO", "Elegível que NÃO está no ranking", pid, f"pos. esperada {linhas[pid]['pos_audit']}, nota {linhas[pid]['nota']:.4f}")
for pid in set(rk) - exp_ids:
    achado("CRÍTICO", "No ranking sem ser elegível", pid, linhas.get(pid, {}).get("motivo") or "fora do universo")
for l in eleg:
    r = rk.get(l["pid"])
    if r and int(r["Posição"]) != l["pos_audit"]:
        achado("CRÍTICO", "Posição diferente da recalculada", l["pid"], f"planilha {r['Posição']} × auditoria {l['pos_audit']}")
top_audit = {l["pid"] for l in eleg if l["pos_audit"] <= 100}
top_plan = {pid for pid, r in rk.items() if int(r["Posição"]) <= 100}
for pid in top_audit ^ top_plan:
    achado("CRÍTICO", "Top 100 diverge", pid, "só na auditoria" if pid in top_audit else "só na planilha")

# todo mundo do universo precisa estar em algum lugar
fora = [l for l in linhas.values() if l["pid"] not in rk and l["pid"] not in dq]
for l in fora:
    tipo = "OK" if (l["motivo"] or "").startswith(("Conta de teste", "Sem professor", "Sem turma", "Sem cadastro", "Já estava")) or l["prog"] == 0 else "ATENÇÃO"
    if l["n_concl"] > 0 or tipo == "ATENÇÃO":
        achado("ATENÇÃO" if l["n_concl"] >= N_ACT * 0.9 else "INFO", "Não aparece no ranking nem nos desclassificados", l["pid"],
               f"{l['motivo'] or 'elegível?'} · {l['n_concl']}/{N_ACT} atividades")

# quase lá: pode ter ficado de fora por detalhe
for l in linhas.values():
    if not l["elegivel"] and l["turma"] and l["n_concl"] >= N_ACT - 3:
        falt = ", ".join(str(a) for a in l["faltam"])
        achado("ATENÇÃO" if l["n_concl"] == N_ACT or l["prog"] >= 100 else "INFO", "Quase elegível (faltam ≤ 3 atividades)", l["pid"],
               f"{l['motivo']} · atividades faltando: {falt or '—'} · tentativas não concluídas nelas: {l['tent_faltantes']}")
    if l["completo"] and l["motivo"] and not l["motivo"].startswith("Concluiu"):
        achado("ATENÇÃO", "Concluiu tudo, mas foi excluído", l["pid"], l["motivo"])

# contas duplicadas (mesmo nome em 2 IDs dividiria o progresso)
por_nome = defaultdict(list)
for l in linhas.values():
    if l["nome"]: por_nome[norm(l["nome"])].append(l)
for nome, ls in por_nome.items():
    if len(ls) > 1:
        for l in ls:
            achado("ATENÇÃO", "Mesmo nome em mais de uma conta", l["pid"], f"{len(ls)} contas: " + ", ".join(f"{x['login']} ({x['n_concl']} ativ.)" for x in ls))

for l in linhas.values():
    if l["turma"] and l["status_ludos"] == "BLOCKED" and l["status_antes"] is None:
        achado("ATENÇÃO", "Bloqueado sem status anterior conhecido", l["pid"], "")
    if l["turma"] and l["turma"] not in GROUPNAME_TO_SCHOOL:
        achado("INFO", "Turma sem escola mapeada", l["pid"], l["turma"])

# ranking anterior: ninguém pode perder elegibilidade nem nota (melhor nota não diminui)
comp_ant = []
if args.anterior:
    ant = {str(r["ID Ludos"]): r for r in ler_aba(args.anterior, "Ranking")}
    for pid, r in ant.items():
        l = linhas.get(pid); pa = int(r["Posição"])
        if not l or not l["elegivel"]:
            achado("CRÍTICO", "Era elegível no ranking anterior e agora não é", pid, (l or {}).get("motivo") or "sumiu")
            continue
        comp_ant.append(dict(pid=pid, nome=l["nome"], escola=l["escola"], pos_ant=pa, pos_atual=l["pos_audit"]))
        if pa <= 100 < l["pos_audit"]:
            achado("INFO", "Saiu do Top 100 desde o ranking anterior", pid, f"{pa}º → {l['pos_audit']}º (novos concluintes com nota maior)")
    for l in eleg:
        if l["pid"] not in ant:
            comp_ant.append(dict(pid=l["pid"], nome=l["nome"], escola=l["escola"], pos_ant=None, pos_atual=l["pos_audit"]))

# cadastro da SEEDF: todo login cadastrado existe na Ludos e está no universo?
cad = []
login_pl = {norm(p.get("login")): str(p["playerId"]) for p in players}
for path in args.cadastro:
    for aba, df in pd.read_excel(path, sheet_name=None).items():
        col = next((c for c in df.columns if norm(c) == "login"), None)
        if not col: continue
        nome_col = next((c for c in df.columns if "nome" in norm(c) and "alun" in norm(c)), None)
        for _, r in df.iterrows():
            lg = norm(r[col])
            if not lg or lg == "nan": continue
            pid = login_pl.get(lg)
            cad.append(dict(arquivo=os.path.basename(path), aba=aba, login=r[col], nome=r[nome_col] if nome_col else None,
                            pid=pid, situacao=("Não existe na Ludos (login)" if not pid else
                                               "Ranking" if pid in rk else
                                               linhas[pid]["motivo"] if pid in linhas else "Fora da trilha 41")))
cad_df = pd.DataFrame(cad).drop_duplicates("login") if cad else pd.DataFrame()
if not cad_df.empty:
    for _, r in cad_df[cad_df["situacao"].isin(["Não existe na Ludos (login)", "Fora da trilha 41"])].iterrows():
        achado("INFO", "Login do cadastro sem conta na trilha", r["pid"] or "", f"{r['login']} · {r['nome']} ({r['aba']}): {r['situacao']}")

# ---------------- saída ----------------
GR = {"CRÍTICO": 0, "ATENÇÃO": 1, "INFO": 2}
achados.sort(key=lambda a: (GR[a[0]], a[1], str(a[2])))
NAVY = "1F3A5F"
wb = Workbook(); ws = wb.active; ws.title = "Resumo"
cnt = Counter(a[0] for a in achados)
mot = Counter(l["motivo"].split(" (")[0] if l["motivo"] else "Elegível" for l in linhas.values())
resumo = [
    ("Auditoria do ranking de premiação — Trilha Saldo+", None),
    ("Sync usado (play/course)", f_play.strftime("%d/%m/%Y %H:%M UTC")),
    ("Planilha auditada", os.path.basename(args.ranking)),
    ("Universo (qualquer conta ligada à trilha 41)", len(linhas)),
    ("Elegíveis recalculados", len(eleg)),
    ("Elegíveis na planilha", len(rk)),
    ("Top 100 igual ao recalculado?", "SIM" if top_audit == top_plan else "NÃO"),
    ("Posições iguais às recalculadas?", "SIM" if not any(a[1] == "Posição diferente da recalculada" for a in achados) else "NÃO"),
    ("Achados CRÍTICOS", cnt["CRÍTICO"]), ("Achados de ATENÇÃO", cnt["ATENÇÃO"]), ("Achados INFO", cnt["INFO"]),
    (None, None), ("Situação de cada conta do universo", None),
] + sorted(mot.items(), key=lambda x: -x[1])
for i, (k, v) in enumerate(resumo, 1):
    ws.cell(row=i, column=1, value=k).font = Font(bold=i in (1, 13), size=13 if i == 1 else 10, color=NAVY if i in (1, 13) else None)
    ws.cell(row=i, column=2, value=v)
ws.column_dimensions["A"].width = 60; ws.column_dimensions["B"].width = 28

def aba(nome, cols, dados, larg):
    w = wb.create_sheet(nome)
    for c, h in enumerate(cols, 1):
        x = w.cell(row=1, column=c, value=h); x.font = Font(bold=True, color="FFFFFF"); x.fill = PatternFill("solid", fgColor=NAVY)
        x.alignment = Alignment(wrap_text=True, vertical="center")
    for r, d in enumerate(dados, 2):
        for c, v in enumerate(d, 1): w.cell(row=r, column=c, value=v)
    for c, l in enumerate(larg, 1): w.column_dimensions[get_column_letter(c)].width = l
    w.freeze_panes = "A2"; w.auto_filter.ref = w.dimensions

L = lambda pid: linhas.get(str(pid), {})
aba("Achados", ["Gravidade", "Verificação", "ID Ludos", "Nome", "Escola", "Turma", "Detalhe"],
    [(g, v, pid, L(pid).get("nome"), L(pid).get("escola"), L(pid).get("turma"), d) for g, v, pid, d in achados],
    [11, 42, 10, 36, 16, 24, 80])
aba("Todas as contas", ["ID Ludos", "Nome", "Login", "Escola", "Turma", "Grupos", "Professor", "Status Ludos hoje",
                        "Status antes do bloqueio", "Progressão (%)", "Atividades concluídas", "Nota final", "Módulos 100 na 1ª",
                        "Moedas", "Posição recalculada", "Posição na planilha", "Situação"],
    [(l["pid"], l["nome"], l["login"], l["escola"], l["turma"], l["grupos"], l["gestor"], l["status_ludos"], l["status_antes"],
      l["prog"], l["n_concl"], round(l["nota"], 4) if l["nota"] is not None else None, l["max1"] if l["completo"] else None,
      l["moedas"], l.get("pos_audit"), (rk.get(l["pid"]) or {}).get("Posição"),
      "Elegível" if l["elegivel"] else l["motivo"]) for l in sorted(linhas.values(), key=lambda l: (l.get("pos_audit") or 9999, -l["n_concl"]))],
    [10, 34, 28, 16, 24, 30, 22, 12, 12, 10, 10, 10, 10, 9, 10, 10, 50])
if comp_ant:
    aba("Comparação anterior", ["ID Ludos", "Nome", "Escola", "Posição anterior", "Posição atual"],
        [(c["pid"], c["nome"], c["escola"], c["pos_ant"], c["pos_atual"]) for c in sorted(comp_ant, key=lambda c: c["pos_atual"])],
        [10, 36, 16, 12, 12])
if not cad_df.empty:
    aba("Cadastro SEEDF", ["Arquivo", "Aba", "Login", "Nome", "ID Ludos", "Situação"],
        cad_df[["arquivo", "aba", "login", "nome", "pid", "situacao"]].values.tolist(), [30, 20, 30, 36, 10, 50])
wb.save(args.saida)

print(f"universo={len(linhas)} elegíveis(auditoria)={len(eleg)} elegíveis(planilha)={len(rk)} "
      f"top100 igual={top_audit == top_plan} críticos={cnt['CRÍTICO']} atenção={cnt['ATENÇÃO']} info={cnt['INFO']}")
for k, v in sorted(mot.items(), key=lambda x: -x[1]): print(f"  {v:4} {k}")
for g, v, pid, d in achados:
    if g != "INFO": print(f"[{g}] {v} · {pid} {L(pid).get('nome')} ({L(pid).get('escola')}) · {d}")
print("INFO:", Counter(a[1] for a in achados if a[0] == "INFO"))
if not cad_df.empty: print("cadastro:", Counter(cad_df["situacao"].map(lambda s: s.split(" (")[0])))
