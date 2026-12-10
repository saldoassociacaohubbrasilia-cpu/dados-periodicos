import sys, json, datetime as dt
from zoneinfo import ZoneInfo
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter
from openpyxl.comments import Comment

D = json.load(open(sys.argv[1], encoding="utf-8")); OUT = sys.argv[2]
E = D["escolas"]
sync = dt.datetime.fromisoformat(D["sync"]).astimezone(ZoneInfo("America/Sao_Paulo"))
NAVY = "002364"
F = lambda **k: Font(name="Arial", **k)
HDR = PatternFill("solid", fgColor=NAVY); INP = PatternFill("solid", fgColor="FFFF00")
GOLD = PatternFill("solid", fgColor="FEF3C7"); SUB = PatternFill("solid", fgColor="E2E8F0")
fonte = f"Fonte: API Ludos Pro (sync de {sync:%d/%m/%Y %H:%M}, Brasília) · Trilha Saldo+ · {D['n_alunos']} estudantes da SEEDF em 6 escolas"

def titulo(ws, t, n):
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=n)
    ws["A1"] = t; ws["A1"].font = F(size=14, bold=True, color="FFFFFF"); ws["A1"].fill = HDR
    ws.row_dimensions[1].height = 26; ws["A1"].alignment = Alignment(vertical="center")
    ws["A2"] = fonte; ws["A2"].font = F(size=9, italic=True, color="64748B")
def hdr(ws, r, cols, h=40):
    for i, c in enumerate(cols, 1):
        x = ws.cell(row=r, column=i, value=c); x.font = F(bold=True, color="FFFFFF", size=10); x.fill = HDR
        x.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[r].height = h

wb = Workbook()
ws_r = wb.active; ws_r.title = "Ranking das Escolas"
ws_i = wb.create_sheet("Indicadores")
ws_s = wb.create_sheet("Sensibilidade")
ws_m = wb.create_sheet("Metodologia")

# ---------------- Indicadores (dados + percentuais em fórmula) ----------------
titulo(ws_i, "Indicadores por escola", 22)
cols = ["Escola", "Turmas", "Matriculados", "Contas ativas", "Iniciaram a trilha", "Concluíram os 20 módulos",
        "Com 100% de progressão", "Acessaram nos últimos 30 dias", "No Top 100 da premiação", "Progresso médio (todos)",
        # A
        "A1 · % estudantes ativos", "A2 · % concluíram os 20 módulos", "A3 · % com 100% de progressão",
        "A4 · Participação geral (progresso médio)",
        # B
        "B1 · Desempenho médio (melhor tentativa, quem iniciou)", "B2 · Média da melhor tentativa nos 20 módulos (concluintes)",
        "B3 · % no Top 100 (sobre matriculados)", "B4 · Consistência (100% − desvio-padrão)",
        "Desvio-padrão do desempenho", "Estudantes com desempenho medido",
        "Média do desempenho por módulo (todos que concluíram cada módulo)", "Módulos com dados"]
hdr(ws_i, 4, cols, 70)
order = sorted(E, key=lambda o: o["escola"])
r0 = 5
for r, o in enumerate(order, r0):
    vals = [o["escola"], o["turmas"], o["matriculados"], o["contas_ativas"], o["iniciaram"], o["concluiram"],
            o["prog100"], o["acesso30"], o["top100"], o["prog_medio"]]
    for c, v in enumerate(vals, 1):
        x = ws_i.cell(row=r, column=c, value=v); x.font = F(size=10, color="0000FF" if c > 1 else "000000", bold=c == 1)
    ws_i.cell(row=r, column=10).number_format = "0.0%"
    f = [f"=D{r}/C{r}", f"=F{r}/C{r}", f"=G{r}/C{r}", f"=J{r}",
         o["desemp_medio"], o["nota_media_concl"] if o["nota_media_concl"] is not None else 0, f"=I{r}/C{r}", f"=1-S{r}",
         o["desvio"], o["n_desemp"], o["media_mod"], o["n_mod_com_dado"]]
    for c, v in enumerate(f, 11):
        x = ws_i.cell(row=r, column=c, value=v)
        x.font = F(size=10, color="000000" if isinstance(v, str) else "0000FF")
        x.number_format = "0" if c in (20, 22) else "0.0%"
    if o["nota_media_concl"] is None:
        ws_i.cell(row=r, column=16).comment = Comment("Nenhum estudante concluiu os 20 módulos: não há média dos 20 módulos. Entra como 0% (não estimado).", "Análise")
    if o["n_mod_com_dado"] < 20:
        ws_i.cell(row=r, column=21).comment = Comment(f"Só {o['n_mod_com_dado']} módulos têm estudantes que os concluíram — média NÃO comparável com as outras escolas.", "Análise")
