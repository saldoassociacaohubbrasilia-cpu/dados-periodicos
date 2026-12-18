"""Planilha geral do CVP: abas de progressão/performance (performance_cvp.py) + enquetes.
Não acessa o banco. A base de estudantes é a da aba 'Todos os Estudantes' — resposta de
quem não está nela (ex.: estudante da SEEDF, conta de teste) fica fora.
A saída tem nomes e respostas abertas: circula só na equipe, nunca vai para o git.

Uso: python scripts/premiacao/cvp_relatorio_planilha.py PERFORMANCE_CVP.xlsx EXPORT_ENQUETES.xlsx ENQUETES.json SAIDA.xlsx"""
import json
import os
import re
import sys

from openpyxl import load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

sys.path.insert(0, os.getcwd())
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from enquetes_t0_t1 import COMPARAVEIS, likert, limpa, norm  # noqa: E402

PERF, EXPORT, ENQ, OUT = sys.argv[1:5]
d = json.load(open(ENQ, encoding="utf-8"))
wb = load_workbook(PERF)
CURSO = str(d["trilha_id"])

F = lambda **k: Font(name="Arial", **k)
HDR = PatternFill("solid", fgColor="002364")
FONTE = f"Fonte: planilha de enquetes exportada da Ludos ({d['arquivo_origem']}). "


def aba(nome, titulo, sub, cols, larg):
    ws = wb.create_sheet(nome)
    ws["A1"] = titulo; ws["A1"].font = F(size=14, bold=True, color="002364")
    ws["A2"] = sub; ws["A2"].font = F(size=9, italic=True, color="64748B")
    for i, (c, w) in enumerate(zip(cols, larg), 1):
        x = ws.cell(row=4, column=i, value=c); x.font = F(size=10, bold=True, color="FFFFFF"); x.fill = HDR
        x.alignment = Alignment(wrap_text=True, vertical="center", horizontal="center")
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.row_dimensions[4].height = 34
    ws.freeze_panes = "B5"
    return ws


def por(ws, r, vals, fmts=None, quebra=()):
    for c, v in enumerate(vals, 1):
        x = ws.cell(row=r, column=c, value=v); x.font = F(size=10)
        if isinstance(v, str) and v.startswith("=") and not (fmts and c in fmts):
            x.data_type = "s"  # texto digitado pelo estudante nunca vira fórmula
        if fmts and c in fmts: x.number_format = fmts[c]
        x.alignment = Alignment(wrap_text=c in quebra, vertical="top")


# ---------------- base e respostas
ws0 = wb["Todos os Estudantes"]
linhas = list(ws0.iter_rows(min_row=4, values_only=True))
il, ie = linhas[0].index("Login"), linhas[0].index("Estudante")
nome_de = {str(r[il]).strip().lower(): r[ie] for r in linhas[1:] if r and r[il]}
rows = load_workbook(EXPORT, read_only=True).worksheets[0].iter_rows(values_only=True)
h = next(rows)
R = [dict(zip(h, r)) for r in rows if str(r[h.index("id_curso")]) == CURSO]
R = [r for r in R if str(r["login"]).strip().lower() in nome_de]

# ---------------- T0 x T1
rp = d["respondentes"]
ws = aba("Enquetes T0 x T1", "Enquetes: antes e depois (T0 × T1)",
         FONTE + f"T0 = Formulário Inicial ({rp['t0']} respostas) · T1 = Formulário Final ({rp['t1']}) · os dois: {rp['pareados']}. "
         "Favorável = 4 ou 5 na escala de 1 a 5.",
         ["Indicador", "Escala", "Todos T0: nº", "Todos T0: média", "Todos T0: % favorável", "Mesmos estudantes: nº",
          "T0: média", "T1: média", "Variação da média", "T0: % favorável", "T1: % favorável", "Variação (% favorável)",
          "Melhoraram", "Iguais", "Pioraram"],
         [40, 15, 11, 11, 13, 13, 10, 10, 12, 13, 13, 14, 12, 9, 10])
pct = lambda v: None if v is None else v / 100
for r, x in enumerate(d["comparacao"], 5):
    p = x["pareado"]
    por(ws, r, [x["rotulo"], {"frequencia": "Frequência", "concordancia": "Concordância"}[x["escala"]],
                x["t0"]["n"], x["t0"]["media"], pct(x["t0"]["favoravel_pct"]), p["n"], p["t0_media"], p["t1_media"],
                f"=H{r}-G{r}", pct(p["t0_favoravel_pct"]), pct(p["t1_favoravel_pct"]), f"=K{r}-J{r}",
                p["melhorou"], p["manteve"], p["piorou"]],
        {4: "0.00", 5: "0%", 7: "0.00", 8: "0.00", 9: "+0.00;-0.00;0.00", 10: "0%", 11: "0%", 12: "+0%;-0%;0%"})
