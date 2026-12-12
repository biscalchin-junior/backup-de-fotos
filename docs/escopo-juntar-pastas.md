# Escopo — Juntar e organizar pastas
Data: 11/12/2026 · Status: aprovado (o usuário escreveu "aprovo" no chat sobre o resumo ajustado)
Legenda dos códigos: F-10 (verificar duplicados); F-24 (nova tela); passo 1 (Conferir e extrair, F-05).

- **Problema:** o usuário quer juntar as imagens de várias pastas numa pasta só, organizada, sem depender do Google Takeout (hoje só as "pastas soltas" do passo 1 fazem isso, e o programa exige a pasta dos zips).
- **Decisão:** ferramenta nova e separada, botão "Juntar e organizar pastas" na tela inicial.
  1. Escolher as pastas de origem (quantas quiser).
  2. Escolher a pasta de destino.
  3. Escolher a forma: ano e mês (`2024\03 - março`), só ano, ano/mês/dia, ou tudo numa pasta só sem subpastas; opção de separar fotos e vídeos em qualquer uma.
  4. O programa mostra quantos arquivos e quanto espaço; só grava depois da confirmação.
  5. Copia e confere cada arquivo (SHA-256); foto idêntica entra uma vez só.
  6. No fim, pergunta se os originais vão para a quarentena (padrão "Não").
- **Já existe (avaliado):** passo 1 (`extracao.py`, pastas soltas), `organizacao.py` (pastas e cópia conferida), `mover.py` e `quarentena.py` (originais para a quarentena), `nucleos.py` (vários núcleos). Falta: tela e fluxo sem zip e a escolha da forma de organizar.
- **Alternativas descartadas:** tornar a pasta dos zips opcional no passo 1 (o usuário disse que não é o que quer).
- **Fora de escopo:** organizar por evento, álbum ou aparelho; achar fotos parecidas; mudar o passo 1.
- **Regras e bordas decididas:**
  - Não depende do Google Takeout.
  - Pasta do Windows, de programas e o disco inteiro não podem ser origem (relação com o F-22, proteção das pastas de sistema).
  - Fotos que o usuário já retirou antes do destino: o programa diz quantas são e pergunta se voltam (padrão "Não").
  - A forma é escolhida quando o destino é novo; destino que já existe mantém a forma dele, para não misturar.
  - Arquivo que não pôde ser lido (ex.: só na nuvem) entra numa lista no fim.
  - Disco que enche: pausa e avisa.
- **Dados/privacidade:** nenhum dado novo além do registro da operação no manifesto do destino.
- **Riscos e plano B:**
  1. Faltar espaço: estimativa antes e pausa ao encher.
  2. Entrar imagem de programa: bloqueio de pastas de sistema; quarentena dos originais desligada por padrão.
  3. Mudar o passo 1 sem querer: os testes atuais continuam valendo.
- **Critério de pronto:** testes com fotos inventadas passam (cópia conferida, idênticas uma vez, cada forma de organizar, retiradas) e o usuário junta duas pastas pequenas e confere o resultado.
- **Etapas e modelo de IA recomendado:** mais capaz (mexe em cópia e conferência das fotos); etapas a definir ao começar.
- **Fila:** fura a fila, antes do F-24 (nova tela); o F-10 fica pausado. Decisão do usuário em 11/12/2026.
- **Perguntas ainda abertas:** nenhuma.

## Como ficou (implementado em 11/12/2026)
- A conta (quantos arquivos, quanto espaço) sai de uma leitura real de tudo ("Ver o que vai acontecer"), sem gravar; só então vem "Juntar agora" e a confirmação.
- Nome do arquivo igual ao da biblioteca (`15-03-2024 10h20m30 - IMG_1234.jpg`); data de dentro, depois a do nome, depois `Sem data`.
- Registro: tabela `juntadas` no manifesto do destino (schema 12) e a forma em `meta`; a quarentena dos originais é uma operação `juntar` (Desfazer na própria janela).
- Limites conhecidos: só arquivo com extensão de foto ou vídeo é juntado; arquivo já presente no destino que não foi posto por esta ferramenta nem pelo passo 1 não conta como "já está" (entra com ` (2)` se o nome for igual); foto da biblioteca do passo 1 retirada e trazida de volta por esta ferramenta continua anotada como "tirada" lá.
