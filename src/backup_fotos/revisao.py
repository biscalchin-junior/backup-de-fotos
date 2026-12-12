"""F-10, Etapa 2 (`docs/roteiro-duplicados.md`): grupos para revisar e sugestão de qual fica.

Parte dos grupos que a busca (`duplicados.py`) gravou e monta o que a pessoa revisa. Nada sai do
lugar aqui: só se **anota a escolha** (mover para a quarentena é a Etapa 3).

- **Pares andam juntos** (`Unidade`): Live Photo (HEIC/JPG + MOV/MP4 de mesmo nome), RAW + JPG,
  arquivos de edição (`.AAE`, `.xmp`) e o `.json` do Google. A escolha é sempre da unidade inteira.
  Arquivo de apoio que serve a duas unidades não é de nenhuma (fica onde está).
- **Um grupo por conjunto de unidades:** os grupos dos 4 tipos que têm alguma unidade em comum são
  juntados, para uma unidade nunca ter duas escolhas diferentes.
- **Sugestão de qual fica**, nesta ordem: pasta preferida, biblioteca, mais arquivos de foto/vídeo
  juntos, maior resolução, mais dados de câmera, tem GPS, data mais antiga, nome sem marca de cópia.
- **Pasta intocável:** só serve de comparação; o que está nela sempre fica.
- **Aceitar em massa:** só tira a unidade cujas fotos e vídeos têm, byte a byte (SHA-256), cópia
  numa unidade que fica.
- **"Não são repetidas":** guarda o SHA-256 das cópias; o grupo não volta nas próximas buscas
  enquanto não aparecer um arquivo novo nele. Dá para desmarcar.
- **Guarda e continua:** pasta preferida, intocáveis e escolhas ficam no manifesto.
- Arquivo que mudou ou sumiu desde a busca fica fora da revisão e é listado (`Revisao.fora`);
  o que já foi para a quarentena (`tirar.py`, Etapa 3) aparece como tal.
"""

from __future__ import annotations

import csv
import json
import os
import re
import time
from collections import Counter, defaultdict
from collections.abc import Iterable
from contextlib import nullcontext
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from backup_fotos import (
    casamento,
    datas,
    duplicados,
    inventario,
    manifesto,
    mover,
    nucleos,
    relatorio,
)

FICA = "fica"
SAI = "sai"

ARQUIVO_HTML = "duplicados.html"
ARQUIVO_CSV = "duplicados.csv"

_FOTO_DO_PAR = {"jpg", "jpeg", "heic", "heif"}
_VIDEO_DO_PAR = {"mov", "mp4"}
_RAW = {"dng", "cr2", "cr3", "nef", "arw", "raf", "orf", "rw2"}
_EDICAO = {"aae", "xmp"}
_APOIO = _EDICAO | {"json"}
_AAE_DA_ORIGINAL = re.compile(r"^(img_)o(\d+)$")  # iPhone: IMG_O1234.AAE é de IMG_1234
_NOME_DE_COPIA = re.compile(r"\(\d+\)$|c[oó]pia|copy|-wa\d{4}", re.IGNORECASE)


# ---------- o que a pessoa revisa ----------


@dataclass
class Arquivo:
    caminho: Path
    papel: str  # foto | video | apoio
    tamanho: int
    mtime_ns: int
    sha256: str | None = None  # só foto e vídeo


@dataclass
class Unidade:
    """Um arquivo e os que andam junto com ele (o primeiro é o principal)."""

    arquivos: list[Arquivo]
    largura: int | None = None
    altura: int | None = None
    gps: bool = False
    campos_exif: int = 0
    data: datetime | None = None
    variante: str | None = None  # parecida: "girada 90°", "espelhada"...

    @property
    def principal(self) -> Path:
        return self.arquivos[0].caminho

    @property
    def chave(self) -> str:
        return str(self.principal)

    @property
    def bytes(self) -> int:
        return sum(a.tamanho for a in self.arquivos)

    @property
    def midias(self) -> list[Arquivo]:
        return [a for a in self.arquivos if a.papel != "apoio"]

    @property
    def shas(self) -> Counter:
        return Counter(a.sha256 for a in self.midias)

    @property
    def tem_edicao(self) -> bool:
        return any(_extensao(a.caminho.name) in _EDICAO for a in self.arquivos)


