"""Takeouts sintéticos criados no próprio teste (nunca fotos reais do usuário)."""

from __future__ import annotations

import io
import shutil
import struct
import tempfile
import zipfile
from pathlib import Path

import pytest

FOTO_A = b"\xff\xd8\xff\xe0" + b"FOTO-A-CONTEUDO-SINTETICO" * 40 + b"\xff\xd9"
FOTO_B = b"\xff\xd8\xff\xe0" + b"FOTO-B-CONTEUDO-SINTETICO" * 40 + b"\xff\xd9"
JSON_A = b'{"title": "IMG_0001.jpg", "photoTakenTime": {"timestamp": "1420070400"}}'


def criar_zip(
    caminho: Path, arquivos: dict[str, bytes], metodo: int = zipfile.ZIP_DEFLATED
) -> Path:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(caminho, "w", compression=metodo) as zf:
        for nome, conteudo in arquivos.items():
            zf.writestr(nome, conteudo)
    return caminho


def takeout_padrao() -> dict[str, bytes]:
    return {
        "Takeout/Google Fotos/Fotos de 2015/IMG_0001.jpg": FOTO_A,
        "Takeout/Google Fotos/Fotos de 2015/IMG_0001.jpg.supplemental-metadata.json": JSON_A,
        "Takeout/Google Fotos/f�rias praia/IMG_0002.jpg": FOTO_B,
    }


@pytest.fixture
def pastas(tmp_path: Path) -> tuple[Path, Path]:
    """(pasta dos zips, destino da biblioteca)."""
    zips = tmp_path / "zips"
    zips.mkdir()
    return zips, tmp_path / "biblioteca"


@pytest.fixture
def base_curta():
    """Pasta temporária de caminho curto, apagada no fim do teste.

    A quarentena imita o caminho inteiro do original: com o `tmp_path` do pytest (longo), o
    caminho na quarentena passaria de 260 caracteres.
    """
    base = Path(tempfile.mkdtemp(prefix="bf-")).resolve()
    yield base
    shutil.rmtree(base, ignore_errors=True)


@pytest.fixture
def quarentena_de_teste(base_curta, monkeypatch) -> Path:
    """A quarentena vai para dentro da pasta do teste (nunca para a raiz do disco de verdade)."""
    from backup_fotos import quarentena

    raiz = base_curta / "q" / quarentena.NOME
    monkeypatch.setattr(quarentena, "raiz", lambda caminho: raiz)
    return raiz


# ---------- fotos e vídeos de verdade, pequenos, para a conferência do conteúdo (passo 2) ---------


def exif(data: str | None, tag: int = 36867) -> bytes:
    """EXIF com a data (`AAAA:MM:DD HH:MM:SS`) em DateTimeOriginal (ou outra `tag` do IFD Exif)."""
    from PIL import Image

    dados = Image.Exif()
    if data is not None:
        dados.get_ifd(0x8769)[tag] = data
    return dados.tobytes()


def jpeg(n: int = 0, tamanho: tuple[int, int] = (64, 48), data: str | None = None) -> bytes:
    """JPEG válido; cada `n` dá um conteúdo diferente; `data` vai no EXIF."""
    from PIL import Image

    saida = io.BytesIO()
    extra = {"exif": exif(data)} if data else {}
    Image.new("RGB", tamanho, (n * 37 % 256, n * 91 % 256, 50)).save(
        saida, "JPEG", quality=90, **extra
    )
    return saida.getvalue()


def png(n: int = 0) -> bytes:
    from PIL import Image

    saida = io.BytesIO()
    Image.new("RGB", (32, 24), (n * 37 % 256, 10, 200)).save(saida, "PNG")
    return saida.getvalue()


def heic(n: int = 0, data: str | None = None) -> bytes:
    import pillow_heif
    from PIL import Image

    pillow_heif.register_heif_opener()
    saida = io.BytesIO()
    extra = {"exif": exif(data)} if data else {}
    Image.new("RGB", (64, 48), (n * 37 % 256, 120, 30)).save(saida, "HEIF", quality=50, **extra)
    return saida.getvalue()


def caixa(tipo: bytes, corpo: bytes) -> bytes:
    return struct.pack(">I4s", 8 + len(corpo), tipo) + corpo


def mvhd(segundos_desde_1904: int = 0, versao: int = 0) -> bytes:
    """Caixa `mvhd` com a data de criação (segundos desde 1904, em UTC)."""
    if versao == 1:
        corpo = b"\x01\x00\x00\x00" + struct.pack(">QQ", segundos_desde_1904, 0) + b"\x00" * 88
    else:
        corpo = b"\x00\x00\x00\x00" + struct.pack(">II", segundos_desde_1904, 0) + b"\x00" * 92
    return caixa(b"mvhd", corpo)


def mp4(n: int = 0, moov: bool = True, criado: int = 0, moov_no_fim: bool = False) -> bytes:
    """MP4 mínimo (ftyp + moov + mdat): só a estrutura que a conferência olha.

    `criado` = data de criação no `mvhd` (segundos desde 1904, UTC); `moov_no_fim` põe o índice
    depois dos dados, como muitos celulares fazem.
    """
    partes = [caixa(b"ftyp", b"mp42\x00\x00\x00\x00mp42isom")]
    indice = caixa(b"moov", mvhd(criado))
    dados = caixa(b"mdat", f"VIDEO-SINTETICO-{n:04d}".encode() * 50)
    if moov and not moov_no_fim:
        partes.append(indice)
    partes.append(dados)
    if moov and moov_no_fim:
        partes.append(indice)
    return b"".join(partes)


def dng(dados: bytes = b"RAW-SINTETICO" * 20, faltando: int = 0) -> bytes:
    """TIFF/DNG mínimo com uma faixa de imagem; `faltando` corta bytes do fim."""
    inicio = 8 + 2 + 2 * 12 + 4
    ifd = struct.pack("<H", 2)
    ifd += struct.pack("<HHII", 273, 4, 1, inicio)  # StripOffsets
    ifd += struct.pack("<HHII", 279, 4, 1, len(dados))  # StripByteCounts
    ifd += struct.pack("<I", 0)
    arquivo = b"II*\x00" + struct.pack("<I", 8) + ifd + dados
    return arquivo[: len(arquivo) - faltando] if faltando else arquivo
