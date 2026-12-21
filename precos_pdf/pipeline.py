"""Orquestra a leitura do PDF inteiro e devolve um `Resultado`."""
from __future__ import annotations

import copy
import difflib
import os
import re
import statistics
from collections import Counter
from datetime import datetime

import pdfplumber

from . import cartoes, errata, tabela, validacao
from .leitores import agrupar_linhas, ler_palavras_nativas, ler_palavras_ocr, pagina_tem_texto, texto_de
from .modelos import Palavra, Registro, Resultado
from .precos import normaliza

_CABECALHOS_CONHECIDOS = ["Grade 1", "Grade 2", "Grade 3", "Grade 4", "Couro"]


# ------------------------------------------------------------------------------------
def processar(caminho: str) -> Resultado:
    res = Resultado(arquivo=os.path.basename(caminho))
    with pdfplumber.open(caminho) as pdf:
        res.paginas = len(pdf.pages)
        regs_nativos: list[Registro] = []
        leituras_ocr: dict[int, list] = {}
        bullets: list[str] = []
        indice: list[tuple[str, list[int]]] = []
        contexto = tabela.novo_contexto()

        for n, page in enumerate(pdf.pages, 1):
            if pagina_tem_texto(page):
                ws = ler_palavras_nativas(page, n)
                _conferir_rodape(ws, n, res)
                if n == 1:
                    indice = _ler_capa(ws, res)
                topo = tabela.topo_primeira_tabela(ws)
                secao = tabela.titulo_da_pagina(ws, topo) if n > 1 else ""
                rt, av1 = tabela.extrair_tabelas(ws, n, secao, contexto)
                rc, av2 = cartoes.extrair_cartoes(page, ws, n, secao)
                for a in av1 + av2:
                    res.anota("INFO", n, a)
                bullets += errata.achar_bullets(ws)
                regs_nativos += rt + rc
                res.anota("INFO", n, f"texto nativo: {len(rt)} linhas de tabela, {len(rc)} linhas de cartões")
            else:
                res.paginas_ocr.append(n)
                leituras_ocr[n] = _ler_pagina_escaneada(page, n, res)

    vocab = _vocabulario(regs_nativos)
    regs_ocr: list[Registro] = []
    for n, leituras in leituras_ocr.items():
        for _, regs in leituras:
            for r in regs:
                _normalizar_rotulo(r, vocab)
        regs_ocr += _votar(leituras, n, res)
    res.registros = sorted(regs_nativos + regs_ocr, key=lambda r: r.pagina)
    res.ajustes = [errata.interpretar(b) for b in bullets]
    errata.aplicar(res.registros, res.ajustes, res.anota)
    validacao.validar(res.registros, res.anota)
    _conferir_indice(indice, res)
    _resumo_no_log(res)
    return res


# ------------------------------------------------------------------------------------
# Página 1: metadados, condições gerais, legenda das grades, índice
# ------------------------------------------------------------------------------------
def _ler_capa(ws: list[Palavra], res: Resultado):
    linhas = [texto_de(l) for l in agrupar_linhas(ws)]
    topo = tabela.titulo_da_pagina(ws)
    res.fornecedor = topo
    for t in linhas:
        if (m := re.search(r"TABELA DE PRE[ÇC]OS\s+N[ºo°]\s*(\d+)", t, re.I)):
            res.tabela_numero = m.group(1)
        if (m := re.search(r"Vig[êe]ncia a partir de\s+(\d{2})/(\d{2})/(\d{4})", t, re.I)):
            res.vigencia = datetime(int(m[3]), int(m[2]), int(m[1])).date()
        if (m := re.search(r"Substitui a tabela\s+n[ºo°]\s*(\d+)", t, re.I)):
            res.substitui = m.group(1)

    secao = ""
    indice = []
    for t in linhas:
        n = normaliza(t)
        if n.startswith("condicoes gerais"):
            secao = "cond"; continue
        if n.startswith("grades de tecido"):
            secao = "grades"; continue
        if n.startswith("nesta tabela"):
            secao = "indice"; continue
        if n.startswith("atendimento ao lojista"):
            secao = ""; continue
        if secao == "cond" and (m := re.match(r"^(\d+)\.\s*(.+)$", t)):
            res.condicoes.append((int(m.group(1)), m.group(2).strip(), _parametro(m.group(2))))
        elif secao == "grades" and (m := re.match(r"^(Grade \d|Couro)\s+(.+)$", t)):
            res.graus[m.group(1)] = m.group(2).strip()
        elif secao == "indice" and (m := re.match(r"^(.+?)\s+p[áa]ginas?\s+(\d+)(?:\s+e\s+(\d+))?$", t)):
            indice.append((m.group(1).strip(), [int(x) for x in m.groups()[1:] if x]))
    return indice


def _parametro(txt: str) -> str:
    regras = [
        (r"IPI de (\d+)%", lambda m: f"IPI de {m[1]}% fora do preço (destacado na nota fiscal)"),
        (r"somar (\d+)%", lambda m: f"Tecido do cliente (COM) = preço da Grade 1 + {m[1]}%"),
        (r"Desconto de (\d+)% para pagamento", lambda m: f"Desconto à vista: {m[1]}%"),
        (r"(\d+)% de sinal", lambda m: f"Sinal: {m[1]}%"),
        (r"Prazo de produ[çc][aã]o: (\d+) dias", lambda m: f"Prazo de produção: {m[1]} dias úteis"),
        (r"frete [ée] cotado", lambda m: "Frete fora do RJ cotado à parte"),
        (r"varia[çc][aã]o de at[ée] (\d+) cm", lambda m: f"Tolerância de medidas: {m[1]} cm"),
        (r"Vale a tabela vigente na data do pedido", lambda m: "Vale o preço da tabela vigente na data do pedido"),
    ]
    for rx, f in regras:
        if (m := re.search(rx, txt, re.I)):
            return f(m)
    return ""


