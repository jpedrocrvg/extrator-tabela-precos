# Extrator de tabelas de preço de fornecedores (PDF → planilha)

Protótipo do case de **Analista de IA e Automação de Processos — Novo Ambiente**.
Lê o PDF de exemplo (Oficina Modelo Móveis, tabela nº 27) e gera uma planilha com
**produto, variação e preço**, mais uma fila de revisão humana.

```
# coloque o PDF de exemplo em exemplo/tabela_exemplo.pdf (não vai junto no repositório: é material da Novo Ambiente)
python extrair_precos.py exemplo/tabela_exemplo.pdf -o saida/precos_extraidos.xlsx
python -m pytest -q testes        # 114 testes contra um gabarito digitado à mão (usa o mesmo PDF; ou defina PDF_EXEMPLO)
```
Requisitos: Python 3.10+, `pip install -r requirements.txt` e o Tesseract com idioma português
(ver `requirements.txt`). Roda offline, sem chave de API, em ~3 s.

## O que o PDF de exemplo tem de difícil (e como o protótipo trata)

| Armadilha no PDF | Tratamento |
|---|---|
| 4 layouts em 5 páginas (grade em paisagem, cartões em 2 colunas, tabela escaneada) | O mesmo analisador de tabelas serve para texto nativo e OCR; cartões têm leitor próprio |
| Nome do produto só na 1ª linha do grupo, e continua na página seguinte (Sofá Ipê, pág. 2 → 3) | Preenchimento para baixo com contexto que atravessa páginas (anotado em Observações) |
| Página 5 é uma **imagem** torta e com ruído | Correção de inclinação, cabeçalho branco-sobre-preto lido invertido, **3 leituras de OCR** com pré-processamentos diferentes e votação |
| `—` e `sob consulta` | Linha mantida, preço em branco (nunca zero), status explícito |
| Errata "vale sobre os valores impressos" (3 frases em texto livre) | Frases interpretadas e aplicadas; o valor impresso original é preservado em coluna própria |
| Preço promocional (valor antigo **riscado**) + nota `*` + volta ao preço antigo na errata | Riscado detectado pelo traço desenhado sobre o texto; validade e preço pós-promoção em colunas próprias, conferidos entre si |
| `R$ 2.350` sem centavos | Lido como R$ 2.350,00 e anotado |
| `1.389,00` onde o padrão da linha pede ~13.890 (provável erro do fornecedor) | **Não é corrigido**: fica como impresso, marcado "A REVISAR", com a sugestão |
| Item que sai de linha em 31/03/2027 | Data na coluna "Fim de linha em" |

## Princípios de projeto

1. **Nada some e nada é inventado.** Todo item do PDF vira uma linha; o que não tem preço fica em branco com status.
2. **Duvidou, revisão humana — com o motivo escrito.** O valor lido nunca é "consertado" em silêncio.
3. **OCR não se valida com regex.** Durante o desenvolvimento, um pré-processamento leu `7.350,00` como `7.360,00`
   (formato válido, valor errado). Por isso cada valor escaneado é lido 3 vezes e só passa direto se as 3 concordarem.
   Teste de sabotagem: com uma das leituras quebrada, 0 preços errados passaram e as 7 linhas foram sinalizadas.
4. **IA onde a regra não escala.** Aqui: OCR + regras (auditável, determinístico, sem custo por página).
   Em produção, um LLM entra para layouts novos e para frases novas da errata (ver o material da apresentação).

## Estrutura

```
extrair_precos.py        linha de comando
precos_pdf/
  leitores.py            palavras com posição: texto nativo (pdfplumber) ou OCR (Tesseract + OpenCV)
  tabela.py              tabelas com cabeçalho (grades de tecido; acabamento + preço)
  cartoes.py             cartões de produto (preço riscado, asterisco → nota)
  errata.py              "Correções desta edição": texto livre → ajustes estruturados → aplicação
  validacao.py           regras de consistência e fila de revisão
  pipeline.py            orquestra: capa, páginas de texto, páginas escaneadas (votação), errata, validação
  planilha.py            .xlsx (abas Preços, Revisar, Resumo, Errata, Condições, Log)
testes/test_extracao.py  gabarito independente dos 104 valores + regras de negócio
```

## Limitações conhecidas (honestas)

* Os analisadores foram escritos para os layouts do exemplo. Um fornecedor com layout novo exige novo parser
  **ou** o caminho com LLM de visão descrito na apresentação — este caminho **não** está implementado no protótipo.
* A errata é interpretada por 3 padrões de frase; qualquer outra frase vira "NÃO INTERPRETADA" e vai para revisão.
* A regra de preço suspeito (ordem crescente das grades e distância da mediana) é heurística: pode gerar falso alarme.
* Preço de referência = vigente no início da vigência (04/01/2027). Como tratar pedidos em datas diferentes é
  pergunta para o discovery.
* Os valores do PDF de exemplo são fictícios.
