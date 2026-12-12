"""Etapa 2 do roteiro (docs/roteiro-mvp.md): casamento de cada foto ou vídeo com o seu JSON.

O Google Takeout guarda a data e outros dados de cada foto num `.json` separado, na mesma pasta.
O nome desse JSON segue regras que foram conferidas nos nomes do Takeout real (2026-12-09):

- `<mídia>.supplemental-metadata.json` (formato novo) ou `<mídia>.json` (formato antigo);
- o nome inteiro do JSON tem no máximo 51 caracteres: `<mídia>.supplemental-metadata` é cortado em
  46 e ganha `.json`. Por isso aparecem `.supplemental-metadat.json`, `.suppleme.json`, `.s.json`,
  `<mídia>..json` e até o nome da própria mídia cortado (`Screenshot_…_com.google..json`);
- mídia repetida no mesmo álbum: `IMG(1).jpg` usa `IMG.jpg.supplemental-metadata(1).json` (o `(n)`
  vai antes do `.json`, depois do corte);
- versão editada (`IMG-editada.jpg`, `-editado`, `-edited`) usa o JSON da original;
- foto com movimento e par RAW+JPEG (`IMG.jpg` + `IMG.mp4`, `IMG.dng` + `IMG.jpg`): quem ficou sem
  JSON usa o do par com o mesmo nome base;
- a mesma foto (mesmo SHA-256) em outra pasta que tem JSON: usa aquele JSON.

O tipo do arquivo vem da extensão; sem extensão (ou com extensão desconhecida), dos primeiros bytes.
JSON de mídia que nenhuma foto usou fica "órfão": sinal de que pode faltar uma parte do Takeout.
Nada aqui altera a origem: só lê nomes (e, para tipo desconhecido, os primeiros bytes).
"""

from __future__ import annotations

import posixpath
import re
import sqlite3
import zipfile
from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from backup_fotos.controle import Cancelado

LIMITE_NOME_JSON = 46  # caracteres antes de `(n).json` (51 no total, sem o `(n)`)
SUFIXOS_JSON = (".supplemental-metadata", "")  # formato novo e antigo
SUFIXOS_EDITADO = ("-editada", "-editado", "-edited")
MAX_PASTAS_ORFAOS = 5

FOTOS = {
    "jpg": "jpeg",
    "jpeg": "jpeg",
    "jpe": "jpeg",
    "jfif": "jpeg",
    "png": "png",
    "gif": "gif",
    "heic": "heic",
    "heif": "heic",
    "avif": "avif",
    "webp": "webp",
    "bmp": "bmp",
    "tif": "tiff",
    "tiff": "tiff",
    "dng": "dng",
    "cr2": "raw",
    "cr3": "raw",
    "nef": "raw",
    "arw": "raw",
    "raf": "raw",
    "orf": "raw",
    "rw2": "raw",
}
VIDEOS = {
    "mp4": "mp4",
    "m4v": "mp4",
    "mov": "mov",
    "qt": "mov",
    "3gp": "3gp",
    "3g2": "3gp",
    "avi": "avi",
    "mkv": "mkv",
    "webm": "webm",
    "mts": "mts",
    "m2ts": "mts",
    "wmv": "wmv",
    "mpg": "mpeg",
    "mpeg": "mpeg",
}
# JSON do Takeout que descrevem o álbum ou a conta, não uma foto (o `.` aceita o `�` que o
# Google grava no lugar do acento)
_JSON_DE_ALBUM = re.compile(
    r"^(metadados|metadata|print-subscriptions|shared_album_comments|user-generated-memory-titles"
    r"|coment.rios_no_.lbum_compartilhado|t.tulos-de-mem.rias-gerados-pelo-usu.rio)\.json$",
    re.IGNORECASE,
)
_NUMERADO = re.compile(r"^(?P<base>.*)\((?P<n>\d+)\)(?P<ext>\.[^.]*)?$")
_MARCAS_HEIC = {b"heic", b"heix", b"hevc", b"hevx", b"heim", b"heis", b"mif1", b"msf1"}
BYTES_INICIO = 32

# Ponto seguro de quem chama: espera na pausa e levanta `Cancelado` ao parar (F-02 M2)
Parada = Callable[[], None] | None


@dataclass
class Casamento:
    """Resumo da Etapa 2, lido do manifesto."""

    fotos: int = 0
    videos: int = 0
    outros: int = 0  # arquivos que não são foto, vídeo nem JSON do Takeout
    por_regra: Counter = field(default_factory=Counter)  # regra -> mídias com JSON
    sem_json_takeout: int = 0  # mídias do Takeout sem JSON
    sem_json_fora: int = 0  # mídias de zip de álbum e pasta solta sem JSON (esperado)
    orfaos: int = 0  # JSON de mídia que nenhuma foto usou
    pastas_orfaos: list[tuple[str, int]] = field(default_factory=list)  # (pasta, órfãos)

    @property
    def midias(self) -> int:
        return self.fotos + self.videos

    @property
    def com_json(self) -> int:
        return sum(self.por_regra.values())


