"""F-10, Etapa 3: tirar os repetidos para a quarentena e desfazer (só arquivos sintéticos).

A quarentena vai para uma pasta do teste (fixture `quarentena_de_teste`); as fotos ficam numa pasta
de caminho curto (`base_curta`), porque a quarentena imita o caminho inteiro do original.
"""

from __future__ import annotations

import os
import sqlite3
from datetime import UTC
from pathlib import Path

import pytest
from conftest import jpeg, mp4
from PIL import Image, ImageDraw

from backup_fotos import duplicados, extracao, manifesto, mover, nucleos, revisao, tirar
from backup_fotos.controle import Cancelado, Controle
from backup_fotos.duplicados import IDENTICO, PARECIDA, RAPIDA, Pedido


@pytest.fixture(autouse=True)
def _quarentena(quarentena_de_teste):
    return quarentena_de_teste


@pytest.fixture
def base(base_curta) -> Path:
    return base_curta


@pytest.fixture
def bib(base) -> Path:
    return base / "bib"


def _gravar(caminho: Path, dados: bytes) -> Path:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_bytes(dados)
    return caminho


def _revisar(pastas, bib, tipos=(IDENTICO,)) -> revisao.Revisao:
    pedido = Pedido(pastas=list(pastas), tipos=tipos, tamanho_minimo=0)
    r = duplicados.buscar(pedido, biblioteca=bib, fuso=UTC)
    return revisao.montar(r.busca_id, bib, fuso=UTC)


def _unidade(r: revisao.Revisao, caminho: Path) -> revisao.Unidade:
    for g in r.grupos:
        for u in g.unidades:
            if u.principal == caminho.resolve():
                return u
    raise AssertionError(f"{caminho} não está na revisão")


def _grupo(r: revisao.Revisao, caminho: Path) -> revisao.Grupo:
    u = _unidade(r, caminho)
    return next(g for g in r.grupos if u in g.unidades)


def _fica(r: revisao.Revisao, caminho: Path) -> None:
    """Escolhe, no grupo de `caminho`, que só ele fica."""
    revisao.escolher(r, _grupo(r, caminho), [_unidade(r, caminho).chave])


def _na_quarentena(raiz: Path) -> list[str]:
    return sorted(p.name for p in raiz.rglob("*") if p.is_file()) if raiz.is_dir() else []


def _foto() -> Image.Image:
    imagem = Image.new("RGB", (320, 240), (30, 60, 90))
    desenho = ImageDraw.Draw(imagem)
    desenho.rectangle([20, 20, 150, 200], fill=(220, 200, 10))
    desenho.ellipse([160, 40, 300, 180], fill=(200, 20, 60))
    return imagem


def _bytes(imagem: Image.Image, **opcoes) -> bytes:
    import io

    saida = io.BytesIO()
    imagem.save(saida, "JPEG", **opcoes)
    return saida.getvalue()


# ---------- tirar e desfazer ----------


def test_identica_vai_para_a_quarentena_e_o_desfazer_poe_de_volta(base, bib, _quarentena):
    fotos = base / "f"
    dados = jpeg(1)
    fica = _gravar(fotos / "a" / "x.jpg", dados)
    sai = _gravar(fotos / "b" / "x (1).jpg", dados)
    os.utime(sai, ns=(1_500_000_000_000_000_000, 1_500_000_000_000_000_000))
    r = _revisar([fotos], bib)
    _fica(r, fica)

    simulado = tirar.tirar(r, simular=True)
    assert (simulado.a_tirar, simulado.arquivos_a_tirar) == (1, 1)
    assert sai.exists() and _na_quarentena(_quarentena) == []

    feito = tirar.tirar(r)

    assert (feito.tirados, feito.bytes_tirados, feito.falhas) == (1, len(dados), [])
    assert not sai.exists() and fica.read_bytes() == dados
    assert _na_quarentena(_quarentena) == ["x (1).jpg"]
    [op] = tirar.listar_operacoes(bib)
    assert (op.tipo, op.arquivos, op.pendentes) == (mover.DUPLICADOS, 1, 1)
    # na revisão seguinte, o grupo some e o que saiu aparece como "foi para a quarentena"
    de_novo = revisao.montar(r.busca_id, bib)
    assert de_novo.grupos == []
    assert de_novo.fora == [(str(sai.resolve()), "foi para a quarentena")]
    # tirar de novo não faz nada
    assert tirar.tirar(de_novo).tirados == 0

    desfeito = tirar.desfazer(bib)

    assert desfeito.desfeita and desfeito.restaurados == 1
    assert sai.read_bytes() == dados
    assert sai.stat().st_mtime_ns == 1_500_000_000_000_000_000
    assert _na_quarentena(_quarentena) == []
    assert any("repetidos para a quarentena" in linha for linha in mover.formatar_operacoes(bib))


