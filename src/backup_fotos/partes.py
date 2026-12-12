"""Biblioteca em várias partes, uma por disco (F-05, Etapa 5, `docs/escopo-passos.md`).

A primeira parte é a pasta com o manifesto. Quando o disco enche, a pessoa escolhe outro e nasce a
parte seguinte, com a mesma árvore `AAAA\\MM - mês\\`. Cada parte tem, na sua área escondida
(`.backup-fotos`):

- a **etiqueta** (`parte.json`): a biblioteca, o número da parte e um código só dela. É por ela que
  a parte é reconhecida mesmo se a letra do disco USB mudar;
- o **mapa** (`partes.json`): onde está cada parte (última pasta conhecida, nome do disco).

O manifesto guarda a mesma lista (`meta`, chave `partes`) e, em `biblioteca.parte`, a parte de cada
arquivo. Nada aqui lê foto nem vídeo.
"""

from __future__ import annotations

import json
import os
import shutil
import uuid
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from pathlib import Path

from backup_fotos import manifesto

ETIQUETA = "parte.json"
MAPA = "partes.json"
META_PARTES = "partes"
META_BIBLIOTECA = "biblioteca_id"
PASTA_SUGERIDA = "Fotos organizadas"
MARGEM = 1024**3  # a mesma folga de 1 GiB do passo 1


class ParteInvalida(Exception):
    """A pasta escolhida para uma parte nova não serve (já é de outra biblioteca, por exemplo)."""


@dataclass(frozen=True)
class Disco:
    """Um disco interno ou externo (USB) ligado agora. Disco de rede não entra."""

    raiz: Path  # `E:\\`
    rotulo: str  # nome do volume (pode ser vazio)
    total: int
    livre: int
    tipo: str = "disco"  # disco | removível (USB)

    @property
    def nome(self) -> str:
        letra = str(self.raiz).rstrip("\\/")
        return f"{letra} {self.rotulo}".strip()


@dataclass
class Parte:
    numero: int
    id: str  # código só desta parte (vai na etiqueta)
    raiz: str  # última pasta conhecida
    subpasta: str  # a pasta dentro do disco (`Fotos organizadas`), para achar com outra letra
    rotulo: str = ""  # nome do disco na última vez que foi vista


@dataclass
class Localizacao:
    ligadas: dict[int, Path]  # número da parte -> pasta, das partes encontradas agora
    faltando: list[Parte]  # partes que não estão ligadas (disco desligado ou outra letra)


# ---------- discos ----------


def listar_discos() -> list[Disco]:
    """Discos internos e externos USB prontos agora (sem rede, sem CD)."""
    if os.name != "nt":
        return []
    import ctypes

    kernel = ctypes.windll.kernel32
    anterior = kernel.SetErrorMode(1)  # SEM_FAILCRITICALERRORS: leitor vazio não abre janela
    achados: list[Disco] = []
    try:
        mascara = kernel.GetLogicalDrives()
        for i in range(26):
            if not mascara & (1 << i):
                continue
            letra = f"{chr(65 + i)}:\\"
            tipo = kernel.GetDriveTypeW(letra)
            if tipo not in (2, 3):  # 2 = removível, 3 = fixo; 4 = rede e 5 = CD ficam de fora
                continue
            nome = ctypes.create_unicode_buffer(261)
            if not kernel.GetVolumeInformationW(letra, nome, 261, None, None, None, None, 0):
                continue  # não está pronto
            try:
                uso = shutil.disk_usage(letra)
            except OSError:
                continue
            achados.append(
                Disco(
                    Path(letra),
                    nome.value,
                    uso.total,
                    uso.free,
                    "removível (USB)" if tipo == 2 else "disco",
                )
            )
    finally:
        kernel.SetErrorMode(anterior)
    return achados


def situacao(livre: int, necessario: int) -> str:
    """`tudo` (cabe tudo, com 1 GiB de folga), `parte` (cabe uma parte) ou `nada`."""
    if livre >= necessario + MARGEM:
        return "tudo"
    if livre > MARGEM:
        return "parte"
    return "nada"


