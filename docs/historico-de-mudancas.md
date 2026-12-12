# Histórico de mudanças: Backup de Fotos

Cada alteração pedida, **antes → depois**. Entrada nova vai **no topo**, nunca no fim.

Modelo:

```markdown
## 2026-12-12: Publicação no GitHub em cópia limpa

- **Pedido:** publicar o projeto num repositório público e impedir que envios futuros levem o que não deve.
- **Antes:** repositório só local, sem remoto.
- **Depois:** o GitHub recebe só a cópia limpa do último commit (ramo `publico`); uma trava recusa o resto.
- **Onde:** `tools/publicar.py`, `.local/publicar.json`, `.git/hooks/pre-push`, `AGENTS.md`.

## AAAA-MM-DD: título curto
- **Pedido:** o que o usuário pediu, com as palavras dele.
- **Antes:** como era.
- **Depois:** como ficou.
- **Onde:** arquivos, rotas e telas.
- **Atenção:** o que pode surpreender quem mexer depois.
```

---

## 2026-12-11: Onde salvar e biblioteca em várias partes (F-05, Etapa 5)
- **Pedido:** "faça a Etapa 5" (continuar o roteiro `docs/roteiro-passos.md`).
- **Antes:** a biblioteca ficava num disco só; com o disco cheio o passo 1 só pausava até liberar espaço; foto que sumiu era extraída de novo sem perguntar.
- **Depois:** antes de gravar, a janela "Onde salvar" mostra o espaço necessário e os discos internos e USB (livre e "cabe tudo / cabe parte / não cabe", pasta sugerida `<disco>\Fotos organizadas`). Se o disco encher no meio, a janela "Disco X cheio" deixa escolher outro disco (vira a parte seguinte, com a mesma árvore Ano/Mês, enchida na ordem da extração), "liberei espaço: continuar aqui" ou "Parar aqui". Cada parte tem a área escondida no próprio disco, uma etiqueta (`.backup-fotos\parte.json`) e o mapa de todas (`partes.json`); a lista também fica no manifesto e no relatório. Parte com a letra trocada é achada pela etiqueta; parte desligada pausa e pede para ligar o disco (sem a janela, para sem mexer em nada). Foto que sumiu de uma parte ligada: a janela pergunta antes de extrair de novo; arquivo de parte desligada nunca conta como sumido.
- **Onde:** `src/backup_fotos/partes.py`, `janela_discos.py`, `extracao.py` (`extrair(..., escolher_parte, ao_faltar_parte, repor_sumidas, onde)`), `janela.py`, `relatorio.py`, `rearrumacao.py`; `tests/test_partes.py`, `tests/test_janela.py`.
- **Atenção:** o nome do arquivo é único na biblioteca inteira (`biblioteca.caminho` é UNIQUE), então duas partes nunca repetem caminho. "Rearrumar em Ano/Mês" só enxerga a parte 1; "tirar repetidos", a quarentena e a busca de duplicados ainda não leem as outras partes (anotado em `docs/PENDENCIAS.md`). A janela "Onde salvar" abre toda vez que há algo novo para gravar; `ao_encher` continua existindo para quem chama sem janela (linha de comando, juntar).

## 2026-12-11: Juntar e organizar pastas rodado no real e fechado (F-25, Etapa 4)
- **Pedido:** "fecha o F-25 primeiro" (teste real); depois "ok, pode fechar e commitar".
- **Antes:** F-25 `andando`, só com teste sintético; faltava o teste real.
- **Depois:** o usuário juntou 23.224 fotos e vídeos (305,7 GiB) numa pasta só (forma "sem subpastas") e mandou 25.251 originais para a quarentena; `check.py` verde (394 testes). F-25 `feito`. Em aberto: Desfazer em escala real (o usuário não quis desfazer) e 1 original que ficou no lugar sem cópia no destino (causa não confirmada). Pasta vazia que sobra na origem virou o F-27.
- **Onde:** `docs/fila.md`, `docs/roteiro-juntar-pastas.md`, `docs/ja-implementado.md`, `docs/PENDENCIAS.md`. Nenhum código mudou nesta etapa.

## 2026-12-11: resumo final do "Juntar e organizar pastas" (F-25)
- **Pedido:** "quando terminar é bom ter um resumo informando quantos foram copiados e quantos não foram e os que não foram o pq e se tem como tentar novamente. e se copiadas as originais serão apagadas".
- **Antes:** o resumo dizia só "Juntei N" e listava as falhas uma a uma, sem agrupar nem dizer como tentar de novo.
- **Depois:** "RESUMO" com copiados e conferidos, idênticas que entraram uma vez só, "Não copiados: N" agrupados por motivo (com exemplos), como tentar de novo (Ver o que vai acontecer, depois Juntar agora: o que já foi copiado é pulado) e a frase de que nada é apagado, com a quarentena só se o usuário pedir.
- **Onde:** `juntar.formatar_resumo` (e `_por_motivo`), `janela_juntar.py`; testes em `tests/test_juntar.py`.
- **Atenção:** ajuste de texto (dispensa escopo); não há botão novo de "tentar de novo", o caminho é repetir o fluxo.

## 2026-12-11: Juntar e organizar pastas, sem Takeout (F-25)
- **Pedido:** "criar uma opção só de organização de imagens para eu poder escolher as pastas e direcionar para onde quero juntar todas em uma pasta só".
- **Antes:** só o passo 1 juntava pastas, e exigia a pasta dos zips do Takeout.
- **Depois:** botão "Juntar e organizar pastas" em Ferramentas: escolhe várias origens, o destino e a forma (ano e mês, só ano, ano/mês/dia ou tudo numa pasta só; opção de separar Fotos e Vídeos). "Ver o que vai acontecer" lê tudo uma vez (SHA-256 e data, em vários núcleos) e mostra quantos arquivos e quanto espaço, sem gravar; "Juntar agora" copia conferindo o SHA-256 (leitura e gravação), idêntica entra uma vez só, retirada do destino antes só volta se a pessoa marcar, disco cheio pausa. No fim pergunta se os originais vão para a quarentena (padrão "Não"; dá para desfazer).
- **Onde:** `juntar.py`, `janela_juntar.py`, `janela.py` (botão), `mover.py` (operação `juntar`), `manifesto.py` (schema 12: tabela `juntadas`), `tests/test_juntar.py`, `tests/test_janela_juntar.py`, `docs/escopo-juntar-pastas.md`.
- **Atenção:** o nome do arquivo segue a biblioteca (`15-03-2024 10h20m30 - IMG_1234.jpg`; sem data, o nome original). Pasta de sistema, disco inteiro, quarentena e área do programa não entram como origem (a proteção geral é o F-22). A forma fica gravada no manifesto do destino na primeira junção; destino com biblioteca do passo 1 vale como Ano/Mês.

