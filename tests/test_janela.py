"""Menu clicável (docs/escopo-menu.md): M1 janela base e passo 1, M2 pausar/parar, M3 passo 2,
M4 passos 3 e 4; M5 com o F-03 (docs/escopo-quarentena.md): quarentena e desfazer."""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest
from conftest import criar_zip, jpeg, mp4, takeout_padrao

tk = pytest.importorskip("tkinter")

from backup_fotos import janela  # noqa: E402
from backup_fotos.controle import Controle  # noqa: E402


@pytest.fixture(scope="session")
def _tk():
    """Um Tk só por sessão de testes (como no programa); criar vários seguidos falha às vezes."""
    try:
        r = tk.Tk()
    except tk.TclError as e:  # sem tela (ex.: servidor sem interface)
        pytest.skip(f"Tk indisponível: {e}")
    r.withdraw()
    yield r
    r.destroy()


@pytest.fixture(autouse=True)
def _biblioteca_padrao_de_teste(tmp_path, monkeypatch):
    """A janela abre com a biblioteca padrão: nos testes, ela fica na pasta do teste (nunca lê
    nem migra o manifesto da biblioteca de verdade do usuário)."""
    monkeypatch.setattr(janela.inventario, "DESTINO_PADRAO", tmp_path / "biblioteca-padrao")
    # e o registro dos repetidos sem biblioteca também (é a pasta do usuário de verdade)
    monkeypatch.setattr(janela.duplicados, "PASTA_SEM_BIBLIOTECA", tmp_path / "usuario")
    # a medida de velocidade deste computador não é lida nem gravada pelos testes
    monkeypatch.setattr(janela.nucleos, "arquivo_da_medida", lambda: tmp_path / "velocidade.json")


@pytest.fixture(autouse=True)
def _sem_janela_de_discos(monkeypatch):
    """A janela "Onde salvar" espera uma pessoa (é modal): nos testes, quem responde é `j.confirmar`
    (o mesmo texto) e a biblioteca fica onde a pessoa já tinha escolhido."""

    def escolher_onde(self, destino, estimativa):
        texto = self._texto_da_extracao(destino, estimativa)
        return destino if self.confirmar("Conferir e extrair", texto) else None

    monkeypatch.setattr(janela.Janela, "escolher_onde", escolher_onde)


@pytest.fixture
def raiz(_tk):
    janela_de_teste = tk.Toplevel(_tk)
    janela_de_teste.withdraw()
    yield janela_de_teste
    janela_de_teste.destroy()


def _esperar(j: janela.Janela, raiz, limite: float = 20.0) -> None:
    fim = time.monotonic() + limite
    while j.trabalho is not None:
        assert time.monotonic() < fim, "a verificação não terminou"
        raiz.update()
        time.sleep(0.01)


def _texto(j: janela.Janela) -> str:
    return j.log.get("1.0", "end")


def test_so_os_2_passos_aparecem(raiz, tmp_path):
    j = janela.Janela(raiz, config=tmp_path / "janela.json")
    assert [chave for chave, _, _ in janela.PASSOS] == ["extrair", "relatorio"]
    for chave in ("extrair", "relatorio", "rearrumar", "medir"):
        assert not j.botoes[chave].instate(["disabled"])


def _pronta(raiz, pastas, tmp_path, arquivos=None):
    """Janela com um zip sintético (a mesma foto no ano e num álbum) e as pastas escolhidas."""
    zips, destino = pastas
    ano, album = "Takeout/Google Fotos/Fotos de 2019/", "Takeout/Google Fotos/Viagem/"
    foto = jpeg(1, data="2019:09:22 15:48:49")
    criar_zip(zips / "takeout.zip", arquivos or {ano + "A.jpg": foto, album + "A.jpg": foto})
    j = janela.Janela(raiz, config=tmp_path / "janela.json")
    j.var_zips.set(str(zips))
    j.var_destino.set(str(destino))
    return j, destino


