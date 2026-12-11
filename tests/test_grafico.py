import tempfile
import tkinter as tk
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from medidor.config import Config
from medidor.grafico import Mercado, segmentos, situacao, uso_por_dia
from medidor.mercado import PERIODOS, cotacao
from medidor.nucleo import Evento, Medida, agregar

AGORA = datetime(2026, 12, 12, 12).astimezone()


def m(dia, ue, tipo='5h'):
    return Medida(datetime(2026, 12, dia, 12).astimezone(), tipo, ue)


def ev(dia, hora, ue):
    return Evento(datetime(2026, 12, dia, hora).astimezone(), 's', 'p', 'claude-opus-5-5', ue, 10)


class Segmentos(unittest.TestCase):
    def test_traco_cheio_so_entre_duas_medicoes_reais(self):
        c = cotacao([m(1, 1700), m(8, 1600), m(10, 1900)], '5h', AGORA, PERIODOS['5D'])
        self.assertEqual(segmentos(c, AGORA), [
            (AGORA - timedelta(days=5), 1700, m(8, 0).ts, 1600, False),
            (m(8, 0).ts, 1600, m(10, 0).ts, 1900, True),
            (m(10, 0).ts, 1900, AGORA, 1900, False)])

    def test_com_uma_medicao_ou_nenhuma_no_periodo_tudo_e_tracejado(self):
        uma = cotacao([m(10, 1900)], '5h', AGORA, PERIODOS['1M'])
        self.assertEqual(segmentos(uma, AGORA), [(m(10, 0).ts, 1900, AGORA, 1900, False)])
        nenhuma = cotacao([m(1, 1700)], '5h', AGORA, PERIODOS['5D'])
        self.assertEqual(segmentos(nenhuma, AGORA), [(AGORA - timedelta(days=5), 1700, AGORA, 1700, False)])


class Situacao(unittest.TestCase):
    def test_diz_quando_nao_ha_o_que_comparar(self):
        self.assertEqual(situacao([m(10, 1900)], '5h', AGORA, '1M'), 'uma única medição, em 10/12 12:00')
        self.assertEqual(situacao([m(1, 1700), m(2, 3800)], '5h', AGORA, '5D'), 'sem medição em 5D; a última foi em 02/12 12:00')
        self.assertIsNone(situacao([m(1, 1700), m(10, 3800)], '5h', AGORA, '5D'))


class UsoPorDia(unittest.TestCase):
    def test_dia_sem_uso_vale_zero_e_o_primeiro_dia_entra_inteiro(self):
        somas = agregar([ev(9, 8, 5), ev(10, 8, 1), ev(10, 20, 2), ev(12, 9, 4)], 'dia')
        dias = uso_por_dia(somas, ev(10, 12, 0).ts, AGORA)
        self.assertEqual([(d.day, v) for d, v in dias], [(10, 3), (11, 0), (12, 4)])


