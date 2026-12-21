"""Interpretação de preços no formato brasileiro e utilitários de texto."""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from decimal import Decimal
from typing import Optional

TRACOS = {"—", "–", "-", "−", "‒"}
_NUM_BR = re.compile(r"^\d{1,3}(?:\.\d{3})*(?:,\d{2})?$|^\d+,\d{2}$")
_NUM_BR_FORTE = re.compile(r"^\d{1,3}(?:\.\d{3})+(?:,\d{2})?$|^\d+,\d{2}$")   # tem milhar ou centavos


@dataclass
class PrecoLido:
    valor: Optional[Decimal]
    situacao: str            # valor | indisponivel | sob_consulta | invalido
    sem_centavos: bool = False
    texto: str = ""


def sem_acentos(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def normaliza(s: str) -> str:
    """Minúsculas, sem acentos, só letras/números/espaços — para comparar rótulos."""
    s = sem_acentos(s).lower()
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def parece_preco(texto: str) -> bool:
    """Texto que tem 'cara' de célula de preço (número BR, traço ou 'sob consulta')."""
    t = texto.replace("R$", "").strip()
    if t in TRACOS or normaliza(t) == "sob consulta":
        return True
    return bool(_NUM_BR_FORTE.match(t))


def ler_preco(texto: str) -> PrecoLido:
    """'R$ 1.389,00' -> Decimal('1389.00'); '—' -> indisponível; 'sob consulta' -> sem valor.

    Nada é 'adivinhado': formato fora do padrão vira situacao='invalido' (vai para revisão).
    """
    bruto = texto.strip()
    t = bruto.replace("R$", "").strip()
    if t in TRACOS:
        return PrecoLido(None, "indisponivel", texto=bruto)
    if normaliza(t) == "sob consulta":
        return PrecoLido(None, "sob_consulta", texto=bruto)
    if _NUM_BR.match(t):
        return PrecoLido(Decimal(t.replace(".", "").replace(",", ".")), "valor",
                         sem_centavos="," not in t, texto=bruto)
    return PrecoLido(None, "invalido", texto=bruto)


def fmt_brl(valor: Optional[Decimal]) -> str:
    if valor is None:
        return "—"
    s = f"{valor:,.2f}"
    return "R$ " + s.replace(",", "X").replace(".", ",").replace("X", ".")


def normaliza_medidas(texto: str) -> str:
    """'80 x 85 x 90' (OCR) e '80 × 85 × 90' (PDF) viram o mesmo texto."""
    t = re.sub(r"(?<=\d)\s*[xX×]\s*(?=[\dØ])", " × ", texto)
    return re.sub(r"\s+", " ", t).strip()
