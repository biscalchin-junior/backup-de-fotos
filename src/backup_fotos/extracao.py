"""Passo 1 novo, "Conferir e extrair" (F-05, `docs/escopo-passos.md`): Etapa 3 do roteiro.

Lê cada zip e cada pasta solta **uma vez só** (hoje são 3 leituras: passos 1, 2 e 3) e, nessa
leitura, de cada arquivo:

- testa o CRC (o `zipfile` confere no fim) e calcula o SHA-256;
- descobre o tipo (pela extensão ou, sem extensão, pelos primeiros bytes);
- confere se a foto ou o vídeo está inteiro (`validacao.py`) e lê a data de dentro dele (EXIF da
  foto, `mvhd` do vídeo; `datas.py`); do JSON do Google lê o `photoTakenTime`;
- grava a foto ou o vídeo na **área escondida** da biblioteca (`.backup-fotos/extraidos/`, um
  arquivo por conteúdo, com o SHA-256 no nome), conferindo a cópia gravada pelo SHA-256 (regra 3).
  Conteúdo idêntico (mesmo SHA-256) é gravado uma vez só; o que já está na área ou na biblioteca é
  lido e conferido, mas não é gravado de novo. Foto com defeito não entra (fica no zip e vai para o
  relatório).

Espaço (regra 7): antes de começar, `estimar` mede pelo índice dos zips (sem ler o conteúdo) quanto
falta gravar; durante, se o livre do disco cair abaixo de 1 GiB de folga, o passo pausa sozinho e
avisa (`ao_encher`), ou para com `DiscoCheio` quando não há quem responda. O que terminou fica
gravado: rodar de novo continua dali, sem ler outra vez o que já foi lido.

No fim (Etapa 4): casa cada foto com o seu JSON (`casamento.py`), decide o estado de cada arquivo
(copiar, duplicata, corrompido, ignorado; `duplicatas.py`, a conta fecha: regra 4), escolhe a data
(EXIF → JSON → vídeo → nome) e **só troca de pasta** (mesmo disco, sem copiar de novo) o que é novo,
da área escondida para `AAAA\\MM - mês\\` (`organizacao.planejar`). Acrescentar: o que já está na
biblioteca nunca muda de lugar, e nome novo nunca repete um arquivo que já existe. Depois gera o
relatório e conta os originais de pastas soltas que podem ir para a quarentena (F-03): quem chama
faz a pergunta. A origem é só leitura (regra 1).

Vários núcleos (F-04, Etapa 6; `nucleos.py`): com `potencia`, cada arquivo é lido, conferido e
gravado na área por um processo; só o processo principal decide o que ler e grava no manifesto, e o
resultado é o mesmo de um núcleo só.
"""

from __future__ import annotations

import errno
import hashlib
import os
import posixpath
import re
import shutil
import time
import zipfile
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime
from functools import partial
from pathlib import Path

from backup_fotos import (
    casamento,
    conferencia,
    datas,
    duplicatas,
    inventario,
    manifesto,
    mover,
    nucleos,
    organizacao,
    partes,
    rearrumacao,
    validacao,
)
from backup_fotos.controle import Cancelado, Controle
from backup_fotos.inventario import Parada

BLOCO = inventario.BLOCO
AREA = "extraidos"  # dentro de `.backup-fotos`: o que já foi extraído e ainda não tem pasta
MARGEM_ESPACO = organizacao.MARGEM_ESPACO  # 1 GiB de folga no disco da biblioteca
GRAVAR_A_CADA = 2.0  # segundos entre uma gravação parcial do manifesto e outra
BYTES_JSON = 4 * 1024 * 1024  # o JSON do Google é pequeno; mais que isso não é lido para a data
MIDIAS = ("foto", "video")
DEFEITO = ("corrompido", "erro_leitura")
_SHA = re.compile(r"^[0-9a-f]{64}$")


class DiscoCheio(organizacao.SemEspaco):
    """O disco da biblioteca chegou a 1 GiB livre e não há quem escolha outro agora.

    O que já foi extraído fica guardado; liberar espaço e rodar de novo continua dali.
    """


class ErroDeGravacao(Exception):
    """A biblioteca não aceitou a gravação (sem ser falta de espaço): o passo para."""


class ParteDesconectada(ErroDeGravacao):
    """Uma parte da biblioteca (outro disco) não está ligada e não há quem a ligue agora."""


@dataclass
class Falta:
    """Aviso de disco cheio, para quem chama perguntar o que fazer (Etapa 5: outro disco)."""

    disco: str  # `C:\\`
    livre: int  # bytes livres agora
    faltam: int  # quanto ainda falta gravar (estimativa)
    parte: int = 1  # a parte da biblioteca que encheu
    raiz: Path | None = None  # a pasta dessa parte
    aviso: str = ""  # por que a última escolha não serviu


AoEncher = Callable[[Falta], None]
# Etapa 5: disco cheio. Devolve a pasta onde seguir (outro disco; a mesma pasta = "liberei espaço")
# ou None para parar ali. Roda no trabalho em segundo plano e espera a resposta.
EscolherParte = Callable[[Falta], "Path | None"]
# Etapa 5: partes da biblioteca que não estão ligadas; o passo já pausou e espera o "continuar".
AoFaltarParte = Callable[[list[partes.Parte]], None]
# Etapa 5: arquivos que sumiram da biblioteca; devolve se devem ser extraídos de novo.
ReporSumidas = Callable[[int], bool]


@dataclass
class Estimativa:
    """Quanto falta gravar, medido pelo índice dos zips (sem ler o conteúdo)."""

    arquivos: int = 0
    bytes: int = 0
    livre: int | None = None  # espaço livre no disco da biblioteca
    onde: Path | None = None  # a pasta (parte) em que o novo seria gravado

    @property
    def cabe(self) -> bool:
        return self.livre is None or not self.bytes or self.livre >= self.bytes + MARGEM_ESPACO


@dataclass
class Resultado:
    manifesto: Path
    destino: Path
    rodada: str
    estimativa: Estimativa
    fontes: list[inventario.Fonte] = field(default_factory=list)
    lidos: int = 0  # arquivos lidos agora (o que já tinha sido lido antes não conta)
    bytes_lidos: int = 0
    gravados: int = 0  # fotos e vídeos gravados agora na área escondida
    bytes_gravados: int = 0
    identicos: int = 0  # lidos e conferidos agora, mas o conteúdo já estava guardado
    corrompidos: int = 0  # lidos agora e com defeito (não foram gravados)
    pausas_por_espaco: int = 0
    falhas: list[tuple[str, str]] = field(default_factory=list)  # (arquivo, motivo)
    # fim do passo (Etapa 4)
    colocados: int = 0  # fotos e vídeos que trocaram de pasta agora (área → AAAA\\MM - mês)
    bytes_colocados: int = 0
    ja_na_biblioteca: int = 0  # fotos e vídeos desta leitura que já estavam na biblioteca
    refeitos: int = 0  # tinham sumido da biblioteca e foram extraídos de novo
    sem_lugar: list[tuple[str, str]] = field(default_factory=list)  # (arquivo, motivo)
    limpos_da_area: int = 0  # cópias da área que já estavam na biblioteca (apagadas da área)
    conferencia: conferencia.Resultado | None = None  # a conta de cada estado (regra 4)
    relatorio: Path | None = None
    erro_relatorio: str | None = None  # tudo foi extraído, mas o relatório não foi gerado
    quarentena: mover.Resultado | None = None  # originais de pastas soltas que podem sair
    # partes da biblioteca (Etapa 5)
    ativa: int = 1  # a parte onde os arquivos novos foram gravados
    partes_novas: int = 0  # partes criadas nesta execução (outro disco)
    mapa_das_partes: list[str] = field(default_factory=list)
    sumidas: int = 0  # arquivos que sumiram da biblioteca e não foram repostos (a pessoa recusou)


@dataclass
class _Lido:
    """O que a leitura única descobriu de um arquivo."""

    integridade: str  # ok | corrompido | erro_leitura
    erro: str | None = None
    sha256: str | None = None
    tipo: str | None = None
    formato: str | None = None
    conferencia: validacao.Resultado | None = None  # None = não conferido agora
    data: tuple[str | None, str | None] = (None, None)  # (data de dentro, origem)
    data_json: str | None = None
    gravou: bool = False  # a cópia inteira está no `.parcial`
    copia_confere: bool | None = None  # o `.parcial` relido bate; None = ainda não relido


