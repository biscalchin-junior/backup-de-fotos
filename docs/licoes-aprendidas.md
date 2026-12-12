# Lições aprendidas: Backup de Fotos

Erros já cometidos (pelo código ou por um agente) e o que foi removido de propósito. Leia antes de mexer em
área sensível. Entrada nova no topo.

## Erros e lições

```markdown
### AAAA-MM-DD: título
- **O que aconteceu:**
- **Causa:**
- **Como evitar:**
```

### 2026-12-10: os testes da janela abriam o manifesto da biblioteca de verdade
- **O que aconteceu:** com o schema 6, `test_verificar_pelo_botao` falhou com "database is locked": a janela abre
  com a biblioteca padrão (`Pictures\Fotos organizadas`), e o teste tentou migrar o manifesto real do usuário
  (que estava em uso). Nada foi alterado nele (continuou no schema 5).
- **Causa:** `Janela()` sem `janela.json` usa `inventario.DESTINO_PADRAO`; os testes não trocavam esse padrão.
- **Como evitar:** `tests/test_janela.py` troca `DESTINO_PADRAO` por uma pasta do teste (fixture automática).
  Teste novo que chame código com a biblioteca padrão deve fazer o mesmo.

### 2026-12-10: a quarentena imita o caminho inteiro e estoura 260 caracteres nos testes
- **O que aconteceu:** o `tmp_path` do pytest é longo; somado ao caminho imitado na quarentena passaria de 260.
- **Como evitar:** testes da quarentena usam a fixture `base_curta` (pasta temporária curta, apagada no fim).

### 2026-12-09: criar vários `tk.Tk()` seguidos nos testes falha às vezes
- **O que aconteceu:** os testes da janela pulavam de vez em quando com "Can't find a usable init.tcl" ou
  "invalid command name tcl_findLibrary" (caminho do Python com `ã`, em `C:\Users\usuario`).
- **Causa:** um `tk.Tk()` novo por teste; o Tcl às vezes não consegue reler os próprios arquivos.
- **Como evitar:** um único `tk.Tk()` por sessão de testes e uma `Toplevel` por teste
  (`tests/test_janela.py`); a `Janela` aceita `Tk` ou `Toplevel`.

## Removidos de propósito (não recriar)

| Data | O que saiu | Por quê |
|---|---|---|
| 2026-12-10 | `src/backup_fotos/lixeira.py` (envio para a Lixeira do Windows) e o teste `test_mandar_recusa_disco_sem_lixeira` | F-03: o Windows apaga de vez, sem passar pela Lixeira, arquivo grande demais para ela; a quarentena do programa (`quarentena.py`) substitui. Só `mover.py` e os testes usavam (grep); nunca rodou com dados reais |

## Preservados de propósito (parecem mortos, mas não são)

| Arquivo | Quem usa |
|---|---|
