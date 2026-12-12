"""M2 do menu clicável (docs/escopo-menu.md): pausar, continuar e parar o trabalho longo."""

from __future__ import annotations

import threading
import time

import pytest

from backup_fotos.controle import Cancelado, Controle


def _rodar_ate_checar(controle: Controle) -> tuple[threading.Thread, list[str]]:
    eventos: list[str] = []

    def trabalho() -> None:
        try:
            controle.checar()
            eventos.append("seguiu")
        except Cancelado:
            eventos.append("parou")

    t = threading.Thread(target=trabalho, daemon=True)
    t.start()
    return t, eventos


def test_sem_pausa_checar_nao_espera():
    controle = Controle()
    controle.checar()
    assert not controle.pausado and not controle.parado


def test_pausado_espera_ate_continuar():
    controle = Controle()
    controle.pausar()
    t, eventos = _rodar_ate_checar(controle)

    t.join(timeout=0.2)
    assert t.is_alive() and eventos == []  # parado no ponto seguro

    controle.retomar()
    t.join(timeout=5)
    assert eventos == ["seguiu"]


def test_parar_acorda_quem_esta_pausado():
    controle = Controle()
    controle.pausar()
    t, eventos = _rodar_ate_checar(controle)

    controle.parar()
    t.join(timeout=5)

    assert eventos == ["parou"]
    assert controle.parado and not controle.pausado
    with pytest.raises(Cancelado):
        controle.checar()


def test_tempo_pausado_nao_conta():
    controle = Controle()
    controle.pausar()
    time.sleep(0.3)
    controle.retomar()
    assert controle.segundos_ativos() < 0.25
