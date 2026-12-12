"""F-10, Etapa 1 (`docs/roteiro-duplicados.md`): procurar fotos e vídeos repetidos em pastas.

Ferramenta "Verificar duplicados" (`docs/escopo-duplicados.md`), fora do fluxo dos passos. Esta
etapa só **procura e registra**: nada sai do lugar (mover para a quarentena é a Etapa 3).

Quatro tipos de busca, combinados à vontade:

- `identico`: mesmo SHA-256 (fotos e vídeos). Só é lido inteiro o arquivo que tem outro do mesmo
  tamanho (arquivos de tamanhos diferentes nunca são idênticos).
- `parecida`: a mesma foto em outro tamanho, compressão ou formato. Cada foto vira uma "impressão
  visual" de 64 bits (pHash: a foto em cinza 32×32, as frequências mais baixas da transformada do
  cosseno, 1 bit por frequência acima da mediana). A régua de rigor diz quantos bits podem
  diferir. Com `girada`, compara também a foto girada 90/180/270° e espelhada (as 8 posições saem
  da mesma conta, trocando linha por coluna e sinais). Grupos por semelhança encadeada (A~B e
  B~C juntam A, B e C). Só fotos.
- `rapida`: mesmo nome e mesmo tamanho, sem abrir o arquivo (fica marcada "provável").
- `mesma_hora`: a mesma data de dentro da foto (EXIF) ou do vídeo, no mesmo segundo; foto só com
  foto, vídeo só com vídeo.

Filtros antes da busca: tamanho mínimo (padrão 50 KB), fotos/vídeos/os dois, só entre pastas
diferentes (o grupo precisa ter cópias em 2 pastas ou mais) e período de datas (pela data de dentro;
arquivo sem data fica de fora quando há período).

Pastas: as escolhidas, sem as do sistema (Windows, Arquivos de Programas, AppData...), sem a
quarentena, sem a área `.backup-fotos` e as pastas escondidas (`.algo`), sem atalhos de pasta
(junções). Zips ficam de fora (só arquivos de foto e vídeo, reconhecidos pela extensão).

Cache (`dup_impressoes`): o que já foi lido de cada arquivo (SHA-256, impressão visual, data,
resolução, GPS) fica guardado por caminho + tamanho + data de modificação; a busca seguinte não
relê o que não mudou.

Registro: com biblioteca, no manifesto dela; sem, no manifesto da pasta do usuário
(`~\\.backup-fotos\\manifesto.sqlite`), com as mesmas tabelas (o Desfazer da Etapa 3 vale nos dois).

A origem é só leitura (regra 1 do `docs/roteiro-mvp.md`). Pode ser pausada e parada
(`controle.Controle`); o que já foi lido fica no cache.

Vários núcleos (F-12, `docs/escopo-nucleos-duplicados.md`; `nucleos.py`): com `potencia`, cada
arquivo é aberto num processo, em prioridade baixa, e a comparação das parecidas é repartida em
pedaços entre os processos; só o processo principal grava no manifesto e o resultado é o mesmo de
um núcleo.
"""

from __future__ import annotations

import hashlib
import io
import itertools
import json
import math
import os
import time
import warnings
from array import array
from bisect import bisect_left
from collections import defaultdict
from collections.abc import Callable, Iterable
from contextlib import nullcontext
from dataclasses import dataclass, field
from datetime import date, datetime
from multiprocessing import shared_memory
from pathlib import Path

from backup_fotos import (
    casamento,
    datas,
    extracao,
    imagens,
    inventario,
    manifesto,
    nucleos,
    quarentena,
    validacao,
)
from backup_fotos.controle import Cancelado

try:
    from PIL import Image, ImageOps
except ImportError:  # pragma: no cover
    Image = ImageOps = None

IDENTICO = "identico"
PARECIDA = "parecida"
RAPIDA = "rapida"
MESMA_HORA = "mesma_hora"
TIPOS = (IDENTICO, PARECIDA, RAPIDA, MESMA_HORA)
NOMES_DOS_TIPOS = {
    IDENTICO: "idêntico",
    PARECIDA: "parecida",
    RAPIDA: "rápida (mesmo nome e tamanho)",
    MESMA_HORA: "mesma hora de captura",
}

FOTOS = "fotos"
VIDEOS = "videos"
AMBOS = "ambos"
MIDIAS = (FOTOS, VIDEOS, AMBOS)

# Régua de rigor da parecida: quantos bits (de 64) da impressão visual podem diferir
RIGORES = {"estrita": 4, "media": 8, "solta": 12}
RIGOR_PADRAO = "estrita"
TAMANHO_MINIMO = 50 * 1024

PASTAS_DO_SISTEMA = {
    "windows",
    "program files",
    "program files (x86)",
    "programdata",
    "appdata",
    "$windows.~bt",
    "$windows.~ws",
    "$winreagent",
    "recovery",
    "perflogs",
    "msocache",
}

# As 8 posições da impressão visual, na ordem em que ficam gravadas no cache
VARIANTES = (
    "como está",
    "girada 90°",
    "girada 180°",
    "girada 270°",
    "espelhada",
    "espelhada e girada 90°",
    "espelhada e girada 180°",
    "espelhada e girada 270°",
)

# Sem biblioteca, o registro fica no manifesto desta pasta (testes trocam)
PASTA_SEM_BIBLIOTECA = Path.home()

# abaixo disso, abrir os processos custa mais do que comparar num núcleo
MINIMO_PARA_REPARTIR = 3000
FOTOS_POR_PEDACO = 500  # pedaços pequenos: as últimas fotos têm mais com quem comparar