rN = r0 + len(order) - 1
for c, w in enumerate([16, 8, 12, 10, 11, 12, 12, 13, 11, 12, 12, 12, 12, 13, 15, 16, 13, 13, 12, 12, 16, 10], 1):
    ws_i.column_dimensions[get_column_letter(c)].width = w
for c in range(11, 15): ws_i.cell(row=4, column=c).fill = PatternFill("solid", fgColor="1D4ED8")
for c in range(15, 19): ws_i.cell(row=4, column=c).fill = PatternFill("solid", fgColor="047857")
ws_i.freeze_panes = "B5"
ws_i.cell(row=rN + 2, column=1, value="Azul = dado extraído da API (fixo) · Preto = fórmula. A1–A4 (azul escuro) = Engajamento; B1–B4 (verde) = Performance. Só A1–A4 e B1–B4 entram no índice.").font = F(size=9, color="475569")

# ---------------- Ranking das Escolas ----------------
titulo(ws_r, "As 3 escolas de destaque — Trilha Saldo+", 7)
ws_r["A4"] = "Pesos (edite as células amarelas)"; ws_r["A4"].font = F(bold=True, color=NAVY)
ws_r["A5"] = "Peso do Engajamento"; ws_r["B5"] = 0.5
ws_r["A6"] = "Peso da Performance"; ws_r["B6"] = "=1-B5"
for c in ("B5", "B6"): ws_r[c].number_format = "0%"; ws_r[c].font = F(bold=True)
ws_r["B5"].fill = INP; ws_r["B5"].font = F(bold=True, color="0000FF")
ws_r["C5"] = "Padrão 50% / 50%. Os indicadores dentro de cada dimensão têm peso igual."; ws_r["C5"].font = F(size=9, color="64748B")

hr = 8
hdr(ws_r, hr, ["Posição", "Escola", "Índice de Engajamento (média A1–A4)", "Índice de Performance (média B1–B4)",
               "Índice Geral", "Matriculados", "Destaque"], 46)
destaque = {
    "CED Incra 08": "100% dos 17 estudantes concluíram a trilha; 41% estão no Top 100 da premiação.",
    "CEMAB": "Maior proporção de concluintes entre as escolas grandes (37%) e 29% dos estudantes no Top 100.",
    "CED 01 Itapoã": "Maior número absoluto de concluintes (59) e de premiados (44); 78% de contas ativas.",
    "CEDLAN": "Melhor performance entre concluintes (98,2%), mas só 14% concluíram.",
    "CED 17 CEI": "Performance boa, porém baixa adesão: 33% iniciaram e 13% concluíram.",
    "CEMI 310": "Alto desempenho nas atividades feitas, mas a turma só chegou ao módulo 4 — nenhum concluinte.",
}
# ordem = resultado com pesos padrão (calculado no script); as fórmulas recalculam se o peso mudar
def score(o, w=0.5):
    n = o["matriculados"]
    A = (o["contas_ativas"] / n + o["concluiram"] / n + o["prog100"] / n + o["prog_medio"]) / 4
    B = (o["desemp_medio"] + (o["nota_media_concl"] or 0) + o["top100"] / n + (1 - o["desvio"])) / 4
    return w * A + (1 - w) * B
