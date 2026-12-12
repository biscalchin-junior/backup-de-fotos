# Escopo — Quarentena no lugar da Lixeira, com desfazer das 10 últimas (ajuste da M5 do F-02)

Data: 10/12/2026 · Status: aprovado (usuário escreveu "aprovo" no chat em 10/12/2026)

**Legenda dos códigos**
- F-02: item da fila "Menu clicável com os comandos de organização" (`docs/fila.md`).
- F-03: item da fila "Quarentena no lugar da Lixeira, com desfazer das 10 últimas" (`docs/fila.md`).
- M5: etapa do F-02 "Mover com segurança: conferência, Lixeira, registro de operações e desfazer";
  M6: "Ferramenta Procurar duplicados em qualquer pasta"; M7: "Organizar por tipo (prints) e por álbum (hard
  links)" (`docs/escopo-menu.md`).
- Regra 1 do roteiro: "A origem nunca é alterada sem pedido" (`docs/roteiro-mvp.md`, Regras).

---

- **Problema:** o Windows apaga de vez, sem passar pela Lixeira, arquivo maior que o limite dela (ou de disco sem
  Lixeira). O "Mover" da M5 depende da Lixeira: num lote de milhares de arquivos, um clique errado no aviso do
  Windows apaga de vez. E o desfazer só alcança a última operação.
- **Decisão:**
  - Os originais tirados do lugar vão para uma **quarentena do programa**, no **mesmo disco** do original:
    `<raiz do disco>\Quarentena backup-fotos\<AAAA-MM-DD HHhMMmSS>\<caminho original sem a letra do disco>`
    (ex.: `E:\Quarentena backup-fotos\2026-12-10 15h30m05\Google Fotos\solta\IMG_1.jpg`). É só troca de pasta:
    instantânea, sem limite de tamanho, sem copiar.
  - **A Lixeira sai do programa.** Quarentena + desfazer é o único jeito de o programa tirar um arquivo do lugar
    (M6 e M7 vão usar o mesmo caminho).
  - **Desfazer:** aba Ferramentas com a lista das **10 últimas operações** (data, quantos arquivos, tamanho), cada
    uma com o seu "Desfazer"; move cada arquivo de volta para o lugar de antes (de verdade).
  - **Sai a escolha "Copiar/Mover":** o passo 3 sempre copia; depois da cópia conferida, se houver originais de
    pastas soltas na biblioteca, pergunta "Mandar N originais (X) para a quarentena?", com **"Não"** como botão
    padrão.
  - **O programa nunca apaga de vez** (regra 1 do roteiro mantida): mostra quanto a quarentena ocupa e tem o botão
    "Abrir a quarentena"; quem apaga a pasta, quando quiser, é o usuário, no Explorer.
- **Já existe (avaliado):** o "Mover" da M5 (`mover.py`): conferência por SHA-256 do original e da cópia, registro
  antes de cada envio (`operacoes`, `operacao_itens`), desfazer da última operação. Tudo reaproveitado; muda o
  destino (Lixeira → quarentena) e o desfazer (recriar da cópia → mover de volta).
- **Alternativas descartadas:** continuar na Lixeira (apaga de vez arquivo grande); quarentena dentro da biblioteca
  no C: (copiaria entre discos e ocuparia o C:); botão "Esvaziar quarentena" (quebraria a regra de nunca apagar de
  vez); desfazer só em ordem (a lista é mais clara).
- **Fora de escopo:** apagar a quarentena pelo programa; esvaziar sozinho depois de X dias; M6 e M7 em si.
- **Regras e bordas decididas:**
  - Zips nunca vão para a quarentena; só foto e vídeo de pasta solta já copiado e conferido na biblioteca.
  - Antes de mover, confere de novo o SHA-256 do original e da cópia (como hoje).
  - A pasta `Quarentena backup-fotos` é ignorada nas próximas verificações.
  - Sem permissão para criar a quarentena na raiz do disco: nada sai daquele disco, com o motivo. Pendrive e
    cartão passam a funcionar (não dependem da Lixeira).
  - Desfazer nunca substitui: outro arquivo no lugar = aquele item fica na quarentena e é listado; rodar de novo
    tenta só o que faltou.
  - Operação 11 em diante sai da lista, mas os arquivos continuam na quarentena (a pasta imita o caminho original:
    dá para pôr de volta à mão).
  - `lixeira.py` é retirado (nunca rodou com dados reais; só testes e um arquivo sintético em 10/12/2026).
- **Dados/privacidade:** tudo local. O registro de operações ganha o caminho de cada arquivo na quarentena
  (manifesto schema 6, migração automática). Nada sai do computador.
- **Riscos e plano B:**
  1. Caminho longo demais (mais de 260 caracteres) na quarentena: o arquivo fica no lugar e é listado, nunca pela
     metade.
  2. O usuário apaga a pasta da quarentena e depois desfaz: o desfazer avisa e recria o original a partir da cópia
     conferida da biblioteca (o jeito atual vira plano B).
  3. A quarentena cresce e é esquecida: a janela mostra o tamanho ocupado.
- **Critério de pronto:** num Takeout sintético do teste: copiar, responder "Sim", ver os originais na quarentena;
  desfazer uma operação do meio da lista e ver os arquivos de volta, com a mesma data e conteúdo; arquivo grande vai
  sem nenhum aviso do Windows; rodar de novo não muda nada; zips intocados; `.venv\Scripts\python check.py` verde.
- **Etapas e modelo de IA recomendado:** uma sessão, modelo **mais capaz** (tira arquivo do lugar e muda o formato
  do manifesto).
- **Fila:** fura a fila (motivo: risco de perda de dado); entra antes da M6, anotado em "Furos de fila".
- **Perguntas ainda abertas:** nenhuma.

## Andamento

- 2026-12-10: implementado numa sessão (`quarentena.py` novo, `mover.py`, `manifesto.py` schema 6, `inventario.py`,
  `cli.py`, `janela.py`; `lixeira.py` removido); `check.py` verde (177 testes). Critério de pronto coberto por
  `tests/test_mover.py` e `tests/test_janela.py` com Takeout sintético. **Diferença da decisão:** na janela, a lista
  das 10 operações tem um botão "Desfazer a escolhida" (escolhe a linha e clica) em vez de um botão por linha, para
  caber na janela. Falta testar a criação da quarentena na raiz de um disco de verdade (`docs/PENDENCIAS.md`, item 14).
