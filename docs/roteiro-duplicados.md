# Roteiro — Verificar duplicados (F-10)

Escopo aprovado: `docs/escopo-duplicados.md` (10/12/2026). Para retomar numa sessão nova, depois de `/clear` e `/model`:
*"Continue o roteiro docs/roteiro-duplicados.md: faça a Etapa N."*

## Legenda dos códigos

- F-03: quarentena no lugar da Lixeira, com desfazer das 10 últimas
- F-04: potência de processamento (vários núcleos sem travar o computador)
- F-10: verificar duplicados (este roteiro)
- regras 1 e 3: do `docs/roteiro-mvp.md` (origem só leitura e nunca apagar de vez; cópia/movimento conferido pelo
  SHA-256)

## Por quê

Achar fotos e vídeos repetidos (idênticos, parecidos, rápidos por nome + tamanho, mesma hora) em pastas escolhidas,
mostrar lado a lado e tirar para a quarentena com Desfazer, sem nunca separar pares nem perder foto única.

## Regras (valem em todas as etapas)

- As regras 1 e 3 do `docs/roteiro-mvp.md` continuam valendo; nada é apagado de vez.
- Manifesto: mudou o formato? Migração com teste no mesmo commit (schema 7 → 8 na Etapa 1).
- Busca e regras em módulo próprio (`src/backup_fotos/duplicados.py` ou nome equivalente); a janela só chama funções
  (sem lógica duplicada); `duplicatas.py` (estado dos arquivos do Takeout) não muda de papel.
- Testes só com fotos sintéticas criadas no próprio teste; nunca fotos reais.
- Defeito achado no caminho vai para `docs/PENDENCIAS.md`, não é consertado dentro da etapa.
- Documentos ao fechar cada etapa: `docs/ja-implementado.md`, `docs/historico-de-mudancas.md`, `AGENTS.md`
  (estrutura) quando nascer módulo novo.

## Etapas

| # | Etapa | Entrega | Pronto quando | Modelo |
|---|---|---|---|---|
| 1 | Busca e registro | varredura das pastas com filtros; 4 tipos (idêntico, parecida com girada/espelhada, rápida, mesma hora); cache de impressões; schema 8; registro com e sem biblioteca | testes dos 4 tipos, dos filtros, do cache e da migração 7→8 verdes | mais capaz (Opus) |
| 2 | Grupos e sugestão | grupos de 2+ (mesma pasta e pastas diferentes), pares juntos, sugestão de qual fica, pasta preferida e intocável, aviso de GPS/data, "não são repetidas", guarda e continua, exportar HTML/CSV | testes de grupos, pares, sugestão, intocável, guarda e continua verdes | intermediário (Sonnet) |
| 3 | Mover e desfazer | quarentena com conferência antes de mover, aceitar em massa só no idêntico, anotação "tirada pelo usuário" respeitada pelo passo 1, Desfazer | teste "tirar → passo 1 → não volta → desfazer → volta"; arquivo mudado não sai; pares não se separam | mais capaz (Opus) |
| 4 | Janela: pastas e busca | árvore com quadradinhos (discos, sem sistema), filtros, escolha dos tipos, progresso/pausar/parar | `check.py` verde; conferência visual do usuário | intermediário (Sonnet) |
| 5 | Janela: revisão | revisão lado a lado com miniaturas, sugestões, aceitar em massa, espaço liberado, mover, continuar depois | `check.py` verde; conferência visual do usuário | intermediário (Sonnet) |
| 6 | Teste real | usuário roda numa pasta de verdade (cópia de teste primeiro): busca, revisão, mover e desfazer | nada perdido; desfazer volta tudo; tempo anotado | intermediário (Sonnet) |

## Critério de pronto

O de `docs/escopo-duplicados.md`.

## Andamento

_(Uma linha por etapa fechada, a mais recente no topo: data, etapa, commit, o que ficou.)_

- 2026-12-11: Etapa 5 feita, commit "F-10 Etapa 5" (conferência visual do usuário pendente). `janela_revisao.py`
  (`JanelaRevisao`), ligada em `Janela.revisar_duplicados`/`tirar_repetidos`; "Continuar a revisão de <data>" na janela de
  busca; Desfazer também das operações sem biblioteca. Para a Etapa 6: usar primeiro uma cópia de teste de uma pasta real,
  anotar o tempo da busca e da revisão (a revisão relê SHA-256 e data do que não está no cache).
- 2026-12-11: Etapa 4 feita, commit "F-10 Etapa 4" (conferência visual do usuário pendente). `janela_duplicados.py`
  (`JanelaBusca`, `Selecao`) abre pela aba Ferramentas; a busca roda por `Janela.procurar_duplicados`;
  `duplicados.discos`, `subpastas`, `formatar_resumo`. Para a Etapa 5: o registro da busca é a biblioteca se
  `manifesto.caminho(destino)` existe, senão `None`; a revisão parte daí (`revisao.ultima_revisao`/`montar`), e a
  lista de operações da aba Ferramentas ainda não mostra as feitas sem biblioteca.

- 2026-12-11: Etapa 3 feita, commit "F-10 Etapa 3". `tirar.py` (`tirar`, `desfazer`, `listar_operacoes`,
  `formatar_resumo`), operação `duplicados` no `mover.desfazer`, manifesto schema 10 (`biblioteca.tirada_em`,
  respeitada pelo passo 1, passo 3 antigo, rearrumação e quarentena dos originais), 13 testes novos. Para as Etapas 4
  e 5: a janela chama `revisao.montar`/`escolher`/`aceitar_identicas`, depois `tirar.tirar(r, simular=True)` para a
  pergunta e `tirar.tirar(r, cancelar=..., ao_progredir=...)` (barra do `inventario.Medidor`, como o mover); a lista
  de operações e o Desfazer são `tirar.listar_operacoes(biblioteca)`/`tirar.desfazer(biblioteca, operacao=...)`
  (sem biblioteca, `None`); com biblioteca, a lista da aba Ferramentas já mostra essas operações.

- 2026-12-11: Etapa 2 feita, commit "F-10 Etapa 2". `revisao.py` (`montar`, `escolher`, `aceitar_identicas`,
  `ajustar`, `avisos`, `nao_sao_repetidas`, `exportar`), manifesto schema 9 (`dup_ajustes`, `dup_escolhas`,
  `dup_nao_repetidas`), 13 testes novos. Para a Etapa 3: mover as unidades com `sai` (`Revisao.saem`), todos os
  arquivos da unidade juntos; reler e conferir cada um antes e garantir que a cópia que fica existe; a anotação
  "tirada pelo usuário" pede o schema 10.
- 2026-12-11: Etapa 1 feita (fura a fila, pedido do usuário), commit "F-10 Etapa 1". `duplicados.py` com os 4 tipos,
  4 filtros, cache e registro (manifesto schema 8: `dup_impressoes`, `dup_buscas`, `dup_grupos`, `dup_membros`; sem
  biblioteca, `~\.backup-fotos\manifesto.sqlite`); 17 testes novos. Para a Etapa 2: os grupos saem **por tipo** e
  podem repetir arquivos entre tipos (a cópia idêntica também é parecida; a rápida pode coincidir com a idêntica):
  juntar ou esconder é dela; o cache já guarda resolução, GPS e campos de câmera (base da sugestão) para as fotos que
  passaram pela parecida; "não são repetidas" e escolhas ainda sem tabela. A anotação "tirada pelo usuário" na
  `biblioteca` não entrou no schema 8 (fica para a Etapa 3, com nova migração).
- 2026-12-10: escopo aprovado e roteiro escrito; nenhuma etapa começada.
