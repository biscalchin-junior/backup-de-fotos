"""Mover com segurança (F-02 M5, ajustado pelo F-03): originais das pastas soltas para a quarentena.

"Mover" = copiar → conferir o SHA-256 da cópia → tirar o original do lugar, levando-o para a
**quarentena do programa** no mesmo disco (`quarentena.py`, `docs/escopo-quarentena.md`; regra 1 do
`docs/roteiro-mvp.md`: o programa nunca apaga de vez). A cópia é o passo 3 (`organizacao.py`); aqui
fica o resto, para o que já está na biblioteca:

- só originais de **pastas soltas**, só foto e vídeo, só os que estão `copiado` ou `duplicata` com o
  mesmo conteúdo (SHA-256) já copiado e conferido na biblioteca. **Zips nunca saem do lugar**;
  JSON, documentos, corrompidos e o que falhou na cópia ficam onde estão;
- `simular` mostra quantos e de onde, sem mexer em nada (a janela pergunta antes de mover, com
  "Não" como resposta padrão);
- antes de cada um sair, o original e a cópia da biblioteca são lidos de novo e conferidos pelo
  SHA-256; arquivo que mudou depois da verificação, que está dentro da biblioteca ou da quarentena
  não é mexido; caminho que passaria de 260 caracteres na quarentena fica no lugar e é listado;
- cada saída fica registrada no manifesto (`operacoes`, `operacao_itens`) **antes** de acontecer;
  `desfazer` põe de volta (move de verdade, da quarentena para o lugar de antes) os originais de
  qualquer uma das últimas operações. Nada é substituído: se já houver outro arquivo no lugar,
  aquele item fica na quarentena e é listado. Se o arquivo sumiu da quarentena (o usuário apagou),
  o original é recriado a partir da cópia conferida da biblioteca (onde ela estiver hoje, mesmo
  depois de uma rearrumação), com a data de modificação de antes.

A mesma lista de operações guarda a rearrumação da biblioteca em Ano/Mês (`rearrumacao.py`, tipo
`rearrumar`); `desfazer` passa essas para `rearrumacao.desfazer`. Guarda também os repetidos
tirados na revisão do F-10 (`tirar.py`, tipo `duplicados`): o desfazer é o mesmo, a cópia de apoio
é a cópia idêntica que ficou (caminho completo) e, ao voltar um arquivo da biblioteca, a anotação
"tirada pelo usuário" é limpa.
"""

from __future__ import annotations

import os
import time
from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from functools import partial
from pathlib import Path

from backup_fotos import duplicatas, inventario, manifesto, nucleos, organizacao, quarentena
from backup_fotos.controle import Cancelado, Controle

MOVER = "mover"  # tipo da operação: originais de pastas soltas para a quarentena
REARRUMAR = "rearrumar"  # tipo da operação: biblioteca antiga para Ano/Mês (`rearrumacao.py`)
DUPLICADOS = "duplicados"  # tipo da operação: repetidos escolhidos na revisão (`tirar.py`)
JUNTAR = "juntar"  # tipo da operação: originais de "Juntar e organizar pastas" (`juntar.py`, F-25)
ENVIANDO = "enviando"
NA_QUARENTENA = "na_quarentena"
NA_LIXEIRA = "na_lixeira"  # só nas operações da M5, de antes da quarentena
REARRUMADO = "rearrumado"  # rearrumar: o arquivo está no caminho novo
VOLTANDO = "voltando"  # rearrumar: anotado antes de pôr de volta no caminho antigo
RESTAURADO = "restaurado"
FORA_DO_LUGAR = (ENVIANDO, NA_QUARENTENA, NA_LIXEIRA, REARRUMADO, VOLTANDO)
GRAVAR_A_CADA = organizacao.GRAVAR_A_CADA
MAX_LISTADOS = 50
MAX_PASTAS_LISTADAS = 10
OPERACOES_LISTADAS = 10  # o desfazer alcança as 10 últimas operações

# como cada original voltou no desfazer
JA_NO_LUGAR, DA_QUARENTENA, DA_BIBLIOTECA = "ja", "quarentena", "biblioteca"


class SemBiblioteca(Exception):
    """Ainda não há nada copiado na biblioteca (passo 3)."""


class NadaParaDesfazer(Exception):
    """Não há operação para desfazer nesta biblioteca."""


@dataclass
class Candidato:
    """Um original de pasta solta cujo conteúdo já está na biblioteca."""

    sha256: str
    pasta: Path
    caminho: str  # relativo à pasta solta, com `/`
    tamanho: int
    mtime_ns: int | None
    copia: str  # relativo à biblioteca, com `/`

    @property
    def original(self) -> Path:
        return self.pasta / self.caminho


