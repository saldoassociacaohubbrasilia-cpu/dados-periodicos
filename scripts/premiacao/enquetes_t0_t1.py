"""
Enquetes T0 × T1 de uma trilha, a partir da planilha exportada do painel da Ludos
("ludospro_enquetes_<data>.xlsx" — a API não tem endpoint de enquetes).

T0 = "Formulário Inicial" (módulo 1) · T1 = "Formulário Final" (último módulo).
Calcula só números AGREGADOS (sem nome, sem respostas abertas) e:
  - grava em JSON (--json), para o relatório em PDF;
  - com --gravar, grava no banco (raw_ludos_snapshot, endpoint "/enquetes/t0-t1/<trilha>"),
    de onde o dashboard lê via GET /api/v1/enquetes-t0-t1 (com login).
O repositório é público: nenhum dado de enquete vai para arquivo versionado.

Base: só quem pertence à trilha (grupo da mesma categoria do curso — ex.: "CVP - 46"
para o curso 45), fora contas de teste/equipe. Respondente de outra instituição que
respondeu o formulário do curso (ex.: estudante da SEEDF) fica fora e é contado à parte.

Uso (na raiz do projeto):
    python scripts/premiacao/enquetes_t0_t1.py ludospro_enquetes_<data>.xlsx --trilha 45 --json saida.json [--gravar]
"""
import argparse
import datetime as dt
import json
import os
import re
import sys
import unicodedata
from collections import Counter, defaultdict

sys.path.insert(0, os.getcwd())

from openpyxl import load_workbook  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.database import SessionLocal  # noqa: E402
from app.institutions import CURSOS, is_conta_equipe, is_excluded_group, montar_categorias_por_grupo  # noqa: E402

ENDPOINT_BANCO = "/enquetes/t0-t1/{trilha}"

# Perguntas que se repetem no T0 e no T1 (casadas pelo texto, sem acento/maiúscula).
# escala: frequencia (1 Nunca … 5 Sempre) ou concordancia (1 Discordo totalmente … 5 Concordo totalmente)
COMPARAVEIS = [
    ("planejamento", "Planejo como vou gastar meu dinheiro", r"planeja como vai gastar", "frequencia"),
    ("futuro", "Penso no futuro antes de gastar", r"pensa\w* no futuro antes de gastar", "frequencia"),
    ("controle", "Controlo ou registro meus gastos", r"^voce controla ou registra seus gastos", "frequencia"),
    ("precos", "Comparo preços antes de comprar", r"compara precos antes de comprar", "frequencia"),
    ("guardar", "Guardo dinheiro quando possível", r"guarda dinheiro quando possivel", "frequencia"),
    ("orcamento", "Sei organizar um orçamento pessoal", r"sabe como organizar um orcamento", "concordancia"),
    ("poupar", "Entendo a importância de poupar", r"entende a importancia de poupar", "concordancia"),
]
GUARDA_MES = r"quanto voce consegue guardar por mes"
ROTULOS = {
    "frequencia": ["Nunca", "Raramente", "Às vezes", "Frequentemente", "Sempre"],
    "concordancia": ["Discordo totalmente", "Discordo", "Neutro", "Concordo", "Concordo totalmente"],
}
# Perguntas do T0 que descrevem o perfil (não se repetem no T1)
PERFIL = [r"qual a sua idade", r"voce estuda atualmente", r"voce trabalha atualmente", r"possui conta bancaria",
          r"possui renda propria", r"quando voce recebe dinheiro", r"conhece o programa pe-de-meia"]


