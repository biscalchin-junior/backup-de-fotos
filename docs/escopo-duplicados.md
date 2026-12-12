# Escopo — Verificar duplicados (F-10)

Data: 10/12/2026 · Status: aprovado (usuário escreveu "aceito aprovo" no chat em 10/12/2026)

Item da fila: F-10 (substitui a M6 do F-02). Roteiro de execução: `docs/roteiro-duplicados.md`.

## Legenda dos códigos

- F-02: menu clicável com os comandos de organização (`docs/escopo-menu.md`)
- M6: procurar duplicados em qualquer pasta (etapa do F-02; passa a ser o F-10)
- M7: organizar por tipo (prints) e por álbum (hard links) (etapa do F-02)
- F-03: quarentena no lugar da Lixeira, com desfazer das 10 últimas (`docs/escopo-quarentena.md`)
- F-04: potência de processamento (vários núcleos sem travar o computador)
- F-05: passo único (conferir e extrair na mesma leitura; duplicados fora do fluxo) (`docs/escopo-passos.md`)
- F-10: verificar duplicados (este escopo)
- F-11: achar o recorte da mesma foto (iPhone 4:3 × 16:9)
- V2: separar fotos com pessoas de prints (ideia guardada)
- regra 1: a origem nunca é alterada sem pedido; o programa nunca apaga de vez (`docs/roteiro-mvp.md`)
- regra 3: toda cópia e todo movimento conferidos pelo SHA-256 (`docs/roteiro-mvp.md`)

## Problema

Depois do F-05, a biblioteca não tem duas fotos idênticas (cada conteúdo é gravado uma vez: `biblioteca.sha256` é a
chave). Os repetidos estão fora dela (HD antigo, backup do celular, WhatsApp) ou são fotos parecidas, não idênticas
(versão comprimida, redimensionada, girada, rajada). Hoje não há como achar nem limpar isso com segurança.

## Decisão

Ferramenta "Verificar duplicados" na aba Ferramentas (substitui a M6 do F-02):

1. **Escolher pastas:** árvore dos discos internos e USB com quadradinhos, abrindo pasta por pasta; sem pastas do
   sistema (Windows, Arquivos de Programas, AppData), sem a quarentena e a área `.backup-fotos`; zips ficam de fora.
   A biblioteca aparece como uma pasta que pode ser marcada.
2. **Filtros antes da busca:** tamanho mínimo (padrão 50 KB), fotos / vídeos / os dois, só entre pastas diferentes
   (desligado por padrão), período de datas (pela data de dentro da foto).
3. **Tipo de busca escolhido na hora**, combinando à vontade:
   - Idêntico: mesmo SHA-256 (fotos e vídeos);
   - Parecida: mesma imagem em outro tamanho/compressão/formato, com régua de rigor (estrita / média / solta,
     padrão estrita) e a opção "girada ou espelhada" (90°, 180°, espelho); só fotos;
   - Rápida: mesmo nome + tamanho, sem abrir (marcada "provável");
   - Mesma hora de captura: data de dentro da foto, mesmo segundo.
4. **Revisão lado a lado:** cada grupo (2, 3 ou mais cópias, na mesma pasta ou em pastas diferentes) mostra as
   cópias em colunas com miniatura (vídeo com ícone), caminho, tamanho, resolução e data; duplo clique abre no
   visualizador do Windows. A pessoa escolhe qual fica; as outras vão para a quarentena.
   - Sugestão de qual fica: biblioteca / pasta preferida, maior resolução, dados de câmera mais completos, tem GPS,
     data mais antiga, nome "limpo" (sem ` (1)`, `cópia`, `-WA0001`).
   - "Aceitar as sugestões de todos os grupos": **só nos grupos idênticos** (e nos rápidos já confirmados pelo
     conteúdo). Parecida e mesma hora pedem confirmação grupo a grupo.
   - Pasta preferida: "sempre manter a cópia da pasta X" vale para todos os grupos.
   - Pasta intocável (a "pasta de referência" do dupeGuru): só serve de comparação; nada dela sai.
   - Espaço que será liberado; grupos ordenados do que mais ocupa para o que menos.
   - Aviso quando a cópia que sai tem GPS ou data que a que fica não tem (pesa na sugestão). O arquivo que fica
     nunca é alterado.
   - "Não são repetidas": grupo marcado não aparece nas próximas buscas (dá para desmarcar).
5. **Pares andam juntos:** Live Photo (HEIC/JPG + MOV de mesmo nome), RAW + JPG, arquivos de edição (`.AAE`,
   `.xmp`) e `.json` do Google vão juntos para a quarentena ou ficam juntos.
6. **Mover:** para a quarentena do F-03 (mesmo disco, nunca apaga de vez; regra 1), com Desfazer na lista das 10
   últimas. Antes de cada movimento, relê e confere pelo SHA-256 que o arquivo ainda é o mesmo e que a cópia que fica
   existe (regra 3).
7. **Guarda e continua:** a busca e as escolhas ficam guardadas; ao abrir, "Continuar a revisão de <data>".
8. **Com ou sem biblioteca:** com biblioteca, o registro vai para o manifesto dela; sem, para um arquivo do programa
   na pasta do usuário, com o mesmo Desfazer.
