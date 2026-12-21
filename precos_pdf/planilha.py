"""Gera o .xlsx. As 3 primeiras colunas da aba 'Preços' são as pedidas no case: produto, variação, preço."""
from __future__ import annotations

from datetime import datetime

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from .modelos import Resultado

FONTE = "Arial"
COR_CAB = "1F4E4A"
FILL_CAB = PatternFill("solid", fgColor=COR_CAB)
FILL_REVISAR = PatternFill("solid", fgColor="F8D7DA")
FILL_AVISO = PatternFill("solid", fgColor="FFF4CC")
FILL_NEUTRO = PatternFill("solid", fgColor="EEF1F1")
FILL_ENTRADA = PatternFill("solid", fgColor="FFFF00")
FILL_CHAVE = PatternFill("solid", fgColor="E3EFEC")
BORDA = Border(bottom=Side(style="thin", color="D0D7D6"))
BRL = '"R$" #,##0.00'
DATA = "dd/mm/yyyy"

# (título, largura, atributo/func, formato)
COLUNAS = [
    ("Produto", 26, lambda r: r.produto, None),
    ("Variação", 34, lambda r: r.variacao, None),
    ("Preço (R$)", 14, lambda r: float(r.preco) if r.preco is not None else None, BRL),
    ("Código", 10, lambda r: r.codigo, None),
    ("Configuração", 22, lambda r: r.configuracao, None),
    ("Acabamento / tecido", 22, lambda r: r.acabamento, None),
    ("Medidas (cm)", 16, lambda r: r.medidas, None),
    ("Status", 22, lambda r: r.status, None),
    ("Revisar?", 10, lambda r: "Sim" if r.motivos_revisao else "Não", None),
    ("Motivo da revisão", 60, lambda r: " | ".join(r.motivos_revisao), None),
    ("Observações", 60, lambda r: " | ".join(r.observacoes), None),
    ("Preço impresso (se corrigido)", 16, lambda r: float(r.preco_impresso) if r.preco_impresso is not None else None, BRL),
    ("Preço riscado no PDF", 14, lambda r: float(r.preco_riscado) if r.preco_riscado is not None else None, BRL),
    ("Válido até", 12, lambda r: r.valido_ate, DATA),
    ("Preço após a validade", 14, lambda r: float(r.preco_apos_validade) if r.preco_apos_validade is not None else None, BRL),
    ("Fim de linha em", 12, lambda r: r.fim_de_linha_em, DATA),
    ("Seção", 26, lambda r: r.secao, None),
    ("Descrição do produto", 34, lambda r: r.descricao, None),
    ("Descrição do tecido (legenda p.1)", 28, None, None),     # preenchida no código
    ("Fonte", 22, lambda r: r.fonte, None),
    ("Confiança OCR (%)", 12, lambda r: r.confianca if r.fonte.startswith("OCR") else None, "0"),
    ("Leituras OCR concordantes", 12, lambda r: (f"{r.leituras_concordantes}/{r.leituras_total}" if r.fonte.startswith("OCR") else None), None),
    ("Página", 8, lambda r: r.pagina, "0"),
]
IDX = {t: i + 1 for i, (t, *_ ) in enumerate(COLUNAS)}


def _f(bold=False, cor="000000", tam=10, italico=False):
    return Font(name=FONTE, bold=bold, color=cor, size=tam, italic=italico)


def _cabecalho(ws, linha, titulos, larguras=None):
    for j, t in enumerate(titulos, 1):
        c = ws.cell(row=linha, column=j, value=t)
        c.font, c.fill = _f(True, "FFFFFF"), FILL_CAB
        c.alignment = Alignment(wrap_text=True, vertical="center")
    if larguras:
        for j, w in enumerate(larguras, 1):
            ws.column_dimensions[get_column_letter(j)].width = w
    ws.row_dimensions[linha].height = 32


def gerar_xlsx(res: Resultado, caminho: str) -> None:
    wb = Workbook()
    _aba_precos(wb.active, res)
    _aba_revisar(wb.create_sheet("Revisar"), res)
    _aba_resumo(wb.create_sheet("Resumo"), res)
    _aba_errata(wb.create_sheet("Errata"), res)
    _aba_condicoes(wb.create_sheet("Condições"), res)
    _aba_log(wb.create_sheet("Log"), res)
    wb.save(caminho)