r = 5 + len(d["comparacao"]) + 1
ws.cell(row=r, column=1, value=f"Base pequena: {rp['pareados']} estudante(s) responderam os dois formulários. "
        "As variações mostram tendência, não resultado estatístico.").font = F(size=10, bold=True, color="B5650F")
r += 2
for c, v in enumerate(["Quanto guarda por mês", "", "Todos T0", "Mesmos: T0", "Mesmos: T1"], 1):
    x = ws.cell(row=r, column=c, value=v); x.font = F(size=10, bold=True, color="FFFFFF"); x.fill = HDR
g = d["guarda_mes"]
for k, cat in enumerate(g["categorias"], 1):
    por(ws, r + k, [cat, None, g["t0"][k - 1], g["pareado_t0"][k - 1], g["pareado_t1"][k - 1]])

# ---------------- por estudante
fase_de = lambda t: "t0" if "formulario inicial" in norm(t) else ("t1" if "formulario final" in norm(t) else None)
val = {}
for x in R:
    f = fase_de(x["titulo"])
    if not f: continue
    nm = nome_de[str(x["login"]).strip().lower()]
    val.setdefault(nm, {"t0": {}, "t1": {}})
    for chave, _, padrao, _ in COMPARAVEIS:
        if re.search(padrao, norm(limpa(x["pergunta"]))): val[nm][f][chave] = likert(x["alternativa"])
cols = ["Estudante", "Respondeu o T1"] + [f"{rot} ({f})" for _, rot, _, _ in COMPARAVEIS for f in ("T0", "T1")]
ws = aba("T0 x T1 por Estudante", "Notas de 1 a 5 de cada estudante no T0 e no T1",
         FONTE + "Célula vazia = não respondeu. Contém nomes: uso interno.", cols, [36, 12] + [15] * (len(cols) - 2))
ws.row_dimensions[4].height = 58
for r, nm in enumerate(sorted(val, key=lambda n: (not val[n]["t1"], str(n).casefold())), 5):
    por(ws, r, [nm, "Sim" if val[nm]["t1"] else "Não"] + [val[nm][f].get(ch) for ch, *_ in COMPARAVEIS for f in ("t0", "t1")])

# ---------------- percepção e perfil
for nome, tit, chave, n in (("Percepção (T1)", "Percepção depois do programa", "percepcao_t1", rp["t1"]),
                            ("Perfil (T0)", "Perfil de quem respondeu o T0", "perfil_t0", rp["t0"])):
    ws = aba(nome, tit, FONTE + f"{n} respondentes.", ["Pergunta", "Resposta", "Estudantes", "%"], [62, 44, 12, 10])
    r = 5
    for it in d[chave]:
        for a in it["respostas"]:
            por(ws, r, [it["pergunta"], a["alternativa"], a["n"], a["n"] / it["n"]], {4: "0%"}, quebra=(1, 2)); r += 1
    ws.auto_filter.ref = f"A4:D{r - 1}"

# ---------------- todas as respostas
ws = aba("Respostas das Enquetes", "Todas as respostas das enquetes da trilha",
         FONTE + "Contém nomes e respostas abertas: uso interno.",
         ["Estudante", "Módulo", "Enquete", "Pergunta", "Alternativa", "Resposta aberta", "Respondido em"],
         [34, 36, 30, 56, 36, 56, 17])
R.sort(key=lambda x: (x["id_enquete"], str(nome_de[str(x["login"]).strip().lower()]).casefold()))
for r, x in enumerate(R, 5):
    por(ws, r, [nome_de[str(x["login"]).strip().lower()], limpa(x["modulo"]), limpa(x["titulo"]), str(x["pergunta"] or "").strip(),
                str(x["alternativa"] or "").strip() or None, str(x["resposta"] or "").strip() or None, x["termino"]],
        {7: "dd/mm/yyyy hh:mm"}, quebra=(4, 6))
ws.auto_filter.ref = f"A4:G{4 + len(R)}"

wb.save(OUT)
print(f"OK: {len(nome_de)} estudantes, {len(val)} com T0/T1, {len(R)} respostas -> {OUT}")
print(wb.sheetnames)