@dataclass
class Grupo:
    tipos: tuple[str, ...]  # os tipos de busca que juntaram estas unidades
    unidades: list[Unidade]  # a sugerida primeiro
    rigor: str | None = None

    @property
    def sugerida(self) -> Unidade:
        return self.unidades[0]

    @property
    def bytes(self) -> int:
        return sum(u.bytes for u in self.unidades)

    @property
    def identico(self) -> bool:
        """Todas as unidades têm exatamente as mesmas fotos e vídeos."""
        return all(u.shas == self.unidades[0].shas for u in self.unidades)

    @property
    def provavel(self) -> bool:
        """Só mesmo nome e tamanho, e o conteúdo não confirmou."""
        return self.tipos == (duplicados.RAPIDA,) and not self.identico


@dataclass
class Revisao:
    busca_id: int
    biblioteca: Path | None
    preferida: Path | None = None
    intocaveis: list[Path] = field(default_factory=list)
    grupos: list[Grupo] = field(default_factory=list)
    escolhas: dict[str, str] = field(default_factory=dict)  # chave da unidade -> fica | sai
    fora: list[tuple[str, str]] = field(default_factory=list)  # (caminho, motivo)
    fuso: datas.Fuso = None

    def intocavel(self, u: Unidade) -> bool:
        return any(_dentro(a.caminho, p) for a in u.arquivos for p in self.intocaveis)

    def decidido(self, g: Grupo) -> bool:
        return all(u.chave in self.escolhas for u in g.unidades)

    def saem(self, g: Grupo) -> list[Unidade]:
        return [u for u in g.unidades if self.escolhas.get(u.chave) == SAI]

    def sugestao_de_saida(self, g: Grupo) -> list[Unidade]:
        return [u for u in g.unidades[1:] if not self.intocavel(u)]

    @property
    def espaco_liberado(self) -> int:
        """Bytes que saem com as escolhas feitas."""
        return sum(u.bytes for g in self.grupos for u in self.saem(g))


def _extensao(nome: str) -> str:
    _, ponto, ext = nome.rpartition(".")
    return ext.casefold() if ponto else ""


def _sem_extensao(nome: str) -> str:
    raiz, ponto, _ = nome.rpartition(".")
    return (raiz if ponto else nome).casefold()


def _dentro(arquivo: Path, pasta: Path) -> bool:
    a = os.path.normcase(str(arquivo))
    p = os.path.normcase(str(pasta)).rstrip(os.sep)
    return a.startswith(p + os.sep)


def _agora() -> str:
    return datetime.now().isoformat(timespec="seconds")


# ---------- pares ----------


def _unidades_da_pasta(pasta: Path) -> dict[str, list[tuple[Path, str, int, int]]]:
    """{foto ou vídeo da pasta: unidade dele}; a unidade é [(caminho, papel, tamanho, mtime)]."""
    midias: dict[str, tuple[Path, str, int, int]] = {}
    apoios: dict[str, tuple[Path, str, int, int]] = {}
    with os.scandir(pasta) as it:
        for entrada in it:
            try:
                if not entrada.is_file(follow_symlinks=False):
                    continue
                stat = entrada.stat(follow_symlinks=False)
            except OSError:
                continue
            tipo = casamento.tipo_pelo_nome(entrada.name)
            if tipo and tipo[0] in ("foto", "video"):
                papel, destino = tipo[0], midias
            elif _extensao(entrada.name) in _APOIO:
                papel, destino = "apoio", apoios
            else:
                continue
            destino[entrada.name] = (Path(entrada.path), papel, stat.st_size, stat.st_mtime_ns)

    por_raiz: dict[str, list[str]] = defaultdict(list)
    for nome in midias:
        por_raiz[_sem_extensao(nome)].append(nome)
    unidade_de: dict[str, list[tuple[Path, str, int, int]]] = {}
    for nomes in por_raiz.values():
        extensoes = {_extensao(n) for n in nomes}
        junta = extensoes & _FOTO_DO_PAR and extensoes & (_VIDEO_DO_PAR | _RAW)
        par = [n for n in nomes if _extensao(n) in _FOTO_DO_PAR | _VIDEO_DO_PAR | _RAW]
        for nome in nomes:
            if not (junta and nome in par):
                unidade_de[nome] = [midias[nome]]
        if junta:
            juntos = [midias[n] for n in par]
            for nome in par:
                unidade_de[nome] = juntos

    for nome, apoio in apoios.items():
        raiz, ext = _sem_extensao(nome), _extensao(nome)
        donos = []
        for midia in midias:
            if ext == "json":
                serve = any(
                    n.casefold() == nome.casefold()
                    for n, regra in casamento.nomes_de_json(midia)
                    if regra != "editado"
                )
            else:
                alvo = _AAE_DA_ORIGINAL.sub(r"\1\2", raiz) if ext == "aae" else raiz
                serve = raiz == midia.casefold() or alvo == _sem_extensao(midia)
            if serve:
                donos.append(unidade_de[midia])
        if donos and all(d is donos[0] for d in donos):  # de uma unidade só
            donos[0].append(apoio)

    for unidade in unidade_de.values():  # principal primeiro: foto comum, RAW, vídeo, apoio
        unidade.sort(
            key=lambda a: (
                ("foto", "video", "apoio").index(a[1]),
                _extensao(a[0].name) in _RAW,
                -a[2],
                a[0].name.casefold(),
            )
        )
    return {str(midias[nome][0]): unidade for nome, unidade in unidade_de.items()}