# ------------------------------------------------------------------------------------
def _aba_precos(ws, res: Resultado):
    ws.title = "Preços"
    _cabecalho(ws, 1, [c[0] for c in COLUNAS], [c[1] for c in COLUNAS])
    for i in range(1, 4):                                     # destaca as 3 colunas pedidas no case
        ws.cell(row=1, column=i).fill = PatternFill("solid", fgColor="0B3C38")
    for n, r in enumerate(res.registros, 2):
        if r.motivos_revisao:
            fill = FILL_REVISAR
        elif r.status != "OK":
            fill = FILL_NEUTRO if r.situacao_preco in ("indisponivel", "sob_consulta") else FILL_AVISO
        else:
            fill = None
        for j, (titulo, _w, fn, fmt) in enumerate(COLUNAS, 1):
            if titulo.startswith("Descrição do tecido"):
                valor = _desc_tecido(res, r)
            else:
                valor = fn(r)
            c = ws.cell(row=n, column=j, value=valor if valor != "" else None)
            c.font = _f(bold=(j == 3))
            c.border = BORDA
            c.alignment = Alignment(vertical="top", indent=1 if titulo == "Código" else 0,
                                    wrap_text=titulo in ("Motivo da revisão", "Observações"))
            if fmt:
                c.number_format = fmt
            if fill:
                c.fill = fill
    ws.freeze_panes = "D2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(COLUNAS))}{len(res.registros) + 1}"


def _desc_tecido(res: Resultado, r) -> str | None:
    for chave, desc in res.graus.items():
        if r.acabamento.lower().endswith(chave.lower()):          # "Grade 1", "Freijó, tecido Grade 1", "Freijó, couro"
            return desc
    return None


def _aba_revisar(ws, res: Resultado):
    ws["A1"] = "Fila de revisão humana — itens que o protótipo NÃO publicaria sem uma pessoa conferir"
    ws["A1"].font = _f(True, tam=12)
    ws["A2"] = ("Amarelo = colunas para a pessoa preencher. O valor lido continua exatamente como veio do PDF; "
                "nada é corrigido automaticamente.")
    ws["A2"].font = _f(italico=True, cor="555555")
    tit = ["Página", "Código", "Produto", "Variação", "Preço lido (R$)", "Motivo da revisão",
           "Valor correto (R$)", "Decisão", "Quem conferiu"]
    _cabecalho(ws, 4, tit, [8, 10, 26, 34, 14, 90, 16, 16, 16])
    for j in (7, 8, 9):
        ws.cell(row=4, column=j).fill = PatternFill("solid", fgColor="B38600")
    linha = 5
    for r in res.registros:
        if not r.motivos_revisao:
            continue
        vals = [r.pagina, r.codigo, r.produto, r.variacao, float(r.preco) if r.preco is not None else None,
                " | ".join(r.motivos_revisao), None, None, None]
        for j, v in enumerate(vals, 1):
            c = ws.cell(row=linha, column=j, value=v)
            c.font = _f()
            c.alignment = Alignment(vertical="top", wrap_text=(j == 6))
            c.border = BORDA
            if j == 5:
                c.number_format = BRL
            if j >= 7:
                c.fill = FILL_ENTRADA
        linha += 1
    if linha == 5:
        ws.cell(row=5, column=1, value="Nenhum item para revisar.").font = _f(italico=True)
    ws.freeze_panes = "A5"


