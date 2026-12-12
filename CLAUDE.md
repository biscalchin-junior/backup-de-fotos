@AGENTS.md

# Fluxo combinado com o usuário (Claude Code)

As regras globais do usuário (`~/.claude/CLAUDE.md`: trabalhar em silêncio e fechar com ATIVIDADE / STATUS /
ARQUIVOS ALTERADOS / TESTES / PRÓXIMO PASSO) valem aqui. O que está abaixo é específico do Backup de Fotos.

## Processos manuais: um passo por vez

Quando a conclusão depender de algo que **o usuário precisa fazer com as próprias mãos** (painel de nuvem,
Portainer, DNS, GitHub Secrets, painel de terceiro, celular), **nunca despeje a lista inteira**:

1. Diga **quantos passos** são no total e avise quais demoram (rebuild) ou podem derrubar o sistema.
2. Passe **um passo por vez**, numerado, com o nível de detalhe de quem nunca abriu aquela tela: endereço, onde
   clicar, nome exato do botão/campo, o que preencher e **o que ele deve ver quando der certo**.
3. **Pare e espere** o "ok"/"feito" (ou o relato do que apareceu). Se vier algo diferente do esperado,
   resolva antes de avançar.
4. Quando der para verificar do seu lado (curl, ler um endpoint, ler log), verifique e **confirme em voz alta**
   que o passo pegou, em vez de assumir.

## Verificação visual: por padrão, é do usuário

Navegar no app e tirar screenshot é caro (imagem gasta muito mais token que texto). Depois de mudar tela, rode
só o typecheck e os testes e **devolva ao usuário** para conferir no navegador local (não há tela: a saída visual é o relatório HTML gerado pelo programa, que o usuário abre no navegador). Só use
verificação visual automatizada (skill `run`) se ele pedir ou não puder checar naquele momento.

## Sessão e contexto

- `/clear` quando um bloco de trabalho **fecha**; `/compact` numa pausa **no meio** da mesma tarefa.
- Antes de fechar um bloco inacabado, use a skill `fechar-sessao` (deixa a nota de andamento e apaga a reserva).
- Ao abrir uma sessão para continuar algo, use a skill `retomar-sessao`.
- Antes de um trabalho grande, diga qual nível de modelo faz sentido (ver `AGENTS.md`) e troque com `/model`
  se for diferente do ativo.

## Trabalho grande em várias sessões

Refatoração, módulo novo ou migração que não cabe numa sessão:

1. **Antes de começar, escreva o roteiro** em `docs/roteiro-<assunto>.md`: por quê, regras, uma tabela com
   **todas as etapas e o modelo recomendado para cada uma**, o critério de pronto e uma seção **Andamento** no fim.
2. **Uma etapa por sessão.** Cada etapa termina com a verificação verde, **um commit**, a linha de Andamento
   escrita e, na resposta, o aviso: *próxima etapa, modelo recomendado e o que colar*.
3. Entre etapas, o usuário faz `/clear`, `/model ...` e cola: *"Continue o roteiro docs/roteiro-<assunto>.md:
   faça a Etapa N."*
4. Defeito achado no caminho não é consertado dentro da etapa: vai para `docs/PENDENCIAS.md`.

## Modo do dia a dia

- Edição pontual e investigação: faça direto. Mudança que mexe em vários arquivos: reserve a área em
  `.local/sessoes-ativas.md` primeiro.
- Dúvida que muda o que você fará e não dá para resolver lendo o código: pergunte (uma pergunta, com a sua
  recomendação). Decisão que já tem padrão no repositório: siga o padrão e conte no resumo.
- Nunca rode `git push`, `git reset --hard`, `git checkout -- .`, `git clean` ou `docker compose down -v` sem o
  usuário pedir. Antes de commitar, olhe o `git status`. Tem arquivo de outra sessão? Commite só os seus.
- Arquivo temporário, pasta de extração e recurso Docker criados na tarefa: apague ao final, conferindo o
  caminho exato antes (nunca por glob amplo, nunca `docker system prune`).

## Fila de trabalho e escopo

- A fila do projeto é `docs/fila.md` (regras completas no topo dele). Coisa nova (ideia, bug, "e se") entra no
  **FIM** como `aberto`; em dúvida, pergunte "fura a fila ou vai para o fim?" (padrão: fim). Só fura: perda de
  dinheiro/dado, vazamento entre pessoas, produção fora do ar, prazo de terceiro.
- Item `aberto` começa por `/escopo` (regra global "ESCOPO ANTES DE CODAR") e vira `escopado`. **Só implemento
  item `escopado`.** Bug óbvio, texto e estilo dispensam escopo (anote "dispensa" na Observação).
- Uma sessão por item, `/clear` entre elas. Ao fechar: `feito` e o ID no commit.