def test_conferir_e_extrair_e_ver_o_relatorio(raiz, pastas, tmp_path):
    j, destino = _pronta(raiz, pastas, tmp_path)
    assert "Nada conferido ainda" in j.var_estado.get()
    perguntas = []
    j.confirmar = lambda titulo, texto: perguntas.append(texto) or True
    abertos = []
    j.abrir_relatorio = abertos.append

    j.botoes["extrair"].invoke()  # quanto falta, confirmação e extração
    _esperar(j, raiz, 60)

    assert len(perguntas) == 1
    assert "Conferir e gravar até 1 fotos e vídeos" in perguntas[0]
    assert j.var_status.get() == "Conferência concluída."
    assert "todos os zips estão íntegros" in _texto(j)
    assert "novos, postos nas pastas de ano e mês: 1" in _texto(j)
    assert "repetidos (guardados uma vez só): 1" in _texto(j)
    assert "a conta fecha: 2 arquivos" in _texto(j)
    copia = destino / "2019" / "09 - setembro" / "22-09-2019 15h48m49 - A.jpg"
    assert copia.is_file()
    assert "1 fotos e vídeos na biblioteca" in j.var_estado.get()
    assert "Próximo passo: 2." in j.var_estado.get()
    assert j.potencia is None and not j.botoes["extrair"].instate(["disabled"])
    config = tmp_path / "janela.json"
    assert json.loads(config.read_text("utf-8"))["pasta_zips"] == str(pastas[0])

    j.botoes["relatorio"].invoke()

    assert abertos == [destino / ".backup-fotos" / "relatorio.html"]
    assert "a conta: 2 arquivos = 1 copiado + 1 duplicata" in _texto(j)
    assert j.var_status.get() == "Relatório aberto no navegador."

    # de novo: nada falta gravar, então não pergunta
    j.botoes["extrair"].invoke()
    _esperar(j, raiz, 60)
    assert len(perguntas) == 1
    assert "já estavam na biblioteca (não mudam de lugar): 1" in _texto(j)

    # ao abrir de novo, a janela lembra as pastas e mostra a última leitura
    j2 = janela.Janela(raiz, config=config)
    assert j2.var_zips.get() == str(pastas[0])
    assert "todos os zips estão íntegros" in _texto(j2)
    assert "a conta fecha: 2 arquivos" in _texto(j2)


def test_cancelado_na_confirmacao_nao_grava(raiz, pastas, tmp_path):
    j, destino = _pronta(raiz, pastas, tmp_path)
    j.confirmar = lambda titulo, texto: False

    j.botoes["extrair"].invoke()
    _esperar(j, raiz)

    assert j.var_status.get() == "Cancelado: nada foi gravado."
    assert not destino.exists() or not list(destino.rglob("*.jpg"))


def test_disco_cheio_pergunta_onde_continuar_e_segue(raiz, pastas, tmp_path, monkeypatch):
    j, destino = _pronta(raiz, pastas, tmp_path)
    cheio = [True]
    livre = janela.extracao.livre
    monkeypatch.setattr(janela.extracao, "livre", lambda p: 0 if cheio[0] else livre(p))
    perguntas, avisos = [], []
    j.confirmar = lambda titulo, texto: perguntas.append(texto) or True

    def outro_disco(falta):  # a pessoa liberou espaço e escolheu "continuar aqui"
        avisos.append(falta)
        cheio[0] = False
        return falta.raiz

    j.perguntar_outro_disco = outro_disco

    j.botoes["extrair"].invoke()
    _esperar(j, raiz, 60)

    assert "não cabe tudo" in perguntas[0]
    assert len(avisos) == 1 and avisos[0].parte == 1 and avisos[0].raiz == destino
    assert j.var_status.get() == "Conferência concluída."
    assert len(list(destino.rglob("*.jpg"))) == 1


def test_parte_desligada_vira_aviso_com_continuar(raiz, tmp_path):
    j = janela.Janela(raiz, config=tmp_path / "janela.json")
    faltando = [
        janela.partes.Parte(2, "abc", "E:\\Fotos organizadas", "Fotos organizadas", "Seagate")
    ]

    j._avisar_parte_desligada(faltando)

    assert "parte 2" in j.var_status.get() and "Seagate" in j.var_status.get()
    assert j.botao_pausar.cget("text") == "Continuar"