def test_sem_biblioteca_o_registro_e_o_desfazer_ficam_na_pasta_do_usuario(
    base, monkeypatch, _quarentena
):
    usuario = base / "u"
    monkeypatch.setattr(duplicados, "PASTA_SEM_BIBLIOTECA", usuario)
    fotos = base / "f"
    fica = _gravar(fotos / "a.jpg", jpeg(2))
    sai = _gravar(fotos / "b.jpg", jpeg(2))
    r = _revisar([fotos], None)
    _fica(r, fica)

    assert tirar.tirar(r).tirados == 1
    assert manifesto.caminho(usuario).is_file() and not sai.exists()
    assert tirar.desfazer(None).desfeita and sai.exists()


# ---------- pares ----------


def test_live_photo_sai_inteira_e_volta_inteira(base, bib, _quarentena):
    fotos = base / "f"
    for pasta in ("a", "b"):
        _gravar(fotos / pasta / "IMG_1.jpg", jpeg(3))
        _gravar(fotos / pasta / "IMG_1.mov", mp4(3))
    _gravar(fotos / "b" / "IMG_1.AAE", b"<edicao/>")
    r = _revisar([fotos], bib)
    _fica(r, fotos / "a" / "IMG_1.jpg")

    feito = tirar.tirar(r)

    assert (feito.tirados, feito.arquivos_tirados) == (1, 3)
    assert sorted(p.name for p in (fotos / "b").iterdir()) == []
    assert _na_quarentena(_quarentena) == ["IMG_1.AAE", "IMG_1.jpg", "IMG_1.mov"]

    assert tirar.desfazer(bib).restaurados == 3
    assert sorted(p.name for p in (fotos / "b").iterdir()) == [
        "IMG_1.AAE",
        "IMG_1.jpg",
        "IMG_1.mov",
    ]


def test_par_nao_se_separa_quando_um_arquivo_nao_sai(base, bib, _quarentena):
    fotos = base / "f"
    for pasta in ("a", "b"):
        _gravar(fotos / pasta / "IMG_2.jpg", jpeg(4))
        _gravar(fotos / pasta / "IMG_2.mov", mp4(4))
    r = _revisar([fotos], bib)
    _fica(r, fotos / "a" / "IMG_2.jpg")

    def recusa_o_video(original: Path, alvo: Path) -> None:
        if original.suffix == ".mov":
            raise PermissionError("em uso")
        mover.trocar_de_pasta(original, alvo)

    feito = tirar.tirar(r, mover_arquivo=recusa_o_video)

    assert feito.tirados == 0
    assert "o par fica junto" in feito.falhas[0][1]
    assert (fotos / "b" / "IMG_2.jpg").exists() and (fotos / "b" / "IMG_2.mov").exists()
    assert _na_quarentena(_quarentena) == []
    assert tirar.listar_operacoes(bib) == []  # nada saiu: não há o que desfazer


def test_par_com_um_arquivo_mudado_fica_inteiro(base, bib):
    fotos = base / "f"
    for pasta in ("a", "b"):
        _gravar(fotos / pasta / "IMG_3.jpg", jpeg(5))
        _gravar(fotos / pasta / "IMG_3.mov", mp4(5))
    r = _revisar([fotos], bib)
    _fica(r, fotos / "a" / "IMG_3.jpg")
    _gravar(fotos / "b" / "IMG_3.mov", mp4(6) + b"mais")

    feito = tirar.tirar(r)

    assert feito.tirados == 0
    assert feito.pulados[0][1] == "IMG_3.mov mudou desde a busca; o par fica junto"
    assert (fotos / "b" / "IMG_3.jpg").exists()


