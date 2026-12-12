"""Etapa 1 do roteiro (docs/roteiro-mvp.md): inventário e integridade dos zips e das pastas soltas.

- Lista os zips da pasta (qualquer nome e tamanho), em ordem natural (`(2)` antes de `(10)`).
- Testa o CRC de cada arquivo de cada zip, lendo o zip direto (regra 2), e já guarda o SHA-256 do
  conteúdo (base da deduplicação da Etapa 4, sem ler os zips duas vezes).
- Zip repetido (mesmos arquivos, mesmos CRCs) conta uma vez só; o segundo fica marcado repetido.
- Zip de álbum fora do padrão Takeout (sem a pasta `Takeout/`) é aceito.
- Pastas soltas são listadas depois dos zips; o conteúdo delas é testado no passo 2
  (conferencia.py).
- Tudo é gravado no manifesto (SQLite). A origem é só leitura (regra 1).
- No fim, a Etapa 2 (`casamento.py`) casa cada foto ou vídeo com o seu JSON e conta os JSON órfãos.
- Pode ser pausado, continuado e parado no meio (`controle.Controle`, F-02 M2); o andamento sai em
  `Progresso`, com a barra geral medida pelo tamanho dos zips.
"""

from __future__ import annotations

import hashlib
import os
import re
import threading
import time
import zipfile
import zlib
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from backup_fotos import casamento, manifesto, quarentena
from backup_fotos.controle import Cancelado, Controle  # quem chama `verificar` usa daqui

DESTINO_PADRAO = Path.home() / "Pictures" / "Fotos organizadas"
BLOCO = 1024 * 1024
PASTAS_IGNORADAS = {
    "$recycle.bin",
    "system volume information",
    manifesto.PASTA,
    quarentena.NOME.casefold(),
}
MAX_PROBLEMAS_LISTADOS = 50


Parada = threading.Event | Controle | None


def _checar(cancelar: Parada) -> None:
    """Ponto seguro: espera se estiver pausado e levanta `Cancelado` se pediram para parar."""
    if isinstance(cancelar, Controle):
        cancelar.checar()
    elif cancelar is not None and cancelar.is_set():
        raise Cancelado


@dataclass
class Progresso:
    indice: int  # posição da fonte (zip ou pasta), começando em 1
    total: int  # quantidade de fontes
    nome: str  # nome do zip ou da pasta
    feitos: int = 0  # arquivos já lidos nesta fonte
    itens: int = 0  # arquivos desta fonte (0 = ainda não se sabe)
    bytes_feitos: int = 0  # barra geral: quanto do tamanho total dos zips já foi coberto
    bytes_total: int = 0  # tamanho somado dos zips no disco (0 = só pastas soltas)
    bytes_lidos: int = 0  # parte de bytes_feitos lida de verdade agora (base do tempo restante)

    @property
    def fracao(self) -> float | None:
        """De 0 a 1 para a barra geral; None quando não há zip para medir."""
        if not self.bytes_total:
            return None
        return min(1.0, self.bytes_feitos / self.bytes_total)


@dataclass
class Fonte:
    caminho: Path
    tipo: str  # zip_takeout | zip_album | zip | pasta
    situacao: str | None  # integro | com_erros | ilegivel | repetido | listada | None
    arquivos: int = 0
    bytes: int = 0
    corrompidos: list[tuple[str, str]] = field(default_factory=list)  # (arquivo, motivo)
    repetido_de: Path | None = None
    erro: str | None = None
    reaproveitado: bool = False  # já tinha sido verificado numa execução anterior

    @property
    def eh_zip(self) -> bool:
        return self.tipo != "pasta"


@dataclass
class Resultado:
    manifesto: Path
    rodada: str
    fontes: list[Fonte]
    casamento: casamento.Casamento | None = None  # Etapa 2; None se não rodou nesta verificação

    @property
    def zips(self) -> list[Fonte]:
        return [f for f in self.fontes if f.eh_zip]

    @property
    def pastas(self) -> list[Fonte]:
        return [f for f in self.fontes if not f.eh_zip]

    @property
    def tem_problemas(self) -> bool:
        return any(f.situacao in ("ilegivel", "com_erros") for f in self.fontes)

    @property
    def total_corrompidos(self) -> int:
        return sum(len(f.corrompidos) for f in self.fontes)


