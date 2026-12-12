"""Etapa 1: inventário e integridade dos zips (docs/roteiro-mvp.md)."""

from __future__ import annotations

import hashlib
import os
import shutil
import sqlite3
import threading
import time
import zipfile

import pytest
from conftest import FOTO_A, FOTO_B, criar_zip, takeout_padrao

from backup_fotos import inventario, manifesto
from backup_fotos.cli import main


def _por_nome(resultado):
    return {f.caminho.name: f for f in resultado.fontes}


def _linhas_arquivos(destino):
    con = sqlite3.connect(manifesto.caminho(destino))
    try:
        return con.execute(
            "SELECT f.caminho, a.caminho, a.tamanho, a.sha256, a.integridade"
            " FROM arquivos a JOIN fontes f ON f.id = a.fonte_id ORDER BY a.id"
        ).fetchall()
    finally:
        con.close()


def test_zip_integro_grava_crc_e_sha256(pastas):
    zips, destino = pastas
    criar_zip(zips / "takeout-20260301-3-001.zip", takeout_padrao())

    resultado = inventario.verificar(zips, destino)

    fonte = _por_nome(resultado)["takeout-20260301-3-001.zip"]
    assert fonte.tipo == "zip_takeout"
    assert fonte.situacao == "integro"
    assert fonte.arquivos == 3
    assert not resultado.tem_problemas
    linhas = _linhas_arquivos(destino)
    assert len(linhas) == 3
    assert all(integridade == "ok" for *_, integridade in linhas)
    sha_por_nome = {nome: sha for _, nome, _, sha, _ in linhas}
    assert sha_por_nome["Takeout/Google Fotos/Fotos de 2015/IMG_0001.jpg"] == (
        hashlib.sha256(FOTO_A).hexdigest()
    )
    # nome de álbum com o caractere de substituição gravado pelo Google fica como veio
    assert "Takeout/Google Fotos/f�rias praia/IMG_0002.jpg" in sha_por_nome