## 2026-12-11: Botões para abrir as pastas durante o trabalho (F-19)
- **Pedido:** "criar botão para abrir as pastas a quais estão sendo salva as fotos durante o processo envio para quarentena, organização das pastas e demais processos".
- **Antes:** só "Abrir a quarentena", na aba Ferramentas, apagado enquanto havia trabalho.
- **Depois:** embaixo da barra de progresso, "Abrir a biblioteca" e "Abrir a quarentena", que funcionam com o trabalho rodando.
- **Onde:** `janela.py`, `tests/test_janela.py`.
- **Atenção:** na extração, as fotos novas ficam na área escondida e só vão para Ano/Mês no fim.

## 2026-12-11: Foto de 200 MP: miniatura, data e busca de repetidos (F-17)
- **Pedido:** "sim, corrige a miniatura das fotos grandes" e "conclui o F-17: datas e busca de repetidos também".
- **Antes:** foto acima de 179 milhões de pontos era recusada pelo Pillow: "sem miniatura", sem data do EXIF e fora da busca "parecida".
- **Depois:** o limite é tirado só enquanto a foto do usuário está aberta. O manifesto passa ao schema 11 e manda reler, uma vez, o que o cache dos duplicados tinha dado como "não abriu" ou "sem data" (o SHA-256 fica).
- **Onde:** `imagens.py` (novo), `datas.py`, `duplicados.py`, `validacao.py`, `janela_revisao.py`, `manifesto.py`, `tests/test_miniatura.py`.
- **Atenção:** o que já está na biblioteca não é datado de novo nem muda de pasta.

## 2026-12-11: Passo novo "Conferir e extrair" ligado na janela (F-14, Etapa 4; Etapa 7 do roteiro dos passos)
- **Pedido:** "sim, pule a Etapa 3 e faça a Etapa 4".
- **Antes:** a janela tinha 4 passos; cada foto era lida 3 vezes e só um núcleo trabalhava nos passos 1 a 3.
- **Depois:** 2 passos ("1. Conferir e extrair", "2. Ver o relatório"). O passo 1 mostra quanto falta gravar,
  pede confirmação, lê uma vez com a potência escolhida, põe o que é novo em Ano/Mês e pergunta da quarentena.
  Disco cheio pausa e pede para liberar espaço. Em Ferramentas: "Rearrumar em Ano/Mês" e "Medir a velocidade de
  novo". Textos que citavam os passos 2, 3 e 4 foram ajustados. A Etapa 3 do F-14 (vários núcleos no passo 3
  antigo) foi pulada por decisão do usuário: o passo novo o substitui.
- **Onde:** `janela.py`, `extracao.py` (resumos), `mover.py`, `rearrumacao.py`, `relatorio.py`, testes.
- **Atenção:** a linha de comando continua com `verificar`, `conferir` e `organizar` (sem comando `extrair`).
  A janela para escolher outro disco (Etapa 5 do roteiro) ainda não existe.

## 2026-12-11: Conferência antes da quarentena em vários núcleos (F-14, Etapa 2)
- **Pedido:** "faça o item F-14, Etapa 2" (conferência antes da quarentena, e o Desfazer).
- **Antes:** cada arquivo era lido de novo um por vez antes de ir para a quarentena.
- **Depois:** a leitura (SHA-256) usa a potência escolhida, nos repetidos e nos originais de pastas soltas; conferir,
  mover e gravar continuam um por vez, na mesma ordem, e o que mudou entre a leitura e a saída é lido de novo. No
  Desfazer a linha diz "esta etapa não ganha com mais núcleos": ele só troca arquivos de pasta.
- **Onde:** `organizacao.py` (`conferir_em_processos`), `tirar.py` e `mover.py` (`potencia=`), `janela.py`
  (`Tarefa.sem_ganho`), `tests/test_tirar.py`, `tests/test_mover.py`.
- **Atenção:** a linha de comando (`backup-fotos mover`) continua num núcleo.

## 2026-12-11: Preparação da revisão em vários núcleos (F-14, Etapa 1)
- **Pedido:** "quero que os nucleos sejam usados em todos os processos não só em alguns"; escopo aprovado ("aprovo",
  `docs/escopo-nucleos-todos.md`).
- **Antes:** a preparação da revisão lia um arquivo por vez, sem porcentagem e sem a linha de uso.
- **Depois:** usa a potência escolhida e a linha de uso, mesma revisão de um núcleo, com porcentagem e tempo restante;
  a linha diz quando "este disco não rende com mais de N".
- **Onde:** `revisao.py` (`montar(potencia=...)`), `duplicados.py` (`_ler_em_processos`), `janela.py`, `nucleos.py`
  (`limite_do_disco`), `tests/`.
- **Atenção:** quarentena, passo 3 e passo novo são as Etapas 2 a 4.

## 2026-12-11: A preparação da revisão guarda o que já leu (correção)
- **Pedido:** achado ao investigar por que a potência "não fazia diferença" (a fase em andamento era a preparação da
  revisão).
- **Antes:** o que a preparação lia só era gravado no fim; parar entre dois arquivos, ou o programa cair, perdia tudo.
- **Depois:** grava a cada 2 s e também ao parar ou dar erro.
- **Onde:** `src/backup_fotos/revisao.py` (`_ler_unidades`), `tests/test_revisao.py`.

## 2026-12-11: Linha de uso (processos e memória) na busca de repetidos (F-12)
- **Pedido:** "podia mostrar em algum pedacim do sistema aqui quantos nucleos de quantos está sendo usado e quanto de
  memória só o programa está usando"; escopo aprovado ("aprovo").
- **Antes:** não dava para saber quantos processos estavam trabalhando.
- **Depois:** embaixo do seletor, durante a busca: processos trabalhando, núcleos, teste de velocidade em andamento,
  memória do programa e memória livre.
- **Onde:** `src/backup_fotos/janela.py` (`texto_uso`), `nucleos.py` (`Potencia.trabalhando`,
  `memoria_do_programa`), `tests/`.

## 2026-12-11: Seletor de potência na janela (F-12, Etapa 3)
- **Pedido:** "sim, faça a Etapa 3 do F-12 agora".
- **Antes:** a janela buscava repetidos num núcleo; os vários núcleos só existiam no código.
- **Depois:** "Potência" (Normal, Forte, Extra forte) embaixo da barra e na janela de escolha da busca, começando em
  Normal, lembrado entre usos, trocável no meio; a busca usa vários processos; a tela avisa enquanto mede a velocidade
  do disco e avisa que solta + "girada ou espelhada" pode demorar.
