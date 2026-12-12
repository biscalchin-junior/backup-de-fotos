"""Linha de comando `backup-fotos`.

Comandos de docs/roteiro-mvp.md; a janela (`backup-fotos janela`) chama as mesmas funções.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from backup_fotos import (
    __version__,
    conferencia,
    duplicatas,
    inventario,
    mover,
    organizacao,
    rearrumacao,
    relatorio,
)


def criar_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="backup-fotos",
        description="Extrai e organiza o backup do Google Fotos (Takeout) "
        "com verificação de integridade.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="comando", metavar="COMANDO")

    verificar = sub.add_parser(
        "verificar",
        help="passo 1: testa cada arquivo dos zips (CRC) e lista as pastas soltas",
        description="Testa cada arquivo dos zips do Takeout (CRC), detecta zip repetido, lista as "
        "pastas soltas e grava tudo no manifesto da biblioteca. Não altera nada na origem.",
    )
    verificar.add_argument("pasta_zips", type=Path, help="pasta onde estão os .zip do Takeout")
    verificar.add_argument(
        "--pasta-solta",
        dest="pastas_soltas",
        action="append",
        type=Path,
        default=[],
        metavar="PASTA",
        help="pasta com fotos fora de zip, lida depois dos zips (pode repetir)",
    )
    verificar.add_argument(
        "--destino",
        type=Path,
        default=inventario.DESTINO_PADRAO,
        help=f"biblioteca organizada, onde fica o manifesto (padrão: {inventario.DESTINO_PADRAO})",
    )
    verificar.add_argument(
        "--refazer", action="store_true", help="testa de novo até os zips já verificados"
    )

    conferir = sub.add_parser(
        "conferir",
        help="passo 2: confere o conteúdo de cada foto e vídeo e separa os duplicados",
        description="Lê de novo cada foto e vídeo verificado no passo 1, confere se o conteúdo "
        "está inteiro e separa os duplicados (mesmo SHA-256). Nada é copiado ainda e nada muda "
        "na origem. O que já foi conferido não é lido de novo.",
    )
    conferir.add_argument(
        "--destino",
        type=Path,
        default=inventario.DESTINO_PADRAO,
        help=f"biblioteca organizada, onde fica o manifesto (padrão: {inventario.DESTINO_PADRAO})",
    )
    conferir.add_argument(
        "--refazer", action="store_true", help="confere de novo até o que já foi conferido"
    )

    organizar = sub.add_parser(
        "organizar",
        help="passo 3: copia cada foto e vídeo para pastas em ordem de data",
        description="Descobre a data de cada foto e vídeo (EXIF, JSON do Google, vídeo, nome), "
        "monta as pastas do ano e do mês (2023\\07 - julho, Sem data, Lixeira do Google) e copia "
        "cada um direto do zip, conferindo o SHA-256 da cópia. Nada muda na origem. No fim, gera "
        "o relatório.",
    )
    organizar.add_argument(
        "--destino",
        type=Path,
        default=inventario.DESTINO_PADRAO,
        help=f"biblioteca organizada, onde fica o manifesto (padrão: {inventario.DESTINO_PADRAO})",
    )
    organizar.add_argument(
        "--simular",
        "--dry-run",
        action="store_true",
        help="só mostra o que seria feito (pastas, datas, espaço), sem copiar nada",
    )

    mover_ = sub.add_parser(
        "mover",
        help="leva para a quarentena os originais de pastas soltas que já estão na biblioteca",
        description="Depois do passo 3: leva para a pasta “Quarentena backup-fotos” do mesmo disco "
        "os originais das pastas soltas (só fotos e vídeos) que já estão copiados na biblioteca, "
        "conferindo antes o SHA-256 do original e da cópia. Os zips nunca saem do lugar e nada é "
        "apagado de vez. Mostra a simulação e pergunta antes; dá para desfazer com "
        "`backup-fotos desfazer`.",
    )
    desfazer_ = sub.add_parser(
        "desfazer",
        help="põe de volta os originais que um `mover` levou para a quarentena",
        description="Desfaz uma das 10 últimas operações (padrão: a mais nova ainda não desfeita): "
        "cada original volta da quarentena para o lugar de antes. Nada é substituído. "
        "`--listar` mostra as operações e quanto a quarentena ocupa.",
    )
    desfazer_.add_argument(
        "--operacao", type=int, help="número da operação a desfazer (veja com --listar)"
    )
    desfazer_.add_argument(
        "--listar", action="store_true", help="só lista as 10 últimas operações e a quarentena"
    )
    rearrumar_ = sub.add_parser(
        "rearrumar",
        help="troca a biblioteca já copiada para pastas Ano/Mês (sem copiar de novo)",
        description="Leva cada foto e vídeo já copiado das pastas numeradas antigas para "
        "`AAAA\\MM - mês\\dd-mm-aaaa HHhMMmSS - nome`, no mesmo disco, sem copiar de novo. "
        "O que já está em Ano/Mês fica onde está; nada é substituído. Mostra a simulação e "
        "pergunta antes; dá para desfazer com `backup-fotos desfazer`.",
    )
    for comando in (mover_, desfazer_, rearrumar_):
        comando.add_argument(
            "--destino",
            type=Path,
            default=inventario.DESTINO_PADRAO,
            help=f"biblioteca organizada (padrão: {inventario.DESTINO_PADRAO})",
        )
        comando.add_argument(
            "--simular", "--dry-run", action="store_true", help="só mostra, sem mexer em nada"
        )
        comando.add_argument(
            "--sim", action="store_true", help="não pergunta antes (já confirmado)"
        )

    relatorio_ = sub.add_parser(
        "relatorio",
        help="passo 4: gera o relatório HTML e CSV da biblioteca",
        description="Gera o relatório (HTML para o navegador e CSV para o Excel) a partir do "
        "manifesto: a conta de cada arquivo, por ano, por zip, corrompidos e duplicados.",
    )
    relatorio_.add_argument(
        "--destino",
        type=Path,
        default=inventario.DESTINO_PADRAO,
        help=f"biblioteca organizada, onde fica o manifesto (padrão: {inventario.DESTINO_PADRAO})",
    )
    relatorio_.add_argument(
        "--abrir", action="store_true", help="abre o relatório no navegador depois de gerar"
    )

    sub.add_parser("janela", help="abre a janela com os passos para clicar")
    return parser


def _mostrar_fonte(p: inventario.Progresso) -> None:
    """Uma linha por zip ou pasta, quando começa a ser lida."""
    if p.feitos == 0 and p.itens == 0:
        print(f"[{p.indice}/{p.total}] {p.nome}", flush=True)


def _verificar(args: argparse.Namespace) -> int:
    for pasta in [args.pasta_zips, *args.pastas_soltas]:
        if not pasta.is_dir():
            print(f"Pasta não encontrada: {pasta}", file=sys.stderr)
            return 2

    resultado = inventario.verificar(
        args.pasta_zips,
        args.destino,
        args.pastas_soltas,
        refazer=args.refazer,
        ao_progredir=_mostrar_fonte,
    )
    print()
    print("\n".join(inventario.formatar_resumo(resultado)))
    return 1 if resultado.tem_problemas else 0


def _conferir(args: argparse.Namespace) -> int:
    try:
        resultado = conferencia.conferir(
            args.destino, refazer=args.refazer, ao_progredir=_mostrar_fonte
        )
    except conferencia.SemVerificacao as e:
        print(e, file=sys.stderr)
        return 2
    print()
    print("\n".join(conferencia.formatar_resumo(resultado)))
    return 1 if resultado.situacoes[duplicatas.CORROMPIDO] else 0


def _organizar(args: argparse.Namespace) -> int:
    try:
        resultado = organizacao.organizar(
            args.destino, simular=args.simular, ao_progredir=_mostrar_fonte
        )
    except (organizacao.SemConferencia, organizacao.SemEspaco, organizacao.RodadaNova) as e:
        print(e, file=sys.stderr)
        return 2
    print()
    print("\n".join(organizacao.formatar_resumo(resultado)))
    return 1 if resultado.falhas else 0


def _perguntar(texto: str) -> bool:
    try:
        return input(f"{texto} Digite s para confirmar: ").strip().casefold() in ("s", "sim")
    except EOFError:
        return False


def _mover(args: argparse.Namespace) -> int:
    try:
        simulacao = mover.mover(args.destino, simular=True)
    except (organizacao.SemConferencia, mover.SemBiblioteca) as e:
        print(e, file=sys.stderr)
        return 2
    print("\n".join(mover.formatar_resumo(simulacao)))
    if args.simular or not simulacao.a_mover:
        return 0
    texto = (
        f"\nMandar {inventario.numero(simulacao.a_mover)} originais "
        f"({inventario.tamanho_legivel(simulacao.bytes_a_mover)}) para a quarentena?"
    )
    if not args.sim and not _perguntar(texto):
        print("Nada foi mexido.")
        return 0
    resultado = mover.mover(args.destino, ao_progredir=_mostrar_fonte)
    print()
    print("\n".join(mover.formatar_resumo(resultado)))
    return 1 if resultado.falhas else 0


def _desfazer(args: argparse.Namespace) -> int:
    if args.listar:
        print("\n".join(mover.formatar_operacoes(args.destino)))
        return 0
    try:
        simulacao = mover.desfazer(args.destino, operacao=args.operacao, simular=True)
    except mover.NadaParaDesfazer as e:
        print(e, file=sys.stderr)
        return 2
    print("\n".join(mover.formatar_desfazer(simulacao)))
    if args.simular:
        return 0
    if simulacao.tipo == mover.REARRUMAR:
        texto = (
            f"\nVoltar {inventario.numero(simulacao.a_restaurar)} arquivos da biblioteca para "
            "a pasta e o nome de antes?"
        )
    else:
        texto = f"\nPôr de volta {inventario.numero(simulacao.a_restaurar)} originais?"
    if not args.sim and not _perguntar(texto):
        print("Nada foi mexido.")
        return 0
    resultado = mover.desfazer(
        args.destino, operacao=simulacao.operacao, ao_progredir=_mostrar_fonte
    )
    print()
    print("\n".join(mover.formatar_desfazer(resultado)))
    return 1 if resultado.falhas else 0


def _rearrumar(args: argparse.Namespace) -> int:
    try:
        simulacao = rearrumacao.rearrumar(args.destino, simular=True)
    except rearrumacao.SemBiblioteca as e:
        print(e, file=sys.stderr)
        return 2
    print("\n".join(rearrumacao.formatar_resumo(simulacao)))
    if args.simular or not (simulacao.a_trocar or simulacao.so_no_manifesto):
        return 0
    texto = (
        f"\nTrocar {inventario.numero(simulacao.a_trocar)} arquivos de pasta e de nome (Ano/Mês)?"
    )
    if not args.sim and not _perguntar(texto):
        print("Nada foi mexido.")
        return 0
    resultado = rearrumacao.rearrumar(args.destino, ao_progredir=_mostrar_fonte)
    print()
    print("\n".join(rearrumacao.formatar_resumo(resultado)))
    return 1 if resultado.pulados else 0


def _relatorio(args: argparse.Namespace) -> int:
    try:
        arquivo_html, _ = relatorio.gerar(args.destino)
        linhas = relatorio.resumo(args.destino)
    except relatorio.SemVerificacao as e:
        print(e, file=sys.stderr)
        return 2
    print("\n".join(linhas))
    if args.abrir:
        relatorio.abrir(arquivo_html)
    return 0


def _saida_sem_erro_de_acento() -> None:
    """No Windows, a saída redirecionada usa cp1252; caractere fora dele vira escape, não erro."""
    for fluxo in (sys.stdout, sys.stderr):
        try:
            fluxo.reconfigure(errors="backslashreplace")
        except (AttributeError, ValueError):
            pass


def main(argv: list[str] | None = None) -> int:
    _saida_sem_erro_de_acento()
    parser = criar_parser()
    args = parser.parse_args(argv)
    if args.comando is None:
        parser.print_help(sys.stdout)
        return 0
    if args.comando == "verificar":
        return _verificar(args)
    if args.comando == "conferir":
        return _conferir(args)
    if args.comando == "organizar":
        return _organizar(args)
    if args.comando == "mover":
        return _mover(args)
    if args.comando == "desfazer":
        return _desfazer(args)
    if args.comando == "rearrumar":
        return _rearrumar(args)
    if args.comando == "relatorio":
        return _relatorio(args)
    if args.comando == "janela":
        from backup_fotos import janela

        return janela.main()
    return 0
