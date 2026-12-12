# Escopo — Proteção das pastas de sistema e de programas (F-22)

Data: 11/12/2026 · Status: aprovado

## Legenda dos códigos

- F-10: verificar duplicados (busca e revisão dos repetidos)
- F-22: proteção das pastas de sistema e de programas (este item)
- F-23: "Desfazer" que deixa arquivo na quarentena
- F-25: juntar e organizar pastas
- F-26: pesquisa de arquivos por categoria e por pasta

## Escopo

- **Problema:** em 11/12/2026 a busca de repetidos incluiu pastas que não são de fotos, e imagens de que programas
  dependem foram para a quarentena (o usuário mandou Desfazer; os programas voltaram normais). Hoje só o **nome** da
  pasta decide (`PASTAS_DO_SISTEMA` em `duplicados.py`), e a quarentena (`tirar.py`) não confere nada.
- **Decisão:**
  1. Módulo `protecao.py` com uma função única que diz se uma pasta é "de sistema ou de programa" e dá o motivo.
  2. Sinais combinados: lista de nomes ampliada; pasta com `.exe`, `.dll`, `.msi` ou `.jar` junto; pastas de
     desenvolvimento e de jogos (`node_modules`, `.git`, `.venv`, `site-packages`, `Steam`, `Epic Games`).
  3. A busca (F-10) pula essas pastas sozinha e o resultado mostra "N pastas de programas ignoradas", com a lista e o
     motivo de cada uma.
  4. `tirar.py` confere de novo e **não move** arquivo em pasta protegida, mesmo vindo de lista antiga: aparece como
     "protegido, não movido", com o motivo.
  5. O Juntar (F-25) troca o bloqueio próprio (`pasta_bloqueada`) pela mesma função; a pesquisa (F-26) usa a mesma
     quando for feita.
- **Já existe (avaliado):** `PASTAS_DO_SISTEMA` na busca e `pasta_bloqueada` no Juntar. Cobrem só o nome das pastas do
  Windows e de `Program Files`; falta a pasta de programa fora desses lugares e a conferência na hora de mover.
- **Alternativas descartadas:** só ampliar a lista de nomes (deixa passar tudo que não está nela); lista "branca" de
  pastas escolhidas a dedo (trabalhosa, e a árvore com quadradinhos já existe).
- **Fora de escopo:** opção de incluir pasta protegida de propósito; detectar programa pelo registro do Windows; tratar
  o F-23; mexer no que já está na quarentena.
- **Regras e bordas decididas:**
  - A protegida nunca é movida, nem se o usuário marcar à mão.
  - A pasta raiz escolhida que for protegida (ex.: `D:\Games`) não é varrida, e a tela diz por quê.
  - Na dúvida (pasta que não conseguiu ler), trata como protegida.
  - O sinal `.exe`/`.dll` olha só a pasta e a vizinha de cima, para não pular uma pasta de fotos por causa de um
    instalador solto; o ponto exato é calibrado em teste.
- **Dados/privacidade:** nada novo é gravado, só a lista de pastas ignoradas na tela e no resultado da busca.
- **Riscos e plano B:**
  1. Pular demais (pasta de fotos some da busca): a tela lista tudo que foi ignorado e o motivo; a regra do `.exe`
     fica restrita.
  2. Pular de menos (programa de nome estranho passa): a conferência na quarentena também usa a função, e o Desfazer
     existe.
  3. Lentidão (olhar o conteúdo de cada pasta): fazer uma vez por pasta, com cache na busca.
- **Pré-mortem:** (a) a regra do `.exe` pulou álbuns de fotos; (b) o Juntar e a busca divergiram de novo; (c) outro
  caminho que move arquivo (`mover.py`, `rearrumacao.py`) ficou sem conferência. Para o (c), a Etapa 3 lista todos os
  pontos que movem arquivo e confere cada um.
- **Critério de pronto:**
  - Testes sintéticos: pasta de programa com `.exe` e imagens, fora de `Program Files`, é pulada pela busca,
    bloqueada na quarentena e recusada como origem do Juntar.
  - Pasta de fotos comum com um instalador solto na raiz **não** é pulada.
  - `check.py` verde.
  - O usuário confere na tela o aviso "N pastas ignoradas".
- **Etapas e modelo de IA recomendado:**
  1. `protecao.py` com testes: mais capaz (Opus).
  2. Ligar na busca, no resultado e na janela: intermediário (Sonnet).
  3. Conferência no `tirar.py` e demais pontos que movem arquivo; trocar o bloqueio do Juntar: mais capaz (Opus).
  4. Teste real no `D:\` do usuário, só leitura: intermediário (Sonnet).
- **Perguntas ainda abertas:** nenhuma.
