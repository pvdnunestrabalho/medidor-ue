"""Janela do Medidor UE e o mini widget. Só lê ~/.claude/projects, grava só em ~/.medidor-ue; não usa rede."""
from __future__ import annotations

import queue
import threading
import tkinter as tk
from datetime import datetime, timedelta
from pathlib import Path
from tkinter import messagebox, ttk

from . import idioma, oficial
from .analise import Diagnostico, oficiais
from .config import Config
from .grafico import (APAGADO, AMARELO, AZUL, CARTAO, DESCE, FONTE, FUNDO, GRADE, SOBE, TEXTO, PainelClaude, PainelEu,
                      chip, cor_variacao, marcar, rotulo)
from .idioma import tr
from .nucleo import Leitor, Medida, agora, agregar, sessoes
from .resumo import Barra, LinhaLimite, Resumo, fmt, por_semana, resumir, tamanho_limites

PASTA = Path.home() / '.claude' / 'projects'
INTERVALO_MS = 20_000
CORES = {'verde': SOBE, 'amarelo': AMARELO, 'vermelho': DESCE, 'azul': AZUL}


def pct_digitado(texto: str) -> float | None:
    """'35', '35%' ou '35,5' viram número; vazio é None; fora de 0 a 100 ou ilegível dá ValueError."""
    t = texto.strip().rstrip('%').strip().replace(',', '.')
    if not t:
        return None
    v = float(t)
    if not 0 <= v <= 100:
        raise ValueError(texto)
    return v


def cor(pct: float | None) -> str:
    """Nome da cor da barra: verde até 60%, amarelo até 85%, vermelho acima; azul sem teto."""
    if pct is None:
        return 'azul'
    return 'verde' if pct < 60 else 'amarelo' if pct < 85 else 'vermelho'


def hora(t: datetime | None) -> str:
    return t.astimezone().strftime('%H:%M') if t else '--:--'


def falta(t: datetime | None) -> str:
    if not t:
        return ''
    s = max(int((t - agora()).total_seconds()), 0)
    d, s = divmod(s, 86400)
    h, s = divmod(s, 3600)
    return (f'{d}d {h}h' if d else f'{h}h{s // 60:02d}')


def texto_barra(b: Barra, nome: str = '') -> str:
    if b.teto is None:
        return tr('barra_sem', nome=nome, ue=fmt(b.ue)).lstrip(': ')
    tipo = tr('teto_medido' if b.tipo == 'medido' else 'teto_recorde')
    return tr('barra', nome=nome, ue=fmt(b.ue), teto=fmt(b.teto), tipo=tipo, pct=f'{b.pct:.0f}').lstrip(': ')


class Explicacao(tk.Toplevel):
    """A caixinha que um "?" abre. Fecha com Esc, com um clique ou quando perde o foco."""

    def __init__(self, pai: tk.Widget, texto: str, ao_fechar):
        super().__init__(pai)
        self.texto = texto
        self.overrideredirect(True)
        self.attributes('-topmost', True)
        self.configure(bg=AZUL, padx=1, pady=1)
        caixa = tk.Frame(self, bg=GRADE, padx=12, pady=10)
        caixa.pack()
        rotulo(caixa, tr('aj_titulo'), AZUL, 9, True, bg=GRADE).pack(anchor='w')
        corpo = rotulo(caixa, texto, TEXTO, 9, bg=GRADE, wraplength=330, justify='left')
        corpo.pack(anchor='w', pady=(4, 0))
        self.update_idletasks()
        x = min(pai.winfo_rootx(), self.winfo_screenwidth() - self.winfo_reqwidth() - 8)
        y = pai.winfo_rooty() + pai.winfo_height() + 4
        if y + self.winfo_reqheight() > self.winfo_screenheight() - 48:
            y = pai.winfo_rooty() - self.winfo_reqheight() - 4
        self.geometry(f'+{max(x, 0)}+{max(y, 0)}')
        self._ao_fechar = ao_fechar
        for el in (self, caixa, corpo):
            el.bind('<Button-1>', lambda e: self.fechar())
        self.bind('<Escape>', lambda e: self.fechar())
        self.bind('<FocusOut>', lambda e: self.fechar())
        self.focus_force()

    def fechar(self):
        if self.winfo_exists():
            self.destroy()
        self._ao_fechar(self)


