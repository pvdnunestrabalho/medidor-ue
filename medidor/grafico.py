"""Os dois gráficos do Painel, no visual de bolsa.

PainelEu: quanto você gasta por dia. PainelClaude: quanto trabalho cabe em 1% do limite, como a cotação de um ativo.
Só as batidas são medidas: traço cheio liga duas medições; tracejado é onde não há medição.
"""
from __future__ import annotations

import tkinter as tk
from datetime import date, datetime, timedelta
from typing import Callable

from . import idioma
from .analise import ESTAVEL, Valor, comparar_uso, media_movel, serie_diaria, valor_1pct
from .idioma import tr
from .mercado import PERIODOS, Cotacao, cotacao
from .nucleo import Evento, Medida, agora
from .resumo import fmt

FUNDO, CARTAO, GRADE, TEXTO, APAGADO = '#0b0e14', '#121722', '#1f2633', '#e8ecf2', '#7d8699'
SOBE, DESCE, AMARELO, AZUL, ROXO, BARRA = '#26d07c', '#ff5c5c', '#f5c451', '#4da3ff', '#b48cff', '#1c2a3d'
FUNDO_VERDE, FUNDO_VERMELHO, FUNDO_NEUTRO = '#0f3324', '#3a1418', '#1a202b'
FONTE = 'Segoe UI'

# fundo e cor do texto de cada veredito: para o seu uso, cair é bom; para o valor de 1%, cair é ruim
TOM = {'bom': (FUNDO_VERDE, SOBE), 'ruim': (FUNDO_VERMELHO, DESCE), 'neutro': (FUNDO_NEUTRO, APAGADO)}

Ajuda = Callable[[tk.Misc, str], tk.Widget]  # cria o botão "?" de um conceito


def cor_variacao(v: float | None, ruim_se_sobe: bool) -> str:
    """Cinza quando não há variação ou ela é pequena demais para contar; senão vermelho se piorou, verde se melhorou."""
    if v is None or abs(v) < ESTAVEL:
        return APAGADO
    return DESCE if (v > 0) == ruim_se_sobe else SOBE


def chip(pai, texto: str, ao_clicar) -> tk.Label:
    el = tk.Label(pai, text=texto, font=(FONTE + ' Semibold', 8), padx=8, pady=2, cursor='hand2')
    el.bind('<Button-1>', lambda e: ao_clicar())
    marcar(el, False)
    return el


def marcar(el: tk.Label, ativo: bool) -> None:
    el.configure(fg=FUNDO if ativo else APAGADO, bg=AZUL if ativo else GRADE)


def rotulo(pai, texto='', fg=TEXTO, tam=9, negrito=False, bg=CARTAO, **kw) -> tk.Label:
    return tk.Label(pai, text=texto, fg=fg, bg=bg, font=(FONTE + (' Semibold' if negrito else ''), tam), **kw)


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
        return tr('sit_nenhuma')
    ultima = idioma.data(serie[-1], hora=True)
    if len(serie) == 1:
        return tr('sit_uma', d=ultima)
    duracao = PERIODOS[periodo]
    if duracao and serie[-1] < fim - duracao:
        return tr('sit_velha', p=idioma.periodo(periodo), d=ultima)
    return None


