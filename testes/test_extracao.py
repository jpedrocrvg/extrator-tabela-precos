"""Teste de aceitação contra um GABARITO digitado à mão a partir da leitura do PDF (olhando as páginas),
independente do código de extração. Se o parser errar coluna, linha, vírgula ou ignorar uma errata, falha aqui.

Rodar:  python -m pytest -q testes
"""
import os
import sys
from datetime import date
from decimal import Decimal as D

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from precos_pdf.pipeline import processar  # noqa: E402

PDF = os.environ.get("PDF_EXEMPLO", os.path.join(os.path.dirname(__file__), "..", "exemplo", "tabela_exemplo.pdf"))
N = None  # sem preço

# Estofados: Grade 1, Grade 2, Grade 3, Grade 4, Couro (valores como IMPRESSOS; a errata é testada à parte)
GRADES = ["Grade 1", "Grade 2", "Grade 3", "Grade 4", "Couro"]
ESTOFADOS = {
    "JAT-01": (9870, 10540, 11620, 12380, 15900),
    "JAT-02": (12950, 1389, 15210, 16240, 20850),
    "JAT-03": (17480, 18750, 20530, 21920, 28140),
    "CAM-01": (4290, 4580, 5040, N, 7940),            # couro: 7.940 pela errata (impresso 7.490)
    "ING-01": (3690, 3940, 4340, 4630, 5950),
    "ING-02": (3150, 3360, 3700, 3950, 5080),
    "ARO-01": (6120, 6540, 7200, 7690, 9880),
    "IPE-01": (5980, 6390, 7040, 7510, N),            # couro: sob consulta
    "IPE-02": (4870, 5200, 5730, 6110, 7860),
    "IPE-03": (6640, 7090, 7810, 8340, 10720),
    "IPE-04": (2380, 2540, 2800, 2990, 3840),
    "PER-01": (8640, 9230, 10170, 10860, 13960),
    "PER-02": (10980, 11730, 12920, 13800, 17730),
    "SEI-01": (1240, 1320, 1460, 1560, 2010),
    "SEI-02": (1690, 1800, 1990, 2120, 2730),
    "JUC-01": (5290, 5640, 6180, N, 7350),            # página escaneada; grade 4 = "—"
}
OUTROS = {  # (código, variação) -> preço
    ("BAS-180", "Freijó"): 6850, ("BAS-180", "Nogueira"): 7320, ("BAS-180", "Laca off-white"): 6240,
    ("BAS-220", "Freijó"): 8190, ("BAS-220", "Nogueira"): 8760, ("BAS-220", "Laca off-white"): 7450,
    ("SAL-01", "Freijó, tecido Grade 1"): 1890, ("SAL-01", "Freijó, tecido Grade 2"): 2040,
    ("SAL-01", "Freijó, couro"): 2380, ("SAL-01", "Nogueira, tecido Grade 1"): 1990,
    ("SAL-01", "Nogueira, tecido Grade 2"): 2140, ("SAL-01", "Nogueira, couro"): 2480,
    ("QUA-45", "Mármore branco"): 2480, ("QUA-45", "Mármore Marquina"): 2690, ("QUA-45", "Travertino"): 2350,
    ("ALE-65", "Freijó"): 1390, ("ALE-65", "Preto fosco"): 1480,
    ("ALE-75", "Freijó"): 1720, ("ALE-75", "Preto fosco"): 1560,
    ("ARD-160", "Freijó"): 5980, ("ARD-160", "Nogueira"): 6420, ("ARD-160", "Laca colorida"): N,
    ("CAL-01", "Freijó"): 3780, ("CAL-01", "Travertino"): 4250,        # página escaneada
}
GABARITO = {(c, g): v for c, vs in ESTOFADOS.items() for g, v in zip(GRADES, vs)}
GABARITO.update(OUTROS)


@pytest.fixture(scope="module")
def res():
    return processar(PDF)


@pytest.fixture(scope="module")
def por_chave(res):
    return {(r.codigo, r.acabamento): r for r in res.registros}


def test_nenhuma_linha_some_nem_sobra(res, por_chave):
    assert len(res.registros) == len(GABARITO) == 104
    assert set(por_chave) == set(GABARITO)


@pytest.mark.parametrize("chave", sorted(GABARITO))
def test_preco_confere_com_gabarito(por_chave, chave):
    esperado = GABARITO[chave]
    r = por_chave[chave]
    if esperado is None:
        assert r.preco is None, f"{chave}: não deveria ter preço, veio {r.preco}"
        assert r.situacao_preco in ("indisponivel", "sob_consulta")
    else:
        assert r.preco == D(esperado), f"{chave}: esperado {esperado}, veio {r.preco}"


def test_sem_preco_nao_vira_zero(res):
    sem = [r for r in res.registros if r.preco is None]
    assert len(sem) == 4
    assert {r.situacao_preco for r in sem} == {"indisponivel", "sob_consulta"}


def test_errata_corrige_poltrona_cambara(por_chave):
    r = por_chave[("CAM-01", "Couro")]
    assert r.preco == D("7940.00") and r.preco_impresso == D("7490.00")
    assert r.status == "Corrigido pela errata"


def test_errata_fim_de_linha_travertino(por_chave):
    r = por_chave[("QUA-45", "Travertino")]
    assert r.fim_de_linha_em == date(2027, 3, 31)
    assert r.preco == D("2350.00")          # "R$ 2.350" sem centavos


def test_promocao_banqueta_alecrim(por_chave):
    r = por_chave[("ALE-65", "Freijó")]
    assert r.preco == D("1390.00") and r.preco_riscado == D("1650.00")
    assert r.valido_ate == date(2027, 1, 31) and r.preco_apos_validade == D("1650.00")
    outro = por_chave[("ALE-75", "Freijó")]          # mesma madeira, outro código: sem promoção
    assert outro.valido_ate is None and outro.preco == D("1720.00")


def test_preco_suspeito_vai_para_revisao_sem_ser_corrigido(res, por_chave):
    r = por_chave[("JAT-02", "Grade 2")]
    assert r.preco == D("1389.00")                    # mantém o valor impresso
    assert r.status == "A REVISAR" and "13.890,00" in " ".join(r.motivos_revisao)
    assert [x.codigo for x in res.registros if x.motivos_revisao] == ["JAT-02"]


def test_pagina_escaneada_lida_por_ocr_com_3_leituras_concordantes(res):
    ocr = [r for r in res.registros if r.fonte.startswith("OCR")]
    assert len(ocr) == 7 and {r.pagina for r in ocr} == {5}
    assert all(r.leituras_concordantes == r.leituras_total == 3 for r in ocr)


def test_produto_continua_na_pagina_seguinte(por_chave):
    assert por_chave[("IPE-03", "Grade 1")].produto == "Sofá Ipê"      # nome está só na pág. 2
    assert por_chave[("JAT-03", "Couro")].produto == "Sofá Jatobá"


def test_metadados_da_capa(res):
    assert (res.fornecedor, res.tabela_numero, res.substitui) == ("Oficina Modelo Móveis", "27", "26")
    assert res.vigencia == date(2027, 1, 4)
    assert res.graus["Grade 3"] == "Veludo"


def test_todas_as_frases_da_errata_foram_interpretadas_e_aplicadas(res):
    assert len(res.ajustes) == 3
    assert all(a.tipo != "nao_interpretado" and a.aplicado for a in res.ajustes)