@dataclass
class _Linha:
    id: int
    fonte_id: int
    tipo_fonte: str
    caminho: str
    sha256: str | None
    tipo: str | None
    formato: str | None
    integridade: str | None

    @property
    def pasta(self) -> tuple:
        """Chave da pasta onde o arquivo está.

        As partes do Takeout formam uma árvore só: a foto pode estar num zip e o JSON em outro.
        Pasta solta é casada só dentro dela mesma.
        """
        pasta = posixpath.dirname(self.caminho)
        return ("pasta", self.fonte_id, pasta) if self.tipo_fonte == "pasta" else ("zip", pasta)

    @property
    def nome(self) -> str:
        return posixpath.basename(self.caminho)


def _checar(parada: Parada) -> None:
    if parada is not None:
        parada()


def _extensao(nome: str) -> str:
    _, ponto, ext = nome.rpartition(".")
    return ext.casefold() if ponto else ""


def tipo_pelo_nome(nome: str) -> tuple[str, str | None] | None:
    """(tipo, formato) pela extensão, ou None quando só o conteúdo pode dizer."""
    ext = _extensao(nome)
    if ext in FOTOS:
        return "foto", FOTOS[ext]
    if ext in VIDEOS:
        return "video", VIDEOS[ext]
    if ext == "json":
        return ("json_album", None) if _JSON_DE_ALBUM.match(nome) else ("json", None)
    return None


def tipo_pelo_conteudo(inicio: bytes) -> tuple[str, str | None]:
    """(tipo, formato) pelos primeiros bytes do arquivo (arquivo sem extensão)."""
    if inicio.startswith(b"\xff\xd8\xff"):
        return "foto", "jpeg"
    if inicio.startswith(b"\x89PNG\r\n\x1a\n"):
        return "foto", "png"
    if inicio[:6] in (b"GIF87a", b"GIF89a"):
        return "foto", "gif"
    if inicio[:4] == b"RIFF" and inicio[8:12] == b"WEBP":
        return "foto", "webp"
    if inicio[:4] == b"RIFF" and inicio[8:12] == b"AVI ":
        return "video", "avi"
    if inicio[:4] in (b"II*\x00", b"MM\x00*"):
        return "foto", "tiff"  # DNG também começa assim
    if inicio[:4] == b"\x1a\x45\xdf\xa3":
        return "video", "mkv"
    if inicio[4:8] == b"ftyp":
        marca = inicio[8:12]
        if marca in _MARCAS_HEIC:
            return "foto", "heic"
        if marca in (b"avif", b"avis"):
            return "foto", "avif"
        if marca == b"qt  ":
            return "video", "mov"
        if marca.startswith(b"3g"):
            return "video", "3gp"
        return "video", "mp4"
    return "outro", None


def nomes_de_json(midia: str) -> list[tuple[str, str]]:
    """Nomes possíveis do JSON de `midia`, do mais provável ao menos, com a regra de cada um."""
    variantes = [(midia, "", "nome")]
    numerado = _NUMERADO.match(midia)
    if numerado:
        original = numerado["base"] + (numerado["ext"] or "")
        variantes.append((original, f"({numerado['n']})", "numerado"))
    for original, n, _ in list(variantes):
        raiz, ponto, ext = original.rpartition(".")
        if not ponto:
            raiz, ext = original, ""
        for sufixo in SUFIXOS_EDITADO:
            if raiz.casefold().endswith(sufixo):
                sem = raiz[: -len(sufixo)] + (f".{ext}" if ponto else "")
                variantes.append((sem, n, "editado"))
    nomes: list[tuple[str, str]] = []
    for original, n, regra in variantes:
        for sufixo in SUFIXOS_JSON:
            nome = (original + sufixo)[:LIMITE_NOME_JSON] + n + ".json"
            if all(nome != existente for existente, _ in nomes):
                nomes.append((nome, regra))
    return nomes


def _raiz(nome: str) -> str:
    """Nome sem a extensão, sem diferença de maiúsculas (base do par foto + vídeo)."""
    raiz, ponto, _ = nome.rpartition(".")
    return (raiz if ponto else nome).casefold()


def _carregar(con: sqlite3.Connection, rodada: str) -> list[_Linha]:
    return [
        _Linha(*linha)
        for linha in con.execute(
            "SELECT a.id, a.fonte_id, f.tipo, a.caminho, a.sha256, a.tipo, a.formato, a.integridade"
            " FROM arquivos a JOIN fontes f ON f.id = a.fonte_id"
            " WHERE f.rodada = ? AND f.situacao IN ('integro', 'com_erros', 'listada')"
            " ORDER BY f.ordem, a.id",
            (rodada,),
        )
    ]