9. **Foto da biblioteca pode sair:** o manifesto anota "tirada pelo usuário" e o passo 1 não a traz de volta
   (hoje `extracao._acertar_biblioteca` extrairia de novo); o Desfazer devolve e limpa a anotação.
10. **Exportar a lista de grupos** em HTML e CSV (reaproveita `relatorio.py`).

## Já existe (avaliado)

SHA-256 em fluxo e medidor (`inventario.py`), datas de dentro da foto (`datas.py`), quarentena (`quarentena.py`),
mover com conferência, registro e desfazer (`mover.py`, tabelas `operacoes`/`operacao_itens`), pausar/parar
(`controle.Controle`), regra de qual cópia fica (`duplicatas._preferencia`, só para o Takeout), Pillow + pillow-heif
(miniaturas e comparação de imagem sem biblioteca nova), relatório HTML/CSV (`relatorio.py`). Programas de fora
avaliados: Czkawka, dupeGuru, Immich e ferramentas dele (immich-deduper, immich-lib), fclones, imagededup, difPy:
fazem a busca, mas não conhecem a biblioteca, a quarentena nem o desfazer. Lacuna: árvore de pastas, filtros, busca
parecida/hora/rápida, pares, tela de revisão, guarda da revisão, anotação "tirada pelo usuário" no passo 1, registro
sem biblioteca.

## Alternativas descartadas

- Só relatório HTML sem mover (mais barata): o usuário quer escolher lado a lado e tirar.
- Procurar só dentro da biblioteca: dá zero por construção (F-05).
- Usar um programa pronto de terceiros: não conhece a biblioteca nem a quarentena/desfazer.
- Trocar a cópia por atalho (hard link): editar numa pasta muda na outra, só no mesmo disco, o Windows mostra o
  tamanho cheio nas duas; decide-se com a M7 do F-02.

## Fora de escopo

Vídeo "parecido" (sem programa de vídeo instalado); apagar de vez; zips e disco de rede; juntar automaticamente sem
revisão nos tipos parecida/mesma hora; copiar GPS/data para a cópia que fica (mudaria o SHA-256); atalho/hard link
(M7); busca por inteligência artificial "mesma cena" e rostos (V2); recorte da mesma foto 4:3 × 16:9 (F-11, no fim da
fila).

## Regras e bordas decididas

- Rápida e parecida nunca movem sem conferir: a rápida é confirmada pelo SHA-256 antes de mover.
- Grupos "parecida" se formam por semelhança encadeada; a régua de rigor fica visível no grupo.
- Arquivo que mudou ou sumiu desde a busca: não é mexido e é listado.
- Caminho que passaria de 260 caracteres na quarentena: fica e é listado (regra do `mover.py`).
- Impressões (SHA-256 e a "impressão visual") guardadas por caminho + tamanho + data de modificação: a segunda busca
  não relê o que não mudou.
- Pausar, continuar e parar como nos passos; usa o nível de núcleos do F-04 quando existir.

## Dados/privacidade

Nada sai do computador. Nasce: tabelas novas de buscas, grupos, escolhas, "não são repetidas" e cache de impressões
(manifesto schema 8, com migração e teste; ou o arquivo do programa na pasta do usuário) e a anotação "tirada pelo
usuário" na biblioteca.

## Riscos e plano B (pré-mortem)

1. "Parecida"/"mesma hora" junta fotos diferentes e o usuário perde uma foto única → sem aceitar em massa nesses
   tipos, miniaturas lado a lado, "não são repetidas", régua padrão "estrita", quarentena + Desfazer.
2. Busca lenta em pastas enormes (a parecida precisa abrir cada foto) → cache de impressões, filtros, rápida como
   primeiro filtro, pausa/continua, vários núcleos (F-04).
3. Foto tirada da biblioteca volta na próxima rodada, ou o Desfazer não volta, ou um par (Live Photo) se separa →
   anotação no manifesto lida pelo passo 1; teste sintético "tirar → rodar passo 1 → não volta → desfazer → volta";
   teste de pares.

## Critério de pronto

- `check.py` verde com testes novos (fotos sintéticas criadas no teste): os 4 tipos de busca, os 4 filtros, grupos de
  2 e 3 na mesma pasta e em pastas diferentes, cópia girada e espelhada achada, sugestão de qual fica, pasta
  preferida, pasta intocável nunca perde arquivo, aceitar em massa só no idêntico, aviso de GPS/data, "não são
  repetidas" lembrado, Live Photo e RAW+JPG não se separam, conferência antes de mover (arquivo mudado não sai),
  quarentena + desfazer, foto da biblioteca não volta no passo 1, migração 7→8, guarda e continua, uso sem
  biblioteca, exportação HTML/CSV.
- Conferência visual do usuário: árvore, filtros, escolha de tipo, revisão lado a lado, mover e desfazer numa pasta de
  teste.

## Etapas e modelo de IA recomendado

Ver a tabela em `docs/roteiro-duplicados.md` (6 etapas, uma por sessão). Ordem na fila: depois do roteiro dos passos
(`docs/roteiro-passos.md`, Etapas 5 a 8), que mexe na mesma janela e no manifesto.

## Perguntas ainda abertas

Nenhuma.
