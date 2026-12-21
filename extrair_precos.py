#!/usr/bin/env python3
"""Lê o PDF de tabela de preços de um fornecedor e gera a planilha (produto, variação, preço).

Uso:
    python extrair_precos.py tabela.pdf -o saida/precos_extraidos.xlsx
"""
import argparse
import os
import sys

from precos_pdf.pipeline import processar
from precos_pdf.planilha import gerar_xlsx


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pdf", help="caminho do PDF de entrada")
    ap.add_argument("-o", "--saida", default="saida/precos_extraidos.xlsx", help="planilha .xlsx de saída")
    args = ap.parse_args()

    os.makedirs(os.path.dirname(os.path.abspath(args.saida)), exist_ok=True)
    res = processar(args.pdf)
    gerar_xlsx(res, args.saida)

    com_preco = sum(1 for r in res.registros if r.preco is not None)
    rev = [r for r in res.registros if r.motivos_revisao]
    print(f"{res.fornecedor} — tabela nº {res.tabela_numero} (vigência {res.vigencia:%d/%m/%Y})")
    print(f"{len(res.registros)} linhas; {com_preco} com preço; {len(rev)} para revisão humana")
    for r in rev:
        print(f"  ! p.{r.pagina} {r.codigo} {r.acabamento}: {r.motivos_revisao[0]}")
    alertas = [m for n, p, m in res.log if n == "ALERTA"]
    for a in alertas:
        print(f"  ALERTA: {a}")
    print(f"planilha: {args.saida}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
