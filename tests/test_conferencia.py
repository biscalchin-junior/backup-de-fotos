"""Passo 2 (F-02 M3): Etapas 3 e 4 do roteiro, conferência do conteúdo e duplicados.

Takeouts sintéticos criados aqui; os nomes imitam os do Takeout real.
"""

from __future__ import annotations

import sqlite3
import zipfile

import pytest
from conftest import criar_zip, heic, jpeg, mp4

from backup_fotos import conferencia, inventario, manifesto
from backup_fotos.cli import main
from backup_fotos.controle import Cancelado, Controle

RAIZ = "Takeout/Google Fotos/"
ANO = RAIZ + "Fotos de 2019/"
ALBUM = RAIZ + "f�rias praia/"  # o Google grava `�` no lugar do acento
ALBUM2 = RAIZ + "Viagem/"
JSON = b'{"photoTakenTime": {"timestamp": "1569160129"}}'


def _estados(destino) -> dict[str, tuple]:
    """{caminho: (situacao, motivo, caminho da cópia que fica, album)}."""
    con = sqlite3.connect(manifesto.caminho(destino))
    try:
        linhas = con.execute(
            "SELECT a.caminho, a.situacao, a.motivo, d.caminho, a.album"
            " FROM arquivos a LEFT JOIN arquivos d ON d.id = a.duplicata_de"
        ).fetchall()
    finally:
        con.close()
    return {caminho: (s, m, d, album) for caminho, s, m, d, album in linhas}


