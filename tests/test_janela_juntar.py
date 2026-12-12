"""F-25: a janela "Juntar e organizar pastas" (só arquivos sintéticos)."""

from __future__ import annotations

import time
from pathlib import Path

import pytest
from conftest import jpeg

tk = pytest.importorskip("tkinter")

from backup_fotos import janela_juntar, juntar, manifesto  # noqa: E402


@pytest.fixture(scope="session")
def _tk():
    try:
        r = tk.Tk()
    except tk.TclError as e:
        pytest.skip(f"Tk indisponível: {e}")
    r.withdraw()
    yield r
    r.destroy()


@pytest.fixture(autouse=True)
def _ambiente(quarentena_de_teste, monkeypatch, tmp_path):
    monkeypatch.setattr(juntar, "BLOQUEADAS", juntar.BLOQUEADAS - {"appdata"})
    monkeypatch.setattr(juntar.nucleos, "arquivo_da_medida", lambda: tmp_path / "velocidade.json")


def _esperar(janela, condicao, segundos: float = 20) -> None:
    fim = time.monotonic() + segundos
    while time.monotonic() < fim:
        janela.update()
        if condicao():
            return
        time.sleep(0.02)
    raise AssertionError("a janela não terminou a tempo")


def _preparar(base: Path) -> tuple[Path, Path]:
    origem = base / "a"
    origem.mkdir()
    (origem / "praia.jpg").write_bytes(jpeg(1, data="2024:03:15 10:20:30"))
    (origem / "festa.jpg").write_bytes(jpeg(2, data="2023:12:31 23:59:00"))
    return origem, base / "juntas"


def test_ver_juntar_e_quarentena_pela_janela(_tk, base_curta, monkeypatch):
    origem, destino = _preparar(base_curta)
    perguntas = []

    def pergunta(titulo, texto, **kwargs):
        perguntas.append((titulo, kwargs.get("default")))
        return True

    monkeypatch.setattr(janela_juntar.messagebox, "askyesno", pergunta)
    janela = janela_juntar.JanelaJuntar(_tk, lambda: "normal", lambda pasta: None)
    try:
        janela.lista.insert(tk.END, str(origem))
        janela.var_destino.set(str(destino))
        assert str(janela.botao_juntar.state()) in ("('disabled',)", "disabled")
        janela.ver()
        _esperar(janela, lambda: janela.analise is not None)
        assert len(janela.analise.novos) == 2
        assert "Vão ser copiados: 2 arquivos" in janela.log.get("1.0", tk.END)
        assert not janela.botao_juntar.instate(["disabled"])

        janela.confirmar()  # confirma a cópia; depois pergunta da quarentena
        _esperar(janela, lambda: janela.resultado is not None and not janela._trabalhando())
        assert [p[0] for p in perguntas][:2] == ["Juntar agora?", "Originais para a quarentena?"]
        assert perguntas[1][1] == "no"  # o padrão da pergunta é "Não"
        _esperar(janela, lambda: "Quarentena:" in janela.log.get("1.0", tk.END))
        assert not (origem / "praia.jpg").exists()
        assert len(list(destino.rglob("*.jpg"))) == 2
        assert manifesto.caminho(destino).is_file()

        janela.desfazer()
        _esperar(janela, lambda: (origem / "praia.jpg").exists())
    finally:
        janela.destroy()


def test_pergunta_da_quarentena_respondida_nao_deixa_os_originais_intocados(
    _tk, base_curta, monkeypatch
):
    origem, destino = _preparar(base_curta)
    respostas = iter([True, False])  # confirma a cópia, recusa a quarentena
    monkeypatch.setattr(janela_juntar.messagebox, "askyesno", lambda *a, **k: next(respostas))
    janela = janela_juntar.JanelaJuntar(_tk, lambda: "normal", lambda pasta: None)
    try:
        janela.lista.insert(tk.END, str(origem))
        janela.var_destino.set(str(destino))
        janela.ver()
        _esperar(janela, lambda: janela.analise is not None)
        janela.confirmar()
        _esperar(janela, lambda: janela.resultado is not None and not janela._trabalhando())
        assert (origem / "praia.jpg").is_file() and (origem / "festa.jpg").is_file()
    finally:
        janela.destroy()


def test_pedido_invalido_avisa_e_nao_roda(_tk, base_curta, monkeypatch):
    avisos = []
    monkeypatch.setattr(
        janela_juntar.messagebox, "showwarning", lambda titulo, texto, **k: avisos.append(texto)
    )
    janela = janela_juntar.JanelaJuntar(_tk, lambda: "normal", lambda pasta: None)
    try:
        janela.var_destino.set(str(base_curta / "d"))
        janela.ver()  # sem origem
        assert avisos and "origem" in avisos[0]
        assert janela.analise is None and not janela._trabalhando()
    finally:
        janela.destroy()
