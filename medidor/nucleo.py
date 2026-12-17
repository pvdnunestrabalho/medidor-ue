"""Leitura dos registros do Claude Code e cálculo da UE (Unidade de Esforço).

1 UE = US$ 0,01 de preço de API. Cada tipo de token pesa pelo que custa no modelo que o gerou,
porque é isso que pesa nos limites: ler 1 milhão de tokens de cache custa bem menos que escrever 1 milhão.
"""
from __future__ import annotations

import bisect
import json
import re
import statistics
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone, tzinfo
from pathlib import Path

from .historico import TABELAS, Historico

# Dólares por milhão de tokens: (entrada, saída, leitura de cache). Escrita de cache: 1,25x a entrada (5 min) e 2x (1 h).
# Mais específico primeiro; o nome do modelo é comparado por trecho.
# atalho: Haiku 5.5 custa o dobro acima de 100 mil tokens de prompt e isso não entra; atualizar se os preços mudarem.
PRECOS: list[tuple[str, tuple[float, float, float]]] = [
    ('fable-5-2', (8, 40, 0.2)),
    ('mythos-5-2', (8, 40, 0.2)),
    ('fable-5', (10, 50, 1.0)),
    ('mythos-5', (10, 50, 1.0)),
    ('opus-5-5', (4, 20, 0.2)),
    ('opus-5', (5, 25, 0.5)),
    ('opus-4', (5, 25, 0.5)),
    ('sonnet-5-5', (2, 10, 0.1)),
    ('sonnet-5', (2, 10, 0.2)),
    ('sonnet-4', (3, 15, 0.3)),
    ('haiku-5-5', (0.1, 0.5, 0.01)),
    ('haiku-4', (1, 5, 0.1)),
    # Apelidos sem versão ("opus", "sonnet") usam o modelo atual da família.
    ('fable', (8, 40, 0.2)),
    ('opus', (4, 20, 0.2)),
    ('sonnet', (2, 10, 0.1)),
    ('haiku', (0.1, 0.5, 0.01)),
]

BLOCO = timedelta(hours=5)
SEMANA = timedelta(days=7)

# Aviso que o Claude Code grava quando o limite é atingido, ex.:
# "You've hit your 5-hour limit · resets 3:40am (America/Sao_Paulo)"
# "You've hit your weekly limit · resets Dec 3, 2am (America/Sao_Paulo)"
_AVISO = re.compile(r"hit your (5-hour|weekly) limit\W+resets ([^(]+?)\s*(?:\(|$)")
_HORA = re.compile(r'^(?:([A-Z][a-z]{2}) (\d{1,2}), )?(\d{1,2})(?::(\d{2}))?\s*(am|pm)$')
_MESES = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']


def _n(u: dict, k: str) -> int:
    v = u.get(k)
    return v if isinstance(v, int) else 0


def preco(modelo: str) -> tuple[float, float, float] | None:
    m = (modelo or '').lower()
    return next((p for chave, p in PRECOS if chave in m), None)


def calcular_ue(usage: dict, modelo: str) -> float:
    p = preco(modelo)
    if p is None:
        return 0.0
    entrada, saida, leitura = p
    cc = usage.get('cache_creation') if isinstance(usage.get('cache_creation'), dict) else {}
    h1 = _n(cc, 'ephemeral_1h_input_tokens')
    m5 = _n(cc, 'ephemeral_5m_input_tokens')
    resto = max(_n(usage, 'cache_creation_input_tokens') - h1 - m5, 0)  # sem detalhe: conta como 5 min
    dolares = (_n(usage, 'input_tokens') * entrada
               + _n(usage, 'output_tokens') * saida
               + _n(usage, 'cache_read_input_tokens') * leitura
               + h1 * entrada * 2
               + (m5 + resto) * entrada * 1.25) / 1e6
    return dolares * 100


@dataclass
class Evento:
    ts: datetime
    sessao: str
    projeto: str
    modelo: str
    ue: float
    tokens: int
    acoes: int = 0


def _tokens(u: dict) -> int:
    return sum(_n(u, k) for k in ('input_tokens', 'output_tokens', 'cache_read_input_tokens', 'cache_creation_input_tokens'))