def _takeout_com_repetidas(zips, tmp_path):
    """A mesma foto em 'Fotos de 2019' e em 2 álbuns, uma versão editada, uma cópia em pasta solta,
    um vídeo, uma foto cortada, JSON e um arquivo que não é mídia."""
    foto, editada, cortada = jpeg(1), jpeg(2), jpeg(3, (320, 240))
    criar_zip(
        zips / "takeout-001.zip",
        {
            ANO + "IMG_0001.jpg": foto,
            ANO + "IMG_0001.jpg.supplemental-metadata.json": JSON,
            ANO + "IMG_0001-editada.jpg": editada,
            ANO + "VID_0001.mp4": mp4(1),
            ANO + "IMG_0003.jpg": cortada[: len(cortada) // 2],
            ALBUM + "IMG_0001.jpg": foto,
            ALBUM + "metadados.json": b"{}",
        },
    )
    criar_zip(zips / "takeout-002.zip", {ALBUM2 + "IMG_0001.jpg": foto, ALBUM2 + "leia.txt": b"x"})
    solta = tmp_path / "solta"
    solta.mkdir()
    (solta / "copia.jpg").write_bytes(foto)
    (solta / "so_aqui.heic").write_bytes(heic(9))
    (solta / "digikam4.db").write_bytes(b"SQLite format 3\x00")
    return solta


def test_estado_de_cada_arquivo_e_a_conta_fecha(pastas, tmp_path):
    zips, destino = pastas
    solta = _takeout_com_repetidas(zips, tmp_path)
    inventario.verificar(zips, destino, [solta])

    resultado = conferencia.conferir(destino)

    e = _estados(destino)
    assert e[ANO + "IMG_0001.jpg"] == ("copiar", None, None, None)
    assert e[ALBUM + "IMG_0001.jpg"] == (
        "duplicata",
        "cópia do álbum (fica a da pasta do ano)",
        ANO + "IMG_0001.jpg",
        "f�rias praia",
    )
    assert e[ALBUM2 + "IMG_0001.jpg"][0::2] == ("duplicata", ANO + "IMG_0001.jpg")
    assert e[ALBUM2 + "IMG_0001.jpg"][3] == "Viagem"
    assert e["copia.jpg"][:3] == ("duplicata", "já veio nos zips", ANO + "IMG_0001.jpg")
    assert e[ANO + "IMG_0001-editada.jpg"][0] == "copiar"  # editada tem outro conteúdo
    assert e[ANO + "VID_0001.mp4"][0] == "copiar"
    assert e["so_aqui.heic"][0] == "copiar"
    assert e[ANO + "IMG_0003.jpg"][0] == "corrompido"
    assert "cortada" in e[ANO + "IMG_0003.jpg"][1]
    assert e[ANO + "IMG_0001.jpg.supplemental-metadata.json"][:2] == (
        "ignorado",
        "metadados do Google (JSON)",
    )
    assert e[ALBUM + "metadados.json"][0] == "ignorado"
    assert e[ALBUM2 + "leia.txt"][:2] == ("ignorado", "não é foto nem vídeo")
    assert e["digikam4.db"][:2] == ("ignorado", "não é foto nem vídeo")

    assert resultado.conta_fecha
    assert resultado.total == len(e) == 12
    assert dict(resultado.situacoes) == {
        "copiar": 4,
        "duplicata": 3,
        "corrompido": 1,
        "ignorado": 4,
    }
    assert (resultado.copiar_fotos, resultado.copiar_videos) == (3, 1)
    assert resultado.conteudos_repetidos == 1
    assert resultado.duplicatas_de_pasta == 1
    assert resultado.em_albuns == 1
    texto = "\n".join(conferencia.formatar_resumo(resultado))
    assert "para copiar: 3 fotos e 1 vídeos" in texto
    assert "a conta fecha: 12 arquivos = 4 + 3 + 1 + 4" in texto
    assert "IMG_0003.jpg" in texto


def test_sem_a_pasta_do_ano_fica_a_copia_do_zip_e_nao_a_da_pasta_solta(pastas, tmp_path):
    zips, destino = pastas
    foto = jpeg(5)
    criar_zip(zips / "album.zip", {"Meu album/IMG_5.jpg": foto})  # zip de álbum fora do padrão
    solta = tmp_path / "solta"
    solta.mkdir()
    (solta / "IMG_5.jpg").write_bytes(foto)
    inventario.verificar(zips, destino, [solta])

    conferencia.conferir(destino)

    e = _estados(destino)
    assert e["Meu album/IMG_5.jpg"] == ("copiar", None, None, "Meu album")
    assert e["IMG_5.jpg"][:3] == ("duplicata", "já veio nos zips", "Meu album/IMG_5.jpg")


def test_segunda_vez_so_le_o_que_deu_defeito_e_da_o_mesmo_resultado(pastas, tmp_path):
    zips, destino = pastas
    solta = _takeout_com_repetidas(zips, tmp_path)
    inventario.verificar(zips, destino, [solta])
    primeira = conferencia.conferir(destino)
    antes = _estados(destino)
    lidos = []
    cortada = len(jpeg(3, (320, 240))) // 2  # IMG_0003.jpg, a única com defeito

    segunda = conferencia.conferir(destino, ao_progredir=lidos.append)

    assert _estados(destino) == antes
    assert segunda.situacoes == primeira.situacoes
    assert {p.bytes_total for p in lidos} <= {0, cortada}
    # verificar de novo (passo 1) não faz o passo 2 ler a pasta solta outra vez
    inventario.verificar(zips, destino, [solta])
    assert conferencia.ultimo_resultado(destino) is None  # passo 2 é de uma verificação antiga
    lidos.clear()
    terceira = conferencia.conferir(destino, ao_progredir=lidos.append)
    assert {p.bytes_total for p in lidos} <= {0, cortada}
    assert terceira.situacoes == primeira.situacoes
    assert conferencia.ultimo_resultado(destino).situacoes == primeira.situacoes


def test_cada_conteudo_e_lido_uma_vez_so(pastas):
    zips, destino = pastas
    foto = jpeg(1)
    criar_zip(zips / "a.zip", {ANO + "I.jpg": foto, ALBUM + "I.jpg": foto, ALBUM2 + "I.jpg": foto})
    inventario.verificar(zips, destino)
    lidos = []

    conferencia.conferir(destino, ao_progredir=lidos.append)

    assert lidos[-1].bytes_total == len(foto)


def test_crc_errado_com_copia_boa_em_outra_pasta_nao_perde_nada(pastas):
    zips, destino = pastas
    foto = jpeg(7, (200, 150))
    caminho = criar_zip(
        zips / "takeout.zip",
        {ANO + "IMG_7.jpg": foto, ALBUM + "IMG_7.jpg": foto},
        metodo=zipfile.ZIP_STORED,
    )
    dados = caminho.read_bytes()
    meio = dados.rindex(foto) + len(foto) // 2  # estraga só a segunda cópia (a do álbum)
    caminho.write_bytes(dados[:meio] + bytes([dados[meio] ^ 0xFF]) + dados[meio + 1 :])
    inventario.verificar(zips, destino)

    resultado = conferencia.conferir(destino)

    e = _estados(destino)
    assert e[ANO + "IMG_7.jpg"][0] == "copiar"
    situacao, motivo, boa, _ = e[ALBUM + "IMG_7.jpg"]
    assert situacao == "corrompido"
    assert "nada se perde" in motivo
    assert boa == ANO + "IMG_7.jpg"
    assert resultado.corrompidos_com_copia_boa == 1


def test_video_cortado_e_video_sem_indice(pastas):
    zips, destino = pastas
    criar_zip(
        zips / "t.zip",
        {ANO + "VID_1.mp4": mp4(1)[:-100], ANO + "VID_2.mp4": mp4(2, moov=False)},
    )
    inventario.verificar(zips, destino)

    conferencia.conferir(destino)

    e = _estados(destino)
    assert e[ANO + "VID_1.mp4"][:2] == ("corrompido", "arquivo cortado: faltam 100 bytes no fim")
    assert "moov" in e[ANO + "VID_2.mp4"][1]


def test_sem_verificacao_avisa(tmp_path):
    with pytest.raises(conferencia.SemVerificacao):
        conferencia.conferir(tmp_path / "biblioteca")
    assert conferencia.ultimo_resultado(tmp_path / "biblioteca") is None


def test_parar_guarda_o_que_terminou_e_a_proxima_continua(pastas):
    zips, destino = pastas
    criar_zip(zips / "a.zip", {ANO + "A.jpg": jpeg(1)})
    criar_zip(zips / "b.zip", {ANO + "B.jpg": jpeg(2)})
    inventario.verificar(zips, destino)
    controle = Controle()

    def ao_progredir(p):
        if p.nome == "b.zip":
            controle.parar()

    with pytest.raises(Cancelado):
        conferencia.conferir(destino, cancelar=controle, ao_progredir=ao_progredir)

    con = sqlite3.connect(manifesto.caminho(destino))
    try:
        assert con.execute("SELECT COUNT(*) FROM conteudos").fetchone() == (1,)
    finally:
        con.close()
    assert conferencia.ultimo_resultado(destino) is None
    lidos = []
    resultado = conferencia.conferir(destino, ao_progredir=lidos.append)
    assert {p.nome for p in lidos} == {"b.zip"}
    assert resultado.situacoes["copiar"] == 2


def test_origem_nao_e_alterada(pastas, tmp_path):
    zips, destino = pastas
    solta = _takeout_com_repetidas(zips, tmp_path)
    arquivos = [*zips.iterdir(), *solta.iterdir()]
    antes = {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in arquivos}
    inventario.verificar(zips, destino, [solta])

    conferencia.conferir(destino)

    depois = {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in arquivos}
    assert depois == antes


def test_cli_conferir(pastas, capsys):
    zips, destino = pastas
    criar_zip(zips / "t.zip", {ANO + "A.jpg": jpeg(1), ALBUM + "A.jpg": jpeg(1)})
    assert main(["conferir", "--destino", str(destino)]) == 2  # sem o passo 1
    assert "passo 1" in capsys.readouterr().err
    main(["verificar", str(zips), "--destino", str(destino)])
    capsys.readouterr()

    assert main(["conferir", "--destino", str(destino)]) == 0

    saida = capsys.readouterr().out
    assert "para copiar: 1 fotos e 0 vídeos" in saida
    assert "duplicados (não serão copiados de novo): 1" in saida


def test_copia_da_lixeira_do_google_perde_para_a_de_fora(pastas):
    """F-07: a cópia que estava na lixeira do Google só fica se for a única."""
    zips, destino = pastas
    foto, so_na_lixeira = jpeg(7), jpeg(8)
    criar_zip(zips / "takeout-001.zip", {RAIZ + "Lixeira/IMG_7.jpg": foto})
    criar_zip(
        zips / "takeout-002.zip",
        {ANO + "IMG_7.jpg": foto, RAIZ + "Lixeira/IMG_8.jpg": so_na_lixeira},
    )
    inventario.verificar(zips, destino, [])

    conferencia.conferir(destino)

    e = _estados(destino)
    assert e[ANO + "IMG_7.jpg"] == ("copiar", None, None, None)
    assert e[RAIZ + "Lixeira/IMG_7.jpg"] == (
        "duplicata",
        "estava na lixeira do Google (fica a cópia de fora dela)",
        ANO + "IMG_7.jpg",
        None,  # a lixeira não é álbum
    )
    assert e[RAIZ + "Lixeira/IMG_8.jpg"] == ("copiar", None, None, None)


def test_o_que_deu_defeito_e_conferido_de_novo(pastas):
    """F-07: um falso defeito gravado por um verificador antigo some ao rodar o passo 2 de novo."""
    zips, destino = pastas
    criar_zip(zips / "t.zip", {ANO + "VID_1.mp4": mp4(1)})
    inventario.verificar(zips, destino)
    conferencia.conferir(destino)
    con = sqlite3.connect(manifesto.caminho(destino))
    con.execute("UPDATE conteudos SET validacao = 'corrompido', motivo = 'falso defeito'")
    con.commit()
    con.close()

    resultado = conferencia.conferir(destino)

    assert _estados(destino)[ANO + "VID_1.mp4"][:2] == ("copiar", None)
    assert dict(resultado.situacoes) == {"copiar": 1}
