# Roteiro: MVP de extração e organização do Google Takeout (Fotos)

## Por quê

Extrair o backup do Google Fotos (Takeout) com ferramentas comuns corrompe arquivos e espalha as fotos em
pastas por ano e álbum, com duplicatas e metadados em `.json` separados. O MVP garante uma extração **íntegra
e verificável** para uma pasta única organizada. A separação entre fotos com pessoas e prints/aleatórias é o **V2**,
fora deste roteiro.

## Regras (invariantes)

1. **A origem nunca é alterada sem pedido.** Os zips e as pastas de entrada são só leitura no processamento. **Os zips
   nunca são apagados.** Outros arquivos só saem do lugar para a **quarentena do programa** no mesmo disco (nunca
   exclusão definitiva; quem apaga a quarentena é o usuário) por ação explícita do usuário, depois de a cópia ser
   conferida por SHA-256, com simulação antes e registro para desfazer (decisão de 2026-12-09, `docs/escopo-menu.md`;
   a Lixeira foi trocada pela quarentena em 2026-12-10, `docs/escopo-quarentena.md`).
2. **Ler os `.zip` direto**, sem depender da extração do Windows. O CRC de cada arquivo é testado.
3. **Toda cópia é conferida:** o SHA-256 da cópia tem de bater com o do conteúdo de origem. Se não bater, a cópia é refeita ou marcada como falha.
4. **Nada some em silêncio:** todo arquivo de entrada termina em exatamente um destes estados: `copiado`,
   `duplicata`, `corrompido`, `ignorado (motivo)`. O relatório fecha a conta: entrada = soma dos estados.
5. **Execução retomável e idempotente:** o progresso fica num manifesto local (SQLite). Rodar de novo não duplica nada.
6. **Simulação (`--dry-run`)** antes de copiar de verdade.
7. **Espaço em disco** é conferido antes de copiar: o programa recusa se não houver espaço livre suficiente.

## Decisões tomadas (2026-11-06)

- **Stack:** Python local (3.14 instalado), só linha de comando. A saída visual é um **relatório HTML estático** gerado
  pelo programa, sem servidor.
- **Formato do Takeout:** `.zip` em partes de 4 GB, só o produto Google Fotos (ver "Como baixar" abaixo).
- **Comparação com a conta do Google:** desde 31/03/2025 a API do Google Fotos não lê mais a biblioteca inteira.
  A completude é verificada pelo próprio Takeout (CRC, pares foto↔JSON, contagem por ano, partes dos zips) e o
  total é comparado manualmente com o número que o Google Fotos mostra. A amostragem pelo Picker API fica como ideia guardada.
- **Organização da saída (confirmada pelo usuário em 2026-11-06):**
  - Pasta única de destino com subpastas em ordem cronológica pela data em que a foto foi tirada.
  - **No máximo 1000 fotos por subpasta.**
  - **Fotos do mesmo dia nunca se separam:** se o próximo dia não couber na pasta atual, ela é fechada com
    menos de 1000 e o dia inteiro vai para a próxima.
  - **Datas no padrão brasileiro (dd-mm-aaaa)**, com hífen porque o Windows não aceita `/` em nomes.
  - Nome da pasta: `0001 - 02-03-2015 a 10-01-2016`; se for um único dia: `0005 - 25-12-2019`. O número na
    frente mantém a ordem, porque a data no padrão brasileiro não ordena sozinha.
  - Nome do arquivo: `0001 - 02-03-2015 14h22m33 - IMG_1234.jpg` (número sequencial dentro da pasta, para
    ordenar). A data de modificação do arquivo também recebe a data da foto.
  - **Dia com mais de 1000 fotos:** fica inteiro numa pasta só, que passa de 1000 (decisão do usuário,
    2026-11-06). É a única exceção ao limite e o relatório lista essas pastas.
- **Data da foto, em ordem de prioridade:** EXIF → `photoTakenTime` do JSON → data no nome do arquivo → sem data
  (vai para pastas `sem data` no fim, também com no máximo 1000). O relatório informa a origem da data de cada arquivo.

## Decisões tomadas (2026-12-09)

- **Pastas soltas entram no fim (decisão do usuário):** pastas com fotos fora de zip (ex.: `(pasta solta do Takeout)`) são lidas **depois** dos zips, no mesmo processamento, e se juntam a tudo: passam pela mesma
  deduplicação, data de captura e organização. Arquivo de pasta solta que já veio num zip vira `duplicata`. Arquivos que
  não são foto nem vídeo (ex.: bancos do digiKam `*.db`) viram `ignorado (não é mídia)`. Continuam só leitura (regra 1).