@dataclass
class Resultado:
    destino: Path
    simulacao: bool
    feito_em: str
    a_mover: int = 0
    bytes_a_mover: int = 0
    por_pasta: Counter = field(default_factory=Counter)  # pasta solta -> originais a mover
    movidos: int = 0
    bytes_movidos: int = 0
    ja_na_quarentena: int = 0  # foram numa operação anterior (ainda não desfeita)
    fora_do_lugar: int = 0  # não estão mais na pasta, sem registro do programa
    pulados: list[tuple[str, str]] = field(default_factory=list)  # (original, motivo): não mexidos
    falhas: list[tuple[str, str]] = field(default_factory=list)  # (original, motivo): continuam lá
    operacao: int | None = None
    pasta: str | None = None  # nome da pasta da operação dentro da quarentena
    quarentenas: list[str] = field(default_factory=list)  # pastas da operação, uma por disco


@dataclass
class ResultadoDesfazer:
    destino: Path
    simulacao: bool
    feito_em: str
    operacao: int
    operacao_em: str
    a_restaurar: int = 0
    bytes_a_restaurar: int = 0
    a_recriar: int = 0  # simulação: não estão mais na quarentena (voltam da biblioteca)
    restaurados: int = 0
    da_biblioteca: int = 0  # dos restaurados, recriados a partir da cópia da biblioteca
    ja_no_lugar: int = 0
    falhas: list[tuple[str, str]] = field(default_factory=list)  # (original, motivo)
    desfeita: bool = False
    tipo: str = MOVER  # REARRUMAR: os "originais" são os arquivos da biblioteca rearrumada


@dataclass
class Operacao:
    """Uma linha da lista "Desfazer" (as últimas operações)."""

    id: int
    iniciada_em: str
    arquivos: int
    bytes: int
    pendentes: int  # ainda fora do lugar
    desfeita_em: str | None
    tipo: str = MOVER

    @property
    def desfeita(self) -> bool:
        return self.desfeita_em is not None


def _agora() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _data_br(iso: str) -> str:
    try:
        return datetime.fromisoformat(iso).strftime("%d/%m/%Y %H:%M")
    except ValueError:
        return iso


def _abrir(destino: Path):
    con = manifesto.abrir_se_existir(destino)
    if con is None:
        raise SemBiblioteca("Faça primeiro os passos 1 a 3 nesta biblioteca.")
    return con


# ---------- mover ----------


def _registrados(con, tipo: str = MOVER) -> set[str]:
    """Originais que uma operação ainda não desfeita tirou (ou estava tirando) do lugar."""
    marcas = ", ".join("?" * len(FORA_DO_LUGAR))
    return {
        linha[0]
        for linha in con.execute(
            "SELECT i.original FROM operacao_itens i JOIN operacoes o ON o.id = i.operacao_id"
            f" WHERE o.tipo = ? AND o.desfeita_em IS NULL AND i.situacao IN ({marcas})",
            (tipo, *FORA_DO_LUGAR),
        )
    }


def _preparar(con, destino: Path, resultado: Resultado) -> list[Candidato]:
    """Quem pode ir para a quarentena agora (só olha o disco: não lê o conteúdo)."""
    rodada = organizacao._rodada_conferida(con)
    copiados = con.execute(
        "SELECT COUNT(*) FROM biblioteca WHERE copiado_em IS NOT NULL"
    ).fetchone()[0]
    if not copiados:
        raise SemBiblioteca("Faça primeiro o passo 3 (Organizar por data): nada foi copiado ainda.")
    registrados = _registrados(con)
    candidatos: list[Candidato] = []
    for pasta_txt, caminho, tamanho, mtime_ns, sha, copia in con.execute(
        "SELECT f.caminho, a.caminho, a.tamanho, a.mtime_ns, a.sha256, b.caminho"
        " FROM arquivos a JOIN fontes f ON f.id = a.fonte_id"
        " JOIN biblioteca b ON b.sha256 = a.sha256"
        " WHERE f.rodada = ? AND f.tipo = 'pasta' AND a.tipo IN ('foto', 'video')"
        " AND a.situacao IN (?, ?) AND b.copiado_em IS NOT NULL AND b.tirada_em IS NULL"
        " ORDER BY f.ordem, a.id",
        (rodada, duplicatas.COPIADO, duplicatas.DUPLICATA),
    ):
        pasta = Path(pasta_txt)
        c = Candidato(sha, pasta, caminho, tamanho or 0, mtime_ns, copia)
        original = c.original
        if ".." in caminho.split("/") or not inventario._mesmo_ou_dentro(original, pasta):
            resultado.pulados.append((str(original), "fica fora da pasta solta (não mexo)"))
            continue
        if inventario._mesmo_ou_dentro(original, destino):
            resultado.pulados.append((str(original), "fica dentro da biblioteca (não mexo)"))
            continue
        if quarentena.dentro_da_quarentena(original):
            resultado.pulados.append((str(original), "já fica dentro da quarentena (não mexo)"))
            continue
        try:
            st = original.stat()
        except FileNotFoundError:
            if str(original) in registrados:
                resultado.ja_na_quarentena += 1
            else:
                resultado.fora_do_lugar += 1
            continue
        except OSError as e:
            resultado.pulados.append((str(original), f"não abre ({type(e).__name__}: {e})"))
            continue
        if (st.st_size, st.st_mtime_ns) != (c.tamanho, c.mtime_ns):
            resultado.pulados.append(
                (str(original), "mudou depois da verificação (rode o passo 1 de novo)")
            )
            continue
        if not (destino / copia).is_file():
            resultado.pulados.append(
                (str(original), "a cópia sumiu da biblioteca (organize de novo)")
            )
            continue
        candidatos.append(c)
        resultado.a_mover += 1
        resultado.bytes_a_mover += c.tamanho
        resultado.por_pasta[str(pasta)] += 1
    return candidatos


