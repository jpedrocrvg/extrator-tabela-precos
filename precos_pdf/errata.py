"""'Correções desta edição': texto livre -> ajustes estruturados -> aplicação sobre os registros.

As três frases do exemplo são interpretadas por padrões (regex). Qualquer frase que NÃO
case com um padrão vira um ajuste 'nao_interpretado' e é enviada para revisão humana:
é aqui que, em produção, entraria um LLM para interpretar frases novas.
"""
from __future__ import annotations

import re
from datetime import datetime

from .leitores import agrupar_linhas, texto_de
from .modelos import Ajuste, Palavra, Registro
from .precos import fmt_brl, ler_preco, normaliza

_COD = r"[A-Z]{2,4}-\d{2,3}"
_DATA = r"(\d{2}/\d{2}/\d{4})"
_VALOR = r"R\$\s*(\d{1,3}(?:\.\d{3})*,\d{2})"

PADROES = [
    # "... (CAM-01), couro: R$ 7.940,00. O valor impresso ... está errado."
    ("preco_corrigido", re.compile(rf"\(({_COD})\)\s*,\s*([^:]+?):\s*{_VALOR}", re.I)),
    # "... em Travertino (QUA-45) sai de linha em 31/03/2027."
    ("fim_de_linha", re.compile(rf"\bem\s+([^()]+?)\s*\(({_COD})\)\s+sai de linha em\s+{_DATA}", re.I)),
    # "... em Freijó (ALE-65): depois de 31/01/2027, volta a valer R$ 1.650,00."
    ("reversao_promocao", re.compile(rf"\bem\s+([^()]+?)\s*\(({_COD})\)\s*:\s*depois de\s+{_DATA},?\s*volta a valer\s+{_VALOR}", re.I)),
]


def _d(s: str):
    return datetime.strptime(s, "%d/%m/%Y").date()


def achar_bullets(palavras: list[Palavra]) -> list[str]:
    """Itens da caixa 'Correções desta edição' (linhas abaixo do título, até o vazio seguinte)."""
    linhas = agrupar_linhas(palavras)
    for i, l in enumerate(linhas):
        t = normaliza(texto_de(l))
        if t.startswith("correcoes desta edicao"):
            h = max(p.altura for p in l)
            itens: list[str] = []
            ant = l
            for nxt in linhas[i + 1:]:
                if min(p.top for p in nxt) - max(p.bottom for p in ant) > 1.6 * h:
                    break
                txt = texto_de(nxt)
                if txt.startswith("•"):
                    itens.append(txt.lstrip("• ").strip())
                elif itens:
                    itens[-1] += " " + txt
                ant = nxt
            return itens
    return []


def interpretar(frase: str) -> Ajuste:
    for tipo, rx in PADROES:
        m = rx.search(frase)
        if not m:
            continue
        g = m.groups()
        if tipo == "preco_corrigido":
            return Ajuste(tipo, frase, codigo=g[0], variacao=g[1].strip(), valor=ler_preco(g[2]).valor)
        if tipo == "fim_de_linha":
            return Ajuste(tipo, frase, codigo=g[1], variacao=g[0].strip(), data=_d(g[2]))
        return Ajuste(tipo, frase, codigo=g[1], variacao=g[0].strip(), data=_d(g[2]), valor=ler_preco(g[3]).valor)
    return Ajuste("nao_interpretado", frase)


def _casa(reg: Registro, aj: Ajuste) -> bool:
    if reg.codigo != aj.codigo:
        return False
    a, v = normaliza(reg.acabamento), normaliza(aj.variacao)
    return a == v or v in a.split(", ") or v in a.split()


def aplicar(registros: list[Registro], ajustes: list[Ajuste], anota) -> None:
    """Aplica a errata sobre os registros. Tudo que não casar vai para o log e para revisão."""
    for aj in ajustes:
        if aj.tipo == "nao_interpretado":
            anota("ALERTA", 4, f"Frase da errata não interpretada (revisão humana): '{aj.texto}'")
            continue
        alvo = [r for r in registros if _casa(r, aj)]
        if len(alvo) != 1:
            anota("ALERTA", 4, f"Errata sem correspondência única ({len(alvo)} linhas) para {aj.codigo}/{aj.variacao}: '{aj.texto}'")
            for r in alvo:
                r.motivos_revisao.append(f"errata ambígua: '{aj.texto}'")
            continue
        r = alvo[0]
        aj.aplicado = True
        if aj.tipo == "preco_corrigido":
            r.preco_impresso = r.preco
            r.preco = aj.valor
            r.situacao_preco = "valor"
            r.status = "Corrigido pela errata"
            r.observacoes.append(f"Errata (p.4): valor impresso {fmt_brl(r.preco_impresso)} está errado; vale {fmt_brl(aj.valor)}")
        elif aj.tipo == "fim_de_linha":
            r.fim_de_linha_em = aj.data
            r.observacoes.append(f"Errata (p.4): sai de linha em {aj.data:%d/%m/%Y}; pedidos aceitos até essa data")
        elif aj.tipo == "reversao_promocao":
            r.preco_apos_validade = aj.valor
            if r.valido_ate and r.valido_ate != aj.data:
                r.motivos_revisao.append(
                    f"data da promoção diverge: nota do cartão {r.valido_ate:%d/%m/%Y} x errata {aj.data:%d/%m/%Y}")
            r.valido_ate = r.valido_ate or aj.data
            if r.preco_riscado is not None and r.preco_riscado != aj.valor:
                r.motivos_revisao.append(
                    f"preço pós-promoção da errata ({fmt_brl(aj.valor)}) difere do valor riscado ({fmt_brl(r.preco_riscado)})")
            else:
                r.observacoes.append(
                    f"Errata (p.4): após {aj.data:%d/%m/%Y} volta a {fmt_brl(aj.valor)} (confere com o preço riscado e com a nota do cartão)")