def test_janela_onde_salvar_lista_os_discos_e_devolve_a_pasta(_tk, tmp_path):
    from backup_fotos import janela_discos, partes

    gib = 1024**3
    discos = [
        partes.Disco(tmp_path / "C", "Windows", 500 * gib, 300 * gib),
        partes.Disco(tmp_path / "E", "Seagate", 2000 * gib, 3 * gib, "removível (USB)"),
    ]
    j = janela_discos.JanelaDiscos(
        _tk,
        titulo="Onde salvar",
        texto="Precisa de 100 GiB",
        necessario=100 * gib,
        discos=discos,
        preferida=tmp_path / "C" / "Minhas fotos",
    )
    try:
        linhas = [j.lista.item(i, "values") for i in j.lista.get_children()]
        assert [linha[3] for linha in linhas] == ["cabe tudo", "cabe parte"]
        assert j.var_pasta.get() == str(tmp_path / "C" / "Minhas fotos")  # a que já era a dela
        j.lista.selection_set("1")  # outro disco: sugere a pasta padrão dele
        j.update()
        assert j.var_pasta.get() == str(tmp_path / "E" / partes.PASTA_SUGERIDA)
        j.usar()
        assert j.resultado == tmp_path / "E" / partes.PASTA_SUGERIDA
    except BaseException:
        j.destroy()
        raise


def test_janela_onde_salvar_parar_aqui_devolve_nada(_tk, tmp_path):
    from backup_fotos import janela_discos, partes

    j = janela_discos.JanelaDiscos(
        _tk,
        titulo="Disco cheio",
        texto="encheu",
        necessario=1,
        discos=[partes.Disco(tmp_path / "C", "", 10, 5)],
        atual=tmp_path / "C" / "Fotos",
        permitir_mesma=True,
    )
    j.parar()
    assert j.resultado is None


def test_relatorio_sem_leitura_avisa(raiz, tmp_path):
    j = janela.Janela(raiz, config=tmp_path / "janela.json")
    j.var_destino.set(str(tmp_path / "bib"))

    j.botoes["relatorio"].invoke()

    assert j.trabalho is None
    assert "passo 1" in j.var_status.get()


def test_pasta_dos_zips_faltando_avisa_sem_rodar(raiz, tmp_path):
    j = janela.Janela(raiz, config=tmp_path / "janela.json")
    j.var_zips.set(str(tmp_path / "nao-existe"))

    j.botoes["extrair"].invoke()

    assert j.trabalho is None
    assert "Escolha a pasta" in j.var_status.get()


def test_medir_de_novo_apaga_as_duas_medidas(raiz, tmp_path):
    medidas = [tmp_path / "velocidade.json", tmp_path / "velocidade-duplicados.json"]
    for medida in medidas:
        medida.write_text("{}", "utf-8")
    j = janela.Janela(raiz, config=tmp_path / "janela.json")

    j.botoes["medir"].invoke()

    assert not any(m.exists() for m in medidas)
    assert "Medida apagada" in j.var_status.get()


def test_texto_estado_sem_verificacao():
    assert janela.texto_estado(None).startswith("Nada conferido ainda")


def _controle_pausado():
    controle = Controle()
    controle.pausar()
    return controle


def test_pausar_e_parar_so_com_trabalho_rodando(raiz, tmp_path):
    j = janela.Janela(raiz, config=tmp_path / "janela.json")
    assert j.botao_pausar.instate(["disabled"])
    assert j.botao_parar.instate(["disabled"])


def test_continuar_pelo_botao(raiz, pastas, tmp_path, monkeypatch):
    zips, destino = pastas
    criar_zip(zips / "takeout.zip", takeout_padrao())
    monkeypatch.setattr(janela, "Controle", _controle_pausado)  # começa pausado: dá tempo de ver
    j = janela.Janela(raiz, config=tmp_path / "janela.json")
    j.var_zips.set(str(zips))
    j.var_destino.set(str(destino))

    j.confirmar = lambda titulo, texto: True

    j.botoes["extrair"].invoke()  # a estimativa; a extração começa depois, também pausada
    fim = time.monotonic() + 30
    while j.tarefa is None or j.tarefa.nome != "conferência":
        assert time.monotonic() < fim
        raiz.update()
        time.sleep(0.01)
    assert j._trabalhando()
    assert not j.botao_pausar.instate(["disabled"])
    assert j.botoes["extrair"].instate(["disabled"])

    j.botao_pausar.invoke()  # está pausado: o botão continua
    _esperar(j, raiz, 60)

    assert "todos os zips estão íntegros" in _texto(j)
    assert j.barra["value"] == 1000
    assert j.botao_pausar.instate(["disabled"])
    assert j.botao_pausar.cget("text") == "Pausar"