rank = sorted(E, key=lambda o: -score(o))
lin_ind = {o["escola"]: r for r, o in enumerate(order, r0)}
for r, o in enumerate(rank, hr + 1):
    li = lin_ind[o["escola"]]
    ws_r.cell(row=r, column=1, value=f"=RANK(E{r},$E${hr+1}:$E${hr+len(rank)})")
    ws_r.cell(row=r, column=2, value=o["escola"])
    ws_r.cell(row=r, column=3, value=f"=AVERAGE(Indicadores!K{li}:N{li})")
    ws_r.cell(row=r, column=4, value=f"=AVERAGE(Indicadores!O{li}:R{li})")
    ws_r.cell(row=r, column=5, value=f"=$B$5*C{r}+$B$6*D{r}")
    ws_r.cell(row=r, column=6, value=f"=Indicadores!C{li}")
    ws_r.cell(row=r, column=7, value=destaque.get(o["escola"], ""))
    for c in range(1, 8):
        x = ws_r.cell(row=r, column=c); x.font = F(size=10, bold=c in (1, 2, 5))
        if c in (3, 4, 5): x.number_format = "0.0%"
        if c == 7: x.alignment = Alignment(wrap_text=True, vertical="center")
        if r - hr <= 3: x.fill = GOLD
    ws_r.row_dimensions[r].height = 30
rr = hr + len(rank) + 2
ws_r.cell(row=rr, column=1, value="Escolas convidadas (Top 3):").font = F(bold=True, color=NAVY)
for i in range(3):
    ws_r.cell(row=rr + 1 + i, column=1, value=f"{i+1}º").font = F(bold=True)
    ws_r.cell(row=rr + 1 + i, column=2, value=f'=INDEX($B${hr+1}:$B${hr+len(rank)},MATCH({i+1},$A${hr+1}:$A${hr+len(rank)},0))').font = F(bold=True)
obs = rr + 5
notas = [
    "Observações para a decisão:",
    "• O resultado do Top 3 se mantém para qualquer peso de Engajamento entre 30% e 70% (aba Sensibilidade).",
    "• CED Incra 08 tem base pequena (1 turma, 17 estudantes): 100% de conclusão é real e estável desde outubro, mas percentuais em base pequena oscilam mais.",
    "• A performance varia pouco entre escolas (≈95%–99%); quem diferencia as escolas é sobretudo o engajamento e a conclusão.",
    "• CEDLAN é a 4ª colocada e tem a melhor performance entre concluintes — candidata natural a menção honrosa em desempenho.",
]
for i, t in enumerate(notas):
    ws_r.cell(row=obs + i, column=1, value=t).font = F(size=9, bold=i == 0, color="475569")
for c, w in zip("ABCDEFG", [24, 18, 16, 16, 12, 12, 70]): ws_r.column_dimensions[c].width = w

# ---------------- Sensibilidade (valores calculados no script) ----------------
titulo(ws_s, "Sensibilidade — o Top 3 muda se mudarmos os pesos ou a escala?", 9)
def mm_scores(w):
    keysA = [lambda o: o["contas_ativas"]/o["matriculados"], lambda o: o["concluiram"]/o["matriculados"],
             lambda o: o["prog100"]/o["matriculados"], lambda o: o["prog_medio"]]
    keysB = [lambda o: o["desemp_medio"], lambda o: o["nota_media_concl"] or 0,
             lambda o: o["top100"]/o["matriculados"], lambda o: 1-o["desvio"]]
    def norm(k):
        v = [k(o) for o in E]; lo, hi = min(v), max(v)
        return {o["escola"]: (k(o)-lo)/(hi-lo) if hi > lo else .5 for o in E}
    nA = [norm(k) for k in keysA]; nB = [norm(k) for k in keysB]
    return {o["escola"]: w*sum(n[o["escola"]] for n in nA)/4 + (1-w)*sum(n[o["escola"]] for n in nB)/4 for o in E}
hdr(ws_s, 4, ["Cenário", "Peso Engajamento", "Escala", "1º", "2º", "3º", "4º", "Top 3 igual ao padrão?"], 30)
padrao = [o["escola"] for o in rank[:3]]
r = 5
for w in (0.3, 0.4, 0.5, 0.6, 0.7):
    for esc_nome, fn in (("Direta (percentuais)", lambda w: {o["escola"]: score(o, w) for o in E}), ("Min-max entre escolas", mm_scores)):
        s = fn(w); o4 = sorted(s, key=lambda k: -s[k])
        vals = [f"{'Padrão' if w == .5 and esc_nome.startswith('Direta') else ''}", w, esc_nome] + o4[:4] + ["SIM" if set(o4[:3]) == set(padrao) else "NÃO"]
        for c, v in enumerate(vals, 1):
            x = ws_s.cell(row=r, column=c, value=v); x.font = F(size=10, bold=(c == 8 and v == "NÃO"), color="DC2626" if v == "NÃO" else "000000")
            if c == 2: x.number_format = "0%"
        r += 1
