# Escopo — Passo único (conferir e extrair), vários núcleos, pastas Ano/Mês e várias partes

Data: 10/12/2026 · Status: aprovado (usuário escreveu "aprovo" no chat em 10/12/2026)

Itens da fila: F-04 + F-05 + F-08, escopados juntos (mesmo código de leitura e de pastas). Roteiro de execução:
`docs/roteiro-passos.md`.

## Legenda dos códigos

- F-02: menu clicável com os comandos de organização (`docs/escopo-menu.md`)
- F-03: quarentena no lugar da Lixeira, com desfazer das 10 últimas (`docs/escopo-quarentena.md`)
- F-04: potência de processamento (vários núcleos sem travar o computador)
- F-05: reorganizar os passos (conferir e extrair na mesma leitura; duplicados fora do fluxo)
- F-06: oferecer apagar as pastas/zips do Google depois da extração
- F-07: falso "corrompido" em vídeo e lixeira do Google em pasta separada
- F-08: organização por data em pastas Ano/Mês e rearrumação da biblioteca já copiada
- M6: procurar duplicados em qualquer pasta (etapa do F-02)
- M8: rodada nova, acrescentar fotos a uma biblioteca já organizada (etapa do F-02)
- item 9: o que fazer com foto ou vídeo corrompido (`docs/PENDENCIAS.md`)
- regra 1: a origem nunca é alterada sem pedido (`docs/roteiro-mvp.md`)
- regra 3: toda cópia é conferida pelo SHA-256
- regra 4: nada some em silêncio (a conta fecha)
- regra 6: simulação antes de copiar de verdade
- regra 7: espaço em disco conferido antes de copiar
- V2: separar fotos com pessoas de prints (ideia guardada)

## Problema