def test_zip_truncado_fica_ilegivel_e_os_outros_seguem(pastas):
    zips, destino = pastas
    bom = criar_zip(zips / "parte-001.zip", takeout_padrao())
    truncado = zips / "parte-002.zip"
    dados = bom.read_bytes()
    truncado.write_bytes(dados[: len(dados) // 2])

    resultado = inventario.verificar(zips, destino)

    fontes = _por_nome(resultado)
    assert fontes["parte-001.zip"].situacao == "integro"
    assert fontes["parte-002.zip"].situacao == "ilegivel"
    assert "baixe esta parte de novo" in fontes["parte-002.zip"].erro
    assert resultado.tem_problemas
    assert any("zip ilegível: parte-002.zip" in linha for linha in _resumo(resultado))


def test_crc_errado_marca_so_o_arquivo_danificado(pastas):
    zips, destino = pastas
    caminho = criar_zip(zips / "takeout.zip", takeout_padrao(), metodo=zipfile.ZIP_STORED)
    dados = caminho.read_bytes()
    assert dados.count(b"FOTO-B-CONTEUDO") == 40
    caminho.write_bytes(dados.replace(b"FOTO-B-CONTEUDO", b"FOTO-X-CONTEUDO", 1))

    resultado = inventario.verificar(zips, destino)

    fonte = _por_nome(resultado)["takeout.zip"]
    assert fonte.situacao == "com_erros"
    assert fonte.corrompidos == [
        ("Takeout/Google Fotos/f�rias praia/IMG_0002.jpg", "CRC errado (conteúdo danificado)")
    ]
    integridade = {nome: (sha, i) for _, nome, _, sha, i in _linhas_arquivos(destino)}
    assert integridade["Takeout/Google Fotos/Fotos de 2015/IMG_0001.jpg"][1] == "ok"
    assert integridade["Takeout/Google Fotos/f�rias praia/IMG_0002.jpg"] == (
        None,
        "corrompido",
    )
    assert resultado.total_corrompidos == 1


def test_zip_baixado_duas_vezes_conta_uma_vez(pastas):
    zips, destino = pastas
    original = criar_zip(zips / "takeout-3-023 (1).zip", takeout_padrao())
    shutil.copyfile(original, zips / "takeout-3-023 (2).zip")
    # mesmo conteúdo compactado de outro jeito também é repetido
    criar_zip(zips / "takeout-3-023 (3).zip", takeout_padrao(), metodo=zipfile.ZIP_STORED)

    resultado = inventario.verificar(zips, destino)

    fontes = _por_nome(resultado)
    assert fontes["takeout-3-023 (1).zip"].situacao == "integro"
    for nome in ("takeout-3-023 (2).zip", "takeout-3-023 (3).zip"):
        assert fontes[nome].situacao == "repetido"
        assert fontes[nome].repetido_de.name == "takeout-3-023 (1).zip"
    assert {zip_ for zip_, *_ in _linhas_arquivos(destino)} == {
        str(fontes["takeout-3-023 (1).zip"].caminho)
    }
    assert not resultado.tem_problemas
    assert any("Arquivos nos zips (sem contar os repetidos): 3 " in x for x in _resumo(resultado))


def test_zip_de_album_fora_do_padrao_takeout(pastas):
    zips, destino = pastas
    criar_zip(zips / "3 Anos Exemplo-3-001.zip", {"3 Anos Exemplo/IMG_0001.jpg": FOTO_A})

    resultado = inventario.verificar(zips, destino)

    fonte = _por_nome(resultado)["3 Anos Exemplo-3-001.zip"]
    assert fonte.tipo == "zip_album"
    assert fonte.situacao == "integro"


def test_ordem_natural_dos_nomes_renomeados(pastas):
    zips, destino = pastas
    for n in (10, 2, 1):
        criar_zip(zips / f"takeout-3-023 ({n}).zip", {f"Takeout/f{n}.jpg": FOTO_A + bytes([n])})

    resultado = inventario.verificar(zips, destino)

    assert [f.caminho.name for f in resultado.zips] == [
        "takeout-3-023 (1).zip",
        "takeout-3-023 (2).zip",
        "takeout-3-023 (10).zip",
    ]


def test_pastas_soltas_vem_depois_dos_zips(pastas, tmp_path):
    zips, destino = pastas
    criar_zip(zips / "takeout.zip", takeout_padrao())
    sub = zips / "extraido à mão"
    (sub / "dentro").mkdir(parents=True)
    (sub / "dentro" / "IMG_9.jpg").write_bytes(FOTO_B)
    (sub / "digikam4.db").write_bytes(b"banco")
    (zips / "$RECYCLE.BIN").mkdir()
    (zips / "$RECYCLE.BIN" / "lixo.jpg").write_bytes(FOTO_A)
    extra = tmp_path / "(pasta solta)"
    extra.mkdir()
    (extra / "foto.jpg").write_bytes(FOTO_A)

    resultado = inventario.verificar(zips, destino, [extra, extra])

    assert [f.caminho.name for f in resultado.fontes] == [
        "takeout.zip",
        "extraido à mão",
        "(pasta solta)",
    ]
    solta = _por_nome(resultado)["extraido à mão"]
    assert solta.situacao == "listada"
    assert solta.arquivos == 2
    nomes = {nome for zip_, nome, *_ in _linhas_arquivos(destino) if zip_ == str(solta.caminho)}
    assert nomes == {"dentro/IMG_9.jpg", "digikam4.db"}


def test_biblioteca_dentro_da_pasta_dos_zips_nao_vira_pasta_solta(tmp_path):
    zips = tmp_path / "zips"
    criar_zip(zips / "takeout.zip", takeout_padrao())
    destino = zips / "Fotos organizadas"
    destino.mkdir()
    (destino / "ja-organizada.jpg").write_bytes(FOTO_A)

    resultado = inventario.verificar(zips, destino)

    assert [f.caminho.name for f in resultado.fontes] == ["takeout.zip"]


def test_segunda_execucao_reaproveita_e_nao_duplica(pastas):
    zips, destino = pastas
    caminho = criar_zip(zips / "takeout.zip", takeout_padrao())

    primeira = inventario.verificar(zips, destino)
    segunda = inventario.verificar(zips, destino)

    assert not primeira.fontes[0].reaproveitado
    assert segunda.fontes[0].reaproveitado
    assert segunda.fontes[0].situacao == "integro"
    assert len(_linhas_arquivos(destino)) == 3

    refeita = inventario.verificar(zips, destino, refazer=True)
    assert not refeita.fontes[0].reaproveitado

    # zip trocado (mesmo nome, outra data) é testado de novo
    stat = caminho.stat()
    os.utime(caminho, ns=(stat.st_atime_ns, stat.st_mtime_ns + 10**9))
    assert not inventario.verificar(zips, destino).fontes[0].reaproveitado
    assert len(_linhas_arquivos(destino)) == 3


def test_cancelar_para_e_a_proxima_execucao_continua(pastas):
    zips, destino = pastas
    criar_zip(zips / "a.zip", {"Takeout/a.jpg": FOTO_A})
    criar_zip(zips / "b.zip", {"Takeout/b.jpg": FOTO_B})
    cancelar = threading.Event()

    def ao_progredir(p):
        if p.nome == "b.zip":
            cancelar.set()

    with pytest.raises(inventario.Cancelado):
        inventario.verificar(zips, destino, cancelar=cancelar, ao_progredir=ao_progredir)

    assert [n for z, n, *_ in _linhas_arquivos(destino)] == ["Takeout/a.jpg"]
    resultado = inventario.verificar(zips, destino)
    fontes = _por_nome(resultado)
    assert fontes["a.zip"].reaproveitado
    assert fontes["b.zip"].situacao == "integro"
    assert not fontes["b.zip"].reaproveitado


def test_ultimo_resultado_le_o_manifesto(pastas):
    zips, destino = pastas
    assert inventario.ultimo_resultado(destino) is None
    criar_zip(zips / "takeout.zip", takeout_padrao())
    inventario.verificar(zips, destino)

    salvo = inventario.ultimo_resultado(destino)

    assert salvo is not None
    assert [(f.caminho.name, f.situacao) for f in salvo.fontes] == [("takeout.zip", "integro")]


def test_origem_nao_e_alterada(pastas):
    zips, destino = pastas
    caminho = criar_zip(zips / "takeout.zip", takeout_padrao())
    antes = (caminho.read_bytes(), caminho.stat().st_mtime_ns)

    inventario.verificar(zips, destino)

    assert (caminho.read_bytes(), caminho.stat().st_mtime_ns) == antes
    assert sorted(p.name for p in zips.iterdir()) == ["takeout.zip"]


def test_tamanho_legivel():
    assert inventario.tamanho_legivel(500) == "500 bytes"
    assert inventario.tamanho_legivel(1536) == "1,5 KiB"
    assert inventario.tamanho_legivel(311 * 1024**3) == "311,0 GiB"
    assert inventario.tamanho_legivel(1234 * 1024**3) == "1.234,0 GiB"


def test_cli_verificar(pastas, capsys):
    zips, destino = pastas
    criar_zip(zips / "takeout.zip", takeout_padrao())

    assert main(["verificar", str(zips), "--destino", str(destino)]) == 0
    saida = capsys.readouterr().out
    assert "[1/1] takeout.zip" in saida
    assert "todos os zips estão íntegros" in saida

    (zips / "quebrado.zip").write_bytes(b"PK\x03\x04 isto nao e um zip")
    assert main(["verificar", str(zips), "--destino", str(destino)]) == 1


def test_cli_pasta_inexistente(tmp_path, capsys):
    assert main(["verificar", str(tmp_path / "nao-existe"), "--destino", str(tmp_path)]) == 2
    assert "Pasta não encontrada" in capsys.readouterr().err


def _resumo(resultado):
    return inventario.formatar_resumo(resultado)


def test_progresso_geral_pelo_tamanho_dos_zips(pastas):
    zips, destino = pastas
    a = criar_zip(zips / "a.zip", {"Takeout/a.jpg": FOTO_A})
    b = criar_zip(zips / "b.zip", {"Takeout/b.jpg": FOTO_B})
    total = a.stat().st_size + b.stat().st_size
    avisos = []

    inventario.verificar(zips, destino, ao_progredir=avisos.append)

    assert {p.bytes_total for p in avisos} == {total}
    feitos = [p.bytes_feitos for p in avisos]
    assert feitos == sorted(feitos)  # a barra nunca volta
    assert avisos[-1].bytes_feitos >= a.stat().st_size  # ao começar o b, o a já conta inteiro
    assert all(0 <= p.fracao <= 1 for p in avisos)


def test_zip_reaproveitado_conta_na_barra_mas_nao_no_tempo(pastas):
    zips, destino = pastas
    criar_zip(zips / "a.zip", {"Takeout/a.jpg": FOTO_A})
    criar_zip(zips / "b.zip", {"Takeout/b.jpg": FOTO_B})
    inventario.verificar(zips, destino)
    avisos = []

    inventario.verificar(zips, destino, ao_progredir=avisos.append)

    ultimo = avisos[-1]
    assert ultimo.nome == "b.zip"
    assert ultimo.bytes_feitos == (zips / "a.zip").stat().st_size
    assert ultimo.bytes_lidos == 0  # nada foi lido de verdade


def test_so_pastas_soltas_nao_tem_barra(tmp_path):
    zips = tmp_path / "zips"
    (zips / "Fotos do celular").mkdir(parents=True)
    (zips / "Fotos do celular" / "x.jpg").write_bytes(FOTO_A)
    avisos = []

    inventario.verificar(zips, tmp_path / "biblioteca", ao_progredir=avisos.append)

    assert avisos and all(p.fracao is None for p in avisos)


def test_pausar_e_continuar_no_meio_termina_igual(pastas):
    zips, destino = pastas
    criar_zip(zips / "a.zip", {"Takeout/a.jpg": FOTO_A})
    criar_zip(zips / "b.zip", {"Takeout/b.jpg": FOTO_B})
    controle = inventario.Controle()
    pausas = []

    def ao_progredir(p):
        if p.nome == "b.zip" and not pausas:
            controle.pausar()
            pausas.append(time.monotonic())
            threading.Timer(0.3, controle.retomar).start()

    resultado = inventario.verificar(zips, destino, cancelar=controle, ao_progredir=ao_progredir)

    assert time.monotonic() - pausas[0] >= 0.3  # esperou de verdade na pausa
    assert [f.situacao for f in resultado.fontes] == ["integro", "integro"]
    assert len(_linhas_arquivos(destino)) == 2


def test_parar_durante_a_pausa_guarda_o_que_terminou(pastas):
    zips, destino = pastas
    criar_zip(zips / "a.zip", {"Takeout/a.jpg": FOTO_A})
    criar_zip(zips / "b.zip", {"Takeout/b.jpg": FOTO_B})
    controle = inventario.Controle()

    def ao_progredir(p):
        if p.nome == "b.zip" and not controle.pausado and not controle.parado:
            controle.pausar()
            threading.Timer(0.1, controle.parar).start()

    with pytest.raises(inventario.Cancelado):
        inventario.verificar(zips, destino, cancelar=controle, ao_progredir=ao_progredir)

    assert [n for z, n, *_ in _linhas_arquivos(destino)] == ["Takeout/a.jpg"]
