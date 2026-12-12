# Escopo — pasta "Eventos" na biblioteca (F-18)

Data: 11/12/2026 · Status: aprovado ("aprovo e fila"): fica na fila, sem implementar agora.

**Legenda dos códigos:** F-18 = pasta "Eventos" na biblioteca (item da fila).

- **Problema:** a biblioteca é organizada só por ano e mês; os nomes das pastas de evento ("Queen", "porto Fran")
  somem quando os originais saem.
- **Decisão:** botão "Eventos" na aba Ferramentas cria `Eventos\<nome>` ao lado dos anos, com links rígidos: a foto
  continua em Ano/Mês e aparece também no evento, sem ocupar espaço a mais. Lista para marcar e renomear, prévia,
  confirmação e "Desfazer".
- **Já existe (avaliado):** o manifesto guarda de onde veio cada arquivo lido (`arquivos`, `album`) e o caminho
  original do que foi movido (`operacao_itens`). A releitura de uma pasta solta apaga e regrava as linhas dela, por
  isso falta um registro permanente.
- **Alternativas descartadas:** subpasta do evento dentro do mês (evento de dois meses fica dividido); evento no
  nome do arquivo (não há pasta para abrir).
- **Fora de escopo:** adivinhar eventos por data ou local; juntar nomes parecidos sozinho; criar pastas
  automaticamente durante a extração.
- **Regras e bordas decididas:**
  - Nome do evento = pasta onde o arquivo estava diretamente; a pasta principal escolhida (ex.: `D:\Imagens`)
    não conta.
  - A lista traz pastas e álbuns do Google; pastas de ano, "copiada…", "Sem título", "Lixeira" e `.dtrash` vêm
    desmarcadas.
  - Dois itens com o mesmo nome se juntam; um arquivo pode estar em vários eventos.
  - A cópia repetida conta: se existiu em "Queen", a foto aparece em "Queen".
  - Os nomes vêm também do registro da quarentena: o que já saiu continua contando.
  - A busca de repetidos ignora a pasta `Eventos`.
  - Foto tirada da biblioteca sai também dos eventos.
  - Disco que não aceita link rígido: o programa avisa e não copia nada.
- **Dados/privacidade:** nomes de pasta e álbum no manifesto, só no computador do usuário.
- **Riscos e plano B:** (1) editar a foto no evento muda a de Ano/Mês (mesmo arquivo): a tela avisa antes; (2) o
  Explorador pode somar o tamanho duas vezes (o disco não gasta o dobro); (3) copiar a biblioteca para outro disco
  duplica o espaço das fotos de eventos: desfazer os eventos antes e recriar depois.
- **Critério de pronto:** testes com arquivos sintéticos mostrando que o nome sobrevive à quarentena e a uma
  releitura, que "Desfazer" só tira os links e que a busca ignora `Eventos`; depois o usuário confere "Queen".
- **Etapas e modelo de IA recomendado:** (1) registro permanente dos nomes: mais capaz; (2) criar e desfazer as
  pastas: mais capaz; (3) tela da lista: intermediário.
- **Perguntas ainda abertas:** nenhuma.

**Até o F-18 ficar pronto:** não apagar a pasta de quarentena e não mandar mais nada para lá.