BLOCO = inventario.BLOCO
GRAVAR_A_CADA = extracao.GRAVAR_A_CADA
_LADO = 32  # a foto em cinza, 32×32, para a impressão visual
_FREQ = 8  # 8×8 frequências mais baixas = 64 bits
_PEDACOS = ((51, 13), (38, 13), (25, 13), (12, 13), (0, 12))  # (deslocamento, bits) do índice
_COS = [
    [math.cos(math.pi * (2 * x + 1) * u / (2 * _LADO)) for x in range(_LADO)] for u in range(_FREQ)
]

Parada = inventario.Parada


# ---------- o pedido e o resultado ----------


@dataclass
class Pedido:
    """O que procurar e onde (a escolha da pessoa antes da busca)."""

    pastas: list[Path]
    tipos: tuple[str, ...] = (IDENTICO,)
    tamanho_minimo: int = TAMANHO_MINIMO
    midia: str = AMBOS
    so_entre_pastas: bool = False
    inicio: date | None = None
    fim: date | None = None
    rigor: str = RIGOR_PADRAO
    girada: bool = False

    def validar(self) -> None:
        if not self.pastas:
            raise ValueError("Escolha pelo menos uma pasta.")
        if not self.tipos:
            raise ValueError("Escolha pelo menos um tipo de busca.")
        desconhecidos = [t for t in self.tipos if t not in TIPOS]
        if desconhecidos:
            raise ValueError(f"Tipo de busca desconhecido: {', '.join(desconhecidos)}.")
        if self.midia not in MIDIAS:
            raise ValueError(f"Escolha de mídia desconhecida: {self.midia}.")
        if self.rigor not in RIGORES:
            raise ValueError(f"Rigor desconhecido: {self.rigor}.")
        if self.tamanho_minimo < 0:
            raise ValueError("O tamanho mínimo não pode ser negativo.")
        if self.inicio and self.fim and self.inicio > self.fim:
            raise ValueError("O começo do período vem depois do fim.")

    def para_json(self) -> str:
        return json.dumps(
            {
                "pastas": [str(p) for p in self.pastas],
                "tipos": list(self.tipos),
                "tamanho_minimo": self.tamanho_minimo,
                "midia": self.midia,
                "so_entre_pastas": self.so_entre_pastas,
                "inicio": self.inicio.isoformat() if self.inicio else None,
                "fim": self.fim.isoformat() if self.fim else None,
                "rigor": self.rigor,
                "girada": self.girada,
            },
            ensure_ascii=False,
        )


@dataclass
class Membro:
    caminho: Path
    tamanho: int
    mtime_ns: int
    sha256: str | None = None
    distancia: int | None = None  # parecida: bits diferentes até a referência (o 1º membro)
    variante: str | None = None  # parecida: "girada 90°", "espelhada"... em relação à referência


@dataclass
class Grupo:
    tipo: str
    chave: str
    membros: list[Membro]
    provavel: bool = False  # rápida: ainda não conferida pelo conteúdo
    rigor: str | None = None  # parecida

    @property
    def bytes(self) -> int:
        return sum(m.tamanho for m in self.membros)


@dataclass
class Progresso:
    fase: str  # listar | ler | comparar
    feitos: int
    total: int  # 0 = ainda não se sabe (listando)
    bytes_feitos: int = 0
    bytes_total: int = 0
    atual: str = ""


ProgressoCallback = Callable[[Progresso], None]


@dataclass
class Resultado:
    busca_id: int
    pedido: Pedido
    arquivos: int = 0  # fotos e vídeos que passaram no tamanho e no tipo de mídia
    lidos: int = 0  # lidos agora (o resto veio do cache ou não precisou ser lido)
    bytes_lidos: int = 0
    fora_do_periodo: int = 0
    sem_data: int = 0  # sem data de dentro (ficam fora do período e da mesma hora)
    sem_impressao: int = 0  # fotos que não abriram para a parecida
    grupos: list[Grupo] = field(default_factory=list)
    erros: list[tuple[str, str]] = field(default_factory=list)  # (caminho, motivo)
    pastas_com_erro: list[str] = field(default_factory=list)


@dataclass
class _Arquivo:
    caminho: Path
    tipo: str  # foto | video
    tamanho: int
    mtime_ns: int
    sha256: str | None = None
    visual: str | None = None  # None = não lido; '' = a foto não abriu
    largura: int | None = None
    altura: int | None = None
    gps: int | None = None
    campos_exif: int | None = None
    data: str | None = None  # None = não lido; '' = sem data de dentro
    erro: str | None = None

    @property
    def chave(self) -> str:
        return str(self.caminho)

    def membro(self) -> Membro:
        return Membro(self.caminho, self.tamanho, self.mtime_ns, self.sha256)


def _agora() -> str:
    return datetime.now().isoformat(timespec="seconds")


# ---------- onde fica o registro ----------


def pasta_do_registro(biblioteca: Path | None) -> Path:
    """A biblioteca, ou a pasta do usuário quando a busca é feita sem biblioteca."""
    return Path(biblioteca) if biblioteca is not None else PASTA_SEM_BIBLIOTECA


def abrir_registro(biblioteca: Path | None):
    """Abre (e cria, se faltar) o manifesto onde a busca, os grupos e o cache ficam."""
    return manifesto.abrir(pasta_do_registro(biblioteca))


# ---------- 1. listar ----------


def pasta_pulada(pasta: Path) -> bool:
    """Pasta que a busca nunca abre: sistema, quarentena, `.backup-fotos`, escondidas."""
    nome = pasta.name.casefold()
    return (
        nome in PASTAS_DO_SISTEMA
        or inventario._ignorada(pasta)
        or quarentena.dentro_da_quarentena(pasta)
    )