- **Onde:** `src/backup_fotos/janela.py`, `janela_duplicados.py`, `tests/test_janela.py`.
- **Atenção:** o seletor ainda não vale para o passo 1 (Etapa 7 do `docs/roteiro-passos.md`, que usa o mesmo).

## 2026-12-11: Comparação das parecidas em vários núcleos (F-12, Etapa 2)
- **Pedido:** "faça o item F-12, Etapa 2".
- **Antes:** a busca "parecida" comparava as fotos num núcleo; na régua solta o tempo cresce com o quadrado.
- **Depois:** com `potencia` e 3.000 fotos ou mais, a comparação é repartida em pedaços de 500 entre processos (as
  impressões vão por memória dividida, sem arquivo no disco); mesmos grupos, na mesma ordem; pausa, parada e troca de
  nível no meio. A comparação não usa o limite medido na leitura do disco (`Potencia.so_processador`).
- **Onde:** `src/backup_fotos/duplicados.py` (`_Parecidas`, `_comparar_repartido`), `nucleos.py`,
  `tests/test_duplicados.py`.
- **Atenção:** a janela ainda não usa (Etapa 3).

## 2026-12-11: Vários núcleos para abrir os arquivos na busca de repetidos (F-12, Etapa 1)
- **Pedido:** "faça o item F-12, Etapa 1 (abrir os arquivos da busca de repetidos em vários núcleos".
- **Antes:** a busca de repetidos abria um arquivo por vez, num núcleo.
- **Depois:** com `potencia`, cada arquivo é aberto por um processo (`nucleos.py`, prioridade baixa); só o processo
  principal grava no manifesto; grupos, cache e erros iguais aos de um núcleo; pausa, parada e troca de nível no meio.
  A medida de velocidade da busca fica em `velocidade-duplicados.json`, separada da do passo 1.
- **Onde:** `src/backup_fotos/duplicados.py` (`buscar(potencia=...)`, `potencia()`), `tests/test_duplicados.py`.
- **Atenção:** a janela ainda não usa (o seletor de nível é a Etapa 3); a comparação das parecidas continua num núcleo
  (Etapa 2).

## 2026-12-11: Vários núcleos no passo 1 novo (F-04, Etapa 6)
- **Pedido:** "faça a Etapa 6 (vários núcleos, F-04)", na frente da Etapa 5; "faça a parte dos núcleos... em um módulo
  que a busca de repetidos possa reaproveitar depois".
- **Antes:** `extracao.extrair` lia um arquivo por vez, num núcleo.
- **Depois:** com `potencia`, cada arquivo é lido, conferido e gravado por um processo (Normal = metade dos núcleos,
  Forte = três quartos, Extra forte = o máximo útil; nunca todos), em prioridade baixa, limitado pela memória livre,
  com troca de nível, pausa e parada no meio; o máximo útil é medido na primeira rodada e guardado. Só o processo
  principal grava no manifesto; o resultado é igual ao de um núcleo. Arquivo que derrubar um processo fica anotado
  como erro de leitura e o passo segue.
- **Onde:** `src/backup_fotos/nucleos.py` (novo), `extracao.py`, `tests/test_nucleos.py`.
- **Atenção:** a janela e a linha de comando ainda não usam o passo 1 novo (Etapa 7). Sem `potencia`, `extrair` se
  comporta como antes.