ws_s.cell(row=r + 1, column=1, value="Valores fixos, calculados na geração do arquivo (não recalculam ao mudar os pesos da aba Ranking).").font = F(size=9, color="64748B")
ws_s.cell(row=r + 2, column=1, value="Min-max reescala cada indicador para 0–100% entre a pior e a melhor escola: uma diferença de 3 pontos de desempenho passa a valer tanto quanto 60 pontos de conclusão. Com 6 escolas, isso exagera diferenças pequenas — por isso a escala direta é a recomendada.").font = F(size=9, color="64748B")
for c, w in zip("ABCDEFGH", [10, 12, 22, 16, 16, 16, 16, 14]): ws_s.column_dimensions[c].width = w

# ---------------- Metodologia ----------------
titulo(ws_m, "Metodologia", 2)
met = [
    ("Base", f"{D['n_alunos']} estudantes da SEEDF matriculados nas turmas vinculadas à Trilha Saldo+ (mesma base do dashboard e do ranking de premiação). Fora: contas bloqueadas, professores/equipe e contas de teste."),
    ("A1 · % estudantes ativos", "Contas ativas (já acessaram a Ludos ao menos uma vez) ÷ matriculados."),
    ("A2 · % concluíram os 20 módulos", "Estudantes com todas as 87 atividades dos 20 módulos concluídas nos registros de tentativas ÷ matriculados."),
    ("A3 · % com 100% de progressão", "Progressão = 100% em /report/performance ÷ matriculados. Na base atual, A2 e A3 coincidem para todos (0 inconsistências) — ambos mantidos por constarem no critério."),
    ("A4 · Participação geral", "Progresso médio na trilha de TODOS os matriculados (quem não iniciou conta 0%). Proporcional, não usa volume absoluto de acessos."),
    ("B1 · Desempenho médio", "Para cada estudante que iniciou: média das melhores notas ('performance', 0–100) nas atividades que concluiu. Depois, média da escola."),
    ("B2 · Média da melhor tentativa nos 20 módulos", "Nota final do ranking de premiação (média das 20 notas de módulo, cada uma = média das melhores notas das atividades), na média dos concluintes da escola. Escola sem concluintes = 0% (sem estimativa)."),
    ("B3 · % com melhores resultados", "Estudantes da escola no Top 100 do ranking de premiação ÷ matriculados."),
    ("B4 · Consistência", "100% − desvio-padrão do desempenho (B1) entre os estudantes da escola. Quanto menor a dispersão, maior a consistência."),
    ("Índices", "Engajamento = média de A1–A4. Performance = média de B1–B4. Índice Geral = Peso × Engajamento + (1 − Peso) × Performance; padrão 50/50 (editável na aba Ranking)."),
    ("Não usados", "Pontos, moedas, conquistas e o ranking nativo de pontos da Ludos. Volume absoluto de acessos (só aparece como dado informativo, 'Acessaram nos últimos 30 dias')."),
    ("Cuidado com comparações", "A coluna 'Média do desempenho por módulo' (aba Indicadores) não entra no índice: escolas que pararam nos módulos iniciais (ex.: CEMI 310, só até o módulo 4) teriam médias de módulos mais fáceis, não comparáveis."),
]
for i, (k, v) in enumerate(met, 4):
    ws_m.cell(row=i, column=1, value=k).font = F(size=10, bold=True)
    c = ws_m.cell(row=i, column=2, value=v); c.font = F(size=10); c.alignment = Alignment(wrap_text=True, vertical="top")
    ws_m.cell(row=i, column=1).alignment = Alignment(vertical="top", wrap_text=True)
    ws_m.row_dimensions[i].height = 15 * (len(v) // 100 + 1)
ws_m.column_dimensions["A"].width = 30; ws_m.column_dimensions["B"].width = 115


# ---------------- Premissa: 3 métodos (Conclusão, Top 100, Engajamento) ----------------
ws_3 = wb.create_sheet("3 Métodos", 1)
titulo(ws_3, "Premissa simplificada — Conclusão, Top 100 e Engajamento", 13)
ws_3["A4"] = "Pesos dos 3 métodos (edite as células amarelas)"; ws_3["A4"].font = F(bold=True, color=NAVY)
pesos = [("Conclusão (% que concluiu os 20 módulos)", 1/3), ("Top 100 (% de estudantes no Top 100)", 1/3), ("Engajamento (% de estudantes ativos)", 1/3)]
for i, (k, v) in enumerate(pesos, 5):
    ws_3.cell(row=i, column=1, value=k).font = F(size=10)
    c = ws_3.cell(row=i, column=2, value=v); c.fill = INP; c.font = F(bold=True, color="0000FF"); c.number_format = "0.0%"
ws_3["C5"] = "Padrão: pesos iguais (1/3 cada). Nota final = média ponderada dos 3 percentuais."; ws_3["C5"].font = F(size=9, color="64748B")
h3 = 9
hdr(ws_3, h3, ["Posição final", "Escola", "Matriculados", "Concluíram", "% Conclusão", "Posição (Conclusão)",
               "No Top 100", "% Top 100", "Posição (Top 100)", "Contas ativas", "% Engajamento", "Posição (Engajamento)",
               "Nota final (média ponderada)"], 46)
def nota3(o):
    n = o["matriculados"]; return (o["concluiram"]/n + o["top100"]/n + o["contas_ativas"]/n) / 3
rank3 = sorted(E, key=lambda o: -nota3(o))
a, b = h3 + 1, h3 + len(rank3)
for r, o in enumerate(rank3, a):
    li = lin_ind[o["escola"]]
    vals = [f"=RANK(M{r},$M${a}:$M${b})", o["escola"], f"=Indicadores!C{li}",
            f"=Indicadores!F{li}", f"=D{r}/C{r}", f"=RANK(E{r},$E${a}:$E${b})",
            f"=Indicadores!I{li}", f"=G{r}/C{r}", f"=RANK(H{r},$H${a}:$H${b})",
            f"=Indicadores!D{li}", f"=J{r}/C{r}", f"=RANK(K{r},$K${a}:$K${b})",
            f"=($B$5*E{r}+$B$6*H{r}+$B$7*K{r})/SUM($B$5:$B$7)"]
    for c, v in enumerate(vals, 1):
        x = ws_3.cell(row=r, column=c, value=v); x.font = F(size=10, bold=c in (1, 2, 13))
        x.alignment = Alignment(horizontal="left" if c == 2 else "center")
        if c in (5, 8, 11, 13): x.number_format = "0.0%"
        if r - a < 3: x.fill = GOLD
rr3 = b + 2
ws_3.cell(row=rr3, column=1, value="Top 3 por esta premissa:").font = F(bold=True, color=NAVY)
for i in range(3):
    ws_3.cell(row=rr3 + 1 + i, column=1, value=f"{i+1}º").font = F(bold=True)
    ws_3.cell(row=rr3 + 1 + i, column=2, value=f'=INDEX($B${a}:$B${b},MATCH({i+1},$A${a}:$A${b},0))').font = F(bold=True)
n3 = [
    "Como ler:",
    "• % Conclusão = Concluíram ÷ Matriculados. Concluir = ter as 87 atividades dos 20 módulos concluídas e 100% de progressão.",
    "• % Top 100 = estudantes da escola entre os 100 premiados ÷ Matriculados (proporcional: escola grande não ganha só por ter mais alunos).",
    "• % Engajamento = contas ativas (já entraram na Ludos) ÷ Matriculados.",
    "• Nota final = (% Conclusão × peso + % Top 100 × peso + % Engajamento × peso) ÷ soma dos pesos.",
]
for i, t in enumerate(n3):
    ws_3.cell(row=rr3 + 5 + i, column=1, value=t).font = F(size=9, bold=i == 0, color="475569")
for c, w in zip("ABCDEFGHIJKLM", [14, 18, 12, 11, 11, 11, 10, 10, 11, 10, 12, 12, 14]): ws_3.column_dimensions[c].width = w
ws_3.column_dimensions["A"].width = 40

# ---------------- Passo a passo (contas com os números reais) ----------------
ws_p = wb.create_sheet("Passo a passo", 2)
titulo(ws_p, "Como cada número foi calculado (contas com os dados reais)", 3)
pc = lambda x: f"{x*100:.1f}%".replace(".", ",")
r = 4
for o in rank:
    n = o["matriculados"]
    A1, A2, A3, A4 = o["contas_ativas"]/n, o["concluiram"]/n, o["prog100"]/n, o["prog_medio"]
    B1, B2, B3, B4 = o["desemp_medio"], (o["nota_media_concl"] or 0), o["top100"]/n, 1 - o["desvio"]
    EA, PB = (A1+A2+A3+A4)/4, (B1+B2+B3+B4)/4
    c = ws_p.cell(row=r, column=1, value=f"{o['escola']} — {n} matriculados em {o['turmas']} turma(s)")
    c.font = F(bold=True, color="FFFFFF"); c.fill = PatternFill("solid", fgColor="1E3A8A")
    ws_p.merge_cells(start_row=r, start_column=1, end_row=r, end_column=3); r += 1
    linhas = [
        ("PREMISSA 3 MÉTODOS", "", ""),
        ("% Conclusão", f"{o['concluiram']} concluíram ÷ {n} matriculados", pc(A2)),
        ("% Top 100", f"{o['top100']} no Top 100 ÷ {n} matriculados", pc(B3)),
        ("% Engajamento", f"{o['contas_ativas']} contas ativas ÷ {n} matriculados", pc(A1)),
        ("Nota final (3 métodos)", f"({pc(A2)} + {pc(B3)} + {pc(A1)}) ÷ 3", pc(nota3(o))),
        ("ÍNDICE COMPLETO (8 indicadores)", "", ""),
        ("A1 · % ativos", f"{o['contas_ativas']} ÷ {n}", pc(A1)),
        ("A2 · % concluíram", f"{o['concluiram']} ÷ {n}", pc(A2)),
        ("A3 · % com 100% de progressão", f"{o['prog100']} ÷ {n}", pc(A3)),
        ("A4 · Progresso médio", f"soma do progresso dos {n} estudantes ÷ {n} (quem não começou = 0%)", pc(A4)),
        ("Engajamento", f"({pc(A1)} + {pc(A2)} + {pc(A3)} + {pc(A4)}) ÷ 4", pc(EA)),
        ("B1 · Desempenho médio", f"média das melhores notas de {o['n_desemp']} estudantes que iniciaram", pc(B1)),
        ("B2 · Nota média dos concluintes", f"média da nota final dos {o['concluiram']} concluintes" if o["concluiram"] else "nenhum concluinte → 0% (não estimado)", pc(B2)),
        ("B3 · % no Top 100", f"{o['top100']} ÷ {n}", pc(B3)),
        ("B4 · Consistência", f"100% − desvio-padrão ({pc(o['desvio'])})", pc(B4)),
        ("Performance", f"({pc(B1)} + {pc(B2)} + {pc(B3)} + {pc(B4)}) ÷ 4", pc(PB)),
        ("Índice Geral", f"50% × {pc(EA)} + 50% × {pc(PB)}", pc(score(o))),
    ]
    for k, conta, res in linhas:
        sec = not conta
        ws_p.cell(row=r, column=1, value=k).font = F(size=10, bold=True, color=NAVY if sec else "000000")
        ws_p.cell(row=r, column=2, value=conta).font = F(size=10)
        x = ws_p.cell(row=r, column=3, value=res); x.font = F(size=10, bold=k.startswith(("Nota final", "Engajamento", "Performance", "Índice"))); x.alignment = Alignment(horizontal="right")
        if sec:
            for cc in range(1, 4): ws_p.cell(row=r, column=cc).fill = SUB
        r += 1
    r += 1
ws_p.column_dimensions["A"].width = 34; ws_p.column_dimensions["B"].width = 70; ws_p.column_dimensions["C"].width = 12

wb.save(OUT)
for o in rank3: print('3met', o['escola'], f'{nota3(o):.1%}')
for o in rank:
    n = o["matriculados"]
    A = (o["contas_ativas"]/n + o["concluiram"]/n + o["prog100"]/n + o["prog_medio"])/4
    B = (o["desemp_medio"] + (o["nota_media_concl"] or 0) + o["top100"]/n + (1-o["desvio"]))/4
    print(f"{o['escola']:14} eng={A:.1%} perf={B:.1%} geral={score(o):.1%}")
