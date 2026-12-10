"""
Gera o PDF "Metodologia de Premiação — Trilha Saldo+" (documento de
referência, válido para todas as edições — sem números de semestre).

Quando uma regra mudar: edite o texto aqui, suba VERSAO e gere de novo.

Uso (na raiz do projeto):
    python scripts/premiacao/metodologia_pdf.py Metodologia_Premiacao_Saldo.pdf
"""
import os
import sys

from reportlab.lib.colors import HexColor, white
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.fonts import addMapping
from reportlab.platypus import (BaseDocTemplate, CondPageBreak, Flowable, Frame, KeepTogether, NextPageTemplate,
                                PageBreak, PageTemplate, Paragraph, Spacer, Table, TableStyle)

VERSAO = "1.0"
DATA_VERSAO = "novembro de 2026"
OUT = sys.argv[1] if len(sys.argv) > 1 else "Metodologia_Premiacao_Saldo.pdf"
FONTS = os.path.join(os.path.dirname(__file__), "fonts")

for nm, f in [("P", "Regular"), ("PM", "Medium"), ("PS", "SemiBold"), ("PB", "Bold"), ("PX", "ExtraBold")]:
    pdfmetrics.registerFont(TTFont(nm, os.path.join(FONTS, f"Poppins-{f}.ttf")))
addMapping("P", 0, 0, "P"); addMapping("P", 1, 0, "PB"); addMapping("P", 0, 1, "P"); addMapping("P", 1, 1, "PB")

NAVY, NAVY2 = HexColor("#002364"), HexColor("#0A2E6E")
TEAL, ORANGE, PINK, PURPLE = HexColor("#00B4AA"), HexColor("#EC8322"), HexColor("#FC027D"), HexColor("#605BE5")
INK, MUTED, BORDER, BG, SURF2, INFO = (HexColor("#1B2140"), HexColor("#6B7192"), HexColor("#E4E6F0"),
                                       HexColor("#F5F6FA"), HexColor("#F0F2F8"), HexColor("#E8F6F4"))
WARNBG = HexColor("#FBF0E2")
W, H = A4

S = {
    "body": ParagraphStyle("body", fontName="P", fontSize=9.3, leading=14, textColor=INK, spaceAfter=6),
    "h1": ParagraphStyle("h1", fontName="PB", fontSize=20, leading=25, textColor=NAVY, spaceAfter=4),
    "kicker": ParagraphStyle("k", fontName="PS", fontSize=8.5, leading=11, textColor=ORANGE, spaceAfter=2),
    "lead": ParagraphStyle("lead", fontName="P", fontSize=10.3, leading=15.5, textColor=INK, spaceAfter=10),
    "h2": ParagraphStyle("h2", fontName="PS", fontSize=12.5, leading=16, textColor=NAVY, spaceBefore=10, spaceAfter=5),
    "cell": ParagraphStyle("cell", fontName="P", fontSize=8.3, leading=11.5, textColor=INK),
    "cellb": ParagraphStyle("cellb", fontName="PS", fontSize=8.3, leading=11.5, textColor=INK),
    "cellh": ParagraphStyle("cellh", fontName="PS", fontSize=8.3, leading=11.5, textColor=white),
    "box": ParagraphStyle("box", fontName="P", fontSize=9, leading=13.5, textColor=INK),
    "formula": ParagraphStyle("f", fontName="PS", fontSize=11, leading=16, textColor=NAVY, alignment=1),
    "small": ParagraphStyle("s", fontName="P", fontSize=7.8, leading=11, textColor=MUTED),
}
AW = W - 36 * mm


def P(t, s="body"):
    return Paragraph(t, S[s])


def bullets(itens, cor=ORANGE):
    st = ParagraphStyle("li", parent=S["body"], leftIndent=13, bulletIndent=2, spaceAfter=3,
                        bulletFontName="PB", bulletColor=cor, bulletFontSize=9)
    return [Paragraph(t, st, bulletText="•") for t in itens]


