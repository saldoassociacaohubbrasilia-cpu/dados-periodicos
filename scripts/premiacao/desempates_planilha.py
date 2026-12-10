import sys, json
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter
D = json.load(open(sys.argv[1], encoding="utf-8")); OUT = sys.argv[2]
NAVY = "002364"; F = lambda **k: Font(name="Arial", **k)
HDR = PatternFill("solid", fgColor=NAVY); G1 = PatternFill("solid", fgColor="F0F2F8"); WIN = PatternFill("solid", fgColor="E7F7F1"); CUT = PatternFill("solid", fgColor="FBF0E2")
wb = Workbook(); ws = wb.active; ws.title = "Desempates"
ws.merge_cells("A1:L1"); ws["A1"] = "Desempates do ranking de premiação — Trilha Saldo+ (SEEDF)"
ws["A1"].font = F(size=14, bold=True, color="FFFFFF"); ws["A1"].fill = HDR; ws.row_dimensions[1].height = 26
ws["A2"] = "Empate = mesma nota final com 2 casas decimais. O 1º critério (progressão/velocidade) foi EXCLUÍDO. Valem, nesta ordem: 2º mais módulos com nota máxima na 1ª tentativa → 3º mais moedas."
ws["A2"].font = F(size=9, italic=True, color="475569")
cols = ["Grupo de empate", "Posição final", "Estudante", "Escola", "Turma", "Nota final (2 casas)", "Nota final completa", "Progressão",
        "2º critério: módulos com nota máxima na 1ª tentativa", "Quais módulos (nº)", "3º critério: moedas", "Fica à frente do próximo por"]
for i, c in enumerate(cols, 1):
    x = ws.cell(row=4, column=i, value=c); x.font = F(bold=True, color="FFFFFF", size=10); x.fill = HDR
    x.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
ws.row_dimensions[4].height = 48
thin = Side(style="thin", color="CBD5E1")
r = 5; prev = None
for o in D:
    if prev is not None and o["grupo"] != prev: r += 1
    prev = o["grupo"]
    vals = [o["grupo"], o["pos"], o["nome"], o["escola"], o["turma"], round(o["nota"], 2) / 100, o["nota"] / 100, o["prog"] / 100,
            o["max1"], ", ".join(map(str, o["mods"])), int(o["moedas"]), o["vence_proximo_por"] or "—"]
    for c, v in enumerate(vals, 1):
        x = ws.cell(row=r, column=c, value=v); x.font = F(size=10, bold=c in (2, 9, 11) )
        x.border = Border(top=thin, bottom=thin)
        if c in (6, 8): x.number_format = "0.00%"
        if c == 7: x.number_format = "0.0000%"
        if c in (1, 2, 6, 7, 8, 9, 11, 12): x.alignment = Alignment(horizontal="center")
        x.fill = CUT if o["pos"] in (100, 101) else (G1 if o["grupo"] % 2 else PatternFill())
    # destaca o critério que decidiu
    if o["vence_proximo_por"].startswith("2º"): ws.cell(row=r, column=9).fill = WIN
    if o["vence_proximo_por"].startswith("3º"): ws.cell(row=r, column=11).fill = WIN
    r += 1
for c, w in enumerate([10, 9, 34, 15, 24, 11, 12, 11, 16, 34, 11, 18], 1): ws.column_dimensions[get_column_letter(c)].width = w
ws.freeze_panes = "D5"
r += 1
leg = ["Verde = critério que colocou o estudante à frente do seguinte no mesmo grupo. Laranja = linha de corte (100º premiado e 101º, primeiro fora).",
       f"Resumo: {max(o['grupo'] for o in D)} grupos de empate, {len(D)} estudantes, {sum(1 for o in D if o['vence_proximo_por'])} desempates: "
       f"{sum(1 for o in D if o['vence_proximo_por'].startswith('2º'))} pelo 2º critério e {sum(1 for o in D if o['vence_proximo_por'].startswith('3º'))} pelo 3º. Nenhum ficou sem desempate."]
for i, t in enumerate(leg): ws.cell(row=r + i, column=1, value=t).font = F(size=9, color="475569", bold=i == 1)

m = wb.create_sheet("Como foi calculado")
txt = [
 ("Nota final", "Média das 20 notas de módulo. Nota do módulo = média das melhores notas (0–100) das atividades do módulo."),
 ("Quando há empate", "Quando duas ou mais notas finais são iguais com 2 casas decimais (ex.: 98,98% e 98,98%)."),
 ("Critério excluído — progressão / velocidade", "Excluído. O % de progressão é 100% para todos os elegíveis e não separa ninguém. A velocidade (dias para concluir) foi testada e descartada: mede o calendário da turma, não o esforço do estudante (turmas que começaram em novembro concluíram em poucos dias)."),
 ("2º critério — nota máxima na 1ª tentativa", "Conto os módulos em que TODAS as atividades tiveram nota 100 na 1ª tentativa concluída (a primeira vez que o estudante terminou a atividade). Vence quem tem mais módulos assim."),
 ("3º critério — moedas", "Total de moedas acumuladas na Ludos no dia da extração. Vence quem tem mais."),
 ("Ponto de atenção A", "Empate com 2 casas: em 4 grupos (2, 3, 4 e 8) o estudante que tinha a nota completa um pouco maior ficou atrás pelo desempate. Se o empate valer só para notas exatamente iguais, só o grupo 1 (quatro notas 100%) é empate de verdade e a ordem dos outros segue a nota completa. Em nenhum caso muda quem está no Top 100."),
 ("Ponto de atenção B", "1ª tentativa: usei a 1ª tentativa CONCLUÍDA. Se contar também a tentativa abandonada como 1ª (nota 0), a ordem muda nos grupos 1, 6, 7, 8 e 11 (ex.: no grupo 1, o 3º colocado passa a 1º). Também não muda quem está no Top 100."),
 ("Fonte", "API Ludos Pro, sincronização de 30/11/2026 (/report/play/course/41 para notas e tentativas, /report/players para moedas)."),
]
m.column_dimensions["A"].width = 34; m.column_dimensions["B"].width = 120
for i, (k, v) in enumerate(txt, 1):
    m.cell(row=i, column=1, value=k).font = F(bold=True, size=10); c = m.cell(row=i, column=2, value=v); c.font = F(size=10)
    c.alignment = Alignment(wrap_text=True, vertical="top"); m.cell(row=i, column=1).alignment = Alignment(vertical="top", wrap_text=True)
    m.row_dimensions[i].height = 15 * (len(v) // 110 + 1)
wb.save(OUT); print("ok")
