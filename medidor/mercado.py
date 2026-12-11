"""Cotação do trabalho: quanto vale, em UE, uma janela de 5 h e uma semana, como um ativo na bolsa.

Cada batida de limite é um negócio fechado: naquele momento, a janela valia o que você tinha gasto nela.
Entre uma batida e outra, vale o último preço conhecido.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from .nucleo import Medida

PERIODOS: dict[str, timedelta | None] = {
    '5D': timedelta(days=5), '1S': timedelta(days=7), '1M': timedelta(days=30), '1A': timedelta(days=365), 'Tudo': None,
}


@dataclass
class Cotacao:
    pontos: list[Medida]   # batidas dentro do período
    inicio: datetime       # onde o gráfico começa
    abertura: float        # quanto valia no início do período
    atual: float

    @property
    def variacao(self) -> float:
        return 100 * (self.atual / self.abertura - 1) if self.abertura else 0.0

    @property
    def minimo(self) -> float:
        return min([self.abertura] + [p.ue for p in self.pontos])

    @property
    def maximo(self) -> float:
        return max([self.abertura] + [p.ue for p in self.pontos])


def cotacao(medidas: list[Medida], tipo: str, agora: datetime, periodo: timedelta | None) -> Cotacao | None:
    serie = sorted((x for x in medidas if x.tipo == tipo and x.ts <= agora), key=lambda x: x.ts)
    if not serie:
        return None
    inicio = agora - periodo if periodo else serie[0].ts
    antes = [x for x in serie if x.ts < inicio]
    dentro = [x for x in serie if x.ts >= inicio]
    if antes:
        abertura = antes[-1].ue
    else:
        abertura, inicio = dentro[0].ue, dentro[0].ts
    return Cotacao(dentro, inicio, abertura, dentro[-1].ue if dentro else abertura)
