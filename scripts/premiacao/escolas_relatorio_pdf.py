"""Relatório PDF 'Escolas de Destaque' com a identidade visual Saldo+ (paleta e fontes do dashboard)."""
import sys, os, json, datetime as dt
from zoneinfo import ZoneInfo
from reportlab.lib.pagesizes import A4, landscape
from reportlab.pdfgen import canvas
from reportlab.lib.colors import HexColor, white
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

D = json.load(open(sys.argv[1], encoding="utf-8")); OUT = sys.argv[2]; FONTS = sys.argv[3]
for nm, f in [("P", "Regular"), ("PM", "Medium"), ("PS", "SemiBold"), ("PB", "Bold"), ("PX", "ExtraBold")]:
    pdfmetrics.registerFont(TTFont(nm, os.path.join(FONTS, f"Poppins-{f}.ttf")))

E = D["escolas"]
sync = dt.datetime.fromisoformat(D["sync"]).astimezone(ZoneInfo("America/Sao_Paulo"))
W, H = landscape(A4)
# Paleta oficial Saldo+ (frontend/dashboard.html)
NAVY, NAVY2 = HexColor("#002364"), HexColor("#0A2E6E")
TEAL, ORANGE, PINK, PURPLE = HexColor("#00B4AA"), HexColor("#EC8322"), HexColor("#FC027D"), HexColor("#605BE5")
BG, SURF2, INK, MUTED, BORDER = HexColor("#F5F6FA"), HexColor("#F0F2F8"), HexColor("#1B2140"), HexColor("#6B7192"), HexColor("#E4E6F0")
INFO, OFF, SUBT = HexColor("#E8F6F4"), HexColor("#D5DAEA"), HexColor("#C3D0F0")
GOLDBG = HexColor("#FFF4E6")
C_CONC, C_TOP, C_ENG = TEAL, ORANGE, PURPLE
C_PERF = ORANGE
pc = lambda x, d=1: f"{x*100:.{d}f}%".replace(".", ",")

for o in E:
    n = o["matriculados"]
    o["conc"], o["top"], o["eng"] = o["concluiram"]/n, o["top100"]/n, o["contas_ativas"]/n
    o["perf"] = o["desemp_medio"]
    o["nota3"] = (o["eng"] + o["conc"] + o["perf"]) / 3
    o["A"] = (o["eng"] + o["conc"] + o["prog100"]/n + o["prog_medio"]) / 4
    o["B"] = (o["desemp_medio"] + (o["nota_media_concl"] or 0) + o["top"] + (1 - o["desvio"])) / 4
    o["geral"] = (o["A"] + o["B"]) / 2
R = sorted(E, key=lambda o: -o["nota3"])
TOP3 = [o["escola"] for o in R[:3]]
EX = next(o for o in E if o["escola"] == "CEMAB")  # escola-exemplo nas explicações

c = canvas.Canvas(OUT, pagesize=(W, H))
c.setTitle("Escolas de Destaque - Trilha Saldo+"); c.setAuthor("Programa Saldo+")
pagina = [0]

# ---------------------------------------------------------------- elementos de marca
def plus(x, y, s, col):
    t = s * 0.22
    c.setFillColor(col); c.rect(x + (s - t) / 2, y + s * .2, t, s * .6, fill=1, stroke=0); c.rect(x + s * .2, y + (s - t) / 2, s * .6, t, fill=1, stroke=0)

def faixa_topo(y, s=14):
    cores = [TEAL, HexColor("#FD0087"), NAVY, HexColor("#F08203")]
    for i, x in enumerate(range(0, int(W) + s, s)):
        c.setFillColor(cores[i % 4]); c.rect(x, y, s, s, fill=1, stroke=0); plus(x, y, s, white)