class Tela(unittest.TestCase):
    def setUp(self):
        self.raiz = tk.Tk()
        self.raiz.tk.call('tk', 'scaling', 96 / 72)  # medidas de texto iguais em qualquer tela
        self.raiz.withdraw()
        self.addCleanup(self.raiz.destroy)
        self.painel = Mercado(self.raiz)
        self.usar([ev(9, 8, 5), ev(10, 8, 12945)])
        relogio = mock.patch('medidor.grafico.agora', return_value=AGORA)
        relogio.start()
        self.addCleanup(relogio.stop)

    def usar(self, eventos):
        self.painel.eventos, self.painel.por_dia = eventos, agregar(eventos, 'dia')

    def casos(self):
        for nome, ms in (('várias', [m(1, 1700), m(8, 1600), m(10, 1900)]), ('uma', [m(10, 20000)]), ('antiga', [m(1, 9)]), ('nenhuma', [])):
            for periodo in PERIODOS:
                for tam in ((840, 300), (660, 150)):
                    with self.subTest(medicoes=nome, periodo=periodo, tam=tam):
                        self.painel.periodo, self.painel.medidas = periodo, ms
                        self.painel.desenhar(*tam)
                        yield tam

    def test_so_linhas_pontos_e_texto(self):
        cv = self.painel.cv
        for _ in self.casos():
            self.assertLessEqual({cv.type(i) for i in cv.find_all()}, {'line', 'oval', 'text'})

    def test_nenhum_texto_sai_da_area_nem_encosta_em_outro(self):
        cv = self.painel.cv
        for w, h in self.casos():
            caixas = [(cv.itemcget(i, 'text'), cv.bbox(i)) for i in cv.find_all() if cv.type(i) == 'text' and cv.itemcget(i, 'text')]
            for texto, (x0, y0, x1, y1) in caixas:
                self.assertTrue(x0 >= 0 and y0 >= 0 and x1 <= w and y1 <= h, f'cortado: {texto!r}')
            for k, (ta, a) in enumerate(caixas):
                for tb, b in caixas[k + 1:]:
                    livre = a[2] <= b[0] + 2 or b[2] <= a[0] + 2 or a[3] <= b[1] + 4 or b[3] <= a[1] + 4
                    self.assertTrue(livre, f'sobrepostos: {ta!r} e {tb!r}')

    def test_uma_medicao_no_periodo_fica_no_singular(self):
        self.painel.medidas, self.painel.periodo = [m(1, 1700), m(10, 1900)], '5D'
        self.painel.desenhar(840, 300)
        self.assertTrue(self.painel.cv.itemcget('info', 'text').endswith('· 1 medição'))

    def test_periodo_cobre_o_uso_mesmo_com_uma_medicao_recente_sem_inventar_linha_antes_dela(self):
        self.painel.medidas = [m(12, 1900)]
        self.usar([ev(d, 8, 10) for d in range(1, 13)])
        posicoes = {}
        for periodo, dias in (('5D', 5), ('1M', 11)):
            self.painel.periodo = periodo
            self.painel.desenhar(840, 300)
            cv = self.painel.cv
            posicoes[periodo] = self.painel._pontos_tela[0][0]
            self.assertIn(f'{AGORA - timedelta(days=dias):%d/%m}', ' '.join(cv.itemcget(i, 'text') for i in cv.find_all() if cv.type(i) == 'text'))
            tracejadas = [cv.coords(i) for i in cv.find_all() if cv.type(i) == 'line' and cv.itemcget(i, 'dash')]
            self.assertTrue(all(c[0] >= posicoes[periodo] - 1 for c in tracejadas))
        self.assertGreater(posicoes['5D'], 700)

    def test_atualizacao_automatica_nao_apaga_o_valor_do_mouse(self):
        ms = [m(1, 1700), m(10, 1900)]
        self.painel.atualizar(ms, self.painel.eventos, self.painel.por_dia)
        self.painel._mover(mock.Mock(x=self.painel._pontos_tela[-1][0]))
        self.painel.atualizar(ms, self.painel.eventos, self.painel.por_dia)
        self.assertEqual(self.painel.cv.itemcget('info', 'text'), '10/12 12:00 · 1.900 UE')
        self.painel._sair()
        self.painel.atualizar(ms, self.painel.eventos, self.painel.por_dia)
        self.assertEqual(self.painel.cv.find_withtag('mira'), ())

    def test_abertura_zero_nao_vira_estavel_nem_eixo_negativo(self):
        self.painel.atualizar([m(1, 0), m(10, 1900)], self.painel.eventos, self.painel.por_dia)
        self.assertEqual(self.painel.tickers['5h'][2].cget('text'), 'sem base para comparar')
        cv = self.painel.cv
        self.assertFalse([t for i in cv.find_all() if cv.type(i) == 'text' and (t := cv.itemcget(i, 'text')).startswith('-')])

    def test_mouse_mostra_a_medicao_e_sair_restaura(self):
        self.painel.medidas = [m(1, 1700), m(10, 1900)]
        self.painel.desenhar(840, 300)
        cv = self.painel.cv
        antes = cv.itemcget('info', 'text')
        x, y, *_ = self.painel._pontos_tela[-1]
        self.painel._mover(mock.Mock(x=x, y=y))
        self.assertEqual(cv.itemcget('info', 'text'), '10/12 12:00 · 1.900 UE')
        self.painel._sair()
        self.assertEqual((cv.itemcget('info', 'text'), cv.find_withtag('mira')), (antes, ()))