class App:
    def __init__(self, com_widget: bool = True, so_widget: bool = False):
        self.cfg = Config.carregar()
        idioma.definir(self.cfg.idioma)
        self.leitor = Leitor(PASTA, historico=self.cfg.arquivo.with_name('historico.db'))
        self.eventos: list = []
        self.linhas_limite: list[LinhaLimite] = []
        self.oficiais: list[Medida] = []
        self.agregados: dict[str, dict[str, float]] = {}
        self.leitura: threading.Thread | None = None  # a leitura em andamento, para quem precisa esperar o fim dela
        self.fila: queue.Queue = queue.Queue()
        self.lendo = False
        self.explicacao: Explicacao | None = None
        self._proxima: str | None = None  # a atualização automática agendada; só existe uma
        self.estado = {'claude': ('5h', '1M'), 'eu': '3M', 'hist': 'dia', 'aba': 0}

        self.raiz = tk.Tk()
        self.raiz.configure(bg=FUNDO)
        self.raiz.geometry('1200x680')
        self.raiz.minsize(900, 600)
        self.raiz.protocol('WM_DELETE_WINDOW', self.fechar_janela)
        self._estilo()
        self._montar()

        self.widget: tk.Toplevel | None = None
        if com_widget or so_widget:
            self.abrir_widget()
        if so_widget:
            self.raiz.withdraw()

        self.atualizar()
        self.raiz.after(200, self._receber)

    # ---------- montagem ----------
    def _estilo(self):
        s = ttk.Style(self.raiz)
        s.theme_use('clam')
        s.configure('.', background=FUNDO, foreground=TEXTO, fieldbackground=CARTAO, font=(FONTE, 10))
        s.configure('Cartao.TFrame', background=CARTAO)
        s.configure('Cartao.TLabel', background=CARTAO, foreground=TEXTO)
        s.configure('Fraco.TLabel', background=CARTAO, foreground=APAGADO, font=(FONTE, 9))
        s.configure('Titulo.TLabel', background=CARTAO, foreground=TEXTO, font=(FONTE + ' Semibold', 10))
        s.configure('TNotebook', background=FUNDO, borderwidth=0, bordercolor=FUNDO, lightcolor=FUNDO, darkcolor=FUNDO,
                    tabmargins=0)
        s.configure('TNotebook.Tab', background=FUNDO, foreground=APAGADO, padding=(16, 6), bordercolor=FUNDO,
                    lightcolor=FUNDO, font=(FONTE + ' Semibold', 9))
        s.map('TNotebook.Tab', background=[('selected', CARTAO)], foreground=[('selected', TEXTO)],
              lightcolor=[('selected', CARTAO)])
        s.configure('Treeview', background=CARTAO, fieldbackground=CARTAO, foreground=TEXTO, rowheight=22, borderwidth=0)
        s.configure('Treeview.Heading', background=GRADE, foreground=TEXTO, relief='flat')
        s.configure('TButton', background=GRADE, foreground=TEXTO, borderwidth=0, padding=(10, 4))
        s.map('TButton', background=[('active', '#2a3344')])
        s.configure('TEntry', fieldbackground=GRADE, foreground=TEXTO, insertcolor=TEXTO)
        s.configure('TCombobox', arrowcolor=TEXTO, background=GRADE)
        s.map('TCombobox', fieldbackground=[('readonly', GRADE)], foreground=[('readonly', TEXTO)],
              selectbackground=[('readonly', GRADE)], selectforeground=[('readonly', TEXTO)])
        self.raiz.option_add('*TCombobox*Listbox.background', CARTAO)
        self.raiz.option_add('*TCombobox*Listbox.foreground', TEXTO)

    def _ajuda(self, pai, chave: str) -> tk.Label:
        el = tk.Label(pai, text='?', fg=AZUL, bg=pai.cget('bg'), font=(FONTE + ' Semibold', 8), padx=5,
                      cursor='question_arrow', highlightthickness=1, highlightbackground=AZUL)
        el.bind('<Button-1>', lambda e: self.abrir_ajuda(chave, el))
        self.botoes_ajuda[chave] = el
        return el

    def abrir_ajuda(self, chave: str, botao: tk.Widget):
        if self.explicacao is not None:
            self.explicacao.fechar()
        self.explicacao = Explicacao(botao, tr(f'aj_{chave}'), self._explicacao_fechada)

    def _explicacao_fechada(self, janela):
        if self.explicacao is janela:
            self.explicacao = None

    def _botao(self, pai, texto, comando) -> tk.Label:
        b = tk.Label(pai, text=texto, fg=TEXTO, bg=GRADE, font=(FONTE, 9), padx=10, pady=3, cursor='hand2')
        b.bind('<Button-1>', lambda e: comando())
        return b

    def _montar(self):
        """Monta a tela inteira; a troca de idioma chama de novo, por isso guarda e restaura as escolhas."""
        for el in self.raiz.winfo_children():
            if not isinstance(el, tk.Toplevel):
                el.destroy()
        self.botoes_ajuda: dict[str, tk.Label] = {}
        self.raiz.title(tr('titulo_janela'))

        topo = tk.Frame(self.raiz, bg=FUNDO)
        topo.pack(fill='x', padx=16, pady=(10, 6))
        rotulo(topo, '◢ ' + tr('nome'), AZUL, 13, True, bg=FUNDO).pack(side='left')
        self.lbl_status = rotulo(topo, tr('lendo'), APAGADO, 9, bg=FUNDO)
        self.lbl_status.pack(side='left', padx=12)
        idi = tk.Frame(topo, bg=FUNDO)
        idi.pack(side='right')
        for cod in ('pt', 'en'):
            c = chip(idi, cod.upper(), lambda cod=cod: self.trocar_idioma(cod))
            marcar(c, cod == idioma.atual())
            c.pack(side='left', padx=1)
        self._botao(topo, tr('widget'), self.alternar_widget).pack(side='right', padx=(4, 10))
        self._botao(topo, tr('atualizar'), self.atualizar).pack(side='right', padx=4)

        self._fita()

        self.ajuda = ttk.Label(self.raiz, style='Fraco.TLabel', padding=(16, 2, 16, 8), background=FUNDO, text=tr('rodape'))
        self.ajuda.pack(side='bottom', fill='x')  # antes das abas: elas ficam com o que sobrar
        self.ajuda.bind('<Configure>', lambda e: self.ajuda.configure(wraplength=e.width - 32))

        self.abas = abas = ttk.Notebook(self.raiz)
        abas.pack(fill='both', expand=True, padx=16, pady=(10, 4))
        abas.add(self._painel(abas), text=tr('aba_painel'))
        abas.add(self._limites(abas), text=tr('aba_limites'))
        abas.add(self._sessoes(abas), text=tr('aba_sessoes'))
        abas.add(self._historico(abas), text=tr('aba_historico'))
        abas.select(self.estado['aba'])

    def _fita(self):
        fita = tk.Frame(self.raiz, bg=FUNDO)
        fita.pack(fill='x', padx=16)
        self.cotas = {}
        for i, (chave, nome) in enumerate((('hoje', 'f_hoje'), ('5h', 'f_5h'), ('sem', 'f_sem'), ('um_pct', 'f_um'),
                                           ('mes', 'f_mes'))):
            f = tk.Frame(fita, bg=CARTAO, padx=12, pady=6, highlightthickness=1, highlightbackground=GRADE)
            f.grid(row=0, column=i, sticky='nsew', padx=(0 if i == 0 else 6, 0))
            fita.columnconfigure(i, weight=1, uniform='c')
            cab = tk.Frame(f, bg=CARTAO)
            cab.pack(fill='x')
            rotulo(cab, tr(nome), APAGADO, 8, True).pack(side='left')
            self._ajuda(cab, chave).pack(side='right')
            valor = rotulo(f, '—', TEXTO, 15, True)
            valor.pack(anchor='w')
            barra = None
            if chave in ('5h', 'sem'):
                barra = tk.Canvas(f, height=5, bg=GRADE, highlightthickness=0)
                barra.pack(fill='x', pady=(1, 3))
                barra.bind('<Configure>', lambda e, b=barra: self._encher(b))
            sub = rotulo(f, '', APAGADO, 8, True, anchor='w')
            sub.pack(fill='x')
            self.cotas[chave] = (valor, barra, sub)
        self.frS = self.cotas['sem'][2]

    def _encher(self, barra: tk.Canvas, pct: float | None = None, nome: str | None = None):
        if pct is not None:
            barra.pct, barra.cor = pct, nome
        barra.delete('all')
        w = barra.winfo_width()
        barra.create_rectangle(0, 0, w * min(getattr(barra, 'pct', 0), 100) / 100, 5,
                               fill=CORES[getattr(barra, 'cor', 'azul')], width=0)

    def _painel(self, abas) -> tk.Frame:
        f = tk.Frame(abas, bg=CARTAO)
        graf = tk.Frame(f, bg=CARTAO)
        graf.pack(fill='both', expand=True)
        graf.columnconfigure((0, 1), weight=1, uniform='g')
        graf.rowconfigure(0, weight=1)
        self.eu = PainelEu(graf, self._ajuda)
        self.eu.grid(row=0, column=0, sticky='nsew')
        self.eu.periodo = self.estado['eu']
        self.claude = PainelClaude(graf, self._ajuda)
        self.claude.grid(row=0, column=1, sticky='nsew')
        self.claude.ativo, self.claude.periodo = self.estado['claude']
        self.claude.ao_trocar = lambda _ativo: self._mostrar_valor()

        dg = tk.Frame(f, bg=CARTAO, padx=12, pady=8, highlightthickness=1, highlightbackground=GRADE)
        dg.pack(fill='x', padx=10, pady=(0, 10))
        cab = tk.Frame(dg, bg=CARTAO)
        cab.pack(side='left', anchor='n', padx=(0, 10))
        rotulo(cab, tr('diag'), APAGADO, 8, True).pack(side='left')
        self._ajuda(cab, 'diag').pack(side='left', padx=6)
        self.caixas_diag = {}
        for chave, sinal in (('d_uso', '÷'), ('d_valor', '='), ('d_plano', None)):
            b = tk.Frame(dg, bg=GRADE, padx=10, pady=3)
            b.pack(side='left')
            rotulo(b, tr(chave), APAGADO, 8, bg=GRADE).pack(anchor='w')
            v = rotulo(b, '—', TEXTO, 12, True, bg=GRADE)
            v.pack(anchor='w')
            self.caixas_diag[chave] = v
            if sinal:
                rotulo(dg, sinal, APAGADO, 14, True).pack(side='left', padx=8)
        self.lbl_diag = rotulo(dg, tr('dg_poucos'), TEXTO, 10, True, anchor='w', justify='left')
        self.lbl_diag.pack(side='left', fill='x', expand=True, padx=12)
        self.lbl_diag.bind('<Configure>', lambda e: self.lbl_diag.configure(wraplength=max(e.width - 4, 100)))
        return f

    def _limites(self, abas) -> ttk.Frame:
        """Duas colunas: à esquerda o que foi medido por semana; à direita quanto vale 100% e a leitura digitada."""
        lim = ttk.Frame(abas, style='Cartao.TFrame', padding=10)
        lim.columnconfigure((0, 1), weight=1, uniform='l')
        lim.rowconfigure(0, weight=1)
        esq = ttk.Frame(lim, style='Cartao.TFrame')
        esq.grid(row=0, column=0, sticky='nsew', padx=(0, 10))
        dir_ = ttk.Frame(lim, style='Cartao.TFrame')
        dir_.grid(row=0, column=1, sticky='nsew')

        self.lbl_barra5 = ttk.Label(esq, style='Cartao.TLabel')
        self.lbl_barra5.pack(anchor='w')
        self.lbl_barraS = ttk.Label(esq, style='Cartao.TLabel')
        self.lbl_barraS.pack(anchor='w')
        linha = ttk.Frame(esq, style='Cartao.TFrame')
        linha.pack(anchor='w', pady=(4, 6), fill='x')
        self.lbl_renova = ttk.Label(linha, text=tr('renova'), style='Fraco.TLabel')
        self.lbl_renova.pack(side='left')
        dias = [tr('sem_dia')] + tr('dias')
        self.cb_dia = ttk.Combobox(linha, values=dias, width=24, state='readonly')
        self.cb_dia.pack(side='left', padx=4)
        self.cb_hora = ttk.Combobox(linha, values=[f'{h:02d}h' for h in range(24)], width=5, state='readonly')
        self.cb_hora.pack(side='left')
        r = self.cfg.renovacao
        self.cb_dia.set(tr('dias')[r[0]] if r else tr('sem_dia'))
        self.cb_hora.set(f'{r[1]:02d}h' if r else '00h')
        self.cb_dia.bind('<<ComboboxSelected>>', self.mudar_renovacao)
        self.cb_hora.bind('<<ComboboxSelected>>', self.mudar_renovacao)

        self.lbl_tend5 = self._texto_longo(esq, '', 'Titulo.TLabel')
        self.lbl_tendS = self._texto_longo(esq, '', 'Titulo.TLabel')
        self._texto_longo(esq, tr('lim_explica'), pady=(4, 6)).pack_configure(side='bottom')
        cols_l = ('semana', 'ue', 'batidas', 'lim5', 'limS')
        self.tv_lim = ttk.Treeview(esq, columns=cols_l, show='headings', height=4)
        self._colunas(self.tv_lim, cols_l, tr('cols_semana'), ('semana',))
        self.tv_lim.pack(fill='both', expand=True, pady=(6, 0))

        ttk.Label(dir_, style='Titulo.TLabel', text=tr('tam_titulo')).pack(anchor='w', pady=(0, 4))
        cols_t = ('janela', 'metodo', 'modelo', 'mediana', 'faixa', 'n', 'aviso')
        self.tv_tam = ttk.Treeview(dir_, columns=cols_t, show='headings', height=4)
        self._colunas(self.tv_tam, cols_t, tr('cols_tam'), ('janela', 'metodo', 'modelo', 'aviso'))
        self.tv_tam.pack(fill='x')
        ttk.Label(dir_, style='Fraco.TLabel', text=tr('digite')).pack(anchor='w', pady=(8, 2))
        dig = ttk.Frame(dir_, style='Cartao.TFrame')
        dig.pack(anchor='w')
        self.ent_5h = ttk.Entry(dig, width=6)
        self.ent_5h.pack(side='left', padx=(0, 4))
        ttk.Label(dig, style='Fraco.TLabel', text=tr('pct_semana')).pack(side='left')
        self.ent_sem = ttk.Entry(dig, width=6)
        self.ent_sem.pack(side='left', padx=4)
        ttk.Label(dig, style='Fraco.TLabel', text='%').pack(side='left')
        ttk.Button(dig, text=tr('gravar'), command=self.gravar_leitura).pack(side='left', padx=8)
        self._texto_longo(dir_, tr('tam_explica'), pady=(8, 0))
        return lim

    @staticmethod
    def _colunas(tv: ttk.Treeview, cols, nomes, a_esquerda):
        """Cada coluna larga o bastante para o título inteiro e uma data com hora: em inglês os títulos têm outro tamanho."""
        from tkinter import font
        medida = font.Font(family=FONTE, size=10)
        for c, n in zip(cols, nomes):
            larg = max(medida.measure(n), medida.measure('00/00 00:00')) + 18  # data e hora cabem também
            tv.heading(c, text=n)
            tv.column(c, width=larg, minwidth=larg,
                      anchor='w' if c in a_esquerda else 'e')

    @staticmethod
    def _texto_longo(pai, texto, estilo='Fraco.TLabel', pady=(2, 0)) -> ttk.Label:
        el = ttk.Label(pai, style=estilo, text=texto)
        el.pack(anchor='w', fill='x', pady=pady)
        el.bind('<Configure>', lambda e: el.configure(wraplength=max(e.width - 4, 200)))
        return el

    def _sessoes(self, abas) -> ttk.Frame:
        f = ttk.Frame(abas, style='Cartao.TFrame')
        cols = ('inicio', 'projeto', 'modelos', 'ue', 'tokens', 'acoes', 'ue_acao', 'duracao')
        larg = (120, 170, 170, 80, 90, 60, 90, 70)
        self.tv = ttk.Treeview(f, columns=cols, show='headings')
        for c, n, w in zip(cols, tr('cols_sessoes'), larg):
            self.tv.heading(c, text=n)
            self.tv.column(c, width=w, anchor='w' if c in ('inicio', 'projeto', 'modelos') else 'e')
        sb = ttk.Scrollbar(f, orient='vertical', command=self.tv.yview)
        self.tv.configure(yscrollcommand=sb.set)
        self.tv.pack(side='left', fill='both', expand=True)
        sb.pack(side='right', fill='y')
        return f

    def _historico(self, abas) -> tk.Frame:
        f = tk.Frame(abas, bg=CARTAO, padx=10, pady=10)
        botoes = tk.Frame(f, bg=CARTAO)
        botoes.pack(anchor='e')
        self.chips_hist = {}
        for por, chave in (('dia', 'h_dia'), ('mes', 'h_mes'), ('ano', 'h_ano')):
            self.chips_hist[por] = chip(botoes, tr(chave), lambda por=por: self.escolher_historico(por))
            self.chips_hist[por].pack(side='left', padx=1)
        self.cv_hist = tk.Canvas(f, bg=CARTAO, highlightthickness=0)
        self.cv_hist.pack(fill='both', expand=True, pady=(6, 0))
        self.cv_hist.bind('<Configure>', lambda e: self.desenhar())
        return f

    # ---------- idioma ----------
    def trocar_idioma(self, lingua: str):
        if self.explicacao is not None:
            self.explicacao.fechar()
        self.estado = {'claude': (self.claude.ativo, self.claude.periodo), 'eu': self.eu.periodo,
                       'hist': self.estado['hist'], 'aba': self.abas.index('current')}
        idioma.definir(lingua)
        self.cfg.idioma = idioma.atual()
        self.salvar()
        self._montar()
        if self.widget is not None:
            self.widget.destroy()
            self.widget = None
            self.abrir_widget()
        if not self.lendo:  # durante a leitura, os dados mudam na outra thread; o resultado dela redesenha tudo
            self.mostrar()

    # ---------- dados ----------
    def atualizar(self):
        if self.lendo:
            return
        self.lendo = True

        def trabalho():
            try:
                eventos = self.leitor.atualizar()
                r, agregados = self.contas(eventos)
                self.fila.put(('ok', (eventos, r, agregados, *self.limites(eventos, r))))
            except Exception as e:  # noqa: BLE001 - mostra o erro na tela em vez de matar a leitura
                self.fila.put(('erro', e))

        self.leitura = threading.Thread(target=trabalho, daemon=True)
        self.leitura.start()

    def contas(self, eventos) -> tuple[Resumo, dict[str, dict[str, float]]]:
        """A parte pesada da tela; crescem com o histórico, por isso rodam na thread da leitura."""
        dia = agregar(eventos, 'dia')
        agregados: dict[str, dict[str, float]] = {'dia': dia, 'mes': {}, 'ano': {}}
        for k, v in dia.items():
            for por, chave in (('mes', k[:7]), ('ano', k[:4])):
                agregados[por][chave] = agregados[por].get(chave, 0.0) + v
        return resumir(eventos, self.leitor.batidas, agora(), self.cfg), agregados

    @staticmethod
    def limites(eventos, r: Resumo) -> tuple[list[LinhaLimite], list[Medida]]:
        """Tamanho de cada limite pelos dois métodos (gasto até o aviso e gasto ÷ pontos da % oficial), e as leituras
        oficiais como medições do limite inteiro, para o gráfico do valor de 1%."""
        leituras = oficial.ler()
        c5, cs = oficial.cambio(leituras, eventos, '5h'), oficial.cambio(leituras, eventos, 'semana')
        return tamanho_limites(r.medidas, c5, cs, agora()), oficiais(c5, '5h') + oficiais(cs, 'semana')

    def _receber(self):
        try:
            tipo, valor = self.fila.get_nowait()
        except queue.Empty:
            self.raiz.after(300, self._receber)
            return
        self.lendo = False
        try:
            if tipo == 'ok':
                self.eventos, r, self.agregados, self.linhas_limite, self.oficiais = valor
                self.mostrar(r)
            else:
                self.erro(tr('erro_ler', e=valor))
        except Exception as e:  # noqa: BLE001 - com pythonw não há console: o erro vai para a tela
            self.erro(tr('erro_mostrar', e=e))
        finally:
            if self._proxima:
                self.raiz.after_cancel(self._proxima)
            self._proxima = self.raiz.after(INTERVALO_MS, self.atualizar)
            self.raiz.after(300, self._receber)

    def erro(self, texto: str):
        self.lbl_status.config(text=texto, fg=DESCE)

    def salvar(self) -> bool:
        try:
            self.cfg.salvar()
            return True
        except OSError as e:
            messagebox.showerror('Medidor UE', tr('err_config', e=e))
            return False

    def mostrar(self, r: Resumo | None = None):
        if r is None or (not r.renovacao_auto and r.renovacao != self.cfg.renovacao):  # trocada durante a leitura
            r = resumir(self.eventos, self.leitor.batidas, agora(), self.cfg)
        sem_preco = sum(self.leitor.sem_preco.values())
        self.lbl_status.config(text=tr('sem_preco', n=sem_preco) if sem_preco else '', fg=AMARELO)
        falha = self.leitor.aviso
        self.ajuda.config(text=f'{falha} {tr("rodape")}' if falha else tr('rodape'), foreground=AMARELO if falha else APAGADO)

        self.eu.atualizar(self.agregados.get('dia', {}))
        self.claude.atualizar(r.medidas, self.eventos, self.oficiais)
        self._mostrar_fita(r)
        self._mostrar_valor()

        self.lbl_barra5.config(text=texto_barra(r.janela, tr('j5_nome')))
        self.lbl_barraS.config(text=texto_barra(r.semana, tr('sem_nome')))
        self._renovacao(r)
        self._limite(r)
        self._tamanhos()
        self.tv.delete(*self.tv.get_children())
        for s in [s for s in sessoes(self.eventos) if s.ue > 0][:300]:
            mods = ', '.join(sorted(m.replace('claude-', '') for m in s.modelos if m and not m.startswith('<')))
            dur = s.fim - s.inicio
            self.tv.insert('', 'end', values=(
                idioma.data(s.inicio, hora=True), s.projeto, mods, fmt(s.ue), fmt(s.tokens), s.acoes,
                fmt(s.ue / s.acoes) if s.acoes else '-',
                f'{int(dur.total_seconds() // 3600)}h{int(dur.total_seconds() % 3600 // 60):02d}'))
        self.desenhar()
        self.mostrar_widget(r)

    def _mostrar_fita(self, r: Resumo):
        valor, _, sub = self.cotas['hoje']
        valor.config(text=fmt(r.hoje))
        rec = self.eu.comparacao.recente
        sub.config(text=tr('media7', v=fmt(rec)) if rec is not None else '', fg=APAGADO)
        for chave, b in (('5h', r.janela), ('sem', r.semana)):
            valor, barra, sub = self.cotas[chave]
            valor.config(text=f'{b.pct:.0f}%' if b.pct is not None else tr('de_ue', v=fmt(b.ue)))
            self._encher(barra, b.pct or 0, cor(b.pct))
            if b.renova:
                sub.config(text=tr('renova_em', t=falta(b.renova)), fg=CORES[cor(b.pct)])
            else:
                sub.config(text=tr('sem_janela'), fg=APAGADO)
        valor, _, sub = self.cotas['mes']
        valor.config(text=fmt(r.mes))
        sub.config(text=tr('ano', v=fmt(r.ano)), fg=APAGADO)

    def _mostrar_valor(self):
        """Cota do 1% e diagnóstico: dependem do limite escolhido no gráfico do Claude."""
        v = self.claude.valor
        valor, _, sub = self.cotas['um_pct']
        valor.config(text=tr('de_ue', v=fmt(v.atual)) if v.atual is not None else '—')
        lim = tr('limite_5h' if self.claude.ativo == '5h' else 'limite_sem')
        var_valor = v.tendencia.variacao if v.tendencia.veredito != 'poucos dados' else None
        if var_valor is None:
            sub.config(text=f'{tr("poucos")} · {lim}', fg=APAGADO)
        else:
            sub.config(text=f'{idioma.variacao(var_valor)} · {lim}', fg=cor_variacao(var_valor, ruim_se_sobe=False))

        d = Diagnostico(uso=self.eu.comparacao.variacao, valor=var_valor)
        for chave, var, ruim_se_sobe in (('d_uso', d.uso, True), ('d_valor', d.valor, False), ('d_plano', d.plano, True)):
            self.caixas_diag[chave].config(text=idioma.variacao(var) if var is not None else '—',
                                           fg=cor_variacao(var, ruim_se_sobe))
        chave = f'dg_{d.rumo}' + (f'_{d.causa}' if d.causa else '')
        self.lbl_diag.config(text=tr(chave))

    def desenhar(self):
        por = self.estado['hist']
        for p, c in self.chips_hist.items():
            marcar(c, p == por)
        cv = self.cv_hist
        cv.delete('all')
        dados = self.agregados.get(por, {})
        if por == 'dia':
            hoje = agora().astimezone().date()
            dados = {(hoje - timedelta(days=i)).isoformat(): dados.get((hoje - timedelta(days=i)).isoformat(), 0)
                     for i in range(29, -1, -1)}
        if not dados:
            cv.create_text(20, 20, anchor='nw', fill=APAGADO, text=tr('sem_dados'))
            return
        w, h = max(cv.winfo_width(), 200), max(cv.winfo_height(), 150)
        topo, base, esq = 30, h - 40, 20
        maior = max(dados.values()) or 1
        n = len(dados)
        passo = (w - 2 * esq) / n
        larg = min(passo * 0.7, 80)
        for i, (k, v) in enumerate(dados.items()):
            x = esq + i * passo + (passo - larg) / 2
            y = base - (base - topo) * v / maior
            cv.create_rectangle(x, y, x + larg, base, fill=AZUL, width=0)
            if n <= 12 or i % 3 == 0:
                rot = idioma.data(datetime.fromisoformat(k).date()) if por == 'dia' else k
                cv.create_text(x + larg / 2, base + 12, text=rot, fill=APAGADO, font=(FONTE, 8))
            if v and (n <= 12 or v == maior):
                cv.create_text(x + larg / 2, y - 9, text=fmt(v), fill=TEXTO, font=(FONTE, 8))
        cv.create_text(esq, 10, anchor='nw', fill=APAGADO, font=(FONTE, 9),
                       text=tr('total_media', t=fmt(sum(dados.values())), m=fmt(sum(dados.values()) / n)))

    def escolher_historico(self, por: str):
        self.estado['hist'] = por
        self.desenhar()

    # ---------- ações ----------
    def _renovacao(self, r: Resumo):
        auto = r.renovacao_auto and r.renovacao
        estado = 'disabled' if auto else 'readonly'
        self.cb_dia.configure(state=estado)
        self.cb_hora.configure(state=estado)
        if auto:
            self.cb_dia.set(tr('dias')[r.renovacao[0]])
            self.cb_hora.set(f'{r.renovacao[1]:02d}h')
        self.lbl_renova.config(text=tr('renova_auto') if auto else tr('renova'))

    def _limite(self, r: Resumo):
        for lbl, nome, t in ((self.lbl_tend5, tr('nome_5h'), r.tendencia_5h),
                             (self.lbl_tendS, tr('nome_sem'), r.tendencia_semana)):
            if t.veredito == 'poucos dados':
                falta_ = tr('falta_base' if t.n_recente else 'falta_recente')
                texto, c = tr('lim_poucos', nome=nome, falta=falta_), APAGADO
            else:
                texto = tr('lim_titulo', nome=nome, veredito=tr('veredito')[t.veredito], v=f'{t.variacao:+.0f}%',
                           a=fmt(t.recente), na=t.n_recente, b=fmt(t.base), nb=t.n_base)
                c = DESCE if t.veredito == 'caiu' else SOBE
            lbl.config(text=texto, foreground=c)
        self.tv_lim.delete(*self.tv_lim.get_children())
        for l in por_semana(self.eventos, r):
            self.tv_lim.insert('', 'end', values=(
                idioma.data(l.inicio, hora=True), fmt(l.ue), l.batidas_5h,
                fmt(l.limite_5h) if l.limite_5h is not None else '-',
                fmt(l.limite_semana) if l.limite_semana is not None else '-'))

    def _tamanhos(self):
        self.tv_tam.delete(*self.tv_tam.get_children())
        for l in self.linhas_limite:
            f = l.faixa
            self.tv_tam.insert('', 'end', values=(
                tr('j_5h' if l.janela == '5h' else 'j_sem'), tr('m_avisos' if l.metodo == 'avisos' else 'm_oficial'),
                l.modelo.replace('claude-', ''), fmt(f.mediana), tr('faixa', a=fmt(f.baixo), b=fmt(f.alto)), f.n,
                tr('discordam') if l.diverge else ''))

    def gravar_leitura(self):
        try:
            h5, sem = pct_digitado(self.ent_5h.get()), pct_digitado(self.ent_sem.get())
        except ValueError:
            messagebox.showerror('Medidor UE', tr('err_pct'))
            return
        if h5 is None:
            messagebox.showerror('Medidor UE', tr('err_pct_5h'))
            return
        r = resumir(self.eventos, self.leitor.batidas, agora(), self.cfg)
        if r.janela.renova is None:
            messagebox.showerror('Medidor UE', tr('err_sem_janela'))
            return
        try:
            gravou = oficial.registrar(h5, sem, r.janela.renova, r.semana.renova, oficial.ARQUIVO, agora())
        except OSError as e:
            messagebox.showerror('Medidor UE', tr('err_gravar_leitura', e=e))
            return
        if not gravou:
            messagebox.showinfo('Medidor UE', tr('leitura_igual'))
            return
        self.ent_5h.delete(0, 'end')
        self.ent_sem.delete(0, 'end')
        self.atualizar()

    def mudar_renovacao(self, _=None):
        opcoes = [tr('sem_dia')] + tr('dias')
        i = opcoes.index(self.cb_dia.get())
        self.cfg.renovacao = None if i == 0 else (i - 1, int(self.cb_hora.get()[:2]))
        self.salvar()
        self.mostrar()

    def fechar_janela(self):
        if self.widget is not None:
            self.raiz.withdraw()  # o widget continua; clique duplo nele reabre a janela
        else:
            self.sair()

    def sair(self):
        self.raiz.destroy()

    # ---------- mini widget ----------
    def alternar_widget(self):
        if self.widget is None:
            self.abrir_widget()
            if self.eventos:
                self.mostrar()
        else:
            self.fechar_widget()

    def abrir_widget(self):
        w = tk.Toplevel(self.raiz)
        w.overrideredirect(True)
        w.attributes('-topmost', True)
        w.attributes('-alpha', 0.93)
        w.configure(bg=FUNDO, padx=10, pady=6)
        x, y = self.cfg.widget or (w.winfo_screenwidth() - 300, 60)
        w.geometry(f'+{x}+{y}')
        self.w_linhas = []
        for rot in (tr('w_5h'), tr('w_sem')):
            f = tk.Frame(w, bg=FUNDO)
            f.pack(fill='x', pady=1)
            tk.Label(f, text=rot, bg=FUNDO, fg=APAGADO, font=(FONTE, 9), width=4, anchor='w').pack(side='left')
            cv = tk.Canvas(f, width=90, height=8, bg=GRADE, highlightthickness=0)
            cv.pack(side='left', padx=4)
            lbl = tk.Label(f, text='…', bg=FUNDO, fg=TEXTO, font=(FONTE, 9), anchor='w')
            lbl.pack(side='left')
            self.w_linhas.append((cv, lbl))
        menu = tk.Menu(w, tearoff=0)
        menu.add_command(label=tr('w_abrir'), command=self.abrir_janela)
        menu.add_command(label=tr('w_esconder'), command=self.fechar_widget)
        menu.add_separator()
        menu.add_command(label=tr('w_sair'), command=self.sair)

        def ligar(el):
            el.bind('<ButtonPress-1>', self._pegar)
            el.bind('<B1-Motion>', self._arrastar)
            el.bind('<ButtonRelease-1>', self._soltar)
            el.bind('<Double-Button-1>', lambda e: self.abrir_janela())
            el.bind('<Button-3>', lambda e: menu.tk_popup(e.x_root, e.y_root))
            for filho in el.winfo_children():
                ligar(filho)
        ligar(w)
        self.widget = w

    def fechar_widget(self):
        if self.widget is not None:
            self.widget.destroy()
            self.widget = None
        if self.raiz.state() == 'withdrawn':
            self.abrir_janela()

    def abrir_janela(self):
        self.raiz.deiconify()
        self.raiz.lift()

    def _pegar(self, e):
        self._arr = (e.x_root - self.widget.winfo_x(), e.y_root - self.widget.winfo_y())

    def _arrastar(self, e):
        self.widget.geometry(f'+{e.x_root - self._arr[0]}+{e.y_root - self._arr[1]}')

    def _soltar(self, _):
        self.cfg.widget = (self.widget.winfo_x(), self.widget.winfo_y())
        self.salvar()

    def mostrar_widget(self, r):
        if self.widget is None:
            return
        for (cv, lbl), b in zip(self.w_linhas, (r.janela, r.semana)):
            cv.delete('all')
            cv.create_rectangle(0, 0, 90 * min(b.pct or 0, 100) / 100, 8, fill=CORES[cor(b.pct)], width=0)
            pct = f' ≈ {b.pct:.0f}%' if b.pct is not None else ''
            resto = f' · {hora(b.renova)}' if b is r.janela and b.renova else ''
            lbl.config(text=f'{fmt(b.ue)} UE{pct}{resto}')

    def rodar(self):
        self.raiz.mainloop()


def main(argv: list[str] | None = None):
    import sys
    args = sys.argv[1:] if argv is None else argv
    App(com_widget='--sem-widget' not in args, so_widget='--so-widget' in args).rodar()


if __name__ == '__main__':
    main()