# ---------- conferência antes de mover ----------


def _trocar_mantendo_data(caminho: Path, dados: bytes) -> None:
    """Muda o conteúdo sem mudar o tamanho nem a data: só o SHA-256 percebe."""
    st = caminho.stat()
    assert len(dados) == st.st_size
    caminho.write_bytes(dados)
    os.utime(caminho, ns=(st.st_atime_ns, st.st_mtime_ns))


def test_arquivo_mudado_depois_da_revisao_nao_sai(base, bib, _quarentena):
    fotos = base / "f"
    dados = jpeg(7)
    fica = _gravar(fotos / "a.jpg", dados)
    sai = _gravar(fotos / "b.jpg", dados)
    r = _revisar([fotos], bib)
    _fica(r, fica)
    _trocar_mantendo_data(sai, dados[:-3] + b"xyz")

    feito = tirar.tirar(r)

    assert feito.tirados == 0
    assert "SHA-256 não bate" in feito.falhas[0][1]
    assert sai.exists() and _na_quarentena(_quarentena) == []


def test_copia_que_fica_mudada_ou_sumida_segura_a_saida(base, bib, _quarentena):
    fotos = base / "f"
    dados = jpeg(8)
    fica = _gravar(fotos / "a.jpg", dados)
    sai = _gravar(fotos / "b.jpg", dados)
    r = _revisar([fotos], bib)
    _fica(r, fica)
    _trocar_mantendo_data(fica, dados[:-3] + b"xyz")

    feito = tirar.tirar(r)
    assert feito.tirados == 0 and "a cópia que fica" in feito.falhas[0][1]

    fica.unlink()
    assert tirar.tirar(r).tirados == 0
    assert sai.exists() and _na_quarentena(_quarentena) == []


def test_intocavel_e_grupo_inteiro_nunca_saem(base, bib):
    fotos = base / "f"
    for pasta in ("a", "ref"):
        _gravar(fotos / pasta / "x.jpg", jpeg(9))
    r = _revisar([fotos], bib)
    g = r.grupos[0]
    revisao.ajustar(r, None, [fotos / "ref"])
    for u in g.unidades:  # escolha forçada por fora (a revisão não deixa)
        r.escolhas[u.chave] = revisao.SAI

    feito = tirar.tirar(r)

    assert feito.tirados == 0
    assert all("grupo inteiro" in m for _, m in feito.pulados)
    r.escolhas[_unidade(r, fotos / "a" / "x.jpg").chave] = revisao.FICA
    feito = tirar.tirar(r)
    assert feito.tirados == 0 and feito.pulados[0][1] == "fica numa pasta intocável"
    assert (fotos / "ref" / "x.jpg").exists()


def test_rapida_so_sai_confirmada_pelo_conteudo(base, bib):
    fotos = base / "f"
    fica = _gravar(fotos / "a" / "x.jpg", b"\xff\xd8\xff" + b"A" * 100)
    sai = _gravar(fotos / "b" / "x.jpg", b"\xff\xd8\xff" + b"B" * 100)
    r = _revisar([fotos], bib, tipos=(RAPIDA,))
    _fica(r, fica)

    feito = tirar.tirar(r)

    assert feito.tirados == 0 and "o conteúdo é outro" in feito.pulados[0][1]
    assert sai.exists()


def test_aceitar_em_massa_tira_so_o_identico(base, bib, _quarentena):
    fotos = base / "f"
    original = _foto()
    _gravar(fotos / "a" / "igual.jpg", _bytes(original, quality=90))
    _gravar(fotos / "b" / "igual.jpg", _bytes(original, quality=90))
    _gravar(fotos / "a" / "parecida.jpg", _bytes(original.rotate(180), quality=60))
    _gravar(fotos / "b" / "parecida.jpg", _bytes(original.rotate(180).resize((160, 120))))
    r = _revisar([fotos], bib, tipos=(IDENTICO,))
    r2 = _revisar([fotos], bib, tipos=(PARECIDA,))
    assert len(r2.grupos) >= 1

    assert revisao.aceitar_identicas(r) == 1
    assert revisao.aceitar_identicas(r2) == 1  # a cópia idêntica, também parecida

    feito = tirar.tirar(r2)

    assert feito.tirados == 1
    restam = sorted(p.relative_to(fotos).as_posix() for p in fotos.rglob("*.jpg"))
    assert len(restam) == 3
    assert {"a/parecida.jpg", "b/parecida.jpg"} <= set(restam)  # parecida pede escolha a escolha


