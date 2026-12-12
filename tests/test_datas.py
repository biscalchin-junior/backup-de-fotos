"""Etapa 5 do roteiro: data de captura (EXIF → JSON → vídeo → nome → sem data) e fuso horário."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone

import pytest
from conftest import caixa, heic, jpeg, mp4, mvhd

from backup_fotos import datas

BRASILIA = timezone(timedelta(hours=-3))
CUIABA = timezone(timedelta(hours=-4))
DE_1970_A_1904 = 2_082_844_800  # segundos entre 1904-01-01 e 1970-01-01 (base do MP4)
INSTANTE = 1569160129  # 2019-09-22 13:48:49 UTC


def test_exif_da_foto():
    foto = jpeg(1, data="2019:09:22 15:48:49")

    assert datas.data_do_exif(foto) == datetime(2019, 9, 22, 15, 48, 49)
    # só o começo do arquivo basta (o EXIF do JPEG fica no início)
    assert datas.data_do_exif(foto[:1024], inteiro=False) == datetime(2019, 9, 22, 15, 48, 49)


def test_exif_digitized_quando_falta_o_original():
    import io

    from conftest import exif
    from PIL import Image

    saida = io.BytesIO()
    Image.new("RGB", (8, 8)).save(saida, "JPEG", exif=exif("2018:01:02 03:04:05", tag=36868))
    assert datas.data_do_exif(saida.getvalue()) == datetime(2018, 1, 2, 3, 4, 5)


def test_exif_do_heic():
    assert datas.data_do_exif(heic(1, data="2021:12:25 08:00:00")) == datetime(2021, 12, 25, 8)


@pytest.mark.parametrize("texto", ["0000:00:00 00:00:00", "1970:01:01 00:00:00", "lixo", "    "])
def test_exif_com_relogio_zerado_ou_invalido_e_descartado(texto):
    assert datas.data_do_exif(jpeg(1, data=texto)) is None


def test_foto_sem_exif_e_comeco_curto_demais():
    assert datas.data_do_exif(jpeg(1)) is None
    with pytest.raises(datas.FaltaDados):
        datas.data_do_exif(jpeg(1, data="2019:09:22 15:48:49")[:100], inteiro=False)
    assert datas.data_do_exif(b"nao e foto") is None


def test_json_do_google_vem_em_utc():
    conteudo = f'{{"photoTakenTime": {{"timestamp": "{INSTANTE}"}}}}'.encode()

    data = datas.data_do_json(conteudo)

    assert data == datetime(2019, 9, 22, 13, 48, 49, tzinfo=UTC)
    assert datas.local(data, BRASILIA) == datetime(2019, 9, 22, 10, 48, 49)
    assert datas.local(data, CUIABA) == datetime(2019, 9, 22, 9, 48, 49)


def test_fuso_muda_o_dia_perto_da_meia_noite():
    # 02:00 de 1º de janeiro em UTC ainda é 31 de dezembro no Brasil
    conteudo = b'{"photoTakenTime": {"timestamp": "1577844000"}}'

    data = datas.local(datas.data_do_json(conteudo), BRASILIA)

    assert data == datetime(2019, 12, 31, 23, 0, 0)


@pytest.mark.parametrize(
    "conteudo",
    [
        b'{"photoTakenTime": {"timestamp": "0"}}',
        b'{"title": "IMG.jpg"}',
        b"{json quebrado",
        b'{"photoTakenTime": {"timestamp": "abc"}}',
        b"\xff\xfe",
    ],
)
def test_json_sem_data(conteudo):
    assert datas.data_do_json(conteudo) is None


def test_data_sem_fuso_fica_como_esta():
    exif_local = datetime(2019, 9, 22, 15, 48, 49)
    assert datas.local(exif_local, BRASILIA) == exif_local
    assert datas.local(None) is None


def test_video_mvhd_versao_0_e_1():
    data = datas.data_do_video(mp4(1, criado=INSTANTE + DE_1970_A_1904))
    assert data == datetime(2019, 9, 22, 13, 48, 49, tzinfo=UTC)

    versao1 = caixa(b"ftyp", b"isom" + b"\x00" * 8) + caixa(
        b"moov", mvhd(INSTANTE + DE_1970_A_1904, versao=1)
    )
    assert datas.data_do_video(versao1) == data


def test_video_sem_data_ou_com_indice_no_fim():
    assert datas.data_do_video(mp4(1)) is None  # data zerada
    assert (
        datas.data_do_video(mp4(1, criado=INSTANTE + DE_1970_A_1904, moov_no_fim=True)[:200])
        is None
    )
    assert datas.data_do_video(b"") is None


@pytest.mark.parametrize(
    ("nome", "esperado"),
    [
        ("IMG_20190922_154849.jpg", datetime(2019, 9, 22, 15, 48, 49)),
        ("20190922_154849 (2).jpg", datetime(2019, 9, 22, 15, 48, 49)),
        ("Screenshot_20190922-154849.png", datetime(2019, 9, 22, 15, 48, 49)),
        ("Screenshot_2019-09-22-15-48-49-123_com.whatsapp.jpg", datetime(2019, 9, 22, 15, 48, 49)),
        ("Screenshot from 2019-09-22 15-48-49.png", datetime(2019, 9, 22, 15, 48, 49)),
        ("VID_20190922_154849.mp4", datetime(2019, 9, 22, 15, 48, 49)),
        ("IMG-20190922-WA0001.jpg", datetime(2019, 9, 22)),
        ("PXL_20230101_123456789.jpg", datetime(2023, 1, 1)),
        ("2019-09-22.jpg", datetime(2019, 9, 22)),
    ],
)
def test_data_no_nome(nome, esperado):
    assert datas.data_do_nome(nome) == esperado


@pytest.mark.parametrize(
    "nome", ["IMG_1234.jpg", "20191332_000000.jpg", "foto 1569160129.jpg", "18000101.jpg", ""]
)
def test_nome_sem_data(nome):
    assert datas.data_do_nome(nome) is None


def test_data_impossivel_ou_no_futuro_e_descartada():
    assert datas.plausivel(datetime(1989, 12, 31)) is None
    assert datas.plausivel(datetime.now() + timedelta(days=3)) is None
    assert datas.plausivel(datetime(2019, 1, 1, 1, 1, 1, 500)) == datetime(2019, 1, 1, 1, 1, 1)


def test_ordem_de_prioridade():
    exif = datetime(2019, 1, 1, 10)
    json_ = datetime(2019, 1, 1, 11)
    video = datetime(2019, 1, 1, 12)
    nome = "IMG_20190101_130000.jpg"

    assert datas.escolher(exif, datas.EXIF, json_, nome) == (exif, datas.EXIF)
    assert datas.escolher(None, None, json_, nome) == (json_, datas.JSON)
    assert datas.escolher(video, datas.VIDEO, json_, nome) == (json_, datas.JSON)
    assert datas.escolher(video, datas.VIDEO, None, nome) == (video, datas.VIDEO)
    assert datas.escolher(None, None, None, nome) == (datetime(2019, 1, 1, 13), datas.NOME)
    assert datas.escolher(None, None, None, "IMG_1.jpg") == (None, datas.SEM_DATA)


def test_data_de_modificacao_usa_o_fuso():
    data = datetime(2019, 9, 22, 10, 48, 49)
    assert datas.para_timestamp(data, BRASILIA) == INSTANTE
