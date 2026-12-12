"""Etapa 5 do roteiro (docs/roteiro-mvp.md): data em que cada foto ou vídeo foi tirado.

Cadeia de prioridade (decisão de 2026-11-06), com a origem registrada:

1. `exif`: data gravada pela câmera dentro da foto (DateTimeOriginal ou DateTimeDigitized). Já é a
   hora local de quem tirou a foto.
2. `json`: `photoTakenTime` do JSON de metadados do Google. Vem em UTC e é convertida para o fuso
   do computador.
3. `video`: data de criação gravada dentro do vídeo (caixa `mvhd`), em UTC, convertida para o fuso
   do computador. Vem depois do JSON porque cada fabricante grava de um jeito.
4. `nome`: data no nome do arquivo (`IMG_20190922_154849.jpg`, `Screenshot_2019-09-22-15-48-49.png`,
   `IMG-20190922-WA0001.jpg`...). Já é hora local.
5. `sem_data`: nenhuma das anteriores.

Data antes de 1990 ou no futuro é descartada (relógio da câmera zerado).

Fuso: o do Windows do usuário (`None` = fuso do computador). O Python no Windows não traz o
histórico de horário de verão: uma foto só com a data do JSON, tirada no horário de verão antigo
(até 2019), pode ficar 1 hora antes. Quem tem EXIF ou data no nome não é afetado.

Nada aqui grava em disco: só lê bytes já carregados.
"""

from __future__ import annotations

import io
import json
import re
import struct
import warnings
from datetime import UTC, datetime, timedelta, tzinfo

from backup_fotos import imagens

try:
    from PIL import Image
except ImportError:  # pragma: no cover
    Image = None

try:
    import pillow_heif

    pillow_heif.register_heif_opener()
except ImportError:  # pragma: no cover
    pass

EXIF = "exif"
JSON = "json"
VIDEO = "video"
NOME = "nome"
SEM_DATA = "sem_data"
ORIGENS = (EXIF, JSON, VIDEO, NOME, SEM_DATA)
NOMES_DAS_ORIGENS = {
    EXIF: "EXIF da foto",
    JSON: "JSON do Google",
    VIDEO: "dados do vídeo",
    NOME: "nome do arquivo",
    SEM_DATA: "sem data",
}

# Quanto do começo do arquivo é lido para achar a data (o EXIF do JPEG fica nos primeiros 64 KiB)
BYTES_CABECALHO = 256 * 1024
# Foto que não deu para ler só pelo começo (HEIC, DNG) é lida inteira até este tamanho
LIMITE_LEITURA_INTEIRA = 64 * 1024 * 1024

MINIMO = datetime(1990, 1, 1)
_EPOCA_MP4 = datetime(1904, 1, 1, tzinfo=UTC)
_TAG_EXIF_IFD = 0x8769
_TAGS_DATA = (36867, 36868)  # DateTimeOriginal, DateTimeDigitized

Fuso = tzinfo | None


def plausivel(data: datetime | None, agora: datetime | None = None) -> datetime | None:
    """A data, sem segundos fracionados, se ela for plausível; senão None."""
    if data is None:
        return None
    agora = agora or datetime.now()
    if data < MINIMO or data > agora + timedelta(days=1):
        return None
    return data.replace(microsecond=0)


def local(data: datetime | None, fuso: Fuso = None) -> datetime | None:
    """Hora local (sem fuso no resultado). Data com fuso (JSON, vídeo: UTC) é convertida para o
    `fuso` (None = fuso do computador); data sem fuso (EXIF, nome) já é local e fica como está."""
    if data is None or data.tzinfo is None:
        return data
    try:
        convertida = data.astimezone(fuso) if fuso is not None else data.astimezone()
    except (OverflowError, OSError, ValueError):
        return None
    return plausivel(convertida.replace(tzinfo=None))


def _utc(segundos: float) -> datetime | None:
    try:
        instante = datetime.fromtimestamp(segundos, UTC)
    except (OverflowError, OSError, ValueError):
        return None
    if plausivel(instante.replace(tzinfo=None)) is None:
        return None
    return instante.replace(microsecond=0)


def para_timestamp(data: datetime, fuso: Fuso = None) -> float:
    """Hora local (sem fuso) para segundos desde 1970: usada na data de modificação da cópia."""
    if fuso is not None:
        return data.replace(tzinfo=fuso).timestamp()
    return data.timestamp()  # sem fuso: o Python usa o fuso do computador


# ---------- 1. EXIF ----------


def _texto_exif(valor) -> datetime | None:
    if isinstance(valor, bytes):
        valor = valor.decode("ascii", "ignore")
    if not isinstance(valor, str):
        return None
    texto = valor.strip("\x00 ")[:19]
    try:
        return datetime.strptime(texto, "%Y:%m:%d %H:%M:%S")
    except ValueError:
        return None


class FaltaDados(Exception):
    """Só o começo do arquivo não bastou para ler o EXIF (precisa do arquivo inteiro)."""


def data_do_exif(dados: bytes, inteiro: bool = True) -> datetime | None:
    """DateTimeOriginal (ou DateTimeDigitized) da foto em `dados`.

    `inteiro=False` quando `dados` é só o começo do arquivo: se a foto não abrir por isso, levanta
    `FaltaDados` para quem chama ler o arquivo inteiro.
    """
    if Image is None:  # pragma: no cover
        return None
    try:
        with imagens.sem_limite(), warnings.catch_warnings():
            warnings.simplefilter("ignore")
            with Image.open(io.BytesIO(dados)) as imagem:
                exif = imagem.getexif()
                interno = exif.get_ifd(_TAG_EXIF_IFD)
    except Exception as e:
        if not inteiro:
            raise FaltaDados from e
        return None
    for tag in _TAGS_DATA:
        data = plausivel(_texto_exif(interno.get(tag)))
        if data is not None:
            return data
    return None


