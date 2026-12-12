"""F-10, Etapa 3 (`docs/roteiro-duplicados.md`): tirar para a quarentena os repetidos escolhidos.

Parte da revisão (`revisao.py`): cada unidade marcada `sai` vai inteira para a quarentena do mesmo
disco (`quarentena.py`; regra 1 do `docs/roteiro-mvp.md`: nada é apagado de vez). O registro fica
no manifesto da biblioteca, ou no da pasta do usuário quando a busca foi feita sem biblioteca, como
uma operação `duplicados` da lista das 10 últimas: o Desfazer é o de `mover.desfazer`.

- **Pares não se separam:** a unidade (Live Photo, RAW + JPG, `.AAE`, `.json`) sai inteira ou não
  sai. Se um arquivo do meio não sair, os que já saíram voltam para o lugar.
- **Conferência antes de mover (regra 3):** cada arquivo que sai é lido de novo e o SHA-256 tem de
  bater com o da revisão; a cópia que fica também é lida de novo e tem de existir e bater. Arquivo
  que mudou ou sumiu desde a busca não sai e é listado.
- **Rápida só sai confirmada:** num grupo só de "mesmo nome e tamanho", sai apenas a unidade cujas
  fotos e vídeos têm cópia byte a byte (SHA-256) numa unidade que fica.
- **Intocável nunca sai**, nem o grupo inteiro (pelo menos uma unidade fica).
- **Foto da biblioteca** sai com a anotação "tirada pelo usuário" (`biblioteca.tirada_em`, gravada
  antes de mover): o passo 1 não a traz de volta; o Desfazer devolve e limpa a anotação.
- Caminho que passaria de 260 caracteres na quarentena: o arquivo fica e é listado.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from backup_fotos import (
    duplicados,
    inventario,
    manifesto,
    mover,
    nucleos,
    organizacao,
    quarentena,
    revisao,
)
from backup_fotos.controle import Cancelado, Controle

MAX_LISTADOS = mover.MAX_LISTADOS


@dataclass
class Saida:
    """Uma unidade que vai para a quarentena e as que ficam no grupo dela."""

    unidade: revisao.Unidade
    ficam: list[revisao.Unidade]
    so_rapida: bool  # o grupo só tem "mesmo nome e tamanho": a cópia que fica tem de ser idêntica


@dataclass
class Resultado:
    registro: Path  # a biblioteca, ou a pasta do usuário (sem biblioteca)
    simulacao: bool
    feito_em: str
    a_tirar: int = 0  # unidades
    arquivos_a_tirar: int = 0
    bytes_a_tirar: int = 0
    tirados: int = 0  # unidades
    arquivos_tirados: int = 0
    bytes_tirados: int = 0
    da_biblioteca: int = 0  # arquivos tirados da biblioteca (anotados "tirada pelo usuário")
    ja_na_quarentena: int = 0  # unidades que uma operação anterior já levou
    pulados: list[tuple[str, str]] = field(default_factory=list)  # (arquivo, motivo): não mexidos
    falhas: list[tuple[str, str]] = field(default_factory=list)  # (arquivo, motivo): continuam lá
    operacao: int | None = None
    pasta: str | None = None  # nome da pasta da operação dentro da quarentena
    quarentenas: list[str] = field(default_factory=list)  # pastas da operação, uma por disco


def _agora() -> str:
    return datetime.now().isoformat(timespec="seconds")


# ---------- quem sai (só olha o disco) ----------


def _fora_de_alcance(caminho: Path) -> bool:
    """Dentro da quarentena ou da área escondida do programa: nunca sai daqui."""
    return quarentena.dentro_da_quarentena(caminho) or manifesto.PASTA in caminho.parts


def _por_que_fica(r: revisao.Revisao, s: Saida, registrados: set[str]) -> tuple[str | None, bool]:
    """(motivo para não sair ou None, já foi para a quarentena numa operação anterior)."""
    u = s.unidade
    if r.intocavel(u):
        return "fica numa pasta intocável", False
    if any(_fora_de_alcance(a.caminho) for a in u.arquivos):
        return "fica dentro da quarentena ou da área do programa (não mexo)", False
    if s.so_rapida and not any(u.shas <= f.shas for f in s.ficam):
        return "mesmo nome e tamanho, mas o conteúdo é outro (SHA-256): não sai", False
    sumidos = []
    for a in u.arquivos:
        try:
            st = a.caminho.stat()
        except FileNotFoundError:
            sumidos.append(a)
            continue
        except OSError as e:
            return f"{a.caminho.name} não abre ({type(e).__name__}: {e}); o par fica junto", False
        if (st.st_size, st.st_mtime_ns) != (a.tamanho, a.mtime_ns):
            return f"{a.caminho.name} mudou desde a busca; o par fica junto", False
    if sumidos:
        if len(sumidos) == len(u.arquivos) and all(str(a.caminho) in registrados for a in sumidos):
            return None, True
        return f"{sumidos[0].caminho.name} não foi encontrado; o par fica junto", False
    return None, False


def _preparar(con, r: revisao.Revisao, resultado: Resultado) -> list[Saida]:
    registrados = mover._registrados(con, mover.DUPLICADOS)
    saidas: list[Saida] = []
    for g in r.grupos:
        saem = r.saem(g)
        if not saem:
            continue
        ficam = [u for u in g.unidades if r.escolhas.get(u.chave) != revisao.SAI]
        if not ficam:
            resultado.pulados += [
                (u.chave, "o grupo inteiro estava marcado para sair: nada sai dele") for u in saem
            ]
            continue
        for u in saem:
            s = Saida(u, ficam, g.tipos == (duplicados.RAPIDA,))
            motivo, ja = _por_que_fica(r, s, registrados)
            if ja:
                resultado.ja_na_quarentena += 1
                continue
            if motivo is not None:
                resultado.pulados.append((u.chave, motivo))
                continue
            saidas.append(s)
            resultado.a_tirar += 1
            resultado.arquivos_a_tirar += len(u.arquivos)
            resultado.bytes_a_tirar += u.bytes
    return saidas


# ---------- conferir antes de mover ----------


def _candidatas(s: Saida) -> list[revisao.Unidade]:
    """As que ficam e servem de cópia: primeiro as que têm cópia byte a byte de tudo o que sai."""
    ficam = sorted(s.ficam, key=lambda f: not s.unidade.shas <= f.shas)
    return [f for f in ficam if not s.so_rapida or s.unidade.shas <= f.shas]


def _a_ler(s: Saida) -> list[Path]:
    """O que a conferência de `s` lê: o que sai e a primeira candidata a ficar."""
    fica = _candidatas(s)[:1]
    return [a.caminho for a in s.unidade.arquivos] + [m.caminho for f in fica for m in f.midias]


def _ainda_igual(
    f: revisao.Unidade, conferidas: dict[str, bool], checar: Callable, ler_sha: Callable
) -> bool:
    """A unidade que fica ainda existe e as fotos e vídeos dela batem com o SHA-256 da revisão."""
    for m in f.midias:
        chave = str(m.caminho)
        if chave not in conferidas:
            try:
                st = m.caminho.stat()
                conferidas[chave] = (st.st_size, st.st_mtime_ns) == (
                    m.tamanho,
                    m.mtime_ns,
                ) and ler_sha(m.caminho, checar, lambda n: None) == m.sha256
            except FileNotFoundError:
                conferidas[chave] = False
        if not conferidas[chave]:
            return False
    return True


def _conferir(
    s: Saida,
    conferidas: dict[str, bool],
    checar: Callable,
    ao_ler: Callable[[int], None],
    ler_sha: Callable,
) -> tuple[str | None, list[str], list[str]]:
    """Lê de novo o que sai e o que fica. (motivo ou None, SHA-256 de cada arquivo, cópia de cada).

    A cópia de cada arquivo é o caminho completo do arquivo idêntico que fica ('' se não há).
    """
    shas: list[str] = []
    for a in s.unidade.arquivos:
        st = a.caminho.stat()
        if (st.st_size, st.st_mtime_ns) != (a.tamanho, a.mtime_ns):
            return f"{a.caminho.name} mudou desde a busca; o par fica junto", [], []
        sha = ler_sha(a.caminho, checar, ao_ler)
        if a.sha256 is not None and sha != a.sha256:
            return (
                f"{a.caminho.name} mudou: o SHA-256 não bate com o da revisão; o par fica junto",
                [],
                [],
            )
        shas.append(sha)
    for f in _candidatas(s):
        if _ainda_igual(f, conferidas, checar, ler_sha):
            iguais = {m.sha256: str(m.caminho) for m in f.midias}
            copias = [
                iguais.get(sha, "") if a.papel != "apoio" else ""
                for a, sha in zip(s.unidade.arquivos, shas, strict=True)
            ]
            return None, shas, copias
    return (
        "a cópia que fica não foi encontrada ou mudou desde a busca: esta não sai",
        [],
        [],
    )


# ---------- mover ----------


def _da_biblioteca(con, r: revisao.Revisao, caminho: Path, sha: str) -> str | None:
    """Caminho relativo na biblioteca, se `caminho` é a foto `sha` guardada lá (senão None)."""
    if r.biblioteca is None:
        return None
    try:
        relativo = caminho.relative_to(r.biblioteca).as_posix()
    except ValueError:
        return None
    achado = con.execute(
        "SELECT 1 FROM biblioteca WHERE caminho = ? AND sha256 = ?", (relativo, sha)
    ).fetchone()
    return relativo if achado else None


def _anotar(con, relativos: list[str | None], quando: str | None) -> None:
    for relativo in relativos:
        if relativo is not None:
            con.execute("UPDATE biblioteca SET tirada_em = ? WHERE caminho = ?", (quando, relativo))


def _uma(
    con,
    r: revisao.Revisao,
    s: Saida,
    shas: list[str],
    copias: list[str],
    mover_arquivo: Callable[[Path, Path], None],
    sem_quarentena: dict[Path, str],
    resultado: Resultado,
) -> None:
    """Leva a unidade inteira para a quarentena (ou nada dela)."""
    u = s.unidade
    if resultado.operacao is None:
        resultado.pasta = mover._pasta_da_operacao(con)
        resultado.operacao = con.execute(
            "INSERT INTO operacoes (tipo, iniciada_em, pasta) VALUES (?, ?, ?)",
            (mover.DUPLICADOS, _agora(), resultado.pasta),
        ).lastrowid
    alvos = [quarentena.destino_de(a.caminho, resultado.pasta) for a in u.arquivos]
    for alvo in alvos:
        motivo = mover._preparar_alvo(alvo, sem_quarentena)
        if motivo is not None:
            _limpar(alvos)
            resultado.falhas.append((u.chave, f"{motivo}; o par fica junto"))
            return
    relativos = [
        _da_biblioteca(con, r, a.caminho, sha) for a, sha in zip(u.arquivos, shas, strict=True)
    ]
    agora = _agora()
    itens = [
        con.execute(
            "INSERT INTO operacao_itens (operacao_id, original, sha256, tamanho, mtime_ns,"
            " copia, situacao, quarentena) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                resultado.operacao,
                str(a.caminho),
                sha,
                a.tamanho,
                a.mtime_ns,
                copia,
                mover.ENVIANDO,
                str(alvo),
            ),
        ).lastrowid
        for a, sha, copia, alvo in zip(u.arquivos, shas, copias, alvos, strict=True)
    ]
    _anotar(con, relativos, agora)
    con.commit()  # anotado antes: se o programa cair no meio, o desfazer e o passo 1 sabem

    saidos = 0
    erro = None
    for a, alvo in zip(u.arquivos, alvos, strict=True):
        try:
            mover_arquivo(a.caminho, alvo)
        except Exception as e:
            erro = str(e) or type(e).__name__
        if a.caminho.exists():
            break
        saidos += 1

    if saidos < len(u.arquivos):  # o par não se separa: os que saíram voltam
        for a, alvo in reversed(list(zip(u.arquivos[:saidos], alvos[:saidos], strict=True))):
            try:
                mover.trocar_de_pasta(alvo, a.caminho)
            except OSError:
                pass
        presos = []
        for a, item, relativo in zip(u.arquivos, itens, relativos, strict=True):
            if a.caminho.exists():
                con.execute("DELETE FROM operacao_itens WHERE id = ?", (item,))
                _anotar(con, [relativo], None)
            else:
                presos.append(a.caminho.name)
                con.execute(
                    "UPDATE operacao_itens SET situacao = ?, feito_em = ? WHERE id = ?",
                    (mover.NA_QUARENTENA, _agora(), item),
                )
        _limpar(alvos)
        if presos:
            resultado.falhas.append(
                (
                    u.chave,
                    f"saiu só em parte ({', '.join(presos)} ficou na quarentena); use o Desfazer "
                    "desta operação para pôr de volta",
                )
            )
        else:
            resultado.falhas.append(
                (
                    u.chave,
                    f"não foi para a quarentena ({erro or 'continua no lugar'}); o par fica junto",
                )
            )
        con.commit()
        return

    for item in itens:
        con.execute(
            "UPDATE operacao_itens SET situacao = ?, feito_em = ?, erro = ? WHERE id = ?",
            (mover.NA_QUARENTENA, _agora(), erro, item),
        )
    con.commit()
    resultado.tirados += 1
    resultado.arquivos_tirados += len(u.arquivos)
    resultado.bytes_tirados += u.bytes
    resultado.da_biblioteca += sum(1 for relativo in relativos if relativo is not None)
    for alvo in alvos:
        base = quarentena.base_de(alvo)
        if base is not None:
            pasta_op = str(base / resultado.pasta)
            if pasta_op not in resultado.quarentenas:
                resultado.quarentenas.append(pasta_op)
    if erro or not all(alvo.is_file() for alvo in alvos):
        resultado.falhas.append(
            (
                u.chave,
                f"saiu do lugar, mas confira a quarentena ({erro or 'não apareceu lá'})",
            )
        )


def _limpar(alvos: list[Path]) -> None:
    """Tira da quarentena as pastas que ficaram vazias (nunca arquivo)."""
    for alvo in alvos:
        base = quarentena.base_de(alvo)
        if base is not None:
            quarentena.limpar_pastas_vazias(alvo.parent, base)


def _tirar_tudo(
    con,
    r: revisao.Revisao,
    saidas: list[Saida],
    mover_arquivo: Callable[[Path, Path], None],
    cancelar: Controle | None,
    ao_progredir: inventario.ProgressoCallback | None,
    resultado: Resultado,
    potencia: nucleos.Potencia | None,
) -> None:
    total = sum(s.unidade.bytes for s in saidas)
    medidor = inventario.Medidor(1, total, ao_progredir)
    medidor.comecar(1, "repetidos", total)
    medidor.ler_conteudo(total)
    conferidas: dict[str, bool] = {}
    sem_quarentena: dict[Path, str] = {}

    def checar() -> None:
        if cancelar is not None:
            cancelar.checar()

    def tratar(item: tuple[int, Saida], ler_sha: Callable) -> None:
        n, s = item
        medidor.arquivos(n, len(saidas))
        checar()
        try:
            motivo, shas, copias = _conferir(s, conferidas, checar, medidor.leu, ler_sha)
        except Cancelado:
            raise
        except FileNotFoundError:
            motivo = "um dos arquivos sumiu desde a busca; o par fica junto"
        except OSError as e:
            motivo = f"não deu para ler ({type(e).__name__}: {e}); o par fica junto"
        if motivo is not None:
            resultado.falhas.append((s.unidade.chave, motivo))
            return
        _uma(con, r, s, shas, copias, mover_arquivo, sem_quarentena, resultado)

    try:
        itens = list(enumerate(saidas))
        if potencia is None:
            for item in itens:
                tratar(item, organizacao._hash_do_arquivo)
        else:
            with nucleos.prioridade_baixa():
                organizacao.conferir_em_processos(
                    itens, lambda item: _a_ler(item[1]), tratar, potencia, cancelar
                )
        medidor.arquivos(len(saidas), len(saidas))
        medidor.terminar()
    finally:
        if resultado.operacao is not None:
            con.execute(
                "UPDATE operacoes SET terminada_em = ? WHERE id = ?",
                (_agora(), resultado.operacao),
            )
            vazia = not con.execute(
                "SELECT 1 FROM operacao_itens WHERE operacao_id = ? LIMIT 1", (resultado.operacao,)
            ).fetchone()
            if vazia:  # nada saiu do lugar: não há o que desfazer
                con.execute("DELETE FROM operacoes WHERE id = ?", (resultado.operacao,))
                resultado.operacao = None
            con.commit()


def tirar(
    r: revisao.Revisao,
    *,
    simular: bool = False,
    mover_arquivo: Callable[[Path, Path], None] | None = None,
    cancelar: Controle | None = None,
    ao_progredir: inventario.ProgressoCallback | None = None,
    potencia: nucleos.Potencia | None = None,
) -> Resultado:
    """Leva para a quarentena as unidades marcadas `sai` na revisão `r`, conferindo cada uma.

    `potencia`: lê os arquivos em vários processos; conferir, mover e gravar continuam um por vez,
    na mesma ordem.

    `simular` só conta (olha o disco, não lê conteúdo, não mexe em nada). `mover_arquivo` troca a
    troca de pasta (testes). Ao parar, levanta `Cancelado`: o que já saiu fica registrado e dá
    para desfazer (`desfazer`).
    """
    registro = duplicados.pasta_do_registro(r.biblioteca)
    con = duplicados.abrir_registro(r.biblioteca)
    try:
        resultado = Resultado(Path(registro), simular, _agora())
        saidas = _preparar(con, r, resultado)
        if simular or not saidas:
            return resultado
        _tirar_tudo(
            con,
            r,
            saidas,
            mover_arquivo or mover.trocar_de_pasta,
            cancelar,
            ao_progredir,
            resultado,
            potencia,
        )
        return resultado
    except Cancelado:
        con.commit()
        raise
    finally:
        con.close()


# ---------- desfazer e lista (o mesmo de `mover.py`, no registro certo) ----------


def listar_operacoes(biblioteca: Path | None = None) -> list[mover.Operacao]:
    """As últimas operações do registro (com biblioteca, junto com as dela)."""
    return mover.listar_operacoes(duplicados.pasta_do_registro(biblioteca))


def desfazer(
    biblioteca: Path | None = None,
    *,
    operacao: int | None = None,
    simular: bool = False,
    cancelar: Controle | None = None,
    ao_progredir: inventario.ProgressoCallback | None = None,
) -> mover.ResultadoDesfazer:
    """Põe de volta o que uma operação tirou (padrão: a mais nova ainda não desfeita)."""
    return mover.desfazer(
        duplicados.pasta_do_registro(biblioteca),
        operacao=operacao,
        simular=simular,
        cancelar=cancelar,
        ao_progredir=ao_progredir,
    )


# ---------- resumo ----------


def formatar_resumo(resultado: Resultado) -> list[str]:
    """Resumo em português simples (janela e testes)."""
    numero, tamanho = inventario.numero, inventario.tamanho_legivel
    if resultado.simulacao:
        if resultado.a_tirar:
            linhas = [
                f"Simulação (nada foi movido ainda): {numero(resultado.a_tirar)} cópias "
                f"repetidas ({numero(resultado.arquivos_a_tirar)} arquivos, "
                f"{tamanho(resultado.bytes_a_tirar)}) vão para a quarentena.",
                "  Antes de cada uma sair, ela e a cópia que fica são lidas de novo e conferidas "
                f"pelo SHA-256; vão para a pasta “{quarentena.NOME}” do mesmo disco; dá para "
                "desfazer.",
            ]
        else:
            linhas = ["Nada para a quarentena: nenhuma cópia marcada para sair."]
    else:
        linhas = [
            f"Quarentena: {numero(resultado.tirados)} cópias repetidas "
            f"({numero(resultado.arquivos_tirados)} arquivos, "
            f"{tamanho(resultado.bytes_tirados)}) saíram do lugar, cada uma conferida antes pelo "
            "SHA-256"
        ]
        linhas += [f"  estão em: {pasta}" for pasta in resultado.quarentenas]
        if resultado.da_biblioteca:
            linhas.append(
                f"  {numero(resultado.da_biblioteca)} saíram da biblioteca: o passo 1 não os traz "
                "de volta (o Desfazer, sim)"
            )
    if resultado.ja_na_quarentena:
        linhas.append(
            f"  já estavam na quarentena (de uma vez anterior): "
            f"{numero(resultado.ja_na_quarentena)}"
        )
    for titulo, lista in (
        ("não serão mexidas" if resultado.simulacao else "não foram mexidas", resultado.pulados),
        ("não foram para a quarentena (continuam no lugar)", resultado.falhas),
    ):
        if lista:
            linhas.append(f"Atenção, {numero(len(lista))} {titulo}:")
            linhas += [f"  - {o}: {m}" for o, m in lista[:MAX_LISTADOS]]
            if len(lista) > MAX_LISTADOS:
                linhas.append(f"  ... e mais {numero(len(lista) - MAX_LISTADOS)}")
    if not resultado.simulacao and resultado.tirados:
        linhas.append(
            "Para pôr de volta: escolha a operação na lista e Desfazer. O programa nunca apaga a "
            "quarentena: quem apaga, quando quiser, é você, no Explorer."
        )
    return linhas
