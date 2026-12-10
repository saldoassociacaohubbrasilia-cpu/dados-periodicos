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
    best, first = {}, {}
    for m in (playb.get(pid) or {}).get("modules") or []:
        for a in m.get("activities") or []:
            if a.get("activityId") not in act_mod: continue
            c = sorted((j for j in a.get("plays") or [] if j.get("completed")), key=lambda j: str(j["startDate"]))
            if c:
                best[a["activityId"]] = max(j["performance"] for j in c); first[a["activityId"]] = c[0]["performance"]
    mod_best = {}
    for m in range(1, 21):
        ats = [a for i, a in acts if i == m]
        if all(a in best for a in ats): mod_best[m] = sum(best[a] for a in ats) / len(ats)
    completo = len(mod_best) == 20 and prog >= 100
    nota = sum(mod_best.values()) / 20 if completo else None
    max1 = sum(1 for m in range(1, 21) if all(first.get(a, 0) >= 100 for i, a in acts if i == m)) if completo else 0
    alunos.append(dict(pid=pid, nome=p.get("playerName"), turma=g["group_name"], escola=get_school_display_name(g["group_name"]),
        conta_ativa=p.get("status") == "ACTIVE", prog=prog, iniciou=prog > 0, completo=completo, nota=nota, max1=max1,
        moedas=p.get("coins") or 0,
        desemp=(sum(best.values()) / len(best)) if best else None,  # média das melhores notas nas atividades concluídas
        mod_best=mod_best,
        acesso30=bool(s.last and (agora - s.last).days <= 30)))

eleg = sorted([a for a in alunos if a["completo"]], key=lambda a: (-round(a["nota"], 2), -a["prog"], -a["max1"], -a["moedas"]))
top_ids = {a["pid"] for a in eleg[:TOP]}
for a in alunos: a["top100"] = a["pid"] in top_ids

esc = defaultdict(list)
for a in alunos: esc[a["escola"]].append(a)
out = []
for e, v in sorted(esc.items()):
    n = len(v); ini = [a for a in v if a["iniciou"]]; conc = [a for a in v if a["completo"]]
    d = [a["desemp"] for a in ini if a["desemp"] is not None]
    # média por módulo da melhor tentativa (entre quem concluiu o módulo), depois média dos 20
    por_mod = [st.mean([a["mod_best"][m] for a in v if m in a["mod_best"]]) for m in range(1, 21)
               if any(m in a["mod_best"] for a in v)]
    out.append(dict(escola=e, turmas=len({a["turma"] for a in v}), matriculados=n,
        contas_ativas=sum(a["conta_ativa"] for a in v), iniciaram=len(ini), concluiram=len(conc),
        prog100=sum(1 for a in v if a["prog"] >= 100), acesso30=sum(a["acesso30"] for a in v),
        prog_medio=st.mean(a["prog"] for a in v) / 100,
        desemp_medio=(st.mean(d) / 100) if d else None,
        media_mod=(st.mean(por_mod) / 100) if por_mod else None, n_mod_com_dado=len(por_mod),
        top100=sum(a["top100"] for a in v),
        desvio=(st.pstdev(d) / 100) if len(d) > 1 else None, n_desemp=len(d),
        nota_media_concl=(st.mean(a["nota"] for a in conc) / 100) if conc else None))
json.dump({"escolas": out, "sync": f_play.isoformat(), "n_alunos": len(alunos), "n_eleg": len(eleg)},
          open(sys.argv[1], "w", encoding="utf-8"), ensure_ascii=False, indent=1)
for o in out:
    print(f"{o['escola']:14} n={o['matriculados']:3} ativas={o['contas_ativas']/o['matriculados']:.0%} ini={o['iniciaram']/o['matriculados']:.0%} "
          f"conc={o['concluiram']/o['matriculados']:.0%} p100={o['prog100']} ac30={o['acesso30']/o['matriculados']:.0%} prog={o['prog_medio']:.0%} | "
          f"desemp={o['desemp_medio']} mod={o['media_mod']} ({o['n_mod_com_dado']} mód) top100={o['top100']} ({o['top100']/o['matriculados']:.0%}) dp={o['desvio']} nota_concl={o['nota_media_concl']}")
print(len(alunos), len(eleg))
