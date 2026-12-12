"""Controle do trabalho longo em segundo plano: pausar, continuar e parar.

Item F-02, etapa M2 (docs/escopo-menu.md). Quem faz o trabalho chama `checar()` nos pontos seguros
(entre um bloco lido e outro, entre um arquivo e outro). Ali ele espera enquanto estiver pausado e
levanta `Cancelado` se pedirem para parar.
Nenhum dado fica pela metade no manifesto durante a pausa: a gravação só acontece entre os pontos.
"""

from __future__ import annotations

import threading
import time


class Cancelado(Exception):
    """O usuário pediu para parar. O que já terminou fica gravado no manifesto."""


class Controle:
    def __init__(self) -> None:
        self._parar = threading.Event()
        self._livre = threading.Event()
        self._livre.set()
        self._trava = threading.Lock()
        self._inicio = time.monotonic()
        self._pausado_desde: float | None = None
        self._tempo_pausado = 0.0

    @property
    def pausado(self) -> bool:
        return not self._livre.is_set() and not self._parar.is_set()

    @property
    def parado(self) -> bool:
        return self._parar.is_set()

    def pausar(self) -> None:
        with self._trava:
            if self._pausado_desde is None and not self._parar.is_set():
                self._pausado_desde = time.monotonic()
                self._livre.clear()

    def retomar(self) -> None:
        with self._trava:
            if self._pausado_desde is not None:
                self._tempo_pausado += time.monotonic() - self._pausado_desde
                self._pausado_desde = None
            self._livre.set()

    def parar(self) -> None:
        """Pede para parar; acorda o trabalho se estiver pausado."""
        self._parar.set()
        self._livre.set()

    def checar(self) -> None:
        """Ponto seguro: espera enquanto pausado; levanta `Cancelado` se pediram para parar."""
        if not self._livre.is_set():
            self._livre.wait()
        if self._parar.is_set():
            raise Cancelado

    def segundos_ativos(self) -> float:
        """Tempo trabalhando, sem contar as pausas (base da estimativa de tempo restante)."""
        with self._trava:
            agora = time.monotonic()
            pausado = self._tempo_pausado
            if self._pausado_desde is not None:
                pausado += agora - self._pausado_desde
            return max(0.0, agora - self._inicio - pausado)