def texto_da_situacao(estado: str) -> str:
    return {"tudo": "cabe tudo", "parte": "cabe parte", "nada": "não cabe"}[estado]


def sugerir_pasta(disco: Disco) -> Path:
    return disco.raiz / PASTA_SUGERIDA


def pasta_inicial(disco: Disco, atual: Path | None) -> Path:
    """A pasta que a janela propõe para um disco: a da parte que já está nele, ou a sugerida."""
    if atual is not None and disco_de(atual, [disco]) is not None:
        return Path(atual)
    return sugerir_pasta(disco)


def linhas_dos_discos(discos: list[Disco], necessario: int) -> list[tuple[str, str, str, str]]:
    """(disco, tipo, livre, situação) de cada disco, para a lista da janela "onde salvar"."""
    from backup_fotos import inventario

    return [
        (
            d.nome,
            d.tipo,
            inventario.tamanho_legivel(d.livre),
            texto_da_situacao(situacao(d.livre, necessario)),
        )
        for d in discos
    ]


def disco_de(pasta: Path, discos: Iterable[Disco]) -> Disco | None:
    achado: Disco | None = None
    for disco in discos:
        try:
            Path(pasta).relative_to(disco.raiz)
        except ValueError:
            continue
        if achado is None or len(disco.raiz.parts) > len(achado.raiz.parts):
            achado = disco
    return achado


def _subpasta(pasta: Path, discos: list[Disco]) -> tuple[str, str]:
    """(pasta dentro do disco, nome do disco) de `pasta`."""
    pasta = Path(pasta)
    disco = disco_de(pasta, discos)
    base = disco.raiz if disco is not None else Path(pasta.anchor)
    try:
        sub = pasta.relative_to(base).as_posix()
    except ValueError:
        sub = pasta.name
    return ("" if sub == "." else sub), (disco.rotulo if disco is not None else "")


# ---------- etiqueta, mapa e lista no manifesto ----------


