# Escopo — Vários núcleos na busca de repetidos (F-12)

Data: 11/12/2026 · Status: aprovado (usuário escreveu "aprovado" no chat em 11/12/2026, depois do resumo em português)

## Legenda dos códigos

- F-04: potência de processamento (vários núcleos sem travar o computador)
- F-10: verificar duplicados
- F-12: vários núcleos na busca de repetidos (este escopo)
- item 15: a busca "parecida" na régua solta cresce com o quadrado da quantidade de fotos (`docs/PENDENCIAS.md`)

- **Problema:** a busca de repetidos usa um núcleo só. Numa pasta de 115 mil arquivos (teste real de 11/12/2026),
  abrir e comparar demora muito.
- **Decisão:** usar o `nucleos.py` do F-04 para **abrir os arquivos** (`duplicados._ler_o_que_falta`) e para
  **comparar as fotos parecidas** (`duplicados._parecidas`, o item 15). O resultado tem de ser igual ao de um núcleo:
  mesmos grupos, na mesma ordem.
- **Já existe (avaliado):** `nucleos.py` (níveis, prioridade baixa, memória livre, pausa, parada, teste de
  velocidade) e o cache da busca (`dup_impressoes`), que evita ler de novo o que não mudou.
- **Alternativas descartadas:** só avisar que demora (não resolve); acelerar só a abertura (a comparação solta
  continuaria longa); biblioteca de cálculo para comparar (mais uma dependência; fica para depois se os núcleos não
  bastarem).
- **Fora de escopo:** mudar as réguas ou o que conta como repetido; mudar o formato do manifesto; acelerar a
  quarentena.
- **Regras e bordas decididas:**
  - um só nível (Normal, Forte, Extra forte) para o passo 1 e para a busca, lembrado entre usos, começando em Normal,
    trocável no meio;
  - só o processo principal grava no manifesto;
  - parar guarda o que já foi lido;
  - a janela avisa que a régua solta com "girada ou espelhada" pode demorar;
  - a busca mede a velocidade por conta própria e guarda separado do passo 1 (`Potencia(arquivo=...)`), porque a
    pasta pode estar em outro disco.
- **Dados/privacidade:** nada sai do computador. Nasce só o arquivo com a medida de velocidade da busca.
- **Riscos e plano B:**
  1. Disco mecânico ou USB fica mais lento com várias leituras ao mesmo tempo → a medição escolhe menos processos.
  2. Grupos diferentes dos de um núcleo → teste comparando os dois resultados.
  3. Falta de memória na comparação (cada processo guarda sua cópia do índice) → o limite por memória livre reduz os
     processos.
- **Critério de pronto:** `check.py` verde, com testes de "1 núcleo e vários dão os mesmos grupos", pausa e parada.
  Numa pasta real, Extra forte mais rápido que um núcleo, com o computador usável.
- **Quando:** depois do teste do F-10 (Etapa 6 do `docs/roteiro-duplicados.md`) e antes da Etapa 5 do
  `docs/roteiro-passos.md`.
- **Etapas e modelo de IA recomendado** (uma por sessão):

| Etapa | Entrega | Modelo |
|---|---|---|
| 1 | Abrir os arquivos em vários núcleos | mais capaz |
| 2 | Comparar em vários núcleos | mais capaz |
| 3 | Seletor de nível e aviso na janela (o mesmo seletor da Etapa 7 do `docs/roteiro-passos.md`) | intermediário |

- **Perguntas ainda abertas:** nenhuma.

## Acréscimo: linha de uso na janela

Data: 11/12/2026 · Status: aprovado (usuário escreveu "aprovo" no chat em 11/12/2026, depois do resumo em português)

- **Problema:** na pasta real não dava para saber se a potência escolhida estava valendo.
- **Decisão:** linha embaixo do seletor, atualizada a cada segundo durante a busca: processos trabalhando (de quantos
  núcleos), se está testando a velocidade, memória do programa e memória livre no computador.
- **Fora de escopo:** gráficos; o passo 1.
- **Limite:** o número é de processos trabalhando, uma aproximação dos núcleos em uso.