def _ler_inicio(con: sqlite3.Connection, linhas: list[_Linha], parada: Parada) -> dict[int, bytes]:
    """Primeiros bytes dos arquivos que precisam do conteúdo para saber o tipo."""
    caminhos = dict(con.execute("SELECT id, caminho FROM fontes"))
    por_fonte: dict[int, list[_Linha]] = defaultdict(list)
    for linha in linhas:
        por_fonte[linha.fonte_id].append(linha)
    inicios: dict[int, bytes] = {}
    for fonte_id, do_fonte in por_fonte.items():
        base = Path(caminhos[fonte_id])
        if do_fonte[0].tipo_fonte == "pasta":
            for linha in do_fonte:
                _checar(parada)
                try:
                    with open(base / linha.caminho, "rb") as arquivo:
                        inicios[linha.id] = arquivo.read(BYTES_INICIO)
                except OSError:
                    pass
            continue
        try:
            zf = zipfile.ZipFile(base)
        except Exception:
            continue  # zip sumiu ou mudou desde a verificação: o tipo fica "outro"
        with zf:
            for linha in do_fonte:
                _checar(parada)
                try:
                    with zf.open(linha.caminho) as arquivo:
                        inicios[linha.id] = arquivo.read(BYTES_INICIO)
                except Cancelado:
                    raise
                except Exception:
                    pass
    return inicios


def _classificar(con: sqlite3.Connection, linhas: list[_Linha], parada: Parada) -> None:
    """Preenche tipo e formato de quem ainda não tem (arquivo novo desde a última rodada)."""
    pelo_conteudo = []
    for linha in linhas:
        if linha.tipo is not None:
            continue
        achado = tipo_pelo_nome(linha.nome)
        if achado is None:
            pelo_conteudo.append(linha)
        else:
            linha.tipo, linha.formato = achado
    inicios = _ler_inicio(con, pelo_conteudo, parada)
    for linha in pelo_conteudo:
        linha.tipo, linha.formato = tipo_pelo_conteudo(inicios.get(linha.id, b""))
    con.executemany(
        "UPDATE arquivos SET tipo = ?, formato = ? WHERE id = ?",
        [(linha.tipo, linha.formato, linha.id) for linha in linhas],
    )


def _casar_pastas(linhas: list[_Linha], parada: Parada) -> dict[int, tuple[int, str]]:
    """Regras pelo nome, dentro de cada pasta. Devolve {mídia: (json, regra)}."""
    pastas: dict[tuple, list[_Linha]] = defaultdict(list)
    for linha in linhas:
        pastas[linha.pasta].append(linha)
    casados: dict[int, tuple[int, str]] = {}
    for do_lugar in pastas.values():
        _checar(parada)
        jsons: dict[str, int] = {}
        jsons_sem_caixa: dict[str, int] = {}
        for linha in do_lugar:
            if linha.tipo == "json":
                # nome repetido (mesma pasta em dois zips diferentes): fica o primeiro
                jsons.setdefault(linha.nome, linha.id)
                jsons_sem_caixa.setdefault(linha.nome.casefold(), linha.id)
        midias = [linha for linha in do_lugar if linha.tipo in ("foto", "video")]
        for midia in midias:
            for nome, regra in nomes_de_json(midia.nome):
                achado = jsons.get(nome) or jsons_sem_caixa.get(nome.casefold())
                if achado is not None:
                    casados[midia.id] = (achado, regra)
                    break
        # foto com movimento e RAW+JPEG: quem ficou sem JSON usa o do par com o mesmo nome base
        por_raiz: dict[str, int] = {}
        for midia in midias:
            if midia.id in casados:
                por_raiz.setdefault(_raiz(midia.nome), casados[midia.id][0])
        for midia in midias:
            if midia.id not in casados and _raiz(midia.nome) in por_raiz:
                casados[midia.id] = (por_raiz[_raiz(midia.nome)], "mesmo_nome")
    return casados


def _casar_por_conteudo(linhas: list[_Linha], casados: dict[int, tuple[int, str]]) -> None:
    """Mídia sem JSON que é a mesma foto (mesmo SHA-256) de outra que tem JSON usa aquele JSON."""
    json_do_conteudo: dict[str, int] = {}
    for linha in linhas:
        if linha.id in casados and linha.sha256:
            json_do_conteudo.setdefault(linha.sha256, casados[linha.id][0])
    for linha in linhas:
        if (
            linha.tipo in ("foto", "video")
            and linha.id not in casados
            and linha.sha256 in json_do_conteudo
        ):
            casados[linha.id] = (json_do_conteudo[linha.sha256], "mesmo_conteudo")