# ---------- montar a revisão ----------


def _unidades_dos_grupos(
    brutos: list[duplicados.Grupo], r: Revisao, tirados: set[str] = frozenset()
) -> tuple[dict[str, Unidade], list[tuple[duplicados.Grupo, dict[str, duplicados.Membro]]]]:
    """As unidades de cada grupo gravado, sem os arquivos que mudaram ou sumiram.

    `tirados`: caminhos que uma operação ainda não desfeita levou para a quarentena.
    """
    sumiu = "não foi encontrado"
    pastas: dict[Path, dict] = {}
    unidades: dict[str, Unidade] = {}
    fora: dict[str, str] = {}
    ligados = []
    for bruto in brutos:
        daqui: dict[str, duplicados.Membro] = {}
        for m in bruto.membros:
            if str(m.caminho) in fora:
                continue
            try:
                stat = m.caminho.stat()
                if (stat.st_size, stat.st_mtime_ns) != (m.tamanho, m.mtime_ns):
                    fora[str(m.caminho)] = "mudou desde a busca"
                    continue
                pasta = m.caminho.parent
                if pasta not in pastas:
                    pastas[pasta] = _unidades_da_pasta(pasta)
            except OSError:
                fora[str(m.caminho)] = _sumiu(m.caminho, tirados, sumiu)
                continue
            arquivos = pastas[pasta].get(str(m.caminho))
            if arquivos is None:
                fora[str(m.caminho)] = _sumiu(m.caminho, tirados, sumiu)
                continue
            chave = str(arquivos[0][0])
            if chave not in unidades:
                unidades[chave] = Unidade([Arquivo(*a) for a in arquivos])
            daqui[chave] = m
        ligados.append((bruto, daqui))
    r.fora = sorted(fora.items())
    return unidades, ligados


def _sumiu(caminho: Path, tirados: set[str], motivo: str) -> str:
    return "foi para a quarentena" if str(caminho) in tirados else motivo