# ---------- 2. JSON do Google ----------


def data_do_json(conteudo: bytes) -> datetime | None:
    """`photoTakenTime.timestamp` do JSON de metadados do Google, em UTC (converta com `local`)."""
    try:
        dados = json.loads(conteudo.decode("utf-8-sig"))
        segundos = int(str(dados["photoTakenTime"]["timestamp"]).strip())
    except (ValueError, KeyError, TypeError, AttributeError, UnicodeDecodeError):
        return None
    if segundos <= 0:
        return None
    return _utc(segundos)


# ---------- 3. dados do vídeo (MP4, MOV, 3GP) ----------


def _caixas(dados: bytes, inicio: int, fim: int):
    """(tipo, começo do corpo, fim da caixa) de cada caixa entre `inicio` e `fim`."""
    pos = inicio
    while pos + 8 <= fim:
        tamanho, tipo = struct.unpack(">I4s", dados[pos : pos + 8])
        corpo = pos + 8
        if tamanho == 1:
            if pos + 16 > fim:
                return
            tamanho = struct.unpack(">Q", dados[pos + 8 : pos + 16])[0]
            corpo = pos + 16
        elif tamanho == 0:
            tamanho = fim - pos
        if tamanho < corpo - pos:
            return
        yield tipo, corpo, min(pos + tamanho, fim)
        pos += tamanho


def data_do_video(inicio: bytes) -> datetime | None:
    """Data de criação da caixa `moov/mvhd`, em UTC, se ela estiver em `inicio` (começo do vídeo).

    Vídeo com o índice no fim do arquivo fica sem esta data (a cadeia segue para o nome).
    """
    for tipo, corpo, fim in _caixas(inicio, 0, len(inicio)):
        if tipo != b"moov":
            continue
        for subtipo, sub, _ in _caixas(inicio, corpo, fim):
            if subtipo != b"mvhd" or sub + 12 > len(inicio):
                continue
            versao = inicio[sub]
            if versao == 1:
                segundos = struct.unpack(">Q", inicio[sub + 4 : sub + 12])[0]
            else:
                segundos = struct.unpack(">I", inicio[sub + 4 : sub + 8])[0]
            if segundos == 0:
                return None
            try:
                instante = _EPOCA_MP4 + timedelta(seconds=segundos)
            except OverflowError:
                return None
            return _utc(instante.timestamp())
    return None


# ---------- 4. nome do arquivo ----------

_D = r"(?P<a>(?:19|20)\d\d)[-_.]?(?P<m>[01]\d)[-_.]?(?P<d>[0-3]\d)"
_H = r"(?P<h>[0-2]\d)[-_.h:]?(?P<mi>[0-5]\d)[-_.m:]?(?P<s>[0-5]\d)"
# data e hora: 20190922_154849, 2019-09-22-15-48-49, 2019-09-22 15.48.49, 20190922154849
_NOME_DATA_HORA = re.compile(r"(?<!\d)" + _D + r"[-_ T]?" + _H + r"(?!\d)")
# só a data, como o WhatsApp (IMG-20190922-WA0001.jpg) ou 2019-09-22.jpg
_NOME_DATA = re.compile(r"(?<!\d)" + _D + r"(?!\d)")


def _montar(m: re.Match, com_hora: bool) -> datetime | None:
    try:
        return datetime(
            int(m["a"]),
            int(m["m"]),
            int(m["d"]),
            int(m["h"]) if com_hora else 0,
            int(m["mi"]) if com_hora else 0,
            int(m["s"]) if com_hora else 0,
        )
    except ValueError:  # 31 de fevereiro, 25 horas...
        return None


def data_do_nome(nome: str) -> datetime | None:
    """Data (e hora, quando houver) escrita no nome do arquivo."""
    for m in _NOME_DATA_HORA.finditer(nome):
        data = plausivel(_montar(m, com_hora=True))
        if data is not None:
            return data
    for m in _NOME_DATA.finditer(nome):
        data = plausivel(_montar(m, com_hora=False))
        if data is not None:
            return data
    return None


# ---------- a cadeia ----------


def escolher(
    data_conteudo: datetime | None,
    origem_conteudo: str | None,
    data_json: datetime | None,
    nome: str,
) -> tuple[datetime | None, str]:
    """(data, origem) pela ordem de prioridade: EXIF → JSON → vídeo → nome → sem data."""
    if data_conteudo is not None and origem_conteudo == EXIF:
        return data_conteudo, EXIF
    if data_json is not None:
        return data_json, JSON
    if data_conteudo is not None and origem_conteudo == VIDEO:
        return data_conteudo, VIDEO
    data_nome = data_do_nome(nome)
    if data_nome is not None:
        return data_nome, NOME
    return None, SEM_DATA


def para_texto(data: datetime | None) -> str | None:
    return data.isoformat(timespec="seconds") if data is not None else None


def de_texto(texto: str | None) -> datetime | None:
    if not texto:
        return None
    try:
        return datetime.fromisoformat(texto)
    except ValueError:
        return None
