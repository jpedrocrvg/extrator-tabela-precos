"""Regras de consistência. Nada é corrigido em silêncio: o que for suspeito é marcado
para revisão humana, com o motivo escrito, mantendo o valor exatamente como veio do PDF."""
from __future__ import annotations

import statistics
from collections import defaultdict
from decimal import Decimal

from .modelos import Registro
from .precos import fmt_brl

ORDEM_GRADES = ["Grade 1", "Grade 2", "Grade 3", "Grade 4", "Couro"]
LIMITE_MAGNITUDE = Decimal(3)        # preço > 3x ou < 1/3 da mediana do produto = fora de padrão
CONFIANCA_MINIMA_OCR = 75.0


def validar(registros: list[Registro], anota) -> None:
    _duplicados(registros, anota)
    por_codigo: dict[str, list[Registro]] = defaultdict(list)
    for r in registros:
        por_codigo[r.codigo].append(r)
    for codigo, grupo in por_codigo.items():
        _fora_de_padrao(grupo)
    for r in registros:
        _individual(r)
        r.status = definir_status(r)


def _duplicados(registros, anota):
    vistos: dict[tuple, Registro] = {}
    for r in registros:
        k = (r.codigo, r.acabamento.lower(), r.configuracao.lower())
        if k in vistos:
            for x in (r, vistos[k]):
                x.motivos_revisao.append("linha duplicada (mesmo código e variação)")
            anota("ALERTA", r.pagina, f"Linha duplicada: {r.codigo} / {r.acabamento}")
        vistos[k] = r


def _fora_de_padrao(grupo: list[Registro]):
    com_preco = [r for r in grupo if r.preco is not None and r.preco > 0]
    if len(com_preco) < 3:
        return
    mediana = statistics.median(r.preco for r in com_preco)
    em_grades = all(r.acabamento in ORDEM_GRADES for r in grupo)
    anterior = None                       # último preço coerente (só para tabelas de grades)
    ordenados = sorted(com_preco, key=lambda r: ORDEM_GRADES.index(r.acabamento)) if em_grades else com_preco
    for i, r in enumerate(ordenados):
        menor_que_anterior = em_grades and anterior is not None and r.preco < anterior.preco
        longe_da_mediana = r.preco < mediana / LIMITE_MAGNITUDE or r.preco > mediana * LIMITE_MAGNITUDE
        if menor_que_anterior or longe_da_mediana:
            partes = []
            if menor_que_anterior:
                partes.append(f"{r.acabamento} ({fmt_brl(r.preco)}) é menor que {anterior.acabamento} "
                              f"({fmt_brl(anterior.preco)}); a sequência esperada é crescente")
            if longe_da_mediana:
                fator = (mediana / r.preco) if r.preco < mediana else (r.preco / mediana)
                sentido = "abaixo" if r.preco < mediana else "acima"
                partes.append(f"o valor está {fator:.0f}x {sentido} da mediana do produto ({fmt_brl(mediana)})")
            texto = "; ".join(partes)
            sug = _sugestao(r, ordenados, i) if em_grades else None
            if sug:
                texto += f". Possível erro de digitação: {fmt_brl(sug)} encaixaria na sequência"
            r.motivos_revisao.append(texto)
        else:
            anterior = r


def _sugestao(r: Registro, ordenados: list[Registro], i: int):
    """Se multiplicar por 10 ou 100 encaixa entre os vizinhos, é provável erro de dígito/vírgula."""
    ant = next((x.preco for x in reversed(ordenados[:i]) if x.preco), None)
    prox = next((x.preco for x in ordenados[i + 1:] if x.preco), None)
    for f in (10, 100):
        cand = r.preco * f
        if (ant is None or cand > ant) and (prox is None or cand < prox):
            return cand
    return None


def _individual(r: Registro):
    if not r.produto:
        r.motivos_revisao.append("nome do produto não identificado")
    if not r.codigo:
        r.motivos_revisao.append("código do produto não identificado")
    if r.preco is not None and r.preco <= 0:
        r.motivos_revisao.append("preço menor ou igual a zero")
    if r.fonte.startswith("OCR"):
        if r.situacao_preco == "valor" and r.confianca < CONFIANCA_MINIMA_OCR:
            r.motivos_revisao.append(f"confiança do OCR baixa ({r.confianca:.0f}%)")
        if r.leituras_concordantes < r.leituras_total:
            r.motivos_revisao.append(
                f"leituras de OCR divergem ({r.leituras_concordantes} de {r.leituras_total} concordam)")
    if r.situacao_preco == "invalido" and not r.motivos_revisao:
        r.motivos_revisao.append("preço ilegível")
    # remove repetições mantendo a ordem
    r.motivos_revisao = list(dict.fromkeys(r.motivos_revisao))


def definir_status(r: Registro) -> str:
    if r.motivos_revisao:
        return "A REVISAR"
    if r.situacao_preco == "indisponivel":
        return "Indisponível (—)"
    if r.situacao_preco == "sob_consulta":
        return "Sob consulta"
    if r.preco_impresso is not None:
        return "Corrigido pela errata"
    if r.valido_ate and r.preco_apos_validade is not None:
        return f"Promoção até {r.valido_ate:%d/%m/%Y}"
    if r.fim_de_linha_em:
        return f"Fim de linha em {r.fim_de_linha_em:%d/%m/%Y}"
    return "OK"
