"""F-10, Etapa 2: grupos, pares, sugestão e escolhas (só arquivos sintéticos do próprio teste)."""

from __future__ import annotations

import csv
import io
import sqlite3
from contextlib import closing
from datetime import UTC
from pathlib import Path

import pytest
from conftest import jpeg, mp4
from PIL import Image, ImageDraw

from backup_fotos import duplicados, manifesto, nucleos, revisao
from backup_fotos.controle import Cancelado, Controle
from backup_fotos.duplicados import IDENTICO, MESMA_HORA, PARECIDA, RAPIDA, Pedido


def _gravar(caminho: Path, dados: bytes) -> Path:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_bytes(dados)
    return caminho


def _foto(tamanho=(320, 240), gps=False) -> bytes:
    imagem = Image.new("RGB", (320, 240), (30, 60, 90))
    desenho = ImageDraw.Draw(imagem)
    desenho.rectangle([20, 20, 150, 200], fill=(220, 200, 10))
    desenho.ellipse([160, 40, 300, 180], fill=(200, 20, 60))
    extra = {}
    if gps:
        exif = Image.Exif()
        exif.get_ifd(0x8825)[1] = "S"
        extra["exif"] = exif.tobytes()
    saida = io.BytesIO()
    imagem.resize(tamanho).save(saida, "JPEG", quality=90, **extra)
    return saida.getvalue()


@pytest.fixture
def bib(tmp_path: Path) -> Path:
    return tmp_path / "biblioteca"


def _revisar(pastas, bib, tipos=(IDENTICO,), **opcoes) -> revisao.Revisao:
    pedido = Pedido(pastas=list(pastas), tipos=tipos, tamanho_minimo=0, **opcoes)
    r = duplicados.buscar(pedido, biblioteca=bib, fuso=UTC)
    return revisao.montar(r.busca_id, bib, fuso=UTC)


def _nomes(unidades, base: Path) -> list[str]:
    return sorted(u.principal.relative_to(base.resolve()).as_posix() for u in unidades)


def _arquivos(u: revisao.Unidade) -> list[str]:
    return sorted(a.caminho.name for a in u.arquivos)


# ---------- grupos ----------


def test_grupo_de_3_na_mesma_pasta_e_em_outra_e_tipos_juntados(tmp_path, bib):
    fotos = tmp_path / "fotos"
    foto = _foto()
    _gravar(fotos / "a" / "IMG.jpg", foto)
    _gravar(fotos / "a" / "IMG (1).jpg", foto)
    _gravar(fotos / "b" / "IMG.jpg", foto)

    r = _revisar([fotos], bib, tipos=(IDENTICO, PARECIDA, RAPIDA))

    assert len(r.grupos) == 1
    g = r.grupos[0]
    assert set(g.tipos) == {IDENTICO, PARECIDA, RAPIDA}
    assert g.identico and not g.provavel
    assert _nomes(g.unidades, fotos) == ["a/IMG (1).jpg", "a/IMG.jpg", "b/IMG.jpg"]
    assert g.sugerida.principal.name == "IMG.jpg"  # nome sem marca de cópia


def test_rapida_com_conteudo_diferente_fica_provavel_e_nao_entra_em_massa(tmp_path, bib):
    fotos = tmp_path / "fotos"
    _gravar(fotos / "a" / "x.jpg", b"\xff\xd8\xff" + b"A" * 100)
    _gravar(fotos / "b" / "x.jpg", b"\xff\xd8\xff" + b"B" * 100)

    r = _revisar([fotos], bib, tipos=(RAPIDA,))

    assert r.grupos[0].provavel
    assert revisao.aceitar_identicas(r) == 0
    assert r.escolhas == {}