def numerados(itens):
    out = []
    for i, t in enumerate(itens, 1):
        st = ParagraphStyle("ol", parent=S["body"], leftIndent=16, bulletIndent=1, spaceAfter=3,
                            bulletFontName="PB", bulletColor=NAVY, bulletFontSize=9)
        out.append(Paragraph(t, st, bulletText=f"{i}."))
    return out


def caixa(conteudo, bg=INFO, barra=TEAL, titulo=None):
    itens = []
    if titulo:
        itens.append(Paragraph(f'<font name="PS" color="#002364">{titulo}</font>', S["box"]))
        itens.append(Spacer(1, 3))
    itens += [Paragraph(c, S["box"]) if isinstance(c, str) else c for c in conteudo]
    t = Table([["", itens]], colWidths=[3.5, AW - 3.5])
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (0, 0), barra), ("BACKGROUND", (1, 0), (1, 0), bg),
                           ("LEFTPADDING", (0, 0), (0, 0), 0), ("LEFTPADDING", (1, 0), (1, 0), 10),
                           ("RIGHTPADDING", (1, 0), (1, 0), 10), ("TOPPADDING", (0, 0), (-1, -1), 8),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 8), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    return t


def tabela(linhas, larguras, destaque_col0=True):
    data = []
    for i, r in enumerate(linhas):
        data.append([Paragraph(c, S["cellh"] if i == 0 else (S["cellb"] if (j == 0 and destaque_col0) else S["cell"]))
                     for j, c in enumerate(r)])
    t = Table(data, colWidths=[AW * w for w in larguras], repeatRows=1)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), NAVY), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                           ("ROWBACKGROUNDS", (0, 1), (-1, -1), [white, BG]), ("LINEBELOW", (0, 0), (-1, -1), 0.5, BORDER),
                           ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                           ("LEFTPADDING", (0, 0), (-1, -1), 6), ("RIGHTPADDING", (0, 0), (-1, -1), 6)]))
    return t


def formula(texto, legenda=None):
    itens = [Paragraph(texto, S["formula"])]
    if legenda:
        itens += [Spacer(1, 2), Paragraph(legenda, ParagraphStyle("fl", parent=S["small"], alignment=1))]
    t = Table([[itens]], colWidths=[AW])
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), SURF2), ("BOX", (0, 0), (-1, -1), 0.8, BORDER),
                           ("TOPPADDING", (0, 0), (-1, -1), 10), ("BOTTOMPADDING", (0, 0), (-1, -1), 10)]))
    return t


class Fluxo(Flowable):
    """Caixas ligadas por setas: [(titulo, subtitulo, cor), ...]."""

    def __init__(self, caixas, altura=62):
        super().__init__(); self.caixas = caixas; self.altura = altura

    def wrap(self, aw, ah):
        self.aw = aw; return aw, self.altura

    def draw(self):
        c = self.canv; n = len(self.caixas); gap = 22; bw = (self.aw - gap * (n - 1)) / n; h = self.altura - 10
        for i, (t, sub, col) in enumerate(self.caixas):
            x = i * (bw + gap)
            c.setFillColor(white); c.setStrokeColor(col); c.setLineWidth(1.4); c.roundRect(x, 4, bw, h, 8, fill=1, stroke=1)
            c.setFillColor(col); c.roundRect(x, 4 + h - 7, bw, 7, 3.5, fill=1, stroke=0)
            c.setFillColor(INK); c.setFont("PS", 9); c.drawCentredString(x + bw / 2, 4 + h / 2 + 1, t)
            c.setFillColor(MUTED); c.setFont("P", 7.2)
            for k, linha in enumerate(sub.split("\n")):
                c.drawCentredString(x + bw / 2, 4 + h / 2 - 11 - k * 9, linha)
            if i < n - 1:
                ax = x + bw + 3; y = 4 + h / 2; c.setStrokeColor(MUTED); c.setLineWidth(1.2); c.line(ax, y, ax + gap - 9, y)
                p = c.beginPath(); p.moveTo(ax + gap - 5, y); p.lineTo(ax + gap - 11, y + 3.5); p.lineTo(ax + gap - 11, y - 3.5); p.close()
                c.setFillColor(MUTED); c.drawPath(p, fill=1, stroke=0)


