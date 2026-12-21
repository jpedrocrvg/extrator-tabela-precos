"""Leitura de palavras com posição: texto nativo (pdfplumber) ou OCR (Tesseract).

Tudo que vem depois (tabelas, cartões, errata) trabalha com a mesma estrutura
`Palavra`, então o mesmo analisador serve para páginas digitais e escaneadas.
"""
from __future__ import annotations

import statistics
from typing import Iterable

import cv2
import numpy as np
import pytesseract
from pytesseract import Output

from .modelos import Palavra

# Estimativa de inclinação / faixas de cabeçalho / ruído -------------------------------
_ANGULO_MAX = 3.0          # graus pesquisados para cada lado
_FRACAO_ESCURA_FAIXA = 0.35
_ALTURA_MIN_FAIXA = 15     # px; abaixo disso é régua, não cabeçalho
_OCR_LANG = "por"


# ====================================================================================
# Texto nativo
# ====================================================================================
def pagina_tem_texto(page) -> bool:
    return len(page.extract_words()) > 0


def ler_palavras_nativas(page, numero: int) -> list[Palavra]:
    """Palavras do texto embutido no PDF, com fonte, tamanho e marca de 'riscado'."""
    brutas = page.extract_words(
        extra_attrs=["fontname", "size"], x_tolerance=1.5, y_tolerance=2, keep_blank_chars=False
    )
    tracos = [
        ln for ln in page.lines
        if abs(ln["bottom"] - ln["top"]) < 1.0          # linhas horizontais
    ]
    palavras: list[Palavra] = []
    for w in brutas:
        txt = w["text"].replace("(cid:127)", "•").strip()
        if not txt or set(txt) <= {"."}:                 # pontilhado de preenchimento (". . . .")
            continue
        fonte = w["fontname"]
        p = Palavra(
            texto=txt, x0=w["x0"], x1=w["x1"], top=w["top"], bottom=w["bottom"], pagina=numero,
            origem="pdf", conf=100.0, tamanho=float(w["size"]),
            negrito="Bold" in fonte, italico=("Oblique" in fonte or "Italic" in fonte),
        )
        # riscado = existe um traço horizontal cruzando o meio da palavra, cobrindo-a
        for ln in tracos:
            if (abs(ln["top"] - p.cy) <= 0.35 * p.altura
                    and ln["x0"] <= p.x0 + 1.0 and ln["x1"] >= p.x1 - 1.0):
                p.riscada = True
                break
        palavras.append(p)
    return palavras


# ====================================================================================
# OCR
# ====================================================================================
def _imagem_da_pagina(page) -> np.ndarray:
    """Imagem em tons de cinza da página escaneada (usa a imagem embutida, sem reamostrar)."""
    try:
        data = page.images[0]["stream"].get_data()
        img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_GRAYSCALE)
        if img is not None:
            return img
    except Exception:
        pass
    pil = page.to_image(resolution=150).original.convert("L")   # plano B: renderiza a página
    return np.array(pil)