def test_arquivo_que_mudou_fica_fora_da_revisao(tmp_path, bib):
    fotos = tmp_path / "fotos"
    for nome in ("a.jpg", "b.jpg", "c.jpg"):
        _gravar(fotos / nome, jpeg(1))
    pedido = Pedido(pastas=[fotos], tamanho_minimo=0)
    busca = duplicados.buscar(pedido, biblioteca=bib).busca_id
    _gravar(fotos / "c.jpg", jpeg(2) + b"outra")

    r = revisao.montar(busca, bib)

    assert _nomes(r.grupos[0].unidades, fotos) == ["a.jpg", "b.jpg"]
    assert [(Path(c).name, m) for c, m in r.fora] == [("c.jpg", "mudou desde a busca")]


# ---------- pares ----------


def test_live_photo_raw_json_e_edicao_andam_juntos(tmp_path, bib):
    fotos = tmp_path / "fotos"
    video = mp4(1)
    for pasta in ("a", "b"):
        _gravar(fotos / pasta / "IMG_1.jpg", jpeg(1))
        _gravar(fotos / pasta / "IMG_1.mov", video)
        _gravar(fotos / pasta / "IMG_1.dng", b"II*\x00raw")
    _gravar(fotos / "a" / "IMG_1.jpg.supplemental-metadata.json", b"{}")
    _gravar(fotos / "a" / "IMG_1.AAE", b"<x/>")
    _gravar(fotos / "a" / "IMG_O1.aae", b"<y/>")

    r = _revisar([fotos], bib, tipos=(IDENTICO, PARECIDA))

    assert len(r.grupos) == 1  # o grupo das fotos e o dos vídeos são o mesmo
    g = r.grupos[0]
    assert len(g.unidades) == 2
    assert g.sugerida.principal.parent.name == "a"  # empate em tudo: o caminho mais curto
    por_pasta = {u.principal.parent.name: _arquivos(u) for u in g.unidades}
    assert por_pasta["b"] == ["IMG_1.dng", "IMG_1.jpg", "IMG_1.mov"]
    assert por_pasta["a"] == [
        "IMG_1.AAE",
        "IMG_1.dng",
        "IMG_1.jpg",
        "IMG_1.jpg.supplemental-metadata.json",
        "IMG_1.mov",
        "IMG_O1.aae",
    ]


def test_par_nao_vira_grupo_dele_mesmo(tmp_path, bib):
    fotos = tmp_path / "fotos"
    _gravar(fotos / "IMG.jpg", jpeg(1, data="2020:05:01 12:00:00"))
    _gravar(fotos / "IMG.dng", jpeg(2, data="2020:05:01 12:00:00"))

    assert _revisar([fotos], bib, tipos=(MESMA_HORA,)).grupos == []


def test_aceitar_em_massa_nao_perde_o_video_da_live_photo(tmp_path, bib):
    fotos = tmp_path / "fotos"
    foto, video = jpeg(1), mp4(1)
    _gravar(fotos / "completa" / "IMG.jpg", foto)
    _gravar(fotos / "completa" / "IMG.mov", video)
    _gravar(fotos / "so_foto" / "IMG.jpg", foto)
    _gravar(fotos / "so_video" / "IMG.mov", video)

    r = _revisar([fotos], bib)
    g = r.grupos[0]
    assert g.sugerida.principal.parent.name == "completa"
    assert not g.identico

    assert revisao.aceitar_identicas(r) == 2
    assert _nomes(r.saem(g), fotos) == ["so_foto/IMG.jpg", "so_video/IMG.mov"]
    assert revisao.avisos(g, r.saem(g)) == []

    # tirando a completa, o vídeo ou a foto sem cópia exata são avisados
    assert any("Sem cópia exata" in m for m in revisao.avisos(g, [g.sugerida, g.unidades[1]]))


# ---------- sugestão, preferida, intocável ----------


