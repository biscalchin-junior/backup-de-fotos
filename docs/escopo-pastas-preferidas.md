# Escopo — manter sempre a cópia destas pastas (F-20)

Data: 11/12/2026 · Status: aprovado ("aprovo")

**Legenda dos códigos:** F-18 = pasta "Eventos" na biblioteca; F-20 = manter sempre a cópia destas pastas (itens da
fila).

- **Problema:** a revisão aceita só uma pasta preferida, e ela não muda os grupos já marcados. Pastas de assunto
  podem ficar vazias.
- **Decisão:** "Pasta preferida" vira uma lista em ordem de preferência, com o botão "Aplicar a todos", que refaz as
  marcações.
- **Já existe (avaliado):** pasta preferida única (muda a sugestão, não as escolhas feitas) e pasta intocável.
- **Alternativas descartadas:** manter todas as cópias das pastas da lista (para isso há a intocável); depender só do
  F-18 (guarda os nomes, não decide qual original fica).
- **Fora de escopo:** mover arquivos, mudar a busca, ordenar as pastas sozinho.
- **Regras e bordas decididas:**
  - Subpastas contam; dá para adicionar, remover, subir e descer pastas na lista.
  - Mesma foto em duas pastas da lista: fica só a da pasta mais acima.
  - A pasta intocável vale mais que a lista.
  - "Aplicar a todos" mostra quantos grupos mudam, quantas escolhas feitas à mão serão substituídas, quantas cópias
    saem de cada pasta e quais pastas ficam vazias; pede confirmação com "Não" como padrão.
  - Só mexe em grupos com cópia numa pasta da lista e que ainda não foram para a quarentena.
  - Só marca para sair o que tem cópia idêntica (SHA-256) ficando; "parecida" e "mesma hora" são escolhidas à mão.
  - Par (foto + vídeo): só sai se tudo dele existir na cópia que fica.
  - A pasta preferida já escolhida vira a primeira da lista.
- **Dados/privacidade:** a lista fica no registro da busca, só no computador.
- **Riscos e plano B:** (1) "Aplicar a todos" substitui escolhas feitas à mão, sem recuperação: a confirmação diz
  quantas; (2) ordem errada marca a cópia errada: nada se move até o envio; (3) pasta que fica vazia: a confirmação
  avisa.
- **Critério de pronto:** testes com arquivos sintéticos cobrindo ordem, grupos já marcados, intocável e pares;
  depois o usuário aplica na revisão e confere alguns grupos.
- **Etapas e modelo de IA recomendado:** uma; mais capaz para a regra de quem sai, intermediário para a tela.
- **Perguntas ainda abertas:** nenhuma.