def discos() -> list[Path]:
    """Discos internos e USB do computador (disco de rede e CD/DVD ficam de fora)."""
    if not hasattr(os, "listdrives"):  # fora do Windows
        return [Path("/")]
    import ctypes

    tipo = ctypes.windll.kernel32.GetDriveTypeW
    return [Path(d) for d in os.listdrives() if tipo(d) in (2, 3)]  # removível, fixo


def subpastas(pasta: Path) -> list[Path]:
    """As pastas de dentro de `pasta` que a busca abriria (vazio se não der para ler)."""
    try:
        with os.scandir(pasta) as it:
            achadas = [
                Path(e.path) for e in it if e.is_dir(follow_symlinks=False) and not e.is_junction()
            ]
    except OSError:
        return []
    return sorted((p for p in achadas if not pasta_pulada(p)), key=lambda p: p.name.casefold())


def _raizes(pastas: Iterable[Path]) -> list[Path]:
    """As pastas escolhidas, sem repetir e sem a que já está dentro de outra escolhida."""
    resolvidas: list[Path] = []
    for pasta in pastas:
        pasta = Path(pasta).resolve()
        if pasta in resolvidas:
            continue
        if any(p.name.casefold() == manifesto.PASTA for p in [pasta, *pasta.parents]):
            continue
        if quarentena.dentro_da_quarentena(pasta):
            continue
        resolvidas.append(pasta)
    return [p for p in resolvidas if not any(outra in p.parents for outra in resolvidas)]


def _midia_aceita(tipo: str, midia: str) -> bool:
    return (
        midia == AMBOS
        or (midia == FOTOS and tipo == "foto")
        or (midia == VIDEOS and tipo == "video")
    )


def _listar(
    pedido: Pedido, checar: Callable[[], None], avisar: Callable[[Progresso], None], r: Resultado
) -> list[_Arquivo]:
    arquivos: list[_Arquivo] = []
    vistos: set[str] = set()
    for raiz in _raizes(pedido.pastas):
        pilha = [raiz]
        while pilha:
            pasta = pilha.pop()
            try:
                with os.scandir(pasta) as it:
                    entradas = list(it)
            except OSError as e:
                r.pastas_com_erro.append(f"{pasta}: {e.strerror or e}")
                continue
            for entrada in entradas:
                checar()
                try:
                    if entrada.is_dir(follow_symlinks=False):
                        sub = Path(entrada.path)
                        if not entrada.is_junction() and not pasta_pulada(sub):
                            pilha.append(sub)
                        continue
                    if not entrada.is_file(follow_symlinks=False):
                        continue
                    tipo = casamento.tipo_pelo_nome(entrada.name)
                    if tipo is None or tipo[0] not in ("foto", "video"):
                        continue
                    if not _midia_aceita(tipo[0], pedido.midia):
                        continue
                    stat = entrada.stat(follow_symlinks=False)
                except OSError as e:
                    r.erros.append((entrada.path, e.strerror or str(e)))
                    continue
                if stat.st_size < pedido.tamanho_minimo or entrada.path in vistos:
                    continue
                vistos.add(entrada.path)
                arquivos.append(
                    _Arquivo(Path(entrada.path), tipo[0], stat.st_size, stat.st_mtime_ns)
                )
                if len(arquivos) % 500 == 0:
                    avisar(Progresso("listar", len(arquivos), 0, atual=str(pasta)))
    arquivos.sort(key=lambda a: str(a.caminho).casefold())
    return arquivos


# ---------- 2. cache ----------

_COLUNAS = "sha256, visual, largura, altura, gps, campos_exif, data"


def _carregar_cache(con, arquivos: list[_Arquivo]) -> None:
    """Põe em cada arquivo o que o cache já sabe dele (se tamanho e data de modificação batem)."""
    if not arquivos:
        return
    cache = {
        caminho: dados
        for caminho, *dados in con.execute(
            f"SELECT caminho, tamanho, mtime_ns, {_COLUNAS} FROM dup_impressoes"
        )
    }
    for a in arquivos:
        dados = cache.get(a.chave)
        if dados is None or dados[0] != a.tamanho or dados[1] != a.mtime_ns:
            continue
        a.sha256, a.visual, a.largura, a.altura, a.gps, a.campos_exif, a.data = dados[2:]


def _gravar_cache(con, a: _Arquivo) -> None:
    con.execute(
        f"INSERT INTO dup_impressoes (caminho, tamanho, mtime_ns, {_COLUNAS}, lido_em)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
        " ON CONFLICT(caminho) DO UPDATE SET tamanho = excluded.tamanho,"
        " mtime_ns = excluded.mtime_ns, sha256 = excluded.sha256, visual = excluded.visual,"
        " largura = excluded.largura, altura = excluded.altura, gps = excluded.gps,"
        " campos_exif = excluded.campos_exif, data = excluded.data, lido_em = excluded.lido_em",
        (
            a.chave,
            a.tamanho,
            a.mtime_ns,
            a.sha256,
            a.visual,
            a.largura,
            a.altura,
            a.gps,
            a.campos_exif,
            a.data,
            _agora(),
        ),
    )


# ---------- 3. ler ----------


def _dct(pixels: bytes) -> list[list[float]]:
    """As 8×8 frequências mais baixas da transformada do cosseno da foto em cinza 32×32."""
    linhas = []
    for y in range(_LADO):
        fila = pixels[y * _LADO : (y + 1) * _LADO]
        linhas.append([sum(p * c for p, c in zip(fila, cos, strict=True)) for cos in _COS])
    return [
        [sum(_COS[u][y] * linhas[y][v] for y in range(_LADO)) for v in range(_FREQ)]
        for u in range(_FREQ)
    ]


