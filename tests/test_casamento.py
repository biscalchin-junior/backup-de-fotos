"""Etapa 2: casamento mídia ↔ JSON (docs/roteiro-mvp.md, "Achados no Takeout real").

Todos os arquivos são sintéticos; os nomes imitam os padrões vistos no Takeout real.
"""

from __future__ import annotations

import sqlite3

import pytest
from conftest import FOTO_A, FOTO_B, criar_zip

from backup_fotos import casamento, inventario, manifesto

ANO = "Takeout/Google Fotos/Fotos de 2019/"
MP4 = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 40 + b"VIDEO-SINTETICO"
HEIC = b"\x00\x00\x00\x18ftypheic" + b"\x00" * 40 + b"HEIC-SINTETICO"
JSON = b'{"photoTakenTime": {"timestamp": "1569160129"}}'


def _foto(n: int) -> bytes:
    return b"\xff\xd8\xff\xe0" + f"FOTO-{n:04d}".encode() * 10 + b"\xff\xd9"


def _casamentos(destino) -> dict[str, tuple[str | None, str | None, str | None]]:
    """{caminho no zip: (tipo, nome do JSON casado, regra)}."""
    con = sqlite3.connect(manifesto.caminho(destino))
    try:
        linhas = con.execute(
            "SELECT a.caminho, a.tipo, j.caminho, a.casamento"
            " FROM arquivos a LEFT JOIN arquivos j ON j.id = a.json_id"
        ).fetchall()
    finally:
        con.close()
    return {
        caminho: (tipo, json.rsplit("/", 1)[-1] if json else None, regra)
        for caminho, tipo, json, regra in linhas
    }


def test_nome_do_json_respeita_o_limite_de_51_caracteres():
    nomes = [nome for nome, _ in casamento.nomes_de_json("VID_20220911_225827_1.mp4")]
    assert nomes[0] == "VID_20220911_225827_1.mp4.supplemental-metadat.json"
    assert len(nomes[0]) == 51
    assert "VID_20220911_225827_1.mp4.json" in nomes  # formato antigo
    numerado = casamento.nomes_de_json("IMG_0001(1).jpg")
    assert ("IMG_0001.jpg.supplemental-metadata(1).json", "numerado") in numerado
    editado = casamento.nomes_de_json("IMG_0001-editada.jpg")
    assert ("IMG_0001.jpg.supplemental-metadata.json", "editado") in editado


@pytest.mark.parametrize(
    ("midia", "json"),
    [
        ("IMG_0001.jpg", "IMG_0001.jpg.supplemental-metadata.json"),
        ("VID_20220911_225827_1.mp4", "VID_20220911_225827_1.mp4.supplemental-metadat.json"),
        (
            "IMG_20190922_154849_1234567890123.jpg",
            "IMG_20190922_154849_1234567890123.jpg.suppleme.json",
        ),
        (
            "Screenshot_20190922_154849_Instagram1234.jpg",
            "Screenshot_20190922_154849_Instagram1234.jpg.s.json",
        ),
        (
            "Screenshot_2021-12-31-00-41-25-112_com.google.jpg",
            "Screenshot_2021-12-31-00-41-25-112_com.google..json",
        ),
        (
            "Screenshot_2021-07-03-11-04-06-735_com.android.chrome.jpg",
            "Screenshot_2021-07-03-11-04-06-735_com.android.json",
        ),
        ("IMG_0001.jpg", "IMG_0001.jpg.json"),  # formato antigo
        ("IMG_0002.HEIC", "IMG_0002.HEIC.supplemental-metadata.json"),
    ],
)
def test_cortes_do_nome_do_json(pastas, midia, json):
    zips, destino = pastas
    conteudo = {".HEIC": HEIC, ".mp4": MP4}.get(midia[midia.rfind(".") :], FOTO_A)
    criar_zip(zips / "takeout.zip", {ANO + midia: conteudo, ANO + json: JSON})

    resultado = inventario.verificar(zips, destino)

    assert _casamentos(destino)[ANO + midia][1:] == (json, "nome")
    assert resultado.casamento.orfaos == 0
    assert resultado.casamento.com_json == 1


