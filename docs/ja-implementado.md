# Já implementado: Backup de Fotos

O que **já existe e funciona hoje**, por área. Leia a seção do assunto antes de começar e atualize a linha no
fim de toda sessão que mude comportamento.

**Situação:** ✅ testado · 🟡 funciona, sem teste automatizado · 🔌 nunca validado com o serviço real · ⛔ esqueleto/incompleto

## Base

| Funcionalidade | Situação | Onde (arquivo/rota/tela) | Observação |
|---|---|---|---|
| CLI `backup-fotos` (`--help`, `--version`) | ✅ | `src/backup_fotos/cli.py`, `tests/test_cli.py` | comandos `verificar`, `conferir`, `organizar`, `mover`, `desfazer`, `relatorio` e `janela` (abaixo) |
| Validação `check.py` | ✅ | `check.py` | ruff + ruff format --check + pytest |

## Passo 1: verificar o Takeout (Etapa 1 do roteiro)

| Funcionalidade | Situação | Onde (arquivo/rota/tela) | Observação |
|---|---|---|---|
| `backup-fotos verificar PASTA [--pasta-solta P]... [--destino D] [--refazer]` | ✅ | `src/backup_fotos/cli.py`, `tests/test_inventario.py` | saída 0 = tudo íntegro, 1 = há zip ilegível ou arquivo corrompido, 2 = pasta não encontrada |
| Teste de CRC de cada arquivo dos zips, lendo o zip direto, com SHA-256 do conteúdo gravado | ✅ | `src/backup_fotos/inventario.py` | o SHA-256 já serve para a deduplicação (Etapa 4); só testado com zips sintéticos, ainda não no Takeout real |
| Zip ilegível (truncado) registrado sem parar os outros | ✅ | `inventario.py` | mensagem: "baixe esta parte de novo" |
| Zip repetido detectado pelo índice (nomes + CRC + tamanho) e contado uma vez só | ✅ | `inventario.py` | o repetido não é lido de novo (economiza ~10 GB por cópia) |
| Zip de álbum fora do padrão Takeout aceito (`zip_album`) | ✅ | `inventario.py` | |
| Ordem natural dos nomes (`(2)` antes de `(10)`) | ✅ | `inventario.py` | |
| Pastas soltas listadas depois dos zips: subpastas da pasta dos zips + as pedidas | ✅ | `inventario.py` | ignora `$RECYCLE.BIN`, `System Volume Information`, pastas que começam com `.` e a própria biblioteca; o conteúdo é testado no passo 2; arquivo que não mudou (mesmo tamanho e data) guarda o SHA-256 e o tipo de uma listagem para a outra |
| Manifesto SQLite em `<biblioteca>\.backup-fotos\manifesto.sqlite` | ✅ | `src/backup_fotos/manifesto.py` | tabelas `meta`, `fontes`, `arquivos`, `conteudos`, `biblioteca`, `operacoes`, `operacao_itens` e as `dup_*` do F-10; schema versão 10 (manifesto das versões 1 a 9 é migrado sozinho, sem perder a verificação; as colunas novas ficam vazias até o passo que as preenche; no 7, `biblioteca.parte` = 1 para tudo o que já existe e `operacao_itens.novo` para a rearrumação; no 8 e no 9, só as tabelas novas dos duplicados e da revisão; no 10, `biblioteca.tirada_em` vazia para tudo o que já existe) |
| Retomada: zip íntegro já verificado (mesmo tamanho, data e índice) não é lido de novo; parar no meio guarda o que terminou | ✅ | `inventario.py` | zip com erro ou ilegível é testado de novo a cada execução |

## Passo 1 novo: conferir e extrair na mesma leitura (F-05, Etapa 3 do `docs/roteiro-passos.md`)

