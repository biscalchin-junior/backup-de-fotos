"""Validação completa do projeto: lint + testes. Uso: python check.py"""

import subprocess
import sys

PASSOS = [
    [sys.executable, "-m", "ruff", "check", "."],
    [sys.executable, "-m", "ruff", "format", "--check", "."],
    [sys.executable, "-m", "pytest", "-q"],
]

for passo in PASSOS:
    print("$", " ".join(passo[2:]), flush=True)
    if subprocess.call(passo) != 0:
        sys.exit(1)
print("check: OK")
