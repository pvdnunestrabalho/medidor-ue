"""Preferências, em ~/.medidor-ue/config.json. Os limites são medidos sozinhos a partir dos avisos do Claude Code."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

PADRAO = Path.home() / '.medidor-ue' / 'config.json'
IDIOMAS = ('pt', 'en')


@dataclass
class Config:
    arquivo: Path
    renovacao: tuple[int, int] | None = None  # (dia 0=segunda, hora): reserva para quando não houver aviso semanal
    widget: tuple[int, int] | None = None     # posição do mini widget
    idioma: str = 'pt'                         # 'pt' ou 'en'

    @classmethod
    def carregar(cls, arquivo: Path = PADRAO) -> 'Config':
        c = cls(Path(arquivo))
        try:
            d = json.loads(c.arquivo.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return c
        if not isinstance(d, dict):
            return c
        r = d.get('renovacao')
        if isinstance(r, list) and len(r) == 2 and all(isinstance(x, int) for x in r) and 0 <= r[0] <= 6 and 0 <= r[1] <= 23:
            c.renovacao = (r[0], r[1])
        w = d.get('widget')
        if isinstance(w, list) and len(w) == 2 and all(isinstance(x, int) for x in w):
            c.widget = (w[0], w[1])
        if d.get('idioma') in IDIOMAS:
            c.idioma = d['idioma']
        return c

    def salvar(self) -> None:
        self.arquivo.parent.mkdir(parents=True, exist_ok=True)
        dados = {'renovacao': list(self.renovacao) if self.renovacao else None,
                 'widget': list(self.widget) if self.widget else None, 'idioma': self.idioma}
        tmp = self.arquivo.with_suffix('.tmp')
        tmp.write_text(json.dumps(dados, indent=1), encoding='utf-8')
        tmp.replace(self.arquivo)