def _conferir(
    c: Candidato,
    destino: Path,
    conferidas: dict[str, bool],
    checar: Callable,
    ao_ler: Callable[[int], None],
    ler_sha: Callable,
) -> str | None:
    """Lê de novo o original e a cópia da biblioteca. None = os dois batem com o SHA-256."""
    if ler_sha(c.original, checar, ao_ler) != c.sha256:
        return "o original mudou: o SHA-256 não bate com o conferido antes"
    if c.sha256 not in conferidas:
        copia = destino / c.copia
        conferidas[c.sha256] = ler_sha(copia, checar, ao_ler) == c.sha256
    else:
        ao_ler(c.tamanho)  # a barra anda igual: essa cópia já foi conferida nesta execução
    if not conferidas[c.sha256]:
        return "a cópia na biblioteca não bate com o original (SHA-256); organize de novo"
    return None


def _pasta_da_operacao(con) -> str:
    """Nome da pasta da operação na quarentena (`2026-12-10 15h30m05`), sem repetir."""
    base = quarentena.nome_da_pasta(datetime.now())
    usados = {
        linha[0]
        for linha in con.execute("SELECT pasta FROM operacoes WHERE pasta LIKE ?", (base + "%",))
    }
    nome, n = base, 1
    while nome in usados:
        n += 1
        nome = f"{base} ({n})"
    return nome


def _preparar_alvo(alvo: Path, sem_quarentena: dict[Path, str]) -> str | None:
    """Cria a pasta do arquivo na quarentena. None = pronto para receber; senão, o motivo."""
    if len(str(alvo)) > quarentena.LIMITE_CAMINHO:
        return (
            f"o caminho na quarentena passaria de 260 caracteres ({len(str(alvo))}); "
            "o original fica no lugar"
        )
    base = quarentena.base_de(alvo)
    if base in sem_quarentena:
        return sem_quarentena[base]
    try:
        alvo.parent.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        if base is not None and not base.is_dir():  # sem permissão na raiz: nada sai do disco
            sem_quarentena[base] = (
                f"não deu para criar a quarentena {base} ({type(e).__name__}: {e}); "
                "nada sai deste disco"
            )
            return sem_quarentena[base]
        return f"não deu para criar a pasta na quarentena ({type(e).__name__}: {e})"
    if alvo.exists():
        return "já existe um arquivo com esse nome na quarentena (não foi substituído)"
    return None


def trocar_de_pasta(original: Path, alvo: Path) -> None:
    """Leva `original` para `alvo` no mesmo disco. Nunca substitui nem copia entre discos."""
    if alvo.exists():
        raise FileExistsError(f"já existe {alvo}")
    os.rename(original, alvo)  # no Windows, recusa se `alvo` existir ou for de outro disco


