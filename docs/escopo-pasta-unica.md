# Escopo — Pasta única no passo 1 (Conferir e extrair)

Legenda dos códigos:
- F-05: reorganizar os passos (passo 1, conferir e extrair, `docs/escopo-passos.md`)
- F-08: organização por data em pastas Ano/Mês e rearrumação da biblioteca já copiada
- F-25: juntar e organizar pastas, sem Takeout (`docs/escopo-juntar-pastas.md`)
- F-28: este item (pasta única no passo 1)

Data: 11/12/2026 · Status: aprovado (usuário escreveu "aprovo" no chat em 11/12/2026)

- **Problema:** o passo 1 só sabe pôr as fotos em `2023\07 - julho\`. O usuário pediu, com as palavras dele: "que
  ele ofereça opção de que confira cada arquivo e coloque uma pasta só com todas as imagens dentro dela sem
  subpastas sempre".
- **Decisão:**
  - Caixinha **"Tudo numa pasta só"** na janela do passo 1, escolhida **ao criar a biblioteca**.
  - A escolha **fica gravada no manifesto** (chave em `meta`, sem migração) e vale para a biblioteca inteira.
  - Nas execuções seguintes (acrescentar), a caixinha aparece marcada ou desmarcada e **travada**, com a explicação.
  - A pasta é `<biblioteca>\Todas as fotos\`, com fotos e vídeos juntos.
  - O nome continua `15-07-2023 14h22m33 - IMG_1234.jpg` (a ordem por nome é cronológica). Nome igual ganha ` (2)`.
  - A conferência (CRC, SHA-256, conteúdo, gravação conferida) não muda; só a pasta final.
  - Com várias partes (outro disco), cada parte tem a sua `Todas as fotos`; o nome continua único na biblioteca
    inteira.
- **Já existe (avaliado):** "Juntar e organizar pastas" (F-25) já tem a forma "tudo numa pasta só", mas não confere
  o Takeout nem acrescenta. Este item reaproveita a regra de nomes e a gravação da forma no manifesto
  (`juntar.PLANA`, `META_FORMA`).
- **Alternativas descartadas:** pasta única como único formato do passo 1; misturar os dois formatos na mesma
  biblioteca; só usar o "Juntar" (não confere o Takeout).
- **Fora de escopo:** converter a biblioteca atual (20.102 arquivos em formato antigo) para pasta única (item novo na
  fila, se o usuário quiser); "Rearrumar em Ano/Mês" numa biblioteca de pasta única (o botão avisa que não se
  aplica); separar fotos e vídeos em duas pastas.
- **Regras e bordas decididas:** biblioteca que já tem arquivos colocados não troca de formato; aviso na janela
  quando a pasta passar de ~20 mil arquivos (o Explorer fica lento); caminho longo no Windows segue a regra atual
  (`sobra_do_nome`); Desfazer, quarentena e "tirar repetidos" seguem funcionando por caminho (testes confirmam).
- **Dados/privacidade:** nasce só uma chave no manifesto (a forma da biblioteca) e a pasta `Todas as fotos`. Nada sai
  do computador. Sem mudança de schema.
- **Riscos e plano B:**
  1. Pasta com dezenas de milhares de arquivos fica pesada: aviso na janela e, depois, item para converter para
     Ano/Mês.
  2. Escolher pasta única numa biblioteca que já tem Ano/Mês: a caixinha fica travada e o texto diz como criar uma
     biblioteca nova.
  3. Rearrumar, Desfazer ou relatório assumem Ano/Mês: testes com a biblioteca de pasta única e o botão de rearrumar
     barrado.
- **Critério de pronto:** `check.py` verde, com testes novos: criar em pasta única, nome igual vira ` (2)`, acrescentar
  mantém o formato, caixinha travada, 2 partes com `Todas as fotos` em cada, rearrumar barrado, Desfazer da
  quarentena funciona. O usuário abre o relatório e a pasta de uma biblioteca nova de teste e confere a olho.
- **Etapas e modelo de IA recomendado:** uma etapa só, modelo **intermediário (Sonnet)**; segue padrões do
  `juntar.py` e de `organizacao.planejar`, sem schema novo. As janelas pedem conferência visual do usuário.
- **Perguntas ainda abertas:** nenhuma.
