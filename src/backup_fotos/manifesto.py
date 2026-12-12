"""Manifesto local (SQLite) guardado junto da biblioteca organizada.

Regra 5 do roteiro (docs/roteiro-mvp.md): o progresso fica aqui, para a execução ser retomável e
idempotente. Nada sai do computador.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

VERSAO_SCHEMA = 12
PASTA = ".backup-fotos"
ARQUIVO = "manifesto.sqlite"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    chave TEXT PRIMARY KEY,
    valor TEXT
);

-- Cada zip ou pasta solta lida. tipo: zip_takeout | zip_album | zip | pasta.
-- situacao: integro | com_erros | ilegivel | repetido | listada | NULL (verificação interrompida).
CREATE TABLE IF NOT EXISTS fontes (
    id INTEGER PRIMARY KEY,
    caminho TEXT NOT NULL UNIQUE,
    tipo TEXT NOT NULL,
    ordem INTEGER,
    tamanho INTEGER,
    mtime_ns INTEGER,
    impressao TEXT,
    situacao TEXT,
    repetido_de INTEGER REFERENCES fontes(id),
    arquivos INTEGER,
    corrompidos INTEGER,
    bytes INTEGER,
    erro TEXT,
    verificado_em TEXT,
    rodada TEXT
);

-- Cada arquivo dentro de um zip ou de uma pasta solta.
-- integridade: ok | corrompido | erro_leitura | NULL (pasta solta: conteúdo ainda não testado).
-- Etapa 2 (casamento.py), schema 2: tipo foto | video | json | json_album | outro | NULL (não
-- classificado); formato (jpeg, heic, mp4...); json_id = JSON de metadados da foto ou vídeo;
-- casamento = regra que achou esse JSON (nome | numerado | editado | mesmo_nome | mesmo_conteudo).
CREATE TABLE IF NOT EXISTS arquivos (
    id INTEGER PRIMARY KEY,
    fonte_id INTEGER NOT NULL REFERENCES fontes(id) ON DELETE CASCADE,
    caminho TEXT NOT NULL,
    tamanho INTEGER,
    crc INTEGER,
    sha256 TEXT,
    integridade TEXT,
    erro TEXT,
    tipo TEXT,
    formato TEXT,
    json_id INTEGER,
    casamento TEXT,
    mtime_ns INTEGER,
    album TEXT,
    situacao TEXT,
    motivo TEXT,
    duplicata_de INTEGER,
    data_json TEXT
);
CREATE INDEX IF NOT EXISTS arquivos_fonte ON arquivos(fonte_id);

-- Passo 2 (conferencia.py), schema 3. Etapa 3: resultado da validação de cada conteúdo, pelo
-- SHA-256 (a mesma foto em 2 pastas é conferida uma vez só; vale para a próxima rodada).
-- validacao: ok | corrompido | nao_testado; testado_com: estrutura | pillow.
-- Etapa 4, em `arquivos`: situacao = copiar | duplicata | corrompido | ignorado (regra 4 do
-- roteiro; a Etapa 6 troca `copiar` por `copiado`), motivo em português,
-- duplicata_de = a cópia que fica,
-- album = álbum do Google de onde veio a cópia (nome preservado como veio, com `�`).
-- mtime_ns: data de modificação do arquivo de pasta solta (para não ler de novo o que não mudou).
CREATE TABLE IF NOT EXISTS conteudos (
    sha256 TEXT PRIMARY KEY,
    validacao TEXT NOT NULL,
    motivo TEXT,
    testado_com TEXT,
    testado_em TEXT,
    data_conteudo TEXT,
    origem_conteudo TEXT,
    data_lida_em TEXT
);

-- Passo 3 (organizacao.py), schema 4. Etapa 5 (datas.py): em `conteudos`, a data lida de dentro
-- do arquivo (data_conteudo: EXIF em hora local, ou vídeo em UTC com `+00:00`; origem_conteudo =
-- exif | video | NULL; data_lida_em preenchido quando já foi lido, mesmo sem achar data). Em
-- `arquivos`, na linha do JSON: data_json = photoTakenTime em UTC (ISO com `+00:00`), '' quando o
-- JSON não tem data, NULL quando ainda não foi lido.
-- Etapa 6: cada foto ou vídeo da biblioteca organizada, um por conteúdo (SHA-256). caminho é
-- relativo à biblioteca, com `/`. origem_data = exif | json | video | nome | sem_data.
-- copiado_em NULL = planejado e ainda não copiado; erro = por que a última cópia falhou.
-- O plano só é refeito enquanto nada foi copiado; depois disso fica fixo (pastas não renumeram).
-- F-08, schema 7: parte = em qual parte da biblioteca o arquivo está (1 = a primeira, a que tem o
-- manifesto; as outras ficam em outros discos, `docs/escopo-passos.md`).
-- F-10, schema 10: tirada_em = quando a pessoa tirou o arquivo da biblioteca como repetido
-- (`tirar.py`); o passo 1 não o traz de volta e o Desfazer devolve e limpa (NULL = está lá).
CREATE TABLE IF NOT EXISTS biblioteca (
    sha256 TEXT PRIMARY KEY,
    caminho TEXT NOT NULL UNIQUE,
    pasta TEXT NOT NULL,
    tamanho INTEGER,
    tipo TEXT,
    data TEXT,
    origem_data TEXT NOT NULL,
    fonte TEXT,
    origem TEXT,
    planejado_em TEXT,
    copiado_em TEXT,
    erro TEXT,
    parte INTEGER NOT NULL DEFAULT 1,
    tirada_em TEXT
);

-- F-02 M5 (mover.py), schema 5: cada operação que tira arquivos do lugar, base do "desfazer".
-- tipo: mover (originais de pastas soltas, já conferidos na biblioteca, para a quarentena).
-- terminada_em NULL = parada no meio (o que foi feito está nos itens); desfeita_em = desfeita.
-- F-03, schema 6: pasta = nome da pasta da operação dentro de `Quarentena backup-fotos`.
-- F-08, schema 7: tipo rearrumar (a biblioteca antiga trocando de pasta e de nome para Ano/Mês,
-- `rearrumacao.py`; pasta NULL).
-- F-10, schema 10: tipo duplicados (repetidos escolhidos na revisão para a quarentena, `tirar.py`).
CREATE TABLE IF NOT EXISTS operacoes (
    id INTEGER PRIMARY KEY,
    tipo TEXT NOT NULL,
    iniciada_em TEXT NOT NULL,
    terminada_em TEXT,
    desfeita_em TEXT,
    pasta TEXT
);

-- Cada arquivo de uma operação. original = caminho completo de onde saiu; copia = a cópia na
-- biblioteca (relativo, com `/`), conferida pelo SHA-256 antes de o original sair.
-- situacao: enviando (anotado antes de mover) | na_quarentena | restaurado | na_lixeira (só nas
-- operações da M5, antes da quarentena). F-03, schema 6: quarentena = caminho completo do
-- arquivo na quarentena (NULL nas operações da M5).
-- F-08, schema 7, operações `rearrumar`: original = caminho completo antigo, copia = o mesmo,
-- relativo à biblioteca; novo = caminho novo, relativo; situacao: enviando (anotado antes de
-- trocar) | rearrumado | voltando (anotado antes de desfazer) | restaurado.
-- F-10, operações `duplicados`: copia = caminho completo da cópia idêntica que ficou ('' quando a
-- que ficou não é idêntica, como na parecida, ou quando é arquivo de apoio: .json, .AAE).
CREATE TABLE IF NOT EXISTS operacao_itens (
    id INTEGER PRIMARY KEY,
    operacao_id INTEGER NOT NULL REFERENCES operacoes(id),
    original TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    tamanho INTEGER,
    mtime_ns INTEGER,
    copia TEXT NOT NULL,
    situacao TEXT NOT NULL,
    feito_em TEXT,
    restaurado_em TEXT,
    erro TEXT,
    quarentena TEXT,
    novo TEXT
);
CREATE INDEX IF NOT EXISTS operacao_itens_operacao ON operacao_itens(operacao_id);

-- F-10, schema 8 (duplicados.py, `docs/escopo-duplicados.md`): verificar duplicados em pastas
-- escolhidas. Sem biblioteca, as mesmas tabelas ficam no manifesto da pasta do usuário.
-- dup_impressoes: cache do que já foi lido de cada arquivo, válido enquanto tamanho e mtime_ns não
-- mudam (caminho completo). NULL = ainda não lido; '' = lido e não achou (foto que não abre, sem
-- data). visual = 8 impressões de 16 hex (a foto como está, girada 90/180/270 e as 4 espelhadas);
-- data = data de dentro (`datas.para_texto`; vídeo em UTC com `+00:00`); gps = 1/0;
-- campos_exif = quantos dados de câmera a foto traz.
CREATE TABLE IF NOT EXISTS dup_impressoes (
    caminho TEXT PRIMARY KEY,
    tamanho INTEGER NOT NULL,
    mtime_ns INTEGER NOT NULL,
    sha256 TEXT,
    visual TEXT,
    largura INTEGER,
    altura INTEGER,
    gps INTEGER,
    campos_exif INTEGER,
    data TEXT,
    lido_em TEXT
);

-- Cada busca: pedido = pastas, tipos e filtros (JSON); situacao: andando | terminada | parada.
CREATE TABLE IF NOT EXISTS dup_buscas (
    id INTEGER PRIMARY KEY,
    iniciada_em TEXT NOT NULL,
    terminada_em TEXT,
    situacao TEXT NOT NULL,
    pedido TEXT NOT NULL,
    arquivos INTEGER,
    grupos INTEGER
);

-- Grupos achados numa busca. tipo: identico | parecida | rapida | mesma_hora; chave = o que os
-- junta (SHA-256, nome + tamanho, o segundo da captura; na parecida, o caminho da referência);
-- provavel = 1 na rápida (ainda não conferida pelo conteúdo); rigor = régua da parecida;
-- bytes = soma dos tamanhos. Membros: distancia e variante (girada/espelhada) até a referência
-- (o primeiro membro), só na parecida.
CREATE TABLE IF NOT EXISTS dup_grupos (
    id INTEGER PRIMARY KEY,
    busca_id INTEGER NOT NULL REFERENCES dup_buscas(id) ON DELETE CASCADE,
    tipo TEXT NOT NULL,
    chave TEXT NOT NULL,
    provavel INTEGER NOT NULL DEFAULT 0,
    rigor TEXT,
    bytes INTEGER
);
CREATE INDEX IF NOT EXISTS dup_grupos_busca ON dup_grupos(busca_id);

CREATE TABLE IF NOT EXISTS dup_membros (
    id INTEGER PRIMARY KEY,
    grupo_id INTEGER NOT NULL REFERENCES dup_grupos(id) ON DELETE CASCADE,
    caminho TEXT NOT NULL,
    tamanho INTEGER,
    mtime_ns INTEGER,
    sha256 TEXT,
    distancia INTEGER,
    variante TEXT
);
CREATE INDEX IF NOT EXISTS dup_membros_grupo ON dup_membros(grupo_id);

-- F-10, schema 9 (revisao.py): o que a pessoa escolheu na revisão de uma busca (pasta preferida,
-- intocáveis em JSON e, por unidade, o caminho do arquivo principal com `fica` ou `sai`) e os
-- grupos marcados como "não são repetidas" (shas = SHA-256 das cópias, em JSON; vale para
-- qualquer busca).
CREATE TABLE IF NOT EXISTS dup_ajustes (
    busca_id INTEGER PRIMARY KEY REFERENCES dup_buscas(id) ON DELETE CASCADE,
    preferida TEXT,
    intocaveis TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS dup_escolhas (
    busca_id INTEGER NOT NULL REFERENCES dup_buscas(id) ON DELETE CASCADE,
    caminho TEXT NOT NULL,
    acao TEXT NOT NULL,
    PRIMARY KEY (busca_id, caminho)
);
CREATE TABLE IF NOT EXISTS dup_nao_repetidas (
    id INTEGER PRIMARY KEY,
    shas TEXT NOT NULL UNIQUE,
    caminhos TEXT NOT NULL,
    marcada_em TEXT NOT NULL
);
-- F-25, schema 12 (juntar.py, `docs/escopo-juntar-pastas.md`): o que "Juntar e organizar pastas"
-- já pôs neste destino, um por conteúdo (SHA-256). caminho é relativo ao destino, com `/`. A forma
-- escolhida na primeira vez fica em `meta` (`juntar_forma`, `juntar_separar`). Arquivo que não está
-- mais no caminho foi retirado depois (o programa pergunta se volta). As operações da quarentena
-- dos originais são `operacoes` do tipo juntar.
CREATE TABLE IF NOT EXISTS juntadas (
    sha256 TEXT PRIMARY KEY,
    caminho TEXT NOT NULL,
    tamanho INTEGER,
    tipo TEXT,
    data TEXT,
    origem_data TEXT,
    origem TEXT,
    copiado_em TEXT NOT NULL
);
"""