def header(titulo, sub):
    pagina[0] += 1
    c.setFillColor(BG); c.rect(0, 0, W, H, fill=1, stroke=0)
    c.setFillColor(NAVY); c.rect(0, H - 86, W, 72, fill=1, stroke=0)
    faixa_topo(H - 14)
    c.setFont("PB", 24); c.setFillColor(white); c.drawString(32, H - 58, "Saldo")
    c.setFillColor(ORANGE); c.drawString(32 + c.stringWidth("Saldo", "PB", 24), H - 58, "+")
    c.setFont("PM", 8.5); c.setFillColor(SUBT); c.drawString(32, H - 74, "Educação financeira na prática")
    c.setStrokeColor(HexColor("#2A4380")); c.setLineWidth(1); c.line(190, H - 30, 190, H - 76)
    c.setFillColor(white); c.setFont("PS", 17); c.drawString(206, H - 50, titulo)
    c.setFillColor(SUBT); c.setFont("P", 9.5); c.drawString(206, H - 68, sub)
    pill = f"Trilha Saldo+ · SEEDF · {sync:%d/%m/%Y}"
    pw = c.stringWidth(pill, "PS", 9) + 26
    c.setFillColor(white); c.roundRect(W - 32 - pw, H - 62, pw, 24, 12, fill=1, stroke=0)
    c.setFillColor(NAVY); c.setFont("PS", 9); c.drawCentredString(W - 32 - pw / 2, H - 53.5, pill)
    # rodapé
    for i, col in enumerate([ORANGE, TEAL, PINK, PURPLE]): plus(32 + i * 13, 13, 11, col)
    c.setFillColor(MUTED); c.setFont("P", 7.5)
    c.drawString(90, 16, f"Fonte: API Ludos Pro, sync de {sync:%d/%m/%Y %H:%M} (Brasília) · Base: {D['n_alunos']} estudantes da SEEDF na trilha, "
                 "sem contas bloqueadas, professores, equipe e contas de teste.")
    c.drawRightString(W - 32, 16, f"Página {pagina[0]} de 3")

def card(x, y, w, h, titulo=None, sub=None):
    c.setFillColor(white); c.setStrokeColor(BORDER); c.setLineWidth(1); c.roundRect(x, y, w, h, 12, fill=1, stroke=1)
    if titulo:
        c.setFillColor(NAVY); c.setFont("PS", 12); c.drawString(x + 16, y + h - 24, titulo)
    if sub:
        c.setFillColor(MUTED); c.setFont("P", 8.5); c.drawString(x + 16, y + h - 38, sub)

def caixa_calculo(x, y, w, texto_partes):
    """Faixa 'Como é calculado' — texto em partes (texto, fonte, cor)."""
    c.setFillColor(INFO); c.roundRect(x, y, w, 24, 8, fill=1, stroke=0)
    c.setFillColor(TEAL); c.circle(x + 13, y + 12, 6.5, fill=1, stroke=0)
    c.setFillColor(white); c.setFont("PB", 8.5); c.drawCentredString(x + 13, y + 9, "=");
    cx = x + 26
    for t, f, col in texto_partes:
        c.setFont(f, 8); c.setFillColor(col); c.drawString(cx, y + 8.5, t); cx += c.stringWidth(t, f, 8)

def legenda(x, y, itens, size=8.5):
    for col, lab in itens:
        c.setFillColor(col); c.roundRect(x, y - 1, 10, 10, 3, fill=1, stroke=0)
        c.setFillColor(INK); c.setFont("PM", size); c.drawString(x + 14, y, lab)
        x += 14 + c.stringWidth(lab, "PM", size) + 16

def medalha(x, y, pos):
    c.setFillColor([HexColor("#F2B705"), HexColor("#A7B0C8"), HexColor("#CD7F32")][pos - 1]); c.circle(x, y, 7.5, fill=1, stroke=0)
    c.setFillColor(white); c.setFont("PB", 8); c.drawCentredString(x, y - 2.8, str(pos))