def _ler_unidades(
    con,
    unidades: dict[str, Unidade],
    r: Revisao,
    controle: duplicados.Parada,
    ao_progredir: duplicados.ProgressoCallback | None,
    potencia: nucleos.Potencia | None,
) -> None:
    """SHA-256 de cada foto e vídeo; do principal, resolução, GPS e data (usa o cache).

    Com `potencia`, os arquivos são abertos em vários processos; só este grava no registro.
    """
    lidos: dict[str, duplicados._Arquivo] = {}
    for u in unidades.values():
        for a in u.midias:
            lidos[str(a.caminho)] = duplicados._Arquivo(a.caminho, a.papel, a.tamanho, a.mtime_ns)
    duplicados._carregar_cache(con, list(lidos.values()))
    principais = set(unidades)
    erros: dict[str, str] = {}

    def checar() -> None:
        inventario._checar(controle)

    fila = []
    for chave, a in lidos.items():
        sha = a.sha256 is None
        visual = chave in principais and a.tipo == "foto" and a.visual is None
        data = chave in principais and a.data is None
        if sha or visual or data:
            fila.append((a, sha, visual, data))
    ja_no_cache = len(lidos) - len(fila)
    bytes_total = sum(
        a.tamanho if sha or visual else min(a.tamanho, datas.BYTES_CABECALHO)
        for a, sha, visual, _ in fila
    )
    feitos = feitos_bytes = 0
    ultima_gravacao = time.monotonic()

    def ao_ler(n: int) -> None:
        nonlocal feitos_bytes
        feitos_bytes += n

    def anotar(a: duplicados._Arquivo, motivo: str | None) -> None:
        nonlocal feitos, ultima_gravacao
        feitos += 1
        if motivo is not None:
            erros[a.chave] = motivo
            return
        duplicados._gravar_cache(con, a)
        if time.monotonic() - ultima_gravacao >= duplicados.GRAVAR_A_CADA:
            con.commit()
            ultima_gravacao = time.monotonic()
        if ao_progredir is not None:
            total = len(lidos)
            ao_progredir(
                duplicados.Progresso(
                    "ler", ja_no_cache + feitos, total, feitos_bytes, bytes_total, a.chave
                )
            )

    try:
        if potencia is not None:
            duplicados._ler_em_processos(fila, potencia, controle, anotar, ao_ler)
        else:
            for a, sha, visual, data in fila:
                checar()
                try:
                    duplicados._ler(a, sha, visual, data, checar, ao_ler)
                except OSError as e:
                    anotar(a, e.strerror or str(e))
                    continue
                anotar(a, None)
    finally:
        con.commit()  # parada ou erro no meio: o que foi lido fica no cache

    for chave, u in list(unidades.items()):
        problema = [str(a.caminho) for a in u.midias if str(a.caminho) in erros]
        if problema:
            r.fora += [(c, f"não deu para ler: {erros[c]}") for c in problema]
            del unidades[chave]
            continue
        for a in u.midias:
            a.sha256 = lidos[str(a.caminho)].sha256
        p = lidos[chave]
        u.largura, u.altura = p.largura, p.altura
        u.gps, u.campos_exif = bool(p.gps), p.campos_exif or 0
        u.data = datas.local(datas.de_texto(p.data), r.fuso) if p.data else None


def _ordem(r: Revisao, u: Unidade) -> tuple:
    """Quanto menor, melhor para ficar."""
    preferida = r.preferida is not None and any(_dentro(a.caminho, r.preferida) for a in u.arquivos)
    na_biblioteca = r.biblioteca is not None and _dentro(u.principal, r.biblioteca)
    return (
        not preferida,
        not na_biblioteca,
        -len(u.midias),
        -(u.largura or 0) * (u.altura or 0),
        -u.campos_exif,
        not u.gps,
        u.data is None,
        u.data.isoformat() if u.data else "",
        bool(_NOME_DE_COPIA.search(u.principal.stem)),
        len(u.chave),
        u.chave.casefold(),
    )


def _juntar(
    unidades: dict[str, Unidade],
    ligados: list[tuple[duplicados.Grupo, dict[str, duplicados.Membro]]],
) -> list[Grupo]:
    """Um grupo para cada conjunto de unidades ligadas por qualquer tipo de busca."""
    pai: dict[str, str] = {}

    def raiz(x: str) -> str:
        pai.setdefault(x, x)
        while pai[x] != x:
            pai[x] = pai[pai[x]]
            x = pai[x]
        return x

    uteis = []
    for bruto, membros in ligados:
        chaves = [c for c in membros if c in unidades]
        if len(chaves) < 2:  # os dois eram um par (RAW+JPG) ou o outro saiu
            continue
        for c in chaves[1:]:
            pai[raiz(c)] = raiz(chaves[0])
        uteis.append((bruto, chaves, membros))

    juntas: dict[str, set[str]] = defaultdict(set)
    tipos: dict[str, set[str]] = defaultdict(set)
    rigores: dict[str, str] = {}
    for bruto, chaves, membros in uteis:
        topo = raiz(chaves[0])
        juntas[topo].update(chaves)
        tipos[topo].add(bruto.tipo)
        if bruto.tipo == duplicados.PARECIDA:
            rigores[topo] = bruto.rigor
            for c in chaves:
                unidades[c].variante = membros[c].variante
    return [
        Grupo(
            tuple(t for t in duplicados.TIPOS if t in tipos[topo]),
            [unidades[c] for c in sorted(chaves)],
            rigores.get(topo),
        )
        for topo, chaves in juntas.items()
    ]


def _ordenar(r: Revisao) -> None:
    for g in r.grupos:
        g.unidades.sort(key=lambda u: _ordem(r, u))
    r.grupos.sort(key=lambda g: (-g.bytes, g.sugerida.chave.casefold()))


