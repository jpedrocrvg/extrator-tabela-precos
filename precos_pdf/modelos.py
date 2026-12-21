"""Estruturas de dados compartilhadas."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Optional


@dataclass
class Palavra:
    """Uma palavra lida do PDF (texto nativo) ou do OCR, com posição na página."""
    texto: str
    x0: float
    x1: float
    top: float
    bottom: float
    pagina: int
    origem: str = "pdf"        # "pdf" | "ocr"
    conf: float = 100.0        # confiança 0-100 (texto nativo = 100)
    tamanho: float = 0.0       # tamanho da fonte (só texto nativo)
    negrito: bool = False
    italico: bool = False
    riscada: bool = False      # há um traço horizontal sobre a palavra

    @property
    def altura(self) -> float:
        return self.bottom - self.top

    @property
    def cy(self) -> float:
        return (self.top + self.bottom) / 2


@dataclass
class Registro:
    """Uma linha da planilha final: um produto, uma variação e um preço."""
    pagina: int
    secao: str = ""
    codigo: str = ""
    produto: str = ""
    descricao: str = ""
    configuracao: str = ""
    medidas: str = ""
    acabamento: str = ""
    preco: Optional[Decimal] = None
    situacao_preco: str = "valor"        # valor | indisponivel | sob_consulta | invalido
    texto_original: str = ""             # exatamente como aparece no PDF
    preco_impresso: Optional[Decimal] = None   # preenchido quando a errata corrige o valor
    preco_riscado: Optional[Decimal] = None    # valor "de" (riscado) no PDF
    valido_ate: Optional[date] = None
    preco_apos_validade: Optional[Decimal] = None
    fim_de_linha_em: Optional[date] = None
    fonte: str = "texto do PDF"          # "texto do PDF" | "OCR (página escaneada)"
    confianca: float = 100.0
    leituras_concordantes: int = 1       # em OCR: quantas leituras independentes deram o mesmo valor
    leituras_total: int = 1
    status: str = "OK"
    observacoes: list = field(default_factory=list)
    motivos_revisao: list = field(default_factory=list)

    @property
    def variacao(self) -> str:
        """Texto da variação: configuração/medida + acabamento (tecido, madeira, pedra...)."""
        partes = [p for p in (self.configuracao, self.acabamento) if p]
        return " · ".join(partes)

    @property
    def chave(self) -> tuple:
        return (self.codigo, self.acabamento)


@dataclass
class Ajuste:
    """Um item da errata, já interpretado."""
    tipo: str                    # preco_corrigido | fim_de_linha | reversao_promocao | nao_interpretado
    texto: str                   # frase original
    codigo: str = ""
    variacao: str = ""
    data: Optional[date] = None
    valor: Optional[Decimal] = None
    aplicado: bool = False


@dataclass
class Resultado:
    arquivo: str = ""
    fornecedor: str = ""
    tabela_numero: str = ""
    vigencia: Optional[date] = None
    substitui: str = ""
    registros: list = field(default_factory=list)
    ajustes: list = field(default_factory=list)
    condicoes: list = field(default_factory=list)   # [(numero, texto, parametro)]
    graus: dict = field(default_factory=dict)       # "Grade 1" -> "Linho misto e algodão"
    log: list = field(default_factory=list)         # [(nivel, pagina, mensagem)]
    paginas: int = 0
    paginas_ocr: list = field(default_factory=list)

    def anota(self, nivel: str, pagina, msg: str):
        self.log.append((nivel, pagina, msg))
