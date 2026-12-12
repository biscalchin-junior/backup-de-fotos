# Backup de Fotos: memória do projeto para agentes

Vale para qualquer agente (Claude Code, Codex, Antigravity...). O `CLAUDE.md` traz o fluxo combinado
com o usuário e vale igual para você: leia os dois. O que mudou e quando: `git log` e
`docs/historico-de-mudancas.md`.

> **Regra de manutenção:** este arquivo descreve o projeto **como ele é hoje**. Mudou arquitetura, processo
> ou convenção? Atualize aqui (ou na skill do tema) no mesmo commit. Nunca remova informação sem
> necessidade: complemente ou corrija. Se divergir do código, o código vence.
>
> Seções com `{{...}}` ainda não foram preenchidas: preencha **só com o que o código confirma**.
> **Nunca use fotos reais do usuário em testes nem as copie para dentro do repositório.**

## Identidade e ambientes

- **O que é:** programa local que lê o backup do Google Fotos (Google Takeout, `.zip`), verifica a integridade de cada arquivo e extrai tudo, sem duplicatas, para uma pasta única organizada em ordem cronológica. Uso pessoal do dono. V2 (futuro): separar fotos com pessoas de prints/aleatórias. Mais adiante: organizador de arquivos em geral (duplicados e versões diferentes do mesmo arquivo em todo o computador; ideia guardada em `docs/PENDENCIAS.md`).
- **Stack:** Python 3.14, linha de comando e janela Tkinter; saída visual por relatório HTML estático (sem servidor). Bibliotecas: `zipfile`, `sqlite3`, Pillow e pillow-heif (instaladas em 2026-12-10, em `pyproject.toml`); ffprobe/exiftool não instalados (o vídeo é conferido pela estrutura).
- **Onde roda:** local, no Windows do usuário. Sem deploy.
- **Branches:** `master` (trabalho, só local) e `publico` (cópia limpa enviada ao GitHub; ver "Publicação").
- **Decisões que não se revertem:** a origem (zips do Takeout) é só leitura e os zips nunca são apagados; outros arquivos só saem do lugar para a quarentena do programa no mesmo disco (`<raiz>\Quarentena backup-fotos`; o programa nunca apaga de vez, quem apaga a quarentena é o usuário) por ação explícita do usuário, depois da cópia conferida por hash (`docs/escopo-quarentena.md`); a API do Google Fotos não lê a biblioteca inteira desde 31/03/2025, então a completude é verificada pelo próprio Takeout. Detalhes e etapas: `docs/roteiro-mvp.md`..

## Estrutura (resumo)

