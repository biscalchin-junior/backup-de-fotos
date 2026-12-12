# Pendências: Backup de Fotos

Fonte única do que falta. Item fechado sai daqui e ganha uma linha em "Feitas recentemente", em **todos** os
lugares onde aparecia. Datas: a mais próxima de hoje primeiro.

## Em andamento / próximo passo

_(Nota de andamento do último bloco que não terminou. Formato fixo:)_

- **Onde parou:** 2026-12-11, F-05 com as Etapas 1 a 7 feitas (a 5, onde salvar e várias partes, no commit `e7dfb51`);
  `check.py` verde (394 testes). A Etapa 8 (teste real) não foi feita: o usuário não tinha como rodar no
  `E:\Takeout` naquele momento. A janela chegou a ser aberta, mas nenhum botão foi clicado e nada na
  biblioteca (`C:\Users\usuario\Pictures\Fotos organizadas`, 20.102 arquivos no formato antigo) foi alterado.
- **O que falta:** Etapa 8, em 6 passos, um por vez com o usuário: (1) abrir `.venv\Scripts\backup-fotos-janela`;
  (2) "1. Conferir e extrair" em Normal, anotando o tempo; (3) o mesmo em Extra forte, para comparar; (4) "Rearrumar em
  Ano/Mês", só a simulação; (5) rearrumar de verdade; (6) "Desfazer". Pronto quando: 0 novos, 0 corrompidos, a conta
  fecha em 50.797, Extra forte mais rápido que Normal e o Desfazer volta ao formato antigo. Junto, a conferência
  visual das janelas "Onde salvar" e "Disco cheio" (item 19). Depois: item 18 (rearrumar, tirar repetidos e
  quarentena nas partes além da primeira), os JSON órfãos (item 8) e o item 9. F-06 (apagar os zips) continua
  começando por `/escopo`; F-02 M6 continua pausada.
- **Não mexer:** formato do manifesto (`manifesto.py`, schema 12) sem migração; o registro de `operacoes` (base do
  desfazer); o plano da tabela `biblioteca` fica fixo depois da primeira cópia; os 20.102 arquivos reais só mudam de
  pasta pela rearrumação com simulação e Desfazer, nunca à mão.
- **Como verificar:** `.venv\Scripts\python check.py`. Para retomar: "Continue o roteiro docs/roteiro-passos.md: faça
  a Etapa 8."

## Agora

| # | Item | Por quê | Origem (data) |
|---|---|---|---|
| 2 | Baixar o Takeout (.zip, 4 GB, sem extrair) e anotar o volume | Etapa 8; espaço em disco (C: tem ~138 GB livres) | conversa (2026-11-06) |
| 3 | Preencher comandos de validação e domínio crítico em "Qualidade e testes" | depende da stack | /iniciar-projeto (2026-11-06) |
| 8 | Conferir se falta parte do Takeout: há 1.004 JSON sem a foto (≈770 sem foto de mesmo nome em pasta nenhuma), quase todos em `Fotos de 2022` a `2025`. Comparar o total de fotos e vídeos (27.063, contando repetidas em álbuns) com o que o Google Fotos mostra e, se faltar, baixar o Takeout de novo | pode haver ~770 fotos que não vieram nos zips | Etapa 2 (2026-12-09) |
| 10 | Opção "Ano/mês" da organização por data (decisão do `docs/escopo-menu.md`, ainda sem o formato das pastas: só ano/mês, ou ano/mês com o limite de 1000?). Não entrou na M4. Na fila como F-08 (2026-12-10) | a organização por data hoje só faz as pastas numeradas de até 1000 | M4 (2026-12-10) |
| 11 | Fuso histórico: o Python no Windows não traz o horário de verão antigo (até 2019). Foto só com a data do JSON, tirada no verão, pode ficar 1 hora antes (e mudar de dia perto da meia-noite). Correção: instalar o pacote `tzdata` e usar o fuso `America/Cuiaba` (o Windows está em "Brasil Central") | afeta poucas fotos (sem EXIF e sem data no nome) | M4 (2026-12-10) |
| 9 | Decidir o que fazer com foto ou vídeo **corrompido** no passo 3: hoje a regra é não copiar. Alternativa: copiar para uma pasta separada "com defeito" (foto cortada no fim ainda mostra quase tudo) | JPEG sem o marcador de fim conta como corrompido; sem cópia ele só fica nos zips | M3 (2026-12-10) |

