"""Janela do Medidor UE e o mini widget. Só lê ~/.claude/projects, grava só em ~/.medidor-ue; não usa rede."""
from __future__ import annotations

import queue
import threading
import tkinter as tk
from datetime import datetime, timedelta
from pathlib import Path
from tkinter import messagebox, ttk

from . import oficial
from .config import Config
from .grafico import Mercado
from .nucleo import Leitor, agora, agregar, sessoes
from .resumo import Barra, LinhaLimite, Resumo, fmt, por_semana, resumir, tamanho_limites

PASTA = Path.home() / '.claude' / 'projects'
INTERVALO_MS = 20_000
DIAS = ['segunda', 'terça', 'quarta', 'quinta', 'sexta', 'sábado', 'domingo']
SEM_DIA = 'não sei (7 dias corridos)'
AJUDA = ('As porcentagens são uma estimativa: contam só o Claude Code deste PC, sem as conversas do site claude.ai, que usam o '
         'mesmo limite. 1 UE = US$ 0,01 de preço de API; reler cache pesa bem menos que escrever.')

FUNDO, CARTAO, TEXTO, APAGADO = '#16181d', '#20232b', '#e6e6e6', '#8b909a'
VERDE, AMARELO, VERMELHO, AZUL = '#5fd38d', '#ffd166', '#ff6b6b', '#7fb2ff'


CORES = {'verde': VERDE, 'amarelo': AMARELO, 'vermelho': VERMELHO, 'azul': AZUL}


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


def texto_barra(b: Barra) -> str:
    if b.teto is None:
        return f'{fmt(b.ue)} UE · ainda sem histórico para comparar'
    nome = 'limite medido' if b.tipo == 'medido' else 'seu recorde; nenhuma batida ainda'
    return f'{fmt(b.ue)} UE de {fmt(b.teto)} ({nome}) · ≈ {b.pct:.0f}%'


