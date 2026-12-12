# Escopo — Menu clicável com os comandos de organização (F-02)

Data: 09/12/2026 · Status: aprovado (usuário escreveu "aprovo" no chat em 09/12/2026)

**Legenda dos códigos**
- F-01: item da fila "MVP: extrair e organizar o Takeout" (`docs/fila.md`).
- F-02: item da fila "Menu clicável com os comandos de organização" (`docs/fila.md`).
- Regra 1 do roteiro: "A origem nunca é alterada" (`docs/roteiro-mvp.md`, Regras).
- Etapa 1: inventário e integridade dos zips; Etapa 2: casamento mídia ↔ JSON; Etapa 3: validação de conteúdo;
  Etapa 4: duplicatas; Etapa 5: data de captura; Etapa 6: organização e cópia; Etapa 7: relatório
  (`docs/roteiro-mvp.md`, Etapas).
- M1 a M8: etapas deste escopo (tabela "Etapas e modelo de IA recomendado", abaixo).

---

- **Problema:** organizar ~20,1 mil fotos e vídeos únicos (~213 GiB) vindos do Takeout e de pastas soltas exige
  comandos digitados e decisões na ordem certa. O usuário quer fazer tudo clicando, com segurança contra perda.
- **Decisão:** janela do Windows feita em **Tkinter** (vem com o Python; sem servidor, sem navegador).
  - *(Trocado por 2 passos em 11/12/2026, `docs/escopo-passos.md`.)* **Tela principal com 4 passos guiados, em ordem:** 1) Verificar o Takeout; 2) Extrair e tirar duplicados;
    3) Organizar por data; 4) Ver o relatório. A tela mostra o estado atual e sugere o próximo passo.
  - **Aba "Ferramentas":** procurar duplicados em qualquer pasta; organizar por tipo (fotos / vídeos / prints);
    organizar por álbum do Google; juntar pastas soltas; desfazer a última operação.
  - **Copiar ou mover em cada ação.** "Mover" = copiar → conferir SHA-256 da cópia → mandar o original para a
    **Lixeira do Windows**. **Zips nunca são apagados.**
  - A janela cresce junto com o roteiro F-01: cada botão nasce com a sua etapa; o que não está pronto aparece
    apagado com "em breve". A janela chama as mesmas funções da linha de comando `backup-fotos` (sem lógica duplicada).
- **Já existe (avaliado):** o programa hoje só tem `backup-fotos --help/--version` (Etapa 0). O digiKam (bancos em
  `E:\Takeout`) organiza fotos, mas não lê os zips do Takeout nem casa os JSON; lacuna: extração íntegra
  e conferida com as regras de pasta já decididas.
- **Alternativas descartadas:** menu numerado no terminal (mais barato, mas o usuário quer clique); página no
  navegador (exige servidor e porta local); menu "gigante" de botões soltos (risco de rodar fora de ordem).
- **Fora de escopo:** reconhecimento de rostos / "o que não tem pessoas" (V2); organizar por local (GPS);
  apagar zips; qualquer envio para internet ou nuvem; editar fotos.
- **Regras e bordas decididas:**
  - **Regra 1 do roteiro muda:** zips nunca são apagados; outros arquivos só vão para a Lixeira por ação explícita
    do usuário, depois da conferência por hash. Nunca exclusão definitiva.
  - Antes de mover ou mandar para a Lixeira: **simulação** (quantos arquivos, espaço, origem e destino) e confirmação.
  - Só mexe em foto e vídeo (tipo detectado pelo conteúdo); documentos e outros arquivos são ignorados.
  - **Duplicados:** fica o que está na biblioteca organizada; senão, o mais antigo; os outros vão para a Lixeira.
    O relatório lista cada grupo com os caminhos de todos.
  - **Por álbum:** pastas de álbum com links do Windows (hard links: o mesmo arquivo em duas pastas sem ocupar
    espaço duas vezes); só no mesmo disco da biblioteca.
  - **Por tipo:** prints separados pelo nome (`Screenshot_…` e parecidos).
  - Ano/mês é uma opção da organização por data.
  - **Destino padrão:** `C:\Users\usuario\Pictures\Fotos organizadas` (trocável na janela); espaço livre
    conferido antes.
  - **Rodada nova** (Takeout futuro, fotos do celular): só acrescenta o que é novo, sem renumerar pastas antigas.
  - **Trabalho longo** em segundo plano, com barra de progresso, pausar e retomar; a janela nunca congela.
  - **Pastas soltas** são lidas depois dos zips e se juntam a tudo (decisão de 09/12/2026 no roteiro).
- **Dados/privacidade:** tudo local. Nasce um registro (SQLite) junto da biblioteca com caminhos, hashes e o
  histórico de operações (base do "desfazer"). Nada sai do computador. Nenhuma foto real entra no repositório.
- **Riscos e plano B:**
  1. Janela congela durante horas → processamento em segundo plano com pausar/retomar (M2).
  2. Mover a pasta errada → simulação, confirmação, Lixeira e desfazer (M5).
  3. Menu nunca fica pronto → um botão por etapa, cada um usável assim que nasce.
- **Critério de pronto:** pela janela, só com cliques, fazer o ciclo verificar → extrair → organizar → relatório
  num Takeout sintético criado pelo teste; a conta fecha (entrada = soma dos estados); mover para a Lixeira e
  desfazer sem perder nada; segunda execução não muda nada; `.venv\Scripts\python check.py` verde.
- **Etapas e modelo de IA recomendado:**