def _projeto(cwd: str) -> str:
    return cwd.replace('\\', '/').rstrip('/').rsplit('/', 1)[-1] if cwd else '?'


@dataclass(frozen=True)
class Batida:
    """Uma vez em que o limite foi atingido: quando, qual ('5h' ou 'semana') e quando ele renova."""
    ts: datetime
    tipo: str
    renova: datetime


def ler_batida(texto: str, quando: datetime, tz: tzinfo | None = None) -> tuple[str, datetime] | None:
    """Do aviso de limite tira o tipo e o horário de renovação (o primeiro depois de `quando`)."""
    m = _AVISO.search(texto or '')
    if not m:
        return None
    h = _HORA.match(m.group(2).strip())
    if not h:
        return None
    mes, dia, hora, minuto, ampm = h.groups()
    hora = int(hora) % 12 + (12 if ampm == 'pm' else 0)
    local = quando.astimezone(tz)
    try:
        return ('5h' if m.group(1) == '5-hour' else 'semana'), _renovacao(local, mes, dia, hora, int(minuto or 0))
    except ValueError:  # "Dec 32", "3:75am": aviso estranho é ignorado em vez de travar a leitura
        return None


def _renovacao(local: datetime, mes: str | None, dia: str | None, hora: int, minuto: int) -> datetime:
    if mes:
        r = local.replace(month=_MESES.index(mes) + 1, day=int(dia), hour=hora, minute=minuto, second=0, microsecond=0)
        if r < local - timedelta(days=1):  # virada de ano: "Jan 2" visto em dezembro
            r = r.replace(year=r.year + 1)
    else:
        r = local.replace(hour=hora, minute=minuto, second=0, microsecond=0)
        if r <= local:
            r += timedelta(days=1)
    return r


def _plausivel(t: datetime) -> datetime:
    """Uma data absurda (ano 26, 3026) quebraria as somas por dia e, guardada, a tela para sempre."""
    if t.tzinfo is None or not 2020 <= t.year <= 2100:
        raise ValueError(f'data fora do esperado: {t}')
    return t