def casar(con: sqlite3.Connection, rodada: str, parada: Parada = None) -> None:
    """Classifica os arquivos da `rodada` e casa cada foto ou vídeo com o seu JSON no manifesto.

    Refaz o casamento inteiro a cada chamada (é rápido: só nomes); o tipo de cada arquivo é
    guardado e só é descoberto de novo para arquivo novo. Não faz commit: quem chama decide.
    """
    linhas = _carregar(con, rodada)
    _classificar(con, linhas, parada)
    casados = _casar_pastas(linhas, parada)
    _casar_por_conteudo(linhas, casados)
    _checar(parada)
    con.executemany(
        "UPDATE arquivos SET json_id = ?, casamento = ? WHERE id = ?",
        [(*casados.get(linha.id, (None, None)), linha.id) for linha in linhas],
    )


def resumo(con: sqlite3.Connection, rodada: str) -> Casamento | None:
    """Contagens da Etapa 2 para a `rodada`; None se o casamento ainda não rodou nela."""
    linhas = [
        (_Linha(*linha[:8]), linha[8], linha[9])
        for linha in con.execute(
            "SELECT a.id, a.fonte_id, f.tipo, a.caminho, a.sha256, a.tipo, a.formato,"
            " a.integridade, a.json_id, a.casamento"
            " FROM arquivos a JOIN fontes f ON f.id = a.fonte_id"
            " WHERE f.rodada = ? AND f.situacao IN ('integro', 'com_erros', 'listada')",
            (rodada,),
        )
    ]
    if not linhas or all(linha.tipo is None for linha, _, _ in linhas):
        return None
    resultado = Casamento()
    usados = {json_id for _, json_id, regra in linhas if json_id and regra != "mesmo_conteudo"}
    orfaos_por_pasta: Counter = Counter()
    for linha, json_id, regra in linhas:
        if linha.tipo == "foto":
            resultado.fotos += 1
        elif linha.tipo == "video":
            resultado.videos += 1
        elif linha.tipo == "outro":
            resultado.outros += 1
        elif linha.tipo == "json" and linha.id not in usados:
            resultado.orfaos += 1
            orfaos_por_pasta[posixpath.dirname(linha.caminho) or "."] += 1
        if linha.tipo not in ("foto", "video"):
            continue
        if json_id:
            resultado.por_regra[regra] += 1
        elif linha.tipo_fonte == "zip_takeout":
            resultado.sem_json_takeout += 1
        else:
            resultado.sem_json_fora += 1
    resultado.pastas_orfaos = orfaos_por_pasta.most_common(MAX_PASTAS_ORFAOS)
    return resultado


_REGRAS = {
    "nome": "pelo nome",
    "numerado": "repetidas no álbum, com (n)",
    "editado": "versão editada, pelo JSON da original",
    "mesmo_nome": "foto com movimento ou RAW, pelo par",
    "mesmo_conteudo": "pela mesma foto em outra pasta",
}


def formatar(casamento: Casamento, numero) -> tuple[list[str], list[str]]:
    """(linhas do resumo, avisos) em português simples. `numero` formata 1.234."""
    linhas = [
        f"Fotos e vídeos: {numero(casamento.midias)} (fotos: {numero(casamento.fotos)}"
        f" · vídeos: {numero(casamento.videos)})"
        + (
            f" · outros arquivos, que não são foto nem vídeo: {numero(casamento.outros)}"
            if casamento.outros
            else ""
        ),
        f"  com JSON de metadados (data do Google): {numero(casamento.com_json)}",
    ]
    linhas += [
        f"    {_REGRAS.get(regra, regra)}: {numero(n)}"
        for regra, n in sorted(casamento.por_regra.items(), key=lambda item: -item[1])
    ]
    sem = casamento.sem_json_takeout + casamento.sem_json_fora
    if sem:
        detalhe = (
            f" (de zip de álbum ou pasta solta: {numero(casamento.sem_json_fora)})"
            if casamento.sem_json_fora
            else ""
        )
        linhas.append(f"  sem JSON: {numero(sem)}{detalhe}; a data virá da própria foto ou do nome")
    avisos = []
    if casamento.orfaos:
        pastas = ", ".join(f"{p} ({numero(n)})" for p, n in casamento.pastas_orfaos)
        avisos.append(
            f"{numero(casamento.orfaos)} JSON sem a foto ou o vídeo correspondente: pode faltar "
            f"uma parte do Takeout. Compare o total de fotos com o que o Google Fotos mostra. "
            f"Mais órfãos em: {pastas}"
        )
    return linhas, avisos