def test_parar_pelo_botao_durante_a_pausa(raiz, pastas, tmp_path, monkeypatch):
    zips, destino = pastas
    criar_zip(zips / "takeout.zip", takeout_padrao())
    monkeypatch.setattr(janela, "Controle", _controle_pausado)
    j = janela.Janela(raiz, config=tmp_path / "janela.json")
    j.var_zips.set(str(zips))
    j.var_destino.set(str(destino))

    j.confirmar = lambda titulo, texto: True

    j.botoes["extrair"].invoke()
    fim = time.monotonic() + 30
    while j.tarefa is None or j.tarefa.nome != "conferência":
        assert time.monotonic() < fim
        raiz.update()
        time.sleep(0.01)
    j.botao_parar.invoke()
    _esperar(j, raiz, 60)

    assert "Parado." in _texto(j)
    assert j.var_status.get() == "Conferência parada."
    assert not j.botoes["extrair"].instate(["disabled"])
    assert j.botao_parar.instate(["disabled"])


def _progresso(feitos, total, lidos, itens=10):
    return janela.inventario.Progresso(
        1, 2, "a.zip", 3, itens, bytes_feitos=feitos, bytes_total=total, bytes_lidos=lidos
    )


def test_texto_restante():
    # metade feita em 10 min de trabalho: faltam cerca de 10 min
    assert janela.texto_restante(_progresso(500, 1000, 500), 600) == "50% · faltam cerca de 10 min"
    assert janela.texto_restante(_progresso(250, 1000, 250), 3600).endswith("cerca de 3 h 00 min")
    assert "calculando" in janela.texto_restante(_progresso(10, 1000, 10), 1)
    assert "calculando" in janela.texto_restante(_progresso(500, 1000, 0), 60)  # só reaproveitado
    assert janela.texto_restante(_progresso(1000, 1000, 1000), 60) == "100%"
    assert janela.texto_restante(_progresso(0, 0, 0), 60) == "Listando pastas soltas..."


def test_texto_andamento():
    p = janela.inventario.Progresso(2, 5, "parte-002.zip", 1200, 5000)
    assert janela.texto_andamento(p) == "Verificando 2 de 5: parte-002.zip (arquivo 1.200 de 5.000)"
    assert janela.texto_andamento(p, "Conferindo").startswith("Conferindo 2 de 5")


def test_quarentena_e_desfazer_pela_janela(raiz, base_curta, quarentena_de_teste, tmp_path):
    """F-03: depois da cópia, pergunta da quarentena ("Não" como padrão); desfazer pela lista."""
    zips, destino = base_curta / "zips", base_curta / "biblioteca"
    foto = jpeg(1, data="2019:09:22 15:48:49")
    criar_zip(zips / "takeout.zip", {"Takeout/Google Fotos/Fotos de 2019/A.jpg": foto})
    solta = zips / "solta"
    solta.mkdir()
    (solta / "A.jpg").write_bytes(foto)  # já veio no zip: duplicata
    (solta / "B.jpg").write_bytes(jpeg(2))

    j = janela.Janela(raiz, config=tmp_path / "janela.json")
    j.var_zips.set(str(zips))
    j.var_destino.set(str(destino))
    perguntas = []

    def responder(sim):
        def confirmar(titulo, texto, padrao_nao=False):
            perguntas.append((titulo, padrao_nao))
            return sim

        return confirmar

    # 1ª vez: extrai e responde "Não" à quarentena: nada sai do lugar
    respostas = iter([True, False])
    j.confirmar = lambda titulo, texto, padrao_nao=False: (
        perguntas.append((titulo, padrao_nao)) or next(respostas)
    )
    j.botoes["extrair"].invoke()  # estimativa, confirmação, extração, pergunta
    _esperar(j, raiz, 60)

    assert perguntas == [("Conferir e extrair", False), ("Mandar para a quarentena", True)]
    assert "Nada foi para a quarentena" in j.var_status.get()
    assert (solta / "A.jpg").is_file() and (solta / "B.jpg").is_file()
    assert not quarentena_de_teste.exists()

    # 2ª vez: nada a gravar, pergunta de novo da quarentena e responde "Sim"
    j.confirmar = responder(True)
    j.botoes["extrair"].invoke()
    _esperar(j, raiz, 60)

    assert perguntas[-1] == ("Mandar para a quarentena", True)
    assert j.var_status.get() == "Quarentena concluída."
    assert not (solta / "A.jpg").exists() and not (solta / "B.jpg").exists()
    assert sorted(p.name for p in quarentena_de_teste.rglob("*.jpg")) == ["A.jpg", "B.jpg"]
    assert (zips / "takeout.zip").is_file()
    assert "saíram do lugar" in _texto(j)
    (linha,) = j.lista_operacoes.get_children()
    assert j.lista_operacoes.item(linha, "values")[1:] == (
        "2",
        j.lista_operacoes.item(linha, "values")[2],
        "na quarentena: pode desfazer",
    )
    assert "A quarentena ocupa" in j.var_quarentena.get()
    abertas = []
    j.abrir_pasta = abertas.append
    j.botoes["abrir_quarentena"].invoke()
    assert abertas == [quarentena_de_teste]

    # desfazer: sem escolher, só avisa; escolhendo, pergunta e põe de volta
    j.botoes["desfazer"].invoke()
    assert j.trabalho is None
    assert "Escolha na lista" in j.var_status.get()
    j.lista_operacoes.selection_set(linha)
    j.botoes["desfazer"].invoke()
    _esperar(j, raiz)

    assert perguntas[-1] == ("Desfazer", False)
    assert j.var_status.get() == "Restauração concluída."
    assert (solta / "A.jpg").read_bytes() == foto
    assert (solta / "B.jpg").is_file()
    assert "desfeita em" in j.lista_operacoes.item(linha, "values")[3]

    j.lista_operacoes.selection_set(linha)
    j.botoes["desfazer"].invoke()  # já desfeita: só avisa
    assert j.trabalho is None
    assert "já foi desfeita" in j.var_status.get()