def _mover_tudo(
    con,
    destino: Path,
    candidatos: list[Candidato],
    mover_arquivo: Callable[[Path, Path], None],
    cancelar: Controle | None,
    ao_progredir: inventario.ProgressoCallback | None,
    resultado: Resultado,
    potencia: nucleos.Potencia | None,
) -> None:
    por_pasta: dict[Path, list[Candidato]] = defaultdict(list)
    for c in candidatos:
        por_pasta[c.pasta].append(c)
    medidor = inventario.Medidor(
        len(por_pasta), 2 * sum(c.tamanho for c in candidatos), ao_progredir
    )
    conferidas: dict[str, bool] = {}
    sem_quarentena: dict[Path, str] = {}

    def checar() -> None:
        if cancelar is not None:
            cancelar.checar()

    def tratar(item: tuple, ler_sha: Callable) -> None:
        """Um original: confere, anota, leva para a quarentena (um por vez, na ordem)."""
        indice, pasta, lista, n, c = item
        if n == 0:
            peso = 2 * sum(x.tamanho for x in lista)
            medidor.comecar(indice, pasta.name, peso)
            medidor.ler_conteudo(peso)
        medidor.arquivos(n, len(lista))
        checar()
        _um(item[4], ler_sha)
        if n == len(lista) - 1:
            medidor.arquivos(len(lista), len(lista))
            medidor.terminar()

    def _um(c: Candidato, ler_sha: Callable) -> None:
        original = str(c.original)
        try:
            motivo = _conferir(c, destino, conferidas, checar, medidor.leu, ler_sha)
        except Cancelado:
            raise
        except OSError as e:
            motivo = f"não deu para ler ({type(e).__name__}: {e})"
        if motivo is not None:
            resultado.falhas.append((original, motivo))
            return
        if resultado.operacao is None:
            resultado.pasta = _pasta_da_operacao(con)
            resultado.operacao = con.execute(
                "INSERT INTO operacoes (tipo, iniciada_em, pasta) VALUES (?, ?, ?)",
                (MOVER, _agora(), resultado.pasta),
            ).lastrowid
        alvo = quarentena.destino_de(c.original, resultado.pasta)
        motivo = _preparar_alvo(alvo, sem_quarentena)
        if motivo is not None:
            resultado.falhas.append((original, motivo))
            return
        item = con.execute(
            "INSERT INTO operacao_itens (operacao_id, original, sha256, tamanho, mtime_ns,"
            " copia, situacao, quarentena) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                resultado.operacao,
                original,
                c.sha256,
                c.tamanho,
                c.mtime_ns,
                c.copia,
                ENVIANDO,
                str(alvo),
            ),
        ).lastrowid
        con.commit()  # anotado antes: se o programa cair no meio, o desfazer sabe
        erro = None
        try:
            mover_arquivo(c.original, alvo)
        except Exception as e:
            erro = str(e) or type(e).__name__
        base = quarentena.base_de(alvo)
        if c.original.exists():
            con.execute("DELETE FROM operacao_itens WHERE id = ?", (item,))
            resultado.falhas.append(
                (original, f"não foi para a quarentena ({erro or 'continua no lugar'})")
            )
            if base is not None:
                quarentena.limpar_pastas_vazias(alvo.parent, base)
        else:
            con.execute(
                "UPDATE operacao_itens SET situacao = ?, feito_em = ?, erro = ? WHERE id = ?",
                (NA_QUARENTENA, _agora(), erro, item),
            )
            resultado.movidos += 1
            resultado.bytes_movidos += c.tamanho
            if base is not None:
                pasta_op = str(base / resultado.pasta)
                if pasta_op not in resultado.quarentenas:
                    resultado.quarentenas.append(pasta_op)
            if erro or not alvo.is_file():
                resultado.falhas.append(
                    (
                        original,
                        "saiu do lugar, mas confira a quarentena "
                        f"({erro or 'não apareceu lá'}); o desfazer recria pela biblioteca",
                    )
                )
        con.commit()

    try:
        itens = [
            (indice, pasta, lista, n, c)
            for indice, (pasta, lista) in enumerate(por_pasta.items(), start=1)
            for n, c in enumerate(lista)
        ]
        if potencia is None:
            for item in itens:
                tratar(item, organizacao._hash_do_arquivo)
        else:
            with nucleos.prioridade_baixa():
                organizacao.conferir_em_processos(
                    itens,
                    lambda item: [item[4].original, destino / item[4].copia],
                    tratar,
                    potencia,
                    cancelar,
                )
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


