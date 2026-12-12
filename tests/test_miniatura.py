import io

import pytest
from PIL import Image

from backup_fotos import datas, duplicados, janela_revisao, manifesto, validacao


@pytest.fixture
def limite_baixo(monkeypatch):
    """Faz uma foto pequena passar do limite do Pillow, sem criar uma de 200 MP."""
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 1000)
    yield
    assert Image.MAX_IMAGE_PIXELS == 1000  # o limite volta como estava


def _jpeg() -> bytes:
    exif = Image.Exif()
    exif.get_ifd(0x8769)[0x9003] = "2024:12:05 10:30:34"
    saida = io.BytesIO()
    Image.new("RGB", (400, 300), "red").save(saida, "JPEG", exif=exif)
    return saida.getvalue()


def test_foto_acima_do_limite_do_pillow_tem_miniatura(tmp_path, limite_baixo):
    foto = tmp_path / "grande.jpg"
    foto.write_bytes(_jpeg())

    assert janela_revisao.miniatura(foto).size == (220, 165)


def test_foto_acima_do_limite_tem_data_impressao_e_conferencia(limite_baixo):
    dados = _jpeg()

    assert datas.data_do_exif(dados).year == 2024
    assert duplicados._impressao_visual(io.BytesIO(dados))[1:3] == (400, 300)
    assert validacao._decodificar(dados, "jpeg") == (validacao.OK, None, "pillow")


def test_migracao_manda_reler_o_que_nao_abriu(tmp_path):
    con = manifesto.abrir(tmp_path)
    con.executemany(
        "INSERT INTO dup_impressoes (caminho, tamanho, mtime_ns, sha256, visual, data, lido_em)"
        " VALUES (?, 1, 1, 'abc', ?, ?, '')",
        [("falhou", "", ""), ("lido", "ff", "2024-01-01 00:00:00")],
    )
    con.execute("UPDATE meta SET valor = '10' WHERE chave = 'versao_schema'")
    con.commit()
    con.close()

    con = manifesto.abrir(tmp_path)
    try:
        linhas = con.execute(
            "SELECT caminho, sha256, visual, data FROM dup_impressoes ORDER BY caminho"
        ).fetchall()
    finally:
        con.close()
    assert [tuple(linha) for linha in linhas] == [
        ("falhou", "abc", None, None),
        ("lido", "abc", "ff", "2024-01-01 00:00:00"),
    ]
