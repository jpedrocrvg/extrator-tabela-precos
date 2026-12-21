"""Extração de tabelas de preço de fornecedores (PDF -> planilha).

Protótipo do case da Novo Ambiente. Fluxo:
  leitores  -> palavras com posição (texto nativo do PDF ou OCR)
  tabela    -> tabelas de grade (Código | Produto | ... | Grade 1..Couro)
  cartoes   -> cartões de produto (variação em texto + preço)
  errata    -> "Correções desta edição" (texto livre -> ajustes)
  validacao -> regras de consistência e fila de revisão humana
  planilha  -> .xlsx
"""