class Titulo(Flowable):
    """Abertura de seção: número grande colorido + título."""

    def __init__(self, num, titulo, cor):
        super().__init__(); self.num, self.titulo, self.cor = num, titulo, cor

    def wrap(self, aw, ah):
        return aw, 40

    def draw(self):
        c = self.canv; c.setFillColor(self.cor); c.roundRect(0, 4, 32, 32, 8, fill=1, stroke=0)
        c.setFillColor(white); c.setFont("PB", 15); c.drawCentredString(16, 14, self.num)
        c.setFillColor(NAVY); c.setFont("PB", 17); c.drawString(44, 13, self.titulo)


def plus(c, x, y, s, col):
    t = s * .22; c.setFillColor(col)
    c.rect(x + (s - t) / 2, y + s * .2, t, s * .6, fill=1, stroke=0); c.rect(x + s * .2, y + (s - t) / 2, s * .6, t, fill=1, stroke=0)


def faixa(c, y, s=10):
    cores = [TEAL, HexColor("#FD0087"), NAVY, HexColor("#F08203")]
    for k, x in enumerate(range(0, int(W) + s, s)):
        c.setFillColor(cores[k % 4]); c.rect(x, y, s, s, fill=1, stroke=0); plus(c, x, y, s, white)


def pagina(c, doc):
    c.saveState(); faixa(c, H - 10)
    c.setFont("PB", 10.5); c.setFillColor(NAVY); c.drawString(18 * mm, H - 21 * mm, "Saldo")
    c.setFillColor(ORANGE); c.drawString(18 * mm + c.stringWidth("Saldo", "PB", 10.5), H - 21 * mm, "+")
    c.setFont("P", 7.5); c.setFillColor(MUTED)
    c.drawRightString(W - 18 * mm, H - 21 * mm, "Metodologia de Premiação · Trilha Saldo+")
    c.setStrokeColor(BORDER); c.line(18 * mm, H - 23.5 * mm, W - 18 * mm, H - 23.5 * mm)
    for k, col in enumerate([ORANGE, TEAL, PINK, PURPLE]):
        plus(c, 18 * mm + k * 4.2 * mm, 9 * mm, 3.4 * mm, col)
    c.drawString(18 * mm + 19 * mm, 10 * mm, f"Versão {VERSAO} · {DATA_VERSAO} · documento de referência para todas as edições")
    c.drawRightString(W - 18 * mm, 10 * mm, f"{doc.page}")
    c.restoreState()


def capa(c, doc):
    c.saveState()
    c.setFillColor(NAVY); c.rect(0, 0, W, H, fill=1, stroke=0)
    c.setFillColor(NAVY2); c.circle(W + 10 * mm, H * .42, 120 * mm, fill=1, stroke=0)
    faixa(c, H - 16, 16)
    c.setFont("PB", 42); c.setFillColor(white); c.drawString(22 * mm, H - 72 * mm, "Saldo")
    c.setFillColor(ORANGE); c.drawString(22 * mm + c.stringWidth("Saldo", "PB", 42), H - 72 * mm, "+")
    c.setFillColor(HexColor("#C3D0F0")); c.setFont("PM", 11); c.drawString(22 * mm, H - 81 * mm, "Educação financeira na prática")
    c.setFillColor(ORANGE); c.setFont("PS", 10); c.drawString(22 * mm, H - 118 * mm, "DOCUMENTO DE REFERÊNCIA")
    c.setFillColor(white); c.setFont("PB", 30); c.drawString(22 * mm, H - 132 * mm, "Metodologia")
    c.drawString(22 * mm, H - 145 * mm, "de Premiação")
    c.setFont("PS", 14); c.setFillColor(HexColor("#C3D0F0"))
    c.drawString(22 * mm, H - 158 * mm, "Ranking de estudantes e ranking de escolas")
    c.drawString(22 * mm, H - 165.5 * mm, "da Trilha Saldo+")
    y = H - 190 * mm
    for i, (txt, col) in enumerate([("Válido para todas as edições e semestres", TEAL),
                                    ("Regras, fórmulas, desempates e passo a passo", ORANGE),
                                    ("Comparação justa: tudo em proporção", PINK)]):
        plus(c, 22 * mm, y - i * 9 * mm - 1, 4.5 * mm, col)
        c.setFillColor(white); c.setFont("PM", 10.5); c.drawString(30 * mm, y - i * 9 * mm, txt)
    c.setFillColor(HexColor("#C3D0F0")); c.setFont("P", 9)
    c.drawString(22 * mm, 22 * mm, f"Versão {VERSAO} · {DATA_VERSAO}")
    c.restoreState()


