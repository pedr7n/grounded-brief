# Grounded Brief

[English](README.md) · **Português**

Resumos financeiros escritos por LLM em que todo número vem dos seus dados.

Modelos de linguagem escrevem relatórios fluentes, mas também inventam números: "a receita cresceu 9%" quando cresceu 8,1%. Num relatório em que o cliente confia, um número errado basta para perder a confiança dele.

O Grounded Brief nunca deixa o modelo digitar um número. O modelo recebe fatos com ids e escreve frases que os citam:

```text
Sua carteira rendeu {f4} no trimestre, contra {f5} do CDI.
```

O código confere cada frase e depois troca cada citação pelo valor real dos dados:

```text
Sua carteira rendeu +2,85% no trimestre, contra +3,30% do CDI.
```

> **Status:** em andamento. A validação, a geração, a entrada por CSV e a estrutura de avaliação funcionam e estão testadas; uma rodada completa de avaliação, a API HTTP e uma demonstração vêm a seguir (veja o [Roadmap](#roadmap)).

## O validador

Uma frase é rejeitada, com o motivo, quando:

| Regra | Exemplo | Por que é rejeitada |
|---|---|---|
| Cita um fato que não existe | `O guidance subiu para {f12}.` | Não existe fato `f12`. |
| Digita um número | `A dívida líquida caiu cerca de 9% para {f6}.` | "9%" veio do modelo, não dos dados. Números por extenso ("cinco por cento", "metade") também contam. |
| Cita o fato de outra entidade | `A margem do atacado subiu para {f5}.` | `f5` é a margem do varejo. |
| Afirma um ranking falso | `A Renda Variável foi a maior contribuição.` | A Renda Fixa contribuiu mais. Palavras ambíguas ("liderou", "destaque") precisam valer para retorno e para contribuição, a menos que a frase diga qual das duas. |
| Erra a comparação com o benchmark | `Sua carteira ficou acima do CDI no trimestre.` | A carteira ficou abaixo do CDI. O período (trimestre ou ano) é lido pelas palavras em volta da afirmação. |
| Erra uma mudança de peso | `Reduzimos a exposição em renda variável.` | O peso subiu. É aqui que as notas do analista e os dados podem discordar. |

```python
from brief.facts import Fact
from brief.validate import validate

facts = {
    "f1": Fact("f1", "Group revenue", "€412.6 m", None),  # None: pertence ao grupo inteiro
    "f5": Fact("f5", "Retail gross margin", "38.4%", "Retail"),
}
entities = {"Retail": [], "Wholesale": ["wholesale business"]}  # nome -> apelidos

validate("Group revenue reached {f1}.", facts, entities)
# None: a frase passa

validate("Wholesale margin improved to {f5}.", facts, entities)
# 'Says Wholesale but f5 is a Retail fact'
```

As citações são de três tipos: `{f1}` para números, `{a1}` para nomes (ativos, benchmark) e `{p1}` para períodos. Nomes como "Tesouro IPCA+ 2035" têm dígitos, então o modelo os cita em vez de digitá-los. As entidades são reconhecidas pelo nome ou por apelidos, sem diferenciar maiúsculas nem acentos, e uma frase que menciona várias entidades pode citar fatos de qualquer uma delas.

Mais uma regra olha o texto inteiro em vez de uma frase só: os **fatos obrigatórios** precisam ser citados em algum lugar. O código marca como obrigatórios o retorno da carteira e o do benchmark, no trimestre e no ano, e cada detrator, para que o modelo não deixe de fora como a carteira foi nem a notícia ruim. Quando falta um, o modelo recebe um pedido de frase que o cite, e essa frase passa pelas mesmas regras.

A entrada também pode trazer as notas do analista e o perfil do cliente em texto livre. O modelo usa as notas para explicar decisões ("aumentamos renda variável por enxergar preços atrativos") e o perfil para ajustar o tom e a ênfase. São contexto, não fatos: um número nas notas continua sem poder chegar ao texto, e o nome do cliente é removido delas antes de qualquer envio ao modelo.

As regras rodam em ordem, e a primeira que falha dá o motivo. A ordem importa: a verificação de id desconhecido roda primeiro, então as regras seguintes só veem fatos que existem.

O que o validador não pega: um número real numa afirmação errada para a qual não existe regra. Rankings e comparações com o benchmark são conferidos, mas "o varejo cresceu por causa das lojas novas" passa: não há dado sobre o porquê. Esses casos precisam de uma pessoa, e a avaliação vai medir com que frequência acontecem.

## Como rodar

Requer Python 3.12 ou mais recente.

```bash
git clone https://github.com/pedr7n/grounded-brief.git
cd grounded-brief
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
pytest
```

Para gerar um relatório, você precisa de um modelo. Qualquer endpoint compatível com a API da OpenAI funciona (Gemini, OpenAI, um Ollama local):

```bash
pip install -e ".[llm]"
cp .env.example .env   # depois preencha LLM_API_KEY
python -m brief examples/quarterly_portfolio/andrade.json
```

O relatório sai na saída padrão. As frases rejeitadas, e as removidas depois de três rodadas, saem na saída de erro.

### A partir de planilhas (CSV)

A maioria dos dados chega em CSV: um arquivo com uma linha por cliente e outro com uma linha por ativo. Um mapeamento diz qual coluna guarda o quê; as linhas de ativos são somadas por classe de ativo.

```bash
python -m brief.ingest examples/csv/mapping.json examples/csv/carteiras.csv examples/csv/posicoes.csv --out reports/
python -m brief reports/CL-0042.json
```

A codificação, o separador de colunas e o separador decimal podem ser definidos no mapeamento ou deixados como `"auto"`. Arquivos brasileiros (`;`, `1.234,56`, `R$`, `%`) são o caso comum, e um número lido do jeito errado ficaria mil vezes maior ou menor sem nenhum erro. Por isso o separador decimal nunca é adivinhado valor por valor: cada coluna decide pelos próprios valores sem ambiguidade, depois o resto do arquivo decide, e uma coluna só com valores como `1.500` é recusada até o mapeamento dizer como lê-la. Todos os problemas são informados de uma vez, com arquivo, linha e coluna.

## Avaliação

`python -m evaluation.run --n 20` gera relatórios trimestrais sintéticos cujas contas fecham (pesos somando 100, contribuições das classes somando o retorno da carteira), escreve uma carta para cada um e informa o que o primeiro rascunho do modelo errou, regra por regra (o que chegaria ao cliente sem o validador), e o que sobrou depois do ciclo de validação. Uma parte dos relatórios traz, de propósito, notas do analista que contradizem os dados, para ver se a regra de mudança de peso pega o modelo repetindo essas notas. As cartas e os resultados vão para `evaluation/results/` (fora do git).

Erros que nenhuma regra cobre, como uma causa inventada, não são contados; as cartas ficam salvas para uma pessoa ler.

**Primeira rodada** (gemini-3-flash-preview, 15 de 20 relatórios; o resto bateu no limite da camada gratuita): 131 frases, e todas as frases que as regras rejeitaram nos primeiros rascunhos estavam, na verdade, corretas. As 5 rejeições eram falsos positivos em duas regras ("liderou a contribuição" lido como ambíguo; "aumentamos a exposição … para reduzir a dependência" lido como um corte), e uma frase correta foi removida por causa disso. As duas regras foram corrigidas e as frases viraram testes. A rodada não incluiu notas contraditórias; uma rodada completa está pendente.

## Roadmap

- [x] Modelo de fatos e leitura das citações
- [x] Validador: seis regras por frase e uma no texto inteiro (fatos obrigatórios)
- [x] Construção dos fatos para relatórios trimestrais de carteira, com formatação brasileira e fatos derivados (`brief/prepare.py`)
- [x] Prompt e chamada ao modelo (qualquer endpoint compatível com OpenAI), com as frases rejeitadas devolvidas para correção
- [x] Renderização: citações trocadas pelos valores formatados
- [x] O modelo escolhe o que destacar; notas do analista e perfil do cliente como contexto
- [x] Processador de CSV, com um mapeamento por fonte e sem adivinhar formato de número
- [x] Estrutura de avaliação com carteiras sintéticas
- [ ] Rodada completa de avaliação, por modelo
- [ ] API HTTP e Docker
- [ ] Página de demonstração

## Licença

MIT
