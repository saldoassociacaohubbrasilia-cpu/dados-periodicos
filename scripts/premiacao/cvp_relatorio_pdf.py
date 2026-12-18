"""Relatório PDF de progressão e performance do CVP, com a identidade visual Saldo+
(mesma paleta/fontes de escolas_relatorio_pdf.py). Lê a planilha gerada por
performance_cvp.py (abas 'Todos os Estudantes' e 'Por Módulo') — não acessa o banco.

Uso: python scripts/premiacao/cvp_relatorio_pdf.py PERFORMANCE_CVP.xlsx SAIDA.pdf [ENQUETES.json] [PASTA_FONTES]
ENQUETES.json = saída de enquetes_t0_t1.py (acrescenta as páginas das enquetes T0 × T1)."""
import sys, os, re, datetime as dt
from openpyxl import load_workbook
from reportlab.lib.pagesizes import A4, landscape
from reportlab.pdfgen import canvas
from reportlab.lib.colors import HexColor, white
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

XLSX, OUT = sys.argv[1], sys.argv[2]
_extras = sys.argv[3:]
ENQ_JSON = next((x for x in _extras if x.lower().endswith(".json")), None)
FONTS = next((x for x in _extras if not x.lower().endswith(".json")), None) or os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts")
import json
ENQ = json.load(open(ENQ_JSON, encoding="utf-8")) if ENQ_JSON else None
for nm, f in [("P", "Regular"), ("PM", "Medium"), ("PS", "SemiBold"), ("PB", "Bold"), ("PX", "ExtraBold")]:
    pdfmetrics.registerFont(TTFont(nm, os.path.join(FONTS, f"Poppins-{f}.ttf")))

# ---------------------------------------------------------------- dados
wb = load_workbook(XLSX, data_only=True)
def ler(aba):
    ws = wb[aba]
    rows = list(ws.iter_rows(min_row=4, values_only=True))
    h = rows[0]
    return [dict(zip(h, r)) for r in rows[1:] if r and r[0] not in (None, "")], ws["A2"].value or ""
AL, fonte = ler("Todos os Estudantes")
MOD = [m for m in ler("Por Módulo")[0] if m.get("Módulo")]
m_sync = re.search(r"sync de (\d\d/\d\d/\d{4} \d\d:\d\d)", fonte)
SYNC = m_sync.group(1) if m_sync else "—"
CURSO = ", ".join(sorted({a["Curso"] for a in AL}))

N = len(AL)
ativ = sum(1 for a in AL if a["Status da conta"] == "Ativa")
ini = [a for a in AL if a["Situação na trilha"] != "Não iniciou"]
conc = [a for a in AL if a["Situação na trilha"] == "Concluiu"]
anda = [a for a in AL if a["Situação na trilha"] == "Em andamento"]
nao = [a for a in AL if a["Situação na trilha"] == "Não iniciou"]
media = lambda L, k: (sum(a[k] or 0 for a in L) / len(L)) if L else 0
alerta = sum(1 for a in AL if a["Alerta"] != "—")
n_mod = len(MOD) or 20
metade = sum(1 for a in AL if (a["Módulos concluídos"] or 0) >= n_mod / 2)
mod1 = MOD[0]["Concluíram o módulo"] if MOD else 0

# ---------------------------------------------------------------- visual
W, H = landscape(A4)
NAVY = HexColor("#002364")
TEAL, ORANGE, PINK, PURPLE = HexColor("#00B4AA"), HexColor("#EC8322"), HexColor("#FC027D"), HexColor("#605BE5")
BG, SURF2, INK, MUTED, BORDER = HexColor("#F5F6FA"), HexColor("#F0F2F8"), HexColor("#1B2140"), HexColor("#6B7192"), HexColor("#E4E6F0")
INFO, SUBT, RED = HexColor("#E8F6F4"), HexColor("#C3D0F0"), HexColor("#DC2626")
pc = lambda x, d=1: "—" if x is None else f"{x*100:.{d}f}%".replace(".", ",")
num = lambda x, d=1: f"{x:.{d}f}".replace(".", ",")

