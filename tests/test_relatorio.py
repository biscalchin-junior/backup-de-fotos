"""Passo 4 (F-02 M4): Etapa 7 do roteiro, relatório HTML + CSV e a conta de cada arquivo."""

from __future__ import annotations

import csv
from datetime import timedelta, timezone

import pytest
from conftest import criar_zip, jpeg

from backup_fotos import conferencia, inventario, organizacao, relatorio
from backup_fotos.cli import main

BRASILIA = timezone(timedelta(hours=-3))
RAIZ = "Takeout/Google Fotos/"
ANO = RAIZ + "Fotos de 2019/"
ALBUM = RAIZ + "f�rias praia/"


def _takeout(zips):
    cortada = jpeg(3, (320, 240))
    foto = jpeg(1, data="2019:09:22 15:48:49")
    criar_zip(
        zips / "takeout-001.zip",
        {
            ANO + "IMG_A.jpg": foto,
            ANO + "IMG_A.jpg.supplemental-metadata.json": b"{}",
            ANO + "IMG_2021.jpg": jpeg(2, data="2021:01:01 01:01:01"),
            ALBUM + "<i>estranho<i>.jpg": jpeg(2, data="2021:01:01 01:01:01"),
            ANO + "IMG_CORTADA.jpg": cortada[: len(cortada) // 2],
            ALBUM + "IMG_A.jpg": foto,
            ALBUM + "leia.txt": b"x",
        },
    )
    criar_zip(zips / "takeout-001 (1).zip", {ANO + "outra.jpg": jpeg(5)})
    criar_zip(zips / "takeout-001 (2).zip", {ANO + "outra.jpg": jpeg(5)})  # zip repetido


def _ler_csv(arquivo):
    with open(arquivo, encoding="utf-8-sig", newline="") as entrada:
        return list(csv.DictReader(entrada, delimiter=";"))


def test_relatorio_depois_do_passo_3(pastas):
    zips, destino = pastas
    _takeout(zips)
    inventario.verificar(zips, destino)
    conferencia.conferir(destino)
    organizacao.organizar(destino, fuso=BRASILIA)

    arquivo_html, arquivo_csv = relatorio.gerar(destino)

    texto = arquivo_html.read_text("utf-8")
    assert "A conta fecha: 8 arquivos = 3 + 2 + 1 + 2." in texto
    assert "copiado para a biblioteca" in texto
    assert "<td>2019</td>" in texto and "<td>2021</td>" in texto
    assert "EXIF da foto" in texto
    assert "IMG_CORTADA.jpg" in texto  # corrompidos com o zip de onde vieram
    assert "takeout-001 (2).zip" in texto and "repetido de takeout-001 (1).zip" in texto
    assert "f�rias praia/IMG_A.jpg" in texto  # grupo de duplicados com todos os caminhos
    # nome de arquivo nunca vira HTML
    assert "<i>estranho<i>" not in texto
    assert "&lt;i&gt;estranho&lt;i&gt;.jpg" in texto

    linhas = _ler_csv(arquivo_csv)
    assert len(linhas) == 8
    por_caminho = {linha["caminho na origem"]: linha for linha in linhas}
    a = por_caminho[ANO + "IMG_A.jpg"]
    assert a["estado"] == "copiado"
    assert a["data da foto"] == "22/09/2019 15:48:49"
    assert a["origem da data"] == "EXIF da foto"
    assert a["na biblioteca"] == "2019/09 - setembro/22-09-2019 15h48m49 - IMG_A.jpg"
    dup = por_caminho[ALBUM + "IMG_A.jpg"]
    assert dup["estado"] == "duplicata"
    assert dup["álbum do Google"] == "f�rias praia"
    assert dup["cópia que fica"] == f"takeout-001.zip → {ANO}IMG_A.jpg"
    assert dup["na biblioteca"] == a["na biblioteca"]
    assert por_caminho[ANO + "IMG_CORTADA.jpg"]["estado"] == "corrompido"
    assert por_caminho[ALBUM + "leia.txt"]["motivo"] == "não é foto nem vídeo"


def test_relatorio_antes_do_passo_3_mostra_o_que_falta(pastas):
    zips, destino = pastas
    _takeout(zips)
    inventario.verificar(zips, destino)

    arquivo_html, arquivo_csv = relatorio.gerar(destino)
    assert "sem estado (rode a conferência de novo)" in arquivo_html.read_text("utf-8")

    conferencia.conferir(destino)
    arquivo_html, arquivo_csv = relatorio.gerar(destino)

    texto = arquivo_html.read_text("utf-8")
    assert "ainda não copiado" in texto
    assert "Ainda há arquivos sem o estado final" in texto
    estados = {linha["estado"] for linha in _ler_csv(arquivo_csv)}
    assert estados == {"ainda não copiado", "duplicata", "corrompido", "ignorado"}


def test_sem_verificacao(tmp_path):
    with pytest.raises(relatorio.SemVerificacao):
        relatorio.gerar(tmp_path / "bib")


def test_cli_relatorio(pastas, capsys, monkeypatch):
    zips, destino = pastas
    _takeout(zips)
    assert main(["relatorio", "--destino", str(destino)]) == 2
    inventario.verificar(zips, destino)
    conferencia.conferir(destino)
    capsys.readouterr()
    abertos = []
    monkeypatch.setattr(relatorio, "abrir", abertos.append)

    assert main(["relatorio", "--destino", str(destino), "--abrir"]) == 0

    saida = capsys.readouterr().out
    assert "relatorio.html" in saida
    assert "a conta: 8 arquivos" in saida
    assert abertos == [relatorio.caminhos(destino)[0]]