def montar(
    busca_id: int,
    biblioteca: Path | None = None,
    controle: duplicados.Parada = None,
    ao_progredir: duplicados.ProgressoCallback | None = None,
    fuso: datas.Fuso = None,
    potencia: nucleos.Potencia | None = None,
) -> Revisao:
    """A revisão de uma busca, com o que já tinha sido escolhido (serve para continuar depois).

    `potencia`: abre os arquivos em vários processos, em prioridade baixa; None = um núcleo.
    """
    biblioteca = Path(biblioteca).resolve() if biblioteca is not None else None
    r = Revisao(busca_id, biblioteca, fuso=fuso)
    con = duplicados.abrir_registro(biblioteca)
    try:
        ajustes = con.execute(
            "SELECT preferida, intocaveis FROM dup_ajustes WHERE busca_id = ?", (busca_id,)
        ).fetchone()
        if ajustes:
            r.preferida = Path(ajustes[0]) if ajustes[0] else None
            r.intocaveis = [Path(p) for p in json.loads(ajustes[1])]
        unidades, ligados = _unidades_dos_grupos(
            duplicados.carregar_grupos(con, busca_id),
            r,
            mover._registrados(con, mover.DUPLICADOS),
        )
        with nucleos.prioridade_baixa() if potencia else nullcontext():
            _ler_unidades(con, unidades, r, controle, ao_progredir, potencia)
        marcadas = [
            Counter(json.loads(shas))
            for (shas,) in con.execute("SELECT shas FROM dup_nao_repetidas")
        ]
        r.grupos = [
            g
            for g in _juntar(unidades, ligados)
            if not any(_shas_do_grupo(g) <= marcada for marcada in marcadas)
        ]
        _ordenar(r)
        atuais = {u.chave: u for g in r.grupos for u in g.unidades}
        for caminho, acao in con.execute(
            "SELECT caminho, acao FROM dup_escolhas WHERE busca_id = ?", (busca_id,)
        ):
            u = atuais.get(caminho)
            if u is not None and not (acao == SAI and r.intocavel(u)):
                r.escolhas[caminho] = acao
        for g in r.grupos:  # nunca um grupo inteiro marcado para sair
            if len(r.saem(g)) == len(g.unidades):
                for u in g.unidades:
                    del r.escolhas[u.chave]
    finally:
        con.close()
    return r


def ultima_revisao(biblioteca: Path | None = None) -> tuple[int, str] | None:
    """(busca, quando começou) da última busca terminada que achou algo, ou None."""
    con = duplicados.abrir_registro(biblioteca)
    try:
        return con.execute(
            "SELECT id, iniciada_em FROM dup_buscas WHERE situacao = 'terminada' AND grupos > 0"
            " ORDER BY id DESC LIMIT 1"
        ).fetchone()
    finally:
        con.close()


# ---------- escolhas ----------


def _gravar_escolhas(r: Revisao, chaves: Iterable[str]) -> None:
    con = duplicados.abrir_registro(r.biblioteca)
    try:
        for chave in chaves:
            if chave in r.escolhas:
                con.execute(
                    "INSERT INTO dup_escolhas (busca_id, caminho, acao) VALUES (?, ?, ?)"
                    " ON CONFLICT(busca_id, caminho) DO UPDATE SET acao = excluded.acao",
                    (r.busca_id, chave, r.escolhas[chave]),
                )
            else:
                con.execute(
                    "DELETE FROM dup_escolhas WHERE busca_id = ? AND caminho = ?",
                    (r.busca_id, chave),
                )
        con.commit()
    finally:
        con.close()


def escolher(r: Revisao, g: Grupo, ficam: Iterable[str]) -> None:
    """Escolhe quais unidades do grupo ficam; as outras saem (as intocáveis ficam sempre)."""
    ficam = set(ficam)
    chaves = {u.chave for u in g.unidades}
    if not ficam <= chaves:
        raise ValueError("Essa cópia não é deste grupo.")
    ficam |= {u.chave for u in g.unidades if r.intocavel(u)}
    if not ficam:
        raise ValueError("Pelo menos uma cópia tem de ficar.")
    for chave in chaves:
        r.escolhas[chave] = FICA if chave in ficam else SAI
    _gravar_escolhas(r, chaves)