def nome_quebrado(nome, x, y, w, fonte, size):
    if c.stringWidth(nome, fonte, size) <= w: c.setFont(fonte, size); c.drawCentredString(x, y, nome); return
    p = nome.split(); meio = max(1, len(p) // 2)
    c.setFont(fonte, size); c.drawCentredString(x, y, " ".join(p[:meio])); c.drawCentredString(x, y - size - 1.5, " ".join(p[meio:]))

def barra_h(x, y, w, h, col, arred_dir=True):
    if w <= 0: return
    c.setFillColor(col)
    if arred_dir and w > 6: c.roundRect(x, y, w, h, 3.5, fill=1, stroke=0); c.rect(x, y, min(6, w), h, fill=1, stroke=0)
    else: c.rect(x, y, w, h, fill=1, stroke=0)

def colunas(x, y, w, h, rows, series, fmt0=True):
    """Colunas agrupadas 0–100% (escala única)."""
    px, pw = x + 32, w - 38
    c.setLineWidth(0.6)
    for t in (0, .25, .5, .75, 1):
        gy = y + h * t; c.setStrokeColor(BORDER); c.line(px, gy, px + pw, gy)
        c.setFillColor(MUTED); c.setFont("P", 7); c.drawRightString(px - 5, gy - 2.5, f"{int(t*100)}%")
    gw = pw / len(rows); bw = min(22, (gw - 16) / len(series))
    for i, o in enumerate(rows):
        gx = px + gw * i + (gw - bw * len(series) - 2 * (len(series) - 1)) / 2
        for j, (k, col, _) in enumerate(series):
            v = o[k]; bx = gx + j * (bw + 2); bh = max(h * v, 1.5)
            c.setFillColor(col); c.roundRect(bx, y, bw, bh, 3.5, fill=1, stroke=0); c.rect(bx, y, bw, min(6, bh), fill=1, stroke=0)
            c.setFillColor(INK); c.setFont("PM", 6.8); c.drawCentredString(bx + bw / 2, y + bh + 3, f"{v*100:.0f}" if v >= .995 else f"{v*100:.0f}%")
        c.setFillColor(INK)
        nome_quebrado(o["escola"], px + gw * (i + .5), y - 12, gw - 4, "PS" if o["escola"] in TOP3 else "P", 7.8)

# ================================================================ PÁGINA 1 — Painel
header("Escolas de Destaque", "Comparação justa em %: Engajamento, Conclusão e Performance")
top_y = H - 86 - 14
kh = 64; ky = top_y - kh; kw = (W - 64 - 36) / 4
tot_n = sum(o["matriculados"] for o in E); tot_c = sum(o["concluiram"] for o in E)
kpis = [(f"{tot_n}", "estudantes cadastrados", "em 6 escolas da SEEDF", NAVY),
        (f"{tot_c}", "concluíram os 20 módulos", f"{pc(tot_c/tot_n)} dos cadastrados", TEAL),
        (pc(sum(o["perf"]*o["n_desemp"] for o in E)/sum(o["n_desemp"] for o in E)), "performance média", "dos estudantes que iniciaram", ORANGE)]
for i, (v, l1, l2, col) in enumerate(kpis):
    x = 32 + i * (kw + 12)
    c.setFillColor(white); c.setStrokeColor(BORDER); c.roundRect(x, ky, kw, kh, 12, fill=1, stroke=1)
    c.setFillColor(col); c.roundRect(x, ky + 10, 4, kh - 20, 2, fill=1, stroke=0)
    c.setFillColor(NAVY); c.setFont("PB", 22); c.drawString(x + 16, ky + kh - 31, v)
    c.setFillColor(INK); c.setFont("PS", 8.5); c.drawString(x + 16, ky + 18, l1)
    c.setFillColor(MUTED); c.setFont("P", 7.5); c.drawString(x + 16, ky + 8, l2)
x = 32 + 3 * (kw + 12)
c.setFillColor(NAVY); c.roundRect(x, ky, kw, kh, 12, fill=1, stroke=0)
c.setFillColor(ORANGE); c.setFont("PS", 8.5); c.drawString(x + 16, ky + kh - 16, "TOP 3 ESCOLAS")
for i, e in enumerate(TOP3):
    medalha(x + 23, ky + kh - 30 - i * 13 + 3, i + 1)
    c.setFillColor(white); c.setFont("PM", 8.8); c.drawString(x + 36, ky + kh - 30 - i * 13, e)

cy0 = 34; ch = ky - 12 - cy0
lw = (W - 64 - 14) * 0.47; rx = 32 + lw + 14; rw = W - 32 - rx
# --- Gráfico 1: barras empilhadas = composição da nota final
card(32, cy0, lw, ch, "Nota final por escola", "Cada barra é a soma de 3 pedaços: cada indicador vale 1/3 da nota")
legenda(48, cy0 + ch - 58, [(C_ENG, "Engajamento ÷ 3"), (C_CONC, "Conclusão ÷ 3"), (C_PERF, "Performance ÷ 3")], 8)
px, pw = 48 + 112, lw - 112 - 32 - 40
py, ph = cy0 + 56, ch - 56 - 76
c.setLineWidth(0.6)
for t in (0, .25, .5, .75, 1):
    gx = px + pw * t; c.setStrokeColor(BORDER); c.line(gx, py, gx, py + ph)
    c.setFillColor(MUTED); c.setFont("P", 7); c.drawCentredString(gx, py - 10, f"{int(t*100)}%")
step = ph / len(R); bh = min(26, step - 12)
for i, o in enumerate(R):
    yb = py + ph - step * (i + .5) - bh / 2; top = o["escola"] in TOP3
    if top: medalha(56, yb + bh / 2, i + 1)
    else: c.setFillColor(MUTED); c.setFont("PS", 8); c.drawCentredString(56, yb + bh / 2 - 3, f"{i+1}º")
    c.setFillColor(INK); c.setFont("PS" if top else "P", 8.8); c.drawString(68, yb + bh / 2 - 3, o["escola"])
    xs = px
    segs = [(o["eng"] / 3, C_ENG), (o["conc"] / 3, C_CONC), (o["perf"] / 3, C_PERF)]
    for k, (v, col) in enumerate(segs):
        sw = pw * v
        if sw <= 0: continue
        ultimo = all(s[0] <= 0 for s in segs[k + 1:])
        barra_h(xs, yb, max(sw - (0 if ultimo else 2), 0.8), bh, col, arred_dir=ultimo)  # 2px de respiro entre pedaços
        xs += sw
    c.setFillColor(NAVY if top else INK); c.setFont("PB" if top else "PS", 9.5); c.drawString(px + pw * o["nota3"] + 6, yb + bh / 2 - 3.5, pc(o["nota3"]))
caixa_calculo(44, cy0 + 12, lw - 24, [("Nota final  =  ( ", "P", INK), ("% Engajamento", "PS", PURPLE), (" + ", "P", INK), ("% Conclusão", "PS", HexColor("#008C84")), (" + ", "P", INK),
                                       ("Performance", "PS", HexColor("#B5650F")), (" )  ÷  3", "P", INK)])

# --- Gráfico 2: os 3 métodos lado a lado
card(rx, cy0, rw, ch, "Os 3 indicadores por escola", "Todos em %, na mesma escala de 0 a 100%")
ser = [("eng", C_ENG, "% Engajamento"), ("conc", C_CONC, "% Conclusão"), ("perf", C_PERF, "Performance média")]
legenda(rx + 16, cy0 + ch - 58, [(col, lab) for _, col, lab in ser], 8)
colunas(rx + 14, cy0 + 74, rw - 30, ch - 74 - 76, R, ser)
caixa_calculo(rx + 12, cy0 + 12, rw - 24, [("Engaj. e Conclusão = ", "P", INK), ("estudantes ÷ cadastrados", "PS", INK), ("  ·  Performance = ", "P", INK), ("média das notas", "PS", INK)])
c.showPage()

# ================================================================ PÁGINA 2 — Como cada número é calculado
header("Como cada número é calculado", f"Exemplo com a CEMAB ({EX['matriculados']} cadastrados) · a mesma conta vale para todas")
n = EX["matriculados"]
metodos = [
    (1, "Engajamento", C_ENG, "Estudantes com conta ativa na Ludos", "(já entraram na plataforma).", EX["contas_ativas"], "contas ativas", EX["eng"]),
    (2, "Conclusão", C_CONC, "Estudantes que concluíram as 87 atividades", "dos 20 módulos, com 100% de progressão.", EX["concluiram"], "concluíram", EX["conc"]),
    (3, "Performance", C_PERF, "Média das notas (0 a 100) de quem iniciou,", "na melhor tentativa de cada atividade.", EX["n_desemp"], "iniciaram", EX["perf"]),
]
rh, gap = 84, 7
y = top_y - rh
def eq_box(x, y, w, h, val, lab, col_fill, col_txt, borda=None):
    c.setFillColor(col_fill)
    if borda: c.setStrokeColor(borda); c.setLineWidth(1.4)
    c.roundRect(x, y, w, h, 10, fill=1, stroke=1 if borda else 0)
    c.setFillColor(col_txt); c.setFont("PB", 19); c.drawCentredString(x + w / 2, y + h - 28, val)
    c.setFont("PM", 7.8); c.drawCentredString(x + w / 2, y + 9, lab)
def op(x, y, s):
    c.setFillColor(MUTED); c.setFont("PB", 18); c.drawCentredString(x, y, s)
for num, nome, col, d1, d2, qtd, lab, res in metodos:
    card(32, y, W - 64, rh)
    c.setFillColor(col); c.roundRect(32, y, 6, rh, 3, fill=1, stroke=0)
    c.circle(62, y + rh - 26, 12, fill=1, stroke=0); c.setFillColor(white); c.setFont("PB", 12); c.drawCentredString(62, y + rh - 30.5, str(num))
    c.setFillColor(NAVY); c.setFont("PB", 13); c.drawString(82, y + rh - 31, nome)
    c.setFillColor(INK); c.setFont("P", 8.2); c.drawString(50, y + rh - 48, d1); c.drawString(50, y + rh - 58.5, d2)
    perf = nome == "Performance"
    c.setFillColor(MUTED); c.setFont("PM", 7.8)
    c.drawString(50, y + 9, "Performance = média das notas de quem iniciou" if perf else f"% {nome} = {lab} ÷ cadastrados")
    ex, eh, ew = 240, 56, 82; ey = y + (rh - eh) / 2
    if perf:
        eq_box(ex, ey, ew, eh, str(qtd), "iniciaram", white, col, borda=col)
        op(ex + ew + 13, ey + eh / 2 - 6, "→")
        eq_box(ex + ew + 26, ey, ew, eh, "média", "das notas de cada um", SURF2, NAVY)
    else:
        eq_box(ex, ey, ew, eh, str(qtd), lab, white, col, borda=col)
        op(ex + ew + 13, ey + eh / 2 - 6, "÷")
        eq_box(ex + ew + 26, ey, ew, eh, str(n), "cadastrados", SURF2, NAVY)
    op(ex + 2 * ew + 39, ey + eh / 2 - 6, "=")
    eq_box(ex + 2 * ew + 52, ey, ew, eh, pc(res), "Performance" if perf else f"% {nome}", col, white)
    if perf:
        # mini barras 0–100%: a mesma régua para as 6 escolas
        wx = 560; lw_ = 62; ww = W - 32 - 16 - wx - lw_ - 30; rows_ = sorted(E, key=lambda q: -q["perf"])
        for k, oo in enumerate(rows_):
            yy = y + rh - 16 - k * 9.6; me = oo["escola"] == "CEMAB"
            c.setFillColor(INK if me else MUTED); c.setFont("PS" if me else "P", 6.6); c.drawString(wx, yy - 1, oo["escola"])
            c.setFillColor(SURF2); c.rect(wx + lw_, yy - 2, ww, 6.5, fill=1, stroke=0)
            barra_h(wx + lw_, yy - 2, ww * oo["perf"], 6.5, col if me else OFF)
            c.setFillColor(INK if me else MUTED); c.setFont("PS" if me else "P", 6.6); c.drawString(wx + lw_ + ww + 4, yy - 1, pc(oo["perf"]))
        c.setFillColor(MUTED); c.setFont("P", 7.3)
        c.drawString(wx, y + 9, "Mesma régua (0 a 100%) para as 6 escolas.")
    else:
        cols_w, s_, g = 25, 7.8, 2
        wx = W - 32 - 16 - cols_w * (s_ + g) + g; wy_top = y + rh - 18
        for k in range(n):
            r_, q = divmod(k, cols_w)
            c.setFillColor(col if k < qtd else OFF)
            c.roundRect(wx + q * (s_ + g), wy_top - (r_ + 1) * (s_ + g) + g, s_, s_, 2, fill=1, stroke=0)
        c.setFillColor(MUTED); c.setFont("P", 7.3)
        c.drawString(wx, y + 9, f"Cada quadrado = 1 estudante da CEMAB · {qtd} de {n} coloridos")
    y -= rh + gap

# nota final
nh = y + rh - 34
card(32, 34, W - 64, nh, "Nota final: a média dos 3 indicadores", "Soma-se os 3 percentuais e divide-se por 3 (cada indicador pesa igual)")
ey = 34 + nh - 104; eh, ew = 50, 92; ex = 48
vals = [(EX["eng"], C_ENG, "% Engajamento"), (EX["conc"], C_CONC, "% Conclusão"), (EX["perf"], C_PERF, "Performance")]
op(ex - 2, ey + eh / 2 - 6, "("); ex += 10
for i, (v, col, lab) in enumerate(vals):
    eq_box(ex, ey, ew, eh, pc(v), lab, col, white); ex += ew
    op(ex + 11, ey + eh / 2 - 6, "+" if i < 2 else ")"); ex += 22
op(ex + 6, ey + eh / 2 - 6, "÷"); eq_box(ex + 18, ey, 44, eh, "3", "indicadores", SURF2, NAVY); ex += 18 + 44
op(ex + 13, ey + eh / 2 - 6, "="); eq_box(ex + 26, ey, ew + 10, eh, pc(EX["nota3"]), "Nota final", NAVY, white)
# barra explicativa abaixo da equação
bx = 48; bw = W - 64 - 32 - 60; by = ey - 58; bh = 22
c.setFillColor(NAVY); c.setFont("PS", 9); c.drawString(bx, by + bh + 14, "Como isso vira a barra do gráfico \"Nota final\" (página 1): cada indicador entra com 1/3 do seu valor")
c.setFillColor(SURF2); c.roundRect(bx, by, bw, bh, 5, fill=1, stroke=0)
xs = bx
for i, (v, col, lab) in enumerate(vals):
    sw = bw * v / 3; barra_h(xs, by, sw - (2 if i < 2 else 0), bh, col, arred_dir=i == 2)
    c.setFillColor(white); c.setFont("PB", 8.5); c.drawCentredString(xs + sw / 2, by + 8.5, pc(v / 3))
    c.setFillColor(MUTED); c.setFont("P", 7.2); c.drawCentredString(xs + sw / 2, by - 11, f"{pc(v)} ÷ 3")
    xs += sw
c.setFillColor(NAVY); c.setFont("PB", 11); c.drawString(xs + 6, by + 8, f"= {pc(EX['nota3'])}")
for t in (0, .25, .5, .75, 1):
    c.setFillColor(MUTED); c.setFont("P", 6.8); c.drawCentredString(bx + bw * t, by + bh + 3, f"{int(t*100)}%")
c.showPage()

# ================================================================ PÁGINA 3 — índice completo + tabela
header("Confirmação e números de todas as escolas", "Índice completo com 8 indicadores (exemplo CEMAB) e a tabela de cálculo das 6 escolas")
fh = 178; fy = top_y - fh
card(32, fy, W - 64, fh, "Índice completo: 8 indicadores, 2 dimensões, 1 nota", "Confirma o Top 3 por outro caminho. Valores da CEMAB.")
A = [("A1", "% contas ativas", EX["eng"]), ("A2", "% concluíram", EX["conc"]), ("A3", "% progresso 100%", EX["prog100"] / n), ("A4", "Progresso médio", EX["prog_medio"])]
B = [("B1", "Desempenho médio", EX["desemp_medio"]), ("B2", "Nota dos concluintes", EX["nota_media_concl"]), ("B3", "% no Top 100", EX["top"]), ("B4", "Consistência", 1 - EX["desvio"])]
bw_, bh_, g_ = 108, 42, 7
def mini(x, y, cod, lab, v, col):
    c.setFillColor(white); c.setStrokeColor(col); c.setLineWidth(1.2); c.roundRect(x, y, bw_, bh_, 8, fill=1, stroke=1)
    c.setFillColor(col); c.setFont("PB", 7.5); c.drawString(x + 8, y + bh_ - 13, cod)
    c.setFillColor(INK); c.setFont("P", 6.9); c.drawString(x + 24, y + bh_ - 13, lab)
    c.setFillColor(NAVY); c.setFont("PB", 13); c.drawString(x + 8, y + 8, pc(v))
def seta(x1, y1, x2, y2):
    c.setStrokeColor(MUTED); c.setLineWidth(1.3); c.line(x1, y1, x2 - 5, y2)
    p = c.beginPath(); p.moveTo(x2, y2); p.lineTo(x2 - 6, y2 + 3.5); p.lineTo(x2 - 6, y2 - 3.5); p.close(); c.setFillColor(MUTED); c.drawPath(p, fill=1, stroke=0)
def resultado(x, y, w, h, lab, sub, v, col):
    c.setFillColor(col); c.roundRect(x, y, w, h, 10, fill=1, stroke=0)
    c.setFillColor(white); c.setFont("PS", 8.5); c.drawString(x + 10, y + h - 15, lab)
    c.setFont("PB", 17); c.drawString(x + 10, y + 10, pc(v))
    c.setFont("P", 6.8); c.drawRightString(x + w - 8, y + 12, sub)
rowA = fy + fh - 48 - bh_; rowB = rowA - bh_ - 16
for lane, ys, col, nome, v in ((A, rowA, TEAL, "Engajamento", EX["A"]), (B, rowB, ORANGE, "Performance", EX["B"])):
    for i, (cod, lab, val) in enumerate(lane): mini(48 + i * (bw_ + g_), ys, cod, lab, val, col)
    xe = 48 + 4 * (bw_ + g_) - g_
    c.setFillColor(MUTED); c.setFont("PM", 7); c.drawCentredString(xe + 22, ys + bh_ / 2 + 5, "média")
    seta(xe + 4, ys + bh_ / 2, xe + 42, ys + bh_ / 2)
    resultado(xe + 44, ys, 128, bh_, nome, "soma ÷ 4", v, col)
gx = xe + 44 + 128
seta(gx + 4, rowA + bh_ / 2, gx + 40, (rowA + rowB + bh_) / 2 + 8)
seta(gx + 4, rowB + bh_ / 2, gx + 40, (rowA + rowB + bh_) / 2 - 8)
c.setFillColor(MUTED); c.setFont("PM", 7); c.drawCentredString(gx + 20, rowB - 2, "50% + 50%")
resultado(gx + 42, (rowA + rowB + bh_) / 2 - 30, W - 32 - 16 - (gx + 42), 60, "Índice geral", "", EX["geral"], NAVY)
c.setFillColor(MUTED); c.setFont("P", 7.3)
c.drawString(48, fy + 12, f"Engajamento = ({' + '.join(pc(v) for _, _, v in A)}) ÷ 4 = {pc(EX['A'])}     ·     "
             f"Performance = ({' + '.join(pc(v) for _, _, v in B)}) ÷ 4 = {pc(EX['B'])}     ·     Geral = ({pc(EX['A'])} + {pc(EX['B'])}) ÷ 2 = {pc(EX['geral'])}")

th = 192; ty = fy - 12 - th
card(32, ty, W - 64, th, "Tabela de cálculo das 6 escolas")
cols = [("Posição", 52), ("Escola", 104), ("Cadastrados", 70), ("Contas ativas", 70), ("% Engaj.", 60), ("Concluíram", 62), ("% Conclusão", 70), ("Iniciaram", 58),
        ("Performance", 70), ("Nota final", 62), ("Índice completo", 80)]
cx = [48]; [cx.append(cx[-1] + w) for _, w in cols[:-1]]
hy = ty + th - 46
c.setFillColor(NAVY); c.roundRect(40, hy - 6, W - 80, 19, 6, fill=1, stroke=0)
c.setFillColor(white); c.setFont("PS", 7.8)
for (t, w), x in zip(cols, cx): c.drawString(x, hy, t)
for i, o in enumerate(R):
    ry = hy - 20 - i * 18.5; top = o["escola"] in TOP3
    if top: c.setFillColor(GOLDBG); c.rect(40, ry - 6, W - 80, 17, fill=1, stroke=0)
    elif i % 2: c.setFillColor(BG); c.rect(40, ry - 6, W - 80, 17, fill=1, stroke=0)
    vals = [f"{i+1}º", o["escola"], o["matriculados"], o["contas_ativas"], pc(o["eng"]), o["concluiram"], pc(o["conc"]),
            o["n_desemp"], pc(o["perf"]), pc(o["nota3"]), pc(o["geral"])]
    cores = {4: PURPLE, 6: HexColor("#008C84"), 8: HexColor("#B5650F"), 9: NAVY}
    for j, (v, x) in enumerate(zip(vals, cx)):
        c.setFillColor(cores.get(j, INK)); c.setFont("PB" if j in (1, 9) else ("PS" if j in (4, 6, 8) else "P"), 8.3); c.drawString(x, ry, str(v))
c.setFillColor(MUTED); c.setFont("P", 7.3)
c.drawString(48, ty + 12, "Destaque = Top 3.  % = estudantes ÷ cadastrados.  Performance = média das notas de quem iniciou.  Nota final = (% Engaj. + % Conclusão + Performance) ÷ 3.")

nh = ty - 12 - 34
card(32, 34, W - 64, nh)
notas = [("Comparação justa:", "70 ativos de 100 = 70%; 27 de 30 = 90%: a menor vence."),
         ("Não usados:", "pontos, moedas, conquistas e volume absoluto de acessos."),
         ("CED Incra 08:", "base pequena (1 turma, 17 estudantes); resultado real e estável desde outubro."),
         ("CEMI 310:", "performance alta, mas medida só até o módulo 4; 0 concluintes."),
         ("CEDLAN:", "melhor nota entre concluintes (98,2%); candidata a menção honrosa."),
         ("Estabilidade:", "o Top 3 é o mesmo pelos 3 indicadores e pelo índice completo.")]
colw = (W - 64 - 32) / 2
for i, (k, v) in enumerate(notas):
    xx = 48 + (i % 2) * colw; yy = 34 + nh - 18 - (i // 2) * 13
    c.setFillColor([TEAL, ORANGE, PINK, PURPLE][i % 4]); c.circle(xx + 3, yy + 2.5, 2.6, fill=1, stroke=0)
    c.setFillColor(NAVY); c.setFont("PS", 7.6); c.drawString(xx + 10, yy, k)
    c.setFillColor(INK); c.setFont("P", 7.6); c.drawString(xx + 12 + c.stringWidth(k, "PS", 7.6), yy, v)
c.showPage(); c.save()
print("ok", TOP3, pc(EX["nota3"]), pc(EX["geral"]))