class _FalhaNaGravacao(Exception):
    def __init__(self, erro: OSError) -> None:
        super().__init__(str(erro))
        self.erro = erro


@dataclass
class _Tarefa:
    """Um arquivo a ler: onde está e o que se esperava dele na hora de começar."""

    arquivo_id: int
    nome: str
    tamanho: int
    crc: int | None
    abrir: Callable  # no processo principal
    origem: tuple[str, int | None]  # (zip, posição) ou (arquivo solto, None): para outro processo
    previsto: str | None = None
    rapido: bool = False
    parcial: Path | None = None
    cheio: bool = False  # o disco recusou a gravação deste arquivo na tentativa anterior


def _agora() -> str:
    return datetime.now().isoformat(timespec="seconds")


def caminho_na_area(destino: Path, sha256: str) -> Path:
    """Onde fica, na área escondida, o conteúdo `sha256` já extraído."""
    return Path(destino) / manifesto.PASTA / AREA / sha256[:2] / sha256


def livre(caminho: Path) -> int | None:
    """Bytes livres no disco de `caminho` (None se não deu para medir)."""
    try:
        return shutil.disk_usage(organizacao._existente(Path(caminho))).free
    except OSError:
        return None


def _raizes(onde: Path | Iterable[Path]) -> list[Path]:
    return [Path(onde)] if isinstance(onde, str | Path) else [Path(r) for r in onde]


def _onde_na_area(onde: Path | Iterable[Path]) -> dict[str, Path]:
    """sha -> a pasta da parte em cuja área escondida o conteúdo está."""
    achados: dict[str, Path] = {}
    for raiz in _raizes(onde):
        area = raiz / manifesto.PASTA / AREA
        if not area.is_dir():
            continue
        for sub in area.iterdir():
            if not sub.is_dir():
                continue
            for arquivo in sub.iterdir():
                if _SHA.match(arquivo.name) and arquivo.is_file():
                    achados.setdefault(arquivo.name, raiz)
    return achados


def _na_area(onde: Path | Iterable[Path]) -> set[str]:
    return set(_onde_na_area(onde))


def _guardados(con, onde: Path | Iterable[Path]) -> set[str]:
    """Conteúdos que já estão guardados: na área escondida ou copiados para a biblioteca."""
    guardados = _na_area(onde)
    if con is not None:
        guardados |= {
            sha
            for (sha,) in con.execute("SELECT sha256 FROM biblioteca WHERE copiado_em IS NOT NULL")
        }
    return guardados


def _por_crc(con) -> dict[tuple[int, int], str]:
    """(CRC, tamanho) -> SHA-256 de cada arquivo de zip já lido sem defeito."""
    if con is None:
        return {}
    return {
        (crc, tamanho): sha
        for crc, tamanho, sha in con.execute(
            "SELECT crc, tamanho, sha256 FROM arquivos"
            " WHERE crc IS NOT NULL AND sha256 IS NOT NULL AND integridade = 'ok'"
        )
    }


def _talvez_midia(nome: str) -> bool:
    """Pelo nome: foto, vídeo ou sem extensão conhecida (só o conteúdo dirá)."""
    achado = casamento.tipo_pelo_nome(posixpath.basename(nome))
    return achado is None or achado[0] in MIDIAS


# ---------- espaço antes ----------


def _ligadas(con, destino: Path) -> dict[int, Path]:
    """As partes da biblioteca que estão ligadas agora (só a primeira, se não há outras)."""
    if con is None:
        return {1: Path(destino)}
    return partes.localizar(con, destino).ligadas


def estimar(
    pasta_zips: Path,
    destino: Path = inventario.DESTINO_PADRAO,
    pastas_soltas: Iterable[Path] = (),
    onde: Path | None = None,
) -> Estimativa:
    """Quanto falta gravar na biblioteca, pelo índice dos zips e pela lista das pastas soltas.

    Não lê o conteúdo de nada. Conta cada foto ou vídeo uma vez (mesmo CRC e tamanho) e deixa de
    fora o que já foi lido e não vai ser gravado (já guardado, com defeito ou que não é foto nem
    vídeo); arquivo sem extensão conhecida conta (só o conteúdo diz o que é). Pasta solta conta
    inteira, menos o arquivo que não mudou desde a última leitura e não vai ser gravado.
    `onde`: a pasta (parte) em que o novo será gravado, para medir o espaço livre; sem ela, a
    última parte da biblioteca. O que está guardado em qualquer parte ligada não conta.
    """
    destino = Path(destino).resolve()
    zips, pastas = inventario.encontrar_entradas(pasta_zips, pastas_soltas, destino)
    con = manifesto.abrir_se_existir(destino)
    try:
        ligadas = _ligadas(con, destino)
        guardados = _guardados(con, ligadas.values())
        lidos_fora: set[tuple[int, int]] = set()  # (CRC, tamanho) já lidos que não serão gravados
        anteriores: dict[tuple[str, str], tuple] = {}
        if con is not None:
            for (
                tipo_fonte,
                fonte,
                caminho,
                tamanho,
                mtime_ns,
                crc,
                sha,
                tipo,
                situacao,
            ) in con.execute(
                "SELECT f.tipo, f.caminho, a.caminho, a.tamanho, a.mtime_ns, a.crc, a.sha256,"
                " a.tipo, c.validacao FROM arquivos a JOIN fontes f ON f.id = a.fonte_id"
                " LEFT JOIN conteudos c ON c.sha256 = a.sha256"
                " WHERE a.integridade = 'ok' AND a.sha256 IS NOT NULL"
            ):
                fora = tipo not in MIDIAS or situacao == validacao.CORROMPIDO or sha in guardados
                if tipo_fonte == "pasta":
                    anteriores[(fonte, caminho)] = (tamanho, mtime_ns, fora)
                elif fora and crc is not None:
                    lidos_fora.add((crc, tamanho))
    finally:
        if con is not None:
            con.close()

    estimativa = Estimativa()
    vistos: set[tuple[int, int]] = set()
    for caminho in zips:
        try:
            with zipfile.ZipFile(caminho) as zf:
                infos = [i for i in zf.infolist() if not i.is_dir()]
        except Exception:
            continue  # zip que não abre: aparece como ilegível na extração
        for info in infos:
            chave = (info.CRC, info.file_size)
            if not _talvez_midia(info.filename) or chave in vistos:
                continue
            vistos.add(chave)
            if chave in lidos_fora:
                continue
            estimativa.arquivos += 1
            estimativa.bytes += info.file_size
    for pasta in pastas:
        for relativo, stat in inventario.percorrer_pasta(pasta, destino, None, []):
            if isinstance(stat, OSError) or not _talvez_midia(relativo):
                continue
            anterior = anteriores.get((str(pasta), relativo))
            if anterior == (stat.st_size, stat.st_mtime_ns, True):
                continue
            estimativa.arquivos += 1
            estimativa.bytes += stat.st_size
    estimativa.onde = Path(onde) if onde is not None else ligadas[max(ligadas)]
    estimativa.livre = livre(estimativa.onde)
    return estimativa


# ---------- resumos (janela) ----------

MAX_LISTADOS = 50


def formatar_estimativa(estimativa: Estimativa) -> list[str]:
    """O que falta gravar, antes de começar."""
    numero, tamanho = inventario.numero, inventario.tamanho_legivel
    if not estimativa.arquivos:
        return ["Nada novo para gravar: só conferir se a biblioteca está completa."]
    linhas = [
        f"Falta gravar até {numero(estimativa.arquivos)} fotos e vídeos "
        f"({tamanho(estimativa.bytes)})."
    ]
    if estimativa.livre is not None:
        linhas.append(f"Livre no disco da biblioteca: {tamanho(estimativa.livre)}.")
    return linhas


def formatar_conta(conta: conferencia.Resultado) -> list[str]:
    """Para onde foi cada arquivo (regra 4: a conta fecha)."""
    numero = inventario.numero
    s = conta.situacoes
    linhas = [
        "Conta de cada arquivo:",
        f"  fotos e vídeos diferentes: {numero(conta.copiar_fotos)} fotos e "
        f"{numero(conta.copiar_videos)} vídeos",
        f"  repetidos (guardados uma vez só): {numero(s[duplicatas.DUPLICATA])}",
        f"  corrompidos (não entram): {numero(s[duplicatas.CORROMPIDO])}",
        f"  ignorados (JSON e outros): {numero(s[duplicatas.IGNORADO])}",
    ]
    if conta.conta_fecha:
        linhas.append(f"  a conta fecha: {numero(conta.total)} arquivos")
    else:
        linhas.append(
            f"  ATENÇÃO: a conta não fecha: {numero(conta.total)} arquivos, mas só "
            f"{numero(sum(s.values()))} têm estado. Rode o passo 1 de novo."
        )
    return linhas


