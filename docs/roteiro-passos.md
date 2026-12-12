# Roteiro — Passo único, vários núcleos, pastas Ano/Mês e várias partes (F-04 + F-05 + F-08)

Escopo aprovado: `docs/escopo-passos.md` (10/12/2026). Para retomar numa sessão nova, depois de `/clear` e `/model`:
*"Continue o roteiro docs/roteiro-passos.md: faça a Etapa N."*

## Legenda dos códigos

- F-03: quarentena no lugar da Lixeira, com desfazer das 10 últimas
- F-04: potência de processamento (vários núcleos sem travar o computador)
- F-05: reorganizar os passos (conferir e extrair na mesma leitura)
- F-07: falso "corrompido" em vídeo e lixeira do Google em pasta separada
- F-08: organização por data em pastas Ano/Mês e rearrumação da biblioteca já copiada
- regras 1, 3, 4, 6 e 7: do `docs/roteiro-mvp.md` (origem só leitura, cópia conferida, nada some, simulação,
  espaço)

## Por quê

Ler cada zip uma vez só (hoje são 3), usar vários núcleos, trocar as pastas numeradas por Ano/Mês para poder
acrescentar fotos de um Takeout novo, e deixar a biblioteca continuar em outro disco quando o primeiro encher.

## Regras (valem em todas as etapas)

- Medir velocidade (Etapas 6 e 8): o passo 1 lê de novo, a cada execução, a foto ou o vídeo que deu defeito no
  conteúdo (o verificador pode ter melhorado, F-07). Ao comparar 1 núcleo com N núcleos, as duas medidas têm de
  partir do mesmo estado (por exemplo, as duas com "refazer", ou as duas numa biblioteca vazia), senão essas
  releituras entram só numa delas.
- As regras 1, 3, 4, 6 e 7 do `docs/roteiro-mvp.md` continuam valendo.
- Manifesto: mudou o formato? Migração com teste no mesmo commit (schema 6 → 7 na Etapa 2).
- Só o processo principal grava no SQLite.
- Testes só com zips e fotos sintéticos criados no próprio teste; nunca fotos reais.
- Defeito achado no caminho vai para `docs/PENDENCIAS.md`, não é consertado dentro da etapa.
- Documentos a corrigir quando a regra antiga sair: `docs/roteiro-mvp.md` ("Organização da saída", regra das 1000),
  `docs/escopo-menu.md` (passos da janela), `AGENTS.md` (estrutura e decisões), `docs/ja-implementado.md` e
  `docs/historico-de-mudancas.md`.

## Etapas

