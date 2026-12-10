"""Indicadores por escola — Trilha Saldo+ (somente leitura). Exporta dados p/ a planilha."""
import sys, os, json, statistics as st, datetime as dt
from collections import defaultdict, Counter
from types import SimpleNamespace
sys.path.insert(0, os.getcwd())
from sqlalchemy import text, select
from app.database import SessionLocal
from app.models import Student
from app.institutions import get_school_display_name, montar_categorias_por_grupo, is_excluded_group, is_conta_teste
from app.ingestion.transform import _build_trilha_groups, _grupo_do_curso, _corrigir_ordem_modulos
from _status_bloqueio import status_antes_do_bloqueio  # noqa: E402

TRILHA, TOP = "41", 100
db = SessionLocal(); db.execute(text("SET TRANSACTION READ ONLY"))
L = lambda ep: db.execute(text("SELECT payload, fetched_at FROM raw_ludos_snapshot WHERE endpoint=:e ORDER BY fetched_at DESC LIMIT 1"), {"e": ep}).one()
players, f_pl = L("/report/players"); perf_all, _ = L("/report/performance"); courses, _ = L("/report/courses"); play, f_play = L(f"/report/play/course/{TRILHA}")
students = {r[0]: SimpleNamespace(is_staff=r[1], status=r[2], last=r[3]) for r in db.execute(
    select(Student.external_id, Student.is_staff, Student.account_status, Student.last_access)).all()}
status_antes_do_bloqueio(db, players)  # bloqueio de fim de programa (30/11/2026) não exclui ninguém
db.rollback(); db.close()

cat = montar_categorias_por_grupo(courses); g41 = _build_trilha_groups(courses).get(TRILHA)
MODS = _corrigir_ordem_modulos(TRILHA, next(c for c in courses if str(c["courseId"]) == TRILHA)["modules"])
acts = [(i, a["activityId"]) for i, m in enumerate(MODS, 1) for a in m["activities"]]
act_mod = dict((a, i) for i, a in acts)
perf = {str(x["playerId"]): x for x in perf_all if str(x.get("courseId")) == TRILHA}
playb = {str(p["playerId"]): p for p in play}
agora = dt.datetime.now(dt.timezone.utc)

def extra_de(p):
    gr = [{"group_name": str(g["groupName"]).strip(), "group_id": g.get("groupId"), "integration_code": g.get("integrationCode")}
          for g in (p.get("groups") or []) if g.get("groupName")]
    prim = next((g for g in gr if not is_excluded_group(g["group_name"])), gr[0] if gr else {})
    return {"group_name": prim.get("group_name"), "grupos": gr, "group_id": prim.get("group_id"), "integration_code": prim.get("integration_code")}

alunos = []
for p in players:
    pid = str(p["playerId"]); s = students.get(pid)
    if s is None or p.get("status") == "BLOCKED" or s.is_staff or is_conta_teste(p.get("login")): continue
    g = _grupo_do_curso(extra_de(p), g41, "secretaria", cat, aceita_principal=pid in perf)
    if not g or g["group_name"] == "Sem Turma": continue
    pf = perf.get(pid, {}); prog = float(pf.get("progression") or 0)
    best, first, first_any = {}, {}, {}
    for m in (playb.get(pid) or {}).get("modules") or []:
        for a in m.get("activities") or []:
            if a.get("activityId") not in act_mod: continue
            c = sorted((j for j in a.get("plays") or [] if j.get("completed")), key=lambda j: str(j["startDate"]))
            todas = sorted((j for j in a.get("plays") or []), key=lambda j: str(j["startDate"]))
            if todas: first_any[a["activityId"]] = todas[0]["performance"] if todas[0].get("completed") else 0
            if c:
                best[a["activityId"]] = max(j["performance"] for j in c); first[a["activityId"]] = c[0]["performance"]
    mod_best = {}
    for m in range(1, 21):
        ats = [a for i, a in acts if i == m]
        if all(a in best for a in ats): mod_best[m] = sum(best[a] for a in ats) / len(ats)
    mod_first = {m: sum(first[a] for i, a in acts if i == m) / sum(1 for i, a in acts if i == m)
                 for m in mod_best}
    ultimo = max((str(j["startDate"]) for m in (playb.get(pid) or {}).get("modules") or [] for a in m.get("activities") or []
                  for j in a.get("plays") or [] if j.get("completed")), default=None)
    completo = len(mod_best) == 20 and prog >= 100
    nota = sum(mod_best.values()) / 20 if completo else None
    max1 = sum(1 for m in range(1, 21) if all(first.get(a, 0) >= 100 for i, a in acts if i == m)) if completo else 0
    alunos.append(dict(pid=pid, nome=p.get("playerName"), turma=g["group_name"], escola=get_school_display_name(g["group_name"]),
        conta_ativa=p.get("status") == "ACTIVE", prog=prog, iniciou=prog > 0, completo=completo, nota=nota, max1=max1, max1_any=(sum(1 for m in range(1, 21) if all(first_any.get(a, 0) >= 100 for i, a in acts if i == m)) if completo else 0), mods_max=[m for m in range(1, 21) if completo and all(first.get(a, 0) >= 100 for i, a in acts if i == m)],
        moedas=p.get("coins") or 0,
        desemp=(sum(best.values()) / len(best)) if best else None,  # média das melhores notas nas atividades concluídas
        mod_best=mod_best, nota_first=(sum(mod_first.values()) / 20) if len(mod_best) == 20 and prog >= 100 else None, ultimo=ultimo,
        acesso30=bool(s.last and (agora - s.last).days <= 30)))



import json
from itertools import groupby
eleg = sorted([a for a in alunos if a["completo"]], key=lambda a: (-round(a["nota"], 2), -a["prog"], -a["max1"], -a["moedas"]))
pos = {a["pid"]: i + 1 for i, a in enumerate(eleg)}
grupos = []
for nota, g in groupby(eleg, key=lambda a: round(a["nota"], 2)):
    g = list(g)
    if len(g) > 1: grupos.append(g)
out = []
for g in grupos:
    for k, a in enumerate(g):
        prox = g[k + 1] if k + 1 < len(g) else None
        dec = "" if prox is None else ("2º critério" if a["max1"] != prox["max1"] else "3º critério" if a["moedas"] != prox["moedas"] else "SEM DESEMPATE")
        out.append(dict(grupo=grupos.index(g) + 1, pos=pos[a["pid"]], nome=a["nome"], escola=a["escola"], turma=a["turma"], nota=a["nota"], prog=a["prog"],
                        max1=a["max1"], max1_any=a["max1_any"], mods=a["mods_max"], moedas=a["moedas"], vence_proximo_por=dec))
json.dump(out, open(sys.argv[1], "w", encoding="utf-8"), ensure_ascii=False, indent=1)
for o in out:
    print(f"G{o['grupo']:2} {o['pos']:3}º {o['nome'][:26]:26} {o['escola'][:13]:13} nota={o['nota']:.4f} max1={o['max1']:2} (c/abandono {o['max1_any']:2}) moedas={o['moedas']:5} -> {o['vence_proximo_por']}")
# muda a ordem se 1a tentativa incluir abandonadas?
alt = sorted(eleg, key=lambda a: (-round(a["nota"], 2), -a["prog"], -a["max1_any"], -a["moedas"]))
dif = [(pos[a["pid"]], i + 1, a["nome"]) for i, a in enumerate(alt) if pos[a["pid"]] != i + 1]
print("muda com abandonadas:", dif)
top_in = {a["pid"] for a in eleg[:100]} ^ {a["pid"] for a in alt[:100]}
print("troca no top100:", top_in)