class App:
    def __init__(self, com_widget: bool = True, so_widget: bool = False):
        self.cfg = Config.carregar()
        self.leitor = Leitor(PASTA, historico=self.cfg.arquivo.with_name('historico.db'))
        self.eventos: list = []
        self.linhas_limite: list[LinhaLimite] = []
        self.leitura: threading.Thread | None = None  # a leitura em andamento, para quem precisa esperar o fim dela
        self.fila: queue.Queue = queue.Queue()
        self.lendo = False

        self.raiz = tk.Tk()
        self.raiz.title('Medidor UE · uso do Claude')
        self.raiz.configure(bg=FUNDO)
        self.raiz.geometry('900x640')
        self.raiz.minsize(720, 580)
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
        s.configure('.', background=FUNDO, foreground=TEXTO, fieldbackground=CARTAO, font=('Segoe UI', 10))
        s.configure('Cartao.TFrame', background=CARTAO)
        s.configure('Cartao.TLabel', background=CARTAO, foreground=TEXTO)
        s.configure('Fraco.TLabel', background=CARTAO, foreground=APAGADO, font=('Segoe UI', 9))
        s.configure('Titulo.TLabel', background=CARTAO, foreground=TEXTO, font=('Segoe UI Semibold', 12))
        s.configure('Grande.TLabel', background=FUNDO, foreground=TEXTO, font=('Segoe UI Semibold', 11))
        s.configure('TNotebook', background=FUNDO, borderwidth=0, bordercolor=FUNDO, lightcolor=FUNDO, darkcolor=FUNDO)
        s.configure('TNotebook.Tab', background=CARTAO, foreground=APAGADO, padding=(14, 6), bordercolor=FUNDO, lightcolor=CARTAO)
        s.map('TNotebook.Tab', background=[('selected', '#2c303a')], foreground=[('selected', TEXTO)],
              lightcolor=[('selected', '#2c303a')])
        s.configure('Treeview', background=CARTAO, fieldbackground=CARTAO, foreground=TEXTO, rowheight=24, borderwidth=0)
        s.configure('Treeview.Heading', background='#2c303a', foreground=TEXTO, relief='flat')
        s.configure('TButton', background='#2c303a', foreground=TEXTO, borderwidth=0, padding=(10, 4))
        s.map('TButton', background=[('active', '#3a3f4b')])
        s.configure('TCombobox', arrowcolor=TEXTO, background='#2c303a')
        s.map('TCombobox', fieldbackground=[('readonly', '#2c303a')], foreground=[('readonly', TEXTO)],
              selectbackground=[('readonly', '#2c303a')], selectforeground=[('readonly', TEXTO)])
        self.raiz.option_add('*TCombobox*Listbox.background', CARTAO)
        self.raiz.option_add('*TCombobox*Listbox.foreground', TEXTO)
        for nome, c in CORES.items():
            s.configure(f'{nome}.Horizontal.TProgressbar', troughcolor='#2c303a', background=c, borderwidth=0, arrowsize=8,
                        bordercolor=CARTAO, lightcolor=c, darkcolor=c)

    def _cartao(self, pai, titulo):
        f = ttk.Frame(pai, style='Cartao.TFrame', padding=12)
        ttk.Label(f, text=titulo, style='Titulo.TLabel').pack(anchor='w')
        barra = ttk.Progressbar(f, maximum=100, style='azul.Horizontal.TProgressbar')
        barra.pack(fill='x', pady=(8, 4))
        linha = ttk.Label(f, style='Cartao.TLabel')
        linha.pack(anchor='w')
        fraco = ttk.Label(f, style='Fraco.TLabel')
        fraco.pack(anchor='w')
        return f, barra, linha, fraco

    def _montar(self):
        topo = ttk.Frame(self.raiz, padding=(14, 12, 14, 4))
        topo.pack(fill='x')
        self.lbl_totais = ttk.Label(topo, style='Grande.TLabel', text='Lendo os registros…')
        self.lbl_totais.pack(side='left')
        ttk.Button(topo, text='Mini widget', command=self.alternar_widget).pack(side='right')
        ttk.Button(topo, text='Atualizar', command=self.atualizar).pack(side='right', padx=6)

        cards = ttk.Frame(self.raiz, padding=(14, 4))
        cards.pack(fill='x')
        cards.columnconfigure((0, 1), weight=1, uniform='c')

        c1, self.bar5, self.lin5, self.fr5 = self._cartao(cards, 'Janela de 5 horas')
        c1.grid(row=0, column=0, sticky='nsew', padx=(0, 6))

        c2, self.barS, self.linS, self.frS = self._cartao(cards, 'Semana')
        c2.grid(row=0, column=1, sticky='nsew', padx=(6, 0))
        linha = ttk.Frame(c2, style='Cartao.TFrame')
        linha.pack(anchor='w', pady=(8, 0), fill='x')
        self.lbl_renova = ttk.Label(linha, text='Renova:', style='Fraco.TLabel')
        self.lbl_renova.pack(side='left')
        self.cb_dia = ttk.Combobox(linha, values=[SEM_DIA] + DIAS, width=22, state='readonly')
        self.cb_dia.pack(side='left', padx=4)
        self.cb_hora = ttk.Combobox(linha, values=[f'{h:02d}h' for h in range(24)], width=5, state='readonly')
        self.cb_hora.pack(side='left')
        r = self.cfg.renovacao
        self.cb_dia.set(DIAS[r[0]] if r else SEM_DIA)
        self.cb_hora.set(f'{r[1]:02d}h' if r else '00h')
        self.cb_dia.bind('<<ComboboxSelected>>', self.mudar_renovacao)
        self.cb_hora.bind('<<ComboboxSelected>>', self.mudar_renovacao)

        self.ajuda = ajuda = ttk.Label(self.raiz, style='Fraco.TLabel', padding=(14, 0, 14, 10), background=FUNDO, text=AJUDA)
        ajuda.pack(side='bottom', fill='x')  # antes das abas: elas ficam com o que sobrar
        ajuda.bind('<Configure>', lambda e: ajuda.configure(wraplength=e.width - 28))

        abas = ttk.Notebook(self.raiz)
        abas.pack(fill='both', expand=True, padx=14, pady=10)

        self.mercado = Mercado(abas)
        abas.add(self.mercado, text='Principal')

        lim = ttk.Frame(abas, style='Cartao.TFrame', padding=10)
        abas.add(lim, text='Limite')
        self.lbl_tend5 = ttk.Label(lim, style='Titulo.TLabel')
        self.lbl_tend5.pack(anchor='w')
        self.lbl_tendS = ttk.Label(lim, style='Titulo.TLabel')
        self.lbl_tendS.pack(anchor='w', pady=(2, 8))
        cols_l = ('semana', 'ue', 'batidas', 'lim5', 'limS')
        nomes_l = ('Semana', 'UE gasta', 'Batidas de 5h', 'Limite de 5h medido', 'Limite semanal medido')
        self.tv_lim = ttk.Treeview(lim, columns=cols_l, show='headings', height=8)
        for c, n in zip(cols_l, nomes_l):
            self.tv_lim.heading(c, text=n)
            self.tv_lim.column(c, width=150, anchor='w' if c == 'semana' else 'e')
        self.tv_lim.pack(fill='both', expand=True)
        ttk.Label(lim, style='Fraco.TLabel', wraplength=820, text=(
            'Cada vez que você bate um limite, o Claude Code grava um aviso. O medidor soma o que foi gasto na janela até '
            'aquele momento: esse é o tamanho do limite. O veredito compara a mediana dos últimos 7 dias com a das 3 '
            'semanas anteriores; diferença menor que 7% conta como estável.')).pack(anchor='w', pady=(8, 0))

        ttk.Label(lim, style='Titulo.TLabel', text='Quanto vale 100% (últimas 4 semanas)').pack(anchor='w', pady=(12, 2))
        cols_t = ('janela', 'metodo', 'modelo', 'mediana', 'faixa', 'n', 'aviso')
        nomes_t = ('Limite', 'Método', 'Modelo', 'Mediana (UE)', 'Faixa típica (UE)', 'Medições', '')
        self.tv_tam = ttk.Treeview(lim, columns=cols_t, show='headings', height=5)
        for c, n in zip(cols_t, nomes_t):
            self.tv_tam.heading(c, text=n)
            self.tv_tam.column(c, width=110 if c != 'aviso' else 200, anchor='w' if c in ('janela', 'metodo', 'modelo', 'aviso') else 'e')
        self.tv_tam.pack(fill='x')
        dig = ttk.Frame(lim, style='Cartao.TFrame')
        dig.pack(anchor='w', pady=(8, 0))
        ttk.Label(dig, style='Fraco.TLabel', text='Digite o que aparece em Configurações > Uso:  5 h').pack(side='left')
        self.ent_5h = ttk.Entry(dig, width=6)
        self.ent_5h.pack(side='left', padx=4)
        ttk.Label(dig, style='Fraco.TLabel', text='%   semana').pack(side='left')
        self.ent_sem = ttk.Entry(dig, width=6)
        self.ent_sem.pack(side='left', padx=4)
        ttk.Label(dig, style='Fraco.TLabel', text='%').pack(side='left')
        ttk.Button(dig, text='Gravar leitura', command=self.gravar_leitura).pack(side='left', padx=8)
        ttk.Label(lim, style='Fraco.TLabel', wraplength=820, text=(
            'Avisos: o gasto até cada aviso de limite. Oficial: o gasto entre duas leituras da % oficial dividido pelos '
            'pontos que ela subiu, vezes 100 (leituras da barra de status ou digitadas aqui; precisa subir 5 pontos ou '
            'mais). A faixa típica vai do 1º ao 3º quartil. "Métodos discordam" aparece quando as faixas não se encostam: '
            'uso em outro aparelho ou no site também sobe a % oficial.')).pack(anchor='w', pady=(6, 0))

        f = ttk.Frame(abas, style='Cartao.TFrame')
        abas.add(f, text='Sessões')
        cols = ('inicio', 'projeto', 'modelos', 'ue', 'tokens', 'acoes', 'ue_acao', 'duracao')
        nomes = ('Início', 'Projeto', 'Modelos', 'UE', 'Tokens', 'Ações', 'UE por ação', '1ª à última')
        larg = (120, 170, 170, 80, 90, 60, 90, 70)
        self.tv = ttk.Treeview(f, columns=cols, show='headings')
        for c, n, w in zip(cols, nomes, larg):
            self.tv.heading(c, text=n)
            self.tv.column(c, width=w, anchor='w' if c in ('inicio', 'projeto', 'modelos') else 'e')
        sb = ttk.Scrollbar(f, orient='vertical', command=self.tv.yview)
        self.tv.configure(yscrollcommand=sb.set)
        self.tv.pack(side='left', fill='both', expand=True)
        sb.pack(side='right', fill='y')

        self.graficos = {}
        self.agregados: dict[str, dict[str, float]] = {}
        for nome, por in (('Por dia (30 dias)', 'dia'), ('Por mês', 'mes'), ('Por ano', 'ano')):
            cv = tk.Canvas(abas, bg=CARTAO, highlightthickness=0)
            abas.add(cv, text=nome)
            cv.bind('<Configure>', lambda e, p=por: self.desenhar(p))
            self.graficos[por] = cv

    # ---------- dados ----------
    def atualizar(self):
        if self.lendo:
            return
        self.lendo = True

        def trabalho():
            try:
                eventos = self.leitor.atualizar()
                r, agregados = self.contas(eventos)
                self.fila.put(('ok', (eventos, r, agregados, self.limites(eventos, r))))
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
    def limites(eventos, r: Resumo) -> list[LinhaLimite]:
        """Tamanho de cada limite pelos dois métodos: gasto até o aviso e gasto ÷ pontos da % oficial."""
        leituras = oficial.ler()
        return tamanho_limites(r.medidas, oficial.cambio(leituras, eventos, '5h'),
                               oficial.cambio(leituras, eventos, 'semana'), agora())

    def _receber(self):
        try:
            tipo, valor = self.fila.get_nowait()
        except queue.Empty:
            self.raiz.after(300, self._receber)
            return
        self.lendo = False
        try:
            if tipo == 'ok':
                self.eventos, r, self.agregados, self.linhas_limite = valor
                self.mostrar(r)
            else:
                self.erro(f'Erro ao ler os registros: {valor}')
        except Exception as e:  # noqa: BLE001 - com pythonw não há console: o erro vai para a tela
            self.erro(f'Erro ao mostrar os dados: {e}')
        finally:
            self.raiz.after(INTERVALO_MS, self.atualizar)
            self.raiz.after(300, self._receber)

    def erro(self, texto: str):
        self.lbl_totais.config(text=texto, foreground=VERMELHO)

    def salvar(self) -> bool:
        try:
            self.cfg.salvar()
            return True
        except OSError as e:
            messagebox.showerror('Medidor UE', f'Não consegui gravar a configuração: {e}')
            return False

    def mostrar(self, r: Resumo | None = None):
        if r is None or (not r.renovacao_auto and r.renovacao != self.cfg.renovacao):  # trocada durante a leitura
            r = resumir(self.eventos, self.leitor.batidas, agora(), self.cfg)
        aviso = f'   ·   {sum(self.leitor.sem_preco.values())} pedidos de modelo sem preço (0 UE)' if self.leitor.sem_preco else ''
        self.lbl_totais.config(foreground=TEXTO,
                               text=f'Hoje {fmt(r.hoje)} UE   ·   Mês {fmt(r.mes)} UE   ·   Ano {fmt(r.ano)} UE{aviso}')
        falha = self.leitor.aviso
        self.ajuda.config(text=f'{falha} {AJUDA}' if falha else AJUDA, foreground=AMARELO if falha else APAGADO)

        self._barra(self.bar5, r.janela)
        self.lin5.config(text=texto_barra(r.janela))
        self.fr5.config(text=(f'Renova às {hora(r.janela.renova)} (em {falta(r.janela.renova)})' if r.janela.renova
                              else 'Nenhuma janela aberta: ela começa na sua próxima mensagem.'))
        self._barra(self.barS, r.semana)
        self.linS.config(text=texto_barra(r.semana))
        self.frS.config(text=(f'Desde {r.semana_inicio.astimezone():%d/%m %H:%M} · renova em {falta(r.semana.renova)}'
                              if r.semana.renova else 'Últimos 7 dias corridos. Informe o dia em que o limite renova.'))

        self._renovacao(r)
        self._limite(r)
        self._tamanhos()
        self.mercado.atualizar(r.medidas, self.eventos, self.agregados.get('dia', {}))
        self.tv.delete(*self.tv.get_children())
        for s in [s for s in sessoes(self.eventos) if s.ue > 0][:300]:
            mods = ', '.join(sorted(m.replace('claude-', '') for m in s.modelos if m and not m.startswith('<')))
            dur = s.fim - s.inicio
            self.tv.insert('', 'end', values=(
                f'{s.inicio.astimezone():%d/%m %H:%M}', s.projeto, mods, fmt(s.ue), fmt(s.tokens), s.acoes,
                fmt(s.ue / s.acoes) if s.acoes else '-', f'{int(dur.total_seconds() // 3600)}h{int(dur.total_seconds() % 3600 // 60):02d}'))
        for por in self.graficos:
            self.desenhar(por)
        self.mostrar_widget(r)

    def _barra(self, barra: ttk.Progressbar, b: Barra):
        barra.configure(style=f'{cor(b.pct)}.Horizontal.TProgressbar', value=min(b.pct or 0, 100))

    def desenhar(self, por: str):
        cv = self.graficos[por]
        cv.delete('all')
        dados = self.agregados.get(por, {})
        if por == 'dia':
            hoje = agora().astimezone().date()
            dados = {(hoje - timedelta(days=i)).isoformat(): dados.get((hoje - timedelta(days=i)).isoformat(), 0)
                     for i in range(29, -1, -1)}
        if not dados:
            cv.create_text(20, 20, anchor='nw', fill=APAGADO, text='Sem dados ainda.')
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
                rot = k[8:] + '/' + k[5:7] if por == 'dia' else k
                cv.create_text(x + larg / 2, base + 12, text=rot, fill=APAGADO, font=('Segoe UI', 8))
            if v and (n <= 12 or v == maior):
                cv.create_text(x + larg / 2, y - 9, text=fmt(v), fill=TEXTO, font=('Segoe UI', 8))
        cv.create_text(esq, 10, anchor='nw', fill=APAGADO, font=('Segoe UI', 9),
                       text=f'Total: {fmt(sum(dados.values()))} UE · média {fmt(sum(dados.values()) / n)} UE')

    # ---------- ações ----------
    def _renovacao(self, r: Resumo):
        auto = r.renovacao_auto and r.renovacao
        estado = 'disabled' if auto else 'readonly'
        self.cb_dia.configure(state=estado)
        self.cb_hora.configure(state=estado)
        if auto:
            self.cb_dia.set(DIAS[r.renovacao[0]])
            self.cb_hora.set(f'{r.renovacao[1]:02d}h')
        self.lbl_renova.config(text='Renova (detectado):' if auto else 'Renova:')

    def _limite(self, r: Resumo):
        for lbl, nome, t in ((self.lbl_tend5, 'Limite de 5h', r.tendencia_5h), (self.lbl_tendS, 'Limite semanal', r.tendencia_semana)):
            if t.veredito == 'poucos dados':
                falta_ = 'nos últimos 7 dias' if not t.n_recente else 'nas 3 semanas anteriores'
                texto, c = f'{nome}: poucos dados para comparar (nenhuma batida {falta_})', APAGADO
            else:
                texto = (f'{nome}: {t.veredito} ({t.variacao:+.0f}%) · agora {fmt(t.recente)} UE '
                         f'({t.n_recente} batidas) contra {fmt(t.base)} UE antes ({t.n_base} batidas)')
                c = VERMELHO if t.veredito == 'caiu' else VERDE
            lbl.config(text=texto, foreground=c)
        self.tv_lim.delete(*self.tv_lim.get_children())
        for l in por_semana(self.eventos, r):
            self.tv_lim.insert('', 'end', values=(
                f'{l.inicio.astimezone():%d/%m %H:%M}', fmt(l.ue), l.batidas_5h,
                fmt(l.limite_5h) if l.limite_5h is not None else '-',
                fmt(l.limite_semana) if l.limite_semana is not None else '-'))

    def _tamanhos(self):
        self.tv_tam.delete(*self.tv_tam.get_children())
        for l in self.linhas_limite:
            f = l.faixa
            self.tv_tam.insert('', 'end', values=(
                '5 horas' if l.janela == '5h' else 'Semana', 'Avisos' if l.metodo == 'avisos' else 'Oficial',
                l.modelo.replace('claude-', ''), fmt(f.mediana), f'{fmt(f.baixo)} a {fmt(f.alto)}', f.n,
                'Métodos discordam' if l.diverge else ''))

    def gravar_leitura(self):
        try:
            h5, sem = pct_digitado(self.ent_5h.get()), pct_digitado(self.ent_sem.get())
        except ValueError:
            messagebox.showerror('Medidor UE', 'Digite porcentagens de 0 a 100, por exemplo 35 ou 35,5.')
            return
        if h5 is None:
            messagebox.showerror('Medidor UE', 'Digite pelo menos a porcentagem da janela de 5 horas.')
            return
        r = resumir(self.eventos, self.leitor.batidas, agora(), self.cfg)
        if r.janela.renova is None:
            messagebox.showerror('Medidor UE', 'Nenhuma janela de 5 horas aberta agora: a leitura não teria a que se referir.')
            return
        try:
            gravou = oficial.registrar(h5, sem, r.janela.renova, r.semana.renova, oficial.ARQUIVO, agora())
        except OSError as e:
            messagebox.showerror('Medidor UE', f'Não consegui gravar a leitura: {e}')
            return
        if not gravou:
            messagebox.showinfo('Medidor UE', 'Leitura não gravada: é igual ou menor que a última desta janela.')
            return
        self.ent_5h.delete(0, 'end')
        self.ent_sem.delete(0, 'end')
        self.atualizar()

    def mudar_renovacao(self, _=None):
        d = self.cb_dia.get()
        self.cfg.renovacao = None if d == SEM_DIA else (DIAS.index(d), int(self.cb_hora.get()[:2]))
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
        for rot in ('5h', 'Sem'):
            f = tk.Frame(w, bg=FUNDO)
            f.pack(fill='x', pady=1)
            tk.Label(f, text=rot, bg=FUNDO, fg=APAGADO, font=('Segoe UI', 9), width=4, anchor='w').pack(side='left')
            cv = tk.Canvas(f, width=90, height=8, bg='#2c303a', highlightthickness=0)
            cv.pack(side='left', padx=4)
            lbl = tk.Label(f, text='…', bg=FUNDO, fg=TEXTO, font=('Segoe UI', 9), anchor='w')
            lbl.pack(side='left')
            self.w_linhas.append((cv, lbl))
        menu = tk.Menu(w, tearoff=0)
        menu.add_command(label='Abrir painel', command=self.abrir_janela)
        menu.add_command(label='Esconder widget', command=self.fechar_widget)
        menu.add_separator()
        menu.add_command(label='Sair do Medidor', command=self.sair)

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