def formatar_resumo(resultado: Resultado) -> list[str]:
    """O que o passo fez, em português simples."""
    numero, tamanho = inventario.numero, inventario.tamanho_legivel
    linhas = [
        f"Conferir e extrair: biblioteca em {resultado.destino}",
        f"  lidos agora: {numero(resultado.lidos)} arquivos ({tamanho(resultado.bytes_lidos)})",
        f"  novos, postos nas pastas de ano e mês: {numero(resultado.colocados)} "
        f"({tamanho(resultado.bytes_colocados)})",
        f"  já estavam na biblioteca (não mudam de lugar): {numero(resultado.ja_na_biblioteca)}",
    ]
    if resultado.refeitos:
        linhas.append(f"  tinham sumido e foram extraídos de novo: {numero(resultado.refeitos)}")
    if resultado.sumidas:
        linhas.append(
            f"  sumiram da biblioteca e NÃO foram extraídos de novo (a pedido): "
            f"{numero(resultado.sumidas)}; para trazê-los de volta, rode o passo 1 e aceite"
        )
    if resultado.partes_novas:
        linhas.append(
            f"  partes novas da biblioteca (outro disco): {numero(resultado.partes_novas)}"
        )
    linhas += [f"  {t}" if i else t for i, t in enumerate(resultado.mapa_das_partes)]
    if resultado.conferencia is not None:
        linhas += formatar_conta(resultado.conferencia)
        corrompidos = resultado.conferencia.corrompidos
        if corrompidos:
            linhas.append("Corrompidos:")
            linhas += [f"  - {f} → {a}: {m}" for f, a, m in corrompidos[:MAX_LISTADOS]]
            if len(corrompidos) > MAX_LISTADOS:
                linhas.append(f"  ... e mais {numero(len(corrompidos) - MAX_LISTADOS)}")
    for titulo, lista in (
        ("ficaram sem lugar", resultado.sem_lugar),
        ("falharam", resultado.falhas),
    ):
        if lista:
            linhas.append(f"Atenção, {numero(len(lista))} {titulo} (rode o passo 1 de novo):")
            linhas += [f"  - {a}: {m}" for a, m in lista[:MAX_LISTADOS]]
            if len(lista) > MAX_LISTADOS:
                linhas.append(f"  ... e mais {numero(len(lista) - MAX_LISTADOS)}")
    if resultado.erro_relatorio:
        linhas.append(
            f"O relatório não foi gerado ({resultado.erro_relatorio}); use “Ver o relatório”."
        )
    if resultado.relatorio is not None:
        linhas.append(f"Relatório: {resultado.relatorio}")
    return linhas


# ---------- a leitura única ----------


def _data_de_dentro(
    tipo: str, cabecalho: bytes, inteiro: bytes | None, tamanho: int
) -> tuple[str | None, str | None]:
    """(data, origem) de dentro da foto ou do vídeo; o mesmo que `organizacao._data_do_conteudo`."""
    try:
        if tipo == "video":
            texto, origem = datas.para_texto(datas.data_do_video(cabecalho)), datas.VIDEO
        else:
            try:
                data = datas.data_do_exif(cabecalho, inteiro=len(cabecalho) < datas.BYTES_CABECALHO)
            except datas.FaltaDados:
                data = None
                if inteiro is not None and tamanho <= datas.LIMITE_LEITURA_INTEIRA:
                    data = datas.data_do_exif(inteiro, inteiro=True)
            texto, origem = datas.para_texto(data), datas.EXIF
    except Exception:  # dado estranho no cabeçalho: segue sem data de dentro
        return None, None
    return texto, origem if texto else None


def _ler(
    abrir: Callable,
    nome: str,
    tamanho: int,
    rapido: bool,
    parcial: Path | None,
    checar: Callable,
    ao_ler: Callable,
) -> _Lido:
    """A leitura única. `rapido`: o conteúdo já foi conferido e guardado; só CRC e SHA-256."""
    h = hashlib.sha256()
    lido = _Lido("ok")
    saida = None
    inicio = b""
    try:
        with abrir() as aberto:
            bloco = aberto.read(BLOCO)
            inicio = bloco[: validacao.BYTES_INICIO]
            lido.tipo, lido.formato = casamento.tipo_pelo_nome(
                posixpath.basename(nome)
            ) or casamento.tipo_pelo_conteudo(inicio)
            conferir = lido.tipo in MIDIAS and not rapido
            inteira = conferir and validacao.le_inteira(inicio, tamanho)
            guardar = inteira or (
                conferir and lido.tipo == "foto" and tamanho <= datas.LIMITE_LEITURA_INTEIRA
            )
            fluxo = validacao.ConferenciaEmFluxo(inicio) if conferir and not inteira else None
            partes: list[bytes] = []
            cabecalho = bytearray()
            do_json = bytearray()
            if lido.tipo in MIDIAS and parcial is not None:
                try:
                    saida = open(parcial, "wb")
                except OSError as e:
                    raise _FalhaNaGravacao(e) from e
            total = 0
            while bloco:
                h.update(bloco)
                total += len(bloco)
                if guardar:
                    partes.append(bloco)
                elif conferir and len(cabecalho) < datas.BYTES_CABECALHO:
                    cabecalho += bloco[: datas.BYTES_CABECALHO - len(cabecalho)]
                if fluxo is not None:
                    fluxo.alimentar(bloco)
                if lido.tipo == "json" and len(do_json) < BYTES_JSON:
                    do_json += bloco[: BYTES_JSON - len(do_json)]
                if saida is not None:
                    try:
                        saida.write(bloco)
                    except OSError as e:
                        raise _FalhaNaGravacao(e) from e
                ao_ler(len(bloco))
                checar()
                bloco = aberto.read(BLOCO)
        if saida is not None:
            try:
                saida.close()
            except OSError as e:
                raise _FalhaNaGravacao(e) from e
    except (Cancelado, _FalhaNaGravacao):
        raise
    except Exception as e:  # CRC errado, zip danificado, arquivo que não abre: nada some
        lido.integridade, lido.erro = inventario.defeito(e)
        if lido.tipo is None:
            lido.tipo, lido.formato = casamento.tipo_pelo_nome(
                posixpath.basename(nome)
            ) or casamento.tipo_pelo_conteudo(inicio)
        return lido
    finally:
        if saida is not None:
            saida.close()

    lido.sha256 = h.hexdigest()
    lido.gravou = saida is not None
    if conferir:
        if inteira:
            dados = b"".join(partes)
            lido.conferencia = validacao.validar_foto(dados, lido.formato)
        else:
            dados = b"".join(partes) if guardar else None
            lido.conferencia = validacao.vazio_ou_falso(inicio, total, lido.formato) or fluxo.fim(
                total
            )
        if lido.conferencia[0] != validacao.CORROMPIDO:
            lido.data = _data_de_dentro(
                lido.tipo,
                dados[: datas.BYTES_CABECALHO] if dados is not None else bytes(cabecalho),
                dados,
                tamanho,
            )
    if lido.tipo == "json":
        lido.data_json = datas.para_texto(datas.data_do_json(bytes(do_json))) or ""
    return lido


def _copia_confere(parcial: Path, sha256: str, checar: Callable) -> bool:
    """Relê a cópia gravada e compara pelo SHA-256 (regra 3)."""
    return organizacao._hash_do_arquivo(parcial, checar, lambda n: None) == sha256


_zip_aberto: tuple[tuple, zipfile.ZipFile, list] | None = None  # um por processo da equipe


def _abrir_no_processo(origem: tuple[str, int | None]) -> Callable:
    """Como abrir, num processo da equipe, o arquivo de `origem`."""
    global _zip_aberto
    caminho, posicao = origem
    if posicao is None:
        return partial(open, caminho, "rb")

    def abrir():
        global _zip_aberto
        stat = os.stat(caminho)
        chave = (caminho, stat.st_size, stat.st_mtime_ns)
        if _zip_aberto is None or _zip_aberto[0] != chave:
            if _zip_aberto is not None:
                _zip_aberto[1].close()
                _zip_aberto = None
            zf = zipfile.ZipFile(caminho)
            _zip_aberto = (chave, zf, [i for i in zf.infolist() if not i.is_dir()])
        _, zf, infos = _zip_aberto
        return zf.open(infos[posicao])

    return abrir