| # | Etapa | Entrega | Pronto quando | Modelo |
|---|---|---|---|---|
| 1 | Plano Ano/Mês | pastas `AAAA\MM - mês\`, nomes `dd-mm-aaaa HHhMMmSS - nome`, ` (2)`, `Sem data\`, `Lixeira do Google\` | testes do plano novo verdes | intermediário (Sonnet) |
| 2 | Schema 7 e rearrumar | migração 6 → 7; rearrumação da biblioteca atual com simulação e "Desfazer" (registro do F-03) | teste sintético: rearrumar e desfazer voltam ao estado anterior | mais capaz (Opus) |
| 3 | Leitura única, 1 núcleo | passo 1 lê cada zip/pasta uma vez: CRC, SHA-256, conteúdo, data e gravação conferida na área escondida; espaço antes e pausa durante | testes de leitura única, idênticas e pausa por espaço verdes | mais capaz (Opus) |
| 4 | Fim do passo 1 | casamento foto↔JSON, datas, troca de pasta, acrescentar só o novo, pergunta da quarentena | teste: acrescentar não grava de novo o que já está na biblioteca | mais capaz (Opus) |
| 5 | Onde salvar e várias partes | janela de discos (espaço necessário, "cabe tudo/parte"), continuar em outro disco, etiqueta e mapa das partes | testes com 2 e 3 "discos" sintéticos, letra trocada e parte desconectada | mais capaz (Opus) |
| 6 | Vários núcleos | processos, prioridade baixa, níveis Normal/Forte/Extra forte, troca no meio, teste de velocidade guardado | teste: 1 núcleo e N núcleos dão o mesmo manifesto | mais capaz (Opus) |
| 7 | Janela e documentos | janela com 2 passos e seletor de nível; CLI; documentos da lista acima | `check.py` verde; conferência visual do usuário | intermediário (Sonnet) |
| 8 | Teste real | usuário roda no Takeout (`E:\Takeout`): acrescentar, rearrumar e desfazer | 0 novos, 0 corrompidos, a conta fecha (50.797); Extra forte mais rápido que 1 núcleo | intermediário (Sonnet) |

## Anotado para as próximas etapas

Sugestões aceitas pelo usuário em 10/12/2026 ("aceito as sugestões, anote para quando for adequado entrar"). Cada
uma entra na etapa indicada, sem virar etapa nova:

- **Etapa 5:** perguntar antes de trazer de volta uma foto que sumiu da biblioteca. Hoje `extracao._acertar_biblioteca`
  extrai de novo sozinha; com o mapa das partes dá para separar "sumiu" de "o disco da parte não está ligado".
- **Antes da Etapa 8:** teste de acrescentar sobre uma biblioteca no formato antigo já rearrumada
  (`tests/test_extracao.py`): é o cenário real do usuário.
- **Etapa 7 (vindo da 6):** a janela passa `potencia=nucleos.Potencia(nivel)` ao `extrair`; o seletor troca
  `potencia.nivel` durante o passo; "Medir de novo" chama `nucleos.apagar_medida()`; conferir os processos saindo do
  `backup-fotos-janela` (sem console). Enquanto o teste de velocidade roda (primeira rodada), o nível escolhido só vale
  depois dele: a tela deve dizer que está medindo (`potencia.medicao`).
- **Etapa 5 (vindo da 6):** a pausa por espaço e a área escondida são decididas no processo principal
  (`extracao._Extracao._preparar`); trocar de disco no meio precisa valer também para esse caminho.
- **Etapa 7:** o resumo da janela mostra quantos trocaram de pasta (`Resultado.colocados`) e quantos ficaram sem lugar
  (`Resultado.sem_lugar`).

## Critério de pronto

O de `docs/escopo-passos.md`.

## Andamento

_(Uma linha por etapa fechada, a mais recente no topo: data, etapa, commit, o que ficou.)_

- 2026-12-11: Etapa 5 (onde salvar e várias partes) fechada. `partes.py` (etiqueta `parte.json`, mapa `partes.json`,
  lista no manifesto, discos internos e USB, achar a parte pela etiqueta mesmo com a letra trocada), `extracao.py`
  (área e troca de pasta por parte, `escolher_parte`, `ao_faltar_parte`, `repor_sumidas`, `onde`),
  `janela_discos.py` ("Onde salvar" antes de gravar e "Disco cheio" no meio), seção das partes no relatório; testes com
  2 e 3 "discos" sintéticos, letra trocada, parte desconectada (para e pausa), foto que sumiu perguntada; `check.py`
  verde (394 testes). Falta a conferência visual das janelas. Limite: rearrumar (F-08) só vê a primeira parte;
  quarentena, "tirar repetidos" e a busca de duplicados ainda não leem as outras partes (`docs/PENDENCIAS.md`).
  Próxima: Etapa 8 (teste real do usuário em `E:\Takeout`).
- 2026-12-11: Etapa 7 (janela), **antes da Etapa 5** (é a Etapa 4 do F-14): 2 passos, potência, disco cheio pausa,
  "Rearrumar em Ano/Mês", "Medir de novo", teste de acrescentar sobre biblioteca antiga rearrumada; 339 testes.
  Ficou de fora: comando `extrair` na linha de comando (os passos antigos continuam lá). Falta a conferência visual.
  Próxima: Etapa 5 (onde salvar e várias partes), modelo mais capaz.
- 2026-12-11: Etapa 6 (vários núcleos) fechada, **antes da Etapa 5** por decisão do usuário (a Etapa 5, onde salvar e
  várias partes, continua pendente; a 6 não dependia dela). `nucleos.py` (níveis, prioridade baixa, memória livre,
  teste de velocidade guardado em `%LOCALAPPDATA%ackup-fotoselocidade.json`, equipe de processos; sem nada de
  fotos, para a busca de repetidos reaproveitar) e `extrair(..., potencia=...)`; teste: 1 e N núcleos dão o mesmo
  manifesto; `check.py` verde (318 testes). Num Takeout sintético de 800 fotos (16 núcleos): 22,8 s num núcleo,
  4,9 s com vários (a medida real é na Etapa 8). Sem janela/CLI: o passo 1 de hoje ainda não usa nada disto (Etapa 7).
  Próxima: Etapa 5 (onde salvar e várias partes), modelo mais capaz.
- 2026-12-10: Etapa 4 (fim do passo 1) fechada; `extrair` agora, no fim, casa foto↔JSON, grava o estado de cada
  arquivo (`conferencia.separar_e_gravar`), data cada foto e só troca de pasta o que é novo (área → Ano/Mês, com a
  data de modificação da foto); o que já está na biblioteca nunca muda; queda no meio da troca e foto que sumiu da
  biblioteca acertadas pelo disco; cópia que sobrou na área e já está na biblioteca sai da área; gera o relatório e
  conta os originais para a pergunta da quarentena (`Resultado.quarentena`); monta a mesma biblioteca que os passos
  antigos (teste compara); `check.py` verde (259 testes). Sem janela/CLI (Etapa 7).
  Próxima: Etapa 5 (onde salvar e várias partes), modelo mais capaz.
- 2026-12-10: Etapa 3 (leitura única, 1 núcleo) fechada; `extracao.py` (`extrair`, `estimar`) lê cada arquivo uma
  vez (CRC, SHA-256, tipo, conteúdo, data de dentro e do JSON) e grava foto/vídeo conferido em
  `.backup-fotos\extraidos\<SHA-256>`; idêntico uma vez; espaço antes (recusa) e durante (pausa com `ao_encher` ou
  `DiscoCheio`); retomada dentro do zip; schema continua 7; `check.py` verde (253 testes). Sem janela/CLI (Etapa 7).
  Próxima: Etapa 4 (fim do passo 1: casamento, datas, troca de pasta, acrescentar, quarentena), modelo mais capaz.
- 2026-12-10: Etapa 2 (schema 7 e rearrumar) fechada; manifesto schema 7 (`biblioteca.parte`,
  `operacao_itens.novo`, migração do 6 testada); `rearrumacao.py` + `backup-fotos rearrumar` com simulação,
  registro na lista das 10 últimas e "Desfazer" que volta arquivos, datas, pastas e manifesto ao estado anterior;
  queda no meio acertada pelo disco; `check.py` verde (240 testes). Botão na janela fica para a Etapa 7.
  Próxima: Etapa 3 (leitura única, 1 núcleo), modelo mais capaz.
- 2026-12-10: Etapa 1 (plano Ano/Mês) fechada; `planejar` monta `AAAA/MM - mês`, `Sem data`, `Lixeira do Google`,
  nomes `dd-mm-aaaa HHhMMmSS - nome` com ` (2)` e aceita caminhos já ocupados; `check.py` verde (228 testes).
  Próxima: Etapa 2 (schema 7 e rearrumar), modelo mais capaz.
- 2026-12-10: escopo aprovado e roteiro escrito; nenhuma etapa começada.