## 2026-12-11: Mensagens mais claras na busca de repetidos (F-10)
- **Pedido:** "a mensagem nada sai do lugar pose melhorar neh"
- **Antes:** "nada sai do lugar" / "nada saiu do lugar" na busca, na revisão e na simulação da quarentena.
- **Depois:** o texto diz o que acontece com os arquivos ("só leitura: nada é movido nem apagado", "nenhum arquivo foi
  movido"). As mensagens de mover os originais e do Takeout não mudaram.
- **Onde:** `duplicados.py`, `janela.py`, `janela_duplicados.py`, `janela_revisao.py`, `tirar.py`.

## 2026-12-11: Verificar duplicados, Etapa 5: janela de revisão (F-10)
- **Pedido:** "Continue o roteiro docs/roteiro-duplicados.md: faça a Etapa 5"
- **Antes:** depois da busca só aparecia o resumo por tipo; revisar e tirar existiam apenas em código.
- **Depois:** abre a janela "Revisar repetidos" (cópias lado a lado com miniatura, sugestão, escolhas, regras de pasta,
  aceitar em massa os idênticos, exportar, mandar para a quarentena com confirmação). A janela de busca ganha "Continuar a
  revisão de <data>". A lista de Desfazer mostra também as operações feitas sem biblioteca.
- **Onde:** `janela_revisao.py` (novo), `janela.py`, `janela_duplicados.py`, `tests/test_janela.py`.
- **Atenção:** na lista de operações, as do registro sem biblioteca têm o identificador `sem-<id>`; nos testes da janela,
  `duplicados.PASTA_SEM_BIBLIOTECA` é sempre trocada (senão leriam a pasta do usuário).

## 2026-12-11: Verificar duplicados, Etapa 4: janela de pastas e busca (F-10)
- **Pedido:** "Continue o roteiro docs/roteiro-duplicados.md: faça a Etapa 4."
- **Antes:** a busca só existia em código; o botão "Procurar duplicados" da aba Ferramentas estava apagado.
- **Depois:** o botão abre a janela "Procurar duplicados": árvore dos discos internos e USB (e a biblioteca) com
  quadradinhos, filtros, 4 tipos de busca, rigor e "girada ou espelhada". A busca roda na janela principal com
  barra, Pausar, Continuar e Parar, e escreve o resumo por tipo. Ainda sem tela de revisão (Etapa 5).
- **Onde:** `janela_duplicados.py` (novo), `janela.py`, `duplicados.py` (`discos`, `subpastas`,
  `formatar_resumo`), `tests/test_janela.py`, `tests/test_duplicados.py`.
- **Atenção:** dentro de uma pasta marcada não dá para desmarcar uma subpasta (a busca não tem exclusões). A busca
  só usa a biblioteca como registro se o manifesto dela já existe; senão, a pasta do usuário.

## 2026-12-11: Verificar duplicados, Etapa 3: mover e desfazer (F-10)
- **Pedido:** "Continue o roteiro docs/roteiro-duplicados.md: faça a Etapa 3."
- **Antes:** a revisão só anotava a escolha (`fica`/`sai`); nada saía do lugar. Foto apagada da biblioteca era
  extraída de novo pelo passo 1.
- **Depois:** módulo novo `tirar.py`: leva para a quarentena (mesmo disco, nunca apaga) cada unidade marcada `sai`,
  inteira (pares não se separam), depois de reler e conferir pelo SHA-256 o que sai e a cópia que fica; registra
  como operação `duplicados` na lista das 10 últimas, com o mesmo Desfazer. Foto tirada da biblioteca ganha a
  anotação "tirada pelo usuário" (`biblioteca.tirada_em`, schema 10): o passo 1 não a traz de volta; o Desfazer
  devolve e limpa. Ainda sem janela nem comando.
- **Onde:** `src/backup_fotos/tirar.py` (novo), `mover.py` (tipo `duplicados` no desfazer e na lista),
  `manifesto.py` (schema 10), `extracao.py`, `organizacao.py`, `rearrumacao.py` (respeitam a anotação),
  `revisao.py` ("foi para a quarentena"), `tests/test_tirar.py` (novo), `tests/test_revisao.py` (migração espera a
  versão atual).
- **Atenção:** na operação `duplicados`, `operacao_itens.copia` é o **caminho completo** da cópia idêntica que ficou
  ('' quando não há), não o caminho relativo à biblioteca; sem biblioteca, o Desfazer é o do registro da pasta do
  usuário (`tirar.desfazer(None)`). O relatório (passo 4) ainda mostra a foto tirada como copiada.

## 2026-12-11: Verificar duplicados, Etapa 2: grupos e sugestão (F-10)
- **Pedido:** "Continue o roteiro docs/roteiro-duplicados.md: faça a Etapa 2."
- **Antes:** a busca gravava um grupo por tipo (os mesmos arquivos repetidos entre tipos), sem pares, sugestão nem
  escolhas.
- **Depois:** módulo novo `revisao.py`: um grupo por conjunto de cópias, pares juntos, sugestão de qual fica, pasta
  preferida e intocável, avisos de GPS/data/conteúdo sem cópia, aceitar em massa só o que é idêntico, "não são
  repetidas", guarda e continua, exportação HTML/CSV. Manifesto schema 9. Nada sai do lugar; ainda sem janela.
- **Onde:** `src/backup_fotos/revisao.py`, `src/backup_fotos/manifesto.py`, `tests/test_revisao.py`.
- **Atenção:** a escolha é por unidade (arquivo principal e os que andam junto). A Etapa 3 só pode mover o que está
  marcado `sai` e tem de reler e conferir antes (o SHA-256 dos arquivos de apoio não é calculado na revisão).

## 2026-12-11: Verificar duplicados, Etapa 1: busca e registro (F-10)
- **Pedido:** "Continue o roteiro docs/roteiro-duplicados.md: faça a Etapa 1 fura fila" (escopo aprovado em
  `docs/escopo-duplicados.md`).
- **Antes:** não havia como procurar fotos repetidas fora do Takeout nem fotos parecidas (não idênticas).
- **Depois:** módulo novo `duplicados.py` com a busca em pastas escolhidas: 4 tipos (idêntico pelo SHA-256; parecida
  pela impressão visual, com régua estrita/média/solta e a opção girada ou espelhada; rápida por nome + tamanho, sem
  abrir; mesma hora de captura, no mesmo segundo), 4 filtros (tamanho mínimo 50 KB, fotos/vídeos, só entre pastas
  diferentes, período), cache do que já foi lido e registro da busca e dos grupos no manifesto da biblioteca ou, sem
  biblioteca, no da pasta do usuário. Nada sai do lugar.
- **Onde:** `src/backup_fotos/duplicados.py` (novo), `manifesto.py` (schema 8: `dup_impressoes`, `dup_buscas`,
  `dup_grupos`, `dup_membros`), `tests/test_duplicados.py` (novo), `tests/test_rearrumacao.py` (o teste de migração
  do schema 6 passou a esperar a versão atual).
- **Atenção:** ainda sem janela, comando ou revisão (Etapas 2 a 5). Os grupos de tipos diferentes podem repetir os
  mesmos arquivos (uma cópia idêntica também é "parecida"): juntar e apresentar é a Etapa 2. A régua solta compara
  muito mais pares (lenta em dezenas de milhares de fotos).

## 2026-12-10: Fim do passo 1: casar, datar e trocar de pasta; acrescentar só o novo (F-05 e F-08, Etapa 4)
- **Pedido:** "aceito todas as sugestões prossiga Continue o roteiro docs/roteiro-passos.md: faça a Etapa 4" (escopo
  em `docs/escopo-passos.md`: "No fim: casa foto↔JSON, data cada foto e só troca de pasta (mesmo disco, sem copiar de
  novo) para `AAAA\MM - mês\`"; "foto já colocada nunca muda de lugar").
- **Antes:** `extracao.extrair` deixava as fotos na área escondida (`.backup-fotos\extraidos`), sem pasta.
- **Depois:** no fim da leitura, `extrair` casa cada foto com o JSON, grava o estado de cada arquivo (copiar,
  duplicata, corrompido, ignorado; a conta fecha), escolhe a data e troca de pasta só o que é novo, da área para
  `AAAA\MM - mês\` (`Sem data\`, `Lixeira do Google\`), pondo a data da foto como data de modificação. O que já está
  na biblioteca não muda; nome novo igual a um que existe ganha ` (2)`. Cada troca é anotada antes; se o programa
  cair no meio, a próxima execução acerta pelo disco (conferindo o SHA-256). Foto que sumiu da biblioteca volta.
  Cópia que sobrou na área e já está na biblioteca sai da área (sugestão aceita). Gera o relatório e conta os
  originais de pastas soltas que podem ir para a quarentena (`Resultado.quarentena`), para quem chama fazer a
  pergunta. A biblioteca montada é igual à dos passos 1 a 3 antigos (teste compara arquivos, datas e estados).
- **Onde:** `extracao.py` (`_acertar_biblioteca`, `_colocar`, `_limpar_area`, parâmetro `fuso`, campos novos no
  `Resultado`); `conferencia.py` (`separar_e_gravar`, tirada do `conferir` para os dois fluxos usarem);
  `tests/test_extracao.py`; nota de medição no `docs/roteiro-passos.md`; F-09 na fila.
- **Atenção:** ainda sem janela nem comando (Etapa 7). Numa biblioteca do formato antigo, o que já está nas pastas
  `0001 - ...` fica lá (use `backup-fotos rearrumar`); só o novo entra em Ano/Mês. Foto que o usuário apagou da
  biblioteca de propósito volta na próxima execução (como no passo 3 de hoje).

## 2026-12-10: Leitura única: conferir e extrair na mesma leitura, num núcleo (F-05, Etapa 3)
- **Pedido:** "Continue o roteiro docs/roteiro-passos.md: faça a Etapa 3" (escopo aprovado em `docs/escopo-passos.md`:
  "O passo 1 lê cada zip e cada pasta solta uma vez; nessa leitura testa o CRC, calcula o SHA-256, confere o conteúdo,
  lê a data do começo do arquivo e grava numa área escondida da biblioteca, conferindo a cópia pelo SHA-256").
- **Antes:** cada foto era lida 3 vezes de dentro dos zips (passo 1: CRC e SHA-256; passo 2: conteúdo; passo 3: data
  e cópia).
- **Depois:** existe a função `extracao.extrair(pasta_zips, destino, pastas_soltas)`, que lê cada arquivo **uma vez**
  e, nessa leitura, testa o CRC, calcula o SHA-256, descobre o tipo, confere a foto/vídeo, lê a data de dentro (EXIF ou
  `mvhd`) e a do JSON, e grava a foto ou o vídeo em `<biblioteca>\.backup-fotos\extraidos\<2 letras>\<SHA-256>`,
  conferindo a cópia gravada pelo SHA-256. Conteúdo idêntico é gravado uma vez; o que já está na área ou na biblioteca
  não é gravado de novo, e o que já foi conferido antes (mesmo CRC e tamanho) só tem o CRC e o SHA-256 conferidos (não
  abre a foto de novo). Foto com defeito não entra. `extracao.estimar` mede pelo índice dos zips quanto falta gravar;
  sem espaço (com 1 GiB de folga) recusa antes de ler; durante, com menos de 1 GiB livre, pausa e avisa (`ao_encher`,
  com o `Controle`) ou para com `DiscoCheio`; "disco cheio" do Windows no meio de um arquivo apaga a cópia pela metade,
  pausa e lê de novo. Parar no meio guarda o que terminou, e a próxima execução lê só o que faltou (até dentro do mesmo
  zip). A data gravada é a mesma que o passo 3 de hoje lê (teste compara os dois).
- **Onde:** `extracao.py` (novo); `inventario.py` (`percorrer_pasta`, `carregar_fontes`, `defeito`, `tipo_do_zip`,
  `marcar_ilegivel`, `marcar_repetido` extraídos para os dois fluxos usarem); testes em `tests/test_extracao.py`.
- **Atenção:** ainda não está na janela nem na linha de comando (Etapa 7); os passos 1, 2 e 3 de hoje continuam como
  estavam. O que está na área escondida ainda não tem pasta: casar com o JSON, escolher a data e trocar para
  `AAAA\MM - mês\` é a Etapa 4. Foto com defeito no conteúdo é lida de novo a cada execução (o verificador pode ter
  melhorado, F-07), como no passo 2. A estimativa conta arquivo sem extensão conhecida (ex.: `.txt`) até ele ser lido
  uma vez. Manifesto continua no schema 7 (as colunas que já existiam bastam).

## 2026-12-10: Rearrumar a biblioteca já copiada em Ano/Mês, com desfazer; manifesto schema 7 (F-08, Etapa 2)
- **Pedido:** "Continue o roteiro docs/roteiro-passos.md: faça a Etapa 2" (escopo aprovado em
  `docs/escopo-passos.md`: "Rearrumar a biblioteca atual (20.102 arquivos) para Ano/Mês: simulação antes, troca de
  pasta e de nome no mesmo disco, uma operação na lista de Ferramentas com Desfazer").
- **Antes:** a biblioteca copiada no formato antigo (pastas `0001 - ...`, nomes com número de ordem) ficava como
  estava: o plano gravado é fixo depois da primeira cópia. Manifesto no schema 6.
- **Depois:** `backup-fotos rearrumar [--destino D] [--simular] [--sim]` mostra a simulação (quantos mudam,
  exemplos `antigo → novo`, as pastas que ficam) e, confirmado, troca cada arquivo de pasta e de nome no mesmo
  disco (sem copiar de novo) para o plano Ano/Mês, com a data que já está no manifesto. O que já está em Ano/Mês
  fica; nome novo nunca repete um arquivo que já existe (ganha ` (2)`); arquivo com tamanho diferente do conferido
  não é mexido; o que está no plano sem cópia só muda no manifesto. Cada troca é anotada antes de acontecer
  (operação `rearrumar` na mesma lista das 10 últimas do F-03) e o "Desfazer" (`backup-fotos desfazer` ou a lista da
  janela) põe tudo de volta no nome antigo. Se o programa cair no meio, a próxima rearrumação, o desfazer, o passo
  3 e a quarentena acertam o manifesto pelo disco antes de seguir (o passo 3 não copia de novo o que só mudou de
  nome). Pastas que ficam vazias saem (só `rmdir`). O relatório é refeito depois. Manifesto no **schema 7**:
  `biblioteca.parte` (tudo o que existe fica na parte 1; base da Etapa 5) e `operacao_itens.novo`; o schema 6
  migra sozinho. O desfazer da quarentena, quando recria um original apagado da quarentena, usa a cópia onde ela
  está hoje (depois de rearrumada).
- **Onde:** `rearrumacao.py` (novo), `manifesto.py`, `mover.py` (tipo `rearrumar`, `Operacao.tipo`,
  `ResultadoDesfazer.tipo`, desfazer da quarentena pela cópia atual), `organizacao.py` (`pasta_de`, `sobra_do_nome`,
  acerto no começo do passo 3), `cli.py` (`rearrumar`; `desfazer` com o texto da rearrumação), `janela.py` (lista
  "Desfazer" e confirmação com o texto da rearrumação); testes em `tests/test_rearrumacao.py`.
- **Atenção:** ainda não há botão "Rearrumar" na janela (Etapa 7 do roteiro); por enquanto só pela linha de
  comando. Uma operação de rearrumação desfeita e refeita gera outra linha na lista das 10 últimas.

## 2026-12-10: Pastas Ano/Mês no plano da biblioteca (F-08, Etapa 1 do roteiro do passo único)
- **Pedido:** "essa forma de escolher por datas está meio estranho"; escopo aprovado em `docs/escopo-passos.md`
  ("Continue o roteiro docs/roteiro-passos.md: faça a Etapa 1").
- **Antes:** pastas numeradas em ordem cronológica com até 1000 arquivos (`0001 - 05-01-2018 a 04-03-2021`),
  `NNNN - sem data` e `Lixeira do Google 2`... a cada 1000; arquivo `0001 - 02-03-2015 14h22m33 - IMG_1234.jpg`.
- **Depois:** a pasta do ano e, dentro, uma por mês (`2023\07 - julho\`), o mês inteiro numa pasta (a regra das
  1000 deixou de existir); no fim `Sem data\` e `Lixeira do Google\` (uma pasta só). Arquivo
  `15-07-2023 14h22m33 - IMG_1234.jpg`, sem número de ordem; sem data, o nome original; nome igual na mesma pasta
  ganha ` (2)`. O plano recebe os caminhos já ocupados, para o "acrescentar" (Etapa 4) nunca repetir um nome. O
  resumo do passo 3 e o relatório não falam mais de "pastas com mais de 1000".
- **Onde:** `organizacao.py` (`nome_da_pasta`, `nome_do_arquivo`, `_grupos`, `planejar`, `_contar`), `relatorio.py`,
  `cli.py` (ajuda do `organizar`); testes em `test_organizacao.py`, `test_relatorio.py`, `test_janela.py`.
- **Atenção:** só vale para biblioteca que ainda não teve cópia: o plano gravado fica fixo depois da primeira cópia,
  então a biblioteca real (20.102 arquivos no formato antigo) não muda até a rearrumação da Etapa 2. Os documentos
  antigos (`docs/roteiro-mvp.md`, `docs/escopo-menu.md`, `AGENTS.md`) ainda descrevem a regra das 1000: ficam para
  a Etapa 7 do roteiro.
 "corrompido" em vídeo e lixeira do Google em pasta separada (F-07)
- **Pedido:** teste real do passo 2 com 1.340 "corrompidos", todos vídeo; e "aceito a Recomendo: que entrem numa
  pasta separada, 'lixeira do Google', e não nas pastas por data."
- **Antes:** vídeo inteiro com dados a mais depois das caixas (rodapé `SEFT` dos celulares Samsung, sobra dos
  vídeos do WhatsApp) era acusado de "arquivo cortado" e ficaria fora da biblioteca; rodar o passo 2 de novo não
  relia o que já tinha sido conferido; o que estava na lixeira do Google entrava nas pastas por data como
  qualquer outra foto.
- **Depois:** com `moov` e `mdat` inteiros (ou `meta`, na foto HEIC), o que vem depois e não é caixa de verdade
  é sobra e o vídeo passa; sobra no lugar de parte do vídeo continua defeito ("falta moov"). Cada passo 2 confere
  de novo o que tinha dado defeito. Na escolha da cópia que fica, a da lixeira do Google perde para a de fora;
  o que só existe na lixeira vai para a pasta `Lixeira do Google`, depois das pastas por data.
- **Onde:** `validacao.py` (`CaixasBMFF`), `conferencia.py` (`conferir`), `duplicatas.py` (`da_lixeira`,
  `_preferencia`, `separar`), `organizacao.py` (`_grupos`, `planejar`); testes em `test_validacao.py`,
  `test_conferencia.py`, `test_organizacao.py`.
- **Atenção:** o plano das pastas fica fixo depois da primeira cópia (até a M8); como o passo 3 ainda não rodou no
  Takeout real, nada já copiado muda. A sobra só é aceita no fim: uma "caixa" estranha antes de `moov` e `mdat`
  continua defeito.

## 2026-12-10: Quarentena no lugar da Lixeira, com desfazer das 10 últimas (F-03)
- **Pedido:** "implementar o F-03, quarentena com desfazer das 10 últimas e pergunta depois da cópia"
  (escopo aprovado em `docs/escopo-quarentena.md`).
- **Antes:** o "Mover" mandava os originais de pastas soltas para a Lixeira do Windows (que apaga de vez arquivo
  grande demais para ela, e não existe em pendrive e cartão); o passo 3 tinha a escolha "Copiar"/"Mover"; o
  desfazer só alcançava a última operação e recriava o original copiando da biblioteca.
- **Depois:** os originais vão para a pasta `Quarentena backup-fotos` na raiz do mesmo disco, numa subpasta com a
  data e hora da operação e o caminho de antes (só troca de pasta: instantânea, sem limite de tamanho). O passo 3
  sempre copia e, depois da cópia conferida, pergunta "Mandar N originais (X) para a quarentena?" com "Não" como
  padrão. A aba Ferramentas lista as 10 últimas operações; cada uma pode ser desfeita (os arquivos voltam da
  quarentena para o lugar, com a mesma data e conteúdo). Mostra quanto a quarentena ocupa e abre a pasta no
  Explorer; o programa nunca apaga a quarentena. Se o usuário apagou a quarentena, o desfazer recria pela cópia
  da biblioteca e avisa. `backup-fotos desfazer` ganhou `--operacao N` e `--listar`.
- **Onde:** src/backup_fotos/quarentena.py (novo), mover.py, manifesto.py (schema 6: `operacoes.pasta`,
  `operacao_itens.quarentena`), inventario.py (ignora a quarentena), cli.py, janela.py; lixeira.py removido;
  tests/test_mover.py, tests/test_janela.py, tests/conftest.py (`base_curta`, `quarentena_de_teste`).
- **Atenção:** o manifesto migra sozinho para o schema 6 na primeira abertura. Os testes da janela agora usam uma
  biblioteca padrão dentro da pasta do teste (antes abriam o manifesto da biblioteca de verdade em
  `Pictures\Fotos organizadas`). A criação da pasta na raiz de um disco de verdade ainda não foi testada.

## 2026-12-10: Mover com segurança, Lixeira e desfazer (F-02 M5)
- **Pedido:** "Continue o docs/fila.md: faça a M5 do F-02".
- **Antes:** o passo 3 só copiava; os originais das pastas soltas ficavam sempre no lugar, e o botão "Desfazer a
  última operação" aparecia apagado ("Em breve.").
- **Depois:** o passo 3 tem a escolha "Copiar" (padrão) ou "Mover". Em "Mover", depois da cópia o programa mostra
  quais originais de pastas soltas já estão na biblioteca e, com a confirmação, manda cada um para a Lixeira do
  Windows, conferindo antes o SHA-256 do original e da cópia. Zips, JSON, outros arquivos e corrompidos nunca saem
  do lugar. Cada envio fica registrado no manifesto; "Desfazer a última operação" (janela) ou `backup-fotos
  desfazer` põe cada original de volta, copiado da biblioteca e conferido, com a data de antes. Linha de comando:
  `backup-fotos mover` e `backup-fotos desfazer` (simulação, pergunta; `--simular`, `--sim`).
- **Onde:** src/backup_fotos/mover.py e lixeira.py (novos); manifesto.py (schema 5: tabelas `operacoes` e
  `operacao_itens`); cli.py (comandos `mover` e `desfazer`); janela.py (modo Copiar/Mover, ferramenta Desfazer);
  tests/test_mover.py (novo), tests/test_janela.py.
- **Atenção:** o desfazer não tira o arquivo da Lixeira: ele copia de volta da biblioteca (a cópia na Lixeira
  continua lá). Disco sem Lixeira (pendrive, cartão, rede) nunca tem arquivo mexido. Os testes trocam a Lixeira por
  uma pasta; o envio real só foi testado com um arquivo sintético.

## 2026-12-10: Passos 3 e 4, organizar por data e relatório (F-02 M4 + F-01 Etapas 5 a 7)
- **Pedido:** "Continue o docs/fila.md: faça a M4 do F-02".
- **Antes:** os botões "3. Organizar por data" e "4. Ver o relatório" apareciam apagados ("Em breve."). O programa
  sabia o que copiar, mas não copiava nada, não sabia a data de cada foto e não gerava relatório.
- **Depois:** o passo 3 (botão e `backup-fotos organizar`) descobre a data de cada foto (EXIF → JSON do Google →
  dados do vídeo → nome do arquivo → sem data), monta as pastas em ordem cronológica (até 1000, sem separar um dia,
  nomes com data BR) e copia cada foto direto do zip, conferindo o SHA-256 do que leu e da cópia gravada. Na janela,
  primeiro roda a simulação e pergunta antes de copiar; na linha de comando, `--simular` mostra o plano. O passo 4
  (botão e `backup-fotos relatorio`) gera o relatório HTML e o CSV e abre no navegador; ele também é gerado no fim do
  passo 3.
- **Onde:** src/backup_fotos/datas.py, organizacao.py, relatorio.py (novos); cli.py (comandos `organizar` e
  `relatorio`); janela.py (passos 3 e 4 ativos, `Tarefa.depois`, `confirmar`); duplicatas.py (estado `copiado`);
  conferencia.py (passo 2 de novo não desfaz o `copiado`); manifesto.py (schema 4: tabela `biblioteca`, colunas
  `conteudos.data_conteudo/origem_conteudo/data_lida_em` e `arquivos.data_json`, com migração); testes novos em
  tests/test_datas.py, tests/test_organizacao.py, tests/test_relatorio.py; tests/conftest.py (EXIF e `mvhd`
  sintéticos).
- **Atenção:** depois da primeira cópia o plano das pastas fica fixo: fotos novas na mesma biblioteca são recusadas
  até a rodada nova (M8). O fuso é o do Windows (hoje "Brasil Central", UTC-4), sem o histórico de horário de verão.
  Nada na biblioteca é substituído: arquivo com o mesmo nome e outro conteúdo vira falha listada. Manifesto gravado
  por esta versão não abre em versão antiga do programa.

## 2026-12-10: Passo 2, conferir o conteúdo e tirar duplicados (F-02 M3 + F-01 Etapas 3 e 4)
- **Pedido:** "Continue o docs/fila.md: faça a M3 do F-02".
- **Antes:** o botão "2. Extrair e tirar duplicados" aparecia apagado ("Em breve."). Só o CRC dos zips era
  testado; ninguém conferia se o conteúdo era mesmo uma foto inteira, nem quais arquivos eram repetidos.
- **Depois:** o passo 2 (botão na janela e `backup-fotos conferir`) lê de novo cada foto e vídeo, confere o
  conteúdo pelo formato real (estrutura + decodificação com Pillow/pillow-heif), calcula o SHA-256 das pastas
  soltas, separa os duplicados e dá a cada arquivo um estado: copiar, duplicata, corrompido ou ignorado (a conta
  fecha). O resumo mostra o espaço que a biblioteca vai ocupar e o espaço livre. Nada é copiado ainda.
- **Onde:** src/backup_fotos/validacao.py, duplicatas.py, conferencia.py (novos); cli.py (comando `conferir`);
  janela.py (passo 2 ativo, `Tarefa` comum aos passos 1 e 2); inventario.py (`Medidor` público; pasta solta guarda
  o SHA-256 de arquivo que não mudou); manifesto.py (schema 3: tabela `conteudos`, colunas `mtime_ns`, `album`,
  `situacao`, `motivo`, `duplicata_de`, com migração); pyproject.toml (Pillow e pillow-heif); testes novos em
  tests/test_validacao.py e tests/test_conferencia.py.
- **Atenção:** a conferência é rígida: JPEG sem o marcador de fim conta como corrompido, e corrompido não é copiado
  (decisão pendente em `docs/PENDENCIAS.md`). O passo 2 vale só para a última verificação; rodar o passo 1 de novo
  pede o passo 2 de novo (que não relê o que já foi conferido). Manifesto gravado por esta versão não abre em
  versão antiga do programa.

## 2026-12-09: Casamento de cada foto com o seu JSON (F-01 Etapa 2)
- **Pedido:** "Continue o docs/fila.md: faça a Etapa 2 do F-01".
- **Antes:** a verificação só testava o CRC e guardava o SHA-256; não sabia o que era foto, vídeo ou JSON, nem
  qual JSON era de qual foto.
- **Depois:** no fim da verificação, cada arquivo ganha um tipo (foto, vídeo, JSON, JSON de álbum, outro) e cada
  foto ou vídeo é casado com o seu JSON, pelas regras de nome do Takeout (corte em 51 caracteres, `(n)`, versão
  editada, foto com movimento, mesma foto em outra pasta). O resumo mostra quantas têm JSON, quantas não têm e
  avisa os JSON órfãos (sinal de parte do Takeout faltando).
- **Onde:** src/backup_fotos/casamento.py (novo), inventario.py (chama a Etapa 2 e mostra no resumo),
  manifesto.py (schema 2: colunas `tipo`, `formato`, `json_id`, `casamento` em `arquivos`, com migração);
  tests/test_casamento.py (novo).
- **Atenção:** o casamento é refeito inteiro a cada verificação (só nomes, menos de 1 s para 50 mil arquivos); o
  tipo de arquivo sem extensão é lido do zip só uma vez. JSON emprestado (`mesmo_conteudo`) não tira o JSON da
  lista de órfãos da pasta dele. Manifesto gravado por esta versão não abre em versão antiga do programa.

## 2026-12-09: Barra de progresso, pausar, continuar e parar na janela (F-02 M2)
- **Pedido:** "faça a M2 do item F-02 (progresso, pausar, retomar".
- **Antes:** a janela mostrava só o arquivo atual na linha de status; para parar, só fechando a janela.
- **Depois:** barra de progresso geral (pelo tamanho dos zips), porcentagem no título da janela, tempo
  restante estimado sem contar as pausas, e botões "Pausar"/"Continuar" e "Parar". Pausar segura o trabalho
  no ponto seguro seguinte (no máximo 1 MiB lido); "Parar" guarda o que terminou e a próxima verificação
  continua dali. A verificação pela linha de comando não mudou.
- **Onde:** src/backup_fotos/controle.py (novo), inventario.py (`Progresso` com bytes, `_Medidor`, `cancelar`
  aceita `Controle`), janela.py; tests/test_controle.py (novo), test_inventario.py, test_janela.py.
- **Atenção:** a retomada depois de fechar o programa é por zip inteiro: o zip que estava no meio é lido de
  novo do começo (até ~10 GB). `inventario.Cancelado` agora vem de `controle.py` (mesmo nome, reexportado).
  `inventario._numero` virou `inventario.numero` (usado pela janela).

## 2026-12-09: Passo 1 "Verificar o Takeout" e janela clicável base (F-02 M1 + Etapa 1)
- **Pedido:** "faça o item F-02 (menu clicável), etapa M1 do docs/escopo-menu.md, junto com a Etapa 1 do
  docs/roteiro-mvp.md (inventário e integridade dos zips".
- **Antes:** o programa só tinha `backup-fotos --help/--version`.
- **Depois:** comando `backup-fotos verificar` e janela (`backup-fotos-janela.exe`) com o passo 1 funcionando:
  testa o CRC de cada arquivo dos zips (lendo o zip direto) e guarda o SHA-256, marca zip ilegível e zip
  repetido, aceita zip de álbum, lista as pastas soltas depois dos zips e grava tudo no manifesto SQLite da
  biblioteca. Segunda execução não relê zip já verificado; parar no meio guarda o que terminou. Passos 2 a 4 e
  as Ferramentas aparecem apagados com "Em breve.".
- **Onde:** src/backup_fotos/inventario.py, manifesto.py, janela.py, cli.py; pyproject.toml (atalho da janela);
  tests/conftest.py, test_inventario.py, test_janela.py.
- **Atenção:** subpastas da pasta dos zips entram automaticamente como pastas soltas (menos a biblioteca e
  pastas de sistema). O manifesto fica em `<biblioteca>\.backup-fotos\`. Ainda não rodou no Takeout real (Etapa 8).

## 2026-12-09: Takeout real analisado, pastas soltas e escopo do menu clicável
- **Pedido:** "registra os ajustes no roteiro, as pastas soltas no fim do processamento junta tudo"; "um menu
  clicável com várias opções... com opção de mover arquivos ou copiar... se apaga os itens para não ficar duplicados".
- **Antes:** roteiro pensado para partes de 4 GB numeradas e pastas "Photos from"; só zips como entrada; regra
  "o programa não apaga nada"; só linha de comando.
- **Depois:** roteiro com os achados do Takeout real (partes de 10 GB renomeadas, zip repetido, JSON
  `.supplemental-metadata` cortado, "Fotos de AAAA", arquivos sem extensão); pastas soltas lidas no fim e juntadas;
  escopo do menu aprovado (janela Tkinter, 4 passos + Ferramentas); regra muda para "zips nunca apagados; o resto
  só para a Lixeira, por ação do usuário, após conferência por hash". Nenhum código mudou ainda.
- **Onde:** docs/roteiro-mvp.md, docs/escopo-menu.md, docs/fila.md, AGENTS.md.
- **Atenção:** a janela anda junto com o roteiro (M1 = Etapa 1); reconhecimento de rostos ficou fora (V2).

## 2026-11-06: Etapa 0 do MVP (esqueleto) e dia com mais de 1000 fotos
- **Pedido:** "deixar essa pasta passar de 1000, prossiga da melhor maneira".
- **Antes:** sem código; caso do dia com mais de 1000 fotos em aberto.
- **Depois:** dia com mais de 1000 fotos fica inteiro numa pasta; pacote Python com CLI `backup-fotos`, venv, pytest + ruff, `check.py`.
- **Onde:** pyproject.toml, src/backup_fotos/, tests/, check.py, .gitignore, AGENTS.md, docs/roteiro-mvp.md.
- **Atenção:** a CLI ainda não tem comandos de trabalho; chegam a partir da Etapa 1.

## 2026-11-06: Regra de organização das pastas
- **Pedido:** "a pasta deve ter até 1000 fotos... fotos do mesmo dia devem ficar juntas... renomeia as pastas para informar o de dia x até y... datas padrão br".
- **Antes:** proposta de blocos fixos de 1000 com datas aaaa-mm-dd.
- **Depois:** até 1000 por pasta sem dividir um dia; pasta `0001 - dd-mm-aaaa a dd-mm-aaaa`; arquivo `0001 - dd-mm-aaaa HHhMMmSS - nome.ext`.
- **Onde:** docs/roteiro-mvp.md.
- **Atenção:** dia com mais de 1000 fotos ainda sem decisão.

## 2026-11-06: Objetivo, stack e roteiro do MVP definidos
- **Pedido:** programa local que leia o backup do Google Fotos, avalie a integridade, extraia tudo e organize numa pasta única; separar pessoas/prints fica para o V2.
- **Antes:** objetivo e stack "a definir".
- **Depois:** Python CLI + relatório HTML; saída em subpastas por quantidade em ordem cronológica; Takeout em .zip de 4 GB; roteiro em 9 etapas.
- **Onde:** AGENTS.md, docs/roteiro-mvp.md, docs/PENDENCIAS.md.
- **Atenção:** a API do Google Fotos não lê a biblioteca inteira (desde 31/03/2025); a completude é verificada pelo Takeout.

## 2026-11-06: Projeto iniciado com o padrão de orientações
- **Pedido:** /iniciar-projeto na pasta vazia "backup de fotos".
- **Antes:** pasta vazia, sem git.
- **Depois:** `git init`; CLAUDE.md, AGENTS.md, docs/, .claude/ (settings + skills retomar/fechar-sessao), .gitignore e .local/sessoes-ativas.md copiados do modelo.
- **Onde:** raiz do projeto.
- **Atenção:** objetivo e stack ainda a definir (ver docs/PENDENCIAS.md); nada commitado.