def _aba_resumo(ws, res: Resultado):
    n = len(res.registros) + 1
    P = "'Preços'!"
    col = lambda t: get_column_letter(IDX[t])
    ws.column_dimensions["A"].width = 46
    ws.column_dimensions["B"].width = 70
    ws["A1"] = "Resumo da extração"
    ws["A1"].font = _f(True, tam=13)
    blocos = [
        ("Arquivo de origem", res.arquivo, None),
        ("Fornecedor", res.fornecedor, None),
        ("Tabela de preços nº", res.tabela_numero, None),
        ("Vigência a partir de", res.vigencia, DATA),
        ("Substitui a tabela nº", res.substitui, None),
        ("Páginas do PDF", res.paginas, "0"),
        ("Páginas lidas por OCR (imagem)", ", ".join(map(str, res.paginas_ocr)) or "nenhuma", None),
        ("Gerado em", datetime.now().replace(microsecond=0), "dd/mm/yyyy hh:mm"),
    ]
    linha = 3
    for rot, val, fmt in blocos:
        ws.cell(row=linha, column=1, value=rot).font = _f(True)
        c = ws.cell(row=linha, column=2, value=val)
        c.font = _f(); c.alignment = Alignment(horizontal="left")
        if fmt:
            c.number_format = fmt
        linha += 1

    linha += 1
    ws.cell(row=linha, column=1, value="Contagens (fórmulas sobre a aba Preços)").font = _f(True, tam=11)
    linha += 1
    contagens = [
        ("Linhas (produto × variação)", f"=COUNT({P}{col('Página')}2:{col('Página')}{n})"),
        ("Linhas com preço", f"=COUNT({P}{col('Preço (R$)')}2:{col('Preço (R$)')}{n})"),
        ("Linhas sem preço (— ou sob consulta)", f"=B{linha}-B{linha + 1}"),
        ("Linhas para revisão humana", f'=COUNTIF({P}{col("Revisar?")}2:{col("Revisar?")}{n},"Sim")'),
        ("Linhas lidas por OCR", f'=COUNTIF({P}{col("Fonte")}2:{col("Fonte")}{n},"OCR*")'),
        ("Linhas corrigidas pela errata", f'=COUNTIF({P}{col("Status")}2:{col("Status")}{n},"Corrigido*")'),
        ("Linhas em promoção", f'=COUNTIF({P}{col("Status")}2:{col("Status")}{n},"Promoção*")'),
        ("Linhas com fim de linha anunciado", f'=COUNTIF({P}{col("Status")}2:{col("Status")}{n},"Fim de linha*")'),
        ("Taxa de linhas sem necessidade de revisão", f"=1-B{linha + 3}/B{linha}"),
    ]
    for rot, f in contagens:
        ws.cell(row=linha, column=1, value=rot).font = _f()
        c = ws.cell(row=linha, column=2, value=f)
        c.font = _f(True); c.alignment = Alignment(horizontal="left")
        if rot.startswith("Taxa"):
            c.number_format = "0.0%"
        linha += 1

    linha += 1
    ws.cell(row=linha, column=1, value="Como ler esta planilha / premissas").font = _f(True, tam=11)
    notas = [
        "Esta planilha foi gerada pelo script extrair_precos.py a partir do PDF, sem edição manual.",
        "Preço (R$) = valor vigente na data de início da vigência da tabela, sem IPI, conforme o PDF.",
        "Errata (p.4) vale sobre o valor impresso: o valor impresso original fica na coluna 'Preço impresso'.",
        "Promoção: 'Preço (R$)' é o valor promocional; 'Válido até' e 'Preço após a validade' vêm da nota do cartão e da errata.",
        "'—' no PDF = variação não oferecida; 'sob consulta' = sem preço tabelado. Em ambos o preço fica em branco, nunca zero.",
        "Linhas 'A REVISAR' mantêm o valor exatamente como impresso; o motivo está na coluna própria e na aba Revisar.",
        "Página escaneada: cada valor é lido 3 vezes com pré-processamentos diferentes; só é aceito sem revisão se as 3 leituras concordarem.",
        "Preço impresso sem centavos (ex.: 'R$ 2.350') é lido como R$ 2.350,00 e anotado em Observações.",
    ]
    for t in notas:
        linha += 1
        c = ws.cell(row=linha, column=1, value=t)
        c.font = _f()
        ws.merge_cells(start_row=linha, start_column=1, end_row=linha, end_column=2)
        c.alignment = Alignment(wrap_text=True, vertical="top")
        ws.row_dimensions[linha].height = 28


def _aba_errata(ws, res: Resultado):
    _cabecalho(ws, 1, ["Frase da errata (como está no PDF)", "Interpretada como", "Código", "Variação",
                       "Data", "Valor (R$)", "Aplicada?"], [70, 22, 10, 18, 12, 14, 11])
    nomes = {"preco_corrigido": "Correção de preço", "fim_de_linha": "Fim de linha",
             "reversao_promocao": "Fim de promoção", "nao_interpretado": "NÃO INTERPRETADA"}
    for i, a in enumerate(res.ajustes, 2):
        vals = [a.texto, nomes[a.tipo], a.codigo or None, a.variacao or None, a.data,
                float(a.valor) if a.valor is not None else None, "Sim" if a.aplicado else "Não"]
        for j, v in enumerate(vals, 1):
            c = ws.cell(row=i, column=j, value=v)
            c.font = _f(); c.border = BORDA
            c.alignment = Alignment(vertical="top", wrap_text=(j == 1))
            if j == 5:
                c.number_format = DATA
            if j == 6:
                c.number_format = BRL
    ws.freeze_panes = "A2"


def _aba_condicoes(ws, res: Resultado):
    _cabecalho(ws, 1, ["Nº", "Condição geral (texto do PDF)", "Parâmetro extraído"], [6, 90, 52])
    for i, (num, txt, par) in enumerate(res.condicoes, 2):
        for j, v in enumerate([num, txt, par or None], 1):
            c = ws.cell(row=i, column=j, value=v)
            c.font = _f(); c.border = BORDA
            c.alignment = Alignment(vertical="top", wrap_text=True)


def _aba_log(ws, res: Resultado):
    _cabecalho(ws, 1, ["Nível", "Página", "Mensagem"], [10, 8, 140])
    for i, (nivel, pag, msg) in enumerate(res.log, 2):
        for j, v in enumerate([nivel, pag, msg], 1):
            c = ws.cell(row=i, column=j, value=v)
            c.font = _f(bold=(nivel == "ALERTA"), cor=("B00020" if nivel == "ALERTA" else "000000"))
            c.alignment = Alignment(vertical="top", wrap_text=(j == 3))
