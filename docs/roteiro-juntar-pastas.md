# Roteiro — Juntar e organizar pastas (F-25)

Escopo aprovado: `docs/escopo-juntar-pastas.md` (11/12/2026). Para retomar numa sessão nova, depois de `/clear` e `/model`:
*"Continue o roteiro docs/roteiro-juntar-pastas.md: faça a Etapa N."*

## Legenda dos códigos

- F-22: proteção das pastas de sistema e de programas (aberto na fila; este roteiro faz só o bloqueio de origem)
- F-24: nova tela (interface); a janela deste item usa o estilo atual e é redesenhada lá
- passo 1: "Conferir e extrair" (`extracao.py`, F-05)
- regras 1 e 3: do `docs/roteiro-mvp.md` (origem só leitura e nunca apagar de vez; cópia conferida pelo SHA-256)

## Por quê

Juntar as imagens de várias pastas numa só, organizada, sem Google Takeout: o usuário escolhe origens, destino e a
forma de organizar. Hoje só as "pastas soltas" do passo 1 fazem isso, com a pasta dos zips obrigatória e só Ano/Mês.

## O que o código já oferece (lido em 11/12/2026)

- `extracao.extrair(pasta_zips, destino, pastas_soltas, ...)`: lê, confere, grava na área escondida e, no fim, troca de
  pasta para `AAAA\MM - mês` (`_colocar`, que chama `organizacao._datar` e `organizacao.planejar`).
- A forma de pasta está fixa em `organizacao.nome_da_pasta` e `organizacao.pasta_de` (`2023/07 - julho`, `Sem data`,
  `Lixeira do Google`); `rearrumacao.py` também a conhece.
- Foto retirada pelo usuário (`biblioteca.tirada_em`) não volta no passo 1 (`_acertar_biblioteca`): é a regra que a
  etapa 2 precisa tornar opcional.
- A quarentena dos originais de pasta solta já existe (`mover.mover`, simulação em `resultado.quarentena`).
- Vários núcleos: `nucleos.Potencia`, já ligada no passo 1.

## Regras (valem em todas as etapas)

- Regras 1 e 3 do `docs/roteiro-mvp.md`; nada é apagado de vez; origem só leitura.
- O passo 1 não muda de comportamento: com a forma Ano/Mês, o resultado é idêntico ao de hoje (teste de regressão).
- Lógica em módulo próprio (`src/backup_fotos/juntar.py`); a janela só chama funções.
- Manifesto: mudou o formato? Migração com teste no mesmo commit.
- Testes só com fotos sintéticas criadas no próprio teste; nunca fotos reais.
- Defeito achado no caminho vai para `docs/PENDENCIAS.md`, não é consertado dentro da etapa.
- Documentos ao fechar cada etapa: `docs/ja-implementado.md`, `docs/historico-de-mudancas.md` e `AGENTS.md`
  (estrutura) quando nascer módulo novo.

## Etapas

| # | Etapa | Entrega | Pronto quando | Modelo |
|---|---|---|---|---|
| 1 | Formas de pasta | `organizacao` passa a aceitar a forma (ano e mês, só ano, ano/mês/dia, sem subpastas) e a opção de separar fotos e vídeos; a forma do destino fica gravada no manifesto (destino que já existe mantém a dele); `rearrumacao` e o passo 1 seguem usando Ano/Mês sem mudança | testes de cada forma, de nome repetido, de `Sem data`, de forma gravada e de regressão do passo 1 verdes | mais capaz (Opus) |
| 2 | Núcleo `juntar.py` | juntar sem zips (estimativa, espaço, cópia conferida, idênticas uma vez); bloqueio de origem (disco inteiro, Windows, programas); contagem de retiradas com opção de trazê-las de volta; lista de arquivos não lidos; originais para a quarentena (simulação já pronta) | testes de cópia conferida, idênticas, origem bloqueada, retiradas (voltam só se o usuário pedir), arquivo ilegível e disco cheio verdes | mais capaz (Opus) |
| 3 | Janela | botão "Juntar e organizar pastas" na janela atual: origens, destino, forma, confirmação com números, andamento (pausar/parar), pergunta dos originais (padrão "Não") | `check.py` verde; conferência visual do usuário | intermediário (Sonnet) |
| 4 | Teste real | usuário junta duas pastas pequenas, depois uma maior; confere a biblioteca; testa o "trazer de volta" | nada perdido; resultado igual ao esperado; tempo anotado | intermediário (Sonnet) |

## Critério de pronto

O de `docs/escopo-juntar-pastas.md`.

## Andamento

_(Uma linha por etapa fechada, a mais recente no topo: data, etapa, commit, o que ficou.)_

- 2026-12-11: **Etapa 4 feita (item fechado, F-25 `feito`).** O usuário rodou no real, direto numa escolha grande (não nas
  duas pastas pequenas): 23.224 fotos e vídeos (305,7 GiB) numa pasta só, cada um conferido por SHA-256; 25.251 originais
  para a quarentena (`C:\Quarentena backup-fotos\2026-12-11 16h05m22`, confere com o resumo). `check.py` verde (394 testes).
  Ficou sem testar em escala real: o Desfazer (o usuário preferiu não desfazer) e 1 original deixado no lugar por "a cópia
  no destino não existe ou não bate" (a pasta sumiu antes da investigação). Pastas vazias que sobram na origem: F-27.
- 2026-12-11: Etapas 1, 2 e 3 feitas numa sessão só (sem commit ainda; `check.py` verde, 373 testes). Desvio do roteiro:
  a forma de pasta e a forma gravada ficaram em `juntar.py` (`pasta_de`, `forma_do_destino`, meta no manifesto, schema 12),
  **sem tocar em `organizacao.py` nem no passo 1** (nada a regredir; `rearrumacao` segue em Ano/Mês). A janela está em
  Ferramentas ("Juntar e organizar pastas"). Falta a Etapa 4: o usuário junta duas pastas pequenas, depois uma maior, e
  testa o "trazer de volta". Não mexer: nada fica frágil; o F-10 continua pausado.
- 2026-12-11: roteiro escrito.