- **Zip repetido:** dois zips com o mesmo conteúdo contam uma vez só; o segundo aparece no relatório como zip repetido.
- **Completude sem numeração:** como o navegador renomeia as partes, a falta de uma parte não é detectada pelo número.
  Sinais usados: JSON sem mídia (órfão), contagem por ano e o total comparado com o que o Google Fotos mostra.

## Achados no Takeout real (E:\Takeout, análise só de leitura em 2026-12-09)

Base para os testes sintéticos das etapas 1 a 6. Nenhuma foto real entra no repositório.

| Achado | Números | Afeta |
|---|---|---|
| Partes de ~10 GB (não 4 GB), todas abrem, compressão deflate (padrão), CRC por amostra OK (204 de 204) | 33 zips do Takeout + 1 zip de álbum | Etapa 1 |
| Nomes renomeados pelo navegador: `takeout-…-3-005 (1…5).zip`, `takeout-…-3-023 (1…24).zip`; numeração não indica parte faltando | 4 + 5 + 24 zips | Etapa 1 |
| Zip baixado duas vezes: `…-3-023 (1).zip` e `…-3-023 (2).zip` são idênticos | 1.772 entradas, ~10 GB | Etapa 1 |
| Pastas por ano em português: `Takeout/Google Fotos/Fotos de AAAA/` (não "Photos from") | 2017 a 2026 | Etapa 4 |
| JSON no formato novo `<mídia>.supplemental-metadata.json`, cortado em várias formas: `.supplemental-metadat.json`, `.suppleme.json`, `.s.json`, `.json`; com nome longo o próprio nome da mídia é cortado (`Screenshot_…_com.google..json`); `(n)` vai antes do `.json` | ~23,5 mil JSON; ~3,3 mil mídias sem par por regras simples (ex.: `20190922_154849 (2).jpg`) | Etapa 2 |
| Arquivos sem extensão: tipo detectado pelo conteúdo | 53 (52 mp4, 1 jpg) | Etapas 2 e 3 |
| Zip de álbum compartilhado fora do padrão Takeout (`3 Anos Exemplo-3-001.zip`): sem JSON, pasta própria na raiz | 40 arquivos | Etapas 1, 2 e 5 |
| Nomes de álbum com acento vieram com `�` gravado pelo próprio Google (zip marcado como UTF-8) | ex.: `(pasta solta)` | Etapa 4 (só o vínculo com álbuns) |
| Tipos: jpg 20.513, heic 3.721, mp4 3.069, jpeg 152, png 45, dng 16, gif 7; DNG não é decodificado pelo Pillow (validação própria) | ~27 mil mídias | Etapa 3 |
| Duplicatas álbum × ano | ~27 mil caminhos → ~20,1 mil conteúdos únicos (CRC+tamanho) | Etapa 4 |
| Tamanho: 311 GiB de mídia nos zips, **~213 GiB de conteúdo único**; maior arquivo 5,8 GiB (vídeo); caminho mais longo 100 caracteres | | Etapa 6 (cópia em blocos, espaço) |
| Espaço: E:\ tem 116 GB livres (não cabe), D:\ cheio, C:\ 803 GB livres | | Etapa 6 (destino) |
| Nome do JSON = `(<mídia>.supplemental-metadata)` cortado em 46 caracteres + `(n)` + `.json` (51 no total sem o `(n)`); edição vem como `-editada`; foto com movimento = `.jpg` + `.mp4` com o mesmo nome (1.316 pares); RAW+JPEG = `.dng` + `.jpg` (13) | casamento simulado nos nomes reais: 27.063 mídias, 25.034 com JSON, 2.029 sem | Etapa 2 (2026-12-09) |
| **1.004 JSON órfãos** (JSON de foto sem a foto), quase todos em `Fotos de 2022` a `2025`; ~770 deles não têm foto com o mesmo nome em pasta nenhuma: forte sinal de que falta parte do Takeout | conferir o total com o Google Fotos | Etapa 2 (2026-12-09) |

## Como baixar o Takeout

- Só o produto **Google Fotos**, formato **.zip**, partes de **4 GB** (o programa aceita qualquer tamanho; o backup
  real de 2026-03 veio em partes de 10 GB).
- **Não extrair.** O programa lê os zips direto.
- Todas as partes na mesma pasta, sem renomear.
- Espaço: os zips mais a cópia organizada ocupam cerca de 2× o tamanho da biblioteca.

## Etapas