| # | Entrega | Modelo |
|---|---|---|
| M1 | Janela base + botão "Verificar Takeout" (junto com a Etapa 1) | mais capaz |
| M2 | Trabalho em segundo plano: progresso, pausar, retomar | intermediário |
| M3 | "Extrair e tirar duplicados" (Etapas 2 a 4) | mais capaz |
| M4 | "Organizar por data" e "Relatório" (Etapas 5 a 7) | mais capaz |
| M5 | Mover com segurança: conferência, Lixeira, registro de operações e desfazer | mais capaz |
| M6 | Ferramenta "Procurar duplicados" em qualquer pasta | intermediário |
| M7 | Organizar por tipo (prints) e por álbum (hard links) | intermediário |
| M8 | Rodada nova só com o que for novo | mais capaz |

- **Perguntas ainda abertas:** nenhuma.

## Andamento

- 2026-12-09: **M1 concluída** (junto com a Etapa 1 do roteiro). Janela em `src/backup_fotos/janela.py`, aberta por
  `.venv\Scripts\backup-fotos-janela.exe` ou `backup-fotos janela`. Só o passo 1 funciona; o resto aparece
  apagado com "Em breve.". Próxima: **M2** (progresso, pausar, retomar), modelo intermediário.
- 2026-12-09: **M2 concluída.** `src/backup_fotos/controle.py` (pausar, continuar, parar) usado pela verificação;
  janela com barra de progresso, tempo restante e botões "Pausar"/"Continuar" e "Parar". Os próximos passos
  (M3 em diante) devem receber o mesmo `Controle` e avisar o andamento com `Progresso`. Próxima: **M3**
  (extrair e tirar duplicados, junto com as Etapas 2 a 4 do roteiro), modelo mais capaz.
- 2026-12-10: **M3 concluída** (junto com as Etapas 3 e 4 do roteiro). Passo 2 "Extrair e tirar duplicados" ativo
  na janela e na linha de comando (`backup-fotos conferir`), em `src/backup_fotos/conferencia.py`: confere o conteúdo
  de cada foto e vídeo e dá a cada arquivo o estado copiar, duplicata, corrompido ou ignorado. **Nada é copiado
  neste passo:** a cópia para a biblioteca nasce no passo 3 (M4, Etapa 6). Próxima: **M4** (organizar por data e
  relatório, Etapas 5 a 7), modelo mais capaz.
- 2026-12-10: **M4 concluída** (junto com as Etapas 5 a 7 do roteiro). Passo 3 "Organizar por data" (simulação,
  pergunta, cópia conferida) e passo 4 "Ver o relatório" ativos na janela e na linha de comando (`backup-fotos
  organizar [--simular]`, `backup-fotos relatorio [--abrir]`), em `datas.py`, `organizacao.py` e `relatorio.py`.
  Por enquanto só **copia** (a origem não muda); "mover" com Lixeira e desfazer é a M5. **Não feito nesta etapa:** a
  opção "Ano/mês" da organização por data (decisão do escopo sem formato de pasta definido; anotada em
  `docs/PENDENCIAS.md`). Próxima: **M5** (mover com segurança: conferência, Lixeira, registro de operações e
  desfazer), modelo mais capaz.
- 2026-12-10: **M5 concluída.** `src/backup_fotos/mover.py` e `lixeira.py`: no passo 3, "Copiar" (padrão) ou "Mover";
  em "Mover", depois da cópia, simulação e confirmação, e cada original de pasta solta já na biblioteca vai para a
  Lixeira do Windows depois de conferido (SHA-256 do original e da cópia). Registro no manifesto (schema 5) e
  "Desfazer a última operação" (janela) / `backup-fotos desfazer`: copia de volta da biblioteca, conferido, sem
  substituir nada. **Decisão de implementação:** o desfazer não tira o arquivo da Lixeira (o Windows não oferece um
  jeito seguro de restaurar por programa); ele recria o original a partir da cópia conferida, e a cópia na Lixeira
  continua lá. Só operações "mover" são desfeitas (a cópia para a biblioteca não apaga nada). Próxima: **M6**
  (procurar duplicados em qualquer pasta), modelo intermediário.
- 2026-12-10: **M5 ajustada pelo F-03** (`docs/escopo-quarentena.md`): a Lixeira saiu do programa (`lixeira.py`
  removido). Os originais vão para a quarentena do programa no mesmo disco (`quarentena.py`); a escolha
  "Copiar/Mover" saiu (o passo 3 sempre copia e depois pergunta, com "Não" como padrão); o desfazer alcança as 10
  últimas operações e move os arquivos de volta da quarentena (manifesto schema 6). M6 e M7 vão usar a quarentena.
- 2026-12-10: **M6 passou para o F-10** (verificar duplicados, `docs/escopo-duplicados.md`, roteiro
  `docs/roteiro-duplicados.md`): árvore de pastas, filtros, 4 tipos de busca, revisão lado a lado e quarentena com
  desfazer. A troca da cópia por atalho (hard link) ficou fora do F-10 e é decidida na M7.
- 2026-12-11: **M7 reescopada** (`docs/escopo-prints.md`, aprovado): "por álbum" passou ao F-18 (pasta Eventos, links
  rígidos, `docs/escopo-eventos.md`); a M7 virou só "Prints" na biblioteca (pasta `Prints` ao lado dos anos, com links
  rígidos, reconhecida pelo nome), a fazer **depois do F-18**. **M8 coberta pelo F-05** (acrescentar só o novo,
  `docs/escopo-passos.md`; `extracao.py`): sem etapa própria.
