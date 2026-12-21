"""Tabelas com cabeçalho (Código | Produto | ... | Grade 1..Couro  ou  Acabamento | Preço).

Funciona igual para texto nativo e OCR: só usa palavras e suas posições.
Regras que o PDF de exemplo exige:
  * o nome do produto aparece só na 1ª linha do grupo (célula mesclada) -> preenche para baixo;
  * a linha de descrição (fonte pequena) não é preço;
  * '—' (não existe) e 'sob consulta' viram linha sem preço, nunca zero nem vazio silencioso;
  * uma linha pode ter várias variações (ex.: Freijó / Travertino) sem repetir o código.
"""
from __future__ import annotations

import difflib
import re
import statistics

from .leitores import agrupar_linhas, juntar_celulas, texto_de
from .modelos import Palavra, Registro
from .precos import ler_preco, normaliza, normaliza_medidas, parece_preco

COD_RE = re.compile(r"^[A-Z]{2,4}-\d{2,3}$")

_CANONICOS = {
    "codigo": "Código", "produto": "Produto", "configuracao": "Configuração",
    "medidas cm": "Medidas", "acabamento": "Acabamento", "preco": "Preço",
    "grade 1": "Grade 1", "grade 2": "Grade 2", "grade 3": "Grade 3", "grade 4": "Grade 4",
    "couro": "Couro",
}
_NUMERICOS = {"Grade 1", "Grade 2", "Grade 3", "Grade 4", "Couro", "Preço"}


class Coluna:
    def __init__(self, nome: str, x0: float, x1: float):
        self.nome, self.x0, self.x1 = nome, x0, x1

    @property
    def numerica(self) -> bool:
        return self.nome in _NUMERICOS


# ------------------------------------------------------------------------------------
def titulo_da_pagina(palavras: list[Palavra], limite_top: float | None = None) -> str:
    """Título da seção = linha com letra claramente maior que o resto da página.

    `limite_top`: só considera linhas acima desse y (ex.: acima do cabeçalho da 1ª tabela),
    para o ruído de um OCR ruim no meio da tabela não virar "título".
    """
    if limite_top is not None:
        palavras = [p for p in palavras if p.bottom <= limite_top]
    linhas = agrupar_linhas(palavras)
    if not linhas:
        return ""
    alturas = [statistics.median(p.altura for p in l) for l in linhas]
    base = statistics.median(alturas)
    i = max(range(len(linhas)), key=lambda k: alturas[k])
    if alturas[i] < 1.3 * base:
        return ""
    titulo = texto_de(linhas[i])
    return re.sub(r"\s*\(continua[cç][aã]o\)\s*$", "", titulo, flags=re.I).strip()


def _canonico(texto: str) -> str | None:
    n = normaliza(texto)
    if not n:
        return None
    melhor = difflib.get_close_matches(n, list(_CANONICOS), n=1, cutoff=0.8)
    return _CANONICOS[melhor[0]] if melhor else None


def _achar_cabecalho(linha: list[Palavra]) -> list[Coluna] | None:
    celulas = juntar_celulas(linha, 0.9)
    cols: list[Coluna] = []
    desconhecidas: list[int] = []
    for i, c in enumerate(celulas):
        nome = _canonico(texto_de(c))
        if nome and nome not in [k.nome for k in cols]:
            cols.append(Coluna(nome, c[0].x0, c[-1].x1))
        else:
            desconhecidas.append(i)
            cols.append(Coluna("?", c[0].x0, c[-1].x1))
    nomes = [c.nome for c in cols]
    if "Código" not in nomes:
        return None
    # Cabeçalho ilegível logo à direita de "Código" (OCR) só pode ser "Produto".
    i_cod = nomes.index("Código")
    if "Produto" not in nomes and i_cod + 1 < len(cols) and cols[i_cod + 1].nome == "?":
        cols[i_cod + 1].nome = "Produto"
    cols = [c for c in cols if c.nome != "?"]
    return cols if len(cols) >= 3 else None


def _conf(palavras: list[Palavra]) -> float:
    return round(statistics.mean(p.conf for p in palavras), 1) if palavras else 0.0


# ------------------------------------------------------------------------------------
def novo_contexto() -> dict:
    """Estado que atravessa páginas: o produto continua na página seguinte sem repetir o nome."""
    return {"nome": "", "pagina_nome": None, "descs": {}}


def extrair_tabelas(palavras: list[Palavra], pagina: int, secao: str = "",
                    contexto: dict | None = None) -> tuple[list[Registro], list[str]]:
    ctx = contexto if contexto is not None else novo_contexto()
    linhas = agrupar_linhas(palavras)
    cabecalhos = [(i, c) for i, l in enumerate(linhas) if (c := _achar_cabecalho(l))]
    registros: list[Registro] = []
    avisos: list[str] = []
    for k, (idx, cols) in enumerate(cabecalhos):
        fim = cabecalhos[k + 1][0] if k + 1 < len(cabecalhos) else len(linhas)
        regs, av = _ler_corpo(linhas[idx + 1: fim], cols, pagina, secao, ctx)
        registros += regs
        avisos += av
    for r in registros:                       # a descrição vem numa linha abaixo do nome: vale p/ todo o produto
        r.descricao = ctx["descs"].get(r.produto, "")
    return registros, avisos


