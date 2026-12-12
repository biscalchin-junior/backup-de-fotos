---
name: fechar-sessao
description: Encerrar uma sessão de trabalho deixando tudo pronto para outra sessão ou agente continuar. Valida, atualiza documentos e pendências, escreve a nota de andamento, apaga a reserva e dá o relatório final. Usar ao terminar um bloco, antes de /clear, ou quando o usuário disser que vai parar ou trocar de ferramenta.
---

# Fechar sessão

## Passos

1. **Valide e relate o resultado de cada verificação** (comandos em `AGENTS.md`, "Qualidade e testes"). O que
   não pôde rodar, diga e explique.
2. **Documentos afetados:** mudou regra, tela, rota, variável de ambiente ou processo? Atualize o documento
   correspondente e também o `AGENTS.md`/skill se for convenção. **Mudou comportamento?** Atualize a linha em
   `docs/ja-implementado.md` (situação ✅ / 🟡 / 🔌 / ⛔) e acrescente a entrada no topo de
   `docs/historico-de-mudancas.md` (pedido, antes, depois, onde, atenção). Sem isso, a sessão **não** está fechada.
3. **Pendências (`docs/PENDENCIAS.md`):**
   - Item concluído: sai de "Agora/Próximas" e ganha uma linha em "Feitas recentemente". **Feche em todos os
     lugares onde ele aparece.**
   - Ideia nova: vai para "Ideias guardadas", com data e a frase do usuário. Nada ali é implantado sem ele pedir.
4. **Nota de andamento** (só se o bloco **não** terminou), no topo de `docs/PENDENCIAS.md`, formato fixo:
   - **Onde parou:** último estado verificado (commit, tela, teste).
   - **O que falta:** passos concretos, na ordem.
   - **Não mexer:** o que está frágil, reservado ou aguardando decisão do usuário.
   - **Como verificar:** comando ou tela que prova que está pronto.
5. **Lições:** descobriu um erro (seu ou do código) que vale não repetir? Registre uma entrada em
   `docs/licoes-aprendidas.md` (o que aconteceu, causa, como evitar).
6. **Apague a sua linha** de `.local/sessoes-ativas.md`. Deixou algo reservado de propósito? Diga ao usuário.
7. **Estado do git:** rode `git status --short` e diga o que ficou sem commit e de quem é. **Não commite nem dê
   push** sem o usuário pedir.
8. **Relatório final** no formato do usuário (ATIVIDADE / STATUS / ARQUIVOS ALTERADOS / TESTES / PRÓXIMO PASSO),
   dizendo o que continua quebrado, com **até 3 evoluções** (o quê, por quê, custo; ordenadas por valor/esforço).
9. Lembre o usuário: **`/clear`** se o bloco fechou, ou `/compact` se for uma pausa no meio da mesma tarefa.

## Se precisar parar no meio, sem tempo para tudo

Mínimo obrigatório: nota de andamento + apagar/atualizar a reserva + dizer ao usuário o que ficou sem commit.
