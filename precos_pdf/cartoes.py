"""Cartões de produto (página 4 do exemplo): título, 'CÓDIGO · medida' e linhas 'variação ..... R$ preço'.

Detalhes tratados:
  * preço promocional: o valor antigo vem riscado (traço desenhado sobre o texto) e o novo em negrito;
  * asterisco no rótulo ('Freijó*') remete a uma nota no rodapé do cartão ('* Promoção válida até ...');
  * 'sob consulta' no lugar do preço; preço sem centavos ('R$ 2.350').
"""
from __future__ import annotations

import re
from datetime import datetime

from .leitores import agrupar_linhas, texto_de
from .modelos import Palavra, Registro
from .precos import ler_preco, parece_preco, normaliza_medidas

_SKU_RE = re.compile(r"^([A-Z]{2,4}-\d{2,3})\s*[·•]\s*(.+)$")
_MEDIDA_RE = re.compile(r"^(?:Ø\s*)?\d+(?:[.,]\d+)?(?:\s*[×xX]\s*\d+(?:[.,]\d+)?)*\s*cm$")
_DATA_RE = re.compile(r"(\d{2})/(\d{2})/(\d{4})")


def _data(texto: str):
    m = _DATA_RE.search(texto)
    return datetime(int(m[3]), int(m[2]), int(m[1])).date() if m else None


def achar_cartoes(page) -> list[tuple[float, float, float, float]]:
    """Retângulos só com contorno (sem preenchimento) e tamanho de cartão."""
    caixas = []
    for r in page.rects:
        if r.get("stroke") and not r.get("fill") and (r["x1"] - r["x0"]) > 150 and (r["bottom"] - r["top"]) > 60:
            caixas.append((r["x0"], r["top"], r["x1"], r["bottom"]))
    return sorted(caixas, key=lambda b: (round(b[0]), b[1]))


def _tokens_de_preco(linha: list[Palavra]):
    """Separa a linha em (rótulo, [(texto, palavras)...]) — um token por preço, sem fundir vizinhos."""
    rotulo: list[Palavra] = []
    tokens: list[tuple[str, list[Palavra]]] = []
    i = 0
    while i < len(linha):
        w = linha[i]
        if w.texto == "R$" and i + 1 < len(linha):
            tokens.append((f"R$ {linha[i + 1].texto}", [w, linha[i + 1]])); i += 2
        elif w.texto.lower() == "sob" and i + 1 < len(linha) and linha[i + 1].texto.lower() == "consulta":
            tokens.append(("sob consulta", [w, linha[i + 1]])); i += 2
        elif parece_preco(w.texto) and tokens == [] and i > 0 and rotulo:
            tokens.append((w.texto, [w])); i += 1
        else:
            (rotulo if not tokens else []).append(w); i += 1
    return rotulo, tokens


def extrair_cartoes(page, palavras: list[Palavra], pagina: int, secao: str = ""):
    registros: list[Registro] = []
    avisos: list[str] = []
    for (x0, top, x1, bottom) in achar_cartoes(page):
        dentro = [p for p in palavras if p.x0 >= x0 - 1 and p.x1 <= x1 + 1 and p.top >= top - 1 and p.bottom <= bottom + 1]
        linhas = agrupar_linhas(dentro)
        if not linhas:
            continue
        titulo = texto_de(linhas[0])
        descricao: list[str] = []
        notas: dict[str, str] = {}
        sku = sub = None
        pendentes: list[tuple[Registro, str]] = []           # registros aguardando a nota do asterisco
        for linha in linhas[1:]:
            txt = texto_de(linha)
            m = _SKU_RE.match(txt)
            if m:
                sku, sub = m.group(1), m.group(2).strip()
                continue
            if txt.startswith("*"):
                notas[txt[0]] = txt[1:].strip()
                continue
            rotulo_ws, tokens = _tokens_de_preco(linha)
            if sku is None:
                descricao.append(txt)
                continue
            if not tokens:
                avisos.append(f"{titulo}: linha sem preço ignorada: '{txt[:50]}'")
                continue
            rotulo = texto_de(rotulo_ws).strip()
            marcador = ""
            if rotulo.endswith("*"):
                marcador, rotulo = "*", rotulo[:-1].strip()
            reg = Registro(pagina=pagina, secao=secao, codigo=sku, produto=titulo,
                           configuracao=sub, medidas=normaliza_medidas(re.sub(r"\s*cm$", "", sub)) if _MEDIDA_RE.match(sub) else "",
                           acabamento=rotulo)
            validos = [(t, ws) for t, ws in tokens if not any(w.riscada for w in ws)]
            riscados = [(t, ws) for t, ws in tokens if any(w.riscada for w in ws)]
            if len(validos) != 1:
                reg.situacao_preco = "invalido"
                reg.texto_original = " | ".join(t for t, _ in tokens)
                reg.motivos_revisao.append("linha com mais de um preço vigente (ambíguo)" if validos else "nenhum preço vigente na linha")
            else:
                lido = ler_preco(validos[0][0])
                reg.preco, reg.situacao_preco, reg.texto_original = lido.valor, lido.situacao, lido.texto
                if lido.sem_centavos:
                    reg.observacoes.append("preço impresso sem centavos ('R$ 2.350'); lido como R$ 2.350,00")
                if lido.situacao == "invalido":
                    reg.motivos_revisao.append(f"formato de preço não reconhecido: '{validos[0][0]}'")
            if riscados:
                reg.preco_riscado = ler_preco(riscados[0][0]).valor
                reg.observacoes.append("preço antigo riscado no PDF; vale o preço em destaque")
            if marcador:
                pendentes.append((reg, marcador))
            registros.append(reg)
        for reg, marcador in pendentes:                       # liga o asterisco à nota do cartão
            nota = notas.get(marcador)
            if nota:
                reg.observacoes.append(f"nota {marcador}: {nota}")
                reg.valido_ate = _data(nota)
            else:
                reg.motivos_revisao.append(f"asterisco '{marcador}' sem nota correspondente no cartão")
        for r in registros:
            if r.produto == titulo:
                r.descricao = " ".join(descricao)
    return registros, avisos