def _estimar_inclinacao(gray: np.ndarray) -> float:
    """Ângulo (graus) que maximiza a nitidez do perfil horizontal de tinta."""
    pequeno = cv2.resize(gray, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
    tinta = (pequeno < 140).astype(np.uint8) * 255
    h, w = tinta.shape
    melhor, melhor_score = 0.0, -1.0
    for a in np.arange(-_ANGULO_MAX, _ANGULO_MAX + 0.01, 0.1):
        m = cv2.getRotationMatrix2D((w / 2, h / 2), float(a), 1.0)
        r = cv2.warpAffine(tinta, m, (w, h), flags=cv2.INTER_NEAREST, borderValue=0)
        score = float(np.var(np.diff(r.sum(axis=1).astype(np.float64))))
        if score > melhor_score:
            melhor, melhor_score = float(a), score
    return melhor


def _endireitar(gray: np.ndarray) -> tuple[np.ndarray, float]:
    ang = _estimar_inclinacao(gray)
    h, w = gray.shape
    m = cv2.getRotationMatrix2D((w / 2, h / 2), ang, 1.0)
    return cv2.warpAffine(gray, m, (w, h), flags=cv2.INTER_CUBIC, borderValue=255), ang


def _faixas_escuras(gray: np.ndarray) -> list[tuple[int, int]]:
    """Faixas horizontais escuras largas (cabeçalhos de tabela com texto branco)."""
    frac = (gray < 90).mean(axis=1)
    linhas = np.where(frac > _FRACAO_ESCURA_FAIXA)[0]
    faixas, ini, ant = [], None, None
    for r in linhas:
        if ini is None:
            ini = ant = int(r)
        elif r - ant > 3:
            faixas.append((ini, ant)); ini = ant = int(r)
        else:
            ant = int(r)
    if ini is not None:
        faixas.append((ini, ant))
    return [(a, b) for a, b in faixas if b - a >= _ALTURA_MIN_FAIXA]


def _remove_graos(gray: np.ndarray, area_max: int = 2) -> np.ndarray:
    """Remove só pontinhos de 1-2 px. Atenção: ponto de milhar/decimal tem ~3-6 px e NÃO pode sumir."""
    bw = (gray < 150).astype(np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(bw, connectivity=8)
    manter = np.zeros(n, bool)
    manter[1:] = st[1:, cv2.CC_STAT_AREA] > area_max
    out = np.full_like(gray, 255)
    m = manter[lab]
    out[m] = gray[m]
    return out


def _variantes_corpo(corpo: np.ndarray) -> list[tuple[str, np.ndarray, int]]:
    """Três pré-processamentos distintos => três leituras independentes para votação."""
    return [
        ("mediana3_x2", cv2.medianBlur(corpo, 3), 2),
        ("sem_graos_x2", _remove_graos(corpo), 2),
        ("mediana3_x3", cv2.medianBlur(corpo, 3), 3),
    ]


def _ocr_palavras(gray: np.ndarray, escala: int, pagina: int, psm: int, y_off: int = 0) -> list[Palavra]:
    g = cv2.resize(gray, None, fx=escala, fy=escala, interpolation=cv2.INTER_CUBIC)
    d = pytesseract.image_to_data(g, lang=_OCR_LANG, config=f"--psm {psm}", output_type=Output.DICT)
    out: list[Palavra] = []
    for i, t in enumerate(d["text"]):
        t = t.strip()
        conf = float(d["conf"][i])
        if not t or conf < 0 or set(t) <= set("|_~`'’‘.,:;"):
            continue
        out.append(Palavra(
            texto=t, x0=d["left"][i] / escala, x1=(d["left"][i] + d["width"][i]) / escala,
            top=d["top"][i] / escala + y_off, bottom=(d["top"][i] + d["height"][i]) / escala + y_off,
            pagina=pagina, origem="ocr", conf=conf,
        ))
    return out


def ler_palavras_ocr(page, numero: int) -> tuple[list[tuple[str, list[Palavra]]], dict]:
    """Lê uma página escaneada. Devolve [(nome_da_leitura, palavras)] e metadados."""
    cinza = _imagem_da_pagina(page)
    reta, angulo = _endireitar(cinza)
    faixas = _faixas_escuras(reta)

    # Cabeçalhos (texto branco sobre faixa preta): recorta, inverte e lê uma vez só.
    cab: list[Palavra] = []
    corpo = reta.copy()
    for (y0, y1) in faixas:
        a, b = max(0, y0 - 4), min(reta.shape[0], y1 + 5)
        cab += _ocr_palavras(cv2.bitwise_not(reta[a:b, :]), 2, numero, psm=7, y_off=a)
        corpo[max(0, y0 - 2): y1 + 3, :] = 255            # apaga a faixa do corpo

    leituras = []
    for nome, img, esc in _variantes_corpo(corpo):
        palavras = _ocr_palavras(img, esc, numero, psm=6) + cab
        leituras.append((nome, palavras))
    return leituras, {"inclinacao_graus": angulo, "faixas": faixas, "tamanho": cinza.shape}


# ====================================================================================
# Utilitários
# ====================================================================================
def agrupar_linhas(palavras: Iterable[Palavra], tolerancia: float | None = None) -> list[list[Palavra]]:
    """Agrupa palavras em linhas pelo centro vertical. Cada linha vem ordenada por x."""
    ps = sorted(palavras, key=lambda p: (p.cy, p.x0))
    if not ps:
        return []
    h = statistics.median(p.altura for p in ps)
    tol = tolerancia if tolerancia is not None else 0.45 * h
    linhas: list[list[Palavra]] = [[ps[0]]]
    for p in ps[1:]:
        centro = statistics.mean(q.cy for q in linhas[-1])
        if abs(p.cy - centro) <= tol:
            linhas[-1].append(p)
        else:
            linhas.append([p])
    return [sorted(l, key=lambda p: p.x0) for l in linhas]


def juntar_celulas(linha: list[Palavra], fator_gap: float = 1.0) -> list[list[Palavra]]:
    """Junta palavras vizinhas da mesma linha em 'células' (ex.: 'Grade' + '1', 'sob' + 'consulta')."""
    if not linha:
        return []
    h = statistics.median(p.altura for p in linha)
    celulas = [[linha[0]]]
    for p in linha[1:]:
        if p.x0 - celulas[-1][-1].x1 < fator_gap * h:
            celulas[-1].append(p)
        else:
            celulas.append([p])
    return celulas


def texto_de(palavras: Iterable[Palavra]) -> str:
    return " ".join(p.texto for p in palavras)