def _ler_no_processo(
    origem: tuple[str, int | None],
    nome: str,
    tamanho: int,
    rapido: bool,
    parcial: Path | None,
) -> tuple[_Lido | None, tuple[int | None, str] | None]:
    """A tarefa de um processo da equipe: lê, confere, grava e relê a cópia. Não decide nada.

    Devolve (o que descobriu, None) ou (None, (errno, mensagem)) quando a gravação falhou.
    """
    nucleos.checar()
    try:
        lido = _ler(
            _abrir_no_processo(origem),
            nome,
            tamanho,
            rapido,
            parcial,
            nucleos.checar,
            nucleos.leu,
        )
    except _FalhaNaGravacao as e:
        return None, (e.erro.errno, str(e.erro))
    if (
        lido.gravou
        and lido.integridade == "ok"
        and (lido.conferencia is None or lido.conferencia[0] != validacao.CORROMPIDO)
    ):
        try:
            lido.copia_confere = _copia_confere(parcial, lido.sha256, nucleos.checar)
        except OSError:
            lido.copia_confere = False  # o principal copia de novo, conferindo
    return lido, None


class _Extracao:
    """O estado de uma execução do passo: o que já está guardado e o que foi conferido."""

    def __init__(
        self,
        con,
        destino: Path,
        rodada: str,
        refazer: bool,
        cancelar: Parada,
        ao_encher: AoEncher | None,
        medidor: inventario.Medidor,
        resultado: Resultado,
        equipe: nucleos.Equipe | None = None,
        raizes: dict[int, Path] | None = None,
        ativa: int = 1,
        escolher_parte: EscolherParte | None = None,
    ) -> None:
        self.equipe = equipe
        self.raizes = raizes if raizes is not None else {1: destino}  # número da parte -> pasta
        self.ativa = ativa  # a parte onde se grava agora
        self.escolher_parte = escolher_parte
        self.na_equipe: dict[tuple[int, int], int] = {}  # (CRC, tamanho) sendo lido agora
        self.reservado = 0  # bytes que os processos ainda estão gravando
        self.feitos = 0
        self.con = con
        self.destino = destino
        self.rodada = rodada
        self.refazer = refazer
        self.cancelar = cancelar
        self.ao_encher = ao_encher
        self.medidor = medidor
        self.resultado = resultado
        self.guardados = _guardados(con, self.raizes.values())
        # o que foi conferido antes: sha -> (validação, data já lida?)
        self.conteudos: dict[str, tuple[str, bool]] = {}
        self.por_crc: dict[tuple[int, int], str] = {}
        if not refazer:
            self.conteudos = {
                sha: (situacao, lida is not None)
                for sha, situacao, lida in con.execute(
                    "SELECT sha256, validacao, data_lida_em FROM conteudos"
                )
            }
            self.por_crc = _por_crc(con)
        self.ultimo_commit = time.monotonic()
        self.parciais = 0

    # ----- partes da biblioteca (Etapa 5) -----

    @property
    def atual(self) -> Path:
        """A pasta da parte onde se grava agora."""
        return self.raizes[self.ativa]

    @property
    def area(self) -> Path:
        return self.atual / manifesto.PASTA / AREA

    def _mudar_de_parte(self, falta: Falta) -> None:
        """Disco cheio: pergunta onde seguir. Outro disco vira a parte seguinte da biblioteca."""
        while True:
            escolhida = self.escolher_parte(falta)
            if escolhida is None:
                raise Cancelado()  # "parar aqui": o que terminou fica guardado
            try:
                self.usar(Path(escolhida))
            except (partes.ParteInvalida, OSError) as e:
                falta.aviso = str(e)
                continue
            return

    def usar(self, escolhida: Path) -> None:
        """Passa a gravar em `escolhida`: uma parte que já existe ou, se for outra pasta, a nova."""
        for numero, raiz in self.raizes.items():
            if raiz.resolve() == escolhida.resolve():
                self.ativa = numero
                return
        parte = partes.nova_parte(self.con, self.destino, escolhida)
        self.raizes[parte.numero] = Path(parte.raiz)
        self.ativa = parte.numero
        self.resultado.partes_novas += 1
        partes.gravar_mapa(self.con, self.raizes)

    # ----- pontos seguros, gravação e espaço -----

    def checar(self) -> None:
        inventario._checar(self.cancelar)

    def ao_ler(self, nbytes: int) -> None:
        self.resultado.bytes_lidos += nbytes
        self.medidor.leu(nbytes)

    def talvez_gravar(self) -> None:
        if time.monotonic() - self.ultimo_commit >= GRAVAR_A_CADA:
            self.con.commit()
            self.ultimo_commit = time.monotonic()

    def limpar_parciais(self) -> None:
        """Cópia pela metade de uma execução que caiu no meio (nunca é um arquivo terminado)."""
        for raiz in self.raizes.values():
            area = raiz / manifesto.PASTA / AREA
            if area.is_dir():
                for parcial in area.glob("*" + organizacao.SUFIXO_PARCIAL):
                    parcial.unlink(missing_ok=True)

    def _novo_parcial(self) -> Path:
        self.area.mkdir(parents=True, exist_ok=True)
        self.parciais += 1
        return self.area / f"lendo-{os.getpid()}-{self.parciais}{organizacao.SUFIXO_PARCIAL}"

    def esperar_espaco(self, tamanho: int, cheio: bool = False) -> None:
        """Antes de gravar: com menos de 1 GiB de folga, pausa e avisa (ou para com DiscoCheio).

        `cheio`: o disco recusou uma gravação por falta de espaço, mesmo que a conta diga que cabe.
        """
        while True:
            agora = livre(self.atual)
            if not cheio and (agora is None or agora - tamanho >= MARGEM_ESPACO):
                return
            cheio = False
            falta = Falta(
                disco=self.atual.anchor or str(self.atual),
                livre=agora or 0,
                faltam=max(
                    tamanho, self.resultado.estimativa.bytes - self.resultado.bytes_gravados
                ),
                parte=self.ativa,
                raiz=self.atual,
            )
            self.resultado.pausas_por_espaco += 1
            self.con.commit()  # o que terminou fica guardado antes da pausa
            if self.escolher_parte is not None and isinstance(self.cancelar, Controle):
                self._mudar_de_parte(falta)
                continue
            if self.ao_encher is None or not isinstance(self.cancelar, Controle):
                raise DiscoCheio(
                    f"O disco {falta.disco} da biblioteca encheu (livre: "
                    f"{inventario.tamanho_legivel(falta.livre)}; é preciso deixar 1 GiB de "
                    f"folga; faltam cerca de {inventario.tamanho_legivel(falta.faltam)}). O que "
                    "já foi extraído ficou guardado; libere espaço e rode de novo."
                )
            self.cancelar.pausar()
            self.ao_encher(falta)
            self.cancelar.checar()  # espera o "continuar" (ou levanta Cancelado no "parar aqui")

    # ----- o que falta ler -----

    def _completo(self, sha: str | None) -> bool:
        """Conteúdo conferido (sem defeito) e com a data de dentro já lida."""
        conferido = self.conteudos.get(sha) if sha else None
        return conferido is not None and conferido[0] != validacao.CORROMPIDO and conferido[1]

    def pendente(
        self, sha: str | None, integridade: str | None, tipo: str | None, data_json: str | None
    ) -> bool:
        """Se o arquivo ainda precisa ser lido (nunca foi, ou ficou faltando alguma parte)."""
        if integridade is None or tipo is None:
            return True
        if integridade in DEFEITO:
            return False
        if tipo == "json":
            return data_json is None
        if tipo not in MIDIAS:
            return False
        # o que deu defeito é conferido de novo: o verificador pode ter melhorado (F-07)
        return not self._completo(sha) or sha not in self.guardados

    # ----- um arquivo -----

    def arquivo(self, abrir: Callable, nome: str, tamanho: int, crc: int | None) -> _Lido:
        """Lê um arquivo uma vez, guarda o que descobriu e grava a foto ou o vídeo na área."""
        previsto, rapido, gravar = self._planejar(nome, tamanho, crc)
        cheio = False
        while True:
            parcial = None
            if gravar:
                self.esperar_espaco(tamanho, cheio)
                parcial = self._novo_parcial()
            try:
                lido = _ler(abrir, nome, tamanho, rapido, parcial, self.checar, self.ao_ler)
            except _FalhaNaGravacao as e:
                parcial.unlink(missing_ok=True)
                if e.erro.errno != errno.ENOSPC:
                    raise self._erro_de_gravacao(e.erro) from e
                cheio = True  # o disco encheu no meio do arquivo: espera espaço e lê de novo
                continue
            except BaseException:
                if parcial is not None:
                    parcial.unlink(missing_ok=True)
                raise
            break
        feito = self._aplicar(lido, abrir, nome, tamanho, crc, previsto, rapido, parcial)
        return feito if feito is not None else self.arquivo(abrir, nome, tamanho, crc)

    def _planejar(self, nome: str, tamanho: int, crc: int | None) -> tuple[str | None, bool, bool]:
        """(SHA-256 que se espera, se basta CRC e SHA-256, se grava uma cópia na área)."""
        previsto = self.por_crc.get((crc, tamanho)) if crc is not None else None
        rapido = previsto in self.guardados and self._completo(previsto)
        return previsto, rapido, _talvez_midia(nome) and previsto not in self.guardados

    def _erro_de_gravacao(self, e: object) -> ErroDeGravacao:
        return ErroDeGravacao(f"Não deu para gravar na biblioteca ({self.area}): {e}")

    def _aplicar(
        self,
        lido: _Lido,
        abrir: Callable,
        nome: str,
        tamanho: int,
        crc: int | None,
        previsto: str | None,
        rapido: bool,
        parcial: Path | None,
    ) -> _Lido | None:
        """Guarda o que a leitura descobriu. None = tem de ler de novo, inteiro."""
        self.resultado.lidos += 1
        try:
            return self._depois_de_ler(lido, abrir, nome, tamanho, crc, previsto, rapido, parcial)
        finally:
            if parcial is not None:
                parcial.unlink(missing_ok=True)

    def _depois_de_ler(
        self,
        lido: _Lido,
        abrir: Callable,
        nome: str,
        tamanho: int,
        crc: int | None,
        previsto: str | None,
        rapido: bool,
        parcial: Path | None,
    ) -> _Lido | None:
        if lido.integridade != "ok" or lido.tipo not in MIDIAS:
            self.resultado.corrompidos += lido.integridade != "ok"
            return lido
        sha = lido.sha256
        if rapido and sha != previsto:
            # mesmo CRC e tamanho de outra foto, mas outro conteúdo (raríssimo): lê de novo, inteiro
            self.por_crc.pop((crc, tamanho), None)
            self.resultado.lidos -= 1
            return None
        if lido.conferencia is not None:
            situacao, motivo, como = lido.conferencia
            texto, origem = lido.data
            agora = _agora()
            self.con.execute(
                "INSERT OR REPLACE INTO conteudos (sha256, validacao, motivo, testado_com,"
                " testado_em, data_conteudo, origem_conteudo, data_lida_em)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    sha,
                    situacao,
                    motivo,
                    como,
                    agora,
                    texto,
                    origem,
                    agora if situacao != validacao.CORROMPIDO else None,
                ),
            )
            self.conteudos[sha] = (situacao, situacao != validacao.CORROMPIDO)
        if not self._completo(sha):
            self.resultado.corrompidos += 1
            return lido
        if crc is not None:
            self.por_crc[(crc, tamanho)] = sha
        if sha in self.guardados:
            self.resultado.identicos += 1
            return lido
        self._guardar(lido, abrir, nome, tamanho, parcial)
        return lido

    def _guardar(
        self, lido: _Lido, abrir: Callable, nome: str, tamanho: int, parcial: Path | None
    ) -> None:
        """Dá o nome final à cópia conferida (ou copia de novo, conferindo, se ela não serve)."""
        sha = lido.sha256
        motivo = None
        try:
            confere = lido.copia_confere
            if confere is None and lido.gravou and parcial is not None:
                confere = _copia_confere(parcial, sha, self.checar)
            if confere and parcial is not None:
                # a cópia fica na parte onde foi gravada (a do `.parcial`)
                final = parcial.parent / sha[:2] / sha
                final.parent.mkdir(parents=True, exist_ok=True)
                os.replace(parcial, final)
            else:
                # a cópia feita durante a leitura não existe ou não bateu: copia de novo
                if parcial is not None:
                    parcial.unlink(missing_ok=True)
                cheio = False
                while True:
                    self.esperar_espaco(tamanho, cheio)
                    final = caminho_na_area(self.atual, sha)  # a parte pode ter mudado na espera
                    try:
                        motivo = organizacao.copiar_conferido(
                            abrir, final, sha, None, checar=self.checar
                        )
                        break
                    except OSError as e:
                        if e.errno != errno.ENOSPC:
                            raise
                        cheio = True
        except Cancelado:
            raise
        except OSError as e:
            raise self._erro_de_gravacao(e) from e
        except Exception as e:  # a origem não abriu na segunda leitura: fica para a próxima
            motivo = f"{type(e).__name__}: {e}"
        if motivo is not None:
            self.resultado.falhas.append((nome, motivo))
            return
        self.guardados.add(sha)
        self.resultado.gravados += 1
        self.resultado.bytes_gravados += tamanho

    def gravar_linha(self, arquivo_id: int, lido: _Lido) -> None:
        self.con.execute(
            "UPDATE arquivos SET sha256 = ?, integridade = ?, erro = ?, tipo = ?, formato = ?,"
            " data_json = ? WHERE id = ?",
            (
                lido.sha256,
                lido.integridade,
                lido.erro,
                lido.tipo,
                lido.formato,
                lido.data_json,
                arquivo_id,
            ),
        )
        self.talvez_gravar()

    # ----- vários arquivos -----

    def lote(self, tarefas: list[_Tarefa]) -> None:
        """Lê os arquivos que faltam de uma fonte: um por vez, ou na equipe de processos."""
        self.feitos, total = 0, len(tarefas)
        if self.equipe is None:
            for t in tarefas:
                self.medidor.arquivos(self.feitos, total)
                self.checar()
                self.gravar_linha(t.arquivo_id, self.arquivo(t.abrir, t.nome, t.tamanho, t.crc))
                self.feitos += 1
        else:
            self.na_equipe.clear()
            self.reservado = 0
            try:
                self.equipe.executar(
                    tarefas,
                    _ler_no_processo,
                    partial(self._preparar, total=total),
                    self._receber,
                    self._caiu,
                )
            finally:
                self.limpar_parciais()  # processo que caiu ou parou pode deixar cópia pela metade
        self.medidor.arquivos(total, total)

    def _preparar(self, t: _Tarefa, em_voo: int, total: int):
        """O mesmo que `arquivo` decide antes de ler, agora para entregar a um processo."""
        self.medidor.arquivos(self.feitos, total)
        if em_voo == 0:  # nada em voo (inclusive depois de um processo cair): zera as contas
            self.na_equipe.clear()
            self.reservado = 0
        chave = (t.crc, t.tamanho)
        if t.crc is not None and chave in self.na_equipe:
            return nucleos.ADIAR  # outro processo está lendo o mesmo conteúdo: espera o resultado
        t.previsto, t.rapido, gravar = self._planejar(t.nome, t.tamanho, t.crc)
        t.parcial = None
        if gravar:
            agora = livre(self.atual)
            sem_folga = agora is not None and agora - self.reservado - t.tamanho < MARGEM_ESPACO
            if em_voo and (sem_folga or t.cheio):
                return nucleos.ESPERAR  # deixa os outros terminarem antes de pausar
            self.esperar_espaco(t.tamanho, t.cheio)
            t.cheio = False
            t.parcial = self._novo_parcial()
            self.reservado += t.tamanho
        if t.crc is not None:
            self.na_equipe[chave] = t.arquivo_id
        return t.origem, t.nome, t.tamanho, t.rapido, t.parcial

    def _soltar(self, t: _Tarefa) -> None:
        if t.crc is not None:
            self.na_equipe.pop((t.crc, t.tamanho), None)
        if t.parcial is not None:
            self.reservado -= t.tamanho

    def _receber(self, t: _Tarefa, retorno: tuple) -> bool:
        self._soltar(t)
        lido, falha = retorno
        if falha is not None:
            t.parcial.unlink(missing_ok=True)
            numero, mensagem = falha
            if numero != errno.ENOSPC:
                raise self._erro_de_gravacao(mensagem)
            t.cheio = True  # o disco encheu no meio do arquivo: espera espaço e lê de novo
            return False
        feito = self._aplicar(
            lido, t.abrir, t.nome, t.tamanho, t.crc, t.previsto, t.rapido, t.parcial
        )
        if feito is None:
            return False
        self.gravar_linha(t.arquivo_id, feito)
        self.feitos += 1
        return True

    def _caiu(self, t: _Tarefa) -> None:
        """Arquivo que derruba o processo que o lê: anota e segue; nada some (regra 4)."""
        self._soltar(t)
        motivo = "a leitura deste arquivo derrubou o programa"
        lido = _Lido("erro_leitura", motivo)
        lido.tipo, lido.formato = casamento.tipo_pelo_nome(posixpath.basename(t.nome)) or (
            "outro",
            None,
        )
        self.resultado.lidos += 1
        self.resultado.corrompidos += lido.tipo in MIDIAS
        self.gravar_linha(t.arquivo_id, lido)
        self.feitos += 1

    # ----- um zip, uma pasta -----

    def zip(self, caminho: Path, ordem: int, vistos: dict[str, int]) -> bool:
        """Lê o que falta do zip. Devolve True se nada faltava (o zip já tinha sido lido)."""
        con = self.con
        stat = caminho.stat()
        try:
            zf = zipfile.ZipFile(caminho)
        except Exception as e:  # zip que não abre: registra e segue para o próximo
            inventario.marcar_ilegivel(con, caminho, stat, ordem, self.rodada, e)
            return False
        with zf:
            infos = [i for i in zf.infolist() if not i.is_dir()]
            tipo = inventario.tipo_do_zip(infos)
            impressao = inventario._impressao(infos)
            fonte_id = inventario._id_fonte(con, caminho, tipo)
            if impressao in vistos:
                inventario.marcar_repetido(
                    con, fonte_id, tipo, stat, ordem, self.rodada, impressao, vistos, infos
                )
                return False
            vistos[impressao] = fonte_id

            (anterior,) = con.execute(
                "SELECT impressao FROM fontes WHERE id = ?", (fonte_id,)
            ).fetchone()
            linhas = self._linhas(fonte_id) if anterior == impressao and not self.refazer else []
            if [linha[1] for linha in linhas] != [i.filename for i in infos]:
                con.execute("DELETE FROM arquivos WHERE fonte_id = ?", (fonte_id,))
                con.executemany(
                    "INSERT INTO arquivos (fonte_id, caminho, tamanho, crc) VALUES (?, ?, ?, ?)",
                    [(fonte_id, i.filename, i.file_size, i.CRC) for i in infos],
                )
                linhas = self._linhas(fonte_id)
            con.execute(
                "UPDATE fontes SET tipo = ?, ordem = ?, tamanho = ?, mtime_ns = ?, impressao = ?,"
                " situacao = NULL, repetido_de = NULL, arquivos = ?, corrompidos = NULL,"
                " bytes = ?, erro = NULL, rodada = ? WHERE id = ?",
                (
                    tipo,
                    ordem,
                    stat.st_size,
                    stat.st_mtime_ns,
                    impressao,
                    len(infos),
                    sum(i.file_size for i in infos),
                    self.rodada,
                    fonte_id,
                ),
            )
            con.commit()
            faltam = [
                _Tarefa(
                    linha[0],
                    info.filename,
                    info.file_size,
                    info.CRC,
                    partial(zf.open, info),
                    (str(caminho), posicao),
                )
                for posicao, (linha, info) in enumerate(zip(linhas, infos, strict=True))
                if self.pendente(*linha[2:])
            ]
            self.medidor.ler_conteudo(sum(t.tamanho for t in faltam))
            self.lote(faltam)
        (corrompidos,) = con.execute(
            "SELECT COUNT(*) FROM arquivos WHERE fonte_id = ? AND integridade IN (?, ?)",
            (fonte_id, *DEFEITO),
        ).fetchone()
        con.execute(
            "UPDATE fontes SET situacao = ?, corrompidos = ?, verificado_em = ? WHERE id = ?",
            ("com_erros" if corrompidos else "integro", corrompidos, _agora(), fonte_id),
        )
        con.commit()
        self.ultimo_commit = time.monotonic()
        return not faltam

    def _linhas(self, fonte_id: int) -> list[tuple]:
        return self.con.execute(
            "SELECT id, caminho, sha256, integridade, tipo, data_json"
            " FROM arquivos WHERE fonte_id = ? ORDER BY id",
            (fonte_id,),
        ).fetchall()

    def pasta(self, pasta: Path, ordem: int) -> None:
        """Lista a pasta solta e lê, uma vez, cada arquivo novo ou que mudou desde a última vez."""
        con = self.con
        fonte_id = inventario._id_fonte(con, pasta, "pasta")
        anteriores = {}
        if not self.refazer:
            anteriores = {
                caminho: dados
                for caminho, *dados in con.execute(
                    "SELECT caminho, tamanho, mtime_ns, sha256, integridade, erro, tipo, formato,"
                    " data_json FROM arquivos WHERE fonte_id = ? AND mtime_ns IS NOT NULL",
                    (fonte_id,),
                )
            }
        linhas = []
        erros: list[str] = []
        for relativo, stat in inventario.percorrer_pasta(pasta, self.destino, self.cancelar, erros):
            if isinstance(stat, OSError):
                linhas.append(
                    (fonte_id, relativo, None, None, None, "erro_leitura", str(stat)) + (None,) * 3
                )
                continue
            guardado = (None,) * 6
            anterior = anteriores.get(relativo)
            if anterior is not None and anterior[:2] == [stat.st_size, stat.st_mtime_ns]:
                guardado = tuple(anterior[2:])
            linhas.append((fonte_id, relativo, stat.st_size, stat.st_mtime_ns, *guardado))
            if len(linhas) % 500 == 0:
                self.medidor.arquivos(len(linhas), 0)
        con.execute("DELETE FROM arquivos WHERE fonte_id = ?", (fonte_id,))
        con.executemany(
            "INSERT INTO arquivos (fonte_id, caminho, tamanho, mtime_ns, sha256, integridade, erro,"
            " tipo, formato, data_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            linhas,
        )
        con.execute(
            "UPDATE fontes SET tipo = 'pasta', ordem = ?, situacao = 'listada', arquivos = ?,"
            " corrompidos = NULL, bytes = ?, erro = ?, verificado_em = ?, rodada = ? WHERE id = ?",
            (
                ordem,
                len(linhas),
                sum(linha[2] or 0 for linha in linhas),
                "; ".join(erros) or None,
                _agora(),
                self.rodada,
                fonte_id,
            ),
        )
        con.commit()
        faltam = [
            _Tarefa(
                arquivo_id,
                caminho,
                tamanho or 0,
                None,
                partial(open, pasta / caminho, "rb"),
                (str(pasta / caminho), None),
            )
            for arquivo_id, caminho, tamanho, *estado in con.execute(
                "SELECT id, caminho, tamanho, sha256, integridade, tipo, data_json"
                " FROM arquivos WHERE fonte_id = ? ORDER BY id",
                (fonte_id,),
            ).fetchall()
            if self.pendente(*estado)
        ]
        self.medidor.ler_conteudo(sum(t.tamanho for t in faltam))
        self.lote(faltam)
        (corrompidos,) = con.execute(
            "SELECT COUNT(*) FROM arquivos WHERE fonte_id = ? AND integridade IN (?, ?)",
            (fonte_id, *DEFEITO),
        ).fetchone()
        con.execute("UPDATE fontes SET corrompidos = ? WHERE id = ?", (corrompidos, fonte_id))
        con.commit()
        self.ultimo_commit = time.monotonic()