def mover(
    destino: Path = inventario.DESTINO_PADRAO,
    *,
    simular: bool = False,
    mover_arquivo: Callable[[Path, Path], None] | None = None,
    cancelar: Controle | None = None,
    ao_progredir: inventario.ProgressoCallback | None = None,
    potencia: nucleos.Potencia | None = None,
) -> Resultado:
    """Leva para a quarentena os originais de pastas soltas que já estão conferidos na biblioteca.

    `potencia`: lê os arquivos em vários processos; conferir, mover e gravar continuam um por vez,
    na mesma ordem.


    `simular` só conta (não lê conteúdo, não mexe em nada). `mover_arquivo` troca a troca de pasta
    (testes). Ao parar, levanta `Cancelado`: o que já saiu fica registrado e dá para desfazer.
    """
    destino = Path(destino).resolve()
    con = _abrir(destino)
    try:
        if not simular:
            from backup_fotos import rearrumacao

            rearrumacao.acertar_interrompidas(con, destino)  # rearrumação que caiu no meio
        resultado = Resultado(destino, simular, _agora())
        candidatos = _preparar(con, destino, resultado)
        if simular or not candidatos:
            return resultado
        _mover_tudo(
            con,
            destino,
            candidatos,
            mover_arquivo or trocar_de_pasta,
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


def formatar_resumo(resultado: Resultado) -> list[str]:
    """Resumo da quarentena em português simples (linha de comando e janela)."""
    numero, tamanho = inventario.numero, inventario.tamanho_legivel
    if resultado.simulacao:
        linhas = ["Quarentena, simulação (nada saiu do lugar ainda):"]
        if resultado.a_mover:
            linhas.append(
                f"  originais de pastas soltas que já estão na biblioteca: "
                f"{numero(resultado.a_mover)} ({tamanho(resultado.bytes_a_mover)})"
            )
            pastas = resultado.por_pasta.most_common()
            linhas += [f"    {pasta}: {numero(n)}" for pasta, n in pastas[:MAX_PASTAS_LISTADAS]]
            if len(pastas) > MAX_PASTAS_LISTADAS:
                linhas.append(f"    ... e mais {numero(len(pastas) - MAX_PASTAS_LISTADAS)} pastas")
            linhas.append(
                f"  cada um é conferido pelo SHA-256 (o original e a cópia) antes de ir para a "
                f"pasta “{quarentena.NOME}” do mesmo disco; dá para desfazer"
            )
        else:
            linhas.append(
                "  nada para a quarentena: nenhum original de pasta solta está na biblioteca"
            )
    else:
        linhas = [
            f"Quarentena: {numero(resultado.movidos)} originais "
            f"({tamanho(resultado.bytes_movidos)}) saíram do lugar, cada um conferido antes "
            "pelo SHA-256"
        ]
        linhas += [f"  estão em: {pasta}" for pasta in resultado.quarentenas]
    linhas.append("  os zips nunca saem do lugar; JSON e outros arquivos ficam onde estão")
    if resultado.ja_na_quarentena:
        linhas.append(
            f"  já estavam na quarentena (de uma vez anterior): "
            f"{numero(resultado.ja_na_quarentena)}"
        )
    if resultado.fora_do_lugar:
        linhas.append(
            f"  não estão mais na pasta (não foram mexidos pelo programa): "
            f"{numero(resultado.fora_do_lugar)}"
        )
    for titulo, lista in (
        ("não serão mexidos" if resultado.simulacao else "não foram mexidos", resultado.pulados),
        ("não foram para a quarentena (continuam no lugar)", resultado.falhas),
    ):
        if lista:
            linhas.append(f"Atenção, {numero(len(lista))} {titulo}:")
            linhas += [f"  - {o}: {m}" for o, m in lista[:MAX_LISTADOS]]
            if len(lista) > MAX_LISTADOS:
                linhas.append(f"  ... e mais {numero(len(lista) - MAX_LISTADOS)}")
    if not resultado.simulacao and resultado.movidos:
        linhas.append(
            "Para pôr de volta: Ferramentas → escolha a operação na lista → Desfazer "
            "(ou `backup-fotos desfazer`). O programa nunca apaga a quarentena: quem apaga, "
            "quando quiser, é você, no Explorer."
        )
    return linhas


# ---------- lista de operações e quarentena ----------


def _listar(con, limite: int) -> list[Operacao]:
    marcas = ", ".join("?" * len(FORA_DO_LUGAR))
    return [
        Operacao(id_, iniciada, arquivos, total or 0, pendentes or 0, desfeita, tipo)
        for id_, iniciada, desfeita, tipo, arquivos, total, pendentes in con.execute(
            "SELECT o.id, o.iniciada_em, o.desfeita_em, o.tipo, COUNT(i.id), SUM(i.tamanho),"
            f" SUM(CASE WHEN i.situacao IN ({marcas}) THEN 1 ELSE 0 END)"
            " FROM operacoes o LEFT JOIN operacao_itens i ON i.operacao_id = o.id"
            " GROUP BY o.id ORDER BY o.id DESC LIMIT ?",
            (*FORA_DO_LUGAR, limite),
        )
    ]


def listar_operacoes(destino: Path, limite: int = OPERACOES_LISTADAS) -> list[Operacao]:
    """As últimas operações, da mais nova para a mais antiga (só lê o manifesto)."""
    con = manifesto.abrir_se_existir(Path(destino).resolve())
    if con is None:
        return []
    try:
        return _listar(con, limite)
    finally:
        con.close()


def pode_desfazer(destino: Path) -> bool:
    """Há, entre as últimas operações, alguma ainda não desfeita? (só lê o manifesto)"""
    return any(not op.desfeita for op in listar_operacoes(destino))


def pastas_da_quarentena(destino: Path) -> list[Path]:
    """As pastas `Quarentena backup-fotos` que esta biblioteca já usou e que existem no disco."""
    con = manifesto.abrir_se_existir(Path(destino).resolve())
    if con is None:
        return []
    try:
        caminhos = [
            linha[0]
            for linha in con.execute(
                "SELECT quarentena FROM operacao_itens WHERE quarentena IS NOT NULL"
            )
        ]
    finally:
        con.close()
    bases: list[Path] = []
    for caminho in caminhos:
        base = quarentena.base_de(Path(caminho))
        if base is not None and base not in bases:
            bases.append(base)
    return [b for b in bases if b.is_dir()]


def ocupacao_da_quarentena(destino: Path) -> tuple[list[Path], int, int]:
    """(pastas da quarentena, arquivos, bytes) que ela ocupa hoje (só lê)."""
    bases = pastas_da_quarentena(destino)
    arquivos, tamanho = quarentena.ocupado(bases)
    return bases, arquivos, tamanho


_NOME_DA_OPERACAO = {
    REARRUMAR: "rearrumação em Ano/Mês",
    DUPLICADOS: "repetidos para a quarentena",
    JUNTAR: "originais da junção de pastas",
}


def formatar_operacoes(destino: Path) -> list[str]:
    """Lista das últimas operações e o tamanho da quarentena (linha de comando)."""
    numero, tamanho = inventario.numero, inventario.tamanho_legivel
    operacoes = listar_operacoes(destino)
    if not operacoes:
        linhas = ["Nenhuma operação registrada nesta biblioteca."]
    else:
        linhas = [f"Últimas {numero(len(operacoes))} operações (a mais nova primeiro):"]
        for op in operacoes:
            if op.desfeita:
                situacao = f"desfeita em {_data_br(op.desfeita_em)}"
            elif op.pendentes < op.arquivos:
                situacao = f"desfeita em parte: {numero(op.pendentes)} ainda fora do lugar"
            else:
                situacao = "pode desfazer"
            o_que = _NOME_DA_OPERACAO.get(op.tipo, "quarentena")
            linhas.append(
                f"  nº {op.id}, {_data_br(op.iniciada_em)}, {o_que}: {numero(op.arquivos)} "
                f"arquivos ({tamanho(op.bytes)}), {situacao}"
            )
    bases, arquivos, ocupa = ocupacao_da_quarentena(destino)
    if bases:
        linhas.append(
            f"A quarentena ocupa {tamanho(ocupa)} ({numero(arquivos)} arquivos) em: "
            + "; ".join(str(b) for b in bases)
        )
        linhas.append(
            "  O programa nunca apaga a quarentena: quem apaga, quando quiser, é você, no Explorer."
        )
    return linhas


# ---------- desfazer ----------


def _operacao(con, operacao: int | None) -> Operacao:
    recentes = _listar(con, OPERACOES_LISTADAS)
    if operacao is None:
        for op in recentes:
            if not op.desfeita:
                return op
        raise NadaParaDesfazer("Não há operação para desfazer nesta biblioteca.")
    for op in recentes:
        if op.id == operacao:
            if op.desfeita:
                raise NadaParaDesfazer(f"A operação de {_data_br(op.iniciada_em)} já foi desfeita.")
            return op
    raise NadaParaDesfazer(
        f"A operação nº {operacao} não está entre as {OPERACOES_LISTADAS} últimas desta "
        "biblioteca (os arquivos dela continuam na quarentena; dá para pôr de volta à mão)."
    )


def _conferir_na_quarentena(
    arquivo: Path, sha: str, tamanho: int | None, mtime_ns: int | None, checar: Callable
) -> str | None:
    """O arquivo da quarentena ainda é o original? (tamanho e data; se a data mudou, SHA-256)"""
    st = arquivo.stat()
    if tamanho is not None and st.st_size != tamanho:
        return "o arquivo na quarentena mudou de tamanho (fica lá, não foi posto de volta)"
    if st.st_mtime_ns != mtime_ns and (
        organizacao._hash_do_arquivo(arquivo, checar, lambda n: None) != sha
    ):
        return "o arquivo na quarentena mudou (SHA-256 não bate; fica lá, não foi posto de volta)"
    return None


def _restaurar(
    destino: Path,
    original: Path,
    sha: str,
    tamanho: int | None,
    mtime_ns: int | None,
    copia: str,
    na_quarentena: str | None,
    situacao: str,
    checar: Callable,
) -> tuple[str | None, str | None]:
    """(motivo da falha ou None, como voltou: JA_NO_LUGAR | DA_QUARENTENA | DA_BIBLIOTECA)."""
    q = Path(na_quarentena) if na_quarentena else None
    if original.exists():
        if (
            original.is_file()
            and organizacao._hash_do_arquivo(original, checar, lambda n: None) == sha
        ):
            return None, JA_NO_LUGAR
        onde = f"; ele continua na quarentena: {q}" if q is not None and q.is_file() else ""
        return f"já existe outro arquivo no lugar do original (não foi substituído){onde}", None
    if q is not None and q.is_file():
        motivo = _conferir_na_quarentena(q, sha, tamanho, mtime_ns, checar)
        if motivo is not None:
            return motivo, None
        original.parent.mkdir(parents=True, exist_ok=True)
        trocar_de_pasta(q, original)
        base = quarentena.base_de(q)
        if base is not None:
            quarentena.limpar_pastas_vazias(q.parent, base)
        return None, DA_QUARENTENA
    # plano B: sumiu da quarentena (o usuário apagou): recria pela cópia conferida da biblioteca
    # (ou, nos repetidos do F-10, pela cópia idêntica que ficou)
    if not copia:
        return "não está mais na quarentena e não há cópia idêntica para recriar", None
    arquivo = destino / copia
    if not arquivo.is_file():
        if situacao == NA_LIXEIRA:
            return (
                "a cópia sumiu da biblioteca; o original continua na Lixeira do Windows "
                "(restaure por lá: botão direito → Restaurar)",
                None,
            )
        return _sem_copia(copia), None
    motivo = organizacao.copiar_conferido(
        partial(open, arquivo, "rb"), original, sha, None, checar=checar
    )
    if motivo is not None:
        return motivo, None
    if mtime_ns is not None:
        os.utime(original, ns=(mtime_ns, mtime_ns))  # a data de modificação de antes
    return None, DA_BIBLIOTECA


def _sem_copia(copia: str) -> str:
    if not copia:
        return "não está mais na quarentena e não há cópia idêntica para recriar"
    if Path(copia).is_absolute():  # repetidos do F-10: a cópia que ficou fica em qualquer pasta
        return f"não está mais na quarentena e a cópia que ficou sumiu ({copia})"
    return "não está mais na quarentena e a cópia sumiu da biblioteca"


def _limpar_anotacao(con, destino: Path, original: str, sha: str) -> None:
    """O arquivo voltou para a biblioteca: deixa de estar "tirado pelo usuário" (F-10)."""
    try:
        relativo = Path(original).relative_to(destino).as_posix()
    except ValueError:
        return
    con.execute(
        "UPDATE biblioteca SET tirada_em = NULL WHERE caminho = ? AND sha256 = ?", (relativo, sha)
    )


def desfazer(
    destino: Path = inventario.DESTINO_PADRAO,
    *,
    operacao: int | None = None,
    simular: bool = False,
    cancelar: Controle | None = None,
    ao_progredir: inventario.ProgressoCallback | None = None,
) -> ResultadoDesfazer:
    """Põe de volta os originais de uma operação (padrão: a mais nova ainda não desfeita).

    Cada um volta da quarentena para o caminho de antes (troca de pasta, sem copiar). O que sumiu
    da quarentena é recriado pela cópia conferida da biblioteca. Nada é substituído. Se tudo
    voltar, a operação fica desfeita; se algo falhar, rodar de novo tenta só o que faltou.
    Operação de rearrumação: cada arquivo da biblioteca volta ao caminho antigo
    (`rearrumacao.desfazer`). Operação de repetidos (F-10): `destino` é a pasta do registro (a
    biblioteca, ou a pasta do usuário quando a busca foi feita sem biblioteca).
    """
    destino = Path(destino).resolve()
    con = manifesto.abrir_se_existir(destino)
    if con is None:
        raise NadaParaDesfazer("Não há operação para desfazer nesta biblioteca.")
    try:
        op = _operacao(con, operacao)
        operacao, iniciada_em = op.id, op.iniciada_em
        if op.tipo == REARRUMAR:
            from backup_fotos import rearrumacao

            return rearrumacao.desfazer(
                con, destino, op, simular=simular, cancelar=cancelar, ao_progredir=ao_progredir
            )
        marcas = ", ".join("?" * len(FORA_DO_LUGAR))
        itens = con.execute(
            "SELECT id, original, sha256, tamanho, mtime_ns, copia, quarentena, situacao"
            f" FROM operacao_itens WHERE operacao_id = ? AND situacao IN ({marcas}) ORDER BY id",
            (operacao, *FORA_DO_LUGAR),
        ).fetchall()
        if op.tipo != DUPLICADOS:
            # a cópia pode ter mudado de nome depois (rearrumação em Ano/Mês): vale onde está hoje
            atuais = dict(con.execute("SELECT sha256, caminho FROM biblioteca").fetchall())
            itens = [(*linha[:5], atuais.get(linha[2], linha[5]), *linha[6:]) for linha in itens]
        resultado = ResultadoDesfazer(
            destino, simular, _agora(), operacao, iniciada_em, tipo=op.tipo
        )
        resultado.a_restaurar = len(itens)
        resultado.bytes_a_restaurar = sum(linha[3] or 0 for linha in itens)
        if simular:
            for _, original, _, _, _, copia, na_quarentena, _ in itens:
                if Path(original).exists():
                    resultado.ja_no_lugar += 1
                elif na_quarentena and Path(na_quarentena).is_file():
                    continue
                elif copia and (destino / copia).is_file():
                    resultado.a_recriar += 1
                else:
                    resultado.falhas.append((original, _sem_copia(copia)))
            return resultado

        medidor = inventario.Medidor(1, resultado.bytes_a_restaurar, ao_progredir)
        medidor.comecar(1, "originais", resultado.bytes_a_restaurar)
        medidor.ler_conteudo(resultado.bytes_a_restaurar)

        def checar() -> None:
            if cancelar is not None:
                cancelar.checar()

        ultimo_commit = time.monotonic()
        for n, (item, original, sha, tamanho, mtime_ns, copia, q, situacao) in enumerate(itens):
            medidor.arquivos(n, len(itens))
            checar()
            try:
                motivo, como = _restaurar(
                    destino, Path(original), sha, tamanho, mtime_ns, copia, q, situacao, checar
                )
            except Cancelado:
                raise
            except OSError as e:
                motivo, como = f"{type(e).__name__}: {e}", None
            medidor.leu(tamanho or 0)
            if motivo is not None:
                resultado.falhas.append((original, motivo))
                continue
            con.execute(
                "UPDATE operacao_itens SET situacao = ?, restaurado_em = ? WHERE id = ?",
                (RESTAURADO, _agora(), item),
            )
            if op.tipo == DUPLICADOS:
                _limpar_anotacao(con, destino, original, sha)
            resultado.ja_no_lugar += como == JA_NO_LUGAR
            resultado.restaurados += como != JA_NO_LUGAR
            resultado.da_biblioteca += como == DA_BIBLIOTECA
            if time.monotonic() - ultimo_commit >= GRAVAR_A_CADA:
                con.commit()
                ultimo_commit = time.monotonic()
        medidor.arquivos(len(itens), len(itens))
        medidor.terminar()
        if not resultado.falhas:
            con.execute("UPDATE operacoes SET desfeita_em = ? WHERE id = ?", (_agora(), operacao))
            resultado.desfeita = True
        con.commit()
        return resultado
    except Cancelado:
        con.commit()
        raise
    finally:
        con.close()


def _copia_de(resultado: ResultadoDesfazer) -> str:
    if resultado.tipo == DUPLICADOS:
        return "cópia idêntica que ficou, conferida"
    if resultado.tipo == JUNTAR:
        return "cópia conferida no destino da junção"
    return "cópia conferida da biblioteca"


def formatar_desfazer(resultado: ResultadoDesfazer) -> list[str]:
    if resultado.tipo == REARRUMAR:
        from backup_fotos import rearrumacao

        return rearrumacao.formatar_desfazer(resultado)
    numero, tamanho = inventario.numero, inventario.tamanho_legivel
    quando = _data_br(resultado.operacao_em)
    if resultado.simulacao:
        linhas = [
            f"Desfazer, simulação (nada mudou ainda): a operação de {quando} tirou do lugar "
            f"{numero(resultado.a_restaurar)} originais ({tamanho(resultado.bytes_a_restaurar)})",
            "  cada um volta da quarentena para o lugar de antes; nada é substituído",
        ]
        if resultado.a_recriar:
            linhas.append(
                f"  {numero(resultado.a_recriar)} não estão mais na quarentena: serão recriados "
                f"a partir da {_copia_de(resultado)} (SHA-256), com a data de antes"
            )
        if resultado.ja_no_lugar:
            linhas.append(f"  já há um arquivo no lugar de {numero(resultado.ja_no_lugar)} deles")
    else:
        linhas = [
            f"Desfazer a operação de {quando}: {numero(resultado.restaurados)} originais voltaram "
            "para o lugar"
        ]
        if resultado.da_biblioteca:
            linhas.append(
                f"  atenção: {numero(resultado.da_biblioteca)} não estavam mais na quarentena e "
                f"foram recriados a partir da {_copia_de(resultado)} (SHA-256)"
            )
        if resultado.ja_no_lugar:
            linhas.append(f"  já estavam no lugar: {numero(resultado.ja_no_lugar)}")
        if resultado.desfeita:
            linhas.append("  operação desfeita.")
    if resultado.falhas:
        linhas.append(f"Atenção, {numero(len(resultado.falhas))} não voltaram:")
        linhas += [f"  - {o}: {m}" for o, m in resultado.falhas[:MAX_LISTADOS]]
        if len(resultado.falhas) > MAX_LISTADOS:
            linhas.append(f"  ... e mais {numero(len(resultado.falhas) - MAX_LISTADOS)}")
        if not resultado.simulacao:
            linhas.append("  Rode o desfazer de novo para tentar outra vez só o que faltou.")
    return linhas