```text
src/backup_fotos/   pacote Python: cli.py (linha de comando `backup-fotos`), janela.py (janela Tkinter,
                    `backup-fotos-janela`), inventario.py (Etapa 1: zips e pastas soltas),
                    casamento.py (Etapa 2: tipo de cada arquivo e foto ↔ JSON, roda no fim da
                    verificação), conferencia.py (`backup-fotos conferir`), validacao.py
                    (Etapa 3: conteúdo), duplicatas.py (Etapa 4: estado de cada arquivo),
                    extracao.py (passo 1 da janela, "Conferir e extrair", F-05; os comandos
                    `verificar`, `conferir` e `organizar` ainda são o caminho antigo: leitura única com CRC, SHA-256,
                    conteúdo, data e gravação conferida na área escondida `.backup-fotos\extraidos`;
                    no fim casa, data e troca de pasta só o novo para Ano/Mês),
                    partes.py (F-05, Etapa 5: biblioteca em partes, uma por disco; etiqueta, mapa,
                    discos), janela_discos.py (a janela "Onde salvar"),
                    nucleos.py (F-04: vários processos, níveis, prioridade baixa, teste de
                    velocidade; não sabe de fotos, serve a qualquer trabalho em lote),
                    controle.py (pausar/continuar/parar), datas.py (Etapa 5: data de
                    cada foto), organizacao.py (`backup-fotos organizar`: Etapa 6, pastas
                    e cópia conferida), mover.py (M5: originais de pastas soltas para a
                    quarentena e desfazer das 10 últimas, `backup-fotos mover`/`desfazer`),
                    quarentena.py (F-03: pasta da quarentena no mesmo disco),
                    rearrumacao.py (F-08: biblioteca antiga para Ano/Mês, com desfazer,
                    `backup-fotos rearrumar`), relatorio.py
                    (passo 4, Etapa 7: HTML + CSV),
                    duplicados.py (F-10: verificar duplicados em pastas escolhidas: idêntico,
                    parecida, rápida, mesma hora; cache e registro; abre os arquivos em vários núcleos, F-12),
                    juntar.py (F-25: juntar pastas de qualquer lugar numa só, por data, sem Takeout;
                    cópia conferida, idênticas uma vez, originais para a quarentena),
                    janela_juntar.py (F-25: a janela dessa ferramenta),
                    janela_duplicados.py (F-10: janela de pastas, filtros e tipos da busca; potência, F-12),
                    janela_revisao.py (F-10: janela de revisão lado a lado, com miniaturas),
                    revisao.py (F-10: grupos para revisar, pares, sugestão, escolhas, exportar),
                    tirar.py (F-10: repetidos escolhidos para a quarentena, com desfazer;
                    anotação "tirada pelo usuário" na biblioteca),
                    imagens.py (F-17: abre foto de 200 MP sem o limite do Pillow),
                    manifesto.py (SQLite em <biblioteca>\.backup-fotos\manifesto.sqlite)
tests/              testes pytest (conftest.py cria Takeouts sintéticos)
check.py            validação completa (ruff + format + pytest)
docs/               pendências, histórico, roteiro do MVP
```

Ambiente: `python -m venv .venv` e `.venv\Scripts\python -m pip install -e ".[dev]"`.

Onde fica cada coisa, com atalhos de busca: skill `mapa-do-codigo` (crie quando o projeto crescer).

## Protocolo de trabalho

1. **Analise antes de alterar.** A conclusão vem da leitura do código, não da memória, da documentação ou do
   nome do arquivo. Documentação diverge do código? O código vence: corrija o documento no mesmo commit.
   **Nunca invente nem documente comportamento que não existe.** Não confirmou? Diga que não confirmou.
2. **Entenda o pedido por inteiro**, inclusive o que está implícito. Antes de qualquer trabalho que não seja
   resposta rápida, leia o que já existe: a seção do assunto em `docs/ja-implementado.md` e as entradas
   recentes de `docs/historico-de-mudancas.md`. Ache **todos** os arquivos envolvidos (consumidores indiretos
   incluídos) e procure implementação parecida **antes** de criar.
3. **Reaproveite.** Antes de escrever código novo, varra o módulo e os vizinhos atrás de tipos, helpers,
   componentes e padrões. Duplicação grande (mais de ~20 linhas ou mais de 2 ocorrências): proponha extrair.
   Siga o estilo do arquivo que está editando; não reformate arquivo inteiro (polui o diff).
4. **Valide antes de dizer que terminou** (ver "Qualidade e testes"). Falhou? Ache a causa, corrija e rode
   tudo de novo. Não pôde rodar algo? Diga o quê e por quê.
5. **Código morto:** antes de apagar, prove que ninguém usa (grep em todas as extensões relevantes + build).
   Arquivo que **parece** morto pode não estar. Registre o que saiu e por quê em `docs/licoes-aprendidas.md`.
   Nada de apagar histórico ou conteúdo sem confirmação.
6. **Compatibilidade:** mudou schema, contrato de rota/API, variável de ambiente, formato de dado ou
   integração? Procure e ajuste todos os consumidores antes de fechar. Quebrar uma regra invariante é
   regressão, não refatoração.
