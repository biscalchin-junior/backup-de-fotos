"""Etapa 3 do roteiro (docs/roteiro-mvp.md): validação do conteúdo de cada foto e vídeo.

O CRC do zip (Etapa 1) garante que o arquivo é igual ao que o Google guardou; esta etapa confere se
esse conteúdo é mesmo uma foto ou um vídeo inteiro (foto cortada no envio, arquivo vazio, arquivo
com nome de foto mas sem foto dentro).

- O formato vem do **conteúdo** (primeiros bytes), não da extensão: `.jpg` que na verdade é HEIC é
  conferido como HEIC, sem acusar defeito.
- **Estrutura** (sempre, sem biblioteca externa): JPEG até o marcador de fim, blocos do PNG com CRC,
  fim do GIF, tamanho do WebP, caixas do MP4/MOV/HEIC (vídeo sem o índice `moov` ou cortado), e
  TIFF/DNG com cada faixa de imagem dentro do arquivo (o Pillow não decodifica DNG).
- **Decodificação completa** com o Pillow (e pillow-heif para HEIC), quando estão instalados.
- Vídeo é conferido pelas caixas; o ffprobe não é usado (não está instalado).
- Formato sem verificador (AVI, MKV, RAW que não é DNG...) fica `nao_testado` e é copiado
  normalmente.

Resultado de cada conferência: (situação, motivo, como foi testado). Situação: `ok`, `corrompido` ou
`nao_testado`. Nada aqui grava em disco.
"""

from __future__ import annotations

import io
import struct
import warnings
import zlib

from backup_fotos import imagens

try:  # Pillow é dependência do projeto; sem ele fica só a conferência da estrutura
    from PIL import Image
except ImportError:  # pragma: no cover
    Image = None

try:
    import pillow_heif

    pillow_heif.register_heif_opener()
    _HEIF = True
except ImportError:  # pragma: no cover
    _HEIF = False

OK = "ok"
CORROMPIDO = "corrompido"
NAO_TESTADO = "nao_testado"

# Foto maior que isso não é lida inteira na memória: só a estrutura em fluxo (quando há)
LIMITE_FOTO_NA_MEMORIA = 256 * 1024 * 1024
BYTES_INICIO = 32

_MARCAS_HEIC = {b"heic", b"heix", b"hevc", b"hevx", b"heim", b"heis", b"mif1", b"msf1"}
_MARCAS_AVIF = {b"avif", b"avis"}
_PRIMEIRAS_CAIXAS = {b"ftyp", b"moov", b"mdat", b"wide", b"free", b"skip", b"pnot"}
# Caixas com o índice ou os dados da imagem: se uma delas passa do fim, o arquivo foi cortado
_CAIXAS_DE_DADOS = {b"moov", b"mdat", b"meta", b"moof", b"idat"}
# Formatos que sabemos reconhecer pelo conteúdo: se a extensão diz um deles e o conteúdo não é
# nada conhecido, o arquivo é falso (só o nome é de foto ou vídeo).
_RECONHECIVEIS = {"jpeg", "png", "gif", "webp", "heic", "avif", "mp4", "mov", "3gp", "dng", "tiff"}

Resultado = tuple[str, str | None, str]  # (situação, motivo, testado_com)