def _conferir_rodape(ws, n, res):
    for l in agrupar_linhas(ws):
        if (m := re.search(r"P[áa]gina\s+(\d+)\s+de\s+(\d+)", texto_de(l))):
            if int(m[1]) != n or int(m[2]) != res.paginas:
                res.anota("ALERTA", n, f"Rodapé diz 'Página {m[1]} de {m[2]}', mas esta é a {n}ª de {res.paginas}")


def _conferir_indice(indice, res):
    com_dado = {r.pagina for r in res.registros}
    if any(a.texto for a in res.ajustes):
        com_dado.add(4)
    faltando = []
    for nome, paginas in indice:
        for p in paginas:
            if p not in com_dado:
                faltando.append(f"{nome} (p.{p})")
    if faltando:
        res.anota("ALERTA", 1, "Índice da capa lista seções sem dados extraídos: " + "; ".join(faltando))
    elif indice:
        res.anota("INFO", 1, "Índice da capa confere: todas as seções listadas tiveram dados extraídos")


# ------------------------------------------------------------------------------------
# Páginas escaneadas: 3 leituras de OCR independentes + votação
# ------------------------------------------------------------------------------------
def _ler_pagina_escaneada(page, n: int, res: Resultado) -> list:
    leituras, info = ler_palavras_ocr(page, n)
    res.anota("INFO", n, f"página sem texto (é uma imagem): OCR em {len(leituras)} leituras com pré-processamentos "
                         f"diferentes; inclinação corrigida em {info['inclinacao_graus']:+.1f}°; "
                         f"{len(info['faixas'])} faixa(s) de cabeçalho com texto branco lida(s) invertida(s)")
    saida = []
    for i, (nome, ws) in enumerate(leituras):
        if i == 0:
            _conferir_rodape(ws, n, res)
        topo = tabela.topo_primeira_tabela(ws)
        secao = tabela.titulo_da_pagina(ws, topo)
        regs, av = tabela.extrair_tabelas(ws, n, secao)
        if i == 0:
            for a in av:
                res.anota("INFO", n, a)
        saida.append((nome, regs))
    return saida


def _vocabulario(regs_nativos: list[Registro]) -> dict[str, str]:
    v = {normaliza(r.acabamento): r.acabamento for r in regs_nativos if r.acabamento}
    for h in _CABECALHOS_CONHECIDOS:
        v.setdefault(normaliza(h), h)
    return v


def _normalizar_rotulo(r: Registro, vocab: dict[str, str]) -> None:
    """Rótulo de variação lido por OCR ('Freyó') conferido com o vocabulário das páginas
    de texto ('Freijó'). Acento perdido é restaurado em silêncio; palavra diferente vai para revisão."""
    n = normaliza(r.acabamento)
    if not n:
        return
    if n in vocab:
        r.acabamento = vocab[n]
        return
    perto = difflib.get_close_matches(n, list(vocab), n=1, cutoff=0.7)
    if perto:
        r.motivos_revisao.append(
            f"rótulo '{r.acabamento}' (OCR) ajustado para '{vocab[perto[0]]}' pelo vocabulário das páginas de texto")
        r.acabamento = vocab[perto[0]]


def _votar(leituras: list, n: int, res: Resultado) -> list[Registro]:
    """Cada linha final é o valor mais votado entre as leituras. Se alguma divergir
    (preço ou texto), a linha continua com o valor da maioria, mas vai para revisão."""
    total = len(leituras)
    mapas = [{(r.codigo, normaliza(r.acabamento)): r for r in regs} for _, regs in leituras]
    chaves = list(dict.fromkeys(k for m in mapas for k in m))
    finais: list[Registro] = []
    for k in chaves:
        cands = [m[k] for m in mapas if k in m]
        votos = Counter((c.situacao_preco, c.preco) for c in cands)
        (sit, preco), n_val = votos.most_common(1)[0]
        base = next(c for c in cands if (c.situacao_preco, c.preco) == (sit, preco))
        r = copy.copy(base)
        r.observacoes, r.motivos_revisao = list(base.observacoes), list(base.motivos_revisao)
        r.leituras_total, r.leituras_concordantes = total, n_val
        r.confianca = round(statistics.mean(c.confianca for c in cands if (c.situacao_preco, c.preco) == (sit, preco)), 1)
        if len(cands) < total:
            r.motivos_revisao.append(f"linha encontrada em só {len(cands)} de {total} leituras de OCR")
        for campo in ("produto", "medidas", "configuracao"):
            vc = Counter(getattr(c, campo) for c in cands)
            valor, qtd = vc.most_common(1)[0]
            setattr(r, campo, valor)
            if qtd < len(cands):
                r.motivos_revisao.append(f"leituras de OCR divergem em '{campo}'")
        finais.append(r)
    res.anota("INFO", n, f"OCR: {len(finais)} linhas; "
                         f"{sum(1 for r in finais if r.leituras_concordantes == total)} com as {total} leituras concordando")
    return finais


def _resumo_no_log(res: Resultado) -> None:
    for a in res.ajustes:
        if a.tipo != "nao_interpretado" and a.aplicado:
            res.anota("INFO", 4, f"Errata aplicada ({a.tipo}): {a.codigo} {a.variacao}")
    com_preco = sum(1 for r in res.registros if r.preco is not None)
    rev = sum(1 for r in res.registros if r.motivos_revisao)
    res.anota("INFO", "-", f"{len(res.registros)} linhas (produto x variação); {com_preco} com preço; "
                           f"{len(res.registros) - com_preco} sem preço (— ou sob consulta); {rev} para revisão humana")