# ---------- biblioteca: a foto tirada não volta no passo 1 ----------


def _anotacao(bib: Path) -> list[tuple]:
    con = sqlite3.connect(manifesto.caminho(bib))
    try:
        return con.execute("SELECT caminho, tirada_em IS NOT NULL FROM biblioteca").fetchall()
    finally:
        con.close()


def _na_biblioteca(bib: Path) -> list[Path]:
    return [
        p for p in bib.rglob("*") if p.is_file() and manifesto.PASTA not in p.relative_to(bib).parts
    ]


def test_tirar_da_biblioteca_passo_1_nao_traz_de_volta_e_desfazer_traz(
    base, bib, monkeypatch, _quarentena
):
    monkeypatch.setattr(extracao, "livre", lambda caminho: 1 << 50)
    zips = base / "z"
    zips.mkdir()
    solta = base / "s"
    dados = jpeg(10)
    copia_solta = _gravar(solta / "foto.jpg", dados)
    extracao.extrair(zips, bib, [solta])
    [na_biblioteca] = _na_biblioteca(bib)

    r = _revisar([bib, solta], bib)
    assert _unidade(r, na_biblioteca) is _grupo(r, na_biblioteca).sugerida
    _fica(r, copia_solta)  # a pessoa prefere a cópia de fora
    feito = tirar.tirar(r)

    assert (feito.tirados, feito.da_biblioteca) == (1, 1)
    assert _na_biblioteca(bib) == []
    relativo = na_biblioteca.relative_to(bib.resolve()).as_posix()
    assert _anotacao(bib) == [(relativo, 1)]
    # a quarentena dos originais não mexe na cópia de fora, que agora é a única
    assert mover.mover(bib, simular=True).a_mover == 0

    segunda = extracao.extrair(zips, bib, [solta])

    assert segunda.refeitos == 0 and segunda.gravados == 0
    assert _na_biblioteca(bib) == []
    assert copia_solta.read_bytes() == dados

    assert tirar.desfazer(bib).desfeita
    assert _na_biblioteca(bib) == [na_biblioteca]
    assert _anotacao(bib) == [(relativo, 0)]

    terceira = extracao.extrair(zips, bib, [solta])
    assert terceira.refeitos == 0 and _na_biblioteca(bib) == [na_biblioteca]


def test_quarentena_apagada_recria_pela_copia_identica_que_ficou(base, bib, _quarentena):
    fotos = base / "f"
    dados = jpeg(11)
    fica = _gravar(fotos / "a.jpg", dados)
    sai = _gravar(fotos / "b.jpg", dados)
    r = _revisar([fotos], bib)
    _fica(r, fica)
    tirar.tirar(r)
    for arquivo in _quarentena.rglob("*.jpg"):
        arquivo.unlink()  # o usuário esvaziou a quarentena

    simulado = tirar.desfazer(bib, simular=True)
    assert simulado.a_recriar == 1
    assert any("cópia idêntica que ficou" in linha for linha in mover.formatar_desfazer(simulado))
    desfeito = tirar.desfazer(bib)

    assert desfeito.da_biblioteca == 1 and sai.read_bytes() == dados


# ---------- migração ----------