def familia(inicio: bytes) -> str | None:
    """Família do conteúdo pelos primeiros bytes: jpeg, png, gif, webp, tiff, bmff, riff ou mkv."""
    if inicio.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if inicio.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if inicio[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if inicio[:4] == b"RIFF":
        return "webp" if inicio[8:12] == b"WEBP" else "riff"
    if inicio[:4] in (b"II*\x00", b"MM\x00*"):
        return "tiff"
    if inicio[:4] == b"\x1a\x45\xdf\xa3":
        return "mkv"
    if inicio[4:8] in _PRIMEIRAS_CAIXAS:
        return "bmff"  # MP4, MOV, 3GP, HEIC, AVIF: tudo é feito de "caixas"
    return None


def eh_foto_bmff(inicio: bytes) -> bool:
    """HEIC ou AVIF (foto) em vez de MP4/MOV (vídeo), pela marca do `ftyp`."""
    return inicio[4:8] == b"ftyp" and inicio[8:12] in _MARCAS_HEIC | _MARCAS_AVIF


def le_inteira(inicio: bytes, tamanho: int) -> bool:
    """Se a conferência precisa do arquivo inteiro na memória (foto) ou vai em fluxo (vídeo)."""
    fam = familia(inicio)
    if fam == "bmff":
        return eh_foto_bmff(inicio) and tamanho <= LIMITE_FOTO_NA_MEMORIA
    return fam in ("jpeg", "png", "gif", "webp", "tiff") and tamanho <= LIMITE_FOTO_NA_MEMORIA


def vazio_ou_falso(inicio: bytes, tamanho: int, formato: str | None) -> Resultado | None:
    """Arquivo vazio, só com zeros no começo, ou com nome de foto/vídeo e conteúdo desconhecido."""
    if tamanho == 0:
        return CORROMPIDO, "arquivo vazio (0 bytes)", "estrutura"
    if familia(inicio) is not None:
        return None
    if not inicio.strip(b"\x00"):
        return CORROMPIDO, "o começo do arquivo está zerado: não há foto nem vídeo", "estrutura"
    if formato in _RECONHECIVEIS:
        return (
            CORROMPIDO,
            f"o conteúdo não é {formato.upper()} (só o nome é de foto ou vídeo)",
            ("estrutura"),
        )
    return NAO_TESTADO, "formato sem verificador", "estrutura"


# ---------- fotos (arquivo inteiro na memória) ----------


def validar_foto(dados: bytes, formato: str | None = None) -> Resultado:
    """Confere uma foto inteira: estrutura e, se o Pillow estiver instalado, decodificação."""
    inicio = dados[:BYTES_INICIO]
    falso = vazio_ou_falso(inicio, len(dados), formato)
    if falso is not None:
        return falso
    fam = familia(inicio)
    if fam == "bmff":
        caixas = CaixasBMFF()
        caixas.alimentar(dados)
        motivo = caixas.fim(len(dados))
    else:
        verificador = _ESTRUTURA.get(fam)
        if verificador is None:
            return NAO_TESTADO, "formato sem verificador", "estrutura"
        motivo = verificador(dados)
    if motivo is not None:
        return CORROMPIDO, motivo, "estrutura"
    if fam == "tiff" and formato in ("dng", "raw"):
        return OK, None, "estrutura"  # o Pillow não decodifica DNG/RAW (lê só a miniatura)
    return _decodificar(dados, fam)


def _decodificar(dados: bytes, fam: str | None) -> Resultado:
    if Image is None or (fam == "bmff" and not _HEIF):
        return OK, None, "estrutura"
    with imagens.sem_limite(), warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            imagem = Image.open(io.BytesIO(dados))
        except Exception:  # o Pillow não reconhece: a estrutura já passou, não acusa defeito
            return OK, None, "estrutura"
        with imagem:
            try:
                if fam == "jpeg":
                    # decodifica em 1/8 do tamanho: lê todos os dados, bem mais rápido
                    imagem.draft("RGB", (max(1, imagem.width // 8), max(1, imagem.height // 8)))
                imagem.load()
            except Exception as e:
                return CORROMPIDO, f"a imagem não abre: {_frase(e)}", "pillow"
    return OK, None, "pillow"


def _frase(e: Exception) -> str:
    texto = str(e).strip().splitlines()[0] if str(e).strip() else type(e).__name__
    if "truncated" in texto or "Unexpected end" in texto:
        return f"a foto está cortada ({texto})"
    return texto


def _jpeg(d: bytes) -> str | None:
    """Segue os blocos do JPEG até o início dos dados da imagem e procura o marcador de fim."""
    n = len(d)
    i = 2
    while True:
        if i >= n:
            return "foto cortada: o JPEG termina antes da imagem"
        if d[i] != 0xFF:
            return "estrutura do JPEG danificada"
        while i < n and d[i] == 0xFF:
            i += 1
        if i >= n:
            return "foto cortada: o JPEG termina antes da imagem"
        marcador = d[i]
        i += 1
        if marcador == 0xD9:
            return "JPEG sem imagem dentro"
        if 0xD0 <= marcador <= 0xD7 or marcador == 0x01:
            continue
        if i + 2 > n:
            return "foto cortada: o JPEG termina antes da imagem"
        tamanho = int.from_bytes(d[i : i + 2], "big")
        if tamanho < 2:
            return "estrutura do JPEG danificada"
        if marcador == 0xDA:  # início dos dados: o fim (FF D9) tem de aparecer depois
            if d.find(b"\xff\xd9", i + tamanho) < 0:
                return "foto cortada: falta o fim do JPEG"
            return None
        i += tamanho


def _png(d: bytes) -> str | None:
    i = 8
    while True:
        if i + 8 > len(d):
            return "foto cortada: o PNG termina antes do fim"
        tamanho, tipo = struct.unpack(">I4s", d[i : i + 8])
        fim = i + 8 + tamanho + 4
        if fim > len(d):
            return "foto cortada: o PNG termina antes do fim"
        crc = int.from_bytes(d[fim - 4 : fim], "big")
        if zlib.crc32(d[i + 4 : fim - 4]) != crc:
            return f"PNG danificado (bloco {tipo.decode('latin-1')} com CRC errado)"
        if tipo == b"IEND":
            return None
        i = fim


def _gif(d: bytes) -> str | None:
    return None if d.rstrip(b"\x00").endswith(b";") else "foto cortada: falta o fim do GIF"


def _webp(d: bytes) -> str | None:
    declarado = int.from_bytes(d[4:8], "little") + 8
    return None if declarado <= len(d) else "foto cortada: o WebP termina antes do fim"


_TIPOS_TIFF = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 6: 1, 7: 1, 8: 2, 9: 4, 10: 8, 11: 4, 12: 8, 13: 4}
_PEDACOS = (
    (273, 279),
    (324, 325),
)  # (StripOffsets, StripByteCounts), (TileOffsets, TileByteCounts)
_SUB_IFDS = 330
_MAX_IFDS = 64


def _tiff(d: bytes) -> str | None:
    """TIFF e DNG: cada faixa (ou ladrilho) de imagem tem de estar inteira dentro do arquivo."""
    ordem = "<" if d[:2] == b"II" else ">"
    n = len(d)
    if n < 8:
        return "foto cortada: o TIFF termina no cabeçalho"
    pendentes = [struct.unpack(ordem + "I", d[4:8])[0]]
    vistos: set[int] = set()
    while pendentes:
        ifd = pendentes.pop()
        if ifd == 0 or ifd in vistos:
            continue
        if len(vistos) >= _MAX_IFDS:
            break
        vistos.add(ifd)
        if ifd + 2 > n:
            return "foto cortada: falta o índice da imagem (IFD)"
        quantos = struct.unpack(ordem + "H", d[ifd : ifd + 2])[0]
        fim_ifd = ifd + 2 + quantos * 12
        if fim_ifd + 4 > n:
            return "foto cortada: falta o índice da imagem (IFD)"
        campos: dict[int, list[int]] = {}
        for k in range(quantos):
            e = ifd + 2 + k * 12
            tag, tipo, conta = struct.unpack(ordem + "HHI", d[e : e + 8])
            if tag not in (273, 279, 324, 325, _SUB_IFDS) or tipo not in (3, 4, 13):
                continue
            largura = _TIPOS_TIFF[tipo]
            onde = (
                e + 8 if conta * largura <= 4 else struct.unpack(ordem + "I", d[e + 8 : e + 12])[0]
            )
            if onde + conta * largura > n:
                return "foto cortada: o índice aponta para fora do arquivo"
            formato = ordem + ("H" if largura == 2 else "I") * conta
            campos[tag] = list(struct.unpack(formato, d[onde : onde + conta * largura]))
        for inicio, tamanho in _PEDACOS:
            for pos, qtd in zip(campos.get(inicio, []), campos.get(tamanho, []), strict=False):
                if pos + qtd > n:
                    return "foto cortada: parte da imagem está fora do arquivo"
        pendentes += campos.get(_SUB_IFDS, [])
        pendentes.append(struct.unpack(ordem + "I", d[fim_ifd : fim_ifd + 4])[0])
    return None


_ESTRUTURA = {"jpeg": _jpeg, "png": _png, "gif": _gif, "webp": _webp, "tiff": _tiff}


# ---------- vídeos (em fluxo, sem carregar na memória) ----------


def _tipo_de_caixa(tipo: bytes) -> bool:
    """Tipo de caixa é texto de 4 letras (`moov`, `mdat`, `©xyz`...); bytes soltos não são caixa."""
    return all(0x20 <= b <= 0x7E or b == 0xA9 for b in tipo)


class CaixasBMFF:
    """Segue as caixas de primeiro nível de um MP4/MOV/3GP/HEIC enquanto o arquivo é lido em blocos.

    Cada caixa diz o próprio tamanho; se a última passa do fim do arquivo, ele foi cortado. Vídeo
    sem a caixa `moov` (o índice) não abre em nenhum programa.

    F-07: celular Samsung grava um rodapé próprio (termina em `SEFT`) depois das caixas, e o
    WhatsApp deixa uma sobra de bytes no fim (às vezes `ZZZZ...` ou espaços, com cara de caixa).
    O arquivo está inteiro se tudo o que importa (`moov` e `mdat`; `meta` no HEIC) veio antes da
    sobra: a leitura para no primeiro "tipo" que não é texto, e uma última "caixa" que passa do
    fim depois do arquivo inteiro (e não é de índice nem de dados) também é sobra, não corte.
    """

    def __init__(self) -> None:
        self.lidos = 0  # bytes já recebidos
        self.proxima = 0  # onde começa a próxima caixa
        self.cabecalho = bytearray()
        self.tipos: list[bytes] = []
        self.inicio = bytearray()  # primeiros bytes: a marca do `ftyp` diz se é foto ou vídeo
        self.erro: str | None = None
        self.ate_o_fim = False  # caixa com tamanho 0 vai até o fim do arquivo
        self.sobra_em: int | None = None  # onde começam bytes que não são caixa (sobra no fim)
        self.inicio_da_ultima = 0  # onde começa a última caixa lida

    def alimentar(self, bloco: bytes) -> None:
        base = self.lidos
        self.lidos += len(bloco)
        if len(self.inicio) < 12:
            self.inicio += bloco[: 12 - len(self.inicio)]
        while self.erro is None and not self.ate_o_fim and self.sobra_em is None:
            precisa = 8 if len(self.cabecalho) < 8 else 16
            onde = self.proxima + len(self.cabecalho) - base
            if onde >= len(bloco):
                return
            self.cabecalho += bloco[onde : onde + precisa - len(self.cabecalho)]
            if len(self.cabecalho) < 8:
                return
            tamanho, tipo = struct.unpack(">I4s", self.cabecalho[:8])
            if not _tipo_de_caixa(tipo):
                self._sobra()
                return
            if tamanho == 1:  # tamanho de 64 bits logo depois
                if len(self.cabecalho) < 16:
                    continue
                tamanho = struct.unpack(">Q", self.cabecalho[8:16])[0]
                minimo = 16
            else:
                minimo = 8
            if 0 < tamanho < minimo:
                if self._inteiro(self.tipos):
                    self._sobra()
                    return
                self.erro = "estrutura danificada (caixa com tamanho inválido)"
            self.tipos.append(bytes(tipo))
            self.inicio_da_ultima = self.proxima
            if tamanho == 0:
                self.ate_o_fim = True
            elif self.erro is None:
                self.proxima += tamanho
            self.cabecalho.clear()

    def _sobra(self) -> None:
        self.sobra_em = self.proxima
        self.cabecalho.clear()

    def _essenciais(self) -> tuple[bytes, ...]:
        return (b"meta",) if eh_foto_bmff(bytes(self.inicio)) else (b"moov", b"mdat")

    def _inteiro(self, tipos: list[bytes]) -> bool:
        """Se as caixas que importam (índice e dados) já estão em `tipos`."""
        return all(t in tipos for t in self._essenciais())

    def fim(self, total: int) -> str | None:
        """Motivo do defeito, ou None se a estrutura está inteira. `total` = bytes do arquivo."""
        if self.erro:
            return self.erro
        if not self.tipos or self.tipos[0] not in _PRIMEIRAS_CAIXAS:
            return "o conteúdo não é MP4/MOV/HEIC"
        foto = eh_foto_bmff(bytes(self.inicio))
        if (
            self.sobra_em is None
            and not self.ate_o_fim
            and self.proxima > total
            and self.tipos[-1] not in _CAIXAS_DE_DADOS
            and self._inteiro(self.tipos[:-1])
        ):
            # a "caixa" que passa do fim veio depois do arquivo inteiro: é sobra com cara de texto
            # (o WhatsApp deixa `ZZZZ...` ou espaços), não um corte
            self.tipos.pop()
            self.sobra_em = self.inicio_da_ultima
        if self.sobra_em is not None:
            faltam = [t.decode() for t in self._essenciais() if t not in self.tipos]
            if faltam:
                return (
                    f"estrutura danificada: a partir do byte {self.sobra_em:,} vêm dados que não"
                    f" são do arquivo, e falta {' e '.join(faltam)}"
                ).replace(",", ".")
            return None  # sobra no fim (rodapé do Samsung, WhatsApp): o arquivo está inteiro
        if not self.ate_o_fim and self.proxima > total:
            falta = self.proxima - total
            return f"arquivo cortado: faltam {falta:,} bytes no fim".replace(",", ".")
        if not foto and b"moov" not in self.tipos:
            return "vídeo sem o índice (moov): não abre"
        if foto and b"meta" not in self.tipos:
            return "HEIC sem o índice (meta): não abre"
        return None


class ConferenciaEmFluxo:
    """Conferência de arquivo grande (vídeo) lido em blocos: só a estrutura."""

    def __init__(self, inicio: bytes) -> None:
        self.caixas = CaixasBMFF() if familia(inicio) == "bmff" else None

    def alimentar(self, bloco: bytes) -> None:
        if self.caixas is not None:
            self.caixas.alimentar(bloco)

    def fim(self, total: int) -> Resultado:
        if self.caixas is None:
            return NAO_TESTADO, "formato sem verificador", "estrutura"
        motivo = self.caixas.fim(total)
        return (CORROMPIDO, motivo, "estrutura") if motivo else (OK, None, "estrutura")