def test_repetidas_editadas_movimento_e_espaco_no_nome(pastas):
    zips, destino = pastas
    criar_zip(
        zips / "takeout.zip",
        {
            # (n) vai antes do .json, também quando o nome foi cortado
            ANO + "IMG_0001.jpg": _foto(1),
            ANO + "IMG_0001.jpg.supplemental-metadata.json": JSON,
            ANO + "IMG_0001(1).jpg": _foto(2),
            ANO + "IMG_0001.jpg.supplemental-metadata(1).json": JSON,
            ANO + "Screenshot_2022-08-08-14-27-44-162_br.com.inter(1).jpg": _foto(3),
            ANO + "Screenshot_2022-08-08-14-27-44-162_br.com.inte(1).json": JSON,
            # " (2)" com espaço faz parte do nome original: tem o próprio JSON
            ANO + "20190922_154849.jpg": _foto(4),
            ANO + "20190922_154849.jpg.supplemental-metadata.json": JSON,
            ANO + "20190922_154849 (2).jpg": _foto(5),
            ANO + "20190922_154849 (2).jpg.supplemental-metadata.json": JSON,
            # versão editada usa o JSON da original
            ANO + "IMG_20210523_071353.jpg": _foto(6),
            ANO + "IMG_20210523_071353-editada.jpg": _foto(7),
            ANO + "IMG_20210523_071353.jpg.supplemental-metadata.json": JSON,
            # foto com movimento: o vídeo sem JSON usa o da foto
            ANO + "PXL_20190922_154849.jpg": _foto(8),
            ANO + "PXL_20190922_154849.mp4": MP4,
            ANO + "PXL_20190922_154849.jpg.supplemental-metadata.json": JSON,
        },
    )

    resultado = inventario.verificar(zips, destino)

    casados = _casamentos(destino)
    assert casados[ANO + "IMG_0001(1).jpg"][1:] == (
        "IMG_0001.jpg.supplemental-metadata(1).json",
        "numerado",
    )
    assert casados[ANO + "Screenshot_2022-08-08-14-27-44-162_br.com.inter(1).jpg"][1:] == (
        "Screenshot_2022-08-08-14-27-44-162_br.com.inte(1).json",
        "numerado",
    )
    assert casados[ANO + "20190922_154849 (2).jpg"][1:] == (
        "20190922_154849 (2).jpg.supplemental-metadata.json",
        "nome",
    )
    assert casados[ANO + "IMG_20210523_071353-editada.jpg"][1:] == (
        "IMG_20210523_071353.jpg.supplemental-metadata.json",
        "editado",
    )
    assert casados[ANO + "PXL_20190922_154849.mp4"] == (
        "video",
        "PXL_20190922_154849.jpg.supplemental-metadata.json",
        "mesmo_nome",
    )
    c = resultado.casamento
    assert (c.fotos, c.videos, c.orfaos) == (8, 1, 0)
    assert c.com_json == 9
    assert c.por_regra == {"nome": 5, "numerado": 2, "editado": 1, "mesmo_nome": 1}


def test_arquivo_sem_extensao_tem_o_tipo_pelo_conteudo(pastas):
    zips, destino = pastas
    criar_zip(
        zips / "takeout.zip",
        {
            ANO + "20251011_123426": MP4,
            ANO + "20251011_123426.supplemental-metadata.json": JSON,
            ANO + "20251011_123430": FOTO_A,
            ANO + "LEIA-ME": b"texto qualquer",
        },
    )

    inventario.verificar(zips, destino)

    con = sqlite3.connect(manifesto.caminho(destino))
    tipos = dict(
        ((c, (t, f)) for c, t, f in con.execute("SELECT caminho, tipo, formato FROM arquivos"))
    )
    con.close()
    assert tipos[ANO + "20251011_123426"] == ("video", "mp4")
    assert tipos[ANO + "20251011_123430"] == ("foto", "jpeg")
    assert tipos[ANO + "LEIA-ME"] == ("outro", None)
    assert _casamentos(destino)[ANO + "20251011_123426"][2] == "nome"


