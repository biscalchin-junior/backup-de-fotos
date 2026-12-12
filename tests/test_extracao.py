"""Passo 1 novo, "Conferir e extrair" (F-05): Etapa 3 do `docs/roteiro-passos.md`.

Leitura única, idênticas gravadas uma vez, espaço antes e pausa por espaço durante. Takeouts
sintéticos criados aqui (nunca fotos reais).
"""

from __future__ import annotations

import errno
import hashlib
import sqlite3
import threading
import time
import zipfile
from collections import Counter
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest
from conftest import criar_zip, jpeg, mp4, png

from backup_fotos import (
    conferencia,
    datas,
    extracao,
    inventario,
    manifesto,
    mover,
    organizacao,
)
from backup_fotos.controle import Cancelado, Controle

RAIZ = "Takeout/Google Fotos/"
ANO = RAIZ + "Fotos de 2019/"
ALBUM = RAIZ + "Viagem/"
INSTANTE = 1569160129  # 2019-09-22 13:48:49 UTC
DE_1970_A_1904 = 2_082_844_800
VIDEO_UTC = datetime(2021, 3, 4, 12, 0, 0, tzinfo=UTC)
GRANDE = 10 * 1024**4  # "disco" de 10 TiB livres
POUCO = 100 * 1024**2  # 100 MiB livres: abaixo da folga de 1 GiB


def _json(segundos: int) -> bytes:
    return f'{{"photoTakenTime": {{"timestamp": "{segundos}"}}}}'.encode()


