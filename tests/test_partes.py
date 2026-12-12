"""Biblioteca em várias partes, uma por disco (F-05, Etapa 5 do `docs/roteiro-passos.md`).

Os "discos" são pastas de um diretório temporário com espaço livre de mentira: cada disco tem uma
capacidade em bytes e o livre é essa capacidade menos o que está gravado nele (mais a folga de
1 GiB que o programa exige). Fotos sintéticas criadas aqui (nunca fotos reais).
"""

from __future__ import annotations

import hashlib
import shutil
import sqlite3
from pathlib import Path

import pytest
from conftest import criar_zip, jpeg

from backup_fotos import extracao, manifesto, partes
from backup_fotos.controle import Cancelado, Controle

ANO = "Takeout/Google Fotos/Fotos de 2019/"
DATA = "2019:09:22 15:48:49"
FOTO = len(jpeg(1, data=DATA))  # as fotos sintéticas têm (quase) o mesmo tamanho
SUFIXOS_DO_PROGRAMA = {".sqlite", ".json", ".tmp", ".html", ".csv", ".sqlite-journal"}
PASTA = "Fotos organizadas"


class Discos:
    """Discos de mentira: `raiz -> capacidade` (em fotos). O livre cai conforme se grava."""

    def __init__(self, tmp: Path) -> None:
        self.tmp = tmp
        self.capacidade: dict[Path, int] = {}
        self.ligados: list[Path] = []

    def novo(self, nome: str, fotos: int) -> Path:
        raiz = self.tmp / nome
        raiz.mkdir()
        self.capacidade[raiz] = fotos * FOTO + FOTO // 2  # com uma pequena sobra
        self.ligados.append(raiz)
        return raiz

    def mover(self, de: Path, para: Path) -> Path:
        """O disco USB voltou com outra "letra": a mesma pasta, em outro lugar."""
        shutil.move(str(de), str(para))
        self.capacidade[para] = self.capacidade.pop(de)
        self.ligados[self.ligados.index(de)] = para
        return para

    def desligar(self, raiz: Path) -> None:
        self.ligados.remove(raiz)

    def usado(self, raiz: Path) -> int:
        return sum(
            p.stat().st_size
            for p in raiz.rglob("*")
            if p.is_file() and p.suffix not in SUFIXOS_DO_PROGRAMA
        )

    def disco_de(self, caminho: Path) -> Path | None:
        for raiz in self.capacidade:
            try:
                Path(caminho).resolve().relative_to(raiz.resolve())
            except ValueError:
                continue
            return raiz
        return None

    def livre(self, caminho) -> int:
        raiz = self.disco_de(caminho)
        if raiz is None:
            return 10 * 1024**4
        return extracao.MARGEM_ESPACO + max(0, self.capacidade[raiz] - self.usado(raiz))

    def listar(self) -> list[partes.Disco]:
        return [partes.Disco(r, r.name, self.capacidade[r], self.livre(r)) for r in self.ligados]


@pytest.fixture
def discos(tmp_path, monkeypatch) -> Discos:
    d = Discos(tmp_path)
    monkeypatch.setattr(extracao, "livre", d.livre)
    monkeypatch.setattr(partes, "listar_discos", d.listar)
    return d


def _fotos(inicio: int, quantas: int) -> dict[str, bytes]:
    return {f"{ANO}IMG_{n:03d}.jpg": jpeg(n, data=DATA) for n in range(inicio, inicio + quantas)}


def _sha(dados: bytes) -> str:
    return hashlib.sha256(dados).hexdigest()


def _na_biblioteca(raiz: Path) -> dict[str, bytes]:
    """Os arquivos já nas pastas de ano e mês de uma parte, pelo SHA-256."""
    return {
        _sha(p.read_bytes()): p.read_bytes()
        for p in raiz.rglob("*")
        if p.is_file() and manifesto.PASTA not in p.relative_to(raiz).parts
    }


def _na_area(raiz: Path) -> list[Path]:
    area = raiz / manifesto.PASTA / extracao.AREA
    return [p for p in area.rglob("*") if p.is_file()] if area.is_dir() else []