## Próximas

| # | Item | Por quê | Origem (data) |
|---|---|---|---|
| 6 | Zip repetido não é lido: se o original tiver arquivo corrompido, a cópia boa do repetido não é aproveitada | hoje o repetido só é marcado; aproveitar a cópia exige testar o repetido quando o original tem erro | Etapa 1 (2026-12-09) |
| 7 | Zips e pastas que saíram da pasta continuam no manifesto (só a última rodada aparece no resumo) | o relatório (Etapa 7) também mostra só a última verificação e não avisa; decidir se deve avisar | Etapa 1 (2026-12-09) |
| 13 | O relatório (passo 4) não mostra o que foi para a quarentena nem as operações desfeitas: só o resumo na tela e a lista da aba Ferramentas | quem abre o relatório depois não vê que os originais saíram das pastas soltas | M5 (2026-12-10) |
| 16 | F-25 real (11/12/2026): (a) 1 original ficou no lugar com "a cópia no destino não existe ou não bate", mas o SHA-256 dele não existia no destino; a pasta de origem sumiu antes de dar para consultar o `manifesto.sqlite`. Causa não confirmada: se repetir, guardar o arquivo e consultar `juntadas`/`biblioteca` pelo SHA-256 (`juntar.mandar_originais`, `copia_confere`). (b) Destino com 23.456 arquivos contra 23.224 do resumo: diferença de 232 não explicada. (c) Desfazer da operação `juntar` de 25.251 arquivos (317 GB) nunca rodado de verdade | o usuário não quis desfazer; só há teste sintético | conversa (2026-12-11) |
| 14 | Testar de verdade a quarentena na raiz de um disco (C:\ e o `E:\`): criar a pasta `Quarentena backup-fotos`, mandar um arquivo sintético e desfazer | os testes usam só pastas temporárias; permissão na raiz do disco não foi provada | F-03 (2026-12-10) |
| 15 | Busca "parecida" na régua solta: o tempo cresce com o quadrado. Desde o F-12 (Etapa 2) a comparação usa vários núcleos (100 mil fotos sintéticas, sem "girada": 102 s num núcleo, 22 s em vários), e a janela avisa que solta + "girada" pode demorar (Etapa 3). Falta medir numa pasta real | a estrita (padrão) e a média ficam rápidas | F-10 Etapa 1 (2026-12-11) |
| 16 | O cache dos duplicados (`dup_impressoes`) nunca é limpo: arquivo apagado ou movido deixa a linha | ocupa pouco (uma linha por arquivo), mas cresce a cada pasta nova | F-10 Etapa 1 (2026-12-11) |
| 17 | O relatório (passo 4) mostra como copiada a foto que a pessoa tirou da biblioteca como repetida (F-10, `biblioteca.tirada_em`); deveria dizer "tirada pelo usuário (quarentena)" | quem abre o relatório acha que a foto está na biblioteca | F-10 Etapa 3 (2026-12-11) |
| 12 | Foto "sem data" fica com a data de modificação do dia da cópia; dava para usar a data do arquivo no zip ou na pasta solta | só estética: a pasta "sem data" já separa | M4 (2026-12-10) |
| 18 | Biblioteca em várias partes (F-05, Etapa 5): "Rearrumar em Ano/Mês" só vê a parte 1; "Tirar repetidos" (F-10), a quarentena (`mover.py`) e a busca de duplicados ainda usam `destino / caminho` e não leem as partes seguintes; `juntar.py` também só considera a parte 1. Ensinar cada um a resolver a pasta da parte (`partes.localizar`) ou avisar que há partes que ele não vê | sem isso, quem tem a biblioteca em 2 discos não consegue tirar repetidos nem mandar para a quarentena o que está na parte 2 | F-05 Etapa 5 (2026-12-11) |
| 19 | Conferência visual das janelas "Onde salvar" e "Disco cheio" (`janela_discos.py`) e teste real com um disco USB de verdade (letra trocada, desligar no meio) | os testes usam pastas como discos; a lista de discos do Windows (`listar_discos`, ctypes) e o visual só foram exercitados sem USB | F-05 Etapa 5 (2026-12-11) |

## Ideias guardadas

Nada aqui é implantado sem o usuário pedir. Anote a data e a frase dele.

- 2026-12-10, futuro (depois da V2): virar um **organizador de arquivos em geral**: "ele procurará todo tipo de
  arquivo no computador afim de encontrar duplicados e versões do mesmo arquivo porem com dados diferentes".
  Pontos para o escopo, quando for a hora: duplicado exato (mesmo SHA-256) já tem base no F-10 (verificar
  duplicados); "versão do mesmo arquivo com dados diferentes" é outro problema (nome parecido, conteúdo
  parecido, qual é a mais nova); onde procura (o computador inteiro, pastas escolhidas, pastas do sistema
  fora); nunca apagar de vez (só quarentena do F-03, com desfazer).
- 2026-11-06, V2: "diferenciar imagens que têm pessoas de outras que não têm, pq grande parte das fotos são prints de tela, fotos aleatórias etc".
- 2026-11-06: conferência por amostragem com a conta via Google Photos Picker API ("compare com dados do Google fotos ligando na conta").

## Feitas recentemente

| Data | Item | Commit |
|---|---|---|
| 2026-12-10 | F-01 Etapa 8 (e item 5 daqui): passos 1 a 4 no Takeout real, 20.102 copiados e conferidos, 0 corrompidos, 0 falhas, a conta fecha (detalhe no Andamento do `docs/roteiro-mvp.md`) | sem código (registro) |
| 2026-12-10 | F-07: falso "corrompido" em vídeo e lixeira do Google em pasta separada | `ac4838c` |
| 2026-12-10 | F-03: quarentena no lugar da Lixeira, com desfazer das 10 últimas e pergunta depois da cópia | commit "F-03" (ver `git log`) |
| 2026-12-10 | F-02 M5: mover para a Lixeira com conferência, registro e desfazer | commit "F-02 M5" (ver `git log`) |
| 2026-12-10 | F-02 M4 + F-01 Etapas 5 a 7: organizar por data (cópia conferida) e relatório | commit "F-02 M4" (ver `git log`) |
| 2026-12-10 | F-02 M3 + F-01 Etapas 3 e 4: conferir o conteúdo e tirar duplicados | commit "F-02 M3" (ver `git log`) |
| 2026-12-09 | F-01 Etapa 2: casamento foto ↔ JSON | commit "F-01 Etapa 2" (ver `git log`) |
| 2026-12-09 | F-02 M2: barra de progresso, pausar, continuar, parar | commit "F-02 M2" (ver `git log`) |
| 2026-12-09 | Primeiro commit do repositório | primeiro commit (ver `git log`) |
| 2026-12-09 | Etapa 1 (verificar zips) + M1 (janela base) | primeiro commit |
| 2026-11-06 | Etapa 0: esqueleto Python, CLI, check.py | sem commit |
| 2026-11-06 | Dia com mais de 1000 fotos fica inteiro numa pasta | sem commit |
| 2026-11-06 | Regra das pastas definida: até 1000, dia não se divide, datas BR | sem commit |
| 2026-11-06 | Objetivo e stack definidos; roteiro do MVP escrito | sem commit |
