"""Aba Principal: quanto valem, em UE, a janela de 5 h e a semana, como um gráfico de bolsa só de linhas.

Só as batidas são medidas. Traço cheio liga duas medições; tracejado é onde não há medição.
"""
from __future__ import annotations

import tkinter as tk
from datetime import date, datetime, time, timedelta
from tkinter import ttk

from .mercado import PERIODOS, Cotacao, cotacao
from .nucleo import Evento, Medida, agora
from .resumo import fmt

CARTAO, TEXTO, APAGADO, GRADE = '#20232b', '#e6e6e6', '#8b909a', '#2c303a'
SOBE, DESCE, USO = '#5fd38d', '#ff6b6b', '#7fb2ff'
ATIVOS = {'5h': 'JANELA DE 5H', 'semana': 'SEMANA'}


def seta(v: float) -> str:
    return ('▲ +' if v > 0 else '▼ ' if v < 0 else '■ ') + f'{v:.1f}%'.replace('.', ',')


def segmentos(c: Cotacao, fim: datetime) -> list[tuple[datetime, float, datetime, float, bool]]:
    """Trechos da linha (t0, v0, t1, v1, medido). `medido` só entre duas batidas reais."""
    nos = [(p.ts, p.ue, True) for p in c.pontos]
    if not nos or nos[0][0] > c.inicio:
        nos.insert(0, (c.inicio, c.abertura, False))
    nos.append((fim, c.atual, False))
    return [(t0, v0, t1, v1, r0 and r1) for (t0, v0, r0), (t1, v1, r1) in zip(nos, nos[1:])]


def situacao(medidas: list[Medida], tipo: str, fim: datetime, periodo: str) -> str | None:
    """Por que não dá para falar em variação no período, ou None se dá."""
    serie = sorted((x.ts for x in medidas if x.tipo == tipo and x.ts <= fim))
    if not serie:
        return 'nenhuma medição ainda'
    ultima = f'{serie[-1].astimezone():%d/%m %H:%M}'
    if len(serie) == 1:
        return f'uma única medição, em {ultima}'
    duracao = PERIODOS[periodo]
    if duracao and serie[-1] < fim - duracao:
        return f'sem medição em {periodo}; a última foi em {ultima}'
    return None


def uso_por_dia(por_dia: dict[str, float], ini: datetime, fim: datetime) -> list[tuple[date, float]]:
    """UE de cada dia do período, com zero nos dias sem uso. O primeiro dia entra inteiro."""
    d0, d1 = ini.astimezone().date(), fim.astimezone().date()
    dias = [d0 + timedelta(days=i) for i in range((d1 - d0).days + 1)]
    return [(d, por_dia.get(d.isoformat(), 0.0)) for d in dias]