@pytest.mark.parametrize(
    ("inicio", "esperado"),
    [
        (b"\x89PNG\r\n\x1a\n", ("foto", "png")),
        (b"GIF89a", ("foto", "gif")),
        (b"RIFF\x00\x00\x00\x00WEBPVP8 ", ("foto", "webp")),
        (b"II*\x00", ("foto", "tiff")),
        (b"\x00\x00\x00\x18ftypqt  ", ("video", "mov")),
        (b"\x00\x00\x00\x18ftypmif1", ("foto", "heic")),
        (b"\x00\x00\x00\x18ftyp3gp4", ("video", "3gp")),
        (b"\x00\x00\x00\x18ftypisom", ("video", "mp4")),
        (b"\x1a\x45\xdf\xa3", ("video", "mkv")),
        (b"BM\x00\x00", ("outro", None)),
        (b"", ("outro", None)),
    ],
)
def test_tipo_pelo_conteudo(inicio, esperado):
    assert casamento.tipo_pelo_conteudo(inicio) == esperado


def test_foto_e_json_em_partes_diferentes_do_takeout(pastas):
    zips, destino = pastas
    criar_zip(zips / "takeout-001.zip", {ANO + "IMG_0001.jpg": FOTO_A})
    criar_zip(zips / "takeout-002.zip", {ANO + "IMG_0001.jpg.supplemental-metadata.json": JSON})

    resultado = inventario.verificar(zips, destino)

    assert _casamentos(destino)[ANO + "IMG_0001.jpg"][2] == "nome"
    assert resultado.casamento.orfaos == 0


def test_json_orfao_conta_como_sinal_de_parte_faltando(pastas):
    zips, destino = pastas
    criar_zip(
        zips / "takeout.zip",
        {
            ANO + "IMG_0001.jpg": FOTO_A,
            ANO + "IMG_0001.jpg.supplemental-metadata.json": JSON,
            ANO + "IMG_0099.jpg.supplemental-metadata.json": JSON,  # a foto ficou noutra parte
            ANO + "IMG_0098.jpg.supplemental-metadata.json": JSON,
            "Takeout/Google Fotos/Viagem/metadados.json": b'{"title": "Viagem"}',
            "Takeout/Google Fotos/Viagem/coment�rios_no_�lbum_compartilhado.json": b"[]",
        },
    )

    resultado = inventario.verificar(zips, destino)

    c = resultado.casamento
    assert c.orfaos == 2
    assert c.pastas_orfaos == [("Takeout/Google Fotos/Fotos de 2019", 2)]
    casados = _casamentos(destino)
    assert casados["Takeout/Google Fotos/Viagem/metadados.json"][0] == "json_album"
    resumo = "\n".join(inventario.formatar_resumo(resultado))
    assert "2 JSON sem a foto ou o vídeo correspondente: pode faltar uma parte" in resumo


def test_mesma_foto_em_outra_pasta_empresta_o_json(pastas):
    zips, destino = pastas
    criar_zip(
        zips / "takeout.zip",
        {
            ANO + "IMG_0001.jpg": FOTO_A,  # o JSON desta cópia não veio
            "Takeout/Google Fotos/Viagem/IMG_0001.jpg": FOTO_A,
            "Takeout/Google Fotos/Viagem/IMG_0001.jpg.supplemental-metadata.json": JSON,
            ANO + "IMG_0002.jpg": FOTO_B,  # sem JSON em lugar nenhum
        },
    )

    resultado = inventario.verificar(zips, destino)

    casados = _casamentos(destino)
    assert casados[ANO + "IMG_0001.jpg"][1:] == (
        "IMG_0001.jpg.supplemental-metadata.json",
        "mesmo_conteudo",
    )
    assert casados[ANO + "IMG_0002.jpg"][1:] == (None, None)
    assert resultado.casamento.sem_json_takeout == 1
    assert resultado.casamento.orfaos == 0


