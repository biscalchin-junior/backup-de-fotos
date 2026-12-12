---
name: retomar-sessao
description: Retomar o trabalho quando uma sessão ou outro agente parou e esta continua. Lê o bloco "Em andamento", confere o estado real do git, vê as reservas ativas e só então reserva a área e segue. Usar ao abrir sessão para continuar algo, ao ouvir "continua de onde parou", ou quando houver dúvida sobre o que outra sessão deixou.
---

# Retomar sessão

Objetivo: continuar **sem pisar** no trabalho de outra sessão e **sem confiar cegamente** numa nota velha.

## Passos

1. **Leia só o necessário** de `docs/PENDENCIAS.md`: o bloco "Em andamento / próximo passo" e a seção do
   assunto. Leia também, do assunto da sessão, a seção de `docs/ja-implementado.md`, as últimas entradas de
   `docs/historico-de-mudancas.md` e, se for área sensível, `docs/licoes-aprendidas.md`.
2. **Leia as reservas** em `.local/sessoes-ativas.md` (se o arquivo não existir, crie-o com o modelo abaixo).
   - A área que você vai tocar está reservada por outra sessão? **Pare** e avise o usuário.
   - Reserva com mais de 24 h: pergunte ao usuário antes de ignorar.
3. **Confira o estado real**, porque a nota pode estar velha:
   ```bash
   git status --short
   git log --oneline -8
   git diff --stat
   ```
   Arquivos modificados que a nota não explica são de **outra sessão**: não mexa, não reverta, não commite.
4. **Confirme a nota contra o código:** o "onde parou" ainda é verdade? O comando do "como verificar" passa?
   Se divergir, vale o estado real: corrija a nota.
5. **Reserve a área** (uma linha em `.local/sessoes-ativas.md`) se for mexer em vários arquivos.
6. **Resuma em até 5 linhas** para o usuário: onde parou, o que vai fazer agora, o que **não** vai tocar e o que
   depende de decisão dele. Só então comece.

## Modelo de `.local/sessoes-ativas.md`

```markdown
# Sessões ativas
| Desde (AAAA-MM-DD HH:MM) | Agente | Branch | Área / arquivos reservados | Objetivo |
|---|---|---|---|---|
```

(O arquivo é ignorado pelo git: `/.local/` no `.gitignore`.)

## Regras

- Passar de uma IA para outra é normal: a continuidade vem da **nota de andamento + `git log`/`git diff`**, não da
  memória da conversa.
- Nunca use `git stash`, `git checkout -- .`, `git reset --hard` ou `git clean` para "limpar" o que não é seu.
- Ficou em dúvida entre duas leituras do estado? Pergunte ao usuário e dê a sua recomendação.