def _linhas(destino: Path, sql: str, *args) -> list[tuple]:
    con = sqlite3.connect(manifesto.caminho(destino))
    try:
        return con.execute(sql, args).fetchall()
    finally:
        con.close()


def _parte_de_cada(destino: Path) -> dict[str, int]:
    return dict(_linhas(destino, "SELECT sha256, parte FROM biblioteca"))


def _escolhas(*raizes: Path | None):
    """`escolher_parte` que responde com as pastas dadas, em ordem, e guarda cada aviso."""
    fila = list(raizes)
    avisos: list[extracao.Falta] = []

    def escolher(falta):
        avisos.append(falta)
        return fila.pop(0)

    escolher.avisos = avisos
    return escolher


@pytest.fixture
def pasta_zips(tmp_path) -> Path:
    zips = tmp_path / "zips"
    zips.mkdir()
    return zips


# ---------- continuar em outro disco ----------


def test_disco_enche_e_a_biblioteca_continua_em_outro_disco(pasta_zips, discos):
    d1, d2 = discos.novo("disco1", 2), discos.novo("disco2", 50)
    destino, segunda = d1 / PASTA, d2 / PASTA
    fotos = _fotos(0, 5)
    criar_zip(pasta_zips / "takeout-001.zip", fotos)
    escolher = _escolhas(segunda)

    resultado = extracao.extrair(pasta_zips, destino, cancelar=Controle(), escolher_parte=escolher)

    assert len(escolher.avisos) == 1 and escolher.avisos[0].parte == 1
    assert escolher.avisos[0].raiz == destino
    assert resultado.partes_novas == 1 and resultado.ativa == 2
    na1, na2 = _na_biblioteca(destino), _na_biblioteca(segunda)
    assert len(na1) == 2 and len(na2) == 3  # enchidas na ordem da extração
    assert set(na1) | set(na2) == {_sha(f) for f in fotos.values()}  # cada foto, uma vez só
    assert not (set(na1) & set(na2))
    for raiz in (destino, segunda):
        assert not _na_area(raiz) and not list(raiz.rglob("*.parcial"))
        # a mesma árvore Ano/Mês em cada parte
        assert {p.relative_to(raiz).parts[:2] for p in raiz.rglob("*.jpg")} == {
            ("2019", "09 - setembro")
        }
    por_parte = _parte_de_cada(destino)
    assert {sha: por_parte[sha] for sha in na1} == {sha: 1 for sha in na1}
    assert {sha: por_parte[sha] for sha in na2} == {sha: 2 for sha in na2}
    assert resultado.conferencia.conta_fecha
    assert not resultado.falhas and not resultado.sem_lugar


def test_etiqueta_e_mapa_ficam_em_cada_parte(pasta_zips, discos):
    d1, d2 = discos.novo("disco1", 2), discos.novo("disco2", 50)
    destino, segunda = d1 / PASTA, d2 / PASTA
    criar_zip(pasta_zips / "takeout-001.zip", _fotos(0, 5))

    resultado = extracao.extrair(
        pasta_zips, destino, cancelar=Controle(), escolher_parte=_escolhas(segunda)
    )

    etiqueta1, etiqueta2 = partes.ler_etiqueta(destino), partes.ler_etiqueta(segunda)
    assert (etiqueta1["parte"], etiqueta2["parte"]) == (1, 2)
    assert etiqueta1["biblioteca"] == etiqueta2["biblioteca"]
    assert etiqueta1["id"] != etiqueta2["id"]
    mapa = [
        (destino / manifesto.PASTA / partes.MAPA).read_text(encoding="utf-8"),
        (segunda / manifesto.PASTA / partes.MAPA).read_text(encoding="utf-8"),
    ]
    assert mapa[0] == mapa[1]  # as duas dizem onde estão as duas
    assert str(segunda).replace("\\", "\\\\") in mapa[0]
    assert any("Parte 2" in linha and str(segunda) in linha for linha in resultado.mapa_das_partes)
    assert any("A biblioteca está em 2 partes" in linha for linha in resultado.mapa_das_partes)
    html = resultado.relatorio.read_text(encoding="utf-8")  # o relatório diz onde estão as partes
    assert "Onde estão as partes da biblioteca" in html and str(segunda) in html