def test_sem_pastas_soltas_nao_pergunta_da_quarentena(raiz, pastas, tmp_path):
    j, destino = _pronta(raiz, pastas, tmp_path)
    perguntas = []
    j.confirmar = lambda titulo, texto, padrao_nao=False: perguntas.append(titulo) or True

    j.botoes["extrair"].invoke()
    _esperar(j, raiz, 60)

    assert perguntas == ["Conferir e extrair"]
    assert j.var_status.get() == "Conferência concluída."
    assert "Nenhuma operação ainda" in j.var_quarentena.get()


# ---------- verificar duplicados (F-10, Etapa 4) ----------


def test_selecao_de_pastas():
    s = janela.janela_duplicados.Selecao()
    base, filha, irma = Path("C:/a"), Path("C:/a/b"), Path("C:/a/c")
    s.alternar(filha)
    assert (s.estado(base), s.estado(filha), s.estado(irma)) == ("parcial", "marcada", "vazia")
    s.alternar(base)  # marcar a de cima engole a de baixo
    assert s.marcadas == {base}
    assert s.estado(filha) == "dentro"
    assert not s.alternar(filha)  # já incluída: não desmarca sozinha
    s.alternar(base)
    assert not s.marcadas


def test_busca_de_duplicados_pela_janela(raiz, tmp_path, monkeypatch):
    fotos = tmp_path / "fotos"
    (fotos / "a").mkdir(parents=True)
    (fotos / "b").mkdir()
    (fotos / "a" / "1.jpg").write_bytes(jpeg(1))
    (fotos / "b" / "1.jpg").write_bytes(jpeg(1))
    registro = tmp_path / "usuario"
    monkeypatch.setattr(janela.duplicados, "discos", lambda: [fotos])
    j = janela.Janela(raiz, config=tmp_path / "janela.json")

    j.botoes["duplicados"].invoke()
    busca = j.janela_busca
    busca.withdraw()
    (item,) = busca.arvore.get_children()
    busca.botao_procurar.invoke()  # nada marcado: só avisa
    assert "pelo menos uma pasta" in busca.var_aviso.get()

    busca.abrir(item)
    assert [busca.arvore.item(i, "text") for i in busca.arvore.get_children(item)] == [
        "☐ a",
        "☐ b",
    ]
    busca.alternar(item)
    assert [busca.arvore.item(i, "text") for i in busca.arvore.get_children(item)] == [
        "☑ a",
        "☑ b",
    ]
    busca.var_inicio.set("31/13/2020")
    busca.botao_procurar.invoke()
    assert "Data inválida" in busca.var_aviso.get()
    busca.var_inicio.set("")
    busca.var_tamanho.set("0")

    busca.botao_procurar.invoke()
    assert not busca.winfo_exists()
    _esperar(j, raiz)  # a busca e, em seguida, a revisão

    assert j.var_status.get() == "Revisão concluída."
    assert "idêntico: 1 grupo(s), 2 arquivos" in _texto(j)
    assert (registro / ".backup-fotos" / "manifesto.sqlite").is_file()
    assert not (tmp_path / "biblioteca-padrao").exists()  # a busca não cria biblioteca
    assert not j.botoes["duplicados"].instate(["disabled"])
    assert len(j.janela_revisao.r.grupos) == 1


