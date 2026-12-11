import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from medidor.config import Config
from medidor.nucleo import Batida, Evento
from medidor.resumo import fmt, por_semana, resumir

UTC = timezone.utc


def ev(h, ue, dia=3):
    return Evento(datetime(2026, 12, dia, h, tzinfo=UTC), 's', 'p', 'claude-opus-5-5', ue, 10, 1)


class ResumoTeste(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = Config.carregar(Path(self.tmp.name) / 'c.json')

    def tearDown(self):
        self.tmp.cleanup()

    def test_janela_atual_comparada_ao_recorde_das_janelas_anteriores(self):
        eventos = [ev(1, 400, dia=1), ev(10, 100), ev(11, 100)]
        r = resumir(eventos, [], datetime(2026, 12, 3, 12, 30, tzinfo=UTC), self.cfg, UTC)
        self.assertEqual((r.janela.ue, r.janela.teto, r.janela.tipo), (200, 400, 'recorde'))
        self.assertAlmostEqual(r.janela.pct, 50)
        self.assertEqual(r.janela.renova, datetime(2026, 12, 3, 15, tzinfo=UTC))
        self.assertEqual((r.hoje, r.mes, r.ano), (200, 600, 600))

    def test_batida_medida_manda_no_teto_e_sem_janela_aberta_mostra_zero(self):
        eventos = [ev(1, 400)]
        batidas = [Batida(datetime(2026, 12, 3, 4, tzinfo=UTC), '5h', datetime(2026, 12, 3, 6, tzinfo=UTC))]
        r = resumir(eventos, batidas, datetime(2026, 12, 3, 12, tzinfo=UTC), self.cfg, UTC)
        self.assertEqual((r.janela.ue, r.janela.teto, r.janela.tipo, r.janela.renova), (0, 400, 'medido', None))
        self.assertEqual(r.tendencia_5h.n_recente, 1)

    def test_renovacao_detectada_vale_mais_que_a_escolhida_na_tela(self):
        self.cfg.renovacao = (0, 0)
        batidas = [Batida(datetime(2026, 11, 28, tzinfo=UTC), 'semana', datetime(2026, 12, 3, 2, tzinfo=UTC))]
        r = resumir([ev(10, 1)], batidas, datetime(2026, 12, 3, 12, tzinfo=UTC), self.cfg, UTC)
        self.assertEqual((r.semana_inicio, r.renovacao, r.renovacao_auto), (datetime(2026, 12, 3, 2, tzinfo=UTC), (3, 2), True))

    def test_recorde_semanal_e_a_maior_semana_corrida_anterior(self):
        # agora = dia 20 12h; semana atual = [13 12h, 20 12h]; anterior = [6 12h, 13 12h) com 7 + 5
        eventos = [ev(13, 7, dia=6), ev(11, 5, dia=13), ev(13, 2, dia=13), ev(10, 1, dia=20)]
        r = resumir(eventos, [], datetime(2026, 12, 20, 12, tzinfo=UTC), self.cfg, UTC)
        self.assertEqual((r.semana.ue, r.semana.teto), (3, 12))
        self.assertEqual((r.hoje, r.mes, r.ano), (1, 15, 15))

    def test_tabela_por_semana_alinhada_a_renovacao(self):
        self.cfg.renovacao = (3, 2)  # quinta 02h
        eventos = [ev(10, 5, dia=1), ev(4, 7, dia=3), ev(9, 1, dia=4)]
        batidas = [Batida(datetime(2026, 12, 1, 11, tzinfo=UTC), '5h', datetime(2026, 12, 1, 15, tzinfo=UTC))]
        r = resumir(eventos, batidas, datetime(2026, 12, 4, 12, tzinfo=UTC), self.cfg, UTC)
        linhas = por_semana(eventos, r)
        self.assertEqual([(l.inicio.day, l.ue, l.batidas_5h, l.limite_5h) for l in linhas],
                         [(3, 8, 0, None), (26, 5, 1, 5)])

    def test_formata_no_padrao_brasileiro(self):
        self.assertEqual(fmt(27852.4), '27.852')
        self.assertEqual(fmt(3.14159), '3,1')
        self.assertEqual(fmt(0), '0')



class TamanhoDoLimite(unittest.TestCase):
    """Os dois métodos lado a lado: somar o gasto até o aviso de limite e dividir o gasto pelos pontos da % oficial."""
    AGORA = datetime(2026, 12, 20, 12, tzinfo=UTC)

    def medida(self, dia, ue, tipo='5h'):
        from medidor.nucleo import Medida
        return Medida(datetime(2026, 12, dia, 10, tzinfo=UTC), tipo, ue)

    def intervalo(self, dia, ue_por_ponto, modelo='claude-opus-5-5', pontos=10):
        from medidor.oficial import Intervalo
        fim = datetime(2026, 12, dia, 10, tzinfo=UTC)
        return Intervalo(inicio=fim, fim=fim, pontos=pontos, ue=ue_por_ponto * pontos, modelo=modelo)

    def test_faixa_mostra_mediana_e_quartis(self):
        from medidor.resumo import faixa
        f = faixa([100, 200, 300, 400, 500])
        self.assertEqual((f.mediana, f.baixo, f.alto, f.n), (300, 200, 400, 5))
        um = faixa([250])
        self.assertEqual((um.mediana, um.baixo, um.alto, um.n), (250, 250, 250, 1))
        self.assertIsNone(faixa([]))

    def test_cada_janela_tem_os_dois_metodos_e_o_oficial_separado_por_modelo(self):
        from medidor.resumo import tamanho_limites
        medidas = [self.medida(d, ue) for d, ue in ((10, 1800), (12, 2000), (14, 2200))] + [self.medida(15, 15000, 'semana')]
        i5 = [self.intervalo(11, 20), self.intervalo(13, 21), self.intervalo(13, 9, 'claude-sonnet-5-5')]
        linhas = tamanho_limites(medidas, i5, [], self.AGORA)
        resumo = [(l.janela, l.metodo, l.modelo, l.faixa.mediana, l.faixa.n, l.diverge) for l in linhas]
        self.assertEqual(resumo, [
            ('5h', 'avisos', 'todos', 2000, 3, False),
            ('5h', 'oficial', 'claude-opus-5-5', 2050, 2, False),   # 1% vale ~20,5 UE: 100% vale ~2.050
            ('5h', 'oficial', 'claude-sonnet-5-5', 900, 1, True),   # fora da faixa dos avisos: os métodos discordam
            ('semana', 'avisos', 'todos', 15000, 1, False)])

    def test_medicao_velha_fica_de_fora_e_sem_dados_nao_ha_linha(self):
        from medidor.resumo import tamanho_limites
        self.assertEqual(tamanho_limites([self.medida(1, 9999)], [self.intervalo(1, 50)], [], self.AGORA, dias=7), [])
        self.assertEqual(tamanho_limites([], [], [], self.AGORA), [])


if __name__ == '__main__':
    unittest.main()