# ---------- fim do passo: casar, datar e trocar de pasta (Etapa 4) ----------


def _acertar_biblioteca(
    con,
    destino: Path,
    raizes: dict[int, Path],
    resultado: Resultado,
    repor: ReporSumidas | None = None,
) -> None:
    """Deixa a tabela `biblioteca` de acordo com o disco antes de ler.

    - troca de pasta que caiu no meio (o arquivo já está no lugar, conferido pelo SHA-256, e não
      está mais na área): conta como colocado;
    - foto que sumiu da biblioteca: volta a ser "não colocada" e é extraída de novo, a não ser
      que a pessoa a tenha tirado como repetida (F-10, `tirada_em`): essa não volta. Com `repor`,
      a pessoa é perguntada antes (devolve False: nada é extraído de novo e fica anotado);
    - arquivo de uma parte que não está ligada nunca conta como sumido.
    """
    rearrumacao.acertar_interrompidas(con, destino)  # rearrumação que caiu no meio
    agora = _agora()
    sumidos: list[str] = []
    for sha, caminho, copiado, parte in con.execute(
        "SELECT sha256, caminho, copiado_em, parte FROM biblioteca WHERE tirada_em IS NULL"
    ).fetchall():
        raiz = raizes.get(parte)
        if raiz is None:
            continue
        arquivo = raiz / caminho
        if copiado is None:
            if (
                arquivo.is_file()
                and not caminho_na_area(raiz, sha).exists()
                and organizacao._hash_do_arquivo(arquivo, lambda: None, lambda n: None) == sha
            ):
                con.execute(
                    "UPDATE biblioteca SET copiado_em = ?, erro = NULL WHERE sha256 = ?",
                    (agora, sha),
                )
        elif not arquivo.is_file():
            sumidos.append(sha)
    if sumidos:
        if repor is None or repor(len(sumidos)):
            con.executemany(
                "UPDATE biblioteca SET copiado_em = NULL WHERE sha256 = ?",
                [(sha,) for sha in sumidos],
            )
            resultado.refeitos += len(sumidos)
        else:
            resultado.sumidas = len(sumidos)
    con.commit()


