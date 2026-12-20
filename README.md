# Ranking da lista de desejos da Steam

Ordena os jogos da sua lista de desejos pelos que mais valem a compra agora, com uma nota de 0 a 100. Funciona pelo terminal (`ranking.py`) ou numa janela (`gui.py`). A nota junta:

- **Desconto real:** preço atual comparado ao menor preço já registrado na Steam (IsThereAnyDeal). Se não houver histórico na Steam, usa o menor de qualquer loja. Nota máxima quando o preço atual é o menor da história.
- **Qualidade:** porcentagem de análises positivas da Steam, calculada de forma "pessimista" (limite de Wilson), então um jogo com 10 análises a 100% não passa um com 100 mil a 95%. Jogos com menos de `min_analises` perdem um pouco mais.
- **Custo por hora:** preço atual dividido pelas horas do HowLongToBeat. Com `custo_hora_referencia` = 3, um jogo a R$ 3/hora tira meia nota nessa parte; mais barato sobe, mais caro desce.
- **Afinidade:** quanto o jogo se parece com o que você mais joga. O programa lê as horas da sua conta, monta um perfil pelos gêneros dos jogos mais jogados e compara com cada jogo da lista. Precisa da chave da Steam e do perfil com "Detalhes do jogo" público.

Quando falta uma parte (por exemplo, o HowLongToBeat não achou o jogo), a nota usa só as outras e a coluna `avisos` do CSV diz o que faltou.

## Como rodar no Windows

1. Instale o Python 3.10 ou mais novo (python.org, marque "Add Python to PATH").
2. Abra o terminal nesta pasta e instale as dependências:
   ```
   py -m pip install -r requirements.txt
   ```
3. Veja um exemplo sem precisar de chaves (dados inventados):
   ```
   py ranking.py --demo --config config.example.json
   ```
4. Copie `config.example.json` para `config.json` e preencha `steam_id`, `steam_api_key` e, se quiser o menor preço histórico em reais, `ggdeals_api_key` (ou `itad_api_key`).
5. Rode:
   ```
   py ranking.py
   ```
   Sai uma tabela no terminal e o arquivo `ranking.csv` (abre direto no Excel em português).
6. Ou abra a janela, onde dá para mexer nos pesos, trocar o modo de horas e ordenar clicando no título de cada coluna:
   ```
   py gui.py
   ```
   Se o `steam_id` estiver vazio, a janela pergunta na primeira abertura.

Na primeira vez demora alguns minutos, porque a loja da Steam limita o número de consultas. As respostas ficam guardadas em `.cache.json` por 12 horas, então as próximas rodadas são rápidas. Use `--sem-cache` para buscar tudo de novo.

Se preferir não deixar as chaves no arquivo, use variáveis de ambiente (elas têm prioridade sobre o config):
```
set STEAM_ID=7656119...
set STEAM_API_KEY=...
set ITAD_API_KEY=...
py ranking.py
```

## O que você precisa

- **SteamID:** o número de 17 dígitos do seu perfil (aparece na URL do perfil, ou em sites como steamid.io). Também aceita o nome personalizado do perfil se você tiver a chave da Steam. A lista de desejos precisa estar pública: Perfil > Editar perfil > Configurações de privacidade > Detalhes do jogo: Público.
- **Chave da API da Steam:** grátis em https://steamcommunity.com/dev/apikey (pede um domínio, pode colocar `localhost`).
- **Chave do IsThereAnyDeal:** grátis, registrando um app na sua conta do IsThereAnyDeal. As instruções estão em https://docs.isthereanydeal.com/ (seção de introdução). Sem ela o script roda, mas o desconto real vira só a promoção atual da Steam.

Não compartilhe o `config.json`: ele guarda suas chaves.

## Ajustes no config.json

| Campo | O que faz |
|---|---|
| `modo_horas` | `historia` (padrão), `historia_extras` ou `completar` |
| `pesos` | peso de cada parte da nota (`desconto`, `qualidade`, `custo_hora`, `afinidade`); não precisa somar 1 |
| `afinidade_jogos` | quantos dos jogos mais jogados entram no perfil de gosto |
| `custo_hora_referencia` | quantos R$/hora valem meia nota |
| `min_analises` | abaixo disso o jogo perde nota de qualidade |
| `hltb_similaridade_minima` | quão parecido o nome tem de ser para aceitar as horas do HowLongToBeat |
| `horas_manuais` | corrige horas na mão: `{"1145360": 40}` (chave é o appid) |
| `preco_maximo` | esconde jogos acima desse preço (0 = sem limite) |

## Gerar o .exe (Windows)

```
py -m pip install -r requirements-dev.txt
py empacotar.py
```
Sai `dist/SteamWishlistRanking.exe`, que não precisa de Python. O script embute no executável as chaves do seu `config.json`, mas não o seu `steam_id`, o cache nem o histórico de preços. Quem abre o .exe informa o próprio Steam ID. **Atenção:** chaves dentro de um executável podem ser extraídas por quem souber como; compartilhe só com quem você confia e troque as chaves se vazarem.

## Testes

```
py -m pytest
```

## Limites

- A Steam às vezes bloqueia a consulta de avaliações (redireciona para a página inicial). Nesse caso o programa usa o SteamSpy como alternativa.

- O HowLongToBeat não tem API oficial. A biblioteca `howlongtobeatpy` pode quebrar quando o site muda; nesse caso atualize com `py -m pip install -U howlongtobeatpy` ou use `horas_manuais`.
- Jogos multiplayer ou sem fim (simuladores, roguelikes) costumam ter horas baixas ou ausentes no HowLongToBeat, o que distorce o custo por hora. Vale corrigir esses em `horas_manuais`.
- Jogos em pré-venda ou fora da loja brasileira aparecem no fim, sem nota.