def test_tres_discos(pasta_zips, discos):
    d1, d2, d3 = discos.novo("disco1", 2), discos.novo("disco2", 2), discos.novo("disco3", 50)
    destino, segunda, terceira = d1 / PASTA, d2 / PASTA, d3 / PASTA
    fotos = _fotos(0, 6)
    criar_zip(pasta_zips / "takeout-001.zip", fotos)
    escolher = _escolhas(segunda, terceira)

    resultado = extracao.extrair(pasta_zips, destino, cancelar=Controle(), escolher_parte=escolher)

    assert [a.parte for a in escolher.avisos] == [1, 2]
    assert resultado.partes_novas == 2 and resultado.ativa == 3
    guardados = [_na_biblioteca(r) for r in (destino, segunda, terceira)]
    assert [len(g) for g in guardados] == [2, 2, 2]
    assert set().union(*guardados) == {_sha(f) for f in fotos.values()}
    assert [p.numero for p in partes.listar(sqlite3_con(destino))] == [1, 2, 3]
    for raiz in (destino, segunda, terceira):  # o mapa de cada uma lista as três
        assert (raiz / manifesto.PASTA / partes.MAPA).read_text(encoding="utf-8").count(
            '"numero"'
        ) == 3
    assert resultado.conferencia.conta_fecha


def sqlite3_con(destino: Path):
    return sqlite3.connect(manifesto.caminho(destino))


def test_nada_se_grava_de_novo_em_outra_parte(pasta_zips, discos):
    """Acrescentar: o que está em qualquer parte não é gravado de novo; o novo vai para a última."""
    d1, d2 = discos.novo("disco1", 2), discos.novo("disco2", 50)
    destino, segunda = d1 / PASTA, d2 / PASTA
    criar_zip(pasta_zips / "takeout-001.zip", _fotos(0, 5))
    extracao.extrair(pasta_zips, destino, cancelar=Controle(), escolher_parte=_escolhas(segunda))
    antes = _na_biblioteca(destino), _na_biblioteca(segunda)

    de_novo = extracao.extrair(pasta_zips, destino)

    assert (de_novo.gravados, de_novo.colocados, de_novo.refeitos) == (0, 0, 0)
    assert (_na_biblioteca(destino), _na_biblioteca(segunda)) == antes

    criar_zip(pasta_zips / "takeout-002.zip", _fotos(100, 2))
    mais = extracao.extrair(pasta_zips, destino)

    assert (mais.gravados, mais.colocados) == (2, 2)
    assert (
        len(_na_biblioteca(segunda)) == 5 and len(_na_biblioteca(destino)) == 2
    )  # foi para a última
    assert mais.conferencia.conta_fecha


def test_parar_aqui_guarda_o_que_terminou_e_depois_continua(pasta_zips, discos):
    d1, d2 = discos.novo("disco1", 2), discos.novo("disco2", 50)
    destino, segunda = d1 / PASTA, d2 / PASTA
    fotos = _fotos(0, 5)
    criar_zip(pasta_zips / "takeout-001.zip", fotos)

    with pytest.raises(Cancelado):
        extracao.extrair(pasta_zips, destino, cancelar=Controle(), escolher_parte=_escolhas(None))

    assert len(_na_area(destino)) == 2 and not list(destino.rglob("*.parcial"))
    assert not segunda.exists()  # ninguém criou parte nova

    resultado = extracao.extrair(
        pasta_zips, destino, cancelar=Controle(), escolher_parte=_escolhas(segunda)
    )

    guardados = _na_biblioteca(destino) | _na_biblioteca(segunda)
    assert set(guardados) == {_sha(f) for f in fotos.values()}
    assert resultado.conferencia.conta_fecha


def test_liberar_espaco_e_continuar_no_mesmo_disco(pasta_zips, discos):
    d1 = discos.novo("disco1", 2)
    destino = d1 / PASTA
    fotos = _fotos(0, 4)
    criar_zip(pasta_zips / "takeout-001.zip", fotos)

    def liberei(falta):
        discos.capacidade[d1] = 50 * FOTO  # a pessoa apagou coisas do disco
        return falta.raiz  # "continuar aqui"

    resultado = extracao.extrair(pasta_zips, destino, cancelar=Controle(), escolher_parte=liberei)

    assert resultado.partes_novas == 0 and resultado.ativa == 1
    assert len(_na_biblioteca(destino)) == 4
    assert len(partes.listar(sqlite3_con(destino))) == 1