def _colocar(
    con,
    destino: Path,
    raizes: dict[int, Path],
    rodada: str,
    fuso: datas.Fuso,
    checar: Callable,
    ao_progredir: inventario.ProgressoCallback | None,
    resultado: Resultado,
) -> None:
    """Data e pasta de cada foto ou vídeo novo, e a troca de pasta (área → `AAAA\\MM - mês`)."""
    itens = organizacao._carregar_itens(con, rodada)  # um por conteúdo: a cópia que fica
    copiados = {
        sha for (sha,) in con.execute("SELECT sha256 FROM biblioteca WHERE copiado_em IS NOT NULL")
    }
    onde_na_area = _onde_na_area(raizes.values())  # sha -> a parte em que está
    na_area = set(onde_na_area)
    numero_da = {raiz.resolve(): numero for numero, raiz in raizes.items()}
    resultado.ja_na_biblioteca = sum(1 for sha in itens if sha in copiados)
    novos = [item for sha, item in itens.items() if sha not in copiados and sha in na_area]
    resultado.sem_lugar = [
        (item.caminho, "não foi gravado nesta execução; rode de novo")
        for sha, item in itens.items()
        if sha not in copiados and sha not in na_area
    ]
    if novos:
        jsons = organizacao._carregar_jsons(con, {i.json_id for i in novos if i.json_id})
        organizacao._datar(novos, jsons, fuso)
        # o que estava planejado e não foi colocado ganha pasta e nome de novo, em Ano/Mês
        con.executemany(
            "DELETE FROM biblioteca WHERE sha256 = ? AND copiado_em IS NULL",
            [(i.sha256,) for i in novos],
        )
        # cada foto fica na parte (no disco) onde está a cópia da área: a troca de pasta nunca
        # cruza de disco. O nome é único na biblioteca inteira (todas as partes)
        ocupados = {c for (c,) in con.execute("SELECT caminho FROM biblioteca")}
        for raiz in raizes.values():
            ocupados |= rearrumacao._no_disco(raiz)
        por_parte: dict[int, list] = {}
        for item in novos:
            por_parte.setdefault(numero_da[onde_na_area[item.sha256].resolve()], []).append(item)
        plano = []
        parte_de: dict[str, int] = {}
        for numero in sorted(por_parte):
            feito = organizacao.planejar(por_parte[numero], raizes[numero], ocupados)
            ocupados |= {p.caminho for p in feito}
            parte_de.update({p.sha256: numero for p in feito})
            plano += feito
        agora = _agora()
        con.executemany(
            "INSERT INTO biblioteca (sha256, caminho, pasta, tamanho, tipo, data, origem_data,"
            " fonte, origem, planejado_em, parte) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (p.sha256, p.caminho, p.pasta, p.tamanho, p.tipo, p.data, p.origem_data)
                + (p.fonte, p.origem, agora, parte_de[p.sha256])
                for p in plano
            ],
        )
        con.commit()  # anotado antes de mexer no disco: a queda no meio é acertada pelo disco
        medidor = inventario.Medidor(1, len(plano), ao_progredir)
        medidor.comecar(1, "Organizando por data", len(plano))
        medidor.ler_conteudo(len(plano))
        ultimo_commit = time.monotonic()
        for n, p in enumerate(plano, start=1):
            medidor.arquivos(n - 1, len(plano))
            checar()
            raiz = raizes[parte_de[p.sha256]]
            final = raiz / p.caminho
            try:
                final.parent.mkdir(parents=True, exist_ok=True)
                mover.trocar_de_pasta(caminho_na_area(raiz, p.sha256), final)
            except OSError as e:
                motivo = f"não deu para pôr na pasta ({type(e).__name__}: {e})"
                con.execute("UPDATE biblioteca SET erro = ? WHERE sha256 = ?", (motivo, p.sha256))
                resultado.falhas.append((p.caminho, motivo))
                continue
            data = datas.de_texto(p.data)
            if data is not None:
                instante = datas.para_timestamp(data, fuso)
                try:
                    os.utime(final, (instante, instante))  # a data de modificação vira a da foto
                except OSError:
                    pass
            con.execute(
                "UPDATE biblioteca SET copiado_em = ?, erro = NULL WHERE sha256 = ?",
                (_agora(), p.sha256),
            )
            resultado.colocados += 1
            resultado.bytes_colocados += p.tamanho or 0
            medidor.leu(1)
            if time.monotonic() - ultimo_commit >= GRAVAR_A_CADA:
                con.commit()
                ultimo_commit = time.monotonic()
        medidor.arquivos(len(plano), len(plano))
        medidor.terminar()
    organizacao._marcar_copiados(con, itens, organizacao._carregar_plano(con))
    manifesto.gravar_meta(con, "organizacao_em", _agora())