def desfazer_escolha(r: Revisao, g: Grupo) -> None:
    """O grupo volta a ficar sem escolha."""
    for u in g.unidades:
        r.escolhas.pop(u.chave, None)
    _gravar_escolhas(r, [u.chave for u in g.unidades])


def aceitar_identicas(r: Revisao) -> int:
    """Aceitar em massa: nos grupos sem escolha, tira só o que tem cópia byte a byte que fica.

    Parecida e mesma hora sem cópia exata continuam sem escolha. Devolve quantas unidades saem.
    """
    mudadas: list[str] = []
    saem = 0
    for g in r.grupos:
        if any(u.chave in r.escolhas for u in g.unidades):
            continue
        ficam: list[Unidade] = []
        guardiaes: set[str] = set()
        # as intocáveis primeiro: nunca saem e podem justificar a saída de outras
        for u in sorted(g.unidades, key=lambda u: not r.intocavel(u)):
            cobertas = [f for f in ficam if u.shas <= f.shas]
            if cobertas and not r.intocavel(u):
                r.escolhas[u.chave] = SAI
                guardiaes.add(cobertas[0].chave)
                mudadas.append(u.chave)
                saem += 1
            else:
                ficam.append(u)
        for chave in guardiaes:
            r.escolhas[chave] = FICA
            mudadas.append(chave)
    _gravar_escolhas(r, mudadas)
    return saem


def ajustar(r: Revisao, preferida: Path | None, intocaveis: Iterable[Path]) -> None:
    """Muda a pasta preferida e as intocáveis (valem para todos os grupos) e guarda."""
    r.preferida = Path(preferida).resolve() if preferida else None
    r.intocaveis = [Path(p).resolve() for p in intocaveis]
    _ordenar(r)
    mudadas = []
    for g in r.grupos:
        for u in g.unidades:
            if r.escolhas.get(u.chave) == SAI and r.intocavel(u):
                r.escolhas[u.chave] = FICA
                mudadas.append(u.chave)
    con = duplicados.abrir_registro(r.biblioteca)
    try:
        con.execute(
            "INSERT INTO dup_ajustes (busca_id, preferida, intocaveis) VALUES (?, ?, ?)"
            " ON CONFLICT(busca_id) DO UPDATE SET preferida = excluded.preferida,"
            " intocaveis = excluded.intocaveis",
            (
                r.busca_id,
                str(r.preferida) if r.preferida else None,
                json.dumps([str(p) for p in r.intocaveis], ensure_ascii=False),
            ),
        )
        con.commit()
    finally:
        con.close()
    _gravar_escolhas(r, mudadas)


# ---------- avisos ----------


def avisos(g: Grupo, saem: Iterable[Unidade]) -> list[str]:
    """O que se perderia se `saem` saísse do grupo (o que fica nunca é alterado)."""
    saem = list(saem)
    fora = {u.chave for u in saem}
    ficam = [u for u in g.unidades if u.chave not in fora]
    mensagens = []
    if any(u.gps for u in saem) and not any(u.gps for u in ficam):
        mensagens.append("A cópia que sai tem localização (GPS) e a que fica não tem.")
    if any(u.data for u in saem) and not any(u.data for u in ficam):
        mensagens.append("A cópia que sai tem a data da foto e a que fica não tem.")
    guardados = {sha for u in ficam for sha in u.shas}
    unicos = [a.caminho.name for u in saem for a in u.midias if a.sha256 not in guardados]
    if unicos:
        mensagens.append("Sem cópia exata entre os que ficam: " + ", ".join(unicos) + ".")
    if any(u.tem_edicao for u in saem) and not any(u.tem_edicao for u in ficam):
        mensagens.append("A cópia que sai tem arquivo de edição (.AAE/.xmp) e a que fica não tem.")
    return mensagens


# ---------- "não são repetidas" ----------


def _shas_do_grupo(g: Grupo) -> Counter:
    return sum((u.shas for u in g.unidades), Counter())


def nao_sao_repetidas(r: Revisao, g: Grupo) -> None:
    """Tira o grupo da revisão e das próximas buscas (as escolhas dele são apagadas)."""
    desfazer_escolha(r, g)
    con = duplicados.abrir_registro(r.biblioteca)
    try:
        con.execute(
            "INSERT OR IGNORE INTO dup_nao_repetidas (shas, caminhos, marcada_em) VALUES (?, ?, ?)",
            (
                json.dumps(sorted(_shas_do_grupo(g).elements())),
                json.dumps([u.chave for u in g.unidades], ensure_ascii=False),
                _agora(),
            ),
        )
        con.commit()
    finally:
        con.close()
    r.grupos.remove(g)