def test_pasta_de_outra_biblioteca_nao_serve_para_parte_nova(pasta_zips, discos, tmp_path):
    d1, d2 = discos.novo("disco1", 2), discos.novo("disco2", 50)
    destino, segunda = d1 / PASTA, d2 / PASTA
    outra = tmp_path / "outra"
    con = manifesto.abrir(outra)
    partes.garantir_primeira(con, outra, [])  # a pasta já é a parte 1 de uma biblioteca alheia
    con.close()
    criar_zip(pasta_zips / "takeout-001.zip", _fotos(0, 4))
    escolher = _escolhas(outra, segunda)  # primeiro uma pasta que não serve; depois, uma boa

    resultado = extracao.extrair(pasta_zips, destino, cancelar=Controle(), escolher_parte=escolher)

    assert "outra biblioteca" in escolher.avisos[1].aviso
    assert resultado.partes_novas == 1 and len(_na_biblioteca(segunda)) == 2


def test_onde_escolhido_antes_de_comecar_vira_a_parte_nova(pasta_zips, discos):
    d1, d2 = discos.novo("disco1", 50), discos.novo("disco2", 50)
    destino, segunda = d1 / PASTA, d2 / PASTA
    criar_zip(pasta_zips / "takeout-001.zip", _fotos(0, 3))
    extracao.extrair(pasta_zips, destino)
    criar_zip(pasta_zips / "takeout-002.zip", _fotos(100, 3))

    resultado = extracao.extrair(pasta_zips, destino, onde=segunda)

    assert resultado.partes_novas == 1 and resultado.ativa == 2
    assert len(_na_biblioteca(destino)) == 3 and len(_na_biblioteca(segunda)) == 3
    assert partes.ler_etiqueta(segunda)["parte"] == 2


# ---------- letra trocada e parte desconectada ----------


def _duas_partes(pasta_zips, discos) -> tuple[Path, Path, Path, Path]:
    d1, d2 = discos.novo("disco1", 2), discos.novo("disco2", 50)
    destino, segunda = d1 / PASTA, d2 / PASTA
    criar_zip(pasta_zips / "takeout-001.zip", _fotos(0, 5))
    extracao.extrair(pasta_zips, destino, cancelar=Controle(), escolher_parte=_escolhas(segunda))
    return d1, d2, destino, segunda


def test_parte_com_a_letra_trocada_e_achada_pela_etiqueta(pasta_zips, discos, tmp_path):
    d1, d2, destino, segunda = _duas_partes(pasta_zips, discos)
    id_da_parte = partes.ler_etiqueta(segunda)["id"]
    novo_disco = discos.mover(d2, tmp_path / "disco_outra_letra")  # o USB voltou como outra letra
    nova_pasta = novo_disco / PASTA

    resultado = extracao.extrair(pasta_zips, destino)

    assert resultado.refeitos == 0 and (resultado.gravados, resultado.colocados) == (0, 0)
    assert len(_na_biblioteca(nova_pasta)) == 3  # nada se perdeu nem foi gravado de novo
    listadas = partes.listar(sqlite3_con(destino))
    assert [p.id for p in listadas][1] == id_da_parte
    assert listadas[1].raiz == str(nova_pasta)  # o manifesto já sabe a letra nova
    assert any(str(nova_pasta) in linha for linha in resultado.mapa_das_partes)
    assert not (tmp_path / "disco2").exists()


def test_parte_desconectada_para_sem_mexer_em_nada(pasta_zips, discos, tmp_path):
    d1, d2, destino, segunda = _duas_partes(pasta_zips, discos)
    discos.desligar(d2)
    guardado = d2.rename(tmp_path / "gaveta")  # o disco foi desligado
    antes = _linhas(destino, "SELECT sha256, caminho, parte, copiado_em FROM biblioteca")

    with pytest.raises(extracao.ParteDesconectada) as erro:
        extracao.extrair(pasta_zips, destino)

    assert "parte 2" in str(erro.value) and str(segunda) in str(erro.value)
    assert _linhas(destino, "SELECT sha256, caminho, parte, copiado_em FROM biblioteca") == antes
    assert (guardado / PASTA).is_dir()


