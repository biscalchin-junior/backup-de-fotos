# Escopo — Pesquisar arquivos por categoria e por pasta
Data: 11/12/2026 · Status: aprovado (o usuário escreveu "aprovo" no chat sobre o resumo completo)
Legenda dos códigos: F-10 (verificar duplicados); F-22 (proteção das pastas de sistema e de programas); F-26 (esta ferramenta, na fila).

- **Problema:** o usuário quer saber o que existe em várias pastas, por categoria e por tipo de arquivo, e quais pastas são grandes ou pequenas (MB/GB), sem abrir pasta por pasta. Hoje isso exige o Explorador, o Everything ou o WizTree, fora do programa.
- **Decisão:**
  1. Botão novo "Pesquisar arquivos" na tela inicial, que abre uma janela separada.
  2. Escolher várias pastas com o seletor do F-10 e apertar "Pesquisar".
  3. O escaneamento lê só nome, tamanho e data, com barra de progresso e botão de parar. O resultado aparece em duas abas.
  4. Aba **Por categoria**: árvore Categoria → Tipo (a extensão), com contagem e tamanho. Categorias fixas: Imagens, Vídeos, Áudio, Documentos, Planilhas e apresentações, Compactados, Programas e Outros. Clicar num tipo mostra a lista de arquivos (nome, pasta, tamanho, data), com busca por nome e ordenação.
  5. Aba **Por pasta**: árvore de pastas com o tamanho total (a pasta e tudo dentro dela) em MB ou GB, barra proporcional, maiores no topo, ordenável por nome. Filtro de categoria (padrão "Todas") faz o tamanho contar só aquela categoria.
  6. "Abrir a pasta do arquivo" e "exportar CSV".
- **Já existe (avaliado):** Everything, WizTree e TreeSize cobrem partes disso. No projeto, o seletor de pastas do F-10 (`janela_duplicados.py`) é reaproveitado. A lacuna é a visão por categoria e tipo junto com o tamanho por pasta, dentro do programa.
- **Alternativas descartadas:** índice do disco inteiro estilo Everything (exige administrador e é bem mais complexo); categorias editáveis pelo usuário (desnecessário nesta versão).
- **Fora de escopo:** mover, apagar ou renomear arquivos; ler o conteúdo dos arquivos; guardar o resultado entre aberturas; atualizar tamanhos em tempo real depois de escanear.
- **Regras e bordas decididas:**
  - Vale o que o usuário marcou; marcar um disco inteiro é permitido, porque a ferramenta só lê.
  - Pasta ou arquivo sem permissão é pulado e contado no fim.
  - Parar no meio mostra o que já foi achado.
  - Com muitos arquivos, a lista é montada só ao clicar, para a janela não travar.
  - O tipo vem da extensão; o que não for reconhecido vai para "Outros", com a extensão visível.
- **Dados/privacidade:** nenhum dado novo é gravado; só a exportação em CSV, a pedido, cria arquivo. Os arquivos escaneados não são alterados.
- **Riscos e plano B:**
  1. Lentidão com centenas de milhares de arquivos: escaneamento em segundo plano, com progresso e botão de parar.
  2. Categorias que não batem com o esperado: ajustar a tabela de extensões (barato).
  3. Pouco uso, por causa do Everything e do WizTree: o diferencial é juntar as duas visões, e serve de base ao organizador geral futuro (`docs/PENDENCIAS.md`).
- **Critério de pronto:** testes com pastas inventadas passam (categorização, tipo desconhecido, arquivo ilegível, parar no meio, soma por pasta, filtro por categoria). O usuário escaneia duas pastas suas e confere as contagens e o tamanho de uma pasta com as Propriedades do Explorador (pequena diferença por arquivos ocultos ou sem permissão é esperada, e o programa avisa quando pula algum).
- **Etapas e modelo de IA recomendado:**
  1. Varredura, categorias e soma por pasta, com testes: intermediário.
  2. Janela e aba "Por categoria": intermediário.
  3. Aba "Por pasta" e CSV: intermediário.
- **Fila:** F-26, no fim da fila, depois do F-24 (nova tela). Não fura.
- **Perguntas ainda abertas:** nenhuma.