| Funcionalidade | Situação | Onde (arquivo/rota/tela) | Observação |
|---|---|---|---|
| Leitura única: cada arquivo de zip ou pasta solta lido uma vez, com CRC, SHA-256, tipo, conferência do conteúdo, data de dentro (EXIF/`mvhd`) e data do JSON | ✅ | `src/backup_fotos/extracao.py` (`extrair`), `tests/test_extracao.py` | é o passo 1 da janela; sem comando próprio; a data gravada é a mesma do passo 3 de hoje (teste compara); zip repetido e ilegível como no passo 1 |
| Gravação conferida na área escondida `<biblioteca>\.backup-fotos\extraidos\<2 letras>\<SHA-256>` | ✅ | `extracao.py` (`_guardar`, `caminho_na_area`) | grava enquanto lê num `.parcial`, confere o SHA-256 da cópia no disco e só então dá o nome; idêntico gravado uma vez; o que já está na área ou na biblioteca não é gravado (o conhecido por CRC e tamanho nem é conferido de novo); com defeito não entra; a troca para Ano/Mês é a Etapa 4 |
| Espaço antes: `estimar` pelo índice dos zips (sem ler), só o que falta gravar; sem espaço + 1 GiB de folga, recusa sem ler | ✅ | `extracao.py` (`estimar`) | arquivo sem extensão conhecida conta até ser lido uma vez |
| Espaço durante: com menos de 1 GiB livre, pergunta onde continuar (`escolher_parte`, Etapa 5), pausa e avisa (`ao_encher` + `Controle`) ou para com `DiscoCheio`; "disco cheio" no meio de um arquivo apaga a cópia pela metade e lê de novo | ✅ | `extracao.py` (`esperar_espaco`) | a janela que escolhe outro disco é a Etapa 5 |
| Retomada: parar guarda o que terminou; rodar de novo lê só o que faltou, até dentro do mesmo zip | ✅ | `extracao.py` | conteúdo com defeito é conferido de novo a cada execução (F-07) |
| Fim do passo 1 (Etapa 4): casa foto↔JSON, estado de cada arquivo (a conta fecha), data de cada foto e **só troca de pasta** o que é novo, da área para `AAAA\MM - mês\` | ✅ | `extracao.py` (`_colocar`), `conferencia.py` (`separar_e_gravar`), `tests/test_extracao.py` | mesma biblioteca, mesmas datas de modificação e mesmos estados que os passos 1 a 3 antigos (teste compara); anotado no manifesto antes de mexer no disco |
| Acrescentar: Takeout novo grava e coloca só o que é novo; o que já está na biblioteca nunca muda de lugar nem de data; nome novo igual a um que existe ganha ` (2)` | ✅ | `extracao.py` | vale também para a biblioteca montada pelos passos antigos (as pastas antigas ficam; o novo entra em Ano/Mês) |
| Acertos pelo disco no começo: troca de pasta que caiu no meio (conferida pelo SHA-256) conta como feita; foto que sumiu da biblioteca é extraída e colocada de novo; rearrumação que caiu no meio | ✅ | `extracao.py` (`_acertar_biblioteca`) | |
| Limpeza da área: cópia que sobrou na área e já está na biblioteca (mesmo tamanho) sai da área; subpasta vazia sai | ✅ | `extracao.py` (`_limpar_area`) | só mexe na área escondida do programa |
| No fim: relatório gerado e contagem dos originais de pastas soltas que podem ir para a quarentena (`Resultado.quarentena`) | ✅ | `extracao.py`, `mover.py` | a pergunta em si é de quem chama (janela/CLI, Etapa 7) |
| Rodado no Takeout real | 🔌 | — | Etapa 8 do roteiro |

### Onde salvar e biblioteca em partes (F-05, Etapa 5)

| Funcionalidade | Situação | Onde (arquivo/rota/tela) | Observação |
|---|---|---|---|
| Janela "Onde salvar": espaço necessário, discos internos e USB (sem rede) com livre e "cabe tudo / cabe parte / não cabe", pasta sugerida | 🔌 | `janela_discos.py`, `partes.listar_discos`, `janela.Janela.escolher_onde` | testada só sem a tela de verdade; falta a conferência visual do usuário |
| Disco cheio no meio: escolher outro disco (parte seguinte), "liberei espaço" ou "Parar aqui" | ✅ | `extracao._Extracao._mudar_de_parte`, `janela.perguntar_outro_disco` | testes com 2 e 3 "discos" sintéticos em `tests/test_partes.py`; a janela em si é a conferência visual |
| Partes: etiqueta, mapa e lista no manifesto; achar a parte pela etiqueta com a letra trocada | ✅ | `partes.py` (`localizar`, `nova_parte`) | `.backup-fotos\parte.json` e `partes.json` em cada parte; `meta.partes` no manifesto |
| Parte desligada: pausa e pede para ligar o disco; sem janela, para sem alterar nada | ✅ | `extracao._ligar_partes`, `ParteDesconectada` | checado antes de ler e antes da troca de pasta |
| Foto que sumiu de parte ligada: pergunta antes de extrair de novo | ✅ | `extracao._acertar_biblioteca` (`repor_sumidas`) | sem janela, extrai (como antes) |
| Relatório mostra onde está cada parte | ✅ | `relatorio.py` | só aparece com 2 partes ou mais |
| Rearrumar, tirar repetidos, quarentena e duplicados nas partes além da primeira | 🔴 | — | só enxergam a parte 1; em `docs/PENDENCIAS.md` |

## Casamento foto ↔ JSON (Etapa 2 do roteiro)

Roda sozinho no fim do passo 1 (linha de comando e janela) e aparece no resumo. Só lê nomes; não altera a origem.

| Funcionalidade | Situação | Onde (arquivo/rota/tela) | Observação |
|---|---|---|---|
| Tipo de cada arquivo (`foto`, `video`, `json`, `json_album`, `outro`) e formato (jpeg, heic, mp4...) | ✅ | `src/backup_fotos/casamento.py`, `tests/test_casamento.py` | pela extensão; sem extensão ou extensão desconhecida, pelos primeiros 32 bytes (JPEG, PNG, GIF, WEBP, TIFF/DNG, HEIC, AVIF, MP4, MOV, 3GP, MKV, AVI). Conferir se o conteúdo é de verdade o que diz ser fica para a Etapa 3 |
| Regras do nome do JSON: `.supplemental-metadata.json` e `.json` antigo, corte em 51 caracteres (46 + `.json`, incluindo o nome da mídia cortado), `(n)` antes do `.json`, `-editada`/`-editado`/`-edited`, maiúsculas e minúsculas | ✅ | `casamento.py` (`nomes_de_json`) | foto e JSON podem estar em zips diferentes (as partes formam uma árvore só); pasta solta casa só dentro dela |
| Foto com movimento e RAW+JPEG: quem ficou sem JSON usa o do par com o mesmo nome base | ✅ | `casamento.py` | regra `mesmo_nome` |
| Mesma foto (mesmo SHA-256) em outra pasta com JSON: usa aquele JSON | ✅ | `casamento.py` | regra `mesmo_conteudo`; para pasta solta só vale depois de um passo 2 (é ele que calcula o SHA-256 dela) |
| JSON órfão (JSON de foto que nenhuma foto usou) contado como sinal de parte faltando, com as 5 pastas que mais têm | ✅ | `casamento.py` (`resumo`, `formatar`) | `metadados.json` e os JSON de comentários/títulos do álbum não contam como órfão; o resultado guardado no manifesto: `arquivos.tipo`, `formato`, `json_id`, `casamento` |
| Rodado de verdade no Takeout real (passos 1 a 4, 10/12/2026) | ✅ | — | 50.797 arquivos de entrada = 20.102 copiados e conferidos + 7.121 duplicatas + 23.574 JSON; 0 corrompidos (depois do F-07), 0 falhas; 1.004 JSON órfãos continuam sem explicação (item 8 do `docs/PENDENCIAS.md`). Antes, simulado só com os nomes: 27.063 fotos e vídeos, 53 arquivos sem extensão reconhecidos (52 mp4, 1 jpeg) |

## Passo 2: conferir o conteúdo e tirar duplicados (Etapas 3 e 4 do roteiro, F-02 M3)

Lê de novo cada foto e vídeo, direto dos zips e das pastas soltas. **Nada é copiado ainda** (a cópia é o passo 3) e
nada muda na origem.

| Funcionalidade | Situação | Onde (arquivo/rota/tela) | Observação |
|---|---|---|---|
| `backup-fotos conferir [--destino D] [--refazer]` | ✅ | `src/backup_fotos/cli.py`, `tests/test_conferencia.py` | saída 0 = nenhum corrompido, 1 = há corrompidos, 2 = passo 1 não feito |
| Conferência do conteúdo pelo formato real (primeiros bytes, não a extensão): arquivo vazio, zerado ou falso; JPEG até o marcador de fim; PNG com CRC dos blocos; fim do GIF; tamanho do WebP; caixas do MP4/MOV/HEIC (cortado, sem `moov`/`meta`; sobra no fim depois do vídeo inteiro, como o rodapé `SEFT` da Samsung e a sobra do WhatsApp, passa, F-07); TIFF/DNG com cada faixa dentro do arquivo | ✅ | `src/backup_fotos/validacao.py`, `tests/test_validacao.py` | sintéticos nos testes; no Takeout real (10/12/2026) os 1.340 vídeos acusados antes do F-07 passam; foto com movimento (vídeo depois do fim do JPEG) passa |
| Decodificação completa com Pillow 13 + pillow-heif 1.9 (JPEG em 1/8 do tamanho, que lê todos os dados e é mais rápido; HEIC, PNG, GIF, WebP) | ✅ | `validacao.py` | DNG/RAW só pela estrutura; Pillow que não reconhece o arquivo não acusa defeito; vídeo só pela estrutura (sem ffprobe); AVI, MKV e outros ficam "sem verificador" e são copiados |
| Mesma foto em várias pastas conferida uma vez só; resultado guardado por SHA-256 (tabela `conteudos`) | ✅ | `src/backup_fotos/conferencia.py` | rodar de novo só lê o que deu defeito (o verificador pode ter melhorado, F-07); `--refazer` confere tudo outra vez |
| SHA-256 das fotos e vídeos das pastas soltas | ✅ | `conferencia.py` | arquivos que não são foto nem vídeo não são lidos |
| Estado de cada arquivo (regra 4): `copiar`, `duplicata` (com a cópia que fica), `corrompido` (com o motivo), `ignorado` (JSON ou não é mídia); a conta fecha | ✅ | `src/backup_fotos/duplicatas.py` | fica a cópia de zip (pasta solta repetida = "já veio nos zips"), depois a da pasta "Fotos de AAAA"/"Photos from AAAA", depois a que tem JSON; a cópia da lixeira do Google (`Takeout/Google Fotos/Lixeira`, `Trash`, `Bin`) sempre perde para uma de fora dela; versão editada não é duplicata |
| Álbum de cada cópia guardado (`arquivos.album`, nome como veio, com `�`) | ✅ | `duplicatas.py` (`album_de`) | base da organização por álbum (M7); pasta solta não tem álbum |
| Arquivo com CRC errado que tem cópia boa em outra pasta: avisado ("nada se perde") | ✅ | `duplicatas.py` | continua `corrompido`, com `duplicata_de` apontando a cópia boa |
| Resumo: para copiar (fotos, vídeos, tamanho), duplicados, corrompidos (lista de até 50), ignorados por motivo, a conta, fotos em álbuns, espaço livre no disco da biblioteca | ✅ | `conferencia.py` (`formatar_resumo`) | avisa "NÃO CABE" se o espaço livre for menor que o que vai ser copiado |
| Pausar, continuar e parar; o que foi conferido fica gravado (a cada 2 s) | ✅ | `conferencia.py` | o passo 2 só vale para a última verificação: rodar o passo 1 de novo pede o passo 2 de novo (rápido, nada é relido) |
| Rodado no Takeout real | 🔌 | — | ainda não; tempo estimado: horas (lê de novo ~311 GiB dos zips) |

## Passo 3: organizar por data (Etapas 5 e 6 do roteiro, F-02 M4)

Copia cada foto e vídeo que o passo 2 mandou copiar (um por conteúdo) direto dos zips e das pastas soltas. A origem
não muda; nada na biblioteca é substituído.

| Funcionalidade | Situação | Onde (arquivo/rota/tela) | Observação |
|---|---|---|---|
| `backup-fotos organizar [--destino D] [--simular]` | ✅ | `src/backup_fotos/cli.py`, `tests/test_organizacao.py` | `--simular` (ou `--dry-run`) mostra o plano sem copiar; saída 0 = tudo copiado, 1 = alguma cópia falhou, 2 = falta o passo 2, não cabe no disco ou há fotos novas numa biblioteca já organizada |
| Data de cada foto, nesta ordem: EXIF (DateTimeOriginal/Digitized) → `photoTakenTime` do JSON → data de criação do vídeo (`mvhd`) → data no nome (`IMG_20190922_154849`, `Screenshot_2019-09-22-15-48-49`, `IMG-20190922-WA0001`...) → sem data; a origem fica registrada | ✅ | `src/backup_fotos/datas.py`, `tests/test_datas.py` | só o começo de cada arquivo é lido (256 KiB; HEIC/DNG que não abrem assim são lidos inteiros até 64 MiB); data antes de 1990 ou no futuro é descartada; o que foi lido fica guardado (`conteudos.data_conteudo`, `arquivos.data_json`) |
| Fuso: JSON e vídeo vêm em UTC e viram a hora do fuso do Windows | ✅ | `datas.py` (`local`) | sem o histórico de horário de verão: foto só com a data do JSON, tirada no horário de verão antigo (até 2019), pode ficar 1 hora antes |
| Pastas Ano/Mês (F-08): `2023\07 - julho\`, o mês inteiro numa pasta (sem limite de 1000); no fim `Sem data\` e `Lixeira do Google\` | ✅ | `src/backup_fotos/organizacao.py` (`planejar`, `nome_da_pasta`) | dentro do mês, pela data e hora e depois pelo nome; o que só existe na lixeira do Google vai para `Lixeira do Google` (uma pasta só), fora dos meses. `planejar` aceita os caminhos já ocupados (base do "acrescentar", Etapa 4 do `docs/roteiro-passos.md`). Biblioteca já copiada no formato antigo (pastas `0001 - ...`) passa para Ano/Mês com `backup-fotos rearrumar` (linha abaixo) |
| Rearrumar a biblioteca já copiada em Ano/Mês (F-08, Etapa 2): `backup-fotos rearrumar [--destino D] [--simular] [--sim]` | ✅ | `src/backup_fotos/rearrumacao.py`, `cli.py`, `tests/test_rearrumacao.py` | troca de pasta e de nome no mesmo disco, sem copiar nem ler o conteúdo, com a data do manifesto; simulação com exemplos antes; o que já está em Ano/Mês fica (rodar de novo não muda nada); nome novo nunca repete arquivo existente (` (2)`); tamanho diferente do conferido não é mexido; o que está no plano sem cópia só muda no manifesto; cada troca anotada antes (operação `rearrumar` na lista das 10 últimas) e desfeita pelo "Desfazer" (volta ao nome antigo); queda no meio acertada pelo disco na próxima rearrumação, no desfazer, no passo 3 e na quarentena; pastas vazias saem; o relatório é refeito. Ainda sem botão na janela (Etapa 7). Testado só com bibliotecas sintéticas; a real (20.102) roda na Etapa 8 |
| Nome do arquivo `15-07-2023 14h22m33 - IMG_1234.jpg` (sem data: o nome original); nome igual na mesma pasta ganha ` (2)`, ` (3)`... | ✅ | `organizacao.py` (`nome_do_arquivo`) | sem número de ordem; nome igual sem diferenciar maiúscula de minúscula (como o Windows); arquivo sem extensão ganha a do formato real; caractere que o Windows não aceita vira `_`; nome reservado do Windows (`CON`, `NUL`...) ganha `_` na frente; o nome original é cortado se o caminho passar de 250 caracteres (o ` (2)` e a extensão ficam) |
| Cópia conferida: SHA-256 do que foi lido e da cópia gravada; grava num `.parcial` e só dá o nome final depois; tenta 2 vezes; data de modificação = data da foto | ✅ | `organizacao.py` (`copiar_conferido`) | sem data: a data de modificação fica a da cópia; arquivo que já existe com outro conteúdo nunca é substituído (vira falha listada) |
| Espaço livre conferido antes (com 1 GiB de folga); disco cheio no meio para com aviso | ✅ | `organizacao.py` | nada é copiado se não couber |
| Retomada: parar guarda o que foi copiado; o plano fica fixo depois da primeira cópia; rodar de novo só copia o que falta (ou o que sumiu da biblioteca) e não muda mais nada | ✅ | `organizacao.py`, tabela `biblioteca` | fotos novas numa biblioteca já organizada: recusa e aponta a rodada nova (M8, ainda não existe) |
| Estado final `copiado` no manifesto (regra 4); passo 2 de novo não desfaz | ✅ | `organizacao.py`, `conferencia.py`, `duplicatas.py` (`COPIADO`) | |
| Rodado no Takeout real | 🔌 | — | ainda não |

## Mover com segurança: quarentena e desfazer (F-02 M5, ajustada pelo F-03 em 2026-12-10)

"Mover" = copiar (passo 3) → conferir o SHA-256 → levar o original para a **quarentena do programa**, no mesmo
disco: `<raiz do disco>\Quarentena backup-fotos\<AAAA-MM-DD HHhMMmSS>\<caminho original sem a letra do disco>`
(`docs/escopo-quarentena.md`). Só originais de **pastas soltas**; os zips nunca saem do lugar. O programa nunca
apaga de vez: quem apaga a quarentena, quando quiser, é o usuário, no Explorer. A Lixeira saiu do programa.

| Funcionalidade | Situação | Onde (arquivo/rota/tela) | Observação |
|---|---|---|---|
| `backup-fotos mover [--destino D] [--simular] [--sim]` | ✅ | `src/backup_fotos/cli.py`, `tests/test_mover.py` | mostra a simulação e pergunta (digite `s`); `--sim` não pergunta; saída 0 = ok, 1 = algum original não foi, 2 = falta o passo 3 |
| Quem pode ir para a quarentena: foto ou vídeo de pasta solta, `copiado` ou `duplicata`, com o mesmo conteúdo já copiado na biblioteca | ✅ | `src/backup_fotos/mover.py` (`_preparar`) | JSON, outros arquivos, corrompidos e o que falhou na cópia ficam; arquivo que mudou depois da verificação (tamanho ou data), que está dentro da biblioteca, da quarentena ou fora da pasta solta não é mexido |
| Antes de cada saída, o original e a cópia da biblioteca são lidos de novo e conferidos pelo SHA-256 | ✅ | `mover.py` (`_conferir`) | a cópia da biblioteca é conferida uma vez por conteúdo em cada execução |
| Troca de pasta no mesmo disco (`os.rename`), sem copiar e sem limite de tamanho; nunca substitui | ✅ | `src/backup_fotos/quarentena.py`, `mover.py` (`trocar_de_pasta`, `_preparar_alvo`) | funciona em pendrive e cartão; sem permissão para criar a quarentena na raiz do disco, nada sai daquele disco (com o motivo); caminho que passaria de 260 caracteres na quarentena fica no lugar e é listado; pasta em outro disco (ponto de montagem) falha e fica no lugar. Testado só com pastas temporárias (a criação na raiz de um disco de verdade ainda não rodou) |
| Pasta `Quarentena backup-fotos` ignorada nas verificações | ✅ | `inventario.py` (`PASTAS_IGNORADAS`) | |
| Registro de cada saída no manifesto **antes** de acontecer (`enviando` → `na_quarentena`), com o caminho na quarentena, por operação | ✅ | `mover.py`, tabelas `operacoes` (`pasta`) e `operacao_itens` (`quarentena`), manifesto schema 6 | troca que falha apaga a linha; operação sem nenhuma saída não fica registrada; parar no meio guarda o que foi; manifesto antigo migra sozinho |
| Segunda execução não muda nada (o que já está na quarentena é só contado) | ✅ | `mover.py` | |
| `backup-fotos desfazer [--destino D] [--operacao N] [--listar] [--simular] [--sim]`: põe de volta os originais de uma das 10 últimas operações (padrão: a mais nova ainda não desfeita) | ✅ | `mover.py` (`desfazer`, `listar_operacoes`, `formatar_operacoes`), `cli.py` | cada um volta da quarentena por troca de pasta, com a mesma data e conteúdo (tamanho e data conferidos; data diferente → SHA-256); nada é substituído (outro arquivo no lugar = fica na quarentena e é listado); com falha a operação não fica desfeita e rodar de novo tenta só o que faltou; operação 11 em diante sai da lista (os arquivos continuam na quarentena) |
| Plano B do desfazer: arquivo que sumiu da quarentena (o usuário apagou) é recriado pela cópia conferida da biblioteca, com a data de antes; o resumo avisa | ✅ | `mover.py` (`_restaurar`) | vale também para operações antigas da Lixeira (M5); usa a cópia onde ela está hoje (depois de uma rearrumação em Ano/Mês, o caminho novo) |
| Na janela: pergunta da quarentena depois da cópia e lista "Desfazer" com as 10 últimas operações | ✅ | `janela.py` (`_simular_quarentena`, `_confirmar_quarentena`, `desfazer_escolhida`, `atualizar_operacoes`, `abrir_quarentena`), `tests/test_janela.py` | ver "Janela clicável" |
| Rodado no Takeout real | 🔌 | — | ainda não |
| Vários núcleos no passo 1 novo (F-04): níveis Normal/Forte/Extra forte (sempre sobra 1 núcleo), prioridade baixa, limite pela memória livre, troca de nível/pausa/parada no meio, teste de velocidade guardado | 🟡 | `src/backup_fotos/nucleos.py`, `extracao.extrair(potencia=...)`, `tests/test_nucleos.py` | mesmo manifesto que 1 núcleo (teste); ainda sem janela/CLI (Etapa 7) nem medida no Takeout real (Etapa 8) |

## Verificar duplicados (F-10, `docs/roteiro-duplicados.md`)

Ferramenta própria, fora dos passos (`docs/escopo-duplicados.md`), na aba Ferramentas da janela: **procura, revisa lado a
lado e tira para a quarentena o que foi escolhido, com Desfazer**. Sem comando na linha de comando. Falta o teste numa pasta
de verdade (Etapa 6).

| Funcionalidade | Situação | Onde (arquivo/rota/tela) | Observação |
|---|---|---|---|
| Busca em pastas escolhidas (`duplicados.buscar(Pedido(...))`), só leitura | ✅ | `src/backup_fotos/duplicados.py`, `tests/test_duplicados.py` | só fotos e vídeos (pela extensão); pula pastas do sistema (Windows, Arquivos de Programas, AppData...), a quarentena, `.backup-fotos`, pastas escondidas e junções; zips ficam de fora; pasta escolhida dentro de outra escolhida não conta duas vezes |
| Idêntico: mesmo SHA-256 (fotos e vídeos) | ✅ | `duplicados.py` | só lê inteiro quem tem outro arquivo do mesmo tamanho |
| Vários núcleos na busca de repetidos (F-12): seletor de potência e linha de uso (processos e memória) na janela, abrir os arquivos e comparar as parecidas, mesmos níveis do passo 1, mesmo resultado de um núcleo, pausa/parada/troca de nível, medida de velocidade separada | 🟡 | `duplicados.py` (`buscar(potencia=...)`, `_comparar_repartido`), `tests/test_duplicados.py` | na janela, o seletor é lembrado entre usos e trocável no meio, com aviso de demora (solta + girada); falta a conferência visual. Medido em 11/12/2026 num computador de 16 núcleos, com dados sintéticos: abrir 240 JPEGs de 12 MP, 28,7 s num núcleo e 2,4 s no Extra forte; comparar na régua solta, 20 mil fotos 4,7 s → 1,9 s (34 s → 10 s com "girada"), 100 mil 102 s → 22 s (796 s → 171 s com "girada"); abaixo de 3.000 fotos compara num núcleo. Falta medir numa pasta real |
| Vários núcleos na preparação da revisão (F-14, Etapa 1): mesma potência e linha de uso, com porcentagem | 🟡 | `revisao.py` (`montar(potencia=...)`), `duplicados.py` (`_ler_em_processos`), `tests/test_revisao.py` | mesma revisão que um núcleo (teste); falta medir numa pasta real |
| Vários núcleos na conferência antes da quarentena (F-14, Etapa 2): repetidos e originais de pastas soltas; mover continua um por vez, na mesma ordem; o Desfazer avisa que não ganha | 🟡 | `organizacao.py` (`conferir_em_processos`), `tirar.py`, `mover.py`, `tests/test_tirar.py`, `tests/test_mover.py` | mesmo resultado que um núcleo (teste); falta medir numa pasta real; a linha de comando segue num núcleo |
| Parecida: a mesma foto em outro tamanho, compressão ou formato; opção "girada ou espelhada" (8 posições); régua estrita (4 bits de 64, padrão), média (8) e solta (12); grupos encadeados | ✅ | `duplicados.py` (`impressoes_de_pixels`, `_parecidas`) | impressão visual pHash própria (Pillow, sem biblioteca nova); a foto é posta de pé pela marcação do EXIF antes; cada cópia guarda a distância e a posição ("girada 90°", "espelhada") em relação à primeira do grupo. Medido em 11/12/2026: ~54 ms por foto JPEG de 12 MP num núcleo; comparar 5 mil fotos leva 0,1 s (estrita) a 3 s (solta + girada) e cresce rápido na solta (ver `docs/PENDENCIAS.md`). Foto que o Pillow não abre (RAW) fica sem impressão e é contada |
| Rápida: mesmo nome (sem diferença de maiúscula) e tamanho, sem abrir | ✅ | `duplicados.py` | grupo marcado "provável" (a Etapa 3 confere pelo SHA-256 antes de mover) |
| Mesma hora de captura: mesmo segundo pela data de dentro (EXIF; vídeo pela caixa `mvhd`) | ✅ | `duplicados.py` | foto só com foto, vídeo só com vídeo; HEIC sem EXIF no começo é lido inteiro (até 64 MiB) |
| Filtros: tamanho mínimo (50 KB), fotos/vídeos/os dois, só entre pastas diferentes, período pela data de dentro | ✅ | `duplicados.py` (`Pedido`) | com período, arquivo sem data fica de fora (`fora_do_periodo`) |
| Cache das impressões (SHA-256, impressão visual, data, resolução, GPS, campos de câmera) por caminho + tamanho + data de modificação | ✅ | tabela `dup_impressoes` | a segunda busca não relê o que não mudou; gravado a cada 2 s (parar no meio guarda o que foi lido) |
| Registro: busca (pedido em JSON, situação andando/terminada/parada), grupos e membros; com biblioteca no manifesto dela, sem biblioteca em `~\.backup-fotos\manifesto.sqlite` | ✅ | tabelas `dup_buscas`, `dup_grupos`, `dup_membros` (desde o schema 8); `duplicados.carregar_grupos` | grupos do que mais ocupa para o que menos; manifesto antigo migra sozinho |
| Pausar, continuar e parar | ✅ | `controle.Controle` | parar deixa a busca `parada` |
| Revisão: um grupo por conjunto de cópias (os grupos dos 4 tipos com cópia em comum são juntados) | ✅ | `src/backup_fotos/revisao.py` (`montar`), `tests/test_revisao.py` | arquivo que mudou ou sumiu desde a busca fica fora e é listado |
| Pares andam juntos: Live Photo, RAW + JPG, `.AAE`/`.xmp` e `.json` do Google | ✅ | `revisao.py` (`_unidades_da_pasta`) | arquivo de apoio que serve a duas cópias fica onde está |
| Sugestão de qual fica (preferida, biblioteca, mais arquivos juntos, resolução, câmera, GPS, data mais antiga, nome limpo), pasta intocável e avisos do que se perderia | ✅ | `revisao.py` (`ajustar`, `escolher`, `avisos`) | pelo menos uma cópia sempre fica |
| Aceitar em massa: só tira o que tem cópia byte a byte (SHA-256) numa cópia que fica | ✅ | `revisao.aceitar_identicas` | grupo que já tem escolha não é mexido |
| "Não são repetidas" (lembrado entre buscas, dá para desmarcar) e guarda e continua | ✅ | `revisao.py`; tabelas `dup_ajustes`, `dup_escolhas`, `dup_nao_repetidas` (schema 9) | o grupo volta se aparecer um arquivo novo nele |
| Janela "Procurar duplicados" (aba Ferramentas): árvore com quadradinhos dos discos internos e USB e da biblioteca, filtros, tipos, rigor, girada; busca com barra, pausa e parada na janela principal e resumo por tipo | 🟡 | `janela_duplicados.py`, `janela.py` (`procurar_duplicados`), `tests/test_janela.py` | conferência visual do usuário pendente; subpasta de pasta marcada não se desmarca; pastas e filtros escolhidos não são lembrados |
| Janela "Revisar repetidos": grupos do que mais ocupa para o que menos; cópias lado a lado com miniatura (vídeo com ícone), caminho, tamanho, resolução, data, GPS, posição e arquivos que vão juntos; duplo clique abre no Windows; "Esta fica", sugestão, aceitar em massa os idênticos, "não são repetidas" e desmarcar, pasta preferida e intocável, avisos, espaço liberado, exportar | 🟡 | `janela_revisao.py`, `janela.py` (`revisar_duplicados`), `tests/test_janela.py` | abre sozinha depois de uma busca que achou algo, ou por "Continuar a revisão de <data>" na janela de busca (só a última busca do registro); mostra até 24 cópias por grupo; as escolhas são gravadas a cada clique; conferência visual do usuário pendente |
| Mandar para a quarentena e desfazer pela janela: simulação, pergunta (padrão Não), barra, pausa e parada; a aba Ferramentas lista também as operações feitas sem biblioteca | 🟡 | `janela.py` (`tirar_repetidos`, `atualizar_operacoes`), `tests/test_janela.py` | conferência visual do usuário pendente |
| Exportar os grupos em `duplicados.html` e `duplicados.csv` | ✅ | `revisao.exportar` | junto do manifesto (`.backup-fotos`) |
| Tirar para a quarentena o que está marcado `sai` (`tirar.tirar(revisao)`, com `simular`) | ✅ | `src/backup_fotos/tirar.py`, `tests/test_tirar.py` | a unidade (Live Photo, RAW + JPG, `.AAE`, `.json`) sai inteira ou não sai: se um arquivo do meio falha, os que saíram voltam; antes de sair, cada arquivo é relido (SHA-256 igual ao da revisão) e a cópia que fica também (tem de existir e bater); arquivo que mudou ou sumiu fica e é listado; intocável e grupo inteiro nunca saem; num grupo só "rápida", sai só o que tem cópia byte a byte; cada arquivo anotado antes de sair (operação `duplicados` na lista das 10 últimas, no registro da busca); revisão seguinte mostra o que saiu como "foi para a quarentena". Testado só com pastas temporárias |
| Desfazer dos repetidos (`tirar.desfazer`, o mesmo `mover.desfazer`) | ✅ | `mover.py`, `tirar.py` | volta da quarentena para o lugar, nunca substitui; o que sumiu da quarentena é recriado pela cópia idêntica que ficou (conferida pelo SHA-256); parecida sem cópia idêntica não tem esse plano B |
| Foto da biblioteca tirada como repetida não volta (anotação `biblioteca.tirada_em`, schema 10) | ✅ | `tirar.py`, `extracao._acertar_biblioteca`, `organizacao.organizar`, `rearrumacao.py`, `mover._preparar` | o passo 1 e o passo 3 antigo não a copiam de novo; a rearrumação não troca o nome dela nem dá o lugar dela a outra; a quarentena dos originais não leva a cópia de fora que ficou; o Desfazer devolve e limpa a anotação. O relatório ainda a mostra como copiada (`docs/PENDENCIAS.md`) |
| Rodado em pasta real | 🔌 | — | ainda não (Etapa 6) |

## Juntar e organizar pastas (F-25, `docs/escopo-juntar-pastas.md`)

Ferramenta própria, sem Takeout, na aba Ferramentas ("Juntar e organizar pastas"). Rodado pelo usuário no real em
11/12/2026: 23.224 fotos e vídeos (305,7 GiB) copiados e conferidos, 25.251 originais para a quarentena, destino conferido
por ele. **Não testado em escala real:** o Desfazer (só teste sintético) e o caso "cópia no destino não existe" (ver
`docs/PENDENCIAS.md`, item 16).

| Funcionalidade | Situação | Onde (arquivo/rota/tela) | Observação |
|---|---|---|---|
| Lista as fotos e vídeos das origens e lê cada um uma vez (SHA-256 e data de dentro, em vários núcleos), sem gravar nada | ✅ | `juntar.py` (`listar`, `analisar`), `tests/test_juntar.py` | data: EXIF → vídeo → nome do arquivo → `Sem data`; pasta do sistema, disco inteiro, quarentena e área do programa não entram; arquivo que não abre (ex.: só na nuvem) vai para uma lista |
| Formas: ano e mês, só ano, ano/mês/dia, tudo numa pasta; separar Fotos e Vídeos | ✅ | `juntar.py` (`pasta_de`, `planejar`) | nome `15-03-2024 10h20m30 - IMG.jpg` como na biblioteca; nome igual ganha ` (2)`; destino que já tem forma (manifesto) mantém a dela |
| Cópia conferida (SHA-256 da leitura e da gravação), idêntica entra uma vez só, nada é substituído, retomada sem duplicar, disco cheio pausa | ✅ | `juntar.py` (`juntar`), `organizacao.copiar_conferido` | registro em `juntadas` (schema 12); retirada do destino antes só volta se a pessoa marcar |
| Originais para a quarentena (padrão "Não"), com Desfazer | ✅ | `juntar.py` (`mandar_originais`), `mover.py` (operação `juntar`) | lê de novo o original e a cópia antes de mover; o que mudou fica no lugar |
| Janela: pastas, destino, forma, resumo, pausar/parar, abrir o destino, desfazer | ✅ | `janela_juntar.py`, `janela.py` (`abrir_juntar`), `tests/test_janela_juntar.py` | usada pelo usuário no real em 11/12/2026 |

## Passo 4: relatório (Etapa 7 do roteiro, F-02 M4)

| Funcionalidade | Situação | Onde (arquivo/rota/tela) | Observação |
|---|---|---|---|
| `backup-fotos relatorio [--destino D] [--abrir]` | ✅ | `src/backup_fotos/cli.py`, `tests/test_relatorio.py` | também é gerado sozinho no fim do passo 3 |
| Relatório HTML estático em `<biblioteca>\.backup-fotos\relatorio.html`: a conta (cada arquivo em um estado), por ano, origem da data, quantas pastas, por zip ou pasta solta, corrompidos com o zip de onde vieram, cópias que falharam, ignorados por motivo, JSON órfãos, cada grupo de duplicados com todos os caminhos | ✅ | `src/backup_fotos/relatorio.py` | sem servidor e sem JavaScript; todo nome de arquivo é escapado; funciona também antes do passo 3 (mostra "ainda não copiado") |
| CSV com uma linha por arquivo de entrada (`relatorio.csv`, `;`, UTF-8 com BOM para o Excel): estado, motivo, data e origem da data, onde está na biblioteca, álbum, cópia que fica, SHA-256 | ✅ | `relatorio.py` | |

## Janela clicável (F-02)

| Funcionalidade | Situação | Onde (arquivo/rota/tela) | Observação |
|---|---|---|---|
| Janela Tkinter: pastas (zips, soltas, biblioteca), aba "Passos" com 2 passos e aba "Ferramentas" | ✅ | `src/backup_fotos/janela.py`, `tests/test_janela.py` | abre com `.venv\Scripts\backup-fotos-janela.exe` (duplo clique) ou `backup-fotos janela`; em Ferramentas funcionam a busca de repetidos, o Desfazer, "Rearrumar em Ano/Mês" e "Medir a velocidade de novo"; as outras aparecem apagadas |
| Passo 1 "Conferir e extrair": quanto falta gravar, confirmação (sem nada novo, não pergunta), extração com a potência escolhida, resumo e conta de cada arquivo | ✅ | `janela.py` (`conferir_e_extrair`), `extracao.py` | em segundo plano; fechar no meio pergunta e para com segurança; falta a conferência visual e o teste no Takeout real |
| Disco cheio no passo 1: pausa, avisa e "Continuar" segue depois de liberar espaço | ✅ | `janela.py` (`perguntar_outro_disco`, `janela_discos.py`) | a janela pergunta onde continuar (Etapa 5) (pendente) |
| "Rearrumar em Ano/Mês": simulação, pergunta ("Não" como padrão) e troca; "Medir a velocidade de novo" | ✅ | `janela.py` (`rearrumar_biblioteca`, `medir_de_novo`) | o Desfazer volta ao formato antigo |
| Barra de progresso geral, porcentagem no título da janela e tempo restante (M2) | ✅ | `janela.py`, `inventario.py` (`Progresso`, `Medidor`) | medida pelo tamanho dos zips no disco; zip reaproveitado conta na barra mas não no tempo; pausas não contam; pastas soltas não têm barra (só "Listando pastas soltas...") |
| Botões "Pausar"/"Continuar" e "Parar" (M2) | ✅ | `src/backup_fotos/controle.py`, `janela.py`, `tests/test_controle.py` | pausa entre um bloco de 1 MiB e outro, sem nada pela metade no manifesto; "Parar" guarda o que terminou; a próxima verificação continua do zip seguinte (o zip que estava no meio é lido de novo do começo) |
| Pergunta da quarentena (M5 + F-03): no fim do passo 1, se houver originais de pastas soltas que já estão na biblioteca, pergunta "Mandar N originais (X) para a quarentena?" com **"Não" como botão padrão**, e só então leva, com a mesma barra, pausa e parada | ✅ | `janela.py` (`_depois_de_extrair`, `_confirmar_quarentena`) | sem originais de pasta solta, não pergunta; com falha no passo não pergunta; "Não" deixa tudo no lugar e rodar o passo 1 de novo pergunta outra vez |
| Botões "Abrir a biblioteca" e "Abrir a quarentena" embaixo da barra de progresso, que funcionam com o trabalho rodando (F-19) | ✅ falta a conferência visual | `janela.py` |
| Aba "Ferramentas" → quadro "Desfazer": lista das 10 últimas operações (data, arquivos, tamanho, situação); escolhe uma e clica "Desfazer a escolhida" (simulação, pergunta e restauração); mostra quanto a quarentena ocupa e o botão "Abrir a quarentena" (Explorer) | ✅ | `janela.py` (`_montar_desfazer`, `atualizar_operacoes`, `desfazer_escolhida`, `abrir_quarentena`) | sem escolher, só avisa; operação já desfeita, só avisa. Diferença do escopo: em vez de um botão por linha, a lista tem um botão para a linha escolhida (cabe na janela) |
| Passo 2 "Ver o relatório": gera o relatório e abre no navegador padrão | ✅ | `janela.py` (`ver_relatorio`), `relatorio.abrir` | a conferência visual do HTML é do usuário |
| Mostra a última leitura (e a conta de cada arquivo, se feita) e sugere o próximo passo | ✅ | `janela.py` | lê o manifesto da biblioteca escolhida |
| Lembra as pastas escolhidas | ✅ | `%LOCALAPPDATA%\backup-fotos\janela.json` | fora do repositório e da biblioteca |
