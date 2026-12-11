"""A porcentagem oficial do plano e quanto trabalho cabe em 1 ponto dela.

A barra de status do Claude Code recebe a porcentagem real das janelas de 5 horas e da semana. O script barra_status.py
grava cada mudança aqui (oficial.jsonl). Cruzando com o gasto em UE das mesmas horas, sai quanto vale 1 ponto: se esse valor
cai com o mesmo modelo, o limite encolheu; se fica parado, mudou só o jeito de usar.
"""
from __future__ import annotations

import bisect
import json
import math
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .nucleo import Evento

ARQUIVO = Path.home() / '.medidor-ue' / 'oficial.jsonl'
DURACAO = {'h5': 5 * 3600, 'sem': 7 * 86400}  # segundos de cada janela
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


def _numero(v) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else None


def _pct(v) -> float | None:
    """Porcentagem só vale de 0 a 100: o Claude Code já mandou o horário de renovação (epoch) nesse campo."""
    n = _numero(v)
    return n if n is not None and 0 <= n <= 100 else None


def _epoch(v) -> float | None:
    """Horário de renovação em segundos Unix; valor absurdo (milissegundos, lixo) vira None em vez de quebrar a leitura."""
    n = _numero(v)
    return n if n is not None and 0 < n < 1e11 else None


def _mesma_janela(renova: float, renova_antes: float, chave: str) -> bool:
    """A janela seguinte renova pelo menos 5 h (ou 7 dias) depois da anterior: horários mais próximos que isso são a
    mesma janela. Cobre o resets_at que varia 1 s e a leitura digitada, cuja renovação o medidor calcula por conta própria."""
    return abs(renova - renova_antes) < DURACAO[chave]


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
    def compara(chave: str) -> int:
        """1: avança; 0: nada novo; -1: leitura de uma janela mais velha que a já gravada."""
        renova, renova_antes = nova[f'{chave}_renova'], _epoch(ultima.get(f'{chave}_renova'))
        if renova is None or nova[chave] is None:
            return 0
        if renova_antes is None:
            return 1
        if _mesma_janela(renova, renova_antes, chave):
            return 1 if nova[chave] > (_pct(ultima.get(chave)) or 0) else 0
        return 1 if renova > renova_antes else -1
    h5, sem = compara('h5'), compara('sem')
    return h5 >= 0 and sem >= 0 and (h5 > 0 or sem > 0)


def gravar(dados: dict, arquivo: Path, quando: datetime) -> str:
    """Guarda a leitura se a porcentagem mudou e devolve o texto da barra de status ('' sem leitura)."""
    limites = dados.get('rate_limits') if isinstance(dados, dict) else None
    janela = limites.get('five_hour') if isinstance(limites, dict) else None
    semana = limites.get('seven_day') if isinstance(limites, dict) else None
    h5 = _pct(janela.get('used_percentage')) if isinstance(janela, dict) else None
    if h5 is None:
        return ''
    sem = _pct(semana.get('used_percentage')) if isinstance(semana, dict) else None
    modelo = dados.get('model', {}).get('id', '') if isinstance(dados.get('model'), dict) else ''
    linha = {'ts': quando.isoformat(), 'h5': h5, 'h5_renova': _epoch(janela.get('resets_at')), 'sem': sem,
             'sem_renova': _epoch(semana.get('resets_at')) if isinstance(semana, dict) else None, 'modelo': str(modelo)[:80]}
    _anexar(linha, arquivo)
    return f'5h {round(h5)}%' + (f' | semana {round(sem)}%' if sem is not None else '')


def _anexar(linha: dict, arquivo: Path) -> bool:
    if not _avanca(linha, _ultima_linha(arquivo)):
        return False
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    with arquivo.open('a', encoding='utf-8') as f:
        f.write(json.dumps(linha) + '\n')
    return True