def test_sugestao_resolucao_gps_preferida_e_intocavel(tmp_path, bib):
    fotos = tmp_path / "fotos"
    _gravar(fotos / "grande" / "a.jpg", _foto((320, 240)))
    _gravar(fotos / "pequena" / "b.jpg", _foto((160, 120), gps=True))

    r = _revisar([fotos], bib, tipos=(PARECIDA,))
    g = r.grupos[0]
    assert g.sugerida.principal.name == "a.jpg"
    assert any("GPS" in m for m in revisao.avisos(g, r.sugestao_de_saida(g)))

    revisao.ajustar(r, fotos / "pequena", [])
    assert g.sugerida.principal.name == "b.jpg"

    revisao.ajustar(r, fotos / "pequena", [fotos / "grande"])
    assert r.sugestao_de_saida(g) == []
    revisao.escolher(r, g, [g.sugerida.chave])
    assert r.saem(g) == []  # a intocável fica mesmo sem ser escolhida


def test_intocavel_nunca_sai_nem_em_massa(tmp_path, bib):
    fotos = tmp_path / "fotos"
    for pasta in ("a", "ref", "ref2"):
        _gravar(fotos / pasta / "x.jpg", jpeg(1))

    r = _revisar([fotos], bib)
    revisao.ajustar(r, None, [fotos / "ref", fotos / "ref2"])
    assert revisao.aceitar_identicas(r) == 1
    assert _nomes(r.saem(r.grupos[0]), fotos) == ["a/x.jpg"]


def test_biblioteca_e_preferida_a_ficar(tmp_path, bib):
    _gravar(bib / "2020" / "foto com nome comprido.jpg", jpeg(1))
    _gravar(tmp_path / "fora" / "a.jpg", jpeg(1))

    r = _revisar([bib, tmp_path / "fora"], bib)

    assert r.grupos[0].sugerida.principal.parent.name == "2020"


# ---------- escolhas, "não são repetidas", guarda e continua ----------


def test_guarda_e_continua(tmp_path, bib):
    fotos = tmp_path / "fotos"
    for pasta in ("a", "b", "c"):
        _gravar(fotos / pasta / "x.jpg", jpeg(1))
    r = _revisar([fotos], bib)
    g = r.grupos[0]
    ficam = g.unidades[1].chave
    revisao.ajustar(r, fotos / "b", [])
    revisao.escolher(r, g, [ficam])

    assert revisao.ultima_revisao(bib)[0] == r.busca_id
    depois = revisao.montar(r.busca_id, bib)

    assert depois.preferida == (fotos / "b").resolve()
    assert depois.escolhas == r.escolhas
    assert depois.espaco_liberado == 2 * len(jpeg(1))
    with pytest.raises(ValueError):
        revisao.escolher(depois, depois.grupos[0], [])
    revisao.desfazer_escolha(depois, depois.grupos[0])
    assert revisao.montar(r.busca_id, bib).escolhas == {}


def test_nao_sao_repetidas_e_lembrado_ate_aparecer_arquivo_novo(tmp_path, bib):
    fotos = tmp_path / "fotos"
    _gravar(fotos / "a.jpg", jpeg(1, data="2020:05:01 12:00:00"))
    _gravar(fotos / "b.jpg", jpeg(2, data="2020:05:01 12:00:00"))
    r = _revisar([fotos], bib, tipos=(MESMA_HORA,))

    revisao.nao_sao_repetidas(r, r.grupos[0])

    assert r.grupos == []
    assert _revisar([fotos], bib, tipos=(MESMA_HORA,)).grupos == []

    _gravar(fotos / "c.jpg", jpeg(3, data="2020:05:01 12:00:00"))
    assert len(_revisar([fotos], bib, tipos=(MESMA_HORA,)).grupos[0].unidades) == 3
    (fotos / "c.jpg").unlink()

    [(numero, caminhos)] = revisao.marcadas_como_nao_repetidas(bib)
    assert len(caminhos) == 2
    revisao.desmarcar(numero, bib)
    assert len(_revisar([fotos], bib, tipos=(MESMA_HORA,)).grupos) == 1