def test_andamento_da_busca():
    progresso = janela.duplicados.Progresso
    fracao, _, status = janela.andamento_da_busca(progresso("listar", 500, 0, atual="D:\\x"), 1)
    assert fracao is None and "500 fotos" in status
    fracao, restante, status = janela.andamento_da_busca(progresso("ler", 1, 2, 500, 1000), 600)
    assert fracao == 0.5 and restante == "50% · faltam cerca de 10 min"
    assert status.startswith("Lendo 1 de 2")
    assert janela.andamento_da_busca(progresso("comparar", 5, 10), 1)[0] == 0.5


# ---------- revisão dos repetidos (F-10, Etapa 5) ----------


def test_revisar_tirar_continuar_e_desfazer_pela_janela(
    raiz, tmp_path, monkeypatch, quarentena_de_teste
):
    fotos = tmp_path / "fotos"
    for pasta in ("a", "b"):
        (fotos / pasta).mkdir(parents=True)
        (fotos / pasta / "1.jpg").write_bytes(jpeg(1))
        (fotos / pasta / "v.mp4").write_bytes(mp4(1))
    monkeypatch.setattr(janela.duplicados, "discos", lambda: [fotos])
    j = janela.Janela(raiz, config=tmp_path / "janela.json")
    perguntas = []

    def confirmar(titulo, texto, padrao_nao=False):
        perguntas.append((titulo, padrao_nao))
        return True

    j.confirmar = confirmar
    pedido = janela.duplicados.Pedido(pastas=[fotos], tamanho_minimo=0)
    assert j.procurar_duplicados(pedido, None)
    _esperar(j, raiz)  # a busca e a revisão
    tela = j.janela_revisao
    tela.withdraw()
    assert len(tela.lista.get_children()) == 2
    assert len(tela.marcas) == 2
    assert not any(v.get() for v in tela.marcas.values())  # nada escolhido sozinho

    tela.botao_tirar.invoke()  # sem escolha: só avisa
    assert "Nenhuma cópia marcada" in tela.var_recado.get()

    primeira, segunda = tela.grupo.unidades
    tela.marcas[segunda.chave].set(True)
    tela.marcar(segunda)
    assert tela.r.escolhas == {primeira.chave: "sai", segunda.chave: "fica"}
    tela.marcas[segunda.chave].set(False)
    tela.marcar(segunda)  # nenhuma ficaria: recusa e volta a caixa
    assert "Pelo menos uma" in tela.var_recado.get()
    assert tela.marcas[segunda.chave].get()
    tela.limpar_escolha()
    assert tela.r.escolhas == {}
    tela.aceitar_sugestao()
    tela.proximo()
    assert not tela.r.decidido(tela.grupo)
    tela.botao_aceitar.invoke()
    assert all(tela.r.decidido(g) for g in tela.r.grupos)
    tela.abrir = lambda caminho: None
    tela.exportar()
    assert (tmp_path / "usuario" / ".backup-fotos" / "duplicados.html").is_file()
    tela.destroy()

    # continuar depois: as escolhas voltam
    j.botoes["duplicados"].invoke()
    j.janela_busca.withdraw()
    j.janela_busca.botao_continuar.invoke()
    _esperar(j, raiz)
    tela = j.janela_revisao
    tela.withdraw()
    assert all(tela.r.decidido(g) for g in tela.r.grupos)

    tela.botao_tirar.invoke()
    assert not tela.winfo_exists()
    _esperar(j, raiz)  # simulação, pergunta e quarentena
    assert perguntas == [("Mandar para a quarentena", True)]
    assert len(list(fotos.rglob("*.jpg"))) == 1 and len(list(fotos.rglob("*.mp4"))) == 1

    (linha,) = j.lista_operacoes.get_children()  # sem biblioteca, a operação aparece na lista
    j.lista_operacoes.selection_set(linha)
    j.botoes["desfazer"].invoke()
    _esperar(j, raiz)  # simulação, pergunta e restauração
    assert perguntas[-1][0] == "Desfazer"
    assert len(list(fotos.rglob("*.jpg"))) == 2 and len(list(fotos.rglob("*.mp4"))) == 2