PAG_ALUNOS = 16
paginas_ini = max(1, -(-len(ini) // PAG_ALUNOS))
paginas_nao = -(-len(nao) // (PAG_ALUNOS * 2)) if nao else 0
TOTAL_PAG = 2 + paginas_ini + paginas_nao + (2 if ENQ else 0)

c = canvas.Canvas(OUT, pagesize=(W, H))
c.setTitle("Progressão e Performance - CVP"); c.setAuthor("Programa Saldo+")
pagina = [0]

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
    pill = f"{CURSO} · {SYNC[:10]}"
    pw = c.stringWidth(pill, "PS", 9) + 26
    c.setFillColor(white); c.roundRect(W - 32 - pw, H - 62, pw, 24, 12, fill=1, stroke=0)
    c.setFillColor(NAVY); c.setFont("PS", 9); c.drawCentredString(W - 32 - pw / 2, H - 53.5, pill)
    for i, col in enumerate([ORANGE, TEAL, PINK, PURPLE]): plus(32 + i * 13, 13, 11, col)
    c.setFillColor(MUTED); c.setFont("P", 7.5)
    c.drawString(90, 16, f"Fonte: API Ludos Pro, sync de {SYNC} (Brasília) · Base: {N} estudantes do CVP, "
                 "sem equipe/coordenação e contas de teste.")
    c.drawRightString(W - 32, 16, f"Página {pagina[0]} de {TOTAL_PAG}")

def card(x, y, w, h, titulo=None, sub=None):
    c.setFillColor(white); c.setStrokeColor(BORDER); c.setLineWidth(1); c.roundRect(x, y, w, h, 12, fill=1, stroke=1)
    if titulo:
        c.setFillColor(NAVY); c.setFont("PS", 12); c.drawString(x + 16, y + h - 24, titulo)
    if sub:
        c.setFillColor(MUTED); c.setFont("P", 8.5); c.drawString(x + 16, y + h - 38, sub)

def barra_h(x, y, w, h, col):
    if w <= 0: return
    c.setFillColor(col)
    if w > 6: c.roundRect(x, y, w, h, 3.5, fill=1, stroke=0); c.rect(x, y, min(6, w), h, fill=1, stroke=0)
    else: c.rect(x, y, w, h, fill=1, stroke=0)

def trilho(x, y, w, h):
    c.setFillColor(SURF2); c.roundRect(x, y, w, h, 3.5, fill=1, stroke=0)

def nota_rodape(x, y, w, partes):
    c.setFillColor(INFO); c.roundRect(x, y, w, 24, 8, fill=1, stroke=0)
    c.setFillColor(TEAL); c.circle(x + 13, y + 12, 6.5, fill=1, stroke=0)
    c.setFillColor(white); c.setFont("PB", 8.5); c.drawCentredString(x + 13, y + 9, "i")
    cx = x + 26
    for t, f in partes:
        c.setFont(f, 8); c.setFillColor(INK); c.drawString(cx, y + 8.5, t); cx += c.stringWidth(t, f, 8)

top_y = H - 86 - 14

# ================================================================ PÁGINA 1 — Visão geral
header("Relatório geral — CVP", f"Todos os {N} estudantes da turma: quem entrou, quem avançou e com que nota")
kh = 64; ky = top_y - kh; kw = (W - 64 - 36) / 4
kpis = [(f"{N}", "estudantes cadastrados", f"{ativ} ativaram a conta ({pc(ativ/N)})", NAVY),
        (f"{len(ini)}", "iniciaram a trilha", f"{pc(len(ini)/N)} dos cadastrados", PURPLE),
        (f"{len(conc)}", f"concluíram os {n_mod} módulos", f"{pc(len(conc)/N)} dos cadastrados", TEAL),
        (pc(media(ini, "Melhor desempenho")), "desempenho médio", f"melhor tentativa · 1ª tentativa {pc(media(ini, 'Desempenho 1ª tentativa'))}", ORANGE)]
for i, (v, l1, l2, col) in enumerate(kpis):
    x = 32 + i * (kw + 12)
    c.setFillColor(white); c.setStrokeColor(BORDER); c.roundRect(x, ky, kw, kh, 12, fill=1, stroke=1)
    c.setFillColor(col); c.roundRect(x, ky + 10, 4, kh - 20, 2, fill=1, stroke=0)
    c.setFillColor(NAVY); c.setFont("PB", 22); c.drawString(x + 16, ky + kh - 31, v)
    c.setFillColor(INK); c.setFont("PS", 8.5); c.drawString(x + 16, ky + 18, l1)
    c.setFillColor(MUTED); c.setFont("P", 7.5); c.drawString(x + 16, ky + 8, l2)

cy0 = 34; ch = ky - 12 - cy0
lw = (W - 64 - 14) * 0.56; rx = 32 + lw + 14; rw = W - 32 - rx

# --- Funil
card(32, cy0, lw, ch, "Funil da trilha", "Quantos estudantes chegaram a cada etapa (número e % dos cadastrados)")
funil = [("Cadastrados", N, NAVY), ("Ativaram a conta", ativ, HexColor("#2A4380")),
         ("Iniciaram a trilha", len(ini), PURPLE), ("Concluíram o módulo 1", mod1, PINK),
         (f"Concluíram {n_mod // 2}+ módulos", metade, ORANGE), ("Concluíram a trilha", len(conc), TEAL)]
px, pw = 32 + 150, lw - 150 - 90
area_top, area_bot = cy0 + ch - 54, cy0 + 48
step = (area_top - area_bot) / len(funil); bh = min(26, step - 10)
for i, (lab, v, col) in enumerate(funil):
    yb = area_top - step * (i + .5) - bh / 2
    c.setFillColor(INK); c.setFont("PS", 9); c.drawString(48, yb + bh / 2 - 3.2, lab)
    trilho(px, yb, pw, bh); barra_h(px, yb, pw * v / N if N else 0, bh, col)
    c.setFillColor(NAVY); c.setFont("PB", 11); c.drawString(px + pw + 8, yb + bh / 2 - 4, str(v))
    c.setFillColor(MUTED); c.setFont("PM", 8); c.drawString(px + pw + 8 + c.stringWidth(str(v), "PB", 11) + 5, yb + bh / 2 - 3.5, pc(v / N, 0) if N else "")
nota_rodape(44, cy0 + 12, lw - 24, [("Iniciaram = progresso > 0%  ·  Concluíram a trilha = ", "P"), (f"100% de progresso ({n_mod} módulos)", "PS")])

# --- Situação + indicadores
card(rx, cy0, rw, ch, "Situação e indicadores", "Retrato da turma no último sync")
sit = [("Concluiu", len(conc), TEAL), ("Em andamento", len(anda), PURPLE), ("Não iniciou", len(nao), HexColor("#A7B0C8"))]
sx, sy, sw, sh = rx + 16, cy0 + ch - 80, rw - 32, 22
xx = sx
for lab, v, col in sit:
    w_ = sw * v / N if N else 0
    if w_ > 0:
        c.setFillColor(col); c.rect(xx, sy, max(w_ - 2, 1), sh, fill=1, stroke=0)
        if w_ > 22: c.setFillColor(white); c.setFont("PB", 9); c.drawCentredString(xx + w_ / 2 - 1, sy + 7, str(v))
    xx += w_
lx = sx
for lab, v, col in sit:
    c.setFillColor(col); c.roundRect(lx, sy - 18, 9, 9, 2.5, fill=1, stroke=0)
    t = f"{lab}: {v} ({pc(v/N, 0)})"
    c.setFillColor(INK); c.setFont("PM", 7.8); c.drawString(lx + 13, sy - 17, t); lx += 13 + c.stringWidth(t, "PM", 7.8) + 12
ind = [
    ("Progresso médio (todos)", pc(media(AL, "Progresso"))),
    ("Progresso médio (quem iniciou)", pc(media(ini, "Progresso"))),
    ("Módulos concluídos (média, quem iniciou)", f"{num(media(ini, 'Módulos concluídos'))} de {n_mod}"),
    ("Desempenho na 1ª tentativa (média)", pc(media(ini, "Desempenho 1ª tentativa"))),
    ("Melhor desempenho (média)", pc(media(ini, "Melhor desempenho"))),
    ("Nota final média (quem concluiu)", pc(media(conc, "Nota final (média dos módulos)")) if conc else "—"),
    ("Tempo médio na trilha (quem iniciou)", f"{num(media(ini, 'Tempo na trilha (min)'), 0)} min"),
    ("Em alerta (nunca acessou ou > 10 dias)", f"{alerta} ({pc(alerta/N, 0)})"),
]
ry = sy - 44; rstep = (ry - (cy0 + 20)) / len(ind)
for i, (lab, v) in enumerate(ind):
    y = ry - i * rstep
    if i % 2 == 0: c.setFillColor(SURF2); c.roundRect(rx + 10, y - 6, rw - 20, rstep - 2, 5, fill=1, stroke=0)
    c.setFillColor(INK); c.setFont("P", 8.8); c.drawString(rx + 18, y + rstep / 2 - 6, lab)
    c.setFillColor(RED if i == len(ind) - 1 else NAVY); c.setFont("PB", 10); c.drawRightString(rx + rw - 18, y + rstep / 2 - 6.5, v)
c.showPage()

# ================================================================ PÁGINA 2 — Por módulo
header("Progressão por módulo", f"Quantos estudantes concluíram cada um dos {n_mod} módulos e a nota média de quem concluiu")
card(32, 34, W - 64, top_y - 34)
X0 = 48; xb = X0 + 290; wb_ = 160
cols_r = [("Concluíram", xb + wb_ + 66), ("% da turma", xb + wb_ + 132), ("No módulo agora", xb + wb_ + 228), ("Nota média", W - 52)]
hy = top_y - 26
c.setFillColor(MUTED); c.setFont("PS", 8); c.drawString(X0, hy, "MÓDULO")
c.drawString(xb, hy, f"CONCLUÍRAM (de {N})")
for lab, xr in cols_r: c.drawRightString(xr, hy, lab.upper())
area_top, area_bot = hy - 10, 74
step = (area_top - area_bot) / max(len(MOD), 1); bh = min(14, step - 5)
for i, m in enumerate(MOD):
    y = area_top - step * (i + 1) + (step - bh) / 2
    if i % 2 == 0: c.setFillColor(BG); c.rect(40, area_top - step * (i + 1), W - 80, step, fill=1, stroke=0)
    nome = m["Módulo"]
    c.setFont("PM", 8)
    while c.stringWidth(nome, "PM", 8) > 280: nome = nome[:-2]
    if nome != m["Módulo"]: nome = nome.rstrip() + "…"
    c.setFillColor(INK); c.drawString(X0, y + bh / 2 - 3, nome)
    v = m["Concluíram o módulo"] or 0
    trilho(xb, y, wb_, bh); barra_h(xb, y, wb_ * v / N if N else 0, bh, TEAL)
    vals = [str(v), pc(m["% da turma que concluiu"], 0), str(m["Estudantes no módulo agora"] or 0), pc(m["Nota média do módulo (quem concluiu)"])]
    for j, (val, (_, xr)) in enumerate(zip(vals, cols_r)):
        c.setFillColor(NAVY if j in (0, 3) else INK); c.setFont("PB" if j in (0, 3) else "P", 8.8); c.drawRightString(xr, y + bh / 2 - 3, val)
nota_rodape(44, 44, W - 88, [("Concluiu = todas as atividades do módulo concluídas  ·  Nota do módulo = ", "P"),
                             ("média das melhores notas das atividades", "PS"), ("  ·  No módulo agora = módulo atual (regra do dashboard)", "P")])
c.showPage()

# ================================================================ Enquetes T0 × T1 (opcional)
def wrap(texto, fonte, tam, larg):
    linhas, atual = [], ""
    for w in str(texto).split():
        t = (atual + " " + w).strip()
        if c.stringWidth(t, fonte, tam) > larg and atual: linhas.append(atual); atual = w
        else: atual = t
    if atual: linhas.append(atual)
    return linhas

if ENQ:
    R_ = ENQ["respondentes"]; CMP = ENQ["comparacao"]; npar = R_["pareados"]
    CINZA = HexColor("#A7B0C8")
    exp = ENQ.get("exportado_em") or ""
    exp_txt = f"{exp[8:10]}/{exp[5:7]}/{exp[:4]}" if len(exp) >= 10 else "—"
    header("Enquetes · antes e depois (T0 × T1)",
           f"Formulário Inicial (T0) × Formulário Final (T1) · planilha de enquetes exportada da Ludos em {exp_txt}")
    kh = 58; ky = top_y - kh; kw = (W - 64 - 36) / 4
    melh = sum(1 for x in CMP if x["pareado"]["n"] and x["pareado"]["t1_favoravel_pct"] > x["pareado"]["t0_favoravel_pct"])
    for i, (v, l1, l2, col) in enumerate([
            (str(R_["t0"]), "responderam o T0", f"{pc(R_['t0']/N, 0)} dos {N} cadastrados", NAVY),
            (str(R_["t1"]), "responderam o T1", "Formulário Final, no fim da trilha", PURPLE),
            (str(npar), "responderam os dois", "base da comparação antes × depois", TEAL),
            (f"{melh} de {len(CMP)}", "indicadores melhoraram", "% favorável subiu do T0 para o T1", ORANGE)]):
        x = 32 + i * (kw + 12)
        c.setFillColor(white); c.setStrokeColor(BORDER); c.roundRect(x, ky, kw, kh, 12, fill=1, stroke=1)
        c.setFillColor(col); c.roundRect(x, ky + 10, 4, kh - 20, 2, fill=1, stroke=0)
        c.setFillColor(NAVY); c.setFont("PB", 20); c.drawString(x + 16, ky + kh - 28, v)
        c.setFillColor(INK); c.setFont("PS", 8.5); c.drawString(x + 16, ky + 16, l1)
        c.setFillColor(MUTED); c.setFont("P", 7.2); c.drawString(x + 16, ky + 6, l2)
    cy0 = 34; ch = ky - 12 - cy0
    lw = (W - 64 - 14) * 0.5; rx = 32 + lw + 14; rw = W - 32 - rx
    card(32, cy0, lw, ch, "% favorável — mesmos estudantes", f"4 ou 5 na escala de 1 a 5 · só quem respondeu os dois (n = {npar})")
    for k, (lab, col) in enumerate([("T0 · início", CINZA), ("T1 · fim", TEAL)]):
        lx = 48 + k * 80
        c.setFillColor(col); c.roundRect(lx, cy0 + ch - 58, 9, 9, 2.5, fill=1, stroke=0)
        c.setFillColor(INK); c.setFont("PM", 7.8); c.drawString(lx + 13, cy0 + ch - 57, lab)
    px = 48 + 150; pw = lw - 150 - 60
    area_top, area_bot = cy0 + ch - 70, cy0 + 50
    step = (area_top - area_bot) / len(CMP); bh = min(9, (step - 8) / 2)
    for i, x in enumerate(CMP):
        yc = area_top - step * (i + .5)
        for ln, t in enumerate(wrap(x["rotulo"], "PM", 8, 140)[:2]):
            c.setFillColor(INK); c.setFont("PM", 8); c.drawString(48, yc + 2 - ln * 9.5, t)
        p_ = x["pareado"]
        for k, (v, col) in enumerate([(p_["t0_favoravel_pct"] or 0, CINZA), (p_["t1_favoravel_pct"] or 0, TEAL)]):
            yb = yc + 1 - k * (bh + 2)
            trilho(px, yb, pw, bh); barra_h(px, yb, pw * v / 100, bh, col)
            c.setFillColor(NAVY if k else MUTED); c.setFont("PB" if k else "PM", 7.8); c.drawString(px + pw + 6, yb + 1.5, f"{v:.0f}%")
    nota_rodape(44, cy0 + 12, lw - 24, [("Escala de 1 a 5: ", "P"), ("frequência", "PS"), (" (nunca a sempre) ou ", "P"), ("concordância", "PS"), (" (discordo a concordo)", "P")])

    card(rx, cy0, rw, ch, "Indicadores em detalhe", "% favorável · média de 1 a 5")
    cols = [("INDICADOR", rx + 16, "l"), ("TODOS T0", rx + rw - 222, "r"), ("T0 PAR.", rx + rw - 160, "r"),
            ("T1 PAR.", rx + rw - 100, "r"), ("VARIAÇÃO", rx + rw - 18, "r")]
    hy = cy0 + ch - 58
    c.setFillColor(MUTED); c.setFont("PS", 7.2)
    for lab, xx, al in cols: (c.drawString if al == "l" else c.drawRightString)(xx, hy, lab)
    step = (hy - 8 - (cy0 + 56)) / len(CMP)
    for i, x in enumerate(CMP):
        y = hy - 8 - step * (i + 1); mid = y + step / 2 - 3
        if i % 2 == 0: c.setFillColor(BG); c.rect(rx + 8, y, rw - 16, step, fill=1, stroke=0)
        lin_ = wrap(x["rotulo"], "PM", 7.8, rw - 300)[:3]
        for ln, t in enumerate(lin_):
            c.setFillColor(INK); c.setFont("PM", 7.8); c.drawString(rx + 16, mid + 4.4 * (len(lin_) - 1) - ln * 8.8, t)
        p_ = x["pareado"]; t0a = x["t0"]
        vals = [f"{t0a['favoravel_pct']:.0f}% · {num(t0a['media'], 1)}" if t0a["n"] else "—",
                f"{p_['t0_favoravel_pct']:.0f}% · {num(p_['t0_media'], 1)}" if p_["n"] else "—",
                f"{p_['t1_favoravel_pct']:.0f}% · {num(p_['t1_media'], 1)}" if p_["n"] else "—"]
        for j, (v, (_, xx, _a)) in enumerate(zip(vals, cols[1:4])):
            c.setFillColor(NAVY if j == 2 else INK); c.setFont("PB" if j == 2 else "P", 7.8); c.drawRightString(xx, mid, v)
        d_ = (p_["t1_favoravel_pct"] - p_["t0_favoravel_pct"]) if p_["n"] else None
        c.setFillColor(HexColor("#0E9F6E") if d_ and d_ > 0 else (RED if d_ and d_ < 0 else MUTED)); c.setFont("PB", 8)
        c.drawRightString(cols[4][1], mid, "—" if d_ is None else f"{'+' if d_ > 0 else ''}{d_:.0f} p.p.")
    c.setFillColor(HexColor("#FBF0E2")); c.roundRect(rx + 12, cy0 + 12, rw - 24, 36, 8, fill=1, stroke=0)
    c.setFillColor(INK); c.setFont("PS", 7.6); c.drawString(rx + 22, cy0 + 34, f"Base pequena: {npar} estudante(s) responderam os dois formulários.")
    c.setFont("P", 7.4); c.drawString(rx + 22, cy0 + 22, "As variações mostram tendência, não resultado estatístico. \"Todos T0\" é o retrato da turma no início.")
    c.showPage()

    # ---- página 2: guarda por mês, percepção T1, perfil T0
    header("Enquetes · percepção e perfil", "O que mudou no bolso, como os estudantes avaliam o programa e quem respondeu o T0")
    cy0 = 34; ch = top_y - cy0
    lw = (W - 64 - 28) * 0.31; mx = 32 + lw + 14; mw = (W - 64 - 28) * 0.39; rx = mx + mw + 14; rw = W - 32 - rx
    G = ENQ["guarda_mes"]
    card(32, cy0, lw, ch, "Quanto guarda por mês", f"mesmos estudantes · n = {npar}")
    gx, gw = 48, lw - 32
    area_top, area_bot = cy0 + ch - 60, cy0 + 70
    nc = len(G["categorias"]) or 1; step = (area_top - area_bot) / nc
    mxv = max([1] + G["pareado_t0"] + G["pareado_t1"])
    for i, cat in enumerate(G["categorias"]):
        y = area_top - step * (i + 1)
        c.setFillColor(INK); c.setFont("PM", 8); c.drawString(gx, y + step - 14, cat)
        for k, (v, col) in enumerate([(G["pareado_t0"][i], CINZA), (G["pareado_t1"][i], TEAL)]):
            yb = y + step - 30 - k * 12
            trilho(gx, yb, gw - 24, 9); barra_h(gx, yb, (gw - 24) * v / mxv, 9, col)
            c.setFillColor(NAVY if k else MUTED); c.setFont("PB" if k else "PM", 8); c.drawRightString(gx + gw, yb + 1, str(v))
    for k, (lab, col) in enumerate([("T0 · início", CINZA), ("T1 · fim", TEAL)]):
        c.setFillColor(col); c.roundRect(48 + k * 80, cy0 + 50, 9, 9, 2.5, fill=1, stroke=0)
        c.setFillColor(INK); c.setFont("PM", 7.8); c.drawString(61 + k * 80, cy0 + 51, lab)
    c.setFillColor(MUTED); c.setFont("P", 7.4)
    c.drawString(48, cy0 + 30, f"Guardam algum valor: T0 (todos) {pc((G['t0_guarda_algo_pct'] or 0)/100, 0)} · T1 {pc((G['t1_guarda_algo_pct'] or 0)/100, 0)}")

    def lista_respostas(x0, y0, w, h, titulo, sub, itens):
        card(x0, y0, w, h, titulo, sub)
        y = y0 + h - 56
        for it in itens:
            linhas_p = wrap(it["pergunta"], "PS", 7.8, w - 32)
            resp = " · ".join(f"{r['alternativa']}: {r['n']} ({100*r['n']/it['n']:.0f}%)" for r in it["respostas"])
            linhas_r = wrap(resp, "P", 7.4, w - 32)
            if y - 10 * (len(linhas_p) + len(linhas_r)) < y0 + 14: break
            for t in linhas_p: c.setFillColor(NAVY); c.setFont("PS", 7.8); c.drawString(x0 + 16, y, t); y -= 10
            for t in linhas_r: c.setFillColor(INK); c.setFont("P", 7.4); c.drawString(x0 + 16, y, t); y -= 9.5
            y -= 5
    lista_respostas(mx, cy0, mw, ch, "Percepção depois do programa (T1)", f"perguntas só do Formulário Final · n = {R_['t1']}", ENQ["percepcao_t1"])
    lista_respostas(rx, cy0, rw, ch, "Perfil de quem respondeu o T0", f"Formulário Inicial · n = {R_['t0']}", ENQ["perfil_t0"])
    c.setFillColor(MUTED); c.setFont("P", 7)
    c.showPage()

# ================================================================ PÁGINAS 3+ — Estudantes que iniciaram
def pagina_iniciaram(lote, k):
    header("Estudantes que iniciaram a trilha", f"{len(ini)} estudantes, do maior para o menor progresso" + (f" · parte {k+1} de {paginas_ini}" if paginas_ini > 1 else ""))
    card(32, 34, W - 64, top_y - 34)
    cols = [("ESTUDANTE", 48, "l"), ("PROGRESSO", 300, "l"), ("MÓDULOS", 500, "r"), ("NOTA FINAL", 568, "r"),
            ("MELHOR DESEMP.", 640, "r"), ("TEMPO", 694, "r"), ("ÚLTIMO ACESSO", W - 50, "r")]
    hy = top_y - 26
    c.setFillColor(MUTED); c.setFont("PS", 7.8)
    for lab, x, al in cols: (c.drawString if al == "l" else c.drawRightString)(x, hy, lab)
    step = (hy - 10 - 50) / PAG_ALUNOS
    for i, a in enumerate(lote):
        y = hy - 10 - step * (i + 1)
        if i % 2 == 0: c.setFillColor(BG); c.rect(40, y, W - 80, step, fill=1, stroke=0)
        mid = y + step / 2 - 3
        done = a["Situação na trilha"] == "Concluiu"
        nome = a["Estudante"] or a["Login"] or "—"
        c.setFont("PS" if done else "PM", 8.8)
        while c.stringWidth(nome, c._fontname, 8.8) > 240: nome = nome[:-2]
        c.setFillColor(INK); c.drawString(48, mid, nome)
        p = a["Progresso"] or 0
        trilho(300, mid - 3, 120, 10); barra_h(300, mid - 3, 120 * p, 10, TEAL if done else PURPLE)
        c.setFillColor(NAVY); c.setFont("PB", 8.8); c.drawString(428, mid, pc(p, 0))
        ua = a["Último acesso"]
        vals = [f"{a['Módulos concluídos'] or 0}/{n_mod}", pc(a["Nota final (média dos módulos)"]), pc(a["Melhor desempenho"]),
                f"{num(a['Tempo na trilha (min)'] or 0, 0)} min", ua.strftime("%d/%m/%Y") if isinstance(ua, dt.datetime) else "—"]
        for j, (val, (_, x, _a)) in enumerate(zip(vals, cols[2:])):
            c.setFillColor(NAVY if j == 1 and done else INK); c.setFont("PB" if j == 1 and done else "P", 8.8); c.drawRightString(x, mid, val)
    nota_rodape(44, 44, W - 88, [("Nota final = média dos 20 módulos, só para quem concluiu a trilha  ·  Melhor desempenho = ", "P"),
                                 ("média das notas na melhor tentativa (Ludos)", "PS")])
    c.showPage()

ini_ord = sorted(ini, key=lambda a: (-(a["Progresso"] or 0), a["Estudante"] or ""))
for k in range(paginas_ini):
    pagina_iniciaram(ini_ord[k * PAG_ALUNOS:(k + 1) * PAG_ALUNOS], k)

# ================================================================ Estudantes que não iniciaram
nao_ord = sorted(nao, key=lambda a: (a["Status da conta"] != "Nunca ativou", a["Estudante"] or ""))
por_pag = PAG_ALUNOS * 2
for k in range(paginas_nao):
    lote = nao_ord[k * por_pag:(k + 1) * por_pag]
    nunca = sum(1 for a in nao if a["Status da conta"] == "Nunca ativou")
    header("Estudantes que ainda não iniciaram", f"{len(nao)} estudantes · {nunca} nunca ativaram a conta, {len(nao) - nunca} ativaram mas não jogaram nenhuma atividade")
    card(32, 34, W - 64, top_y - 34)
    colw = (W - 96) / 2
    for half in range(2):
        sub = lote[half * PAG_ALUNOS:(half + 1) * PAG_ALUNOS]
        if not sub: continue
        x0 = 48 + half * (colw + 16)
        hy = top_y - 26
        c.setFillColor(MUTED); c.setFont("PS", 7.8)
        c.drawString(x0, hy, "ESTUDANTE"); c.drawString(x0 + colw * .58, hy, "CONTA"); c.drawRightString(x0 + colw - 8, hy, "ÚLTIMO ACESSO")
        step = (hy - 10 - 50) / PAG_ALUNOS
        for i, a in enumerate(sub):
            y = hy - 10 - step * (i + 1); mid = y + step / 2 - 3
            if i % 2 == 0: c.setFillColor(BG); c.rect(x0 - 8, y, colw, step, fill=1, stroke=0)
            nome = a["Estudante"] or a["Login"] or "—"
            c.setFont("PM", 8.6)
            while c.stringWidth(nome, "PM", 8.6) > colw * .55: nome = nome[:-2]
            c.setFillColor(INK); c.drawString(x0, mid, nome)
            nunca_ = a["Status da conta"] == "Nunca ativou"
            c.setFillColor(RED if nunca_ else INK); c.setFont("PS" if nunca_ else "P", 8.4); c.drawString(x0 + colw * .58, mid, a["Status da conta"] or "—")
            ua = a["Último acesso"]
            c.setFillColor(INK); c.setFont("P", 8.4)
            c.drawRightString(x0 + colw - 8, mid, ua.strftime("%d/%m/%Y") if isinstance(ua, dt.datetime) else "nunca acessou")
    nota_rodape(44, 44, W - 88, [("Não iniciou = progresso 0% na trilha  ·  ", "P"), ("Nunca ativou", "PS"), (" = a conta foi criada mas o estudante nunca entrou na Ludos", "P")])
    c.showPage()

c.save()
print(f"OK: {TOTAL_PAG} páginas -> {OUT}")
