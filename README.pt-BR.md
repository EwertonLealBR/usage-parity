# usage-parity

[English](README.md) · [Casos e fontes](CASES.md) · [Contribuições](CONTRIBUTING.md)

O painel registra **171 tokens de saída** quando a resposta chega inteira e **174** quando chega em partes. O primeiro evento indicou 3. O último indicou 171, já incluindo os três primeiros. Será que o código somou os dois?

Use 14 pares de respostas simuladas para testar o caminho que alimenta suas métricas. O verificador compara cada lado com uma contagem de referência. Se os dois errarem da mesma maneira, o teste também acusa.

**Python 3.10+ · biblioteca padrão · uso local**. O exemplo opcional usa Node.js 22+. Não precisa de conta, histórico de conversas ou chave de API.

## Veja a falha

Na pasta do projeto, execute o exemplo com o erro proposital. O comando deve sair com código 1.

```sh
python -B usage_parity.py cases --case messages.carry | node example.mjs --sum-snapshots | python -B usage_parity.py check --case messages.carry
```

```text
FAIL messages.carry output expected=171 stream=174
FAIL messages.carry total expected=188 stream=191
```

Agora rode o exemplo corrigido com as três APIs padrão, incluindo a separação das gravações por tempo de duração no cache.

```sh
python -B usage_parity.py cases | node example.mjs | python -B usage_parity.py check --level ttl
```

```text
PASS 14 pairs (28 paths), level=ttl
```

## Teste o Gemini à parte

Uma resposta com 4 tokens no pedido, 3 na resposta visível e 2 de raciocínio deve totalizar 9. Sua aplicação mantém esse total se a última atualização omitir a entrada? Para conferir, selecione os três [casos do Gemini](CASES.md#gemini). A seleção padrão continua com 14 pares.

```sh
python -B usage_parity.py cases --api gemini | node example.mjs | python -B usage_parity.py check --api gemini --level ttl
```

O resultado esperado é `PASS 3 pairs (6 paths), level=ttl`. Para isolar as atualizações parciais, use `--case gemini.partial` nas duas pontas. O teste inclui o raciocínio na saída e os resultados das ferramentas na entrada. Com `--missing-read null`, informe leitura nula em `gemini.partial` e zero em `gemini.thoughts`.

## Teste a sua aplicação

1. Escolha uma API. Execute `python -B usage_parity.py cases --api messages`. As outras opções são `chat`, `responses` e `gemini`. Cada linha JSON contém `id`, `api`, um objeto `body` e o texto `sse`. Se o leitor espera bytes, codifique o texto em UTF-8.
2. Em uma cópia de [example.mjs](example.mjs), substitua `readBody` e `readStream` pelas funções que medem o consumo na sua aplicação. Também dá para usar outra linguagem que leia e escreva um JSON por linha. Zere o estado entre chamadas. Retorne os números registrados pela aplicação, inclusive o total.
3. Encaminhe a saída para `python -B usage_parity.py check --api messages` ou salve em um arquivo e rode `python -B usage_parity.py check results.jsonl --api messages`. Use a mesma seleção nas duas pontas.

Uma linha de resultado para o primeiro exemplo teria este formato.

```json
{"id":"messages.carry","json":{"input":17,"output":171,"total":188,"read":0,"write":0},"stream":{"input":17,"output":171,"total":188,"read":0,"write":0}}
```

| Nível | Campos obrigatórios de cada lado |
|---|---|
| `--level totals` | `input` com toda a entrada, `output` incluindo raciocínio e `total` |
| `--level cache` (padrão) | Os anteriores mais `read` e `write`, ambos já incluídos na entrada normalizada |
| `--level ttl` | Os anteriores mais `by_ttl`. Informe as duas contagens por duração ou `null` quando não houver detalhamento. [Exemplos](CASES.md). |

Aceita inteiros de zero a 2⁵³ − 1. A ordem das linhas é livre. Cada identificador selecionado deve aparecer uma vez. Os dois lados devem ser objetos. Se faltar um contador obrigatório, o teste falha mesmo quando o valor esperado é zero. O verificador confere o tipo dos demais campos conhecidos e só compara os valores do nível selecionado. Campos desconhecidos, chaves repetidas e linhas acima de 16.384 bytes, contando a quebra de linha, são inválidos. Use UTF-8 sem BOM.

O código de saída **0** indica que as contagens conferem. **1** indica uma divergência ou par ausente. **2** indica resultado malformado, arquivo inacessível ou comando incorreto. Quando o total diverge e a entrada e a saída estão corretas, vale conferir se o cache ou o raciocínio entrou duas vezes na conta.

## Sua aplicação só recebe respostas completas?

Use o mesmo comando `cases` e leia apenas `body`. Com `check --path json`, retorne somente `id` e `json`. Se a aplicação só recebe transmissões, use `check --path stream` e retorne apenas `id` e `stream`. O verificador rejeita os lados extras e identifica no resultado qual caminho foi testado. Por padrão, continua exigindo os dois.

Se as métricas distinguem um valor ausente de um zero medido, acrescente `--missing-read null` no nível `cache` ou `ttl`. A chave `read` continua obrigatória. Retorne `null` em `chat.plain`, `messages.carry` e `messages.unsplit`. Retorne 0 em `chat.zero-cache`. A opção afeta apenas a leitura de cache.

Para experimentar, salve as três linhas abaixo em `chat.jsonl` e rode `python -B usage_parity.py check chat.jsonl --api chat --path json --missing-read null`. Trocar o primeiro null por zero deve fazer o teste falhar.

```jsonl
{"id":"chat.plain","json":{"input":23,"output":5,"total":28,"read":null,"write":0}}
{"id":"chat.cached","json":{"input":12288,"output":27,"total":12315,"read":8192,"write":0}}
{"id":"chat.zero-cache","json":{"input":19,"output":2,"total":21,"read":0,"write":0}}
```

## Limites

Os exemplos têm os campos necessários para verificar a leitura e a soma dos contadores. Alguns campos de uma resposta completa foram omitidos, então um SDK com validação rígida pode rejeitá-los. Os números são simulados e independentes do texto curto usado no exemplo. O projeto não calcula preços, acessa provedores ou lê históricos. O verificador recebe os resultados e não executa o seu código.

Para investigar falhas quando a resposta se divide entre bytes, use o texto SSE exportado com o [sse-shatter](https://github.com/EwertonLealBR/sse-shatter). Se o consumo já divergir com o texto inteiro, mantenha o mesmo caso aqui.

Execute `python -B -m unittest discover -v` para testar o projeto. Dois testes do exemplo são pulados quando o Node não está disponível. [Licença MIT](LICENSE).