ProgressoCallback = Callable[[Progresso], None]


class Medidor:
    """Transforma o andamento de cada fonte em `Progresso`.

    A barra geral é medida pelo tamanho dos zips no disco: zip lido pela metade conta metade do seu
    tamanho; zip reaproveitado, repetido ou ilegível conta inteiro na hora; pasta solta não pesa (só
    é listada, é rápido). Avisos dentro de uma fonte saem no máximo a cada `INTERVALO` segundos.
    """

    INTERVALO = 0.1

    def __init__(self, total: int, bytes_total: int, ao_progredir: ProgressoCallback | None):
        self.total = total
        self.bytes_total = bytes_total
        self.ao_progredir = ao_progredir
        self.concluidos = 0  # tamanho dos zips já terminados
        self.lidos = 0  # parte deles lida de verdade nesta execução
        self.indice = 0
        self.nome = ""
        self.peso = 0  # tamanho no disco do zip atual
        self.feitos = 0
        self.itens = 0
        self.lido = 0  # bytes descompactados já lidos no zip atual
        self.conteudo = 0  # bytes descompactados do zip atual (0 = não está sendo lido)
        self._ultimo = 0.0

    def comecar(self, indice: int, nome: str, peso: int = 0) -> None:
        self.indice, self.nome, self.peso = indice, nome, peso
        self.feitos = self.itens = self.lido = self.conteudo = 0
        self._avisar(forcar=True)

    def ler_conteudo(self, conteudo: int) -> None:
        self.conteudo = conteudo

    def arquivos(self, feitos: int, itens: int) -> None:
        self.feitos, self.itens = feitos, itens
        self._avisar()

    def leu(self, nbytes: int) -> None:
        self.lido += nbytes
        self._avisar()

    def terminar(self) -> None:
        self.concluidos += self.peso
        if self.conteudo:
            self.lidos += self.peso
        self.peso = self.lido = self.conteudo = 0

    def _avisar(self, forcar: bool = False) -> None:
        if self.ao_progredir is None:
            return
        agora = time.monotonic()
        if not forcar and agora - self._ultimo < self.INTERVALO:
            return
        self._ultimo = agora
        parcial = min(self.peso, self.peso * self.lido // self.conteudo) if self.conteudo else 0
        self.ao_progredir(
            Progresso(
                self.indice,
                self.total,
                self.nome,
                self.feitos,
                self.itens,
                bytes_feitos=self.concluidos + parcial,
                bytes_total=self.bytes_total,
                bytes_lidos=self.lidos + parcial,
            )
        )


def _chave_natural(caminho: Path) -> list:
    return [int(t) if t.isdigit() else t.casefold() for t in re.split(r"(\d+)", caminho.name)]


def _ignorada(pasta: Path) -> bool:
    return pasta.name.casefold() in PASTAS_IGNORADAS or pasta.name.startswith(".")


def _mesmo_ou_dentro(caminho: Path, base: Path) -> bool:
    return caminho == base or base in caminho.parents


def encontrar_entradas(
    pasta_zips: Path, pastas_soltas: Iterable[Path] = (), destino: Path | None = None
) -> tuple[list[Path], list[Path]]:
    """Devolve (zips, pastas soltas) na ordem de processamento.

    Zips: arquivos `.zip` direto na pasta. Pastas soltas: subpastas da pasta dos zips e as pastas
    pedidas, nesta ordem, sem repetir e sem a biblioteca de destino.
    """
    pasta_zips = Path(pasta_zips).resolve()
    destino = Path(destino).resolve() if destino is not None else None
    zips = sorted(
        (p for p in pasta_zips.iterdir() if p.is_file() and p.suffix.casefold() == ".zip"),
        key=_chave_natural,
    )
    subpastas = sorted(
        (p for p in pasta_zips.iterdir() if p.is_dir() and not _ignorada(p)), key=_chave_natural
    )
    pastas: list[Path] = []
    for pasta in [*subpastas, *(Path(p).resolve() for p in pastas_soltas)]:
        if pasta == pasta_zips or pasta in pastas:
            continue
        if destino is not None and _mesmo_ou_dentro(pasta, destino):
            continue
        pastas.append(pasta)
    return [z.resolve() for z in zips], pastas


def _impressao(infos: list[zipfile.ZipInfo]) -> str:
    """Identifica o conteúdo do zip pelos nomes, CRCs e tamanhos (lê só o índice do zip)."""
    h = hashlib.sha256()
    for info in sorted(infos, key=lambda i: i.filename):
        linha = f"{info.filename}\0{info.CRC:08x}\0{info.file_size}\n"
        h.update(linha.encode("utf-8", "surrogatepass"))
    return h.hexdigest()


def _testar_entrada(
    zf: zipfile.ZipFile, info: zipfile.ZipInfo, cancelar: Parada, ao_ler: Callable[[int], None]
) -> tuple[str, str | None, str | None]:
    """Lê o arquivo inteiro (o zipfile confere o CRC no fim).

    Devolve (integridade, sha256, erro).
    """
    h = hashlib.sha256()
    _checar(cancelar)
    try:
        with zf.open(info) as arquivo:
            while bloco := arquivo.read(BLOCO):
                _checar(cancelar)
                h.update(bloco)
                ao_ler(len(bloco))
    except Cancelado:
        raise
    except Exception as e:  # qualquer falha fica registrada, nada some
        integridade, motivo = defeito(e)
        return integridade, None, motivo
    return "ok", h.hexdigest(), None


def defeito(e: Exception) -> tuple[str, str]:
    """(integridade, motivo) de uma falha ao ler um arquivo: `corrompido` ou `erro_leitura`."""
    if isinstance(e, zipfile.BadZipFile):
        if "CRC" in str(e):
            return "corrompido", "CRC errado (conteúdo danificado)"
        return "corrompido", f"dados danificados ({e})"
    if isinstance(e, (EOFError, zlib.error)):
        return "corrompido", f"dados danificados ({e})"
    return "erro_leitura", f"{type(e).__name__}: {e}"


def _id_fonte(con, caminho: Path, tipo: str) -> int:
    linha = con.execute("SELECT id FROM fontes WHERE caminho = ?", (str(caminho),)).fetchone()
    if linha:
        return linha[0]
    cur = con.execute("INSERT INTO fontes (caminho, tipo) VALUES (?, ?)", (str(caminho), tipo))
    return cur.lastrowid


def _agora() -> str:
    return datetime.now().isoformat(timespec="seconds")


def tipo_do_zip(infos: list[zipfile.ZipInfo]) -> str:
    """`zip_takeout` (com a pasta `Takeout/`) ou `zip_album` (zip de álbum fora do padrão)."""
    return "zip_takeout" if any(i.filename.startswith("Takeout/") for i in infos) else "zip_album"


def marcar_ilegivel(con, caminho: Path, stat, ordem: int, rodada: str, e: Exception) -> None:
    """Zip que não abre: registra no manifesto (sem arquivos) e grava."""
    fonte_id = _id_fonte(con, caminho, "zip")
    con.execute("DELETE FROM arquivos WHERE fonte_id = ?", (fonte_id,))
    con.execute(
        "UPDATE fontes SET tipo = 'zip', ordem = ?, tamanho = ?, mtime_ns = ?,"
        " impressao = NULL, situacao = 'ilegivel', repetido_de = NULL, arquivos = 0,"
        " corrompidos = 0, bytes = 0,"
        " erro = ?, verificado_em = ?, rodada = ? WHERE id = ?",
        (
            ordem,
            stat.st_size,
            stat.st_mtime_ns,
            "o zip está incompleto ou danificado; baixe esta parte de novo"
            + ("" if isinstance(e, zipfile.BadZipFile) else f" ({type(e).__name__}: {e})"),
            _agora(),
            rodada,
            fonte_id,
        ),
    )
    con.commit()


def marcar_repetido(
    con,
    fonte_id: int,
    tipo: str,
    stat,
    ordem: int,
    rodada: str,
    impressao: str,
    vistos: dict[str, int],
    infos: list[zipfile.ZipInfo],
) -> None:
    """Zip igual a outro já lido nesta rodada (baixado duas vezes): conta uma vez só."""
    con.execute("DELETE FROM arquivos WHERE fonte_id = ?", (fonte_id,))
    con.execute(
        "UPDATE fontes SET tipo = ?, ordem = ?, tamanho = ?, mtime_ns = ?, impressao = ?,"
        " situacao = 'repetido', repetido_de = ?, arquivos = ?, corrompidos = 0,"
        " bytes = ?, erro = NULL, verificado_em = ?, rodada = ? WHERE id = ?",
        (
            tipo,
            ordem,
            stat.st_size,
            stat.st_mtime_ns,
            impressao,
            vistos[impressao],
            len(infos),
            sum(i.file_size for i in infos),
            _agora(),
            rodada,
            fonte_id,
        ),
    )
    con.commit()


def _verificar_zip(
    con,
    caminho: Path,
    ordem: int,
    rodada: str,
    vistos: dict[str, int],
    refazer: bool,
    cancelar: Parada,
    medidor: Medidor,
) -> bool:
    """Verifica um zip e grava no manifesto. Devolve True se reaproveitou a verificação anterior."""
    stat = caminho.stat()
    try:
        zf = zipfile.ZipFile(caminho)
    except Exception as e:  # zip que não abre: registra e segue para o próximo
        marcar_ilegivel(con, caminho, stat, ordem, rodada, e)
        return False

    with zf:
        infos = [i for i in zf.infolist() if not i.is_dir()]
        tipo = tipo_do_zip(infos)
        impressao = _impressao(infos)
        fonte_id = _id_fonte(con, caminho, tipo)

        if impressao in vistos:
            marcar_repetido(con, fonte_id, tipo, stat, ordem, rodada, impressao, vistos, infos)
            return False
        vistos[impressao] = fonte_id

        anterior = con.execute(
            "SELECT tamanho, mtime_ns, impressao, situacao FROM fontes WHERE id = ?", (fonte_id,)
        ).fetchone()
        if not refazer and anterior == (stat.st_size, stat.st_mtime_ns, impressao, "integro"):
            con.execute(
                "UPDATE fontes SET ordem = ?, rodada = ? WHERE id = ?", (ordem, rodada, fonte_id)
            )
            con.commit()
            return True

        linhas = []
        corrompidos = 0
        medidor.ler_conteudo(sum(i.file_size for i in infos))
        for n, info in enumerate(infos, start=1):
            medidor.arquivos(n - 1, len(infos))
            integridade, sha, erro = _testar_entrada(zf, info, cancelar, medidor.leu)
            corrompidos += integridade != "ok"
            linhas.append(
                (fonte_id, info.filename, info.file_size, info.CRC, sha, integridade, erro)
            )
        medidor.arquivos(len(infos), len(infos))

    con.execute("DELETE FROM arquivos WHERE fonte_id = ?", (fonte_id,))
    con.executemany(
        "INSERT INTO arquivos (fonte_id, caminho, tamanho, crc, sha256, integridade, erro)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        linhas,
    )
    con.execute(
        "UPDATE fontes SET tipo = ?, ordem = ?, tamanho = ?, mtime_ns = ?, impressao = ?,"
        " situacao = ?, repetido_de = NULL, arquivos = ?, corrompidos = ?, bytes = ?, erro = NULL,"
        " verificado_em = ?, rodada = ? WHERE id = ?",
        (
            tipo,
            ordem,
            stat.st_size,
            stat.st_mtime_ns,
            impressao,
            "com_erros" if corrompidos else "integro",
            len(infos),
            corrompidos,
            sum(i.file_size for i in infos),
            _agora(),
            rodada,
            fonte_id,
        ),
    )
    con.commit()
    return False


def percorrer_pasta(
    pasta: Path, destino: Path, cancelar: Parada, erros: list[str]
) -> Iterator[tuple[str, os.stat_result | OSError]]:
    """(caminho relativo com `/`, stat ou o erro do stat) de cada arquivo da pasta solta.

    Pula as pastas do sistema, as escondidas e a biblioteca `destino`; subpasta que não abre vai
    para `erros`.
    """
    for raiz, subpastas, nomes in os.walk(pasta, onerror=lambda e: erros.append(str(e))):
        raiz_path = Path(raiz)
        subpastas[:] = [
            s
            for s in subpastas
            if not _ignorada(raiz_path / s) and not _mesmo_ou_dentro(raiz_path / s, destino)
        ]
        for nome in nomes:
            _checar(cancelar)
            arquivo = raiz_path / nome
            relativo = arquivo.relative_to(pasta).as_posix()
            try:
                yield relativo, arquivo.stat()
            except OSError as e:
                yield relativo, e


def _listar_pasta(
    con,
    pasta: Path,
    ordem: int,
    rodada: str,
    destino: Path,
    cancelar: Parada,
    medidor: Medidor,
) -> None:
    """Lista os arquivos de uma pasta solta (só leitura; o conteúdo é testado no passo 2).

    Arquivo que não mudou (mesmo tamanho e data) desde a listagem anterior guarda o SHA-256, o
    resultado da leitura e o tipo já descobertos, para o passo 2 não ler tudo de novo.
    """
    fonte_id = _id_fonte(con, pasta, "pasta")
    anteriores = {
        caminho: dados
        for caminho, *dados in con.execute(
            "SELECT caminho, tamanho, mtime_ns, sha256, integridade, erro, tipo, formato"
            " FROM arquivos WHERE fonte_id = ? AND mtime_ns IS NOT NULL",
            (fonte_id,),
        )
    }
    linhas = []
    erros: list[str] = []
    for relativo, stat in percorrer_pasta(pasta, destino, cancelar, erros):
        if isinstance(stat, OSError):
            linhas.append(
                (fonte_id, relativo, None, None, None, "erro_leitura", str(stat), None, None)
            )
            continue
        sha, integridade, erro, tipo, formato = None, None, None, None, None
        anterior = anteriores.get(relativo)
        if anterior is not None and anterior[:2] == [stat.st_size, stat.st_mtime_ns]:
            sha, integridade, erro, tipo, formato = anterior[2:]
        linhas.append(
            (
                fonte_id,
                relativo,
                stat.st_size,
                stat.st_mtime_ns,
                sha,
                integridade,
                erro,
                tipo,
                formato,
            )
        )
        if len(linhas) % 500 == 0:
            medidor.arquivos(len(linhas), 0)
    con.execute("DELETE FROM arquivos WHERE fonte_id = ?", (fonte_id,))
    con.executemany(
        "INSERT INTO arquivos (fonte_id, caminho, tamanho, mtime_ns, sha256, integridade, erro,"
        " tipo, formato) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        linhas,
    )
    con.execute(
        "UPDATE fontes SET tipo = 'pasta', ordem = ?, situacao = 'listada', arquivos = ?,"
        " corrompidos = 0, bytes = ?, erro = ?, verificado_em = ?, rodada = ? WHERE id = ?",
        (
            ordem,
            len(linhas),
            sum(linha[2] or 0 for linha in linhas),
            "; ".join(erros) or None,
            _agora(),
            rodada,
            fonte_id,
        ),
    )
    con.commit()


def verificar(
    pasta_zips: Path,
    destino: Path = DESTINO_PADRAO,
    pastas_soltas: Iterable[Path] = (),
    *,
    refazer: bool = False,
    cancelar: Parada = None,
    ao_progredir: ProgressoCallback | None = None,
) -> Resultado:
    """Passo 1: verifica os zips e lista as pastas soltas, gravando tudo no manifesto de `destino`.

    Zip já verificado e íntegro (mesmo tamanho, data e conteúdo) não é lido de novo, a menos que
    `refazer` seja verdadeiro. `cancelar` pode ser um `threading.Event` (só parar) ou um `Controle`
    (pausar, continuar e parar). Ao parar, levanta `Cancelado`; o que já terminou fica gravado e a
    próxima execução continua dali (o zip que estava no meio é lido de novo, desde o começo).
    """
    destino = Path(destino).resolve()
    zips, pastas = encontrar_entradas(pasta_zips, pastas_soltas, destino)
    total = len(zips) + len(pastas)
    rodada = datetime.now().isoformat(timespec="microseconds")
    reaproveitados: set[str] = set()
    vistos: dict[str, int] = {}
    tamanhos = [_tamanho(z) for z in zips]
    medidor = Medidor(total, sum(tamanhos), ao_progredir)

    con = manifesto.abrir(destino)
    try:
        for indice, (caminho, tamanho) in enumerate(zip(zips, tamanhos, strict=True), start=1):
            medidor.comecar(indice, caminho.name, tamanho)
            _checar(cancelar)
            if _verificar_zip(con, caminho, indice, rodada, vistos, refazer, cancelar, medidor):
                reaproveitados.add(str(caminho))
            medidor.terminar()
        for indice, pasta in enumerate(pastas, start=len(zips) + 1):
            medidor.comecar(indice, pasta.name)
            _checar(cancelar)
            _listar_pasta(con, pasta, indice, rodada, destino, cancelar, medidor)
        casamento.casar(con, rodada, lambda: _checar(cancelar))
        con.commit()
        resultado = _carregar(con, destino, rodada)
    except BaseException:
        con.rollback()
        raise
    finally:
        con.close()
    for fonte in resultado.fontes:
        fonte.reaproveitado = str(fonte.caminho) in reaproveitados
    return resultado


def _tamanho(caminho: Path) -> int:
    try:
        return caminho.stat().st_size
    except OSError:
        return 0  # o erro aparece na verificação do próprio zip


def _carregar(con, destino: Path, rodada: str) -> Resultado:
    return Resultado(
        manifesto.caminho(destino),
        rodada,
        carregar_fontes(con, rodada),
        casamento.resumo(con, rodada),
    )


def carregar_fontes(con, rodada: str) -> list[Fonte]:
    """Os zips e pastas soltas da `rodada`, na ordem, com os arquivos corrompidos de cada um."""
    linhas = con.execute(
        "SELECT f.id, f.caminho, f.tipo, f.situacao, f.arquivos, f.bytes, f.erro, r.caminho"
        " FROM fontes f LEFT JOIN fontes r ON r.id = f.repetido_de"
        " WHERE f.rodada = ? ORDER BY f.ordem",
        (rodada,),
    ).fetchall()
    fontes = []
    for fid, caminho, tipo, situacao, arquivos, nbytes, erro, repetido_de in linhas:
        corrompidos = con.execute(
            "SELECT caminho, erro FROM arquivos WHERE fonte_id = ?"
            " AND integridade IN ('corrompido', 'erro_leitura') ORDER BY id",
            (fid,),
        ).fetchall()
        fontes.append(
            Fonte(
                caminho=Path(caminho),
                tipo=tipo,
                situacao=situacao,
                arquivos=arquivos or 0,
                bytes=nbytes or 0,
                corrompidos=[(c, e or "") for c, e in corrompidos],
                repetido_de=Path(repetido_de) if repetido_de else None,
                erro=erro,
            )
        )
    return fontes


def ultimo_resultado(destino: Path) -> Resultado | None:
    """A última verificação gravada no manifesto de `destino`, ou None se nunca houve."""
    con = manifesto.abrir_se_existir(Path(destino).resolve())
    if con is None:
        return None
    try:
        linha = con.execute("SELECT MAX(rodada) FROM fontes").fetchone()
        if linha is None or linha[0] is None:
            return None
        return _carregar(con, Path(destino).resolve(), linha[0])
    finally:
        con.close()


def numero(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def tamanho_legivel(nbytes: int) -> str:
    for unidade, fator in (("GiB", 1024**3), ("MiB", 1024**2), ("KiB", 1024)):
        if nbytes >= fator:
            texto = f"{nbytes / fator:,.1f}"
            return texto.replace(",", "_").replace(".", ",").replace("_", ".") + f" {unidade}"
    return f"{nbytes} bytes"


def formatar_resumo(resultado: Resultado) -> list[str]:
    """Resumo em português simples, usado pela linha de comando e pela janela."""
    zips = resultado.zips
    contagem = {s: sum(1 for z in zips if z.situacao == s) for s in _SITUACOES_ZIP}
    usados = [z for z in zips if z.situacao in ("integro", "com_erros")]
    takeout = sum(1 for z in zips if z.tipo == "zip_takeout")
    album = sum(1 for z in zips if z.tipo == "zip_album")
    linhas = [
        f"Zips encontrados: {numero(len(zips))} ({_tipos_de_zip(takeout, album, len(zips))})",
        "  " + " · ".join(f"{_SITUACOES_ZIP[s]}: {numero(n)}" for s, n in contagem.items() if n)
        if zips
        else "  nenhum zip nesta pasta",
        f"Arquivos nos zips (sem contar os repetidos): "
        f"{numero(sum(z.arquivos for z in usados))} "
        f"({tamanho_legivel(sum(z.bytes for z in usados))})"
        f" · corrompidos: {numero(resultado.total_corrompidos)}",
    ]
    pastas = resultado.pastas
    if pastas:
        linhas.append(
            f"Pastas soltas (lidas depois dos zips): {len(pastas)}, com "
            f"{numero(sum(p.arquivos for p in pastas))} arquivos "
            f"({tamanho_legivel(sum(p.bytes for p in pastas))})"
        )
        linhas += [f"  - {p.caminho} ({numero(p.arquivos)} arquivos)" for p in pastas]
    avisos = _avisos(resultado)
    if resultado.casamento is not None:
        linhas_casamento, avisos_casamento = casamento.formatar(resultado.casamento, numero)
        linhas += linhas_casamento
        avisos = avisos_casamento + avisos
    if avisos:
        linhas.append("Atenção:")
        linhas += [f"  - {a}" for a in avisos[:MAX_PROBLEMAS_LISTADOS]]
        if len(avisos) > MAX_PROBLEMAS_LISTADOS:
            resto = len(avisos) - MAX_PROBLEMAS_LISTADOS
            linhas.append(f"  ... e mais {numero(resto)} (todos estão no manifesto)")
    if resultado.tem_problemas:
        linhas.append("Resultado: há problemas. Os arquivos corrompidos não serão copiados.")
    elif zips:
        linhas.append("Resultado: todos os zips estão íntegros.")
    linhas.append(f"Manifesto: {resultado.manifesto}")
    return linhas


def _tipos_de_zip(takeout: int, album: int, total: int) -> str:
    partes = [f"{takeout} do Takeout", f"{album} de álbum"]
    if total - takeout - album:
        partes.append(f"{total - takeout - album} que não abriu")
    return ", ".join(partes)


_SITUACOES_ZIP = {
    "integro": "íntegros",
    "com_erros": "com arquivos corrompidos",
    "ilegivel": "ilegíveis",
    "repetido": "repetidos (contados uma vez só)",
    None: "verificação interrompida",
}


def _avisos(resultado: Resultado) -> list[str]:
    avisos = []
    for fonte in resultado.fontes:
        nome = fonte.caminho.name
        if fonte.situacao == "ilegivel":
            avisos.append(f"zip ilegível: {nome}: {fonte.erro}")
        elif fonte.situacao == "repetido" and fonte.repetido_de is not None:
            avisos.append(
                f"zip repetido: {nome} é igual a {fonte.repetido_de.name} (não será usado)"
            )
        elif fonte.tipo == "pasta" and fonte.erro:
            avisos.append(f"pasta com itens que não abriram: {nome}: {fonte.erro}")
        avisos += [
            f"arquivo corrompido: {nome} → {arq}: {motivo}" for arq, motivo in fonte.corrompidos
        ]
    return avisos