def _limpar_area(con, raizes: dict[int, Path]) -> int:
    """Apaga da área a cópia de um conteúdo que já está na biblioteca (mesmo tamanho)."""
    na_biblioteca = {
        sha: (caminho, tamanho, parte)
        for sha, caminho, tamanho, parte in con.execute(
            "SELECT sha256, caminho, tamanho, parte FROM biblioteca WHERE copiado_em IS NOT NULL"
        )
    }
    limpos = 0
    for raiz in raizes.values():
        for sha in _na_area(raiz):
            if sha not in na_biblioteca:
                continue
            caminho, tamanho, parte = na_biblioteca[sha]
            dono = raizes.get(parte)
            if dono is None:
                continue  # a parte dela não está ligada: não dá para conferir
            try:
                if (dono / caminho).stat().st_size != tamanho:
                    continue
                caminho_na_area(raiz, sha).unlink()
            except OSError:
                continue
            limpos += 1
        area = raiz / manifesto.PASTA / AREA
        if area.is_dir():
            for sub in area.iterdir():
                if sub.is_dir():
                    try:
                        sub.rmdir()  # só sai se estiver vazia
                    except OSError:
                        pass
    return limpos


# ---------- o passo ----------


def _ligar_partes(
    con, destino: Path, cancelar: Parada, ao_faltar_parte: AoFaltarParte | None
) -> dict[int, Path]:
    """As partes da biblioteca ligadas agora. Parte desligada: pausa e pede para ligar o disco."""
    while True:
        achadas = partes.localizar(con, destino)
        if not achadas.faltando:
            return achadas.ligadas
        con.commit()
        if ao_faltar_parte is None or not isinstance(cancelar, Controle):
            raise ParteDesconectada(
                "Falta ligar parte da biblioteca: "
                + "; ".join(partes.descrever(p) for p in achadas.faltando)
                + ". Ligue o disco e rode de novo. Nada foi alterado."
            )
        cancelar.pausar()
        ao_faltar_parte(achadas.faltando)
        cancelar.checar()  # espera o "continuar" (ou levanta Cancelado no "parar")


