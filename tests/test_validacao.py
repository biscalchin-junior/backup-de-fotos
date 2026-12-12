"""Etapa 3: validação do conteúdo (docs/roteiro-mvp.md). Arquivos sintéticos, criados aqui."""

from __future__ import annotations

import struct
import zlib

import pytest
from conftest import caixa, dng, heic, jpeg, mp4, png

from backup_fotos import validacao
from backup_fotos.validacao import CORROMPIDO, NAO_TESTADO, OK


def _situacao(dados: bytes, formato: str | None = None) -> str:
    return validacao.validar_foto(dados, formato)[0]


def test_fotos_inteiras_passam():
    assert validacao.validar_foto(jpeg(), "jpeg") == (OK, None, "pillow")
    assert _situacao(png(), "png") == OK
    assert validacao.validar_foto(heic(), "heic") == (OK, None, "pillow")
    assert validacao.validar_foto(dng(), "dng") == (OK, None, "estrutura")


def test_jpeg_cortado_e_detectado():
    dados = jpeg(tamanho=(320, 240))
    situacao, motivo, _ = validacao.validar_foto(dados[: len(dados) // 2], "jpeg")
    assert situacao == CORROMPIDO
    assert "cortada" in motivo
    # falta só o marcador de fim (FF D9)
    assert _situacao(dados[:-2], "jpeg") == CORROMPIDO


def test_jpeg_com_video_depois_do_fim_passa():
    """Foto com movimento do Pixel/Samsung: o vídeo vem grudado depois do fim do JPEG."""
    assert _situacao(jpeg() + mp4(), "jpeg") == OK


def test_estrutura_sozinha_acha_o_jpeg_cortado(monkeypatch):
    monkeypatch.setattr(validacao, "Image", None)  # sem Pillow
    dados = jpeg(tamanho=(320, 240))
    assert validacao.validar_foto(dados, "jpeg") == (OK, None, "estrutura")
    situacao, motivo, como = validacao.validar_foto(dados[:-2], "jpeg")
    assert (situacao, como) == (CORROMPIDO, "estrutura")
    assert motivo == "foto cortada: falta o fim do JPEG"


@pytest.mark.parametrize(
    ("dados", "trecho"),
    [
        (b"", "vazio"),
        (b"\x00" * 4096, "zerado"),
        (b"<html>pagina de erro</html>", "não é JPEG"),
    ],
)
def test_arquivo_vazio_ou_falso(dados, trecho):
    situacao, motivo, _ = validacao.validar_foto(dados, "jpeg")
    assert situacao == CORROMPIDO
    assert trecho in motivo


def test_formato_vem_do_conteudo_e_nao_da_extensao():
    # `.heic` que na verdade é JPEG (o Google às vezes converte): não é defeito
    assert _situacao(jpeg(), "heic") == OK
    assert _situacao(heic(), "jpeg") == OK


def test_formato_desconhecido_nao_e_acusado():
    assert _situacao(b"RIFF\x10\x00\x00\x00AVI LIST" + b"\x00" * 64, "avi") == NAO_TESTADO
    assert _situacao(b"BM" + b"\x01" * 64, "bmp") == NAO_TESTADO


def test_png_cortado_ou_com_crc_errado():
    dados = png()
    assert "cortada" in validacao.validar_foto(dados[:-20], "png")[1]
    # troca um byte dentro do bloco IHDR sem acertar o CRC
    estragado = dados[:16] + bytes([dados[16] ^ 0xFF]) + dados[17:]
    situacao, motivo, _ = validacao.validar_foto(estragado, "png")
    assert situacao == CORROMPIDO
    assert "CRC errado" in motivo


def test_heic_cortado():
    dados = heic()
    situacao, motivo, _ = validacao.validar_foto(dados[: len(dados) // 2], "heic")
    assert situacao == CORROMPIDO
    assert "cortado" in motivo


def test_dng_com_parte_da_imagem_fora_do_arquivo():
    situacao, motivo, como = validacao.validar_foto(dng(faltando=30), "dng")
    assert (situacao, como) == (CORROMPIDO, "estrutura")
    assert "fora do arquivo" in motivo


def test_gif():
    gif = b"GIF89a" + b"\x01" * 40 + b";"
    assert _situacao(gif, "gif") != CORROMPIDO
    assert _situacao(gif[:-1], "gif") == CORROMPIDO


def _em_fluxo(dados: bytes, pedaco: int) -> validacao.Resultado:
    fluxo = validacao.ConferenciaEmFluxo(dados[: validacao.BYTES_INICIO])
    for i in range(0, len(dados), pedaco):
        fluxo.alimentar(dados[i : i + pedaco])
    return fluxo.fim(len(dados))


@pytest.mark.parametrize("pedaco", [1, 3, 7, 64, 1 << 20])
def test_video_em_fluxo_qualquer_tamanho_de_bloco(pedaco):
    assert _em_fluxo(mp4(), pedaco) == (OK, None, "estrutura")
    situacao, motivo, _ = _em_fluxo(mp4()[:-100], pedaco)
    assert situacao == CORROMPIDO
    assert motivo == "arquivo cortado: faltam 100 bytes no fim"


def test_video_sem_indice_moov():
    situacao, motivo, _ = _em_fluxo(mp4(moov=False), 4096)
    assert situacao == CORROMPIDO
    assert "moov" in motivo


def test_video_com_caixa_de_64_bits_e_caixa_ate_o_fim():
    corpo = b"\x00" * 50
    grande = struct.pack(">I4sQ", 1, b"mdat", 16 + len(corpo)) + corpo
    dados = caixa(b"ftyp", b"isom\x00\x00\x00\x00") + caixa(b"moov", b"") + grande
    assert _em_fluxo(dados, 5)[0] == OK
    ate_o_fim = caixa(b"ftyp", b"isom\x00\x00\x00\x00") + caixa(b"moov", b"")
    ate_o_fim += struct.pack(">I4s", 0, b"mdat") + b"\x01" * 30
    assert _em_fluxo(ate_o_fim, 4)[0] == OK


# F-07: sobras reais vistas no Takeout (bytes depois das caixas, que não são caixa)
_RODAPE_SAMSUNG = (
    b"\x00\x00\x01\x0a\x0e\x00\x00\x00" + b"\x00" * 24 + b"SEFH" + b"\x01" * 40 + b"SEFT"
)
_SOBRA_WHATSAPP = b"\xf0\x30\x00\x00\x00\x00\x00I" + b"\x00" * 50
_SOBRA_64_BITS = b"\x00\x00\x00\x01\x00\x00\x00\x00" + b"\x37" * 8 + b"\x00" * 9
_SOBRA_DE_Z = b"Z" * 300  # vira uma "caixa ZZZZ" de 1,5 GB que passa do fim
_SOBRA_DE_ESPACOS = b" " * 10 + b"\x00\x18\xff\xff\x00\x00\x00)avcC"
_TAMANHO_INVALIDO = b"\x00\x00\x00\x03abcd" + b"\x00" * 20


@pytest.mark.parametrize(
    "sobra",
    [
        _RODAPE_SAMSUNG,
        _SOBRA_WHATSAPP,
        _SOBRA_64_BITS,
        _SOBRA_DE_Z,
        _SOBRA_DE_ESPACOS,
        _TAMANHO_INVALIDO,
        b"\x00" * 3,
    ],
)
@pytest.mark.parametrize("pedaco", [1, 5, 1 << 20])
@pytest.mark.parametrize("moov_no_fim", [False, True])
def test_video_inteiro_com_sobra_no_fim_passa(sobra, pedaco, moov_no_fim):
    """Rodapé `SEFT` do Samsung e sobra do WhatsApp não são defeito: o vídeo está inteiro."""
    assert _em_fluxo(mp4(moov_no_fim=moov_no_fim) + sobra, pedaco) == (OK, None, "estrutura")


def test_sobra_no_lugar_de_parte_do_video_e_defeito():
    """Bytes sem formato antes de chegar o `mdat` (ou o `moov`): parte do vídeo não está lá."""
    sem_dados = caixa(b"ftyp", b"mp42\x00\x00\x00\x00") + caixa(b"moov", b"") + _SOBRA_WHATSAPP
    situacao, motivo, _ = _em_fluxo(sem_dados, 7)
    assert situacao == CORROMPIDO
    assert motivo.startswith("estrutura danificada")
    assert "falta mdat" in motivo
    sem_indice = caixa(b"ftyp", b"mp42\x00\x00\x00\x00") + caixa(b"mdat", b"x" * 40)
    assert "falta moov" in _em_fluxo(sem_indice + _RODAPE_SAMSUNG, 7)[1]


def test_video_cortado_com_caixa_de_verdade_continua_acusado():
    """Índice ou dados que passam do fim são corte, mesmo com outra cópia deles antes."""
    situacao, motivo, _ = _em_fluxo(mp4(moov_no_fim=True)[:-30], 64)
    assert situacao == CORROMPIDO
    assert motivo == "arquivo cortado: faltam 30 bytes no fim"
    segundo_mdat = mp4() + caixa(b"mdat", b"x" * 100)
    assert _em_fluxo(segundo_mdat[:-10], 64)[1] == "arquivo cortado: faltam 10 bytes no fim"
    # sobra com cara de caixa antes de chegar o vídeo inteiro também é corte
    so_indice = caixa(b"ftyp", b"mp42\x00\x00\x00\x00") + caixa(b"moov", b"") + _SOBRA_DE_Z
    assert _em_fluxo(so_indice, 64)[1].startswith("arquivo cortado")
    tamanho_ruim = caixa(b"ftyp", b"mp42\x00\x00\x00\x00") + _TAMANHO_INVALIDO
    assert _em_fluxo(tamanho_ruim, 64)[1] == "estrutura danificada (caixa com tamanho inválido)"


def test_heic_com_sobra_no_fim_passa():
    assert _situacao(heic() + _RODAPE_SAMSUNG, "heic") == OK


def test_video_de_formato_sem_verificador():
    dados = b"\x1a\x45\xdf\xa3" + b"\x00" * 100  # MKV
    assert _em_fluxo(dados, 10)[0] == NAO_TESTADO


def test_crc_do_png_sintetico_confere():
    """Garante que o PNG dos testes é válido (base dos testes acima)."""
    dados = png()
    tamanho = struct.unpack(">I", dados[8:12])[0]
    assert (
        zlib.crc32(dados[12 : 16 + tamanho])
        == struct.unpack(">I", dados[16 + tamanho : 20 + tamanho])[0]
    )
