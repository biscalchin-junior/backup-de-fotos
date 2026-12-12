# Escopo — nova tela (interface) do Backup de Fotos
Data: 11/12/2026 · Status: aprovado (o usuário escreveu "aprovo" no chat sobre o resumo inteiro)
Legenda dos códigos: F-10 (verificar duplicados).

Protótipo (privado, dados inventados): (link privado)

- **Problema:** todos os botões têm o mesmo peso, a tela abre num formulário e nada indica por onde começar.
- **Decisão:** a janela segue o protótipo, com um tema moderno aplicado sobre o Tkinter.
- **Ao abrir, nesta ordem:**
  1. O próximo passo, com o único botão forte da tela: "Conferir e extrair" se ainda há o que guardar; "Ver o relatório" se está tudo guardado.
  2. As pastas, em três linhas compactas.
  3. "Ver o relatório" e "Achar repetidos", em dois cartões.
  4. No rodapé: biblioteca, quarentena e desfazer.
- **Já existe (avaliado):** `janela.py`, `janela_duplicados.py` e `janela_revisao.py` já têm todas as funções; muda a apresentação.
- **Alternativas descartadas:** tela em HTML (reescrever as três janelas); só reorganizar sem tema (continua com cara antiga); só destacar um botão (resolve pouco).
- **Fora de escopo:** tema escuro, animações, funções novas e qualquer mudança no que o programa faz com os arquivos.
- **Regras e bordas decididas:**
  - Pausar, Parar, tempo restante e uso do computador só aparecem durante um trabalho.
  - "Achar repetidos" fica sem número: é ferramenta, não passo obrigatório (no protótipo ainda aparece como 3).
  - A lista de operações abre em "Desfazer"; "Rearrumar em Ano/Mês", medir a velocidade e potência ficam em "Ajustes". A potência também aparece durante o trabalho.
  - O texto do resumo fica em "Ver detalhes" e abre sozinho quando houver erro ou problema.
  - Os três botões "Em breve" saem.
  - As confirmações antes de mover arquivos continuam iguais, com "Não" como padrão.
- **Dados/privacidade:** nenhum dado novo.
- **Riscos e plano B:**
  1. O tema pode não funcionar com o Python 3.14: testar antes; se falhar, fazer o estilo sem biblioteca nova.
  2. O resultado pode ficar mais simples que o desenho: o usuário confere na tela ao fim de cada etapa.
  3. Uma função pode sumir na reorganização: os testes da janela continuam cobrindo todas.
- **Critério de pronto:** testes passam, todas as funções atuais continuam acessíveis e o usuário aprova as janelas na tela.
- **Etapas e modelo de IA recomendado:**
  1. Janela principal e tela de andamento (testar e escolher o tema; instalar exige autorização) — intermediário.
  2. Janelas de busca e de revisão dos repetidos, no mesmo padrão (a de busca ainda não foi desenhada) — intermediário.
- **Ordem:** fim da fila; só começa depois que o usuário conferir as janelas atuais de repetidos (F-10).
- **Perguntas ainda abertas:** nenhuma.