Cada foto é lida 3 vezes de dentro dos zips (passos 1, 2 e 3), num núcleo só (406 MB/s; o disco `E:\` lê
1.452 MB/s: o processador é o gargalo). A janela tem 4 passos. As pastas numeradas de até 1000 ficam desiguais
(`0001` vai de 2017 a 2021; `0011` é um dia só) e não aceitam fotos novas sem renumerar tudo. A biblioteca precisa
caber num disco só. O ganho aparece na próxima vez que o usuário rodar (Takeout novo → acrescentar só o novo).

## Decisão

- Janela com **2 passos**: "1. Conferir e extrair" e "2. Ver o relatório".
- O passo 1 lê cada zip e cada pasta solta **uma vez**; nessa leitura testa o CRC, calcula o SHA-256, confere o
  conteúdo, lê a data do começo do arquivo e grava numa área escondida da biblioteca (`.backup-fotos`), conferindo a
  cópia pelo SHA-256 (regra 3). No fim: casa foto↔JSON, data cada foto e **só troca de pasta** (mesmo disco, sem
  copiar de novo) para `AAAA\MM - mês\`.
- Usa vários núcleos, com níveis escolhidos pelo usuário e números decididos pelo programa.
- Antes de extrair, uma janela pergunta onde salvar; se o disco encher, continua em outro, quantas vezes precisar.

## Já existe (avaliado)

CRC + SHA-256 (`inventario._testar_entrada`), conferência em fluxo (`conferencia.examinar`, `validacao.py`), datas
(`datas.py`, `organizacao._ler_datas` e `_datar`), cópia conferida (`organizacao.copiar_conferido`), separação para o
relatório (`duplicatas.separar`), registro e desfazer (`mover.py`, tabela `operacoes`), pausar/continuar
(`controle.Controle`), medidor de andamento (`inventario.Medidor`), escolha de pasta na janela
(`janela.escolher_destino`). Lacuna: leitura única, processos em paralelo, plano Ano/Mês, rearrumação, janela de
discos e biblioteca em várias partes.

## Alternativas descartadas

- Só paralelizar as 3 leituras de hoje: mais barata, mas mantém 3 leituras e não resolve "acrescentar".
- Extrair cópia crua do Takeout e organizar depois: grava ~213 GiB a mais e pede o dobro de espaço.
- Gravar as cópias idênticas e tirar depois: ~98 GiB (~7 mil cópias de álbum) a mais.
- Teste de máquina só por número de núcleos e memória: o usuário preferiu o teste de velocidade.
- Dividir a biblioteca por ano inteiro entre discos: exige estimar cada ano antes e copiar de novo se errar.

## Regras e bordas decididas

- **Pastas:** `2023\07 - julho\` (pasta do ano e, dentro, uma por mês); o mês fica inteiro numa pasta, **sem limite
  de 1000** (a regra das 1000 deixa de existir); no fim, `Sem data\` e `Lixeira do Google\` (a lixeira do Google não
  entra nos meses, decisão do F-07).
- **Arquivo:** `15-07-2023 14h22m33 - IMG_1234.jpg` (sem número de ordem); nome igual ganha ` (2)`; sem data: nome
  original.
- **Idênticas:** conteúdo idêntico (mesmo SHA-256) é gravado uma vez só; o relatório mostra os álbuns de cada foto e
  a conta fecha (regra 4). "Tirar duplicados" sai do fluxo principal; o botão em Ferramentas é a M6, que continua no
  F-02 (fora deste escopo).
- **Acrescentar:** foto já na biblioteca (mesmo SHA-256) é lida e conferida, mas não gravada de novo; foto já
  colocada nunca muda de lugar (só a rearrumação abaixo).
- **Rearrumar a biblioteca atual** (20.102 arquivos) para Ano/Mês: simulação antes, troca de pasta e de nome no
  mesmo disco, uma operação na lista de Ferramentas com "Desfazer" (registro do F-03).
- **Núcleos:** níveis Normal (½), Forte (¾), Extra forte (o máximo útil, nunca todos: sobra 1); começa em Normal;
  sempre prioridade baixa no Windows; trocável a qualquer momento (vale a partir do próximo arquivo). O "máximo útil"
  vem de um **teste de velocidade** feito com trabalho de verdade no começo da primeira rodada (nada se perde),
  guardado para aquele computador; botão "Medir de novo" em Ferramentas. A memória livre também limita.
- **Onde salvar (pedido do usuário em 10/12/2026):** antes de extrair, uma janela mostra o espaço necessário
  (estimado pelo índice dos zips, sem ler, só o que é novo) e a lista de discos internos e externos USB (sem rede),
  com letra, nome, espaço livre e "cabe tudo" / "cabe parte"; a pessoa escolhe o disco e a pasta (sugestão:
  `<disco>\Fotos organizadas`). Pode escolher um disco que não cabe tudo (avisada de que vai pedir outro no meio).
- **Continuar em outro disco:** se o livre cair abaixo de 1 GiB de folga, o passo pausa sozinho e abre a mesma
  janela ("Disco C: cheio; faltam ~X GB"), com "Parar aqui" (continua depois). A pessoa escolhe outro disco e segue;
  repete quantas vezes precisar até terminar. A biblioteca vira partes: a primeira (com o manifesto) e as seguintes,
  cada uma com a mesma árvore Ano/Mês, enchidas **na ordem da extração** (um mês pode ter parte em cada disco); cada
  foto gravada uma vez só. Cada parte tem a área escondida no próprio disco (a troca de pasta nunca cruza disco) e
  uma etiqueta escondida que a identifica mesmo se a letra do USB mudar; um arquivo em cada parte e o relatório
  dizem onde estão as outras. Parte desconectada no meio: pausa e pede para ligar o disco.
- **Próxima vez (Takeout novo):** a janela pergunta de novo, mostra o espaço do que é novo e sugere a última parte
  com espaço.
- Simulação antes de gravar continua (regra 6); a recusa sem espaço vira a janela acima (regra 7).
- **Foto com defeito:** regra de hoje (não entra; fica no zip; vai para o relatório); a alternativa segue no item 9.
- Origem só leitura (regra 1); pastas soltas na mesma leitura; a pergunta da quarentena (F-03) passa para o fim do
  passo 1.

## Dados/privacidade

Nada sai do computador. Nasce: o resultado do teste de velocidade (núcleos × MB/s) num arquivo do programa na pasta do
usuário; a etiqueta e o mapa das partes (arquivos pequenos dentro de cada parte da biblioteca); o manifesto vai para
o schema 7 (com a parte de cada foto), com migração e teste.

## Riscos e plano B (pré-mortem)

1. Processos em paralelo bagunçam o manifesto → só o processo principal grava no SQLite; os outros leem a origem e
   gravam o próprio arquivo escondido; teste: 1 núcleo e N núcleos dão o mesmo manifesto.
2. A rearrumação estraga a biblioteca atual → simulação, registro, desfazer; teste sintético; o usuário roda primeiro
   a simulação.
3. O computador trava (memória/disco) → prioridade baixa, limite pela memória livre, vídeo lido em blocos, nível
   trocável no meio. Plano B: nível Normal como padrão.
4. JSON da foto em outro zip → a pasta final só é decidida no fim (por isso a área escondida + troca de pasta).
5. A biblioteca em vários discos se perde (USB muda de letra, disco some, a pessoa esquece onde está cada parte) →
   etiqueta em cada parte, mapa das partes em cada uma e no relatório, pausa e pedido quando a parte não está ligada.

## Critério de pronto

- `check.py` verde, com testes novos: leitura única, idênticas, acrescentar, Ano/Mês, rearrumar + desfazer, migração
  6→7, N núcleos = 1 núcleo, pausa por espaço, continuar em outra parte com 2 e 3 "discos" sintéticos, parte com
  letra trocada, parte desconectada.
- No Takeout real (`E:\Takeout`): o passo 1 acrescentando à biblioteca atual dá **0 novos e 0 corrompidos** e a
  conta fecha (50.797); a rearrumação deixa as 20.102 em Ano/Mês e o "Desfazer" volta ao formato antigo.
- O passo 1 em Extra forte é mais rápido que em 1 núcleo (medido e anotado), com o computador usável.

## Etapas e modelo de IA recomendado

Ver a tabela em `docs/roteiro-passos.md` (8 etapas, uma por sessão).

## Fora de escopo

Botão "Tirar duplicados" (M6); fotos parecidas (não idênticas); pasta "com defeito" (item 9); rostos (V2); apagar os
zips (F-06); disco de rede; dividir por ano inteiro entre discos; juntar as partes num disco só depois.

## Perguntas ainda abertas

Nenhuma.