class Janela(unittest.TestCase):
    def setUp(self):
        from medidor import app
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        cfg = Config.carregar(Path(tmp.name) / 'c.json')
        isolado = mock.patch.object(app.oficial, 'ARQUIVO', Path(tmp.name) / 'oficial.jsonl')  # nunca o arquivo real
        isolado.start()
        self.addCleanup(isolado.stop)
        with mock.patch.object(app, 'PASTA', Path(tmp.name)), mock.patch.object(app.Config, 'carregar', return_value=cfg):
            self.app = app.App(com_widget=False)
        self.addCleanup(self.fechar)

    def fechar(self):
        raiz = self.app.raiz
        for i in raiz.tk.splitlist(raiz.tk.call('after', 'info')):
            raiz.after_cancel(i)
        self.app.sair()
        if self.app.leitura:  # a leitura roda em outra thread e segura o historico.db: apagar a pasta antes falha no Windows
            self.app.leitura.join(30)

    def test_primeira_aba_e_principal_e_nada_na_tela_diz_mercado(self):
        textos, fila = [self.app.raiz.title()], [self.app.raiz]
        while fila:
            el = fila.pop()
            fila += el.winfo_children()
            if 'text' in (el.keys() or ()):
                textos.append(str(el.cget('text')))
            if el.winfo_class() == 'TNotebook':
                abas = [el.tab(t, 'text') for t in el.tabs()]
        self.assertEqual(abas[0], 'Principal')
        self.assertNotIn('mercado', ' '.join(textos + abas).lower())

    def test_diz_que_e_estimativa_e_mostra_falha_do_historico(self):
        from medidor.app import texto_barra
        from medidor.resumo import Barra
        self.assertIn('≈ 50%', texto_barra(Barra(5, 10, 'medido', None)))
        self.assertIn('estimativa', self.app.ajuda.cget('text'))
        self.assertIn('claude.ai', self.app.ajuda.cget('text'))
        self.app.leitor._historico.aviso = 'O histórico não está sendo gravado (disco cheio).'
        self.app.mostrar()
        self.assertIn('disco cheio', self.app.ajuda.cget('text'))
        self.app.leitor._historico.aviso = None
        self.app.mostrar()
        self.assertNotIn('disco cheio', self.app.ajuda.cget('text'))

    def test_contas_pesadas_saem_da_thread_da_tela(self):
        import threading
        from medidor import app
        onde = []
        for nome in ('resumir', 'agregar'):
            original = getattr(app, nome)
            p = mock.patch.object(app, nome, side_effect=lambda *a, f=original: (onde.append(threading.current_thread()), f(*a))[1])
            p.start()
            self.addCleanup(p.stop)
        self.app.fila.get(timeout=5)  # a leitura da abertura
        self.app.lendo = False
        self.app.atualizar()
        self.app.fila.put(self.app.fila.get(timeout=5))
        self.app._receber()
        self.assertTrue(onde)
        self.assertNotIn(threading.main_thread(), onde)

    def test_renovacao_trocada_durante_a_leitura_vale_na_hora(self):
        r, _ = self.app.contas([])
        self.app.cfg.renovacao = (3, 2)
        self.app.mostrar(r)
        self.assertIn('renova em', self.app.frS.cget('text'))

    def test_historico_fica_ao_lado_da_configuracao(self):
        self.assertEqual(self.app.leitor._historico.arquivo, self.app.cfg.arquivo.with_name('historico.db'))

    def test_rodape_e_grafico_cabem_no_tamanho_normal_e_no_minimo(self):
        raiz = self.app.raiz
        ajuda = next(el for el in raiz.winfo_children() if el.winfo_class() == 'TLabel')
        for w, h in ((900, 640), raiz.minsize()):
            with self.subTest(tamanho=(w, h)):
                raiz.geometry(f'{w}x{h}')
                for _ in range(3):
                    raiz.update()
                self.assertGreaterEqual(ajuda.winfo_height(), ajuda.winfo_reqheight())
                self.assertLessEqual(ajuda.winfo_y() + ajuda.winfo_height(), h)
                self.assertGreaterEqual(self.app.mercado.cv.winfo_height(), 150)


if __name__ == '__main__':
    unittest.main()