def _gravar_json(caminho: Path, dados: object) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    provisorio = caminho.with_name(caminho.name + ".tmp")
    provisorio.write_text(json.dumps(dados, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(provisorio, caminho)


def ler_etiqueta(raiz: Path) -> dict | None:
    """A etiqueta da parte em `raiz` (None se não há, ou se está ilegível)."""
    try:
        dados = json.loads((Path(raiz) / manifesto.PASTA / ETIQUETA).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return dados if isinstance(dados, dict) else None


def _gravar_etiqueta(raiz: Path, biblioteca: str, parte: Parte) -> None:
    _gravar_json(
        Path(raiz) / manifesto.PASTA / ETIQUETA,
        {"biblioteca": biblioteca, "parte": parte.numero, "id": parte.id},
    )


def biblioteca_id(con) -> str:
    achado = manifesto.ler_meta(con, META_BIBLIOTECA)
    if achado:
        return achado
    novo = uuid.uuid4().hex
    manifesto.gravar_meta(con, META_BIBLIOTECA, novo)
    return novo


def listar(con) -> list[Parte]:
    """As partes registradas no manifesto, na ordem (vazio: biblioteca de uma parte só, antiga)."""
    texto = manifesto.ler_meta(con, META_PARTES)
    if not texto:
        return []
    try:
        return sorted((Parte(**d) for d in json.loads(texto)), key=lambda p: p.numero)
    except (ValueError, TypeError):
        return []


def _salvar(con, partes: list[Parte]) -> None:
    manifesto.gravar_meta(con, META_PARTES, json.dumps([asdict(p) for p in partes]))
    con.commit()


def gravar_mapa(con, ligadas: dict[int, Path]) -> None:
    """Põe o mapa das partes em cada parte ligada (falha de gravação não derruba o passo)."""
    mapa = {"biblioteca": biblioteca_id(con), "partes": [asdict(p) for p in listar(con)]}
    for raiz in ligadas.values():
        try:
            _gravar_json(Path(raiz) / manifesto.PASTA / MAPA, mapa)
        except OSError:
            pass


def garantir_primeira(con, destino: Path, discos: list[Disco] | None = None) -> list[Parte]:
    """Registra a primeira parte (a pasta do manifesto) e atualiza onde ela está hoje."""
    discos = listar_discos() if discos is None else discos
    biblioteca_id(con)
    partes = listar(con)
    sub, rotulo = _subpasta(destino, discos)
    primeira = next((p for p in partes if p.numero == 1), None)
    if primeira is None:
        primeira = Parte(1, uuid.uuid4().hex, str(destino), sub, rotulo)
        partes.insert(0, primeira)
    else:
        primeira.raiz, primeira.subpasta = str(destino), sub
        primeira.rotulo = rotulo or primeira.rotulo
    _salvar(con, partes)
    if (ler_etiqueta(destino) or {}).get("id") != primeira.id:
        _gravar_etiqueta(destino, biblioteca_id(con), primeira)
    return partes


def nova_parte(con, destino: Path, raiz: Path, discos: list[Disco] | None = None) -> Parte:
    """Cria a parte seguinte em `raiz` (outro disco): pasta, etiqueta, lista e mapa."""
    discos = listar_discos() if discos is None else discos
    raiz = Path(raiz)
    outra = ler_etiqueta(raiz)
    if outra is not None and outra.get("biblioteca") != biblioteca_id(con):
        raise ParteInvalida(f"A pasta {raiz} já guarda uma parte de outra biblioteca.")
    partes = garantir_primeira(con, destino, discos)
    for p in partes:
        if outra is not None and p.id == outra.get("id"):
            return p  # já era uma parte desta biblioteca
    if raiz.resolve() == Path(destino).resolve():
        raise ParteInvalida(
            "A parte nova precisa ficar em outra pasta, de preferência outro disco."
        )
    raiz.mkdir(parents=True, exist_ok=True)
    sub, rotulo = _subpasta(raiz, discos)
    parte = Parte(max(p.numero for p in partes) + 1, uuid.uuid4().hex, str(raiz), sub, rotulo)
    partes.append(parte)
    _salvar(con, partes)
    _gravar_etiqueta(raiz, biblioteca_id(con), parte)
    gravar_mapa(con, {p.numero: Path(p.raiz) for p in partes if Path(p.raiz).is_dir()})
    return parte


def localizar(con, destino: Path, discos: list[Disco] | None = None) -> Localizacao:
    """Quais partes estão ligadas agora (achadas pela etiqueta, mesmo com a letra trocada)."""
    destino = Path(destino)
    partes = listar(con)
    ligadas: dict[int, Path] = {1: destino}
    faltando: list[Parte] = []
    mudou = False
    for parte in partes:
        if parte.numero == 1:
            continue
        candidatos = [Path(parte.raiz)]
        if parte.subpasta:
            lista = listar_discos() if discos is None else discos
            candidatos += [d.raiz / parte.subpasta for d in lista]
        achada = next(
            (c for c in candidatos if (ler_etiqueta(c) or {}).get("id") == parte.id), None
        )
        if achada is None:
            faltando.append(parte)
            continue
        ligadas[parte.numero] = achada
        if str(achada) != parte.raiz:
            parte.raiz, mudou = str(achada), True
    if mudou:
        _salvar(con, partes)
    return Localizacao(ligadas, faltando)


def formatar_mapa(con, ligadas: dict[int, Path]) -> list[str]:
    """Onde está cada parte (vazio se a biblioteca tem uma parte só)."""
    partes = listar(con)
    if len(partes) < 2:
        return []
    linhas = [f"A biblioteca está em {len(partes)} partes (uma por disco):"]
    for p in partes:
        onde = ligadas.get(p.numero)
        nome = f" ({p.rotulo})" if p.rotulo else ""
        estado = str(onde) if onde is not None else f"{p.raiz}  [disco não ligado agora]"
        linhas.append(f"  Parte {p.numero}{nome}: {estado}")
    return linhas


def descrever(parte: Parte) -> str:
    nome = f" (disco “{parte.rotulo}”)" if parte.rotulo else ""
    return f"parte {parte.numero}{nome}, que ficava em {parte.raiz}"