def _girar(c: list[list[float]]) -> list[list[float]]:
    """As frequências da foto girada 90° no sentido do relógio (troca linha por coluna, espelha)."""
    return [[c[v][u] * (-1 if v % 2 else 1) for v in range(_FREQ)] for u in range(_FREQ)]


def _espelhar(c: list[list[float]]) -> list[list[float]]:
    """As frequências da foto espelhada (esquerda ↔ direita): troca o sinal das colunas ímpares."""
    return [[c[u][v] * (-1 if v % 2 else 1) for v in range(_FREQ)] for u in range(_FREQ)]


def _bits(c: list[list[float]]) -> int:
    valores = [v for linha in c for v in linha]
    resto = sorted(valores[1:])  # sem a média geral (frequência 0)
    mediana = (resto[len(resto) // 2 - 1] + resto[len(resto) // 2]) / 2
    numero = 0
    for v in valores:
        numero = (numero << 1) | (1 if v > mediana else 0)
    return numero


def impressoes_de_pixels(pixels: bytes) -> list[int]:
    """As 8 impressões (ordem de `VARIANTES`) de uma foto já em cinza 32×32."""
    c = _dct(pixels)
    saida = []
    for base in (c, _espelhar(c)):
        atual = base
        for _ in range(4):
            saida.append(_bits(atual))
            atual = _girar(atual)
    return saida


def _impressao_visual(fonte) -> tuple[str, int, int, int, int] | None:
    """(8 impressões em hex, largura, altura, gps, campos de câmera), ou None se a foto não abrir.

    `fonte` = caminho ou `io.BytesIO`. A foto é posta de pé pelo EXIF antes (a mesma foto, girada só
    pela marcação da câmera, dá a mesma impressão).
    """
    if Image is None:  # pragma: no cover
        return None
    try:
        with imagens.sem_limite(), warnings.catch_warnings():
            warnings.simplefilter("ignore")
            with Image.open(fonte) as imagem:
                largura, altura = imagem.size
                exif = imagem.getexif()
                if exif.get(0x0112) in (5, 6, 7, 8):  # deitada pela câmera
                    largura, altura = altura, largura
                gps = 1 if exif.get_ifd(0x8825) else 0
                campos = len(exif) + len(exif.get_ifd(0x8769))
                imagem.draft("L", (_LADO * 2, _LADO * 2))  # JPEG: lê já reduzida (bem mais rápido)
                de_pe = ImageOps.exif_transpose(imagem)
                cinza = de_pe.convert("L").resize((_LADO, _LADO), Image.Resampling.LANCZOS)
                pixels = cinza.tobytes()
    except Exception:  # foto que o Pillow não abre (RAW, cortada): fica sem impressão
        return None
    texto = "".join(f"{n:016x}" for n in impressoes_de_pixels(pixels))
    return texto, largura, altura, gps, campos


def _data(tipo: str, cabecalho: bytes, inteiro: bytes | None, a: _Arquivo, reler) -> str:
    """Data de dentro (texto de `datas.para_texto`), ou '' sem data."""
    if (
        tipo == "foto"
        and inteiro is None
        and len(cabecalho) < a.tamanho <= datas.LIMITE_LEITURA_INTEIRA
    ):
        try:
            datas.data_do_exif(cabecalho, inteiro=False)
        except datas.FaltaDados:  # HEIC e outras: o EXIF não está no começo
            inteiro = reler()
    texto, _ = extracao._data_de_dentro(tipo, cabecalho, inteiro, a.tamanho)
    return texto or ""


def _ler(
    a: _Arquivo,
    precisa_sha: bool,
    precisa_visual: bool,
    precisa_data: bool,
    checar: Callable[[], None],
    ao_ler: Callable[[int], None],
) -> None:
    """Lê o arquivo uma vez e preenche o que falta (levanta OSError se não der para ler)."""
    na_memoria = (
        a.tipo == "foto"
        and a.tamanho <= validacao.LIMITE_FOTO_NA_MEMORIA
        and (precisa_visual or (precisa_data and precisa_sha))
    )
    ler_tudo = precisa_sha or na_memoria
    h = hashlib.sha256() if ler_tudo else None
    partes: list[bytes] = []
    cabecalho = bytearray()
    total = 0
    with open(a.caminho, "rb") as arquivo:
        while ler_tudo or len(cabecalho) < datas.BYTES_CABECALHO:
            checar()
            pedir = BLOCO if ler_tudo else datas.BYTES_CABECALHO - len(cabecalho)
            bloco = arquivo.read(pedir)
            if not bloco:
                break
            total += len(bloco)
            ao_ler(len(bloco))
            if h is not None:
                h.update(bloco)
            if len(cabecalho) < datas.BYTES_CABECALHO:
                cabecalho += bloco[: datas.BYTES_CABECALHO - len(cabecalho)]
            if na_memoria:
                partes.append(bloco)
    if ler_tudo and total != a.tamanho:
        raise OSError(0, "o arquivo mudou durante a leitura")
    inteiro = b"".join(partes) if na_memoria else None
    if h is not None:
        a.sha256 = h.hexdigest()
    if precisa_data:

        def reler() -> bytes:
            dados = a.caminho.read_bytes()
            ao_ler(len(dados))
            return dados

        a.data = _data(a.tipo, bytes(cabecalho), inteiro, a, reler)
    if precisa_visual:
        lido = _impressao_visual(io.BytesIO(inteiro) if inteiro is not None else a.caminho)
        if lido is None:
            a.visual = ""
        else:
            a.visual, a.largura, a.altura, a.gps, a.campos_exif = lido


def _ler_no_processo(a: _Arquivo, precisa_sha: bool, precisa_visual: bool, precisa_data: bool):
    """`_ler` dentro de um processo: devolve (o arquivo preenchido, motivo se não deu)."""
    nucleos.checar()
    try:
        _ler(a, precisa_sha, precisa_visual, precisa_data, nucleos.checar, nucleos.leu)
    except OSError as e:
        return a, e.strerror or str(e)
    return a, None


def potencia(nivel: str = nucleos.NORMAL) -> nucleos.Potencia:
    """A potência da busca: a medida de velocidade fica separada da do passo 1 (a pasta pode estar
    em outro disco)."""
    arquivo = nucleos.arquivo_da_medida().with_name("velocidade-duplicados.json")
    return nucleos.Potencia(nivel, arquivo=arquivo)


def _ler_em_processos(
    fila: list[tuple],
    forca: nucleos.Potencia,
    controle: Parada,
    anotar: Callable[[_Arquivo, str | None], None],
    ao_ler: Callable[[int], None],
) -> None:
    """`_ler` de cada `(arquivo, sha, visual, data)` da fila, em vários processos.

    Preenche o próprio arquivo da fila e chama `anotar(arquivo, motivo se não deu)` no processo
    principal, fora de ordem. Usado pela busca e pela preparação da revisão.
    """

    def aplicar(tarefa, resultado) -> bool:
        a = tarefa[0]
        lido, motivo = resultado
        a.sha256, a.visual, a.data = lido.sha256, lido.visual, lido.data
        a.largura, a.altura, a.gps = lido.largura, lido.altura, lido.gps
        a.campos_exif = lido.campos_exif
        anotar(a, motivo)
        return True

    with nucleos.Equipe(forca, controle, ao_ler) as equipe:
        equipe.executar(
            fila,
            _ler_no_processo,
            lambda tarefa, em_voo: tarefa,
            aplicar,
            lambda tarefa: anotar(tarefa[0], "o programa caiu ao abrir este arquivo"),
        )


def _ler_o_que_falta(
    con,
    pedido: Pedido,
    arquivos: list[_Arquivo],
    checar: Callable[[], None],
    avisar: Callable[[Progresso], None],
    r: Resultado,
    controle: Parada,
    forca: nucleos.Potencia | None,
) -> None:
    tamanhos = defaultdict(int)
    for a in arquivos:
        tamanhos[a.tamanho] += 1
    data_importa = MESMA_HORA in pedido.tipos or pedido.inicio is not None or pedido.fim is not None
    fila = []
    for a in arquivos:
        sha = IDENTICO in pedido.tipos and a.sha256 is None and tamanhos[a.tamanho] > 1
        visual = PARECIDA in pedido.tipos and a.tipo == "foto" and a.visual is None
        data = data_importa and a.data is None
        if sha or visual or data:
            fila.append((a, sha, visual, data))
    bytes_total = sum(
        a.tamanho if sha or visual else min(a.tamanho, datas.BYTES_CABECALHO)
        for a, sha, visual, _ in fila
    )
    feitos_bytes = 0
    ultimo_aviso = ultima_gravacao = time.monotonic()

    def ao_ler(n: int) -> None:
        nonlocal feitos_bytes
        feitos_bytes += n
        r.bytes_lidos += n

    indice = 0  # arquivos já tratados (com ou sem erro)

    def anotar(a: _Arquivo, motivo: str | None) -> None:
        nonlocal indice, ultimo_aviso, ultima_gravacao
        indice += 1
        if motivo is not None:
            a.erro = motivo
            r.erros.append((a.chave, motivo))
            return
        r.lidos += 1
        _gravar_cache(con, a)
        agora = time.monotonic()
        if agora - ultima_gravacao >= GRAVAR_A_CADA:
            con.commit()
            ultima_gravacao = agora
        if agora - ultimo_aviso >= 0.2 or indice == len(fila):
            avisar(Progresso("ler", indice, len(fila), feitos_bytes, bytes_total, a.chave))
            ultimo_aviso = agora

    if forca is None:
        for a, sha, visual, data in fila:
            checar()
            try:
                _ler(a, sha, visual, data, checar, ao_ler)
            except Cancelado:
                raise
            except OSError as e:
                anotar(a, e.strerror or str(e))
                continue
            anotar(a, None)
    else:
        antes = len(r.erros)
        _ler_em_processos(fila, forca, controle, anotar, ao_ler)
        # os processos terminam fora de ordem: os erros voltam à ordem de um núcleo
        r.erros[antes:] = sorted(r.erros[antes:], key=lambda erro: erro[0].casefold())
    con.commit()


# ---------- 4. comparar ----------


def _data_local(a: _Arquivo, fuso: datas.Fuso) -> datetime | None:
    return datas.local(datas.de_texto(a.data), fuso)


def _filtrar_periodo(
    pedido: Pedido, arquivos: list[_Arquivo], fuso: datas.Fuso, r: Resultado
) -> list[_Arquivo]:
    if pedido.inicio is None and pedido.fim is None:
        return arquivos
    dentro = []
    for a in arquivos:
        quando = _data_local(a, fuso)
        if quando is None:
            r.fora_do_periodo += 1
            continue
        dia = quando.date()
        if (pedido.inicio and dia < pedido.inicio) or (pedido.fim and dia > pedido.fim):
            r.fora_do_periodo += 1
            continue
        dentro.append(a)
    return dentro


def _por_chave(arquivos: Iterable[_Arquivo], chave: Callable[[_Arquivo], str | None]):
    grupos: dict[str, list[_Arquivo]] = defaultdict(list)
    for a in arquivos:
        k = chave(a)
        if k is not None:
            grupos[k].append(a)
    return {k: v for k, v in grupos.items() if len(v) > 1}


def _vizinhos(bits: int, raio: int) -> list[int]:
    """Máscaras com até `raio` bits ligados em `bits` posições (para achar vizinhos no índice)."""
    return [
        sum(1 << i for i in combinacao)
        for n in range(raio + 1)
        for combinacao in itertools.combinations(range(bits), n)
    ]


def _variantes(a: _Arquivo) -> list[int]:
    return [int(a.visual[i * 16 : (i + 1) * 16], 16) for i in range(len(VARIANTES))]


def distancia(a: list[int], b: list[int], girada: bool) -> tuple[int, int]:
    """(bits diferentes, posição) entre a foto `b` como está e a foto `a` em cada posição.

    A posição devolvida diz como `b` está em relação a `a` (índice de `VARIANTES`).
    """
    posicoes = range(len(VARIANTES)) if girada else (0,)
    return min(((a[k] ^ b[0]).bit_count(), k) for k in posicoes)


class _Parecidas:
    """O índice das impressões (5 pedaços) e a união das fotos parecidas.

    Serve ao processo principal (um núcleo: o índice cresce foto a foto) e a cada processo da
    comparação repartida (o índice inteiro, olhando só as fotos de antes).
    """

    def __init__(self, total: int, limite: int, girada: bool) -> None:
        # se os 64 bits diferem em até `limite`, algum dos 5 pedaços difere em até `raio`
        raio = limite // len(_PEDACOS)
        self.mascaras = {bits: _vizinhos(bits, raio) for _, bits in _PEDACOS}
        self.indice: list[dict[int, list[int]]] = [defaultdict(list) for _ in _PEDACOS]
        self.limite = limite
        self.posicoes = range(len(VARIANTES)) if girada else (0,)
        self.como_esta = [0] * total  # a impressão "como está" de quem já entrou no índice
        self.pai = list(range(total))

    def entrar(self, i: int, h: int) -> None:
        """Põe a foto `i` no índice (sempre em ordem crescente de `i`)."""
        self.como_esta[i] = h
        for p, (desloc, bits) in enumerate(_PEDACOS):
            self.indice[p][(h >> desloc) & ((1 << bits) - 1)].append(i)

    def raiz(self, i: int) -> int:
        pai = self.pai
        while pai[i] != i:
            pai[i] = pai[pai[i]]
            i = pai[i]
        return i

    def juntar(self, i: int, j: int) -> bool:
        """Une os grupos das duas (False = já estavam juntas)."""
        a, b = self.raiz(i), self.raiz(j)
        if a == b:
            return False
        self.pai[b] = a
        return True

    def procurar(self, i: int, variantes: list[int]) -> list[tuple[int, int]]:
        """Junta `i` às parecidas que vêm antes dela; devolve as uniões feitas agora."""
        unioes = []
        for k in self.posicoes:  # cada posição procura só os vizinhos dela no índice
            h = variantes[k]
            candidatos: set[int] = set()
            for p, (desloc, bits) in enumerate(_PEDACOS):
                valor = (h >> desloc) & ((1 << bits) - 1)
                pedaco = self.indice[p]
                for mascara in self.mascaras[bits]:
                    achados = pedaco.get(valor ^ mascara)
                    if achados:
                        if achados[-1] >= i:  # índice inteiro: só as de antes
                            achados = achados[: bisect_left(achados, i)]
                        candidatos.update(achados)
            for j in candidatos:
                if (h ^ self.como_esta[j]).bit_count() <= self.limite and self.juntar(i, j):
                    unioes.append((i, j))
        return unioes


# o índice montado uma vez em cada processo: (chave do pedido, impressões, índice)
_no_processo: tuple | None = None


def _comparar_no_processo(
    nome: str, total: int, limite: int, girada: bool, inicio: int, fim: int
) -> list[tuple[int, int]]:
    """As uniões das fotos `inicio` a `fim` com as de antes delas, dentro de um processo.

    As impressões vêm de uma memória dividida (8 números de 64 bits por foto).
    """
    global _no_processo
    chave = (nome, limite, girada)
    if _no_processo is None or _no_processo[0] != chave:
        memoria = shared_memory.SharedMemory(name=nome)
        try:
            impressoes = array("Q")
            impressoes.frombytes(bytes(memoria.buf[: total * len(VARIANTES) * 8]))
        finally:
            memoria.close()
        busca = _Parecidas(total, limite, girada)
        for i in range(total):
            if i % 2000 == 0:
                nucleos.checar()
            busca.entrar(i, impressoes[i * len(VARIANTES)])
        _no_processo = (chave, impressoes, busca)
    _, impressoes, busca = _no_processo
    busca.pai = list(range(total))  # cada pedaço devolve só as próprias uniões
    unioes = []
    for i in range(inicio, fim):
        if i % 200 == 0:
            nucleos.checar()
        unioes += busca.procurar(i, impressoes[i * len(VARIANTES) : (i + 1) * len(VARIANTES)])
    return unioes


def _comparar_repartido(
    impressoes: list[list[int]],
    limite: int,
    girada: bool,
    busca: _Parecidas,
    avisar: Callable[[Progresso], None],
    controle: Parada,
    forca: nucleos.Potencia,
) -> None:
    """Reparte a comparação em pedaços e junta em `busca` o que cada processo achou."""
    total = len(impressoes)
    dados = array("Q", itertools.chain.from_iterable(impressoes)).tobytes()
    feitas = 0

    def aplicar(pedaco, unioes) -> bool:
        nonlocal feitas
        for i, j in unioes:
            busca.juntar(i, j)
        feitas += pedaco[1] - pedaco[0]
        avisar(Progresso("comparar", feitas, total))
        return True

    def caiu(pedaco) -> None:
        raise RuntimeError("Um processo da comparação caiu. Escolha um nível menor e repita.")

    memoria = shared_memory.SharedMemory(create=True, size=len(dados))
    try:
        memoria.buf[: len(dados)] = dados
        pedacos = [(i, min(i + FOTOS_POR_PEDACO, total)) for i in range(0, total, FOTOS_POR_PEDACO)]
        avisar(Progresso("comparar", 0, total))
        # só conta, sem ler o disco: a medida de velocidade da leitura não vale aqui
        with nucleos.Equipe(forca.so_processador(), controle) as equipe:
            equipe.executar(
                pedacos,
                _comparar_no_processo,
                lambda pedaco, em_voo: (memoria.name, total, limite, girada, *pedaco),
                aplicar,
                caiu,
            )
    finally:
        memoria.close()
        memoria.unlink()


def _parecidas(
    fotos: list[_Arquivo],
    limite: int,
    girada: bool,
    checar: Callable[[], None],
    avisar: Callable[[Progresso], None],
    controle: Parada = None,
    forca: nucleos.Potencia | None = None,
) -> list[list[_Arquivo]]:
    """Grupos por semelhança encadeada (índice em 5 pedaços: só compara quem pode estar perto).

    Com `forca` e fotos bastantes, a comparação é repartida entre processos; os grupos e a ordem
    deles são os mesmos (cada grupo é o conjunto ligado de fotos, não importa a ordem das uniões).
    """
    impressoes = [_variantes(a) for a in fotos]
    busca = _Parecidas(len(fotos), limite, girada)
    if forca is not None and forca.teto > 1 and len(fotos) >= MINIMO_PARA_REPARTIR:
        _comparar_repartido(impressoes, limite, girada, busca, avisar, controle, forca)
    else:
        for i, variantes in enumerate(impressoes):
            if i % 200 == 0:
                checar()
                avisar(Progresso("comparar", i, len(fotos)))
            busca.procurar(i, variantes)
            busca.entrar(i, variantes[0])
        avisar(Progresso("comparar", len(fotos), len(fotos)))
    juntos: dict[int, list[_Arquivo]] = defaultdict(list)
    for i, a in enumerate(fotos):
        juntos[busca.raiz(i)].append(a)
    return [g for g in juntos.values() if len(g) > 1]


def _grupo_parecido(arquivos: list[_Arquivo], pedido: Pedido) -> Grupo:
    referencia = arquivos[0]
    ref = _variantes(referencia)
    membros = []
    for a in arquivos:
        bits, posicao = distancia(ref, _variantes(a), pedido.girada)
        m = a.membro()
        m.distancia, m.variante = bits, VARIANTES[posicao]
        membros.append(m)
    return Grupo(PARECIDA, referencia.chave, membros, rigor=pedido.rigor)


def _agrupar(
    pedido: Pedido,
    arquivos: list[_Arquivo],
    fuso: datas.Fuso,
    checar: Callable[[], None],
    avisar: Callable[[Progresso], None],
    controle: Parada = None,
    forca: nucleos.Potencia | None = None,
) -> list[Grupo]:
    validos = [a for a in arquivos if a.erro is None]
    grupos: list[Grupo] = []
    if IDENTICO in pedido.tipos:
        for sha, lista in _por_chave(validos, lambda a: a.sha256).items():
            grupos.append(Grupo(IDENTICO, sha, [a.membro() for a in lista]))
    if RAPIDA in pedido.tipos:
        for k, lista in _por_chave(
            validos, lambda a: f"{a.tamanho}:{a.caminho.name.casefold()}"
        ).items():
            grupos.append(Grupo(RAPIDA, k, [a.membro() for a in lista], provavel=True))
    if MESMA_HORA in pedido.tipos:

        def segundo(a: _Arquivo) -> str | None:
            quando = _data_local(a, fuso)
            return f"{a.tipo}:{quando.isoformat(timespec='seconds')}" if quando else None

        for k, lista in _por_chave(validos, segundo).items():
            grupos.append(Grupo(MESMA_HORA, k, [a.membro() for a in lista]))
    if PARECIDA in pedido.tipos:
        fotos = [a for a in validos if a.tipo == "foto" and a.visual]
        limite = RIGORES[pedido.rigor]
        for lista in _parecidas(fotos, limite, pedido.girada, checar, avisar, controle, forca):
            grupos.append(_grupo_parecido(lista, pedido))
    if pedido.so_entre_pastas:
        grupos = [g for g in grupos if len({m.caminho.parent for m in g.membros}) > 1]
    grupos.sort(key=lambda g: (-g.bytes, TIPOS.index(g.tipo), g.chave))
    return grupos


# ---------- 5. registrar ----------


def _gravar_grupos(con, busca_id: int, grupos: list[Grupo]) -> None:
    for g in grupos:
        grupo_id = con.execute(
            "INSERT INTO dup_grupos (busca_id, tipo, chave, provavel, rigor, bytes)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (busca_id, g.tipo, g.chave, int(g.provavel), g.rigor, g.bytes),
        ).lastrowid
        con.executemany(
            "INSERT INTO dup_membros (grupo_id, caminho, tamanho, mtime_ns, sha256, distancia,"
            " variante) VALUES (?, ?, ?, ?, ?, ?, ?)",
            [
                (grupo_id, str(m.caminho), m.tamanho, m.mtime_ns, m.sha256, m.distancia, m.variante)
                for m in g.membros
            ],
        )


def carregar_grupos(con, busca_id: int) -> list[Grupo]:
    """Os grupos de uma busca, na ordem em que foram achados (base do "continuar a revisão")."""
    grupos = []
    for grupo_id, tipo, chave, provavel, rigor in con.execute(
        "SELECT id, tipo, chave, provavel, rigor FROM dup_grupos WHERE busca_id = ? ORDER BY id",
        (busca_id,),
    ).fetchall():
        membros = [
            Membro(Path(caminho), tamanho, mtime_ns, sha, dist, variante)
            for caminho, tamanho, mtime_ns, sha, dist, variante in con.execute(
                "SELECT caminho, tamanho, mtime_ns, sha256, distancia, variante FROM dup_membros"
                " WHERE grupo_id = ? ORDER BY id",
                (grupo_id,),
            )
        ]
        grupos.append(Grupo(tipo, chave, membros, bool(provavel), rigor))
    return grupos


# ---------- a busca ----------


def buscar(
    pedido: Pedido,
    biblioteca: Path | None = None,
    controle: Parada = None,
    ao_progredir: ProgressoCallback | None = None,
    fuso: datas.Fuso = None,
    potencia: nucleos.Potencia | None = None,
) -> Resultado:
    """Procura os repetidos e registra a busca (nada sai do lugar).

    `biblioteca` = onde fica o registro (None: pasta do usuário). Parada no meio: a busca fica
    `parada`, o cache guarda o que já foi lido e `Cancelado` sobe para quem chamou.
    `potencia`: abre e compara em vários processos, em prioridade baixa (o nível pode ser trocado
    durante a busca); None = um núcleo, neste processo.
    """
    pedido.validar()

    def checar() -> None:
        inventario._checar(controle)

    def avisar(p: Progresso) -> None:
        if ao_progredir is not None:
            ao_progredir(p)

    con = abrir_registro(biblioteca)
    try:
        busca_id = con.execute(
            "INSERT INTO dup_buscas (iniciada_em, situacao, pedido) VALUES (?, 'andando', ?)",
            (_agora(), pedido.para_json()),
        ).lastrowid
        con.commit()
        r = Resultado(busca_id, pedido)
        try:
            arquivos = _listar(pedido, checar, avisar, r)
            r.arquivos = len(arquivos)
            _carregar_cache(con, arquivos)
            with nucleos.prioridade_baixa() if potencia else nullcontext():
                _ler_o_que_falta(con, pedido, arquivos, checar, avisar, r, controle, potencia)
            if MESMA_HORA in pedido.tipos or pedido.inicio or pedido.fim:
                r.sem_data = sum(1 for a in arquivos if a.erro is None and a.data == "")
            if PARECIDA in pedido.tipos:
                r.sem_impressao = sum(
                    1 for a in arquivos if a.tipo == "foto" and a.erro is None and a.visual == ""
                )
            arquivos = _filtrar_periodo(pedido, arquivos, fuso, r)
            with nucleos.prioridade_baixa() if potencia else nullcontext():
                r.grupos = _agrupar(pedido, arquivos, fuso, checar, avisar, controle, potencia)
        except Cancelado:
            con.commit()  # o cache lido até aqui fica
            con.execute(
                "UPDATE dup_buscas SET situacao = 'parada', terminada_em = ?, arquivos = ?"
                " WHERE id = ?",
                (_agora(), r.arquivos, busca_id),
            )
            con.commit()
            raise
        _gravar_grupos(con, busca_id, r.grupos)
        con.execute(
            "UPDATE dup_buscas SET situacao = 'terminada', terminada_em = ?, arquivos = ?,"
            " grupos = ? WHERE id = ?",
            (_agora(), r.arquivos, len(r.grupos), busca_id),
        )
        con.commit()
        return r
    finally:
        con.close()


def formatar_resumo(r: Resultado) -> list[str]:
    """Resumo da busca em linhas de texto (o que foi achado; nada saiu do lugar)."""
    numero, tamanho = inventario.numero, inventario.tamanho_legivel
    linhas = [
        f"Busca de repetidos: {numero(r.arquivos)} fotos e vídeos olhados "
        f"({numero(r.lidos)} lidos agora, {tamanho(r.bytes_lidos)})."
    ]
    for tipo in r.pedido.tipos:
        grupos = [g for g in r.grupos if g.tipo == tipo]
        arquivos = sum(len(g.membros) for g in grupos)
        linhas.append(
            f"  {NOMES_DOS_TIPOS[tipo]}: {numero(len(grupos))} grupo(s), "
            f"{numero(arquivos)} arquivos"
        )
    if r.fora_do_periodo:
        linhas.append(f"Fora do período (ou sem data): {numero(r.fora_do_periodo)}.")
    if r.sem_data:
        linhas.append(f"Sem data de dentro: {numero(r.sem_data)}.")
    if r.sem_impressao:
        linhas.append(f"Fotos que não abriram para a busca parecida: {numero(r.sem_impressao)}.")
    problemas = r.pastas_com_erro + [f"{c}: {motivo}" for c, motivo in r.erros]
    if problemas:
        linhas.append(f"Não consegui ler {numero(len(problemas))} pasta(s)/arquivo(s):")
        linhas += [f"  {p}" for p in problemas[:20]]
        if len(problemas) > 20:
            linhas.append(f"  ... e mais {numero(len(problemas) - 20)}")
    linhas.append("Nenhum arquivo foi movido ou apagado. A busca ficou guardada.")
    return linhas
