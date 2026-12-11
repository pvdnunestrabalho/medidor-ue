# Abre o Medidor UE sem janela de console (clique duplo ou atalho com pythonw).
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from medidor.app import main  # noqa: E402

main()
