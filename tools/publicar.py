"""Publica uma cópia limpa do último commit no ramo `publico` (o único que vai para o GitHub).

As regras (o que tirar, trocar e proibir) ficam em `.local/publicar.json`, fora do git, porque
citam dados pessoais. Sem esse arquivo nada é publicado.

    python tools/publicar.py            prepara o commit limpo, sem enviar
    python tools/publicar.py --enviar   prepara e envia
    python tools/publicar.py --hook     usado pelo pre-push do git
"""

import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
REGRAS = RAIZ / ".local" / "publicar.json"
RAMO = "refs/heads/publico"
SEGREDOS = [
    r"gh[pousr]_[A-Za-z0-9]{20,}",
    r"AKIA[0-9A-Z]{16}",
    r"AIza[0-9A-Za-z_-]{30,}",
    r"sk-[A-Za-z0-9_-]{20,}",
    r"BEGIN [A-Z ]*PRIVATE KEY",
]


def git(*args: str, entrada: bytes | None = None, env: dict | None = None) -> bytes:
    return subprocess.run(
        ["git", "-c", "core.quotepath=off", *args],
        cwd=RAIZ,
        input=entrada,
        env=env,
        check=True,
        capture_output=True,
    ).stdout


def carregar_regras() -> dict:
    if not REGRAS.is_file():
        sys.exit(f"Publicação bloqueada: falta {REGRAS}")
    return json.loads(REGRAS.read_text(encoding="utf-8"))


def arquivos(arvore: str):
    """(modo, sha, caminho) de cada arquivo de um commit."""
    for item in git("ls-tree", "-r", "-z", arvore).split(b"\0"):
        if item:
            meta, caminho = item.split(b"\t", 1)
            modo, _, sha = meta.decode().split()
            yield modo, sha, caminho.decode()


def problemas(commit: str, regras: dict) -> list[str]:
    """Motivos para o commit não poder ser publicado."""
    proibido = re.compile("|".join(SEGREDOS + regras["proibir"]), re.IGNORECASE)
    achados = []
    for _, sha, caminho in arquivos(commit):
        texto = git("cat-file", "blob", sha).decode("utf-8", errors="replace")
        if caminho in regras["excluir"]:
            achados.append(f"{caminho}: arquivo que não pode ser publicado")
        for numero, linha in enumerate([caminho, *texto.splitlines()]):
            if proibido.search(linha):
                achados.append(f"{caminho}:{numero}: texto proibido")
    cabecalho = git("show", "-s", "--format=%ae%n%ce%n%B", commit).decode()
    if set(cabecalho.splitlines()[:2]) != {regras["email"]}:
        achados.append(f"{commit[:8]}: e-mail do commit não é o anônimo")
    if proibido.search(cabecalho.replace(regras["email"], "")):
        achados.append(f"{commit[:8]}: texto proibido na mensagem")
    return achados


def preparar(regras: dict, mensagem: str) -> str:
    """Cria o commit limpo a partir do HEAD, sem tocar na pasta de trabalho."""
    with tempfile.TemporaryDirectory() as pasta:
        env = {**os.environ, "GIT_INDEX_FILE": str(Path(pasta) / "index")}
        for modo, sha, caminho in arquivos("HEAD"):
            if caminho in regras["excluir"]:
                continue
            dados = git("cat-file", "blob", sha)
            limpo = dados
            for padrao, troca in regras["trocar"]:
                limpo = re.sub(padrao.encode(), lambda _, t=troca: t.encode(), limpo)
            if limpo != dados:
                sha = git("hash-object", "-w", "--stdin", entrada=limpo).decode().strip()
            git("update-index", "--add", "--cacheinfo", f"{modo},{sha},{caminho}", env=env)
        arvore = git("write-tree", env=env).decode().strip()

    existe = git("for-each-ref", "--format=%(objectname)", RAMO).decode().strip()
    if existe and git("rev-parse", f"{existe}^{{tree}}").decode().strip() == arvore:
        return existe
    autor = {
        f"GIT_{papel}_{campo}": valor
        for papel in ("AUTHOR", "COMMITTER")
        for campo, valor in (("NAME", regras["nome"]), ("EMAIL", regras["email"]))
    }
    pai = ["-p", existe] if existe else []
    commit = git("commit-tree", arvore, *pai, "-m", mensagem, env={**os.environ, **autor})
    commit = commit.decode().strip()
    if achados := problemas(commit, regras):
        sys.exit("Publicação bloqueada:\n" + "\n".join(achados))
    git("update-ref", RAMO, commit)
    return commit


def hook(regras: dict) -> None:
    """Recusa tudo que não seja o ramo `publico` indo para `main`, e confere cada commit."""
    publico = git("for-each-ref", "--format=%(objectname)", RAMO).decode().strip()
    for linha in sys.stdin.read().splitlines():
        _, sha, destino, remoto = linha.split()
        if sha != publico or destino != "refs/heads/main":
            sys.exit("Envio bloqueado: publique só com `python tools/publicar.py --enviar`.")
        novos = sha if set(remoto) == {"0"} else f"{remoto}..{sha}"
        for commit in git("rev-list", novos).decode().split():
            if achados := problemas(commit, regras):
                sys.exit("Envio bloqueado:\n" + "\n".join(achados))


def main() -> None:
    sys.stderr.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    regras = carregar_regras()
    if "--hook" in sys.argv:
        hook(regras)
        return
    commit = preparar(regras, f"Atualização de {date.today().isoformat()}")
    print(f"Commit limpo pronto: {commit}")
    if "--enviar" in sys.argv:
        subprocess.run(["git", "push", "origin", "publico:main"], cwd=RAIZ, check=True)


if __name__ == "__main__":
    main()