| # | Etapa | Entrega | Pronto quando | Modelo |
|---|---|---|---|---|
| 0 | Esqueleto | `pyproject.toml`, venv, CLI `backup-fotos`, pytest + ruff, comando `check` | `pytest` e `ruff` passam | intermediário |
| 1 | Inventário e integridade dos zips | lista os zips (qualquer nome e tamanho), testa o CRC de cada arquivo, detecta zip repetido pelo conteúdo, aceita zip de álbum fora do padrão Takeout, lista as pastas soltas (lidas por último), grava o manifesto | testes com zips sintéticos (um íntegro, um truncado, um com CRC errado, dois idênticos com nomes `(1)`/`(2)`, um de álbum sem `Takeout/`) | mais capaz |
| 2 | Casamento mídia ↔ JSON | regras para o formato `.supplemental-metadata.json` e todos os seus cortes, nome da mídia cortado, `(n)` antes do `.json`, ` (2)` com espaço, `-editado`, foto com movimento (foto + `.mp4`), HEIC, arquivo sem extensão (tipo pelo conteúdo); JSON órfão contado como sinal de parte faltando | testes cobrindo cada padrão listado em "Achados no Takeout real" | mais capaz |
| 3 | Validação de conteúdo | decodificação completa de imagem (Pillow, pillow-heif), marcador de fim do JPEG, DNG com validação própria, vídeo (ffprobe, se instalado; sem ele, pelas caixas do MP4) | arquivos cortados e falsos são detectados nos testes | intermediário |
| 4 | Duplicatas | SHA-256 do conteúdo; escolhe a cópia de "Fotos de AAAA" / "Photos from AAAA" em vez da de álbum; mantém o vínculo com os álbuns no manifesto (nome com `�` preservado como veio); pastas soltas comparadas com tudo que veio dos zips | teste com a mesma foto em 2 álbuns, uma versão editada e uma cópia em pasta solta | intermediário |
| 5 | Data de captura | cadeia EXIF → JSON → nome → sem data, com a origem registrada | testes para cada fonte e para fuso horário | intermediário |
| 6 | Organização e cópia | ordem cronológica, pastas de até 1000 sem separar dias (dia com mais de 1000 fica inteiro), nomes com data BR, cópia com conferência de hash, mtime = data da foto, `--dry-run`, retomada | ponta a ponta com um Takeout sintético; segunda execução não muda nada | mais capaz |
| 7 | Relatório | HTML estático + CSV: contagem por estado, por ano e por zip; lista de corrompidos e de qual zip vieram | a conta fecha (entrada = soma dos estados) | intermediário |
| 8 | Teste com o Takeout real | execução no backup do usuário, ajustes de padrões de nome não previstos | relatório revisado pelo usuário | mais capaz |

## Critério de pronto do MVP

Rodar `backup-fotos organizar <pasta-dos-zips> <destino>` gera a pasta organizada mais o relatório, com zero arquivos
perdidos sem explicação e todas as cópias conferidas por hash.

Como ficou no código (2026-12-10): em passos, na mesma ordem da janela: `backup-fotos verificar <pasta-dos-zips>
--destino <destino>`, `backup-fotos conferir --destino <destino>`, `backup-fotos organizar --destino <destino>`
(`--simular` antes, se quiser) e `backup-fotos relatorio --destino <destino>` (o relatório também sai no fim do
`organizar`).

## Andamento

- 2026-12-10: **Etapa 8 concluída: o MVP rodou no Takeout real.** O usuário rodou os passos 1 a 4 na janela sobre
  `E:\Takeout` (33 zips e a pasta solta `(pasta solta)`), com a biblioteca em
  `C:\Users\usuario\Pictures\Fotos organizadas`. Resultado: 50.797 arquivos de entrada = 20.102 copiados (cada
  cópia conferida pelo SHA-256, 212,9 GiB) + 7.121 duplicatas + 23.574 JSON ignorados; 0 corrompidos e 0 falhas;
  25 pastas (por data e `Lixeira do Google`; a `0011 - 20-11-2023` tem 1.308 arquivos de um dia só e passa de
  1000 pela regra de não separar o dia); data pelo EXIF em 11.944, JSON 7.336, nome 778, vídeo 40, sem data 4.
  Ajuste que o teste exigiu: F-07 (1.340 vídeos inteiros acusados de "cortados" por causa de sobra depois das
  caixas; corrigido e reconferido) e a pasta `Lixeira do Google`. **Critério de pronto do MVP atingido**, com uma
  ressalva: 1.004 JSON sem a foto (item 8 do `docs/PENDENCIAS.md`) podem indicar fotos que não vieram no Takeout
  (não é arquivo perdido pelo programa: nunca esteve nos zips). Pedido do usuário depois de ver as pastas: F-08
  (pastas Ano/Mês).