def test_exportar_html_e_csv(tmp_path, bib):
    fotos = tmp_path / "fotos"
    _gravar(fotos / "a" / "x & y.jpg", jpeg(1))
    _gravar(fotos / "b" / "x & y.jpg", jpeg(1))
    r = _revisar([fotos], bib)

    html, tabela = revisao.exportar(r)

    texto = html.read_text(encoding="utf-8")
    assert "x &amp; y.jpg" in texto and "Grupo 1" in texto
    with open(tabela, encoding="utf-8-sig", newline="") as arquivo:
        linhas = list(csv.reader(arquivo, delimiter=";"))
    assert len(linhas) == 3
    assert sorted(linha[3] for linha in linhas[1:]) == ["fica", "sai"]


def test_manifesto_do_schema_8_ganha_as_tabelas_da_revisao(tmp_path):
    destino = tmp_path / "biblioteca"
    arquivo = manifesto.caminho(destino)
    arquivo.parent.mkdir(parents=True)
    con = sqlite3.connect(arquivo)
    con.executescript(
        "CREATE TABLE meta (chave TEXT PRIMARY KEY, valor TEXT);"
        "INSERT INTO meta VALUES ('versao_schema', '8');"
    )
    con.close()

    con = manifesto.abrir(destino)
    try:
        tabelas = {n for (n,) in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        versao = manifesto.ler_meta(con, "versao_schema")
    finally:
        con.close()
    assert {"dup_ajustes", "dup_escolhas", "dup_nao_repetidas"} <= tabelas
    assert versao == str(manifesto.VERSAO_SCHEMA)


def test_parar_entre_arquivos_guarda_o_que_a_revisao_ja_leu(tmp_path, bib):
    """Busca rápida não abre nada: o SHA-256 é lido ao montar a revisão e parar não o perde."""
    fotos = tmp_path / "fotos"
    for pasta in ("a", "b", "c"):
        _gravar(fotos / pasta / "IMG.jpg", _foto())
    pedido = Pedido(pastas=[fotos], tipos=(RAPIDA,), tamanho_minimo=0)
    r = duplicados.buscar(pedido, biblioteca=bib, fuso=UTC)
    controle = Controle()

    with pytest.raises(Cancelado):
        revisao.montar(r.busca_id, bib, controle, lambda p: controle.parar(), UTC)

    with closing(manifesto.abrir(bib)) as con:
        lidos = con.execute("SELECT count(*) FROM dup_impressoes WHERE sha256 IS NOT NULL")
        assert lidos.fetchone()[0] == 1


def test_revisao_em_varios_nucleos_da_o_mesmo_que_um(tmp_path, bib, monkeypatch):
    monkeypatch.setattr(nucleos, "memoria_livre", lambda: 64 * 1024**3)
    fotos = tmp_path / "fotos"
    for pasta in ("a", "b", "c"):
        for n in range(4):
            _gravar(fotos / pasta / f"IMG_{n}.jpg", _foto((320 - n, 240)))
        _gravar(fotos / pasta / "v.mp4", mp4(1))
    pedido = Pedido(pastas=[fotos], tipos=(RAPIDA,), tamanho_minimo=0)
    um, varios = tmp_path / "um", tmp_path / "varios"
    forca = nucleos.Potencia(nucleos.EXTRA, nucleos=5, arquivo=tmp_path / "v.json", medir=False)
    andamento: list = []

    a = duplicados.buscar(pedido, biblioteca=um, fuso=UTC)
    b = duplicados.buscar(pedido, biblioteca=varios, fuso=UTC)
    ra = revisao.montar(a.busca_id, um, fuso=UTC)
    rb = revisao.montar(b.busca_id, varios, None, andamento.append, UTC, potencia=forca)

    assert ra.grupos and rb.grupos == ra.grupos and rb.fora == ra.fora
    assert andamento[-1].feitos == andamento[-1].total == 15
    assert andamento[-1].bytes_feitos == andamento[-1].bytes_total > 0