def conteudo():
    st = [NextPageTemplate("normal"), PageBreak()]

    # ------------------------------------------------------------ Apresentação
    st += [P("SOBRE ESTE DOCUMENTO", "kicker"), P("Para que serve", "h1"),
           P("Este documento define <b>como a Trilha Saldo+ escolhe os estudantes premiados e as escolas de destaque</b>. "
             "As regras valem para todas as edições: a cada semestre, mudam os estudantes e as escolas, não a forma de calcular. "
             "Assim, qualquer pessoa da equipe consegue repetir o cálculo e chegar ao mesmo resultado.", "lead")]
    st.append(P("Princípios", "h2"))
    st += bullets([
        "<b>Mérito pelo aprendizado.</b> O ranking dos estudantes mede a qualidade do aprendizado (acertos), e não o volume de uso.",
        "<b>Comparação justa entre escolas.</b> Tudo é calculado em proporção aos estudantes cadastrados: o tamanho da escola não dá vantagem.",
        "<b>Mesma régua para todos.</b> Todos os estudantes e escolas são avaliados pelas mesmas regras, sobre a mesma base de dados.",
        "<b>Dados reais, nada estimado.</b> Só entram dados registrados na plataforma Ludos. Dado ausente não é preenchido nem presumido.",
        "<b>Auditável.</b> Cada número pode ser refeito a partir da fonte, e o processo gera relatórios de validação.",
    ])
    st.append(P("Os dois rankings em resumo", "h2"))
    st.append(tabela([
        ["", "Ranking de estudantes", "Ranking de escolas"],
        ["Pergunta", "Quem aprendeu melhor?", "Qual escola teve melhor resultado proporcional?"],
        ["Quem participa", "Só quem concluiu 100% da trilha", "Todas as escolas da edição"],
        ["Critério", "Nota da melhor tentativa nos 20 módulos", "Média de engajamento, conclusão e performance"],
        ["Desempate", "Módulos com nota máxima na 1ª tentativa; depois, moedas", "Ver pontos em aberto (seção 5)"],
        ["Resultado", "Os N primeiros (padrão: 100)", "As N primeiras (padrão: 3)"],
    ], [.2, .4, .4]))

    # ------------------------------------------------------------ Conceitos
    st += [PageBreak(), Titulo("1", "Conceitos", TEAL), Spacer(1, 6),
           P("Os termos abaixo são usados do mesmo jeito em todo o documento. Dois são essenciais: "
             "<b>progressão</b> decide quem pode concorrer e <b>performance</b> decide quem ganha.", "lead")]
    st.append(tabela([
        ["Termo", "O que é", "Papel na premiação"],
        ["Trilha, módulo e atividade", "A Trilha Saldo+ é dividida em 20 módulos obrigatórios; cada módulo tem uma ou mais atividades.", "Base de todo o cálculo"],
        ["Progressão", "Quanto da trilha o estudante concluiu, de 0% a 100%. Mede <i>se</i> fez.", "Filtro: só concorre quem tem 100%"],
        ["Performance (nota)", "Nota de 0 a 100 em cada atividade, pelos acertos e erros. Mede <i>o quão bem</i> fez.", "Define a nota final"],
        ["Tentativa", "Cada vez que o estudante faz uma atividade. Ele pode refazer quantas vezes quiser.", "—"],
        ["Melhor tentativa", "A maior nota entre as tentativas concluídas de uma atividade.", "Usada na nota final"],
        ["1ª tentativa", "A primeira vez que o estudante concluiu a atividade.", "Usada no desempate"],
        ["Tentativa abandonada", "Atividade iniciada e não terminada. A plataforma registra nota 0.", "Não conta"],
        ["Moedas", "Recompensa de gamificação da plataforma, usada para customização.", "Só no último desempate"],
        ["Pontos e conquistas", "Indicadores gerais da plataforma, com bônus por engajamento. Têm teto.", "Não usados"],
        ["Cadastrado", "Estudante da edição numa turma vinculada à trilha, com professor responsável atribuído.", "Base das proporções das escolas"],
        ["Conta ativa", "Estudante que já entrou na plataforma pelo menos uma vez.", "Engajamento das escolas"],
        ["Data de corte", "Dia em que os dados são extraídos para o cálculo oficial.", "Congela o resultado"],
    ], [.24, .5, .26]))

    # ------------------------------------------------------------ Estudantes
    st += [PageBreak(), Titulo("2", "Ranking de estudantes", ORANGE), Spacer(1, 6),
           P("Premia os estudantes que <b>concluíram toda a trilha</b> e tiveram a <b>melhor performance</b>. "
             "A nota final considera exclusivamente o desempenho, sem pontos, moedas ou volume de uso.", "lead")]
    st.append(P("Passo 1 · Elegibilidade", "h2"))
    st.append(P("Só concorre quem tem <b>100% de progressão</b>, ou seja, concluiu os 20 módulos obrigatórios. "
                "Quem não chega a 100% é desclassificado, qualquer que seja a nota."))
    st.append(P("Passo 2 · Nota final", "h2"))
    st.append(Fluxo([("Atividade", "maior nota entre as\ntentativas concluídas", TEAL),
                     ("Módulo", "média das notas das\natividades do módulo", PURPLE),
                     ("Nota final", "média das notas\ndos 20 módulos", ORANGE)]))
    st.append(Spacer(1, 6))
    st.append(formula("Nota final  =  (nota do módulo 1 + nota do módulo 2 + … + nota do módulo 20)  ÷  20",
                      "nota do módulo = média das melhores notas das atividades do módulo · notas de 0 a 100"))
    st.append(Spacer(1, 6))
    st += bullets([
        "Em cada atividade vale a <b>melhor tentativa</b>: o estudante pode refazer para aprender mais.",
        "Tentativas <b>abandonadas</b> (nota 0) não contam.",
        "A nota final é comparada com <b>2 casas decimais</b>, como aparece para todos.",
    ])
    st.append(KeepTogether([P("Exemplo ilustrativo (números fictícios)", "h2"),
        P("Um módulo com 3 atividades, em que o estudante fez a atividade B duas vezes:"),
        tabela([["Atividade", "Tentativas concluídas", "Nota que vale"],
                ["A", "90", "90"], ["B", "70 e depois 100", "100 (melhor tentativa)"], ["C", "80", "80"],
                ["Nota do módulo", "(90 + 100 + 80) ÷ 3", "90,00"]], [.25, .45, .3]),
        Spacer(1, 4),
        P("A nota final é a média das 20 notas de módulo calculadas desse jeito.", "small")]))

    st.append(CondPageBreak(60 * mm))
    st.append(P("Passo 3 · Classificação e desempate", "h2"))
    st.append(P("Os elegíveis são ordenados da maior para a menor nota final. Quando duas ou mais notas são iguais "
                "(com 2 casas decimais), aplica-se, nesta ordem:"))
    st.append(tabela([
        ["Ordem", "Critério", "Como medir"],
        ["1º", "Mais módulos com nota máxima na 1ª tentativa",
         "Conta os módulos em que <b>todas</b> as atividades tiveram nota 100 na primeira vez que o estudante as concluiu."],
        ["2º", "Mais moedas acumuladas", "Total de moedas na plataforma na data de corte."],
    ], [.1, .35, .55]))
    st.append(Spacer(1, 8))
    st.append(caixa(["<b>Progressão</b> não é usada como desempate: todos os elegíveis têm 100%, então ela não separa ninguém. "
                     "<b>Velocidade</b> (tempo para concluir) também foi descartada: ela mede o calendário de cada turma, "
                     "que começa em datas diferentes, e não o esforço do estudante."],
                    titulo="Critérios avaliados e descartados"))
    st.append(P("Passo 4 · Resultado", "h2"))
    st.append(P("São premiados os <b>N primeiros</b> da classificação. O padrão é <b>N = 100</b>; o número pode mudar por edição, "
                "conforme a premiação disponível, e deve ser definido antes da data de corte."))

    # ------------------------------------------------------------ Escolas
    st += [CondPageBreak(110 * mm), Spacer(1, 10), Titulo("3", "Ranking de escolas", PURPLE), Spacer(1, 6),
           P("Reconhece as escolas com os <b>melhores resultados proporcionais</b> de engajamento e aprendizagem, "
             "independentemente do tamanho das turmas ou do número de estudantes cadastrados.", "lead")]
    st.append(P("Regra de comparação justa", "h2"))
    st.append(P("Nenhum número absoluto (cadastrados, ativos ou concluintes) é usado como vantagem. "
                "Tudo é calculado em <b>percentual sobre os cadastrados de cada escola</b>."))
    st.append(tabela([
        ["Exemplo ilustrativo", "Cadastrados", "Ativos", "Engajamento", "Quem vai melhor"],
        ["Escola A", "100", "70", "70%", ""],
        ["Escola B", "30", "27", "90%", "<b>Escola B</b>, mesmo sendo menor"],
    ], [.24, .16, .14, .18, .28]))
    st.append(P("Os três indicadores", "h2"))
    st.append(tabela([
        ["Indicador", "Cálculo", "O que mostra"],
        ["% Engajamento", "contas ativas ÷ cadastrados", "Quantos estudantes entraram na plataforma"],
        ["% Conclusão", "estudantes que concluíram os 20 módulos ÷ cadastrados", "Quantos chegaram ao fim da trilha"],
        ["Performance média", "média das notas dos estudantes que iniciaram a trilha (melhor tentativa de cada atividade)",
         "A qualidade do aprendizado na escola"],
    ], [.2, .45, .35]))
    st.append(Spacer(1, 4))
    st.append(P("Na performance, quem não iniciou a trilha fica de fora da média, porque já pesa no engajamento e na conclusão. "
                "A regra da nota é a mesma do ranking de estudantes.", "small"))
    st.append(KeepTogether([P("Nota final da escola", "h2"),
        Fluxo([("% Engajamento", "ativos ÷ cadastrados", PURPLE), ("% Conclusão", "concluíram ÷ cadastrados", TEAL),
               ("Performance", "média das notas", ORANGE), ("Nota final", "média dos três", NAVY)]),
        Spacer(1, 6),
        formula("Nota final da escola  =  (% Engajamento + % Conclusão + Performance média)  ÷  3",
                "os três indicadores têm o mesmo peso · todos em %, na mesma escala de 0 a 100")]))
    st.append(KeepTogether([P("Exemplo ilustrativo (números fictícios)", "h2"),
        tabela([["Escola", "Cadastrados", "Ativos", "Concluíram", "Performance", "Cálculo", "Nota final"],
                ["Escola A", "100", "80 (80%)", "30 (30%)", "96%", "(80 + 30 + 96) ÷ 3", "68,7%"],
                ["Escola B", "20", "18 (90%)", "12 (60%)", "94%", "(90 + 60 + 94) ÷ 3", "81,3%"]],
               [.12, .14, .13, .14, .14, .21, .12]),
        Spacer(1, 4),
        P("A Escola B fica à frente: com menos estudantes, teve proporcionalmente mais gente ativa e concluindo.", "small")]))
    st.append(P("Resultado", "h2"))
    st.append(P("São destacadas as <b>N primeiras escolas</b> pela nota final. O padrão é <b>N = 3</b>."))

    # ------------------------------------------------------------ Cuidados
    st += [CondPageBreak(110 * mm), Spacer(1, 10), Titulo("4", "Cuidados na leitura do resultado", PINK), Spacer(1, 6),
           P("Estes pontos não mudam o cálculo, mas devem ser observados e comunicados junto com o resultado.", "lead")]
    st.append(tabela([
        ["Situação", "O que observar"],
        ["Escola com poucos estudantes", "Percentuais em base pequena oscilam mais. O resultado é válido, mas vale registrar o tamanho da base."],
        ["Turma que não chegou ao fim da trilha", "A performance dela é medida só nos módulos que fez, geralmente os iniciais. "
                                                  "Fica alta, mas não é comparável à de quem fez a trilha inteira. A conclusão de 0% já reflete isso."],
        ["Performance parecida entre escolas", "Quando as notas variam pouco, o que diferencia as escolas é o engajamento e a conclusão."],
        ["Destaque em desempenho", "Uma escola fora do Top N pode ter a melhor nota entre concluintes; ela pode receber menção honrosa."],
        ["Estudante sem professor atribuído", "Fica fora da base. Confira o cadastro antes da data de corte."],
        ["Dados pessoais", "As listas de estudantes têm nomes e devem circular só entre a equipe responsável."],
    ], [.3, .7]))

    # ------------------------------------------------------------ Execução
    st += [PageBreak(), Titulo("5", "Como executar a cada edição", TEAL), Spacer(1, 6),
           P("Roteiro para a equipe aplicar esta metodologia em qualquer semestre.", "lead")]
    st += numerados([
        "<b>Antes da data de corte:</b> definir a data de corte e os números de premiados (N estudantes e N escolas). "
        "Conferir o cadastro: todas as turmas vinculadas ao curso e todos os estudantes com professor responsável.",
        "<b>Na data de corte:</b> sincronizar os dados da plataforma e gerar os rankings com os scripts do projeto "
        "(pasta <font name=\"PS\">scripts/premiacao</font> do repositório <font name=\"PS\">dados-periodicos</font>).",
        "<b>Validar:</b> conferir o total de cadastrados por escola com a lista oficial de matrículas, os desclassificados, os empates e o corte.",
        "<b>Aprovar:</b> apresentar à coordenação o resultado e os pontos de atenção da seção 4.",
        "<b>Divulgar e arquivar:</b> divulgar o resultado e guardar as planilhas da edição, com acesso restrito.",
    ])
    st.append(P("Entregáveis de cada edição", "h2"))
    st.append(tabela([
        ["Entregável", "Conteúdo"],
        ["Ranking de estudantes", "Os N premiados, com nota final, notas por módulo e critérios de desempate"],
        ["Desclassificados", "Quem não atingiu a elegibilidade, com o motivo"],
        ["Relatório de desempates", "Cada grupo empatado e o critério que decidiu"],
        ["Ranking de escolas", "Os três indicadores e a nota final de cada escola, com as contas"],
        ["Relatório de validação", "Totais da base, contas excluídas e conferências feitas"],
    ], [.3, .7]))

    st.append(P("Pontos em aberto para definição", "h2"))
    st += bullets([
        "Desempate entre escolas com a mesma nota final (sugestão: maior % de conclusão).",
        "Se a premiação de escolas deve exigir um número mínimo de estudantes cadastrados.",
    ], cor=PINK)

    # ------------------------------------------------------------ Aprovação
    st.append(CondPageBreak(40 * mm))
    st.append(P("Controle de versões", "h2"))
    st.append(tabela([
        ["Versão", "Data", "Alteração"],
        [VERSAO, DATA_VERSAO, "Primeira versão da metodologia de premiação de estudantes e escolas"],
        ["", "", ""],
    ], [.12, .22, .66]))
    return st


doc = BaseDocTemplate(OUT, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=29 * mm, bottomMargin=18 * mm,
                      title="Metodologia de Premiação — Trilha Saldo+", author="Programa Saldo+")
doc.addPageTemplates([PageTemplate("capa", frames=[Frame(0, 0, W, H)], onPage=capa),
                      PageTemplate("normal", frames=[Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height)], onPage=pagina)])
doc.build(conteudo())
print("ok", OUT)