def registrar(h5: float, sem: float | None, h5_renova: datetime | None, sem_renova: datetime | None,
              arquivo: Path, quando: datetime) -> bool:
    """Leitura digitada da tela Configurações > Uso, para quando a barra de status não roda (o app de desktop).
    As renovações vêm das janelas que o medidor calcula. False se o número é inválido ou mais baixo que o já gravado."""
    h5, sem = _pct(h5), _pct(sem)
    if h5 is None or h5_renova is None:
        return False
    if sem_renova is None:  # sem saber quando a semana renova, a leitura semanal não teria janela
        sem = None
    linha = {'ts': quando.isoformat(), 'h5': h5, 'h5_renova': h5_renova.timestamp(), 'sem': sem,
             'sem_renova': sem_renova.timestamp() if sem is not None else None, 'modelo': 'manual'}
    return _anexar(linha, arquivo)


def ler(arquivo: Path = ARQUIVO) -> list[Leitura]:
    leituras = []
    try:
        linhas = arquivo.read_text(encoding='utf-8').splitlines()
    except OSError:
        return []
    for texto in linhas:
        try:
            d = json.loads(texto)
            renova, renova_sem = _epoch(d.get('h5_renova')), _epoch(d.get('sem_renova'))
            h5 = _pct(d['h5'])
            if h5 is None:
                continue
            leituras.append(Leitura(ts=datetime.fromisoformat(d['ts']), h5=h5,
                                    h5_renova=datetime.fromtimestamp(renova, timezone.utc) if renova else None,
                                    sem=_pct(d.get('sem')),
                                    sem_renova=datetime.fromtimestamp(renova_sem, timezone.utc) if renova_sem else None, modelo=str(d.get('modelo', ''))))
        except (ValueError, KeyError, TypeError, AttributeError, OverflowError, OSError):
            continue  # linha estragada: as outras valem
    return sorted(leituras, key=lambda l: l.ts)


def cambio(leituras: list[Leitura], eventos: list[Evento], janela: str = '5h') -> list[Intervalo]:
    """Quanto a % da janela ('5h' ou 'semana') subiu entre leituras, acumulando até dar MIN_PONTOS, contra a UE gasta no
    mesmo trecho. Só entram trechos com gasto de um modelo só. `eventos` vem ordenado por horário."""
    chave = 'h5' if janela == '5h' else 'sem'
    dur = timedelta(seconds=DURACAO[chave])

    def campos(l: Leitura) -> tuple[float | None, datetime | None]:
        return (l.h5, l.h5_renova) if chave == 'h5' else (l.sem, l.sem_renova)

    # Só leituras que avançam: dentro de uma janela a % só sobe; leitura velha ou de janela anterior é descartada.
    limpas: list[Leitura] = []
    atual, maior = None, -1.0
    for l in leituras:
        pct, renova = campos(l)
        if pct is None or renova is None:
            continue
        if atual is not None and abs(renova - atual) < dur:
            if pct <= maior:
                continue
        elif atual is not None and renova < atual:
            continue
        else:
            atual = renova
        maior = pct
        limpas.append(l)

    tss = [e.ts for e in eventos]
    saida, a = [], None
    for b in limpas:
        if a is None or abs(campos(b)[1] - campos(a)[1]) >= dur:
            a = b
            continue
        pontos = campos(b)[0] - campos(a)[0]
        if pontos < MIN_PONTOS:
            continue
        # em 100% o medidor para: o gasto depois disso não sobe pontos e inflaria a conta
        if campos(b)[0] < 100:
            por_modelo: dict[str, float] = defaultdict(float)
            for e in eventos[bisect.bisect_right(tss, a.ts):bisect.bisect_right(tss, b.ts)]:
                por_modelo[e.modelo] += e.ue
            total = sum(por_modelo.values())
            # sem gasto local, a % subiu por uso que este PC não vê (outro aparelho, o site)
            if total > 0:
                modelo, ue = max(por_modelo.items(), key=lambda x: x[1])
                if ue / total >= MIN_MODELO:
                    saida.append(Intervalo(inicio=a.ts, fim=b.ts, pontos=pontos, ue=total, modelo=modelo))
        a = b
    return saida
