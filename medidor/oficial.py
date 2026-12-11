"""A porcentagem oficial do plano e quanto trabalho cabe em 1 ponto dela.

A barra de status do Claude Code recebe a porcentagem real das janelas de 5 horas e da semana. O script barra_status.py
grava cada mudança aqui (oficial.jsonl). Cruzando com o gasto em UE das mesmas horas, sai quanto vale 1 ponto: se esse valor
cai com o mesmo modelo, o limite encolheu; se fica parado, mudou só o jeito de usar.
"""
from __future__ import annotations

import json
import math
import statistics
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from .nucleo import Evento

ARQUIVO = Path.home() / '.medidor-ue' / 'oficial.jsonl'
MIN_PONTOS = 5  # abaixo disso o arredondamento da porcentagem pesa demais
MIN_MODELO = 0.9  # fatia do gasto que um modelo precisa ter para o intervalo contar para ele


@dataclass(frozen=True)
class Leitura:
    ts: datetime
    h5: float
    h5_renova: datetime | None
    sem: float | None
    sem_renova: datetime | None
    modelo: str


@dataclass(frozen=True)
class Intervalo:
    inicio: datetime
    fim: datetime
    pontos: float
    ue: float
    modelo: str

    @property
    def por_ponto(self) -> float:
        return self.ue / self.pontos


@dataclass(frozen=True)
class Semana:
    inicio: date  # a segunda-feira
    modelo: str
    por_ponto: float  # mediana dos intervalos
    intervalos: int


def _numero(v) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else None


def _ultima_linha(arquivo: Path) -> dict | None:
    try:
        with arquivo.open('rb') as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 4096))
            for linha in reversed(f.read().splitlines()):
                try:
                    return json.loads(linha)
                except ValueError:
                    continue
    except OSError:
        pass
    return None


def _avanca(nova: dict, ultima: dict | None) -> bool:
    """A porcentagem só sobe dentro de uma janela. Uma conversa parada repete a medida da última resposta dela, que pode
    ser velha: só conta uma leitura que traz janela mais nova ou porcentagem maior que a última gravada."""
    if not ultima:
        return True
    def compara(valor, renova, valor_antes, renova_antes) -> int:
        if renova is None or renova_antes is None or renova != renova_antes:
            return 0 if renova is None or renova_antes is None else (1 if renova > renova_antes else -1)
        return 1 if (valor or 0) > (valor_antes or 0) else 0
    h5 = compara(nova['h5'], nova['h5_renova'], ultima.get('h5'), _numero(ultima.get('h5_renova')))
    sem = compara(nova['sem'], nova['sem_renova'], ultima.get('sem'), _numero(ultima.get('sem_renova')))
    return h5 >= 0 and sem >= 0 and (h5 > 0 or sem > 0)


def gravar(dados: dict, arquivo: Path, quando: datetime) -> str:
    """Guarda a leitura se a porcentagem mudou e devolve o texto da barra de status ('' sem leitura)."""
    limites = dados.get('rate_limits') if isinstance(dados, dict) else None
    janela = limites.get('five_hour') if isinstance(limites, dict) else None
    semana = limites.get('seven_day') if isinstance(limites, dict) else None
    h5 = _numero(janela.get('used_percentage')) if isinstance(janela, dict) else None
    if h5 is None:
        return ''
    sem = _numero(semana.get('used_percentage')) if isinstance(semana, dict) else None
    modelo = dados.get('model', {}).get('id', '') if isinstance(dados.get('model'), dict) else ''
    linha = {'ts': quando.isoformat(), 'h5': h5, 'h5_renova': _numero(janela.get('resets_at')), 'sem': sem,
             'sem_renova': _numero(semana.get('resets_at')) if isinstance(semana, dict) else None, 'modelo': str(modelo)[:80]}
    if _avanca(linha, _ultima_linha(arquivo)):
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        with arquivo.open('a', encoding='utf-8') as f:
            f.write(json.dumps(linha) + '\n')
    return f'5h {round(h5)}%' + (f' | semana {round(sem)}%' if sem is not None else '')


def ler(arquivo: Path = ARQUIVO) -> list[Leitura]:
    leituras = []
    try:
        linhas = arquivo.read_text(encoding='utf-8').splitlines()
    except OSError:
        return []
    for texto in linhas:
        try:
            d = json.loads(texto)
            renova, renova_sem = _numero(d.get('h5_renova')), _numero(d.get('sem_renova'))
            leituras.append(Leitura(ts=datetime.fromisoformat(d['ts']), h5=float(d['h5']),
                                    h5_renova=datetime.fromtimestamp(renova, timezone.utc) if renova else None,
                                    sem=_numero(d.get('sem')),
                                    sem_renova=datetime.fromtimestamp(renova_sem, timezone.utc) if renova_sem else None, modelo=str(d.get('modelo', ''))))
        except (ValueError, KeyError, TypeError, AttributeError):
            continue  # linha estragada: as outras valem
    return sorted(leituras, key=lambda l: l.ts)


def cambio(leituras: list[Leitura], eventos: list[Evento]) -> list[Intervalo]:
    """Cada par de leituras seguidas da mesma janela de 5 horas que subiu o bastante, com gasto de um modelo só."""
    # Defesa para arquivos antigos: dentro de uma janela, só leituras que sobem.
    limpas: list[Leitura] = []
    for l in leituras:
        if limpas and limpas[-1].h5_renova == l.h5_renova and l.h5 <= max(x.h5 for x in limpas if x.h5_renova == l.h5_renova):
            continue
        limpas.append(l)
    saida = []
    for a, b in zip(limpas, limpas[1:]):
        pontos = b.h5 - a.h5
        if a.h5_renova is None or a.h5_renova != b.h5_renova or pontos < MIN_PONTOS:
            continue
        por_modelo: dict[str, float] = defaultdict(float)
        for e in eventos:
            if a.ts < e.ts <= b.ts:
                por_modelo[e.modelo] += e.ue
        total = sum(por_modelo.values())
        if total <= 0:  # a porcentagem subiu por uso que este computador não vê (outro aparelho, o chat do site)
            continue
        modelo, ue = max(por_modelo.items(), key=lambda x: x[1])
        if ue / total >= MIN_MODELO:
            saida.append(Intervalo(inicio=a.ts, fim=b.ts, pontos=pontos, ue=total, modelo=modelo))
    return saida


def por_semana(intervalos: list[Intervalo]) -> list[Semana]:
    grupos: dict[tuple[date, str], list[float]] = defaultdict(list)
    for i in intervalos:
        dia = i.fim.astimezone().date()
        grupos[(dia - timedelta(days=dia.weekday()), i.modelo)].append(i.por_ponto)
    return [Semana(inicio=s, modelo=m, por_ponto=statistics.median(v), intervalos=len(v)) for (s, m), v in sorted(grupos.items())]
