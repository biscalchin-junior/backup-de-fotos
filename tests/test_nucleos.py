"""Vários núcleos (F-04): N processos dão o mesmo que 1, com troca de nível, pausa e parada."""

import sqlite3
import sys
import threading
from pathlib import Path

import pytest
from conftest import criar_zip, jpeg, mp4, png

from backup_fotos import extracao, inventario, manifesto, nucleos
from backup_fotos.controle import Cancelado, Controle

ANO = "Takeout/Google Fotos/Fotos de 2019/"
ALBUM = "Takeout/Google Fotos/Viagem/"


@pytest.fixture(autouse=True)
def maquina(monkeypatch):
    """Memória à vontade: o número de processos não depende do computador do teste."""
    monkeypatch.setattr(nucleos, "memoria_livre", lambda: 64 * 1024**3)


def potencia(tmp_path: Path, nivel=nucleos.EXTRA, quantos=5) -> nucleos.Potencia:
    return nucleos.Potencia(nivel, nucleos=quantos, arquivo=tmp_path / "v.json", medir=False)


def _entradas(zips: Path, soltas: Path) -> None:
    cortada = jpeg(9, (320, 240))
    arquivos = {f"{ANO}IMG_{n}.jpg": jpeg(n, data="2019:09:22 15:48:49") for n in range(12)}
    arquivos |= {ALBUM + n.rsplit("/", 1)[1]: d for n, d in arquivos.items()}  # idênticas
    arquivos |= {
        ANO + "IMG_0.jpg.supplemental-metadata.json": b'{"photoTakenTime":{"timestamp":"1"}}',
        ANO + "VID.mp4": mp4(1),
        ANO + "SEM_EXTENSAO": png(3),
        ANO + "CORTADA.jpg": cortada[: len(cortada) // 2],
        ANO + "leia-me.txt": b"texto",
    }
    criar_zip(zips / "takeout-001.zip", arquivos)
    criar_zip(zips / "takeout-002.zip", {ANO + "OUTRA.jpg": jpeg(50), ANO + "R.jpg": jpeg(1)})
    ruim = zips / "takeout-003.zip"
    criar_zip(ruim, {ANO + "CRC.jpg": jpeg(60)}, metodo=0)
    dados = bytearray(ruim.read_bytes())
    dados[dados.index(b"\xff\xd8\xff") + 40] ^= 0xFF
    ruim.write_bytes(dados)
    soltas.mkdir()
    for nome, conteudo in {"a.jpg": jpeg(70), "b.jpg": jpeg(70), "c.jpg": jpeg(2)}.items():
        (soltas / nome).write_bytes(conteudo)


def _manifesto(destino: Path) -> dict[str, list]:
    """O manifesto sem o que muda de uma execução para outra (horas)."""
    consultas = {
        "arquivos": "SELECT * FROM arquivos ORDER BY id",
        "conteudos": "SELECT sha256, validacao, motivo, testado_com, data_conteudo,"
        " origem_conteudo FROM conteudos ORDER BY sha256",
        "biblioteca": "SELECT sha256, caminho, tamanho, data, origem_data, fonte, origem,"
        " copiado_em IS NOT NULL, erro FROM biblioteca ORDER BY sha256",
        "fontes": "SELECT id, caminho, tipo, situacao, repetido_de, arquivos, corrompidos, bytes,"
        " erro FROM fontes ORDER BY id",
    }
    con = sqlite3.connect(manifesto.caminho(destino))
    try:
        return {nome: con.execute(sql).fetchall() for nome, sql in consultas.items()}
    finally:
        con.close()


def _arquivos(destino: Path) -> dict[str, bytes]:
    return {
        p.relative_to(destino).as_posix(): p.read_bytes()
        for p in destino.rglob("*")
        if p.is_file() and manifesto.PASTA not in p.relative_to(destino).parts
    }


def _contas(r: extracao.Resultado) -> tuple:
    return r.lidos, r.bytes_lidos, r.gravados, r.identicos, r.corrompidos, r.colocados, r.falhas


def test_varios_nucleos_dao_o_mesmo_manifesto_que_um(tmp_path):
    zips, soltas = tmp_path / "zips", tmp_path / "soltas"
    _entradas(zips, soltas)
    um, varios = tmp_path / "um", tmp_path / "varios"
    progresso: list[inventario.Progresso] = []

    a = extracao.extrair(zips, um, [soltas])
    b = extracao.extrair(
        zips, varios, [soltas], potencia=potencia(tmp_path), ao_progredir=progresso.append
    )

    assert _manifesto(varios) == _manifesto(um)
    assert _arquivos(varios) == _arquivos(um)
    assert _contas(b) == _contas(a)
    assert b.conferencia.conta_fecha
    assert not list(varios.rglob("*.parcial"))
    assert progresso

    # rodar de novo, também em vários núcleos, só relê o que tinha defeito
    de_novo = extracao.extrair(zips, varios, [soltas], potencia=potencia(tmp_path))
    assert (de_novo.gravados, de_novo.lidos) == (0, de_novo.corrompidos)


def test_prioridade_volta_ao_normal_depois(tmp_path):
    criar_zip(tmp_path / "zips" / "a.zip", {ANO + "a.jpg": jpeg(1)})
    antes = nucleos.prioridade_atual()
    durante = []

    extracao.extrair(
        tmp_path / "zips",
        tmp_path / "bib",
        potencia=potencia(tmp_path),
        ao_progredir=lambda p: durante.append(nucleos.prioridade_atual()),
    )

    assert nucleos.prioridade_atual() == antes
    if antes is not None:
        assert durante[0] == 0x4000


def test_parar_e_continuar_com_varios_nucleos(tmp_path, monkeypatch):
    monkeypatch.setattr(inventario.Medidor, "INTERVALO", 0)  # avisa a cada arquivo
    zips, soltas = tmp_path / "zips", tmp_path / "soltas"
    _entradas(zips, soltas)
    destino, um = tmp_path / "bib", tmp_path / "um"
    controle = Controle()

    def parar_no_meio(p: inventario.Progresso) -> None:
        if p.feitos >= 3:
            controle.parar()

    with pytest.raises(Cancelado):
        extracao.extrair(
            zips,
            destino,
            [soltas],
            cancelar=controle,
            ao_progredir=parar_no_meio,
            potencia=potencia(tmp_path),
        )
    assert not list(destino.rglob("*.parcial"))

    extracao.extrair(zips, destino, [soltas], potencia=potencia(tmp_path))
    extracao.extrair(zips, um, [soltas])
    assert _arquivos(destino) == _arquivos(um)


def test_pausa_segura_o_trabalho_e_a_troca_de_nivel_no_meio_termina(tmp_path):
    zips, soltas = tmp_path / "zips", tmp_path / "soltas"
    _entradas(zips, soltas)
    controle = Controle()
    forca = potencia(tmp_path, nucleos.NORMAL)
    visto = []

    def andar(p: inventario.Progresso) -> None:
        if not visto:
            visto.append(1)
            controle.pausar()
            forca.nivel = nucleos.EXTRA
            threading.Timer(0.5, controle.retomar).start()

    r = extracao.extrair(
        zips, tmp_path / "bib", [soltas], cancelar=controle, ao_progredir=andar, potencia=forca
    )

    assert r.conferencia.conta_fecha and not r.falhas


def test_disco_cheio_com_varios_nucleos_pausa_e_termina(tmp_path, monkeypatch):
    zips = tmp_path / "zips"
    fotos = {f"{ANO}IMG_{n}.jpg": jpeg(n) for n in range(8)}
    criar_zip(zips / "a.zip", fotos)
    liberado = {"sim": False}
    area = tmp_path / "bib" / manifesto.PASTA / extracao.AREA

    def livre(caminho):
        cheio = not liberado["sim"] and len([p for p in area.glob("*/*") if p.is_file()]) >= 2
        return 1024 if cheio else 10 * 1024**4

    monkeypatch.setattr(extracao, "livre", livre)
    controle = Controle()
    avisos = []

    def ao_encher(falta):
        avisos.append(falta)
        liberado["sim"] = True
        controle.retomar()

    r = extracao.extrair(
        zips, tmp_path / "bib", cancelar=controle, ao_encher=ao_encher, potencia=potencia(tmp_path)
    )

    assert len(avisos) == 1 and r.gravados == 8 and r.colocados == 8


def test_niveis_nunca_usam_todos_os_nucleos(tmp_path):
    p = potencia(tmp_path, quantos=8)
    assert [p.do_nivel(n) for n in nucleos.NIVEIS] == [4, 6, 7]
    assert [potencia(tmp_path, quantos=2).do_nivel(n) for n in nucleos.NIVEIS] == [1, 1, 1]
    assert [potencia(tmp_path, quantos=1).do_nivel(n) for n in nucleos.NIVEIS] == [1, 1, 1]
    p.util = 3  # o teste de velocidade limita todos os níveis
    assert [p.do_nivel(n) for n in nucleos.NIVEIS] == [3, 3, 3]
    with pytest.raises(ValueError):
        p.nivel = "turbo"


def test_memoria_livre_limita(tmp_path, monkeypatch):
    p = potencia(tmp_path, quantos=16)
    um = nucleos.MEMORIA_POR_PROCESSO
    monkeypatch.setattr(nucleos, "memoria_livre", lambda: nucleos.RESERVA_DE_MEMORIA + 2 * um)
    assert p.processos() == 2
    assert p.processos(em_uso=3) == 5
    monkeypatch.setattr(nucleos, "memoria_livre", lambda: 0)
    assert p.processos() == 1


def test_teste_de_velocidade_acha_o_maximo_util_e_guarda(tmp_path, monkeypatch):
    monkeypatch.setattr(nucleos, "nucleos_da_maquina", lambda: 12)
    arquivo = tmp_path / "v.json"
    p = nucleos.Potencia(nucleos.EXTRA, nucleos=12, arquivo=arquivo)
    p.medicao = nucleos.Medicao(p.teto, segundos=1, bytes_minimos=1)
    velocidade = {1: 400, 2: 780, 4: 1400, 6: 1420, 8: 1430, 10: 1430, 11: 1430}
    usados = []
    while p.medicao:
        n = p.processos()
        usados.append(n)
        p.andar(1.0, velocidade[n] * 10**6)

    assert usados == [1, 2, 4, 6, 8]  # duas subidas sem ganho: para
    assert p.util == 4
    guardado = nucleos.Potencia(arquivo=arquivo)
    assert guardado.util == 4 and guardado.medicao is None
    nucleos.apagar_medida(arquivo)
    assert not arquivo.exists()


def test_medida_de_outro_processador_nao_vale(tmp_path, monkeypatch):
    arquivo = tmp_path / "v.json"
    monkeypatch.setattr(nucleos, "nucleos_da_maquina", lambda: 8)
    nucleos.guardar_medida(5, {5: 1e9}, arquivo)
    assert nucleos.ler_medida(arquivo) == 5
    assert nucleos.Potencia(arquivo=arquivo).medicao is None
    monkeypatch.setattr(nucleos, "nucleos_da_maquina", lambda: 4)
    assert nucleos.ler_medida(arquivo) is None


def _dobro(n):
    import os

    if n == 3:
        os._exit(1)  # um arquivo que derruba o processo
    return n * 2


def test_processo_que_cai_nao_derruba_o_passo(tmp_path):
    feitos, quedas = {}, []
    with nucleos.Equipe(potencia(tmp_path)) as equipe:
        equipe.executar(
            range(8),
            _dobro,
            lambda t, em_voo: (t,),
            lambda t, r: feitos.setdefault(t, r) is not None,
            quedas.append,
        )
    assert quedas == [3]
    assert feitos == {n: n * 2 for n in range(8) if n != 3}


def test_conta_quem_esta_trabalhando_e_a_memoria(tmp_path):
    forca = potencia(tmp_path)
    vistos = []

    def aplicar(tarefa, resultado) -> bool:
        vistos.append((forca.trabalhando, nucleos.memoria_do_programa()))
        return True

    with nucleos.Equipe(forca.so_processador()) as equipe:
        equipe.executar(range(4, 12), _dobro, lambda t, em_voo: (t,), aplicar, lambda t: None)

    assert max(n for n, _ in vistos) >= 1 and forca.trabalhando == 0
    if sys.platform == "win32":
        assert all(memoria > 1024**2 for _, memoria in vistos)
