"""F-10, Etapa 1: busca de repetidos (só fotos e vídeos sintéticos criados no próprio teste)."""

from __future__ import annotations

import io
import os
import random
import sqlite3
import threading
from contextlib import closing
from datetime import UTC, date
from pathlib import Path

import pytest
from conftest import jpeg, mp4
from PIL import Image, ImageDraw

from backup_fotos import duplicados, manifesto, nucleos, quarentena
from backup_fotos.controle import Cancelado, Controle
from backup_fotos.duplicados import IDENTICO, MESMA_HORA, PARECIDA, RAPIDA, Pedido

# segundos desde 1904 (época do MP4) até 2020-05-01 12:00:00 UTC
_MP4_2020 = 3_671_179_200


def _imagem(semente: int, tamanho: tuple[int, int] = (320, 240)) -> Image.Image:
    """Foto sintética com formas (a impressão visual precisa de desenho, não de cor lisa)."""
    rnd = random.Random(semente)
    largura, altura = tamanho
    imagem = Image.new("RGB", tamanho, tuple(rnd.randrange(256) for _ in range(3)))
    desenho = ImageDraw.Draw(imagem)
    for _ in range(12):
        x, y = rnd.randrange(largura), rnd.randrange(altura)
        desenho.rectangle(
            [x, y, x + rnd.randrange(20, largura // 2), y + rnd.randrange(20, altura // 2)],
            fill=tuple(rnd.randrange(256) for _ in range(3)),
        )
    return imagem


def _bytes(imagem: Image.Image, formato: str = "JPEG", **opcoes) -> bytes:
    saida = io.BytesIO()
    imagem.save(saida, formato, **opcoes)
    return saida.getvalue()


def _gravar(caminho: Path, dados: bytes) -> Path:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_bytes(dados)
    return caminho


def _buscar(pastas, biblioteca, **opcoes) -> duplicados.Resultado:
    opcoes.setdefault("tamanho_minimo", 0)
    forca = opcoes.pop("potencia", None)
    pedido = Pedido(pastas=list(pastas), **opcoes)
    return duplicados.buscar(pedido, biblioteca=biblioteca, fuso=UTC, potencia=forca)


def _nomes(grupo: duplicados.Grupo, base: Path) -> list[str]:
    return [m.caminho.relative_to(base.resolve()).as_posix() for m in grupo.membros]


@pytest.fixture
def biblioteca(tmp_path: Path) -> Path:
    return tmp_path / "biblioteca"


# ---------- os 4 tipos ----------


def test_identico_acha_3_copias_na_mesma_pasta_e_em_outra(tmp_path, biblioteca):
    fotos = tmp_path / "fotos"
    foto = jpeg(1, (200, 150))
    _gravar(fotos / "a" / "IMG_1.jpg", foto)
    _gravar(fotos / "a" / "IMG_1 (1).jpg", foto)
    _gravar(fotos / "b" / "copia.jpg", foto)
    _gravar(fotos / "b" / "outra.jpg", jpeg(2, (200, 150)))
    video = mp4(1)
    _gravar(fotos / "a" / "VID.mp4", video)
    _gravar(fotos / "b" / "VID.mp4", video)

    r = _buscar([fotos], biblioteca, tipos=(IDENTICO,))

    assert r.arquivos == 6
    assert len(r.grupos) == 2
    por_tamanho = {len(g.membros): g for g in r.grupos}
    assert _nomes(por_tamanho[3], fotos) == ["a/IMG_1 (1).jpg", "a/IMG_1.jpg", "b/copia.jpg"]
    assert _nomes(por_tamanho[2], fotos) == ["a/VID.mp4", "b/VID.mp4"]
    assert all(g.tipo == IDENTICO and not g.provavel for g in r.grupos)
    assert r.grupos[0].bytes >= r.grupos[1].bytes  # do que mais ocupa para o que menos


def test_identico_so_le_o_arquivo_que_tem_outro_do_mesmo_tamanho(tmp_path, biblioteca):
    fotos = tmp_path / "fotos"
    foto = jpeg(1)
    _gravar(fotos / "x.jpg", foto)
    _gravar(fotos / "y.jpg", foto)
    _gravar(fotos / "sozinho.jpg", foto + b"tamanho diferente")

    r = _buscar([fotos], biblioteca, tipos=(IDENTICO,))

    assert r.lidos == 2
    assert len(r.grupos) == 1
    with closing(manifesto.abrir(biblioteca)) as con:
        sha_sozinho = con.execute(
            "SELECT sha256 FROM dup_impressoes WHERE caminho LIKE '%sozinho.jpg'"
        ).fetchone()
    assert sha_sozinho is None  # nem chegou ao cache: não foi lido


def test_parecida_acha_a_mesma_foto_menor_e_em_outro_formato(tmp_path, biblioteca):
    fotos = tmp_path / "fotos"
    original = _imagem(1)
    _gravar(fotos / "original.jpg", _bytes(original, quality=95))
    _gravar(fotos / "whatsapp" / "menor.jpg", _bytes(original.resize((160, 120)), quality=60))
    _gravar(fotos / "outra" / "copia.png", _bytes(original, "PNG"))
    _gravar(fotos / "diferente.jpg", _bytes(_imagem(2), quality=95))

    r = _buscar([fotos], biblioteca, tipos=(PARECIDA,))

    assert len(r.grupos) == 1
    grupo = r.grupos[0]
    assert grupo.tipo == PARECIDA and grupo.rigor == "estrita"
    assert _nomes(grupo, fotos) == ["original.jpg", "outra/copia.png", "whatsapp/menor.jpg"]
    assert all(m.distancia <= duplicados.RIGORES["estrita"] for m in grupo.membros)
    assert {m.variante for m in grupo.membros} == {"como está"}


def test_parecida_girada_e_espelhada_so_com_a_opcao(tmp_path, biblioteca):
    fotos = tmp_path / "fotos"
    original = _imagem(3)
    _gravar(fotos / "a.jpg", _bytes(original, quality=95))
    _gravar(fotos / "b.jpg", _bytes(original.transpose(Image.Transpose.ROTATE_270), quality=80))
    _gravar(fotos / "c.jpg", _bytes(original.transpose(Image.Transpose.FLIP_LEFT_RIGHT)))
    _gravar(fotos / "d.jpg", _bytes(original.transpose(Image.Transpose.ROTATE_180)))

    sem = _buscar([fotos], biblioteca, tipos=(PARECIDA,))
    com = _buscar([fotos], biblioteca, tipos=(PARECIDA,), girada=True)

    assert sem.grupos == []
    assert len(com.grupos) == 1
    variantes = {m.caminho.name: m.variante for m in com.grupos[0].membros}
    assert variantes == {
        "a.jpg": "como está",
        "b.jpg": "girada 90°",  # no sentido do relógio
        "c.jpg": "espelhada",
        "d.jpg": "girada 180°",
    }


def test_parecida_foto_deitada_pela_camera_e_igual_a_foto_de_pe(tmp_path, biblioteca):
    """A marcação de orientação do EXIF põe a foto de pé antes da impressão."""
    fotos = tmp_path / "fotos"
    de_pe = _imagem(4)
    deitada = de_pe.transpose(Image.Transpose.ROTATE_90)  # a câmera grava deitada...
    exif = Image.Exif()
    exif[0x0112] = 6  # ...e marca "gire 90° no sentido do relógio para ver"
    _gravar(fotos / "de_pe.jpg", _bytes(de_pe, quality=90))
    _gravar(fotos / "camera.jpg", _bytes(deitada, quality=90, exif=exif.tobytes()))

    r = _buscar([fotos], biblioteca, tipos=(PARECIDA,))

    assert len(r.grupos) == 1
    assert {m.variante for m in r.grupos[0].membros} == {"como está"}


def test_parecida_a_regua_solta_junta_mais_que_a_estrita(tmp_path, biblioteca):
    fotos = tmp_path / "fotos"
    original = _imagem(5)
    mexida = original.copy()
    ImageDraw.Draw(mexida).rectangle([0, 0, 110, 80], fill=(0, 0, 0))
    _gravar(fotos / "a.jpg", _bytes(original, quality=95))
    _gravar(fotos / "b.jpg", _bytes(mexida, quality=95))
    a, b = (
        duplicados._variantes(duplicados._Arquivo(Path(), "foto", 0, 0, visual=v))
        for v in (
            duplicados._impressao_visual(fotos / "a.jpg")[0],
            duplicados._impressao_visual(fotos / "b.jpg")[0],
        )
    )
    bits = duplicados.distancia(a, b, False)[0]
    rigor = next((nome for nome, limite in duplicados.RIGORES.items() if bits <= limite), None)

    for nome, limite in duplicados.RIGORES.items():
        r = _buscar([fotos], biblioteca, tipos=(PARECIDA,), rigor=nome)
        assert (len(r.grupos) == 1) == (bits <= limite), (nome, bits)
    assert rigor != "estrita"  # a foto mexida não passa na régua padrão


def test_rapida_junta_mesmo_nome_e_tamanho_sem_abrir(tmp_path, biblioteca):
    fotos = tmp_path / "fotos"
    _gravar(fotos / "celular" / "IMG_0001.JPG", b"\xff\xd8\xff" + b"A" * 1000)
    _gravar(fotos / "hd" / "img_0001.jpg", b"\xff\xd8\xff" + b"B" * 1000)  # outro conteúdo
    _gravar(fotos / "hd" / "IMG_0002.jpg", b"\xff\xd8\xff" + b"A" * 1000)

    r = _buscar([fotos], biblioteca, tipos=(RAPIDA,))

    assert r.lidos == 0
    assert len(r.grupos) == 1
    assert r.grupos[0].provavel
    assert _nomes(r.grupos[0], fotos) == ["celular/IMG_0001.JPG", "hd/img_0001.jpg"]


def test_mesma_hora_junta_no_mesmo_segundo_foto_com_foto_e_video_com_video(tmp_path, biblioteca):
    fotos = tmp_path / "fotos"
    _gravar(fotos / "a.jpg", jpeg(1, data="2020:05:01 12:00:00"))
    _gravar(fotos / "rajada.jpg", jpeg(2, data="2020:05:01 12:00:00"))
    _gravar(fotos / "um_segundo_depois.jpg", jpeg(3, data="2020:05:01 12:00:01"))
    _gravar(fotos / "sem_data.jpg", jpeg(4))
    _gravar(fotos / "v1.mp4", mp4(1, criado=_MP4_2020))
    _gravar(fotos / "v2.mp4", mp4(2, criado=_MP4_2020))

    r = _buscar([fotos], biblioteca, tipos=(MESMA_HORA,))

    assert sorted(_nomes(g, fotos) for g in r.grupos) == [
        ["a.jpg", "rajada.jpg"],
        ["v1.mp4", "v2.mp4"],
    ]
    assert {g.chave for g in r.grupos} == {"foto:2020-05-01T12:00:00", "video:2020-05-01T12:00:00"}
    assert r.sem_data == 1


# ---------- os filtros ----------


def test_tamanho_minimo_e_tipo_de_midia(tmp_path, biblioteca):
    fotos = tmp_path / "fotos"
    pequena = jpeg(1)
    grande = jpeg(2) + b"\0" * 60_000
    video = mp4(1)
    for pasta in ("a", "b"):
        _gravar(fotos / pasta / "p.jpg", pequena)
        _gravar(fotos / pasta / "g.jpg", grande)
        _gravar(fotos / pasta / "v.mp4", video)

    padrao = duplicados.buscar(Pedido(pastas=[fotos]), biblioteca=biblioteca)
    so_fotos = _buscar([fotos], biblioteca, midia=duplicados.FOTOS)
    so_videos = _buscar([fotos], biblioteca, midia=duplicados.VIDEOS)

    assert [g.membros[0].caminho.name for g in padrao.grupos] == ["g.jpg"]  # mínimo 50 KB
    assert sorted(g.membros[0].caminho.name for g in so_fotos.grupos) == ["g.jpg", "p.jpg"]
    assert [g.membros[0].caminho.name for g in so_videos.grupos] == ["v.mp4"]


def test_so_entre_pastas_diferentes(tmp_path, biblioteca):
    fotos = tmp_path / "fotos"
    mesma = jpeg(1)
    _gravar(fotos / "a" / "x.jpg", mesma)
    _gravar(fotos / "a" / "y.jpg", mesma)
    outra = jpeg(2)
    _gravar(fotos / "a" / "z.jpg", outra)
    _gravar(fotos / "b" / "z.jpg", outra)

    todos = _buscar([fotos], biblioteca)
    entre = _buscar([fotos], biblioteca, so_entre_pastas=True)

    assert len(todos.grupos) == 2
    assert [_nomes(g, fotos) for g in entre.grupos] == [["a/z.jpg", "b/z.jpg"]]


def test_periodo_pela_data_de_dentro(tmp_path, biblioteca):
    fotos = tmp_path / "fotos"
    de_2020 = jpeg(1, data="2020:03:01 10:00:00")
    de_2022 = jpeg(2, data="2022:03:01 10:00:00")
    sem_data = jpeg(3)
    for pasta in ("a", "b"):
        _gravar(fotos / pasta / "2020.jpg", de_2020)
        _gravar(fotos / pasta / "2022.jpg", de_2022)
        _gravar(fotos / pasta / "sem.jpg", sem_data)

    r = _buscar([fotos], biblioteca, inicio=date(2021, 1, 1), fim=date(2022, 12, 31))

    assert [g.membros[0].caminho.name for g in r.grupos] == ["2022.jpg"]
    assert r.fora_do_periodo == 4  # as duas de 2020 e as duas sem data


def test_pastas_do_sistema_quarentena_e_escondidas_ficam_de_fora(tmp_path, biblioteca):
    fotos = tmp_path / "fotos"
    foto = jpeg(1)
    _gravar(fotos / "boa.jpg", foto)
    _gravar(fotos / "AppData" / "cache.jpg", foto)
    _gravar(fotos / "Windows" / "fundo.jpg", foto)
    _gravar(fotos / quarentena.NOME / "2026-12-10 10h00m00" / "velha.jpg", foto)
    _gravar(fotos / manifesto.PASTA / "extraidos" / "x.jpg", foto)
    _gravar(fotos / ".escondida" / "y.jpg", foto)
    _gravar(fotos / "fotos.zip", foto)
    _gravar(fotos / "sub" / "boa2.jpg", foto)

    # a subpasta escolhida junto com a de cima não conta duas vezes
    r = _buscar([fotos, fotos / "sub"], biblioteca)

    assert r.arquivos == 2
    assert [_nomes(g, fotos) for g in r.grupos] == [["boa.jpg", "sub/boa2.jpg"]]


# ---------- cache, registro e migração ----------


def test_segunda_busca_usa_o_cache_e_rele_so_o_que_mudou(tmp_path, biblioteca):
    fotos = tmp_path / "fotos"
    original = _imagem(6)
    _gravar(fotos / "a.jpg", _bytes(original, quality=90))
    _gravar(fotos / "b.jpg", _bytes(original, quality=90))
    _gravar(fotos / "c.jpg", _bytes(original.resize((200, 150)), quality=70))
    tipos = (IDENTICO, PARECIDA, MESMA_HORA)

    primeira = _buscar([fotos], biblioteca, tipos=tipos)
    segunda = _buscar([fotos], biblioteca, tipos=tipos)
    mudada = fotos / "c.jpg"
    _gravar(mudada, _bytes(_imagem(7), quality=70))
    os.utime(mudada, ns=(1_600_000_000_000_000_000, 1_600_000_000_000_000_000))
    terceira = _buscar([fotos], biblioteca, tipos=tipos)

    assert primeira.lidos == 3
    assert segunda.lidos == 0 and segunda.bytes_lidos == 0
    assert [(g.tipo, len(g.membros)) for g in segunda.grupos] == [
        (g.tipo, len(g.membros)) for g in primeira.grupos
    ]
    assert terceira.lidos == 1
    assert {(g.tipo, len(g.membros)) for g in terceira.grupos} == {(IDENTICO, 2), (PARECIDA, 2)}


def test_registro_na_biblioteca_e_sem_biblioteca(tmp_path, biblioteca, monkeypatch):
    usuario = tmp_path / "usuario"
    monkeypatch.setattr(duplicados, "PASTA_SEM_BIBLIOTECA", usuario)
    fotos = tmp_path / "fotos"
    _gravar(fotos / "a.jpg", jpeg(1))
    _gravar(fotos / "b.jpg", jpeg(1))

    com = _buscar([fotos], biblioteca)
    sem = _buscar([fotos], None)

    for pasta, r in ((biblioteca, com), (usuario, sem)):
        assert manifesto.caminho(pasta).is_file()
        with closing(manifesto.abrir(pasta)) as con:
            situacao, arquivos, grupos, pedido = con.execute(
                "SELECT situacao, arquivos, grupos, pedido FROM dup_buscas WHERE id = ?",
                (r.busca_id,),
            ).fetchone()
            guardados = duplicados.carregar_grupos(con, r.busca_id)
        assert (situacao, arquivos, grupos) == ("terminada", 2, 1)
        assert '"tipos": ["identico"]' in pedido
        assert guardados == r.grupos


def test_parar_no_meio_deixa_a_busca_parada(tmp_path, biblioteca):
    fotos = tmp_path / "fotos"
    _gravar(fotos / "a.jpg", jpeg(1))
    controle = Controle()
    controle.parar()

    with pytest.raises(Cancelado):
        duplicados.buscar(Pedido(pastas=[fotos], tamanho_minimo=0), biblioteca, controle)

    with closing(manifesto.abrir(biblioteca)) as con:
        assert con.execute("SELECT situacao FROM dup_buscas").fetchall() == [("parada",)]


def test_pedido_invalido_e_recusado(tmp_path):
    with pytest.raises(ValueError):
        Pedido(pastas=[]).validar()
    with pytest.raises(ValueError):
        Pedido(pastas=[tmp_path], tipos=("qualquer",)).validar()
    with pytest.raises(ValueError):
        Pedido(pastas=[tmp_path], inicio=date(2022, 1, 1), fim=date(2021, 1, 1)).validar()


def test_manifesto_do_schema_7_ganha_as_tabelas_dos_duplicados(tmp_path):
    destino = tmp_path / "biblioteca"
    arquivo = manifesto.caminho(destino)
    arquivo.parent.mkdir(parents=True)
    con = sqlite3.connect(arquivo)
    con.executescript(
        "CREATE TABLE meta (chave TEXT PRIMARY KEY, valor TEXT);"
        "INSERT INTO meta VALUES ('versao_schema', '7');"
        "CREATE TABLE biblioteca (sha256 TEXT PRIMARY KEY, caminho TEXT NOT NULL UNIQUE,"
        " pasta TEXT NOT NULL, tamanho INTEGER, tipo TEXT, data TEXT, origem_data TEXT NOT NULL,"
        " fonte TEXT, origem TEXT, planejado_em TEXT, copiado_em TEXT, erro TEXT,"
        " parte INTEGER NOT NULL DEFAULT 1);"
        "INSERT INTO biblioteca (sha256, caminho, pasta, origem_data)"
        " VALUES ('abc', '2020/05 - maio/x.jpg', '2020/05 - maio', 'exif');"
    )
    con.commit()
    con.close()

    con = manifesto.abrir(destino)
    try:
        tabelas = {
            linha[0] for linha in con.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        linhas = con.execute("SELECT sha256, caminho FROM biblioteca").fetchall()
        versao = manifesto.ler_meta(con, "versao_schema")
    finally:
        con.close()
    assert {"dup_impressoes", "dup_buscas", "dup_grupos", "dup_membros"} <= tabelas
    assert linhas == [("abc", "2020/05 - maio/x.jpg")]
    assert versao == str(manifesto.VERSAO_SCHEMA)


def test_subpastas_e_discos_da_arvore(tmp_path):
    for nome in ("fotos", "Antigas", "Windows", ".escondida"):
        (tmp_path / nome).mkdir()
    (tmp_path / "solta.jpg").write_bytes(b"x")

    assert [p.name for p in duplicados.subpastas(tmp_path)] == ["Antigas", "fotos"]
    assert duplicados.subpastas(tmp_path / "nao-existe") == []
    assert duplicados.discos()


# ---------- vários núcleos (F-12) ----------


def _potencia(tmp_path: Path, nivel=nucleos.EXTRA) -> nucleos.Potencia:
    return nucleos.Potencia(nivel, nucleos=5, arquivo=tmp_path / "v.json", medir=False)


@pytest.fixture
def memoria(monkeypatch):
    """Memória à vontade: o número de processos não depende do computador do teste."""
    monkeypatch.setattr(nucleos, "memoria_livre", lambda: 64 * 1024**3)


def _varias(fotos: Path, quantas: int = 12) -> None:
    for n in range(quantas):
        imagem = _imagem(n)
        _gravar(fotos / "a" / f"IMG_{n}.jpg", _bytes(imagem, quality=95))
        _gravar(fotos / "b" / f"IMG_{n}.jpg", _bytes(imagem, quality=95))
        girada = imagem.transpose(Image.Transpose.ROTATE_270)
        _gravar(fotos / "c" / f"menor_{n}.jpg", _bytes(girada.resize((120, 160)), quality=70))
    _gravar(fotos / "v1.mp4", mp4(1, criado=_MP4_2020))
    _gravar(fotos / "v2.mp4", mp4(1, criado=_MP4_2020))
    _gravar(fotos / "hora.jpg", jpeg(1, data="2020:05:01 12:00:00"))
    _gravar(fotos / "hora2.jpg", jpeg(2, data="2020:05:01 12:00:00"))
    _gravar(fotos / "quebrada.jpg", b"\xff\xd8\xff" + b"x" * 500)


def _cache(biblioteca: Path) -> list:
    with closing(manifesto.abrir(biblioteca)) as con:
        return con.execute(
            "SELECT caminho, tamanho, sha256, visual, largura, altura, gps, campos_exif, data"
            " FROM dup_impressoes ORDER BY caminho"
        ).fetchall()


def test_varios_nucleos_dao_os_mesmos_grupos_que_um(tmp_path, memoria):
    fotos = tmp_path / "fotos"
    _varias(fotos)
    um, varios = tmp_path / "um", tmp_path / "varios"
    opcoes = {"tipos": duplicados.TIPOS, "girada": True}

    a = _buscar([fotos], um, **opcoes)
    b = _buscar([fotos], varios, potencia=_potencia(tmp_path), **opcoes)

    assert a.grupos and b.grupos == a.grupos
    assert (b.lidos, b.bytes_lidos, b.sem_data, b.sem_impressao, b.erros) == (
        a.lidos,
        a.bytes_lidos,
        a.sem_data,
        a.sem_impressao,
        a.erros,
    )
    assert _cache(varios) == _cache(um)


def test_parar_com_varios_nucleos_guarda_o_que_foi_lido(tmp_path, biblioteca, memoria):
    fotos = tmp_path / "fotos"
    _varias(fotos)
    controle = Controle()

    def parar(p: duplicados.Progresso) -> None:
        if p.fase == "ler":
            controle.parar()

    pedido = Pedido(pastas=[fotos], tipos=(PARECIDA,), tamanho_minimo=0)
    with pytest.raises(Cancelado):
        duplicados.buscar(pedido, biblioteca, controle, parar, UTC, potencia=_potencia(tmp_path))
    guardados = len(_cache(biblioteca))
    r = duplicados.buscar(pedido, biblioteca, fuso=UTC, potencia=_potencia(tmp_path))

    assert 0 < guardados < r.arquivos
    assert r.lidos == len(_cache(biblioteca)) - guardados  # nada é lido duas vezes
    assert r.grupos


def test_pausa_e_troca_de_nivel_no_meio_da_busca(tmp_path, biblioteca, memoria):
    fotos = tmp_path / "fotos"
    _varias(fotos)
    controle = Controle()
    forca = _potencia(tmp_path, nucleos.NORMAL)
    visto = []

    def andar(p: duplicados.Progresso) -> None:
        if p.fase == "ler" and not visto:
            visto.append(1)
            controle.pausar()
            forca.nivel = nucleos.EXTRA
            threading.Timer(0.5, controle.retomar).start()

    pedido = Pedido(pastas=[fotos], tipos=(PARECIDA,), tamanho_minimo=0, girada=True)
    r = duplicados.buscar(pedido, biblioteca, controle, andar, UTC, potencia=forca)

    assert visto
    assert r.grupos == _buscar([fotos], tmp_path / "um", tipos=(PARECIDA,), girada=True).grupos


def test_a_medida_da_busca_fica_separada_da_do_passo_1():
    assert duplicados.potencia().arquivo != nucleos.arquivo_da_medida()


def _impressoes(quantas: int) -> list:
    """Fotos de mentira, só com impressões: famílias a poucos bits umas das outras."""
    rnd = random.Random(7)
    bases = [[rnd.getrandbits(64) for _ in range(8)] for _ in range(quantas // 4)]
    fotos = []
    for n in range(quantas):
        base = list(rnd.choice(bases))
        giro = rnd.randrange(8)
        base[0], base[giro] = base[giro], base[0]
        for _ in range(rnd.randrange(8)):
            base[0] ^= 1 << rnd.randrange(64)
        visual = "".join(f"{x:016x}" for x in base)
        fotos.append(duplicados._Arquivo(Path(f"{n}.jpg"), "foto", 1, 0, visual=visual))
    return fotos


@pytest.mark.parametrize("girada", [False, True])
def test_comparar_repartido_da_os_mesmos_grupos(tmp_path, memoria, monkeypatch, girada):
    monkeypatch.setattr(duplicados, "MINIMO_PARA_REPARTIR", 10)
    monkeypatch.setattr(duplicados, "FOTOS_POR_PEDACO", 64)
    fotos = _impressoes(1000)
    andamento: list[duplicados.Progresso] = []

    um = duplicados._parecidas(fotos, 12, girada, lambda: None, lambda p: None)
    varios = duplicados._parecidas(
        fotos, 12, girada, lambda: None, andamento.append, forca=_potencia(tmp_path)
    )

    assert um and varios == um
    feitas = [p.feitos for p in andamento]
    assert feitas == sorted(feitas) and feitas[-1] == len(fotos)


@pytest.mark.parametrize("acao", ["parar", "pausar"])
def test_parar_e_pausar_durante_a_comparacao(tmp_path, memoria, monkeypatch, acao):
    monkeypatch.setattr(duplicados, "MINIMO_PARA_REPARTIR", 10)
    monkeypatch.setattr(duplicados, "FOTOS_POR_PEDACO", 50)
    fotos = _impressoes(1000)
    controle = Controle()
    forca = _potencia(tmp_path, nucleos.NORMAL)
    visto = []

    def agir(p: duplicados.Progresso) -> None:
        if p.feitos and not visto:
            visto.append(p.feitos)
            if acao == "parar":
                controle.parar()
            else:
                controle.pausar()
                forca.nivel = nucleos.EXTRA
                threading.Timer(0.5, controle.retomar).start()

    def comparar():
        return duplicados._parecidas(fotos, 12, True, controle.checar, agir, controle, forca)

    if acao == "parar":
        with pytest.raises(Cancelado):
            comparar()
    else:
        assert comparar() == duplicados._parecidas(fotos, 12, True, lambda: None, lambda p: None)
    assert visto and visto[0] < len(fotos)


def test_busca_com_comparacao_repartida(tmp_path, memoria, monkeypatch):
    monkeypatch.setattr(duplicados, "MINIMO_PARA_REPARTIR", 4)
    monkeypatch.setattr(duplicados, "FOTOS_POR_PEDACO", 5)
    fotos = tmp_path / "fotos"
    _varias(fotos)
    opcoes = {"tipos": (PARECIDA,), "girada": True}

    um = _buscar([fotos], tmp_path / "um", **opcoes)
    varios = _buscar([fotos], tmp_path / "varios", potencia=_potencia(tmp_path), **opcoes)

    assert um.grupos and varios.grupos == um.grupos


def test_comparar_nao_usa_o_limite_medido_na_leitura(tmp_path):
    arquivo = tmp_path / "v.json"
    nucleos.guardar_medida(2, {}, arquivo)
    forca = nucleos.Potencia(nucleos.EXTRA, arquivo=arquivo)
    conta = forca.so_processador()

    assert conta.do_nivel() == conta.teto and conta.medicao is None
    forca.nivel = nucleos.NORMAL
    assert conta.nivel == nucleos.NORMAL