- 2026-12-10: **Etapas 5, 6 e 7 concluídas** (junto com a M4 do menu, item F-02). Passo 3: `backup-fotos organizar`
  e o botão "3. Organizar por data" (simulação, pergunta, cópia). `datas.py` (Etapa 5: EXIF → JSON → vídeo `mvhd` →
  nome → sem data, só o começo de cada arquivo é lido, fuso do Windows), `organizacao.py` (Etapa 6: pastas de até
  1000 sem separar o dia, nomes BR, cópia direto do zip com SHA-256 do que foi lido e da cópia, `.parcial`, mtime =
  data da foto, `--simular`, espaço com 1 GiB de folga, retomada, nunca substitui), `relatorio.py` (Etapa 7: HTML +
  CSV, a conta, por ano, por zip, origem da data, corrompidos, duplicados). Manifesto no schema 4. `check.py` verde
  (157 testes). Ainda não rodou no Takeout real. Próxima: **Etapa 8** (teste com o Takeout real), que depende de o
  usuário rodar os passos 1 a 3 no `E:\Takeout` (ver `docs/PENDENCIAS.md`).
- 2026-12-10: **Etapas 3 e 4 concluídas** (junto com a M3 do menu, item F-02). Passo 2: `backup-fotos conferir` e o
  botão "2. Extrair e tirar duplicados". `validacao.py` (Etapa 3: formato pelo conteúdo, estrutura de JPEG, PNG, GIF,
  WebP, MP4/MOV/HEIC e TIFF/DNG, decodificação com Pillow 13 + pillow-heif 1.9; vídeo só pela estrutura, sem
  ffprobe), `duplicatas.py` (Etapa 4: estado de cada arquivo pela regra 4, cópia de zip > pasta do ano > com JSON,
  álbum de cada cópia guardado), `conferencia.py` (lê cada conteúdo uma vez, SHA-256 das pastas soltas, retomada).
  Manifesto no schema 3. `check.py` verde (97 testes). Ainda não rodou no Takeout real. Próxima: **Etapa 5** (data de
  captura), junto com a M4 do menu; modelo mais capaz (a M4 junta as Etapas 5 a 7).
- 2026-12-09: **Etapa 2 concluída.** `src/backup_fotos/casamento.py`, chamado no fim do passo 1 (linha de comando e
  janela): tipo de cada arquivo (extensão; sem extensão, pelos primeiros bytes), regras do nome do JSON conferidas nos
  nomes reais, par foto + vídeo, JSON emprestado da mesma foto em outra pasta, JSON órfão no resumo. Manifesto foi
  para o schema 2 (migração automática). `check.py` verde (64 testes). Simulado nos nomes do Takeout real: achou
  1.004 JSON órfãos (ver "Achados"). Próxima: **Etapa 3** (validação de conteúdo), modelo intermediário.
- 2026-12-09: **Etapa 1 concluída** (junto com a M1 do menu, item F-02). `backup-fotos verificar` e o passo 1 da
  janela: CRC + SHA-256 de cada arquivo, zip ilegível, zip repetido (pelo índice), zip de álbum, ordem natural,
  pastas soltas no fim, manifesto SQLite em `<biblioteca>\.backup-fotos\manifesto.sqlite`, retomada.
  `check.py` verde (21 testes). Primeiro commit do repositório. Próxima: **Etapa 2** (casamento mídia ↔ JSON),
  modelo mais capaz.
- 2026-12-09: análise só de leitura do Takeout real em `E:\` (seção "Achados no Takeout real"); etapas 1 a 4 ajustadas
  e decidido que pastas soltas entram no fim do processamento. Nenhum código mudou. Próxima continua sendo a **Etapa 1**.
  Menu clicável escopado e aprovado (`docs/escopo-menu.md`, item F-02 da fila): a Etapa 1 será feita junto com a
  janela base (M1), e a regra 1 passou a permitir mandar para a Lixeira (nunca os zips).
- 2026-11-06: **Etapa 0 concluída.** Pacote `src/backup_fotos`, CLI `backup-fotos` (só `--help`/`--version`),
  venv em `.venv`, `python check.py` verde (ruff + ruff format + pytest, 2 testes). Sem commit (usuário não pediu).
  Próxima: **Etapa 1** (inventário e integridade dos zips), modelo mais capaz.
- 2026-11-06: regra das pastas confirmada (até 1000, dia não se divide, datas BR; dia com mais de 1000 fica inteiro).
- 2026-11-06: roteiro escrito. Nenhuma etapa iniciada.
