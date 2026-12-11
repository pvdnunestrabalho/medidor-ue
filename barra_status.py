"""Barra de status do Claude Code: mostra a porcentagem oficial do plano e a grava para o Medidor UE.

O Claude Code roda isto a cada atualização da barra, com os dados da sessão em JSON na entrada. Nunca falha: um erro
aqui só deixa a barra vazia. MEDIDOR_OFICIAL troca o arquivo (usado nos testes).
"""
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))


def principal() -> None:
    try:
        from medidor import oficial
        sys.stdin.reconfigure(encoding='utf-8')
        dados = json.loads(sys.stdin.read() or '{}')
        arquivo = Path(os.environ.get('MEDIDOR_OFICIAL') or oficial.ARQUIVO)
        print(oficial.gravar(dados, arquivo, datetime.now(timezone.utc)))
    except Exception:  # a barra nunca pode atrapalhar o Claude Code
        print('')


if __name__ == '__main__':
    principal()