def extrair(
    pasta_zips: Path,
    destino: Path = inventario.DESTINO_PADRAO,
    pastas_soltas: Iterable[Path] = (),
    *,
    refazer: bool = False,
    cancelar: Parada = None,
    ao_progredir: inventario.ProgressoCallback | None = None,
    ao_encher: AoEncher | None = None,
    fuso: datas.Fuso = None,
    potencia: nucleos.Potencia | None = None,
    escolher_parte: EscolherParte | None = None,
    ao_faltar_parte: AoFaltarParte | None = None,
    repor_sumidas: ReporSumidas | None = None,
    onde: Path | None = None,
) -> Resultado:
    """Passo 1 novo: lê cada zip e pasta solta uma vez e extrai para a área escondida de `destino`.

    `refazer` lê e confere tudo de novo (o que já está guardado não é gravado outra vez).
    `cancelar` pode ser um `threading.Event` (só parar) ou um `Controle` (pausar, continuar e
    parar).
    `ao_encher` é chamado quando o disco fica com menos de 1 GiB de folga: o passo pausa (precisa
    de um `Controle`) e só segue quando alguém chama `retomar`; sem ele, para com `DiscoCheio`.
    `escolher_parte` (com `Controle`) é o jeito novo: no lugar de só pausar, pergunta onde seguir;
    outro disco vira a parte seguinte da biblioteca (`partes.py`), a mesma pasta quer dizer
    "liberei espaço" e None, "parar aqui".
    `ao_faltar_parte`: uma parte da biblioteca (outro disco) não está ligada; o passo pausa e só
    segue quando alguém chama `retomar` (sem ele, para com `ParteDesconectada`).
    `repor_sumidas(n)`: n arquivos sumiram da biblioteca; devolve se devem ser extraídos de novo
    (sem ele, são extraídos).
    `onde`: pasta onde gravar o que é novo (uma parte que já existe ou outro disco, que vira a
    parte seguinte); sem ela, a última parte.
    Sem espaço para a estimativa e sem como perguntar, recusa antes de ler
    (`organizacao.SemEspaco`).
    Ao parar, levanta `Cancelado`; o que terminou fica gravado e a próxima execução continua dali.
    `fuso`: fuso das datas em UTC (JSON e vídeo); None = o do computador.
    `potencia`: usa vários processos, em prioridade baixa (o nível pode ser trocado durante o
    passo); None = um núcleo, neste processo.
    """
    rodar = partial(
        _extrair,
        pasta_zips,
        destino,
        pastas_soltas,
        refazer,
        cancelar,
        ao_progredir,
        ao_encher,
        fuso,
        potencia,
        escolher_parte=escolher_parte,
        ao_faltar_parte=ao_faltar_parte,
        repor_sumidas=repor_sumidas,
        onde=onde,
    )
    if potencia is None:
        return rodar()
    with nucleos.prioridade_baixa():
        return rodar()


def _extrair(
    pasta_zips: Path,
    destino: Path,
    pastas_soltas: Iterable[Path],
    refazer: bool,
    cancelar: Parada,
    ao_progredir: inventario.ProgressoCallback | None,
    ao_encher: AoEncher | None,
    fuso: datas.Fuso,
    potencia: nucleos.Potencia | None,
    *,
    escolher_parte: EscolherParte | None,
    ao_faltar_parte: AoFaltarParte | None,
    repor_sumidas: ReporSumidas | None,
    onde: Path | None,
) -> Resultado:
    destino = Path(destino).resolve()
    acertos = Resultado(manifesto.caminho(destino), destino, "", Estimativa())
    con = manifesto.abrir_se_existir(destino)
    if con is not None:
        try:
            raizes = _ligar_partes(con, destino, cancelar, ao_faltar_parte)
            _acertar_biblioteca(con, destino, raizes, acertos, repor_sumidas)
        finally:
            con.close()
    estimativa = estimar(pasta_zips, destino, pastas_soltas, onde)
    pode_perguntar = isinstance(cancelar, Controle) and (
        ao_encher is not None or escolher_parte is not None
    )
    if not estimativa.cabe and not pode_perguntar:
        raise organizacao.SemEspaco(
            f"Não cabe: faltam extrair cerca de {inventario.tamanho_legivel(estimativa.bytes)} e o "
            f"disco da biblioteca tem {inventario.tamanho_legivel(estimativa.livre or 0)} livres "
            "(é preciso deixar 1 GiB de folga). Escolha outro disco. Nada foi extraído."
        )
    zips, pastas = inventario.encontrar_entradas(pasta_zips, pastas_soltas, destino)
    rodada = datetime.now().isoformat(timespec="microseconds")
    tamanhos = [inventario._tamanho(z) for z in zips]
    medidor = inventario.Medidor(len(zips) + len(pastas), sum(tamanhos), ao_progredir)
    resultado = Resultado(manifesto.caminho(destino), destino, rodada, estimativa)
    resultado.refeitos = acertos.refeitos
    resultado.sumidas = acertos.sumidas
    reaproveitados: set[str] = set()
    vistos: dict[str, int] = {}

    con = manifesto.abrir(destino)
    equipe = None
    try:
        raizes = _ligar_partes(con, destino, cancelar, ao_faltar_parte)
        partes.garantir_primeira(con, destino)
        trabalho = _Extracao(
            con,
            destino,
            rodada,
            refazer,
            cancelar,
            ao_encher,
            medidor,
            resultado,
            raizes=raizes,
            ativa=max(raizes),
            escolher_parte=escolher_parte,
        )
        if onde is not None:
            try:
                trabalho.usar(Path(onde))
            except (partes.ParteInvalida, OSError) as e:
                raise ErroDeGravacao(
                    f"Não deu para usar {onde} como parte da biblioteca: {e}"
                ) from e
        if potencia is not None:
            trabalho.equipe = equipe = nucleos.Equipe(potencia, cancelar, trabalho.ao_ler)
        trabalho.limpar_parciais()
        for indice, (caminho, tamanho) in enumerate(zip(zips, tamanhos, strict=True), start=1):
            medidor.comecar(indice, caminho.name, tamanho)
            trabalho.checar()
            if trabalho.zip(caminho, indice, vistos):
                reaproveitados.add(str(caminho))
            medidor.terminar()
        for indice, pasta in enumerate(pastas, start=len(zips) + 1):
            medidor.comecar(indice, pasta.name)
            trabalho.checar()
            trabalho.pasta(pasta, indice)
        con.commit()
        if equipe is not None:
            equipe.fechar()  # os processos saem antes do fim do passo (e soltam os zips)
        # fim do passo: casar com o JSON, o estado de cada arquivo, a data e a troca de pasta
        trabalho.checar()
        casamento.casar(con, rodada, trabalho.checar)
        conferencia.separar_e_gravar(con, rodada)
        con.commit()
        # um disco pode ter sido desligado durante a leitura: a troca de pasta precisa de todos
        raizes = _ligar_partes(con, destino, cancelar, ao_faltar_parte) | trabalho.raizes
        _colocar(con, destino, raizes, rodada, fuso, trabalho.checar, ao_progredir, resultado)
        resultado.limpos_da_area = _limpar_area(con, raizes)
        partes.gravar_mapa(con, raizes)
        resultado.ativa = trabalho.ativa
        resultado.mapa_das_partes = partes.formatar_mapa(con, raizes)
        con.commit()
        resultado.fontes = inventario.carregar_fontes(con, rodada)
        resultado.conferencia = conferencia._resumir(con, destino, rodada)
    except (Cancelado, organizacao.SemEspaco, ErroDeGravacao):
        con.commit()  # só há arquivos inteiros gravados: guardar não deixa nada pela metade
        raise
    except BaseException:
        con.rollback()
        raise
    finally:
        if equipe is not None:
            equipe.fechar()
        con.close()
    for fonte in resultado.fontes:
        fonte.reaproveitado = str(fonte.caminho) in reaproveitados

    from backup_fotos import relatorio  # o relatório lê o manifesto já fechado

    try:
        resultado.relatorio = relatorio.gerar(destino)[0]
    except Exception as e:  # tudo já foi extraído: o relatório pode ser gerado depois
        resultado.erro_relatorio = f"{type(e).__name__}: {e}"
    if any(not f.eh_zip for f in resultado.fontes):
        # a pergunta da quarentena (F-03) é feita por quem chama, com esta contagem
        try:
            resultado.quarentena = mover.mover(destino, simular=True)
        except mover.SemBiblioteca:
            resultado.quarentena = None
    return resultado