def caminho(destino: Path) -> Path:
    """Onde fica o manifesto da biblioteca `destino`."""
    return Path(destino) / PASTA / ARQUIVO


def abrir(destino: Path) -> sqlite3.Connection:
    """Abre (e cria, se faltar) o manifesto da biblioteca `destino`."""
    arquivo = caminho(destino)
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(arquivo)
    con.execute("PRAGMA foreign_keys = ON")
    con.executescript(_SCHEMA)
    versao = con.execute("SELECT valor FROM meta WHERE chave = 'versao_schema'").fetchone()
    if versao is None:
        con.execute(
            "INSERT INTO meta (chave, valor) VALUES ('versao_schema', ?)", (str(VERSAO_SCHEMA),)
        )
        con.commit()
    elif int(versao[0]) > VERSAO_SCHEMA:
        con.close()
        raise RuntimeError(
            f"O manifesto {arquivo} foi gravado por uma versão mais nova do programa "
            f"(schema {versao[0]}); atualize o programa."
        )
    elif int(versao[0]) < VERSAO_SCHEMA:
        _migrar(con, int(versao[0]))
    return con


def _migrar(con: sqlite3.Connection, versao: int) -> None:
    """Atualiza um manifesto antigo sem perder o que já foi verificado."""
    if versao < 2:
        # Etapa 2: colunas do casamento mídia ↔ JSON (ficam vazias até a próxima verificação)
        _acrescentar_colunas(
            con,
            "arquivos",
            (("tipo", "TEXT"), ("formato", "TEXT"), ("json_id", "INTEGER"), ("casamento", "TEXT")),
        )
    if versao < 3:
        # Etapas 3 e 4: colunas da conferência e dos duplicados (vazias até o passo 2 rodar)
        _acrescentar_colunas(
            con,
            "arquivos",
            (
                ("mtime_ns", "INTEGER"),
                ("album", "TEXT"),
                ("situacao", "TEXT"),
                ("motivo", "TEXT"),
                ("duplicata_de", "INTEGER"),
            ),
        )
    if versao < 4:
        # Etapas 5 e 6: datas lidas e a biblioteca (a tabela `biblioteca` nasce no _SCHEMA)
        _acrescentar_colunas(con, "arquivos", (("data_json", "TEXT"),))
        _acrescentar_colunas(
            con,
            "conteudos",
            (("data_conteudo", "TEXT"), ("origem_conteudo", "TEXT"), ("data_lida_em", "TEXT")),
        )
    # versão 5 (M5): só tabelas novas (`operacoes`, `operacao_itens`), criadas pelo _SCHEMA
    if versao < 6:
        # F-03: a quarentena no lugar da Lixeira (as operações antigas ficam com NULL)
        _acrescentar_colunas(con, "operacoes", (("pasta", "TEXT"),))
        _acrescentar_colunas(con, "operacao_itens", (("quarentena", "TEXT"),))
    if versao < 7:
        # F-08: a parte de cada arquivo (tudo o que já existe está na primeira) e a rearrumação
        _acrescentar_colunas(con, "biblioteca", (("parte", "INTEGER NOT NULL DEFAULT 1"),))
        _acrescentar_colunas(con, "operacao_itens", (("novo", "TEXT"),))
    # versão 8 (F-10): só tabelas novas (`dup_*`), criadas pelo _SCHEMA
    # versão 9 (F-10, Etapa 2): só tabelas novas (revisão), criadas pelo _SCHEMA
    if versao < 10:
        # F-10, Etapa 3: a anotação "tirada pelo usuário" (tudo o que já existe está lá)
        _acrescentar_colunas(con, "biblioteca", (("tirada_em", "TEXT"),))
    if versao < 11:
        # F-17: o que o cache dos duplicados deu como "não abriu" ou "sem data" é lido de novo
        # (foto de 200 MP era recusada); o SHA-256 já calculado fica
        con.execute("UPDATE dup_impressoes SET visual = NULL WHERE visual = ''")
        con.execute("UPDATE dup_impressoes SET data = NULL WHERE data = ''")
    # versão 12 (F-25): só tabela nova (`juntadas`), criada pelo _SCHEMA
    con.execute("UPDATE meta SET valor = ? WHERE chave = 'versao_schema'", (str(VERSAO_SCHEMA),))
    con.commit()


def _acrescentar_colunas(
    con: sqlite3.Connection, tabela: str, colunas: tuple[tuple[str, str], ...]
) -> None:
    existentes = {linha[1] for linha in con.execute(f"PRAGMA table_info({tabela})")}
    for coluna, tipo in colunas:
        if coluna not in existentes:
            con.execute(f"ALTER TABLE {tabela} ADD COLUMN {coluna} {tipo}")


def ler_meta(con: sqlite3.Connection, chave: str) -> str | None:
    linha = con.execute("SELECT valor FROM meta WHERE chave = ?", (chave,)).fetchone()
    return linha[0] if linha else None


def gravar_meta(con: sqlite3.Connection, chave: str, valor: str) -> None:
    con.execute(
        "INSERT INTO meta (chave, valor) VALUES (?, ?)"
        " ON CONFLICT(chave) DO UPDATE SET valor = excluded.valor",
        (chave, valor),
    )


def abrir_se_existir(destino: Path) -> sqlite3.Connection | None:
    """Abre o manifesto só se ele já existir (não cria pasta nem arquivo)."""
    if not caminho(destino).is_file():
        return None
    return abrir(destino)