class Mercado(ttk.Frame):
    def __init__(self, pai):
        super().__init__(pai, style='Cartao.TFrame', padding=10)
        self.ativo, self.periodo = '5h', '1M'
        self.medidas: list[Medida] = []
        self.eventos: list[Evento] = []
        self.por_dia: dict[str, float] = {}
        self._pontos_tela: list[tuple[float, float, datetime, float]] = []
        self._info = ''
        self._mouse_x: float | None = None

        topo = tk.Frame(self, bg=CARTAO)
        topo.pack(fill='x')
        self.tickers = {}
        for chave, nome in ATIVOS.items():
            f = tk.Frame(topo, bg=CARTAO, cursor='hand2')
            f.pack(side='left', padx=(2, 28))
            titulo = tk.Label(f, text=nome, bg=CARTAO, font=('Segoe UI', 8, 'bold'), padx=0)
            preco = tk.Label(f, text='—', bg=CARTAO, font=('Segoe UI Semibold', 16), padx=0, pady=0)
            var = tk.Label(f, text='', bg=CARTAO, font=('Segoe UI', 9), padx=0)
            for el in (titulo, preco, var):
                el.pack(anchor='w')
            traco = tk.Frame(f, height=2)
            traco.pack(fill='x', pady=(2, 0))
            for el in (f, titulo, preco, var, traco):
                el.bind('<Button-1>', lambda e, k=chave: self.escolher(ativo=k))
            self.tickers[chave] = (titulo, preco, var, traco)

        self.botoes = {}
        caixa = tk.Frame(topo, bg=CARTAO)
        caixa.pack(side='right', anchor='s')
        for p in PERIODOS:
            f = tk.Frame(caixa, bg=CARTAO, cursor='hand2')
            f.pack(side='left', padx=8)
            b = tk.Label(f, text=p, bg=CARTAO, font=('Segoe UI Semibold', 9), padx=2)
            b.pack()
            traco = tk.Frame(f, height=2)
            traco.pack(fill='x', pady=(2, 0))
            for el in (f, b, traco):
                el.bind('<Button-1>', lambda e, k=p: self.escolher(periodo=k))
            self.botoes[p] = (b, traco)

        self.cv = tk.Canvas(self, bg=CARTAO, highlightthickness=0)
        self.cv.pack(fill='both', expand=True, pady=(8, 0))
        self.cv.bind('<Configure>', lambda e: self.desenhar())
        self.cv.bind('<Motion>', self._mover)
        self.cv.bind('<Leave>', self._sair)

    def atualizar(self, medidas: list[Medida], eventos: list[Evento], por_dia: dict[str, float]):
        self.medidas, self.eventos, self.por_dia = medidas, eventos, por_dia
        self.desenhar()

    def escolher(self, ativo: str | None = None, periodo: str | None = None):
        self.ativo = ativo or self.ativo
        self.periodo = periodo or self.periodo
        self.desenhar()

    # ---------- desenho ----------
    def desenhar(self, w: int | None = None, h: int | None = None):
        now = agora()
        for chave, (titulo, preco, var, traco) in self.tickers.items():
            c = cotacao(self.medidas, chave, now, PERIODOS[self.periodo])
            escolhido = chave == self.ativo
            titulo.configure(fg=TEXTO if escolhido else APAGADO)
            preco.configure(text=f'{fmt(c.atual)} UE' if c else '—', fg=TEXTO if escolhido else APAGADO)
            if situacao(self.medidas, chave, now, self.periodo):
                n = sum(x.tipo == chave for x in self.medidas)
                var.configure(text='sem medição' if not n else 'uma medição só' if n == 1 else f'sem medição em {self.periodo}', fg=APAGADO)
            elif not c.abertura:
                var.configure(text='sem base para comparar', fg=APAGADO)
            else:
                var.configure(text=f'{seta(c.variacao)} em {self.periodo}', fg=SOBE if c.variacao >= 0 else DESCE)
            traco.configure(bg=TEXTO if escolhido else CARTAO)
        for p, (b, traco) in self.botoes.items():
            b.configure(fg=TEXTO if p == self.periodo else APAGADO)
            traco.configure(bg=TEXTO if p == self.periodo else CARTAO)

        self.cv.delete('all')
        self._pontos_tela = []
        w, h = w or max(self.cv.winfo_width(), 300), h or max(self.cv.winfo_height(), 120)
        c = cotacao(self.medidas, self.ativo, now, PERIODOS[self.periodo])
        if c is None:
            self.cv.create_text(w / 2, h / 2, fill=APAGADO, font=('Segoe UI', 10), justify='center',
                                text='Ainda não há medição deste limite.\nA linha começa na primeira vez que ele for atingido.')
            return
        self._grafico(c, now, w, h)
        self._mira()

    def _grafico(self, c: Cotacao, now: datetime, w: int, h: int):
        cv = self.cv
        esq, dir_, cima, vao, baixo = 12, 60, 26, 28, 22
        alt = h - cima - vao - baixo
        base_valor = cima + alt * 0.74
        topo_uso, base_uso = base_valor + vao, h - baixo
        # o eixo cobre o período desde o primeiro uso registrado; a linha só começa na primeira medição
        ini, duracao = c.inicio, PERIODOS[self.periodo]
        if self.eventos:
            uso0 = self.eventos[0].ts
            ini = min(ini, max(uso0, now - duracao) if duracao else uso0)
        span = max((now - ini).total_seconds(), 1)
        parado = situacao(self.medidas, self.ativo, now, self.periodo)
        cor = TEXTO if parado else SOBE if c.variacao >= 0 else DESCE

        def x(t: datetime) -> float:
            return esq + (w - esq - dir_) * (t - ini).total_seconds() / span

        folga = (c.maximo - c.minimo) * 0.08 or c.maximo * 0.05 or 1
        vmin, vmax = max(c.minimo - folga, 0), c.maximo + folga

        def y(v: float) -> float:
            return base_valor - (base_valor - cima) * (v - vmin) / (vmax - vmin)

        self._info = parado or f'mín {fmt(c.minimo)} · máx {fmt(c.maximo)} · {len(c.pontos)} {"medição" if len(c.pontos) == 1 else "medições"}'
        cv.create_text(w - dir_, 2, anchor='ne', fill=APAGADO, font=('Segoe UI', 9), text=self._info, tags='info')

        # grade; o valor atual fica em destaque no eixo e tira o rótulo que cairia em cima dele
        n = 4 if base_valor - cima >= 100 else 2
        for i in range(n + 1):
            v = vmin + (vmax - vmin) * i / n
            cv.create_line(esq, y(v), w - dir_, y(v), fill=GRADE)
            if abs(y(v) - y(c.atual)) > 14:
                cv.create_text(w - dir_ + 8, y(v), anchor='w', fill=APAGADO, font=('Segoe UI', 8), text=fmt(v))
        cv.create_text(w - dir_ + 8, y(c.atual), anchor='w', fill=cor, font=('Segoe UI Semibold', 9), text=fmt(c.atual))

        for t0, v0, t1, v1, medido in segmentos(c, now):
            if medido:
                cv.create_line(x(t0), y(v0), x(t1), y(v1), fill=cor, width=2, capstyle='round')
            else:
                cv.create_line(x(t0), y(v0), x(t1), y(v1), fill=cor, dash=(2, 4))
        for p in c.pontos:
            cv.create_oval(x(p.ts) - 3, y(p.ue) - 3, x(p.ts) + 3, y(p.ue) + 3, fill=cor, outline=CARTAO)
            self._pontos_tela.append((x(p.ts), y(p.ue), p.ts, p.ue))

        # uso por dia: um ponto ao meio-dia de cada dia, preso às bordas do período
        dias = uso_por_dia(self.por_dia, ini, now)
        maior = max(v for _, v in dias)
        uso = [(x(min(max(datetime.combine(d, time(12)).astimezone(), ini), now)),
                base_uso - (base_uso - topo_uso) * v / (maior or 1)) for d, v in dias]
        cv.create_line(esq, base_uso, w - dir_, base_uso, fill=GRADE)
        if len(uso) > 1:
            cv.create_line(*uso, fill=USO)
        if len(uso) <= 45:
            for ux, uy in uso:
                cv.create_oval(ux - 2, uy - 2, ux + 2, uy + 2, fill=USO, outline='')
        cv.create_text(esq, base_valor + 13, anchor='w', fill=USO, font=('Segoe UI', 8),
                       text=f'uso por dia · maior {fmt(maior)} UE')
        cv.create_text(w - dir_, base_valor + 13, anchor='e', fill=APAGADO, font=('Segoe UI', 8),
                       text='● medição   ─ liga duas medições   ┄ sem medição')

        formato = '%d/%m %Hh' if span <= 7 * 86400 else '%d/%m' if span <= 120 * 86400 else '%m/%Y'
        for i in range(6):
            t = ini + timedelta(seconds=span * i / 5)
            cv.create_text(x(t), h - 9, fill=APAGADO, font=('Segoe UI', 8), text=t.astimezone().strftime(formato),
                           anchor='w' if i == 0 else 'e' if i == 5 else 'center')

    def _mover(self, e):
        self._mouse_x = e.x
        self._mira()

    def _sair(self, _=None):
        self._mouse_x = None
        self._mira()

    def _mira(self):
        """Valor da medição mais perto do mouse; também roda a cada redesenho, para a atualização não apagá-lo."""
        cv = self.cv
        cv.delete('mira')
        cv.itemconfigure('info', text=self._info, fill=APAGADO)
        if self._mouse_x is None or not self._pontos_tela:
            return
        px, py, ts, ue = min(self._pontos_tela, key=lambda p: abs(p[0] - self._mouse_x))
        if abs(px - self._mouse_x) > 40:
            return
        cv.create_line(px, 22, px, cv.winfo_height() - 22, fill=APAGADO, dash=(2, 3), tags='mira')
        cv.create_oval(px - 5, py - 5, px + 5, py + 5, outline=TEXTO, width=2, tags='mira')
        cv.itemconfigure('info', text=f'{ts.astimezone():%d/%m %H:%M} · {fmt(ue)} UE', fill=TEXTO)
