"""As contas do Painel: se você está gastando mais ou menos, quanto vale 1% do plano e qual dos dois explica o plano
acabar mais rápido ou mais devagar. Sem interface: tudo aqui é testável sem tela."""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from .nucleo import Medida, Tendencia, tendencia
from .oficial import Intervalo

ESTAVEL = 7       # variação menor que isso, em %, conta como estável (a mesma régua do limite)
MIN_DIAS_BASE = 7


def media_movel(valores: list[float], n: int = 7) -> list[float]:
    """Média dos últimos n valores; no começo, dos que existem."""
    saida, soma = [], 0.0
    for i, v in enumerate(valores):
        soma += v
        if i >= n:
            soma -= valores[i - n]
        saida.append(soma / min(i + 1, n))
    return saida


def serie_diaria(por_dia: dict[str, float], fim: date, dias: int) -> list[tuple[date, float]]:
    """Os `dias` dias que terminam em `fim`, com zero onde não houve uso."""
    return [(d, por_dia.get(d.isoformat(), 0.0)) for d in (fim - timedelta(days=i) for i in range(dias - 1, -1, -1))]


@dataclass(frozen=True)
class Comparacao:
    recente: float | None   # UE por dia nos 7 dias antes de hoje
    base: float | None      # UE por dia nas 4 semanas antes desses 7
    dias_base: int

    @property
    def variacao(self) -> float | None:
        if self.recente is None or not self.base or self.dias_base < MIN_DIAS_BASE:
            return None
        return 100 * (self.recente / self.base - 1)

    @property
    def veredito(self) -> str:
        v = self.variacao
        if v is None:
            return 'poucos dados'
        return 'estável' if abs(v) < ESTAVEL else 'caiu' if v < 0 else 'subiu'


def comparar_uso(por_dia: dict[str, float], hoje: date) -> Comparacao:
    """Hoje fica de fora: o dia pela metade puxaria a média para baixo. A base começa no primeiro dia com uso, para quem
    começou há pouco não ganhar semanas de zeros."""
    usados = [k for k, v in por_dia.items() if v > 0]
    if not usados:
        return Comparacao(None, None, 0)
    primeiro = date.fromisoformat(min(usados))
    recente = [v for _, v in serie_diaria(por_dia, hoje - timedelta(days=1), 7)]
    fim_base = hoje - timedelta(days=8)
    n_base = min(28, (fim_base - primeiro).days + 1)
    if n_base <= 0:
        return Comparacao(sum(recente) / 7, None, 0)
    base = [v for _, v in serie_diaria(por_dia, fim_base, n_base)]
    return Comparacao(sum(recente) / 7, sum(base) / n_base, n_base)


def oficiais(intervalos: list[Intervalo], tipo: str) -> list[Medida]:
    """Cada trecho entre leituras da % oficial vira uma medição do limite inteiro: UE por ponto × 100."""
    return [Medida(i.fim, tipo, i.por_ponto * 100) for i in intervalos]


@dataclass(frozen=True)
class Valor:
    atual: float | None       # UE que cabe em 1% do limite, pela medição mais recente
    fonte: str | None         # 'avisos' ou 'oficial'
    tendencia: Tendencia      # do limite inteiro; a variação em % é a mesma para 1%


def valor_1pct(medidas: list[Medida], ofic: list[Medida], tipo: str, agora: datetime) -> Valor:
    """Usa as batidas de limite; só cai para as leituras oficiais quando as batidas não bastam para comparar.
    Os dois métodos não se misturam numa conta: às vezes discordam (uso em outro aparelho sobe a % oficial)."""
    for fonte, serie in (('avisos', medidas), ('oficial', ofic)):
        t = tendencia(serie, tipo, agora)
        if t.veredito != 'poucos dados':
            return Valor(_ultima(serie, tipo, agora), fonte, t)
    for fonte, serie in (('avisos', medidas), ('oficial', ofic)):
        ultima = _ultima(serie, tipo, agora)
        if ultima is not None:
            return Valor(ultima, fonte, tendencia(serie, tipo, agora))
    return Valor(None, None, tendencia([], tipo, agora))


def _ultima(serie: list[Medida], tipo: str, agora: datetime) -> float | None:
    ms = [m for m in serie if m.tipo == tipo and m.ts <= agora]
    return max(ms, key=lambda m: m.ts).ue / 100 if ms else None


@dataclass(frozen=True)
class Diagnostico:
    """% do plano gasta por semana = UE gasta ÷ UE por 1%. Por isso a variação do plano se divide em duas partes:
    a do seu uso e a do valor de 1%."""
    uso: float | None     # variação do seu uso, em %
    valor: float | None   # variação do valor de 1%, em %

    def _fatores(self) -> tuple[float, float] | None:
        if self.uso is None or self.valor is None or self.uso <= -100 or self.valor <= -100:
            return None
        return math.log(1 + self.uso / 100), -math.log(1 + self.valor / 100)

    @property
    def plano(self) -> float | None:
        f = self._fatores()
        return None if f is None else 100 * (math.exp(sum(f)) - 1)

    @property
    def rumo(self) -> str:
        p = self.plano
        if p is None:
            return 'poucos'
        return 'estavel' if abs(p) < ESTAVEL else 'mais_rapido' if p > 0 else 'mais_devagar'

    @property
    def causa(self) -> str | None:
        """Quem empurra o plano na direção em que ele andou; 'ambos' se nenhum responde por 2/3 ou mais."""
        if self.rumo in ('poucos', 'estavel'):
            return None
        sinal = 1 if self.rumo == 'mais_rapido' else -1
        uso, lim = (max(sinal * x, 0) for x in self._fatores())
        if uso >= 2 * (uso + lim) / 3:
            return 'uso'
        if lim >= 2 * (uso + lim) / 3:
            return 'limite'
        return 'ambos'