7. **Segurança é parte da mudança**, não etapa final. Pergunte no mínimo: a entrada do usuário chega a uma
   query, URL, comando ou sistema de arquivos, e está validada por **allowlist**? A rota nova tem a
   autorização certa? Algum segredo passou a ser logado, devolvido numa resposta ou gravado em texto puro? A
   mudança aumenta o que fica exposto à internet (porta, rota pública, CORS)?
8. **Integração tocada = integração validada.** Serviço externo pode quebrar sem aviso (token expira, API
   muda). Mexeu em algo que passa por uma integração? Valide de verdade, não presuma.
9. **Atualize os documentos afetados.** **Mudou comportamento** (tela, regra, rota, integração, processo)?
   Atualize a linha em `docs/ja-implementado.md` **e** acrescente uma entrada no topo de
   `docs/historico-de-mudancas.md` (pedido, antes, depois, onde), no mesmo commit. Descobriu convenção ou
   processo não documentado? Documente antes de encerrar.
10. **Feche propondo até 3 evoluções** (o quê, por quê, custo e o que pode quebrar), ordenadas por
    valor/esforço, dizendo qual faria primeiro. Nada genérico ("adicionar testes") sem apontar arquivo e
    motivo. Já catalogada em `docs/PENDENCIAS.md`? Diga isso em vez de repetir. **Sugerir não é executar:**
    proponha e pare.

## Reservas entre sessões

Outra sessão ou agente pode estar mexendo no mesmo repositório. O registro fica fora do git:
`.local/sessoes-ativas.md` (modelo na skill `retomar-sessao`).

- Ao começar um trabalho que mexe em vários arquivos, leia a lista. Área já reservada por outra sessão:
  **não mexa** e avise o usuário.
- Vai mexer? Acrescente uma linha (data/hora, agente, branch, arquivos/pasta, objetivo). Ao terminar ou
  parar, **apague a sua linha**.
- Reserva com mais de 24 h provavelmente ficou esquecida: pergunte ao usuário antes de ignorá-la.
- Nada de `git stash` sem etiqueta própria. **Nunca sobrescreva nem reverta arquivo modificado que não é
  seu** (o `git status` pode ter trabalho de outra sessão). Commite só os arquivos do seu trabalho.

## Nota de andamento

Ao fechar um bloco que **não terminou**, deixe a nota no bloco "Em andamento" do topo de
`docs/PENDENCIAS.md` (ou na mensagem do commit), neste formato fixo:

- **Onde parou:** o último estado verificado (commit, tela, teste).
- **O que falta:** passos concretos, na ordem.
- **Não mexer:** o que está frágil, reservado ou aguardando decisão do usuário.
- **Como verificar:** comando ou tela que prova que está pronto.

Quem retoma usa a skill `retomar-sessao` e confirma o estado real com `git status`/`git log` antes de
confiar na nota. Quem encerra usa a skill `fechar-sessao`.

## Qualidade e testes

Código gerado por IA só é aceito depois de verificação automatizada ("loop fechado").

| Quando | Rode |
|---|---|
| Sempre, antes de dizer que terminou | `.venv\Scripts\python check.py` (ruff, ruff format --check, pytest) |
| Mexeu em domínio crítico | o mesmo `check.py`, com teste novo usando zips/fotos sintéticos criados no próprio teste |
| Mexeu no relatório HTML | `check.py`; a conferência visual é do usuário (ver `CLAUDE.md`) |
| Antes de pedir push | `check.py` (não há build nem deploy) |

- **Regra de teste:** toda mudança de comportamento em **domínio crítico** vem com teste novo ou atualizado
  **no mesmo commit**. Domínio crítico aqui: integridade das fotos: leitura dos zips (CRC), casamento foto↔JSON, deduplicação, data de captura e cópia com conferência de hash.
  Ajuste de UI/CSS não exige. Não deu para testar nesse formato? Escreva o motivo em `docs/PENDENCIAS.md`,
  não pule em silêncio.
- Lint com erros antigos: **não introduza erro novo** nos arquivos que tocar.
- Typecheck limpo não prova que funciona; é só um filtro a mais.