class Painel(tk.Frame):
    """Título com "?", subtítulo, faixa do veredito, uma linha de controles e o gráfico."""

    def __init__(self, pai, titulo: str, sub: str, chave_ajuda: str, ajuda: Ajuda | None):
        super().__init__(pai, bg=CARTAO, padx=12, pady=10)
        cab = tk.Frame(self, bg=CARTAO)
        cab.pack(fill='x')
        rotulo(cab, titulo, tam=11, negrito=True).pack(side='left')
        if ajuda:
            ajuda(cab, chave_ajuda).pack(side='left', padx=6)
        rotulo(self, sub, APAGADO, 8).pack(anchor='w')
        self.veredito = rotulo(self, '', tam=9, negrito=True, anchor='w', padx=8, pady=4, justify='left')
        self.veredito.pack(fill='x', pady=(6, 6))
        self.veredito.bind('<Configure>', lambda e: self.veredito.configure(wraplength=max(e.width - 16, 100)))
        self.controles = tk.Frame(self, bg=CARTAO)
        self.controles.pack(fill='x')
        self.cv = tk.Canvas(self, bg=CARTAO, highlightthickness=0, height=150)
        self.cv.pack(fill='both', expand=True, pady=(6, 0))
        self.cv.bind('<Configure>', lambda e: self.desenhar())
        self.cv.bind('<Motion>', self._mover)
        self.cv.bind('<Leave>', self._sair)
        self._mouse_x: float | None = None

    def mostrar_veredito(self, texto: str, tom: str):
        fundo, cor = TOM[tom]
        self.veredito.configure(text=texto, bg=fundo, fg=cor)

    def periodos(self, chaves, ao_clicar) -> dict[str, tk.Label]:
        caixa = tk.Frame(self.controles, bg=CARTAO)
        caixa.pack(side='right', anchor='s')
        botoes = {}
        for p in chaves:
            botoes[p] = chip(caixa, idioma.periodo(p), lambda p=p: ao_clicar(p))
            botoes[p].pack(side='left', padx=1)
        return botoes

    def desenhar(self, w: int | None = None, h: int | None = None):
        raise NotImplementedError

    def _mira(self):
        raise NotImplementedError

    def _mover(self, e):
        self._mouse_x = e.x
        self._mira()

    def _sair(self, _=None):
        self._mouse_x = None
        self._mira()


class PainelEu(Painel):
    PERIODOS = {'1S': 7, '1M': 30, '3M': 90, '1A': 365, 'Tudo': None}

    def __init__(self, pai, ajuda: Ajuda | None = None):
        super().__init__(pai, tr('eu_titulo'), tr('eu_sub'), 'eu', ajuda)
        self.periodo = '3M'
        self.por_dia: dict[str, float] = {}
        self._dias_tela: list[tuple[float, date, float, float]] = []
        f = tk.Frame(self.controles, bg=CARTAO)
        f.pack(side='left')
        self.cota = (rotulo(f, tr('t_eu'), tam=8, negrito=True), rotulo(f, '—', tam=13, negrito=True, pady=0),
                     rotulo(f, '', APAGADO, 8))
        for el in self.cota:
            el.pack(anchor='w')
        tk.Frame(f, height=2, bg=AZUL).pack(fill='x', pady=(1, 0))
        self.botoes = self.periodos(self.PERIODOS, lambda p: self.escolher(p))
        self.comparacao = comparar_uso({}, agora().astimezone().date())

    def atualizar(self, por_dia: dict[str, float]):
        self.por_dia = por_dia
        self.comparacao = c = comparar_uso(por_dia, agora().astimezone().date())
        v = c.variacao
        _, preco, var = self.cota
        preco.configure(text=tr('de_ue', v=fmt(c.recente)) if c.recente is not None else '—')
        var.configure(text=idioma.variacao(v) if v is not None else tr('poucos'), fg=cor_variacao(v, ruim_se_sobe=True))
        if v is None:
            self.mostrar_veredito(tr('eu_poucos'), 'neutro')
        elif c.veredito == 'estável':
            self.mostrar_veredito(tr('eu_estavel', v=idioma.variacao(v)), 'neutro')
        else:
            pct = fmt(abs(v))
            self.mostrar_veredito(tr('eu_caiu', v=pct) if v < 0 else tr('eu_subiu', v=pct), 'bom' if v < 0 else 'ruim')
        self.desenhar()

    def escolher(self, periodo: str):
        self.periodo = periodo
        self.desenhar()

    def _dias(self, hoje: date) -> int:
        n = self.PERIODOS[self.periodo]
        if n:
            return n
        usados = [k for k, v in self.por_dia.items() if v > 0]
        return (hoje - date.fromisoformat(min(usados))).days + 1 if usados else 30

    def desenhar(self, w: int | None = None, h: int | None = None):
        for p, b in self.botoes.items():
            marcar(b, p == self.periodo)
        cv = self.cv
        cv.delete('all')
        self._dias_tela = []
        w, h = w or max(cv.winfo_width(), 300), h or max(cv.winfo_height(), 120)
        hoje = agora().astimezone().date()
        n = self._dias(hoje)
        longa = serie_diaria(self.por_dia, hoje, n + 6)  # 6 dias antes, para a média do primeiro dia ser de 7
        medias = media_movel([v for _, v in longa])[6:]
        serie = longa[6:]
        if not any(v for _, v in serie):
            cv.create_text(w / 2, h / 2, fill=APAGADO, font=(FONTE, 10), text=tr('sem_uso'))
            return
        esq, dir_, cima, baixo = 8, 50, 10, 22
        base = self.comparacao.base
        vmax = max([v for _, v in serie] + [base or 0]) * 1.1 or 1

        def y(v: float) -> float:
            return cima + (h - cima - baixo) * (1 - v / vmax)

        passo = (w - esq - dir_) / n

        def x(i: int) -> float:
            return esq + passo * (i + 0.5)

        for k in range(5):
            v = vmax * k / 4
            cv.create_line(esq, y(v), w - dir_, y(v), fill=GRADE)
            cv.create_text(w - dir_ + 6, y(v), anchor='w', fill=APAGADO, font=(FONTE, 8), text=fmt(v))
        larg = max(passo * 0.6, 1)
        for i, ((d, v), m) in enumerate(zip(serie, medias)):
            if v:
                cv.create_rectangle(x(i) - larg / 2, y(v), x(i) + larg / 2, y(0), fill=BARRA, width=0, tags='barra')
            self._dias_tela.append((x(i), d, v, m))
        if n > 1:
            cv.create_line(*[c for i, m in enumerate(medias) for c in (x(i), y(m))], fill=AZUL, width=2, tags='media')
        if base:
            cv.create_line(esq, y(base), w - dir_, y(base), fill=APAGADO, dash=(3, 3))
            cv.create_text(esq + 4, y(base) - 8, anchor='w', fill=APAGADO, font=(FONTE, 8), text=tr('base_eu'))
        marcas = sorted({round(k * (n - 1) / 4) for k in range(5)}) if n > 1 else [0]
        for k, i in enumerate(marcas):
            ancora = 'center' if n == 1 else 'w' if k == 0 else 'e' if k == len(marcas) - 1 else 'center'
            cv.create_text(x(i), h - 8, anchor=ancora, fill=APAGADO, font=(FONTE, 8), text=idioma.data(serie[i][0]))
        self._mira()

    def _mira(self):
        cv = self.cv
        cv.delete('mira')
        if self._mouse_x is None or not self._dias_tela:
            return
        px, d, v, m = min(self._dias_tela, key=lambda p: abs(p[0] - self._mouse_x))
        w, h = max(cv.winfo_width(), 300), max(cv.winfo_height(), 120)
        cv.create_line(px, 8, px, h - 20, fill=APAGADO, dash=(2, 3), tags='mira')
        texto = cv.create_text(0, 0, anchor='nw', fill=TEXTO, font=(FONTE, 8), tags='mira',
                               text=f'{idioma.data(d)} · {fmt(v)} UE\n{tr("media7", v=fmt(m))}')
        x0, y0, x1, y1 = cv.bbox(texto)
        tx = px + 10 if px + 10 + (x1 - x0) + 8 < w else px - 10 - (x1 - x0)
        cv.coords(texto, tx, 14)
        caixa = cv.create_rectangle(tx - 5, 9, tx + (x1 - x0) + 5, 14 + (y1 - y0) + 5, fill=GRADE, outline=AZUL, tags='mira')
        cv.tag_raise(texto, caixa)