def _ler_corpo(linhas, cols, pagina, secao, ctx):
    h = statistics.median(p.altura for l in linhas for p in l) if linhas else 10.0
    por_nome = {c.nome: c for c in cols}
    col_cod = por_nome["Código"]
    texto_cols = sorted([c for c in cols if not c.numerica], key=lambda c: c.x0)
    num_cols = sorted([c for c in cols if c.numerica], key=lambda c: c.x1)
    if not num_cols:
        return [], ["tabela sem colunas de preço"]
    passo = (statistics.median(b.x1 - a.x1 for a, b in zip(num_cols, num_cols[1:]))
             if len(num_cols) > 1 else 6 * h)
    zona_preco_x = min(c.x0 for c in num_cols) - max(0.4 * passo, 3 * h)
    modo_matriz = len(num_cols) > 1
    origem_ocr = any(p.origem == "ocr" for l in linhas for p in l)

    registros: list[Registro] = []
    avisos: list[str] = []
    grupo: dict | None = None

    def fecha_grupo_sem_preco():
        if grupo and not grupo["tem_preco"]:
            avisos.append(f"{grupo['codigo']}: código lido, mas nenhum preço legível na linha")
            registros.append(Registro(
                pagina=pagina, secao=secao, codigo=grupo["codigo"], produto=grupo["produto"],
                descricao=grupo["descricao"], configuracao=grupo["configuracao"],
                medidas=grupo["medidas"], situacao_preco="invalido", texto_original="",
                fonte="OCR (página escaneada)" if origem_ocr else "texto do PDF",
                confianca=0.0, motivos_revisao=["linha com código mas sem preço legível"]))

    for linha in linhas:
        celulas = juntar_celulas(linha, 1.0)
        texto_por_col: dict[str, list[Palavra]] = {}
        preco_por_col: dict[str, list[Palavra]] = {}
        for c in celulas:
            x0, x1 = c[0].x0, c[-1].x1
            if x1 > zona_preco_x:                       # zona dos preços (alinhados à direita)
                alvo = min(num_cols, key=lambda k: abs(k.x1 - x1))
                if abs(alvo.x1 - x1) <= 0.6 * passo:
                    preco_por_col.setdefault(alvo.nome, []).extend(c)
                continue
            alvo = None
            for tc in texto_cols:
                if tc.x0 <= x0 + 0.8 * h:
                    alvo = tc
            if alvo:
                texto_por_col.setdefault(alvo.nome, []).extend(c)

        cod_txt = texto_de(texto_por_col.get("Código", [])).strip()
        eh_codigo = bool(COD_RE.match(cod_txt))

        # fim da tabela: texto solto na coluna do código (rodapé, nota de pé de tabela)
        if cod_txt and not eh_codigo and texto_por_col.get("Código") and \
                texto_por_col["Código"][0].x0 <= col_cod.x0 + 0.8 * h:
            break

        if eh_codigo:
            fecha_grupo_sem_preco()
            nome = texto_de(texto_por_col.get("Produto", []))
            if nome:
                ctx["nome"], ctx["pagina_nome"] = nome, pagina
            herdado = (not nome) and ctx["pagina_nome"] not in (None, pagina)
            grupo = {
                "codigo": cod_txt, "produto": ctx["nome"], "descricao": "", "herdado_de_outra_pagina": herdado,
                "configuracao": texto_de(texto_por_col.get("Configuração", [])),
                "medidas": normaliza_medidas(texto_de(texto_por_col.get("Medidas", []))),
                "tem_preco": False,
            }
        elif grupo is not None and not preco_por_col:
            # linha sem código e sem preço: descrição do produto (fonte pequena sob o nome)
            desc = texto_de(texto_por_col.get("Produto", []))
            if desc and not texto_por_col.keys() - {"Produto"} and ctx["nome"]:
                ctx["descs"][ctx["nome"]] = (ctx["descs"].get(ctx["nome"], "") + " " + desc).strip()
            continue

        if grupo is None or not preco_por_col:
            continue
        if not any(parece_preco(texto_de(p)) for p in preco_por_col.values()):
            avisos.append(f"linha ignorada na zona de preços: '{texto_de(linha)[:60]}'")
            continue

        grupo["tem_preco"] = True
        fonte = "OCR (página escaneada)" if origem_ocr else "texto do PDF"
        if modo_matriz:
            for col in num_cols:
                ws = preco_por_col.get(col.nome)
                registros.append(_registro(grupo, pagina, secao, col.nome, ws, fonte))
        else:
            rotulo = texto_de(texto_por_col.get("Acabamento", []))
            registros.append(_registro(grupo, pagina, secao, rotulo, preco_por_col[num_cols[0].nome], fonte))
    fecha_grupo_sem_preco()
    return registros, avisos


def _registro(grupo, pagina, secao, acabamento, palavras_preco, fonte) -> Registro:
    r = Registro(
        pagina=pagina, secao=secao, codigo=grupo["codigo"], produto=grupo["produto"],
        descricao=grupo["descricao"], configuracao=grupo["configuracao"], medidas=grupo["medidas"],
        acabamento=acabamento, fonte=fonte,
    )
    if grupo.get("herdado_de_outra_pagina"):
        r.observacoes.append("nome do produto herdado da página anterior (continuação da tabela)")
    if not palavras_preco:
        r.situacao_preco = "invalido"
        r.confianca = 0.0
        r.motivos_revisao.append("célula de preço ausente ou ilegível")
        return r
    txt = texto_de(palavras_preco)
    lido = ler_preco(txt)
    r.preco, r.situacao_preco, r.texto_original = lido.valor, lido.situacao, lido.texto
    r.confianca = _conf(palavras_preco)
    if lido.sem_centavos:
        r.observacoes.append("preço impresso sem centavos; lido como valor inteiro")
    if lido.situacao == "invalido":
        r.motivos_revisao.append(f"formato de preço não reconhecido: '{txt}'")
    return r


def topo_primeira_tabela(palavras: list[Palavra]) -> float | None:
    """y do cabeçalho da primeira tabela da página (None se não houver tabela)."""
    for linha in agrupar_linhas(palavras):
        if _achar_cabecalho(linha):
            return min(p.top for p in linha)
    return None