def test_parte_desconectada_pausa_pede_e_segue_quando_o_disco_volta(pasta_zips, discos, tmp_path):
    d1, d2, destino, segunda = _duas_partes(pasta_zips, discos)
    discos.desligar(d2)
    gaveta = d2.rename(tmp_path / "gaveta")
    controle = Controle()
    pedidos: list[list[partes.Parte]] = []

    def ao_faltar(faltando):
        assert controle.pausado
        pedidos.append(faltando)
        gaveta.rename(d2)  # a pessoa ligou o disco de novo
        discos.ligados.append(d2)
        controle.retomar()

    resultado = extracao.extrair(pasta_zips, destino, cancelar=controle, ao_faltar_parte=ao_faltar)

    assert [p.numero for p in pedidos[0]] == [2]
    assert resultado.refeitos == 0 and (resultado.gravados, resultado.colocados) == (0, 0)
    assert len(_na_biblioteca(segunda)) == 3


def test_foto_que_sumiu_so_volta_se_a_pessoa_aceitar(pasta_zips, discos):
    d1, d2, destino, segunda = _duas_partes(pasta_zips, discos)
    sumida = next(segunda.rglob("*.jpg"))
    dados = sumida.read_bytes()
    sumida.unlink()
    perguntas: list[int] = []

    def recusa(quantas):
        perguntas.append(quantas)
        return False

    nao = extracao.extrair(pasta_zips, destino, repor_sumidas=recusa)

    assert perguntas == [1] and (nao.sumidas, nao.refeitos, nao.gravados) == (1, 0, 0)
    assert _sha(dados) not in _na_biblioteca(segunda)
    assert "NÃO foram extraídos de novo" in "\n".join(extracao.formatar_resumo(nao))

    sim = extracao.extrair(pasta_zips, destino, repor_sumidas=lambda quantas: True)

    assert (sim.refeitos, sim.gravados) == (1, 1)
    assert _sha(dados) in _na_biblioteca(destino) | _na_biblioteca(segunda)  # voltou, uma vez só


def test_arquivo_de_parte_desligada_nao_conta_como_sumido(pasta_zips, discos, tmp_path):
    d1, d2, destino, segunda = _duas_partes(pasta_zips, discos)
    con = sqlite3_con(destino)
    localizacao = partes.localizar(con, destino, discos.listar())
    assert localizacao.ligadas[2] == segunda and not localizacao.faltando
    discos.desligar(d2)
    d2.rename(tmp_path / "gaveta")
    desligada = partes.localizar(con, destino, discos.listar())
    con.close()

    assert list(desligada.ligadas) == [1]
    assert [p.numero for p in desligada.faltando] == [2]


# ---------- discos e situação ----------


def test_situacao_do_disco_para_o_espaco_necessario():
    gib = 1024**3
    assert partes.situacao(10 * gib, 5 * gib) == "tudo"
    assert partes.situacao(5 * gib + gib, 5 * gib) == "tudo"  # cabe com a folga de 1 GiB
    assert partes.situacao(5 * gib, 5 * gib) == "parte"
    assert partes.situacao(gib, 5 * gib) == "nada"  # só a folga: não cabe nada
    assert [partes.texto_da_situacao(e) for e in ("tudo", "parte", "nada")] == [
        "cabe tudo",
        "cabe parte",
        "não cabe",
    ]


def test_sugestao_de_pasta_no_disco(tmp_path):
    disco = partes.Disco(tmp_path / "E", "Seagate", 10, 5)
    assert partes.sugerir_pasta(disco) == tmp_path / "E" / PASTA
    assert disco.nome.endswith("Seagate")


def test_listar_discos_nao_traz_rede_nem_quebra():
    for disco in partes.listar_discos():  # no Windows de verdade: só disco interno e USB
        assert disco.livre <= disco.total and str(disco.raiz)