def _conteudos() -> dict[str, bytes]:
    cortada = jpeg(9, (320, 240))
    return {
        ANO + "IMG_A.jpg": jpeg(1, data="2019:09:22 15:48:49"),
        ANO + "IMG_A.jpg.supplemental-metadata.json": _json(INSTANTE),
        ANO + "IMG_B.png": png(2),
        ANO + "VID_X.mp4": mp4(4, criado=int(VIDEO_UTC.timestamp()) + DE_1970_A_1904),
        ANO + "IMG_SEM_EXTENSAO": jpeg(6, data="2020:02:02 20:20:20"),
        ANO + "IMG_CORTADA.jpg": cortada[: len(cortada) // 2],
        ANO + "leia-me.txt": b"texto qualquer",
        ALBUM + "IMG_A.jpg": jpeg(1, data="2019:09:22 15:48:49"),  # a mesma foto, no álbum
        ALBUM + "metadados.json": b"{}",
    }


# fotos e vídeos sem defeito e sem repetir: o que deve ficar na área escondida
BONS = (ANO + "IMG_A.jpg", ANO + "IMG_B.png", ANO + "VID_X.mp4", ANO + "IMG_SEM_EXTENSAO")


def _sha(dados: bytes) -> str:
    return hashlib.sha256(dados).hexdigest()


def _so_area(destino: Path) -> dict[str, bytes]:
    """O que está na área escondida (extraído e ainda sem pasta)."""
    area = destino / manifesto.PASTA / extracao.AREA
    return {p.name: p.read_bytes() for p in area.rglob("*") if p.is_file()} if area.is_dir() else {}


def _biblioteca(destino: Path) -> dict[str, bytes]:
    """Os arquivos da biblioteca (fora a pasta escondida), pelo caminho relativo."""
    if not destino.is_dir():
        return {}
    return {
        p.relative_to(destino).as_posix(): p.read_bytes()
        for p in destino.rglob("*")
        if p.is_file() and manifesto.PASTA not in p.relative_to(destino).parts
    }


def _area(destino: Path) -> dict[str, bytes]:
    """Tudo o que já foi guardado, pelo SHA-256: na área escondida ou já na pasta do mês."""
    guardado = {_sha(dados): dados for dados in _biblioteca(destino).values()}
    return guardado | _so_area(destino)


def _consulta(destino: Path, sql: str, *args) -> list[tuple]:
    con = sqlite3.connect(manifesto.caminho(destino))
    try:
        return con.execute(sql, args).fetchall()
    finally:
        con.close()


@pytest.fixture
def aberturas(monkeypatch) -> Counter:
    """Conta quantas vezes cada arquivo de dentro de um zip é aberto para leitura."""
    contagem: Counter = Counter()
    original = zipfile.ZipFile.open

    def abrir(self, nome, mode="r", *args, **kwargs):
        if mode == "r":
            contagem[nome.filename if isinstance(nome, zipfile.ZipInfo) else nome] += 1
        return original(self, nome, mode, *args, **kwargs)

    monkeypatch.setattr(zipfile.ZipFile, "open", abrir)
    return contagem


@pytest.fixture
def disco(monkeypatch) -> dict:
    """Espaço livre de mentira no disco da biblioteca (`disco["livre"]`, em bytes)."""
    estado = {"livre": GRANDE, "medicoes": 0}

    def livre(caminho):
        estado["medicoes"] += 1
        valor = estado["livre"]
        return valor(caminho) if callable(valor) else valor

    monkeypatch.setattr(extracao, "livre", livre)
    return estado


def test_leitura_unica_le_cada_arquivo_uma_vez(pastas, aberturas, disco):
    zips, destino = pastas
    originais = _conteudos()
    criar_zip(zips / "takeout-001.zip", originais)

    resultado = extracao.extrair(zips, destino)

    # cada arquivo de dentro do zip foi aberto uma vez só, e nada mais foi lido
    assert aberturas == Counter({nome: 1 for nome in originais})
    # na área escondida: uma cópia de cada foto e vídeo bom, com o conteúdo original
    assert _area(destino) == {_sha(originais[n]): originais[n] for n in BONS}
    assert not list(destino.rglob("*.parcial"))
    assert resultado.gravados == 4
    assert resultado.identicos == 1  # a cópia do álbum
    assert resultado.corrompidos == 1  # a foto cortada
    assert resultado.lidos == len(originais)
    assert [(f.situacao, f.corrompidos) for f in resultado.fontes] == [("integro", [])]

    # na mesma leitura: CRC, SHA-256, tipo, conteúdo conferido e datas
    linhas = {
        caminho: resto
        for caminho, *resto in _consulta(
            destino,
            "SELECT caminho, integridade, sha256, tipo, formato, data_json, crc FROM arquivos",
        )
    }
    assert all(integridade == "ok" for integridade, *_ in linhas.values())
    for nome, conteudo in originais.items():
        assert linhas[nome][1] == _sha(conteudo)
    assert linhas[ANO + "IMG_SEM_EXTENSAO"][2:4] == ["foto", "jpeg"]
    assert linhas[ANO + "VID_X.mp4"][2] == "video"
    assert linhas[ANO + "leia-me.txt"][2] == "outro"
    assert linhas[ANO + "IMG_A.jpg.supplemental-metadata.json"][4] == datas.para_texto(
        datetime.fromtimestamp(INSTANTE, UTC)
    )
    assert linhas[ALBUM + "metadados.json"][2] == "json_album"
    conteudos = {
        sha: resto
        for sha, *resto in _consulta(
            destino, "SELECT sha256, validacao, data_conteudo, origem_conteudo FROM conteudos"
        )
    }
    assert conteudos[_sha(originais[ANO + "IMG_A.jpg"])] == ["ok", "2019-09-22T15:48:49", "exif"]
    assert conteudos[_sha(originais[ANO + "VID_X.mp4"])] == [
        "ok",
        datas.para_texto(VIDEO_UTC),
        "video",
    ]
    assert conteudos[_sha(originais[ANO + "IMG_B.png"])] == ["ok", None, None]
    assert conteudos[_sha(originais[ANO + "IMG_CORTADA.jpg"])][0] == "corrompido"

    # rodar de novo só lê a foto com defeito: o verificador pode ter melhorado (F-07)
    aberturas.clear()
    de_novo = extracao.extrair(zips, destino)
    assert aberturas == Counter({ANO + "IMG_CORTADA.jpg": 1})
    assert (de_novo.lidos, de_novo.gravados, de_novo.corrompidos) == (1, 0, 1)

    # um zip sem nada com defeito, rodado de novo, não é lido
    criar_zip(zips / "takeout-001.zip", {ANO + "IMG_A.jpg": originais[ANO + "IMG_A.jpg"]})
    extracao.extrair(zips, destino)
    aberturas.clear()
    assert extracao.extrair(zips, destino).fontes[0].reaproveitado
    assert not aberturas


def test_mesma_data_que_o_fluxo_antigo(pastas, disco):
    """A data lida na leitura única é a mesma que o passo 3 de hoje lê depois."""
    zips, destino = pastas
    criar_zip(zips / "takeout-001.zip", _conteudos())
    novo = destino / "novo"
    antigo = destino / "antigo"
    extracao.extrair(zips, novo)
    inventario.verificar(zips, antigo)
    conferencia.conferir(antigo)
    organizacao.organizar(antigo, simular=True)
    sql = "SELECT sha256, validacao, data_conteudo, origem_conteudo FROM conteudos ORDER BY 1"
    assert _consulta(novo, sql) == _consulta(antigo, sql)


def test_identicas_sao_gravadas_uma_vez_e_o_conhecido_nao_e_conferido_de_novo(
    pastas, aberturas, disco, monkeypatch
):
    zips, destino = pastas
    foto = jpeg(1, data="2019:09:22 15:48:49")
    outra = jpeg(2)
    criar_zip(zips / "takeout-001.zip", {ANO + "IMG_A.jpg": foto, ALBUM + "IMG_A.jpg": foto})
    criar_zip(zips / "album-viagem.zip", {"Viagem/IMG_A(1).jpg": foto})

    primeira = extracao.extrair(zips, destino)

    assert _area(destino) == {_sha(foto): foto}
    assert (primeira.gravados, primeira.identicos) == (1, 2)

    # Takeout novo: a foto que já está guardada é lida (CRC e SHA-256), mas não é gravada nem
    # conferida de novo; só a nova entra
    conferidas = []
    validar = extracao.validacao.validar_foto
    monkeypatch.setattr(
        extracao.validacao,
        "validar_foto",
        lambda dados, formato=None: conferidas.append(_sha(dados)) or validar(dados, formato),
    )
    criar_zip(zips / "takeout-002.zip", {ANO + "IMG_A.jpg": foto, ANO + "IMG_C.jpg": outra})
    aberturas.clear()

    segunda = extracao.extrair(zips, destino)

    assert aberturas == Counter({ANO + "IMG_A.jpg": 1, ANO + "IMG_C.jpg": 1})
    assert conferidas == [_sha(outra)]
    assert _area(destino) == {_sha(foto): foto, _sha(outra): outra}
    assert (segunda.gravados, segunda.identicos) == (1, 1)


def test_crc_errado_nao_entra_na_area(pastas, disco):
    zips, destino = pastas
    boa, ruim = jpeg(1), jpeg(2, (200, 150))
    caminho = criar_zip(
        zips / "t.zip", {ANO + "boa.jpg": boa, ANO + "ruim.jpg": ruim}, metodo=zipfile.ZIP_STORED
    )
    dados = caminho.read_bytes()
    meio = dados.index(ruim) + len(ruim) // 2
    caminho.write_bytes(dados[:meio] + bytes([dados[meio] ^ 0xFF]) + dados[meio + 1 :])

    resultado = extracao.extrair(zips, destino)

    assert _area(destino) == {_sha(boa): boa}
    assert not list(destino.rglob("*.parcial"))
    fonte = resultado.fontes[0]
    assert fonte.situacao == "com_erros"
    assert fonte.corrompidos == [(ANO + "ruim.jpg", "CRC errado (conteúdo danificado)")]
    assert resultado.corrompidos == 1


def test_zip_repetido_e_ilegivel(pastas, aberturas, disco):
    zips, destino = pastas
    original = criar_zip(zips / "takeout (1).zip", {ANO + "IMG_A.jpg": jpeg(1)})
    (zips / "takeout (2).zip").write_bytes(original.read_bytes())
    (zips / "takeout (3).zip").write_bytes(original.read_bytes()[:50])

    resultado = extracao.extrair(zips, destino)

    assert [f.situacao for f in resultado.fontes] == ["integro", "repetido", "ilegivel"]
    assert aberturas == Counter({ANO + "IMG_A.jpg": 1})


def test_pasta_solta_lida_uma_vez_e_de_novo_so_o_que_mudou(pastas, tmp_path, disco):
    zips, destino = pastas
    solta = tmp_path / "Celular"
    solta.mkdir()
    a, b, c = jpeg(1), jpeg(2), jpeg(3)
    (solta / "a.jpg").write_bytes(a)
    (solta / "b.jpg").write_bytes(b)
    (solta / "nota.txt").write_bytes(b"oi")

    primeira = extracao.extrair(zips, destino, [solta])

    assert _area(destino) == {_sha(a): a, _sha(b): b}
    assert (primeira.lidos, primeira.gravados) == (3, 2)
    assert primeira.fontes[0].situacao == "listada"

    (solta / "b.jpg").write_bytes(c)  # mudou
    segunda = extracao.extrair(zips, destino, [solta])

    assert (segunda.lidos, segunda.gravados) == (1, 1)
    assert _sha(c) in _area(destino)
    assert (solta / "a.jpg").read_bytes() == a  # a origem não é alterada


def test_parar_no_meio_continua_sem_ler_de_novo_o_que_terminou(pastas, aberturas, disco):
    zips, destino = pastas
    fotos = {f"{ANO}IMG_{n}.jpg": jpeg(n) for n in range(6)}
    criar_zip(zips / "takeout-001.zip", fotos)
    parar = threading.Event()

    def livre(caminho):  # medido na estimativa e antes de gravar cada foto: na 4ª foto, para
        medidas.append(1)
        if len(medidas) == 5:
            parar.set()
        return GRANDE

    medidas: list[int] = []
    disco["livre"] = livre

    with pytest.raises(Cancelado):
        extracao.extrair(zips, destino, cancelar=parar)

    assert not list(destino.rglob("*.parcial"))
    terminadas = {n for n in fotos if _sha(fotos[n]) in _area(destino)}
    assert len(terminadas) == 3
    aberturas.clear()

    resultado = extracao.extrair(zips, destino)

    assert set(aberturas) == set(fotos) - terminadas  # só o que não tinha terminado é lido
    assert _area(destino) == {_sha(f): f for f in fotos.values()}
    assert resultado.fontes[0].situacao == "integro"


# ---------- espaço ----------


def test_estimar_mede_pelo_indice_so_o_que_e_novo(pastas, aberturas, disco):
    zips, destino = pastas
    originais = _conteudos()
    criar_zip(zips / "takeout-001.zip", originais)
    criar_zip(zips / "takeout-001 (copia).zip", originais)  # baixado duas vezes

    antes = extracao.estimar(zips, destino)

    assert not aberturas  # só o índice dos zips
    midias = [ANO + n for n in ("IMG_A.jpg", "IMG_B.png", "VID_X.mp4", "IMG_SEM_EXTENSAO")]
    midias.append(ANO + "IMG_CORTADA.jpg")
    midias.append(ANO + "leia-me.txt")  # pelo nome não dá para saber: conta
    assert antes.arquivos == 6  # a cópia do álbum e o zip repetido contam uma vez
    assert antes.bytes == sum(len(originais[n]) for n in midias)
    assert antes.livre == GRANDE and antes.cabe

    extracao.extrair(zips, destino)
    depois = extracao.estimar(zips, destino)
    assert (depois.arquivos, depois.bytes) == (0, 0)  # o que já foi lido não vai ser gravado


def test_sem_espaco_antes_recusa_sem_ler_nada(pastas, aberturas, disco):
    zips, destino = pastas
    criar_zip(zips / "takeout-001.zip", _conteudos())
    disco["livre"] = POUCO

    with pytest.raises(organizacao.SemEspaco, match="Nada foi extraído"):
        extracao.extrair(zips, destino)

    assert not aberturas
    assert not manifesto.caminho(destino).exists()


def _enche_depois_de(destino: Path, gravados: int, liberado: dict):
    """O disco fica sem folga quando a área tem `gravados` arquivos (até alguém liberar)."""
    return lambda caminho: (
        POUCO if len(_area(destino)) >= gravados and not liberado["sim"] else GRANDE
    )


def test_disco_enche_no_meio_pausa_avisa_e_continua(pastas, aberturas, disco):
    zips, destino = pastas
    fotos = {f"{ANO}IMG_{n}.jpg": jpeg(n) for n in range(4)}
    criar_zip(zips / "takeout-001.zip", fotos)
    liberado = {"sim": False}
    disco["livre"] = _enche_depois_de(destino, 2, liberado)
    controle = Controle()
    avisos: list[extracao.Falta] = []

    def ao_encher(falta):
        assert controle.pausado
        avisos.append(falta)
        liberado["sim"] = True  # a pessoa liberou espaço (ou, na Etapa 5, escolheu outro disco)
        threading.Timer(0.3, controle.retomar).start()

    inicio = time.monotonic()
    resultado = extracao.extrair(zips, destino, cancelar=controle, ao_encher=ao_encher)

    assert time.monotonic() - inicio >= 0.3  # esperou de verdade na pausa
    assert len(avisos) == 1
    assert avisos[0].livre == POUCO
    assert avisos[0].disco == destino.anchor
    assert avisos[0].faltam > 0
    assert resultado.pausas_por_espaco == 1
    assert _area(destino) == {_sha(f): f for f in fotos.values()}
    assert aberturas == Counter({n: 1 for n in fotos})  # a pausa não fez ler nada de novo


def test_disco_cheio_sem_quem_responda_para_e_depois_continua(pastas, aberturas, disco):
    zips, destino = pastas
    fotos = {f"{ANO}IMG_{n}.jpg": jpeg(n) for n in range(4)}
    criar_zip(zips / "takeout-001.zip", fotos)
    liberado = {"sim": False}
    disco["livre"] = _enche_depois_de(destino, 2, liberado)

    with pytest.raises(extracao.DiscoCheio, match="libere espaço e rode de novo"):
        extracao.extrair(zips, destino)

    assert len(_area(destino)) == 2
    lidas = [n for n in fotos if _sha(fotos[n]) in _area(destino)]
    aberturas.clear()
    liberado["sim"] = True

    extracao.extrair(zips, destino)

    assert _area(destino) == {_sha(f): f for f in fotos.values()}
    assert set(aberturas).isdisjoint(lidas)  # o que já estava gravado não é lido de novo


def test_disco_recusa_a_gravacao_no_meio_do_arquivo(pastas, aberturas, disco, monkeypatch):
    """O Windows diz "disco cheio" no meio da cópia: apaga a cópia pela metade, pausa e repete."""
    zips, destino = pastas
    fotos = {f"{ANO}IMG_{n}.jpg": jpeg(n) for n in range(3)}
    criar_zip(zips / "takeout-001.zip", fotos)
    recusas = []

    class Recusa:
        def __init__(self, caminho, modo):
            self.arquivo = open(caminho, modo)

        def write(self, bloco):
            if not recusas:
                recusas.append(1)
                raise OSError(errno.ENOSPC, "não há espaço suficiente no disco")
            return self.arquivo.write(bloco)

        def close(self):
            self.arquivo.close()

    monkeypatch.setattr(extracao, "open", Recusa, raising=False)
    controle = Controle()
    avisos = []

    def ao_encher(falta):
        avisos.append(falta)
        controle.retomar()

    resultado = extracao.extrair(zips, destino, cancelar=controle, ao_encher=ao_encher)

    assert len(avisos) == 1
    assert not list(destino.rglob("*.parcial"))
    assert _area(destino) == {_sha(f): f for f in fotos.values()}
    assert sum(aberturas.values()) == 4  # o arquivo recusado foi lido de novo
    assert resultado.gravados == 3


def test_biblioteca_do_fluxo_antigo_nada_e_gravado_de_novo(pastas, aberturas, disco):
    """Base do "acrescentar": o que os passos 1, 2 e 3 de hoje já copiaram não entra de novo."""
    zips, destino = pastas
    originais = _conteudos()
    criar_zip(zips / "takeout-001.zip", originais)
    inventario.verificar(zips, destino)
    conferencia.conferir(destino)
    organizacao.organizar(destino)
    aberturas.clear()

    resultado = extracao.extrair(zips, destino)

    assert resultado.gravados == 0
    assert not _so_area(destino)
    assert not set(aberturas) & set(BONS)  # foto e vídeo já copiados não são lidos de novo


# ---------- fim do passo: casar, datar e trocar de pasta (Etapa 4) ----------

BRASILIA = timezone(timedelta(hours=-3))
LIXEIRA = RAIZ + "Lixeira/"


def _completo() -> dict[str, bytes]:
    """Takeout com data por EXIF, JSON, vídeo, nome e sem data, álbum, lixeira e defeito."""
    return {
        **_conteudos(),
        ANO + "IMG_J.jpg": jpeg(11),
        ANO + "IMG_J.jpg.supplemental-metadata.json": _json(INSTANTE),
        ANO + "Screenshot_20180105-101010.png": png(12),
        ANO + "sem_nada.jpg": jpeg(13),
        LIXEIRA + "apagada.jpg": jpeg(14),
        LIXEIRA + "IMG_A.jpg": jpeg(1, data="2019:09:22 15:48:49"),  # tem cópia fora da lixeira
    }


def _mtimes(destino: Path) -> dict[str, int]:
    return {caminho: (destino / caminho).stat().st_mtime_ns for caminho in _biblioteca(destino)}


def _situacoes(destino: Path) -> dict[str, str]:
    return dict(_consulta(destino, "SELECT caminho, situacao FROM arquivos"))


def test_monta_a_mesma_biblioteca_que_os_passos_antigos(pastas, disco):
    zips, base = pastas
    criar_zip(zips / "takeout-001.zip", _completo())
    novo, antigo = base / "novo", base / "antigo"

    resultado = extracao.extrair(zips, novo, fuso=BRASILIA)

    inventario.verificar(zips, antigo)
    conferencia.conferir(antigo)
    organizacao.organizar(antigo, fuso=BRASILIA)
    assert _biblioteca(novo) == _biblioteca(antigo)
    com_data = {
        c for (c,) in _consulta(novo, "SELECT caminho FROM biblioteca WHERE data IS NOT NULL")
    }
    assert len(com_data) == 5
    # a data de modificação é a da foto (sem data, fica a hora em que foi gravada)
    assert {c: m for c, m in _mtimes(novo).items() if c in com_data} == {
        c: m for c, m in _mtimes(antigo).items() if c in com_data
    }
    assert _situacoes(novo) == _situacoes(antigo)
    assert "2019/09 - setembro/22-09-2019 10h48m49 - IMG_J.jpg" in _biblioteca(novo)  # do JSON
    assert "Lixeira do Google/apagada.jpg" in _biblioteca(novo)
    assert not _so_area(novo)  # tudo trocou de pasta
    assert resultado.colocados == len(_biblioteca(novo)) == 8
    assert resultado.conferencia.conta_fecha
    assert resultado.relatorio is not None and resultado.relatorio.is_file()
    assert resultado.quarentena is None  # sem pasta solta, não há pergunta
    # o resumo do passo 3 de hoje e o relatório leem a biblioteca montada pelo passo novo
    assert organizacao.ultimo_resultado(novo).ja_copiados == 8


def test_acrescentar_nao_grava_de_novo_e_nao_muda_o_que_ja_esta(pastas, aberturas, disco):
    zips, destino = pastas
    criar_zip(zips / "takeout-001.zip", _completo())
    extracao.extrair(zips, destino, fuso=BRASILIA)
    antes = _mtimes(destino)
    biblioteca_antes = _biblioteca(destino)

    # Takeout novo: uma foto que já está (em outro álbum), uma nova e outra nova com o mesmo nome e
    # a mesma data de uma que já está
    homonima = jpeg(21, (80, 60), data="2019:09:22 15:48:49")
    nova = jpeg(22)
    criar_zip(
        zips / "takeout-002.zip",
        {
            RAIZ + "Festa/IMG_A.jpg": jpeg(1, data="2019:09:22 15:48:49"),
            RAIZ + "Festa/outra/IMG_A.jpg": homonima,
            RAIZ + "Festa/Screenshot_20200101-010101.png": nova,
        },
    )
    aberturas.clear()

    resultado = extracao.extrair(zips, destino, fuso=BRASILIA)

    assert resultado.gravados == 2
    assert resultado.colocados == 2
    assert resultado.ja_na_biblioteca == 8
    depois = _mtimes(destino)
    assert {c: depois[c] for c in antes} == antes  # o que já estava não mudou de lugar nem de data
    novos = {c: _biblioteca(destino)[c] for c in set(depois) - set(antes)}
    assert novos == {
        "2019/09 - setembro/22-09-2019 15h48m49 - IMG_A (2).jpg": homonima,
        "2020/01 - janeiro/01-01-2020 01h01m01 - Screenshot_20200101-010101.png": nova,
    }
    assert {c: _biblioteca(destino)[c] for c in antes} == biblioteca_antes
    assert set(aberturas) <= {n for n in _completo() if "CORTADA" in n} | {
        RAIZ + "Festa/IMG_A.jpg",
        RAIZ + "Festa/outra/IMG_A.jpg",
        RAIZ + "Festa/Screenshot_20200101-010101.png",
    }
    assert resultado.conferencia.conta_fecha
    assert _situacoes(destino)[RAIZ + "Festa/IMG_A.jpg"] == "duplicata"


def test_queda_no_meio_da_troca_de_pasta_e_acertada_pelo_disco(pastas, disco):
    zips, destino = pastas
    fotos = {f"{ANO}IMG_{n}.jpg": jpeg(n, data=f"2019:09:0{n + 1} 10:00:00") for n in range(4)}
    criar_zip(zips / "takeout-001.zip", fotos)
    parar = threading.Event()

    def ao_progredir(p):
        if p.nome == "Organizando por data":
            parar.set()

    with pytest.raises(Cancelado):
        extracao.extrair(zips, destino, cancelar=parar, ao_progredir=ao_progredir)

    assert len(_so_area(destino)) == 4 and not _biblioteca(destino)
    # o programa caiu logo depois de trocar uma foto de pasta, antes de anotar no manifesto
    sha, caminho = _consulta(destino, "SELECT sha256, caminho FROM biblioteca ORDER BY caminho")[0]
    (destino / caminho).parent.mkdir(parents=True)
    extracao.caminho_na_area(destino, sha).rename(destino / caminho)

    resultado = extracao.extrair(zips, destino)

    assert resultado.colocados == 3
    assert not _so_area(destino)
    assert sorted(_biblioteca(destino).values()) == sorted(fotos.values())  # sem cópia a mais
    assert (destino / caminho).read_bytes() in fotos.values()
    assert all(c for (c,) in _consulta(destino, "SELECT copiado_em FROM biblioteca"))


def test_foto_que_sumiu_da_biblioteca_volta(pastas, disco):
    zips, destino = pastas
    criar_zip(zips / "takeout-001.zip", _completo())
    extracao.extrair(zips, destino, fuso=BRASILIA)
    antes = _biblioteca(destino)
    sumiu = "2019/09 - setembro/22-09-2019 15h48m49 - IMG_A.jpg"
    (destino / sumiu).unlink()

    resultado = extracao.extrair(zips, destino, fuso=BRASILIA)

    assert resultado.refeitos == 1
    assert resultado.gravados == 1
    assert _biblioteca(destino) == antes


def test_copia_na_area_que_ja_esta_na_biblioteca_e_apagada(pastas, disco):
    zips, destino = pastas
    foto = jpeg(1)
    criar_zip(zips / "takeout-001.zip", {ANO + "IMG_A.jpg": foto})
    extracao.extrair(zips, destino)
    sobra = extracao.caminho_na_area(destino, _sha(foto))
    sobra.parent.mkdir(parents=True)
    sobra.write_bytes(foto)

    resultado = extracao.extrair(zips, destino)

    assert resultado.limpos_da_area == 1
    assert not _so_area(destino)
    assert not (destino / manifesto.PASTA / extracao.AREA / _sha(foto)[:2]).exists()
    assert list(_biblioteca(destino).values()) == [foto]


def test_no_fim_conta_os_originais_que_podem_ir_para_a_quarentena(
    pastas, tmp_path, disco, quarentena_de_teste
):
    zips, destino = pastas
    foto = jpeg(1)
    criar_zip(zips / "takeout-001.zip", {ANO + "IMG_A.jpg": foto})
    solta = tmp_path / "Celular"
    solta.mkdir()
    (solta / "IMG_A.jpg").write_bytes(foto)  # já veio no zip
    (solta / "IMG_B.jpg").write_bytes(jpeg(2))

    resultado = extracao.extrair(zips, destino, [solta])

    assert resultado.quarentena is not None
    assert resultado.quarentena.a_mover == 2
    assert (solta / "IMG_A.jpg").exists()  # só conta: a pergunta é de quem chama
    feito = mover.mover(destino)
    assert feito.movidos == 2
    assert not list(solta.iterdir())
