"""Quarentena do programa (F-03, `docs/escopo-quarentena.md`): único jeito de tirar algo do lugar.

Regra 1 do roteiro (`docs/roteiro-mvp.md`): o programa nunca apaga de vez. O original sai do lugar
só por troca de pasta **no mesmo disco** (instantânea, sem limite de tamanho, sem copiar):

    <raiz do disco>\\Quarentena backup-fotos\\<AAAA-MM-DD HHhMMmSS>\\<caminho original sem a letra>

A pasta imita o caminho original (dá para pôr de volta à mão). Quem apaga a quarentena, quando
quiser, é o usuário, no Explorer; a pasta é ignorada nas verificações seguintes.
"""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

NOME = "Quarentena backup-fotos"
LIMITE_CAMINHO = 259  # MAX_PATH do Windows (260) menos o nulo do fim


def raiz(caminho: Path) -> Path:
    """Pasta da quarentena no disco de `caminho` (testes trocam esta função)."""
    return Path(Path(caminho).anchor) / NOME


def nome_da_pasta(quando: datetime) -> str:
    """Nome da pasta de uma operação: `2026-12-10 15h30m05`."""
    return quando.strftime("%Y-%m-%d %Hh%Mm%S")


def destino_de(original: Path, pasta_operacao: str) -> Path:
    """Onde `original` fica na quarentena: o caminho de antes, sem a letra do disco."""
    original = Path(original)
    relativo = original.relative_to(original.anchor)
    return raiz(original) / pasta_operacao / relativo


def base_de(caminho_na_quarentena: Path) -> Path | None:
    """A pasta `Quarentena backup-fotos` que contém `caminho_na_quarentena` (ou None)."""
    caminho = Path(caminho_na_quarentena)
    for pai in [caminho, *caminho.parents]:
        if pai.name.casefold() == NOME.casefold():
            return pai
    return None


def dentro_da_quarentena(caminho: Path) -> bool:
    return base_de(caminho) is not None


def limpar_pastas_vazias(pasta: Path, ate: Path) -> None:
    """Tira as pastas que ficaram vazias, de `pasta` subindo até `ate` (exclusive).

    Só `rmdir`: pasta com qualquer arquivo dentro não sai (nada é apagado de vez).
    """
    pasta, ate = Path(pasta), Path(ate)
    while pasta != ate and ate in pasta.parents:
        try:
            pasta.rmdir()
        except OSError:
            return
        pasta = pasta.parent


def ocupado(bases: list[Path]) -> tuple[int, int]:
    """(arquivos, bytes) que as pastas de quarentena ocupam hoje no disco (só lê)."""
    arquivos = tamanho = 0
    pilha = [Path(b) for b in bases]
    while pilha:
        pasta = pilha.pop()
        try:
            entradas = list(os.scandir(pasta))
        except OSError:
            continue
        for entrada in entradas:
            try:
                if entrada.is_dir(follow_symlinks=False):
                    pilha.append(Path(entrada.path))
                elif entrada.is_file(follow_symlinks=False):
                    arquivos += 1
                    tamanho += entrada.stat(follow_symlinks=False).st_size
            except OSError:
                continue
    return arquivos, tamanho
