"""Junta os números que a tela mostra, sem depender da interface."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, tzinfo

import statistics

from .config import Config
from .nucleo import (Batida, Evento, Medida, Tendencia, blocos_5h, medir, referencia, renovacao_detectada, semana,
                     tendencia)

SETE_DIAS = timedelta(days=7)


@dataclass
class Barra:
    ue: float
    teto: float | None
    tipo: str               # 'medido', 'recorde' ou 'sem dados'
    renova: datetime | None

    @property
    def pct(self) -> float | None:
        return 100 * self.ue / self.teto if self.teto else None


@dataclass
class Resumo:
    janela: Barra
    semana: Barra
    semana_inicio: datetime
    hoje: float
    mes: float
    ano: float
    renovacao: tuple[int, int] | None
    renovacao_auto: bool
    medidas: list[Medida]
    tendencia_5h: Tendencia
    tendencia_semana: Tendencia


def resumir(eventos: list[Evento], batidas: list[Batida], agora: datetime, cfg: Config,
            tz: tzinfo | None = None) -> Resumo:
    """Uma passada pelos eventos (que chegam ordenados): roda a cada 20 s na thread da tela."""
    medidas = medir(eventos, batidas)
    m5 = [m.ue for m in medidas if m.tipo == '5h']
    ms = [m.ue for m in medidas if m.tipo == 'semana']

    blocos = blocos_5h(eventos)
    atual = blocos[-1] if blocos and blocos[-1].inicio <= agora < blocos[-1].fim else None
    passados = [b.ue for b in blocos if b.fim <= agora]
    teto5, tipo5 = referencia(passados, m5)
    janela = Barra(atual.ue if atual else 0.0, teto5, tipo5, atual.fim if atual else None)

    auto = renovacao_detectada(batidas, tz)
    renov = auto or cfg.renovacao
    ue_sem, ini_sem, fim_sem = semana(eventos, agora, renov, tz)
    local = agora.astimezone(tz)
    dia = local.replace(hour=0, minute=0, second=0, microsecond=0)
    mes, ano = dia.replace(day=1), dia.replace(month=1, day=1)
    # Sem calibragem, o recorde semanal é o maior gasto em blocos de 7 dias que terminam antes da semana atual.
    semanas: dict[int, float] = {}
    hoje = soma_mes = soma_ano = 0.0
    for e in eventos:
        if e.ts < ini_sem:
            k = -((e.ts - ini_sem) // SETE_DIAS) - 1  # 0 = [ini-7d, ini), 1 = [ini-14d, ini-7d)...
            semanas[k] = semanas.get(k, 0.0) + e.ue
        if e.ts >= ano:
            soma_ano += e.ue
            if e.ts >= mes:
                soma_mes += e.ue
                if e.ts >= dia:
                    hoje += e.ue
    teto_s, tipo_s = referencia([v for v in semanas.values() if v > 0], ms)
    return Resumo(janela, Barra(ue_sem, teto_s, tipo_s, fim_sem), ini_sem, hoje, soma_mes, soma_ano,
                  renov, auto is not None, medidas, tendencia(medidas, '5h', agora), tendencia(medidas, 'semana', agora))


@dataclass
class LinhaSemana:
    inicio: datetime
    ue: float
    batidas_5h: int
    limite_5h: float | None      # mediana do gasto nas batidas de 5 h daquela semana
    limite_semana: float | None  # gasto na batida semanal, se houve


def por_semana(eventos: list[Evento], r: Resumo, n: int = 8) -> list[LinhaSemana]:
    """As últimas n semanas (alinhadas à renovação), da mais nova para a mais velha."""
    linhas = []
    for k in range(n):
        ini = r.semana_inicio - k * SETE_DIAS
        fim = ini + SETE_DIAS
        if eventos and fim <= eventos[0].ts:
            break
        b5 = [m.ue for m in r.medidas if m.tipo == '5h' and ini <= m.ts < fim]
        bs = [m.ue for m in r.medidas if m.tipo == 'semana' and ini <= m.ts < fim]
        linhas.append(LinhaSemana(ini, sum(e.ue for e in eventos if ini <= e.ts < fim), len(b5),
                                  statistics.median(b5) if b5 else None, bs[-1] if bs else None))
    return linhas


def fmt(v: float) -> str:
    """27852.4 -> '27.852'; 3.14 -> '3,1' (padrão brasileiro)."""
    if abs(v) >= 100 or v == int(v):
        return f'{v:,.0f}'.replace(',', '.')
    return f'{v:.1f}'.replace('.', ',')