def _quando(d: dict) -> datetime | None:
    try:
        t = datetime.fromisoformat(d['timestamp'].replace('Z', '+00:00'))
        return _plausivel((t if t.tzinfo else t.replace(tzinfo=timezone.utc)).astimezone(timezone.utc))
    except (ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return None


def _txt(v) -> str:
    """Texto que o histórico consegue gravar: None vira '' e caractere inválido é trocado."""
    return str(v or '').encode('utf-8', 'replace').decode('utf-8')


class Leitor:
    """Lê os .jsonl de ~/.claude/projects só no que foi acrescentado desde a última leitura.

    Com `historico`, o que já foi lido fica guardado nesse arquivo e continua contando se a conversa for apagada."""

    def __init__(self, pasta: Path, tz: tzinfo | None = None, historico: Path | None = None):
        self.pasta = Path(pasta)
        self.tz = tz
        self._historico = Historico(historico) if historico else None
        self._carregado = False
        self._ilegiveis: set[tuple] = set()
        self._batidas: dict[tuple, Batida] = {}
        self._pos: dict[Path, int] = {}
        self._por_chave: dict[tuple, Evento] = {}
        self._linhas: set[str] = set()      # identificador de cada linha já lida (sessão retomada copia o histórico)
        self._novos: dict[str, list[tuple]] = {t: [] for t in TABELAS}
        self.sem_preco: dict[str, int] = {}  # modelos fora da tabela PRECOS: valem 0 UE até entrarem nela

    @property
    def aviso(self) -> str | None:
        if self._historico and self._historico.aviso:
            return self._historico.aviso
        n = len(self._ilegiveis)
        return f'{n} {"registro" if n == 1 else "registros"} do histórico não puderam ser lidos e ficaram de fora.' if n else None

    def atualizar(self) -> list[Evento]:
        if not self._carregado:  # o guardado entra antes, para as linhas já contadas serem reconhecidas
            self._sincronizar()
            self._carregado = True
        if self.pasta.is_dir():
            for arq in self.pasta.rglob('*.jsonl'):
                try:
                    self._ler(arq)
                except OSError:
                    continue  # arquivo em uso ou apagado: tenta de novo na próxima leitura
        self._sincronizar()
        if self._historico:
            self._historico.copiar()
        return [e for _, e in sorted(self._por_chave.items(), key=lambda x: (x[1].ts, x[0]))]

    def _sincronizar(self) -> None:
        novos, self._novos = self._novos, {t: [] for t in TABELAS}
        if self._historico:
            lidos = self._historico.sincronizar(novos)
            for t, somar in (('pedidos', self._pedido), ('acoes', self._acoes), ('avisos', self._batida)):
                for linha in lidos[t]:
                    try:
                        somar(linha)
                    except (ValueError, TypeError):  # um registro estragado não pode esconder os outros
                        self._ilegiveis.add((t, linha))

    @property
    def batidas(self) -> list[Batida]:
        return sorted(self._batidas.values(), key=lambda b: b.ts)

    def _ler(self, arq: Path) -> None:
        tamanho = arq.stat().st_size
        pos = self._pos.get(arq, 0)
        if tamanho == pos:
            return
        with arq.open('rb') as f:
            if pos:
                f.seek(pos - 1)
                if tamanho < pos or f.read(1) != b'\n':  # arquivo reescrito: relê; a chave evita contar duas vezes
                    pos = 0
            f.seek(pos)
            dados = f.read(tamanho - pos)
        fim = dados.rfind(b'\n')
        if fim < 0:
            return  # linha ainda sendo escrita
        self._pos[arq] = pos + fim + 1
        for bruta in dados[:fim].split(b'\n'):
            onde = f'{arq.name}@{pos}'
            pos += len(bruta) + 1
            if b'hit your' in bruta and b'isApiErrorMessage' in bruta and self._ler_aviso(bruta, onde):
                continue
            if b'"usage"' in bruta:
                self._ler_uso(bruta, onde)

    def _ler_aviso(self, bruta: bytes, onde: str) -> bool:
        """True se a linha era um aviso de limite. Resposta que só cita o texto do aviso volta False e conta como uso."""
        try:
            d = json.loads(bruta)
            if d.get('isApiErrorMessage') is not True:
                return False
            texto = ' '.join(c.get('text', '') for c in d['message']['content'] if isinstance(c, dict))
        except (ValueError, KeyError, TypeError, AttributeError):
            return False
        quando = _quando(d)
        lido = quando and ler_batida(texto, quando, self.tz)
        if not lido:
            return False
        linha = (_txt(d.get('uuid')) or onde, quando.isoformat(), lido[0], lido[1].astimezone(timezone.utc).isoformat())
        if self._batida(linha):
            self._novos['avisos'].append(linha)
        return True

    def _ler_uso(self, bruta: bytes, onde: str) -> None:
        try:
            d = json.loads(bruta)
        except ValueError:
            return
        msg = d.get('message')
        quando = _quando(d)
        if not isinstance(msg, dict) or not isinstance(msg.get('usage'), dict) or quando is None:
            return
        u = msg['usage']
        cc = u.get('cache_creation') if isinstance(u.get('cache_creation'), dict) else {}
        contagens = (_n(u, 'input_tokens'), _n(u, 'output_tokens'), _n(u, 'cache_read_input_tokens'), _n(u, 'cache_creation_input_tokens'),
                     _n(cc, 'ephemeral_5m_input_tokens'), _n(cc, 'ephemeral_1h_input_tokens'))
        chave = (_txt(msg.get('id')), _txt(d.get('requestId')))
        pedido = (*chave, quando.isoformat(), _txt(d.get('sessionId')) or '?', _txt(_projeto(str(d.get('cwd') or ''))),
                  _txt(msg.get('model')), *(max(0, min(v, 2 ** 53)) for v in contagens))
        if self._pedido(pedido):  # o mesmo pedido aparece uma vez por bloco de conteúdo; só o primeiro conta
            self._novos['pedidos'].append(pedido)
        conteudo = msg.get('content') if isinstance(msg.get('content'), list) else []
        n = sum(1 for c in conteudo if isinstance(c, dict) and c.get('type') == 'tool_use')
        acoes = (_txt(d.get('uuid')) or onde, *chave, n)
        if n and self._acoes(acoes):
            self._novos['acoes'].append(acoes)

    # As três formas de somar valem para o que vem dos .jsonl e do histórico; True se era novidade.
    def _pedido(self, linha: tuple) -> bool:
        id_, req, ts, sessao, projeto, modelo, entrada, saida, leitura, escrita, escrita_5m, escrita_1h = linha
        if (id_, req) in self._por_chave:
            return False
        u = {'input_tokens': entrada, 'output_tokens': saida, 'cache_read_input_tokens': leitura, 'cache_creation_input_tokens': escrita,
             'cache_creation': {'ephemeral_5m_input_tokens': escrita_5m, 'ephemeral_1h_input_tokens': escrita_1h}}
        if preco(modelo) is None and modelo and not modelo.startswith('<'):
            self.sem_preco[modelo] = self.sem_preco.get(modelo, 0) + 1
        self._por_chave[id_, req] = Evento(_plausivel(datetime.fromisoformat(ts)), sessao, projeto, modelo, calcular_ue(u, modelo), _tokens(u))
        return True

    def _acoes(self, linha: tuple) -> bool:
        onde, id_, req, n = linha
        if onde in self._linhas or (id_, req) not in self._por_chave:
            return False
        self._por_chave[id_, req].acoes += n
        self._linhas.add(onde)
        return True

    def _batida(self, linha: tuple) -> bool:
        onde, ts, tipo, renova = linha
        if onde in self._linhas:
            return False
        b = Batida(_plausivel(datetime.fromisoformat(ts)), tipo, _plausivel(datetime.fromisoformat(renova)))
        self._linhas.add(onde)  # só depois de validar: um registro ilegível não bloqueia o mesmo aviso na conversa
        chave = (b.tipo, b.renova)  # o aviso se repete a cada nova tentativa na mesma janela: vale a primeira
        if chave not in self._batidas or b.ts < self._batidas[chave].ts:
            self._batidas[chave] = b
        return True


@dataclass
class Bloco:
    inicio: datetime
    fim: datetime
    ue: float = 0.0


def blocos_5h(eventos: list[Evento]) -> list[Bloco]:
    """Janelas de 5 h: abrem no múltiplo de 10 min da primeira mensagem depois que a anterior acabou
    (regra conferida com 15 renovações reais em 2026-12-03)."""
    blocos: list[Bloco] = []
    for e in sorted(eventos, key=lambda e: e.ts):
        if not blocos or e.ts >= blocos[-1].fim:
            ini = e.ts.replace(minute=e.ts.minute // 10 * 10, second=0, microsecond=0)
            blocos.append(Bloco(ini, ini + BLOCO))
        blocos[-1].ue += e.ue
    return blocos


def semana(eventos: list[Evento], agora: datetime, renovacao: tuple[int, int] | None,
           tz: tzinfo | None = None) -> tuple[float, datetime, datetime | None]:
    """UE da semana. renovacao=(dia_da_semana 0=segunda, hora) no fuso tz; sem ela, últimos 7 dias corridos."""
    if renovacao is None:
        inicio, fim = agora - timedelta(days=7), None
    else:
        dia, hora = renovacao
        local = agora.astimezone(tz)
        inicio = (local - timedelta(days=(local.weekday() - dia) % 7)).replace(hour=hora, minute=0, second=0, microsecond=0)
        if inicio > local:
            inicio -= timedelta(days=7)
        fim = inicio + timedelta(days=7)
    return sum(e.ue for e in eventos if inicio <= e.ts <= agora), inicio, fim


def referencia(passados: list[float], medidos: list[float]) -> tuple[float | None, str]:
    """Teto da barra: a mediana das últimas 5 batidas medidas ou, sem nenhuma, o seu maior gasto."""
    if medidos:
        return statistics.median(medidos[-5:]), 'medido'
    if passados:
        return max(passados), 'recorde'
    return None, 'sem dados'


@dataclass
class Medida:
    """Quanto você tinha gasto na janela quando bateu o limite: é o tamanho do limite naquele momento."""
    ts: datetime
    tipo: str
    ue: float


def medir(eventos: list[Evento], batidas: list[Batida]) -> list[Medida]:
    """Eventos chegam ordenados: somas acumuladas + bisect deixam cada batida em O(log n).
    Janela que começa antes do primeiro registro fica de fora: a soma sairia menor que o limite real."""
    if not eventos:
        return []
    tss = [e.ts for e in eventos]
    acum = [0.0]
    for e in eventos:
        acum.append(acum[-1] + e.ue)
    medidas = []
    for b in batidas:
        inicio = b.renova - (BLOCO if b.tipo == '5h' else SEMANA)
        if inicio < tss[0]:
            continue
        i, j = bisect.bisect_left(tss, inicio), bisect.bisect_right(tss, b.ts)
        medidas.append(Medida(b.ts, b.tipo, acum[j] - acum[i]))
    return medidas


def renovacao_detectada(batidas: list[Batida], tz: tzinfo | None = None) -> tuple[int, int] | None:
    """(dia da semana, hora) em que o limite semanal renova, tirado do último aviso semanal."""
    semanais = [b for b in batidas if b.tipo == 'semana']
    if not semanais:
        return None
    r = semanais[-1].renova.astimezone(tz)
    return r.weekday(), r.hour


ESTAVEL = 7  # variação menor que isso, em %, conta como estável
MIN_BATIDAS = 2  # com uma batida de cada lado, uma janela fora da curva decidiria o veredito


@dataclass
class Tendencia:
    recente: float | None   # mediana das batidas dos últimos 7 dias
    base: float | None      # mediana das batidas das 3 semanas anteriores
    n_recente: int
    n_base: int

    @property
    def variacao(self) -> float | None:
        return 100 * (self.recente / self.base - 1) if self.recente is not None and self.base else None

    @property
    def veredito(self) -> str:
        v = self.variacao
        if v is None or self.n_recente < MIN_BATIDAS or self.n_base < MIN_BATIDAS:
            return 'poucos dados'
        return 'estável' if abs(v) < ESTAVEL else 'caiu' if v < 0 else 'subiu'


def tendencia(medidas: list[Medida], tipo: str, agora: datetime) -> Tendencia:
    """Compara o tamanho do limite nos últimos 7 dias com as 3 semanas anteriores (medianas: uma batida fora da curva não decide)."""
    ms = [m for m in medidas if m.tipo == tipo]
    rec = [m.ue for m in ms if agora - SEMANA <= m.ts <= agora]
    base = [m.ue for m in ms if agora - 4 * SEMANA <= m.ts < agora - SEMANA]
    med = lambda xs: statistics.median(xs) if xs else None  # noqa: E731
    return Tendencia(med(rec), med(base), len(rec), len(base))


@dataclass
class Sessao:
    sessao: str
    projeto: str
    inicio: datetime
    fim: datetime
    ue: float
    tokens: int
    acoes: int
    modelos: set


def sessoes(eventos: list[Evento]) -> list[Sessao]:
    por: dict[str, Sessao] = {}
    for e in sorted(eventos, key=lambda e: e.ts):
        s = por.get(e.sessao)
        if s is None:
            por[e.sessao] = Sessao(e.sessao, e.projeto, e.ts, e.ts, e.ue, e.tokens, e.acoes, {e.modelo})
        else:
            s.fim, s.ue, s.tokens, s.acoes = e.ts, s.ue + e.ue, s.tokens + e.tokens, s.acoes + e.acoes
            s.modelos.add(e.modelo)
    return sorted(por.values(), key=lambda s: s.fim, reverse=True)


FORMATOS = {'dia': '%Y-%m-%d', 'mes': '%Y-%m', 'ano': '%Y'}


def agregar(eventos: list[Evento], por: str, tz: tzinfo | None = None) -> dict[str, float]:
    tot: dict[str, float] = defaultdict(float)
    for e in eventos:
        tot[e.ts.astimezone(tz).strftime(FORMATOS[por])] += e.ue
    return dict(sorted(tot.items()))


def agora() -> datetime:
    return datetime.now(timezone.utc)
