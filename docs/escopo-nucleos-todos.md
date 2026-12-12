# Escopo — Vários núcleos em todas as tarefas demoradas (F-14)

Data: 11/12/2026 · Status: aprovado (usuário escreveu "aprovo" no chat em 11/12/2026, depois do resumo em português)

## Legenda dos códigos

- F-12: vários núcleos na busca de repetidos
- F-14: vários núcleos em todas as tarefas demoradas (este escopo)

- **Problema:** só a busca de repetidos usa a potência escolhida; as outras fases demoradas rodam num núcleo.
- **Decisão:** usar a mesma potência e a mesma linha de processos e memória em toda tarefa em que haja ganho.
- **Já existe (avaliado):** `nucleos.py`, o seletor e a linha de uso do F-12, e o passo novo de conferir e extrair
  (`extracao.extrair(potencia=...)`), que já usa vários núcleos e ainda não está na janela.
- **Alternativas descartadas:** adaptar os passos 1 e 2 antigos (serão substituídos); forçar sempre o máximo.
- **Fora de escopo:** mover arquivos em paralelo; mudar o que conta como repetido ou corrompido.
- **Regras e bordas decididas:**
  - resultado igual ao de um núcleo;
  - pausar, parar e trocar o nível continuam, e o que foi lido fica guardado;
  - antes da quarentena, a conferência de cada arquivo continua obrigatória; mover continua um por vez;
  - onde não há ganho, a linha diz "esta etapa não ganha com mais núcleos";
  - quando o disco limita, a linha diz "este disco não rende com mais de N".
- **Dados/privacidade:** nada sai do computador.
- **Riscos e plano B:**
  1. O disco não rende → a medição usa menos processos e a tela explica.
  2. Resultado diferente do de um núcleo → teste comparando os dois em cada etapa.
  3. Falha na quarentena → só a leitura é dividida; mover um por vez, com Desfazer.
- **Critério de pronto:** testes verdes em cada etapa e, nas pastas reais, a tarefa mais rápida (ou a tela diz por que
  não), com o computador usável.
- **Etapas e modelo de IA recomendado:**

| Etapa | Entrega | Modelo |
|---|---|---|
| 1 | Preparação da revisão | mais capaz |
| 2 | Conferência antes da quarentena, e o Desfazer | mais capaz |
| 3 | Passo 3: copiar para a biblioteca (**pulada** em 11/12/2026 por decisão do usuário: o passo novo o substitui) | mais capaz |
| 4 | Passo novo ligado na janela (feita em 11/12/2026; deu para fazer antes da Etapa 5 do `docs/roteiro-passos.md`) | mais capaz |

- **Perguntas ainda abertas:** nenhuma.