def test_miniatura_e_detalhes(tmp_path):
    foto = tmp_path / "a.jpg"
    foto.write_bytes(jpeg(1, tamanho=(800, 600)))
    assert janela.janela_revisao.miniatura(foto).size == (220, 165)
    (tmp_path / "ruim.jpg").write_bytes(b"nao e imagem")
    assert janela.janela_revisao.miniatura(tmp_path / "ruim.jpg") is None


# ---------- potência (F-12) ----------


def test_potencia_e_lembrada_e_trocada_no_meio(raiz, tmp_path, monkeypatch):
    config = tmp_path / "janela.json"
    j = janela.Janela(raiz, config=config)
    assert j.var_potencia.get() == "Normal"

    j.var_potencia.set("Extra forte")
    assert json.loads(config.read_text(encoding="utf-8"))["potencia"] == "extra"
    assert janela.Janela(raiz, config=config).var_potencia.get() == "Extra forte"

    usadas = []

    def buscar(pedido, biblioteca, **opcoes):
        usadas.append(opcoes["potencia"])
        fim = time.monotonic() + 10
        while opcoes["potencia"].nivel != "forte" and time.monotonic() < fim:
            time.sleep(0.01)
        return janela.duplicados.Resultado(1, pedido)

    monkeypatch.setattr(janela.duplicados, "buscar", buscar)
    j.procurar_duplicados(janela.duplicados.Pedido(pastas=[tmp_path]), None)
    assert j.potencia.nivel == "extra"
    assert j.potencia.arquivo.name == "velocidade-duplicados.json"
    j.var_potencia.set("Forte")  # troca com a busca rodando
    _esperar(j, raiz)

    assert usadas[0].nivel == "forte" and j.potencia is None


def test_aviso_de_demora_so_na_solta_com_girada(raiz, tmp_path, monkeypatch):
    monkeypatch.setattr(janela.duplicados, "discos", lambda: [tmp_path])
    j = janela.Janela(raiz, config=tmp_path / "janela.json")
    j.botoes["duplicados"].invoke()
    busca = j.janela_busca
    busca.withdraw()

    busca.var_tipos["parecida"].set(True)
    busca.var_girada.set(True)
    assert busca.var_demora.get() == ""
    busca.var_rigor.set("Solta")
    assert "pode demorar" in busca.var_demora.get()
    busca.var_girada.set(False)
    assert busca.var_demora.get() == ""
    busca.destroy()


def test_linha_de_uso():
    gib = 1024**3
    texto = janela.texto_uso(8, 16, gib, 5 * gib, 16 * gib)
    assert texto.startswith("Trabalhando com 8 processos (16 núcleos) · memória do programa: ")
    assert "livre no computador: " in texto and "testando" not in texto
    medindo = janela.texto_uso(0, 16, None, None, None, medindo=2)
    assert medindo == "Trabalhando com 1 processo (16 núcleos) · testando a velocidade com 2"


def test_linha_de_uso_diz_quando_o_disco_limita(tmp_path):
    forca = janela.nucleos.Potencia("extra", nucleos=16, arquivo=tmp_path / "v.json", medir=False)
    assert forca.limite_do_disco() is None  # nada medido
    forca.util = 2
    assert forca.limite_do_disco() == 2
    texto = janela.texto_uso(2, 16, None, None, None, limite_do_disco=2)
    assert texto.endswith("este disco não rende com mais de 2")


def test_abrir_a_biblioteca_funciona_mesmo_com_trabalho_rodando(raiz, tmp_path):
    j = janela.Janela(raiz, config=tmp_path / "janela.json")
    abertas = []
    j.abrir_pasta = abertas.append
    biblioteca = tmp_path / "biblioteca"
    j.var_destino.set(str(biblioteca))

    j.botao_ver_biblioteca.invoke()
    assert abertas == [] and "ainda não existe" in j.var_status.get()

    biblioteca.mkdir()
    j._ocupado(True)
    j.botao_ver_biblioteca.invoke()
    assert abertas == [biblioteca]
    assert not j.botao_ver_quarentena.instate(["disabled"])
