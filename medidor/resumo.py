"""Junta os números que a tela mostra, sem depender da interface."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, tzinfo

import statistics

from .config import Config
from .oficial import Intervalo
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


@dataclass(frozen=True)
class Faixa:
    mediana: float
    baixo: float   # 1º quartil
    alto: float    # 3º quartil
    n: int


def faixa(valores: list[float]) -> Faixa | None:
    """Mediana e faixa típica (quartis). Não existe conversão exata de UE para ponto: o mesmo gasto rende pontos
    diferentes de janela para janela, então o tamanho do limite é mostrado como faixa, não como um número só."""
    if not valores:
        return None
    if len(valores) == 1:
        return Faixa(valores[0], valores[0], valores[0], 1)
    baixo, mediana, alto = statistics.quantiles(valores, n=4, method='inclusive')
    return Faixa(mediana, baixo, alto, len(valores))


@dataclass(frozen=True)
class LinhaLimite:
    janela: str     # '5h' ou 'semana'
    metodo: str     # 'avisos' (gasto até o aviso de limite) ou 'oficial' (gasto ÷ pontos da % oficial × 100)
    modelo: str     # 'todos' nos avisos
    faixa: Faixa
    diverge: bool   # a faixa do oficial não encosta na dos avisos


def tamanho_limites(medidas: list[Medida], intervalos_5h: list[Intervalo], intervalos_semana: list[Intervalo],
                    agora: datetime, dias: int = 28) -> list[LinhaLimite]:
    """Quanto vale 100% de cada limite pelos dois métodos, com as medições dos últimos `dias`."""
    desde = agora - timedelta(days=dias)
    linhas = []
    for janela, intervalos in (('5h', intervalos_5h), ('semana', intervalos_semana)):
        avisos = faixa([m.ue for m in medidas if m.tipo == janela and m.ts >= desde])
        if avisos:
            linhas.append(LinhaLimite(janela, 'avisos', 'todos', avisos, False))
        por_modelo: dict[str, list[float]] = {}
        for i in intervalos:
            if i.fim >= desde:
                por_modelo.setdefault(i.modelo, []).append(i.por_ponto * 100)
        for modelo, valores in sorted(por_modelo.items()):
            f = faixa(valores)
            diverge = avisos is not None and (f.alto < avisos.baixo or f.baixo > avisos.alto)
            linhas.append(LinhaLimite(janela, 'oficial', modelo, f, diverge))
    return linhas


def fmt(v: float) -> str:
    """27852.4 -> '27.852'; 3.14 -> '3,1' (padrão brasileiro)."""
    if abs(v) >= 100 or v == int(v):
        return f'{v:,.0f}'.replace(',', '.')
    return f'{v:.1f}'.replace('.', ',')