def test_zip_de_album_e_pasta_solta(pastas, tmp_path):
    zips, destino = pastas
    criar_zip(zips / "3 Anos-3-001.zip", {"3 Anos/IMG_0001.jpg": FOTO_A})
    solta = tmp_path / "sitio"
    solta.mkdir()
    (solta / "IMG_0002.jpg").write_bytes(FOTO_B)
    (solta / "IMG_0003.jpg").write_bytes(_foto(3))
    (solta / "IMG_0003.jpg.json").write_bytes(JSON)
    (solta / "digikam4.db").write_bytes(b"SQLite format 3\x00")

    resultado = inventario.verificar(zips, destino, [solta])

    c = resultado.casamento
    assert (c.fotos, c.outros, c.com_json) == (3, 1, 1)
    assert c.sem_json_fora == 2
    assert c.sem_json_takeout == 0
    assert _casamentos(destino)["IMG_0003.jpg"][1:] == ("IMG_0003.jpg.json", "nome")


def test_zip_repetido_nao_entra_no_casamento(pastas):
    zips, destino = pastas
    arquivos = {ANO + "IMG_0001.jpg": FOTO_A, ANO + "IMG_0001.jpg.supplemental-metadata.json": JSON}
    criar_zip(zips / "takeout (1).zip", arquivos)
    criar_zip(zips / "takeout (2).zip", arquivos)

    resultado = inventario.verificar(zips, destino)

    assert (resultado.casamento.fotos, resultado.casamento.orfaos) == (1, 0)


def test_segunda_execucao_da_o_mesmo_casamento(pastas):
    zips, destino = pastas
    criar_zip(
        zips / "takeout.zip",
        {ANO + "IMG_0001.jpg": FOTO_A, ANO + "IMG_0001.jpg.supplemental-metadata.json": JSON},
    )
    primeira = inventario.verificar(zips, destino)
    antes = _casamentos(destino)

    segunda = inventario.verificar(zips, destino)

    assert _casamentos(destino) == antes
    assert segunda.casamento == primeira.casamento
    assert inventario.ultimo_resultado(destino).casamento == primeira.casamento


def test_manifesto_do_schema_1_e_migrado_sem_perder_dados(tmp_path):
    destino = tmp_path / "biblioteca"
    arquivo = manifesto.caminho(destino)
    arquivo.parent.mkdir(parents=True)
    con = sqlite3.connect(arquivo)
    con.executescript(
        "CREATE TABLE meta (chave TEXT PRIMARY KEY, valor TEXT);"
        "INSERT INTO meta VALUES ('versao_schema', '1');"
        "CREATE TABLE fontes (id INTEGER PRIMARY KEY, caminho TEXT NOT NULL UNIQUE,"
        " tipo TEXT NOT NULL, ordem INTEGER, tamanho INTEGER, mtime_ns INTEGER, impressao TEXT,"
        " situacao TEXT, repetido_de INTEGER, arquivos INTEGER, corrompidos INTEGER,"
        " bytes INTEGER, erro TEXT, verificado_em TEXT, rodada TEXT);"
        "CREATE TABLE arquivos (id INTEGER PRIMARY KEY, fonte_id INTEGER NOT NULL,"
        " caminho TEXT NOT NULL, tamanho INTEGER, crc INTEGER, sha256 TEXT, integridade TEXT,"
        " erro TEXT);"
        "INSERT INTO fontes (id, caminho, tipo, situacao, rodada)"
        " VALUES (1, 'x.zip', 'zip_takeout', 'integro', '2026-12-09');"
        "INSERT INTO arquivos (fonte_id, caminho, integridade) VALUES (1, 'a.jpg', 'ok');"
    )
    con.commit()
    con.close()

    con = manifesto.abrir(destino)
    try:
        versao = con.execute("SELECT valor FROM meta WHERE chave = 'versao_schema'").fetchone()
        colunas = {linha[1] for linha in con.execute("PRAGMA table_info(arquivos)")}
        linhas = con.execute("SELECT caminho, integridade, tipo FROM arquivos").fetchall()
        assert casamento.resumo(con, "2026-12-09") is None  # ainda não casado
    finally:
        con.close()
    assert versao == (str(manifesto.VERSAO_SCHEMA),)
    assert {"tipo", "formato", "json_id", "casamento", "situacao", "duplicata_de"} <= colunas
    assert linhas == [("a.jpg", "ok", None)]
    assert inventario.ultimo_resultado(destino).casamento is None