def test_manifesto_do_schema_9_ganha_a_anotacao(tmp_path):
    destino = tmp_path / "biblioteca"
    arquivo = manifesto.caminho(destino)
    arquivo.parent.mkdir(parents=True)
    con = sqlite3.connect(arquivo)
    con.executescript(
        "CREATE TABLE meta (chave TEXT PRIMARY KEY, valor TEXT);"
        "INSERT INTO meta VALUES ('versao_schema', '9');"
        "CREATE TABLE biblioteca (sha256 TEXT PRIMARY KEY, caminho TEXT NOT NULL UNIQUE,"
        " pasta TEXT NOT NULL, tamanho INTEGER, tipo TEXT, data TEXT, origem_data TEXT NOT NULL,"
        " fonte TEXT, origem TEXT, planejado_em TEXT, copiado_em TEXT, erro TEXT,"
        " parte INTEGER NOT NULL DEFAULT 1);"
        "INSERT INTO biblioteca (sha256, caminho, pasta, origem_data, copiado_em)"
        " VALUES ('abc', '2020/05 - maio/x.jpg', '2020/05 - maio', 'exif', '2026-01-01');"
    )
    con.commit()
    con.close()

    con = manifesto.abrir(destino)
    try:
        linhas = con.execute("SELECT sha256, copiado_em, tirada_em FROM biblioteca").fetchall()
        versao = manifesto.ler_meta(con, "versao_schema")
    finally:
        con.close()
    assert linhas == [("abc", "2026-01-01", None)]
    assert versao == str(manifesto.VERSAO_SCHEMA)


# ---------- vários núcleos (F-14) ----------


def _potencia(tmp_path: Path) -> nucleos.Potencia:
    return nucleos.Potencia(nucleos.EXTRA, nucleos=5, arquivo=tmp_path / "v.json", medir=False)


def _varios(base: Path, nome: str) -> tuple[Path, revisao.Revisao]:
    """6 fotos repetidas em 2 pastas; depois da revisão, uma que sai e uma que fica mudam."""
    fotos = base / nome / "f"
    for n in range(6):
        for pasta in ("a", "b"):
            _gravar(fotos / pasta / f"{n}.jpg", jpeg(n))
    r = _revisar([fotos], base / nome / "bib")
    for n in range(6):
        _fica(r, fotos / "a" / f"{n}.jpg")
    # mesmo tamanho e data: só a leitura de novo (SHA-256) percebe
    for mudado in (fotos / "b" / "1.jpg", fotos / "a" / "2.jpg"):
        st = mudado.stat()
        dados = bytearray(mudado.read_bytes())
        dados[-3] ^= 0xFF
        mudado.write_bytes(dados)
        os.utime(mudado, ns=(st.st_atime_ns, st.st_mtime_ns))
    return fotos, r


def test_tirar_em_varios_nucleos_da_o_mesmo_que_um(base, tmp_path, monkeypatch):
    monkeypatch.setattr(nucleos, "memoria_livre", lambda: 64 * 1024**3)
    vistos = {}
    for nome, forca in (("um", None), ("varios", _potencia(tmp_path))):
        fotos, r = _varios(base, nome)
        movidos: list[str] = []

        def mover_arquivo(original: Path, alvo: Path, movidos=movidos, fotos=fotos) -> None:
            movidos.append(original.relative_to(fotos.resolve()).as_posix())
            mover.trocar_de_pasta(original, alvo)

        feito = tirar.tirar(r, mover_arquivo=mover_arquivo, potencia=forca)
        falhas = [(Path(o).name, m) for o, m in feito.falhas]
        vistos[nome] = (feito.tirados, feito.bytes_tirados, movidos, falhas)

    assert vistos["um"] == vistos["varios"]
    assert vistos["um"][0] == 4 and len(vistos["um"][3]) == 2


def test_parar_com_varios_nucleos_nao_move_mais_nada(base, tmp_path, monkeypatch):
    monkeypatch.setattr(nucleos, "memoria_livre", lambda: 64 * 1024**3)
    fotos, r = _varios(base, "p")
    controle = Controle()
    movidos: list[Path] = []

    def mover_e_parar(original: Path, alvo: Path) -> None:
        mover.trocar_de_pasta(original, alvo)
        movidos.append(original)
        controle.parar()

    with pytest.raises(Cancelado):
        tirar.tirar(r, mover_arquivo=mover_e_parar, cancelar=controle, potencia=_potencia(tmp_path))

    assert len(movidos) == 1
    assert tirar.desfazer(base / "p" / "bib").desfeita and movidos[0].is_file()
