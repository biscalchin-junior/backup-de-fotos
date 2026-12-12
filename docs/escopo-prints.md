# Escopo — Prints na biblioteca (M7 do F-02)

Data: 11/12/2026 · Status: aprovado (usuário escreveu "aprovo" no chat em 11/12/2026)

**Legenda dos códigos**
- F-02: item da fila "Menu clicável com os comandos de organização" (`docs/fila.md`; escopo em `docs/escopo-menu.md`).
- M7: etapa do F-02, "organizar por tipo (prints) e por álbum (hard links)".
- M8: etapa do F-02, "rodada nova só com o que for novo".
- F-05: item da fila "reorganizar os passos" (entrega o "acrescentar só o novo").
- F-18: item da fila "pasta Eventos na biblioteca", com links rígidos (`docs/escopo-eventos.md`).
- F-25: item da fila "juntar e organizar pastas" (`docs/escopo-juntar-pastas.md`).

---

- **Problema:** prints e fotos da câmera ficam misturados em `Ano\Mês`; o usuário quer separá-los sem mexer no que já
  está organizado.
- **Decisão:** botão "Prints" na aba Ferramentas, no molde do "Eventos" (F-18). Cria a pasta `Prints` ao lado dos
  anos, com **links rígidos** para os prints: a foto continua em `Ano\Mês` e aparece também em `Prints`, sem ocupar
  espaço a mais. Lista o que reconheceu, mostra prévia, pede confirmação e tem "Desfazer" (só tira os links).
- **Já existe (avaliado):** M8 está coberta pelo F-05 (acrescentar só o novo: foto já na biblioteca, pelo SHA-256, é
  lida e conferida mas não gravada de novo; `docs/escopo-passos.md`, `extracao.py`). "Por álbum" passou a ser o F-18.
  O F-25 já separa Fotos e Vídeos. Falta só o reconhecimento de print: hoje "Screenshot" só serve para tirar a data
  do nome (`datas.py`).
- **Alternativas descartadas:** pasta `Prints` dentro de cada mês (muda o lugar de arquivos já organizados); só um
  marcador na lista (não dá para abrir a pasta); detecção por conteúdo ou inteligência artificial (erra mais; V2).
- **Fora de escopo:** o juntar do F-25 separar prints (depois); print renomeado; mover ou apagar qualquer arquivo;
  organizar por álbum (é o F-18).
- **Regras e bordas decididas:**
  - Reconhece só pelo nome, com lista de padrões fixa e visível na tela: `Screenshot_…`, `Screenshot (n)`,
    `Captura de tela…` e parecidos (a lista exata sai do código e dos arquivos reais do usuário, na Etapa 1).
  - Foto, vídeo e arquivo que não bate com o padrão nunca entram.
  - Disco que não aceita link rígido: o programa avisa e não cria nada.
  - Nome repetido em `Prints`: o programa ajusta o nome do link, sem substituir nada.
  - Foto tirada da biblioteca pelo usuário sai também de `Prints`.
  - A busca de repetidos ignora `Prints`, como faz com `Eventos`.
  - Rodar de novo só acrescenta o que é novo.
- **Dados/privacidade:** nasce só o registro dos links no manifesto, local. Nada sai do computador.
- **Riscos e plano B:** (1) editar o print em `Prints` muda o de `Ano\Mês` (mesmo arquivo): a tela avisa antes;
  (2) o Explorador pode somar o tamanho duas vezes (o disco não gasta o dobro); (3) copiar a biblioteca para outro
  disco duplica o espaço dos prints: desfazer os links antes e recriar depois.
- **Critério de pronto:** testes com arquivos sintéticos mostrando que só os nomes de print entram, que "Desfazer"
  só tira os links, que a busca de repetidos ignora `Prints` e que, sem suporte a link rígido, nada é criado;
  `check.py` verde; depois o usuário confere `Prints` na biblioteca real.
- **Dependência:** fazer **depois do F-18**, para reaproveitar o código de link rígido e de desfazer (o F-18 está
  `escopado`, sem código).
- **Etapas e modelo de IA recomendado:**

| # | Entrega | Modelo |
|---|---|---|
| 1 | Reconhecimento por nome e registro dos links | mais capaz (mexe na biblioteca) |
| 2 | Criar e desfazer a pasta `Prints` | mais capaz |
| 3 | Tela da lista (prévia, confirmação, Desfazer) | intermediário |

- **Perguntas ainda abertas:** nenhuma.
