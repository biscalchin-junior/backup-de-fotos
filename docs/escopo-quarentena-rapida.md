# Escopo — quarentena mais rápida (F-21)

Data: 11/12/2026 · Status: aprovado ("aprovo mas entra na fila"): fica na fila, sem implementar agora.

**Legenda dos códigos:** F-21 = quarentena mais rápida (item da fila).

- **Problema:** antes de mover, o programa relê por inteiro a cópia que sai e a que fica. Com 157 GiB a sair, são
  perto de 300 GiB de leitura.
- **Decisão:** em cada envio, o programa pergunta entre "Completa" (já marcada, como hoje) e "Rápida". A rápida
  aproveita a leitura já feita se o arquivo não mudou.
- **Já existe (avaliado):** o programa guarda o SHA-256, o tamanho e a data de cada arquivo lido, e já confere
  tamanho e data antes de mover.
- **Alternativas descartadas:** reler só a cópia que sai (ganha cerca de metade); usar sempre a rápida, sem perguntar.
- **Fora de escopo:** mudar a busca, o "Desfazer" ou o lugar da quarentena.
- **Regras e bordas decididas:**
  - A rápida só dispensa a releitura quando as duas cópias já foram lidas por inteiro, o conteúdo é igual e tamanho
    e data não mudaram. Falta ou diferença: relê aquele arquivo ou ele fica no lugar.
  - Vale para os repetidos (`tirar.py`) e para os originais depois do "Conferir e extrair" (`mover.py`).
  - Busca "parecida" ou "mesma hora" sem conteúdo idêntico continua como hoje.
  - O registro da operação guarda se foi rápida ou completa.
  - A biblioteca atual não tem a data de modificação das cópias anotada: nesses originais, a cópia da biblioteca
    ainda é relida na rápida (ganho menor).
- **Dados/privacidade:** nada sai do computador.
- **Riscos e plano B:** (1) arquivo estragado no disco sem mudar tamanho nem data passa na rápida: a tela avisa e a
  completa é o padrão; (2) cópia que fica estragada e quarentena apagada perde a foto: recomendar guardar a
  quarentena até conferir a biblioteca; (3) busca antiga desatualizada: a conferência de tamanho e data barra os
  alterados.
- **Critério de pronto:** testes com arquivos sintéticos mostrando que a rápida não relê o que não mudou, relê ou
  segura o que mudou, e que a completa funciona como hoje; depois, o usuário mede o tempo num envio real.
- **Etapas e modelo de IA recomendado:** uma, modelo mais capaz.
- **Perguntas ainda abertas:** nenhuma.