def marcadas_como_nao_repetidas(biblioteca: Path | None = None) -> list[tuple[int, list[str]]]:
    """(número, caminhos) de cada grupo marcado, o mais recente primeiro (para desmarcar)."""
    con = duplicados.abrir_registro(biblioteca)
    try:
        return [
            (numero, json.loads(caminhos))
            for numero, caminhos in con.execute(
                "SELECT id, caminhos FROM dup_nao_repetidas ORDER BY id DESC"
            )
        ]
    finally:
        con.close()


def desmarcar(numero: int, biblioteca: Path | None = None) -> None:
    con = duplicados.abrir_registro(biblioteca)
    try:
        con.execute("DELETE FROM dup_nao_repetidas WHERE id = ?", (numero,))
        con.commit()
    finally:
        con.close()


# ---------- exportar ----------

_COLUNAS = (
    "grupo",
    "tipos",
    "escolha",
    "sugestão",
    "arquivo",
    "tamanho (bytes)",
    "resolução",
    "data da foto",
    "GPS",
)


def _linhas(r: Revisao, numero: int, g: Grupo) -> list[tuple]:
    sugeridas = {u.chave for u in r.sugestao_de_saida(g)}
    tipos = ", ".join(duplicados.NOMES_DOS_TIPOS[t] for t in g.tipos)
    linhas = []
    for u in g.unidades:
        for a in u.arquivos:
            principal = a.caminho == u.principal
            linhas.append(
                (
                    numero,
                    tipos,
                    r.escolhas.get(u.chave, "sem escolha"),
                    SAI if u.chave in sugeridas else FICA,
                    str(a.caminho),
                    a.tamanho,
                    f"{u.largura}×{u.altura}" if principal and u.largura else "",
                    u.data.strftime("%d/%m/%Y %H:%M:%S") if principal and u.data else "",
                    "sim" if principal and u.gps else "",
                )
            )
    return linhas


def exportar(r: Revisao) -> tuple[Path, Path]:
    """Grava a lista de grupos em HTML e CSV junto do registro. Devolve (html, csv)."""
    pasta = manifesto.caminho(duplicados.pasta_do_registro(r.biblioteca)).parent
    pasta.mkdir(parents=True, exist_ok=True)
    arquivo_html, arquivo_csv = pasta / ARQUIVO_HTML, pasta / ARQUIVO_CSV

    temporario = arquivo_csv.with_name(arquivo_csv.name + ".parcial")
    with open(temporario, "w", encoding="utf-8-sig", newline="") as saida:
        escritor = csv.writer(saida, delimiter=";")
        escritor.writerow(_COLUNAS)
        for numero, g in enumerate(r.grupos, start=1):
            escritor.writerows(_linhas(r, numero, g))
    os.replace(temporario, arquivo_csv)

    e = relatorio._e
    p = [
        "<!DOCTYPE html>",
        '<html lang="pt-BR"><head><meta charset="utf-8">',
        "<title>Arquivos repetidos</title>",
        f"<style>{relatorio._CSS}</style></head><body>",
        "<h1>Arquivos repetidos</h1>",
        f'<p class="sub">{inventario.numero(len(r.grupos))} grupos · '
        f"{inventario.numero(r.espaco_liberado)} bytes a liberar com as escolhas feitas.</p>",
    ]
    for numero, g in enumerate(r.grupos, start=1):
        p.append(f"<h2>Grupo {numero}</h2>")
        saem = r.saem(g) if r.decidido(g) else r.sugestao_de_saida(g)
        p += [f'<p class="aviso">{e(m)}</p>' for m in avisos(g, saem)]
        p.append(relatorio._tabela(_COLUNAS[1:], [x[1:] for x in _linhas(r, numero, g)], {5}))
    if r.fora:
        p.append("<h2>Fora da revisão</h2>")
        p.append(relatorio._tabela(("Arquivo", "Motivo"), r.fora))
    p.append("</body></html>")
    temporario = arquivo_html.with_name(arquivo_html.name + ".parcial")
    temporario.write_text("\n".join(p), encoding="utf-8")
    os.replace(temporario, arquivo_html)
    return arquivo_html, arquivo_csv