class PainelClaude(Painel):
    """A cotação de 1% de cada limite. Recebe as medições do limite inteiro e mostra tudo dividido por 100."""

    def __init__(self, pai, ajuda: Ajuda | None = None):
        super().__init__(pai, tr('cl_titulo'), tr('cl_sub'), 'claude', ajuda)
        self.ativo, self.periodo = '5h', '1M'
        self.medidas: list[Medida] = []
        self.oficiais: list[Medida] = []
        self.eventos: list[Evento] = []
        self.valor: Valor = valor_1pct([], [], self.ativo, agora())
        self.ao_trocar: Callable[[str], None] | None = None
        self._crus: tuple[list[Medida], list[Medida]] = ([], [])
        self._pontos_tela: list[tuple[float, float, datetime, float]] = []
        self._info = ''

        self.tickers = {}
        for chave, nome in (('5h', tr('t_5h')), ('semana', tr('t_sem'))):
            f = tk.Frame(self.controles, bg=CARTAO, cursor='hand2')
            f.pack(side='left', padx=(0, 22))
            titulo = rotulo(f, nome, tam=8, negrito=True)
            preco = rotulo(f, '—', tam=13, negrito=True, pady=0)
            var = rotulo(f, '', tam=8)
            for el in (titulo, preco, var):
                el.pack(anchor='w')
            traco = tk.Frame(f, height=2)
            traco.pack(fill='x', pady=(1, 0))
            for el in (f, titulo, preco, var, traco):
                el.bind('<Button-1>', lambda e, k=chave: self.escolher(ativo=k))
            self.tickers[chave] = (titulo, preco, var, traco)
        self.botoes = self.periodos(PERIODOS, lambda p: self.escolher(periodo=p))

    def atualizar(self, medidas: list[Medida], eventos: list[Evento], oficiais: list[Medida]):
        self._crus = (medidas, oficiais)
        self.medidas = [Medida(m.ts, m.tipo, m.ue / 100) for m in medidas]
        self.oficiais = [Medida(m.ts, m.tipo, m.ue / 100) for m in oficiais]
        self.eventos = eventos
        self.desenhar()

    def escolher(self, ativo: str | None = None, periodo: str | None = None):
        mudou = ativo is not None and ativo != self.ativo
        self.ativo = ativo or self.ativo
        self.periodo = periodo or self.periodo
        self.desenhar()
        if mudou and self.ao_trocar:
            self.ao_trocar(self.ativo)

    def _veredito(self, now: datetime):
        self.valor = v = valor_1pct(*self._crus, self.ativo, now)
        lim = tr('limite_5h' if self.ativo == '5h' else 'limite_sem')
        t = v.tendencia
        if t.veredito == 'poucos dados':
            texto, tom = tr('cl_poucos', lim=lim), 'neutro'
        elif t.veredito == 'estável':
            texto, tom = tr('cl_estavel', lim=lim, v=idioma.variacao(t.variacao)), 'neutro'
        else:
            chave, tom = ('cl_caiu', 'ruim') if t.variacao < 0 else ('cl_subiu', 'bom')
            texto = tr(chave, lim=lim, v=fmt(abs(t.variacao)))
        if v.fonte == 'oficial' and t.veredito != 'poucos dados':
            texto += tr('pela_oficial')
        self.mostrar_veredito(texto, tom)

    def _serie(self, chave: str) -> tuple[list[Medida], bool]:
        """As batidas do limite; sem nenhuma, as leituras oficiais (o mesmo recuo do veredito). True = oficiais."""
        if any(m.tipo == chave for m in self.medidas):
            return self.medidas, False
        return self.oficiais, True

    # ---------- desenho ----------
    def desenhar(self, w: int | None = None, h: int | None = None):
        now = agora()
        self._veredito(now)
        for chave, (titulo, preco, var, traco) in self.tickers.items():
            serie, _ = self._serie(chave)
            c = cotacao(serie, chave, now, PERIODOS[self.periodo])
            escolhido = chave == self.ativo
            titulo.configure(fg=TEXTO if escolhido else APAGADO)
            preco.configure(text=tr('de_ue', v=fmt(c.atual)) if c else '—', fg=TEXTO if escolhido else APAGADO)
            if situacao(serie, chave, now, self.periodo):
                n = sum(x.tipo == chave for x in serie)
                var.configure(text=tr('sem_medicao') if not n else tr('uma_so') if n == 1
                              else tr('sem_medicao_em', p=idioma.periodo(self.periodo)), fg=APAGADO)
            elif not c.abertura:
                var.configure(text=tr('sem_base'), fg=APAGADO)
            else:
                var.configure(text=tr('em_periodo', v=idioma.variacao(c.variacao), p=idioma.periodo(self.periodo)),
                              fg=SOBE if c.variacao >= 0 else DESCE)
            traco.configure(bg=AZUL if escolhido else CARTAO)
        for p, b in self.botoes.items():
            marcar(b, p == self.periodo)

        self.cv.delete('all')
        self._pontos_tela = []
        w, h = w or max(self.cv.winfo_width(), 300), h or max(self.cv.winfo_height(), 120)
        serie, so_oficial = self._serie(self.ativo)
        c = cotacao(serie, self.ativo, now, PERIODOS[self.periodo])
        if c is None:
            self.cv.create_text(w / 2, h / 2, fill=APAGADO, font=(FONTE, 10), justify='center', text=tr('sem_limite'))
            return
        self._grafico(c, now, w, h, serie, so_oficial)
        self._mira()

    def _grafico(self, c: Cotacao, now: datetime, w: int, h: int, serie: list[Medida], so_oficial: bool):
        cv = self.cv
        esq, dir_, cima, baixo = 12, 60, 26, 40
        base_valor = h - baixo
        # o eixo cobre o período desde o primeiro uso registrado; a linha só começa na primeira medição
        ini, duracao = c.inicio, PERIODOS[self.periodo]
        if self.eventos:
            uso0 = self.eventos[0].ts
            ini = min(ini, max(uso0, now - duracao) if duracao else uso0)
        span = max((now - ini).total_seconds(), 1)
        parado = situacao(serie, self.ativo, now, self.periodo)
        cor = TEXTO if parado else SOBE if c.variacao >= 0 else DESCE
        # só com oficiais, elas já são a linha: viram os pontos dela em vez de losangos soltos
        ofic = [] if so_oficial else [o for o in self.oficiais if o.tipo == self.ativo and ini <= o.ts <= now]

        def x(t: datetime) -> float:
            return esq + (w - esq - dir_) * (t - ini).total_seconds() / span

        minimo = min([c.minimo] + [o.ue for o in ofic])
        maximo = max([c.maximo] + [o.ue for o in ofic])
        folga = (maximo - minimo) * 0.08 or maximo * 0.05 or 1
        vmin, vmax = max(minimo - folga, 0), maximo + folga

        def y(v: float) -> float:
            return base_valor - (base_valor - cima) * (v - vmin) / (vmax - vmin)

        n_med = tr('medicao' if len(c.pontos) == 1 else 'medicoes', n=len(c.pontos))
        self._info = parado or tr('info', a=fmt(c.minimo), b=fmt(c.maximo), n=n_med)
        cv.create_text(w - dir_, 2, anchor='ne', fill=APAGADO, font=(FONTE, 9), text=self._info, tags='info')

        # grade; o valor atual fica em destaque no eixo e tira o rótulo que cairia em cima dele
        n = 4 if base_valor - cima >= 100 else 2
        for i in range(n + 1):
            v = vmin + (vmax - vmin) * i / n
            cv.create_line(esq, y(v), w - dir_, y(v), fill=GRADE)
            if abs(y(v) - y(c.atual)) > 14:
                cv.create_text(w - dir_ + 8, y(v), anchor='w', fill=APAGADO, font=(FONTE, 8), text=fmt(v))
        cv.create_text(w - dir_ + 8, y(c.atual), anchor='w', fill=cor, font=(FONTE + ' Semibold', 9), text=fmt(c.atual))

        for t0, v0, t1, v1, medido in segmentos(c, now):
            if medido:
                cv.create_line(x(t0), y(v0), x(t1), y(v1), fill=cor, width=2, capstyle='round')
            else:
                cv.create_line(x(t0), y(v0), x(t1), y(v1), fill=cor, dash=(2, 4))
        for o in ofic:
            ox, oy = x(o.ts), y(o.ue)
            cv.create_polygon(ox, oy - 5, ox + 5, oy, ox, oy + 5, ox - 5, oy, fill=ROXO, outline=CARTAO)
            self._pontos_tela.append((ox, oy, o.ts, o.ue))
        for p in c.pontos:
            px, py = x(p.ts), y(p.ue)
            if so_oficial:
                cv.create_polygon(px, py - 5, px + 5, py, px, py + 5, px - 5, py, fill=ROXO, outline=CARTAO)
            else:
                cv.create_oval(px - 3, py - 3, px + 3, py + 3, fill=cor, outline=CARTAO)
            self._pontos_tela.append((px, py, p.ts, p.ue))

        cv.create_text(esq, h - 26, anchor='w', fill=APAGADO, font=(FONTE, 8), text=tr('legenda'))
        longo = span > 7 * 86400
        for i in range(6):
            t = ini + timedelta(seconds=span * i / 5)
            texto = (t.astimezone().strftime('%m/%Y') if span > 120 * 86400
                     else idioma.data(t) if longo else idioma.data(t) + t.astimezone().strftime(' %Hh'))
            cv.create_text(x(t), h - 9, fill=APAGADO, font=(FONTE, 8), text=texto,
                           anchor='w' if i == 0 else 'e' if i == 5 else 'center')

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
        cv.itemconfigure('info', text=f'{idioma.data(ts, hora=True)} · {fmt(ue)} UE', fill=TEXTO)