## Segurança (o essencial)

- Valor que importa (preço, desconto, saldo, permissão) é **sempre recalculado no servidor**; o cliente só
  envia escolhas.
- Rota pública nova: justifique por escrito. Webhook: valida a assinatura, é idempotente e responde rápido.
- Segredo **nunca** em variável pública do front, em log, em resposta de API ou em texto puro no banco.
  Nunca leia nem imprima `.env*`, chaves ou tokens (`.claude/settings.json` bloqueia; não tente contornar).
- Operação destrutiva (`DROP`, `TRUNCATE`, apagar volume, reset de dados) **nunca** por iniciativa própria.

## Publicação (push e deploy)

- **Nunca faça `git push` sem o usuário pedir explicitamente.** Commitar localmente é o padrão, e só quando
  ele pedir. Publicar é decisão dele.
- **Repositório público:** só o ramo `publico` sobe (vira o `main` do GitHub), sempre por
  `.venv\Scripts\python tools\publicar.py --enviar`, que copia o último commit, tira os dados pessoais e
  recusa o que sobrar (regras em `.local/publicar.json`, fora do git). O `master` e o histórico completo ficam
  só neste computador: **nunca** `git push origin master`, nunca `--no-verify`. A trava é `.git/hooks/pre-push`
  (não vai junto num clone: recrie antes de publicar de outra pasta). Commitar **não** publica.
- Antes de commitar, nada de nome de pessoa, pasta real, caminho do usuário, link privado ou segredo em
  código, teste ou documento. Dado pessoal novo que precise ficar no `master` entra em `.local/publicar.json`.
- Deploy: ainda não existe.
- Depois do push, confirme de verdade que o deploy pegou: CI verde não garante que o servidor atualizou.

## Economia de tokens e escolha de modelo

A cota de uso é compartilhada entre as ferramentas.

- **Modelo proporcional à dificuldade.** O mais capaz para arquitetura, segurança, refatoração arriscada, bug
  que já resistiu a uma tentativa e qualquer erro caro de corrigir (schema, dinheiro, autenticação). O
  intermediário para tela ou endpoint que segue padrão existente e para testes. O leve para buscas e checagens
  mecânicas. Antes de um trabalho que não seja resposta rápida, diga qual nível faz sentido.
- **Sessão curta.** Bloco fechado: encerre a sessão. A continuidade vem da nota de andamento e do `git log`,
  não da janela aberta.
- **Leia só o necessário.** Documento grande: leia o bloco "Em andamento" e a seção do assunto, não o arquivo
  inteiro.

## Encerramento de tarefas

Resposta curta com: o que mudou e por quê; arquivos alterados; validações rodadas **com o resultado de cada
uma**; o que não pôde rodar; telas que precisam de conferência visual; o que continua pendente; até 3
evoluções. Diga o que continua quebrado: relatório que esconde pendência é pior que nenhum.

## Documentos de referência

**Regra de ordem:** toda lista com data mostra primeiro **a data mais próxima de hoje**. No que já aconteceu
(histórico, "Feitas recentemente", logs), a mais recente vai no topo. No que está planejado (prazos,
vencimentos), a mais próxima vem primeiro. Entrada nova de histórico vai para o topo, nunca para o fim.

- `docs/PENDENCIAS.md`: fonte única do que falta (com o bloco "Em andamento"). Feche um item em **todos** os
  lugares onde ele aparece.
- `docs/ja-implementado.md`: o que **já existe e funciona**, por área, com a confiança de cada item.
- `docs/historico-de-mudancas.md`: cada alteração pedida, **antes → depois**.
- `docs/licoes-aprendidas.md`: erros já cometidos, a lição de cada um e o que foi removido e por quê. Leia antes
  de mexer em área sensível.
- Skills do projeto em `.claude/skills/`: `retomar-sessao`, `fechar-sessao`. Agentes sem suporte a skills: leiam
  o `SKILL.md` do tema.