def norm(t):
    t = unicodedata.normalize("NFKD", str(t or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", t).strip()


def limpa(t):
    return re.sub(r"\s+", " ", str(t or "")).strip().rstrip(".").strip()


def likert(alt):
    m = re.match(r"\s*([1-5])\b", str(alt or ""))
    return int(m.group(1)) if m else None


def ordem_guarda(cat):
    n = norm(cat)
    if "nao guardo" in n: return 0
    if n.startswith("ate"): return 1
    nums = [int(x) for x in re.findall(r"\d+", n)]
    if "acima" in n: return 9
    return 2 + (nums[0] if nums else 0) / 1000


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("planilha")
    ap.add_argument("--trilha", default="45")
    ap.add_argument("--json", required=True)
    ap.add_argument("--gravar", action="store_true", help="grava o resultado agregado no banco (dashboard)")
    a = ap.parse_args()
    trilha = a.trilha
    categoria = CURSOS.get(trilha, {}).get("categoria", "secretaria")

    # ---------------- respostas da planilha
    rows = load_workbook(a.planilha, read_only=True).worksheets[0].iter_rows(values_only=True)
    h = next(rows)
    R = [dict(zip(h, r)) for r in rows if r and str(r[h.index("id_curso")]) == trilha]
    if not R:
        sys.exit(f"Nenhuma resposta do curso {trilha} na planilha.")

    # ---------------- quem pertence à trilha (último sync)
    db = SessionLocal(); db.execute(text("SET TRANSACTION READ ONLY"))
    q = "SELECT payload FROM raw_ludos_snapshot WHERE endpoint=:e ORDER BY fetched_at DESC LIMIT 1"
    players = db.execute(text(q), {"e": "/report/players"}).scalar() or []
    courses = db.execute(text(q), {"e": "/report/courses"}).scalar() or []
    db.rollback(); db.close()
    cats = montar_categorias_por_grupo(courses)
    P = {str(p["playerId"]): p for p in players}

    def motivo_fora(pid):
        p = P.get(pid)
        if p is None: return "não encontrado na Ludos"
        if is_conta_equipe(p.get("login")): return "conta de teste/equipe"
        grupos = [str(g.get("groupName") or "").strip() for g in p.get("groups") or []]
        if not any(cats.get(g.lower()) == categoria and not is_excluded_group(g) for g in grupos):
            return "estudante de outra instituição"
        return None

    # ---------------- formulários T0 / T1 (uma resposta por estudante)
    form = {}
    for r in R:
        t = norm(r["titulo"])
        if "formulario inicial" in t: form.setdefault("t0", set()).add(r["id_enquete"])
        elif "formulario final" in t: form.setdefault("t1", set()).add(r["id_enquete"])
    resp = {"t0": defaultdict(lambda: defaultdict(list)), "t1": defaultdict(lambda: defaultdict(list))}
    rodada = {}
    fora = Counter()
    vistos_fora = set()
    for r in R:
        fase = next((f for f, ids in form.items() if r["id_enquete"] in ids), None)
        if not fase: continue
        pid = str(r["id_player"])
        mot = motivo_fora(pid)
        if mot:
            if (pid, fase) not in vistos_fora: fora[f"{fase.upper()}: {mot}"] += 1; vistos_fora.add((pid, fase))
            continue
        chave = (fase, pid)
        # T0 = primeira vez que respondeu; T1 = última
        ini = r["inicio"] or dt.datetime.min
        atual = rodada.get(chave)
        if atual is None or (fase == "t0" and ini < atual[1]) or (fase == "t1" and ini > atual[1]):
            if atual is not None and atual[0] != r["id_rodada"]:
                resp[fase][pid].clear()
            rodada[chave] = (r["id_rodada"], ini)
        if rodada[chave][0] != r["id_rodada"]: continue
        resp[fase][pid][limpa(r["pergunta"])].append((limpa(r["alternativa"]) if r["alternativa"] not in (None, "None") else None,
                                                      limpa(r["resposta"]) if r["resposta"] else None))

    t0, t1 = resp["t0"], resp["t1"]
    pares = sorted(set(t0) & set(t1))

    def achar(respostas, padrao):
        for perg, v in respostas.items():
            if re.search(padrao, norm(perg)): return perg, v
        return None, None

    def valor(respostas, padrao):
        _, v = achar(respostas, padrao)
        return likert(v[0][0]) if v else None

    def resumo(vals):
        vals = [v for v in vals if v is not None]
        if not vals: return {"n": 0, "media": None, "favoravel_pct": None, "dist": [0] * 5}
        return {"n": len(vals), "media": round(sum(vals) / len(vals), 2),
                "favoravel_pct": round(100 * sum(1 for v in vals if v >= 4) / len(vals), 1),
                "dist": [sum(1 for v in vals if v == k) for k in range(1, 6)]}

    comparacao = []
    for chave, rotulo, padrao, escala in COMPARAVEIS:
        v0 = {pid: valor(r, padrao) for pid, r in t0.items()}
        v1 = {pid: valor(r, padrao) for pid, r in t1.items()}
        pp = [(v0[p], v1[p]) for p in pares if v0.get(p) is not None and v1.get(p) is not None]
        comparacao.append({
            "chave": chave, "rotulo": rotulo, "escala": escala, "rotulos_escala": ROTULOS[escala],
            "pergunta_t0": achar(next(iter(t0.values()), {}), padrao)[0] if t0 else None,
            "t0": resumo(v0.values()), "t1": resumo(v1.values()),
            "pareado": {"n": len(pp),
                        "t0_media": round(sum(x for x, _ in pp) / len(pp), 2) if pp else None,
                        "t1_media": round(sum(y for _, y in pp) / len(pp), 2) if pp else None,
                        "t0_favoravel_pct": round(100 * sum(1 for x, _ in pp if x >= 4) / len(pp), 1) if pp else None,
                        "t1_favoravel_pct": round(100 * sum(1 for _, y in pp if y >= 4) / len(pp), 1) if pp else None,
                        "melhorou": sum(1 for x, y in pp if y > x), "manteve": sum(1 for x, y in pp if y == x),
                        "piorou": sum(1 for x, y in pp if y < x)},
        })

    def categorica(respostas_por_aluno, padrao):
        cont = Counter()
        for r in respostas_por_aluno.values():
            _, v = achar(r, padrao)
            if v and v[0][0]: cont[v[0][0]] += 1
        return cont
    g0, g1 = categorica(t0, GUARDA_MES), categorica(t1, GUARDA_MES)
    gp0 = categorica({p: t0[p] for p in pares}, GUARDA_MES); gp1 = categorica({p: t1[p] for p in pares}, GUARDA_MES)
    cats_g = sorted(set(g0) | set(g1), key=ordem_guarda)
    guarda_mes = {"categorias": cats_g, "t0": [g0[c] for c in cats_g], "t1": [g1[c] for c in cats_g],
                  "pareado_t0": [gp0[c] for c in cats_g], "pareado_t1": [gp1[c] for c in cats_g],
                  "t0_guarda_algo_pct": round(100 * sum(n for c, n in g0.items() if ordem_guarda(c) > 0) / sum(g0.values()), 1) if g0 else None,
                  "t1_guarda_algo_pct": round(100 * sum(n for c, n in g1.items() if ordem_guarda(c) > 0) / sum(g1.values()), 1) if g1 else None}

    def distribuicao(respostas_por_aluno, perguntas_ignorar):
        por = defaultdict(Counter); ordem = []
        abertas = 0
        for r in respostas_por_aluno.values():
            for perg, v in r.items():
                if any(re.search(x, norm(perg)) for x in perguntas_ignorar): continue
                alts = [x for x, _ in v if x]
                if not alts:
                    abertas += 1; continue
                if perg not in ordem: ordem.append(perg)
                for x in alts: por[perg][re.sub(r"^[1-5]\s*[–-]\s*", "", x)] += 1
        return [{"pergunta": perg, "n": sum(por[perg].values()),
                 "respostas": [{"alternativa": k, "n": n} for k, n in por[perg].most_common()]} for perg in ordem], abertas

    ignorar_t1 = [c[2] for c in COMPARAVEIS] + [GUARDA_MES]
    perfil_t0 = [d for d in distribuicao(t0, [])[0] if any(re.search(p, norm(d["pergunta"])) for p in PERFIL)]
    percepcao_t1, abertas_t1 = distribuicao(t1, ignorar_t1)
    # "necessidade x desejo" mudou de escala (T0 1–5, T1 Sim/Não): fica como percepção, não como comparação.

    m = re.search(r"(\d{4}-\d{2}-\d{2})T(\d{2})-(\d{2})", os.path.basename(a.planilha))
    payload = {
        "trilha_id": trilha, "trilha_nome": CURSOS.get(trilha, {}).get("nome", trilha),
        "arquivo_origem": os.path.basename(a.planilha),
        "exportado_em": f"{m.group(1)}T{m.group(2)}:{m.group(3)}:00" if m else None,
        "gerado_em": dt.datetime.now(dt.timezone.utc).isoformat(),
        "respondentes": {"t0": len(t0), "t1": len(t1), "pareados": len(pares)},
        "excluidos": dict(fora),
        "comparacao": comparacao, "guarda_mes": guarda_mes,
        "perfil_t0": perfil_t0, "percepcao_t1": percepcao_t1, "respostas_abertas_t1": abertas_t1,
    }
    with open(a.json, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
    print(f"T0 {len(t0)} · T1 {len(t1)} · pareados {len(pares)} · fora: {dict(fora)} -> {a.json}")
    for cmp_ in comparacao:
        print(f"  {cmp_['rotulo']:40} T0 {cmp_['t0']['media']} ({cmp_['t0']['favoravel_pct']}%) "
              f"T1 {cmp_['t1']['media']} ({cmp_['t1']['favoravel_pct']}%) · pareado {cmp_['pareado']}")

    if a.gravar:
        db = SessionLocal()
        try:
            db.execute(text("INSERT INTO raw_ludos_snapshot (endpoint, params, payload, fetched_at) "
                            "VALUES (:e, CAST(:p AS JSONB), CAST(:d AS JSONB), now())"),
                       {"e": ENDPOINT_BANCO.format(trilha=trilha),
                        "p": json.dumps({"arquivo": payload["arquivo_origem"]}),
                        "d": json.dumps(payload, ensure_ascii=False)})
            db.commit()
            print("gravado no banco:", ENDPOINT_BANCO.format(trilha=trilha))
        finally:
            db.close()


if __name__ == "__main__":
    main()
