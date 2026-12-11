import unittest
from datetime import datetime, timedelta, timezone

from medidor.mercado import PERIODOS, cotacao
from medidor.nucleo import Medida

UTC = timezone.utc


def m(dia, ue, tipo='5h'):
    return Medida(datetime(2026, 12, dia, 12, tzinfo=UTC), tipo, ue)


AGORA = datetime(2026, 12, 12, 12, tzinfo=UTC)


class Cotacao(unittest.TestCase):
    def test_variacao_compara_com_o_valor_que_valia_no_inicio_do_periodo(self):
        ms = [m(1, 1700), m(5, 1600), m(10, 1900), m(11, 3000, 'semana')]
        c = cotacao(ms, '5h', AGORA, PERIODOS['5D'])
        self.assertEqual([p.ue for p in c.pontos], [1900])
        self.assertEqual((c.inicio, c.abertura, c.atual), (AGORA - timedelta(days=5), 1600, 1900))
        self.assertAlmostEqual(c.variacao, 100 * (1900 / 1600 - 1))
        self.assertEqual((c.minimo, c.maximo), (1600, 1900))

    def test_sem_valor_antes_do_periodo_abre_no_primeiro_ponto(self):
        c = cotacao([m(8, 4000), m(10, 3800)], '5h', AGORA, PERIODOS['1M'])
        self.assertEqual((c.abertura, c.atual), (4000, 3800))
        self.assertAlmostEqual(c.variacao, -5)
        self.assertEqual(c.inicio, datetime(2026, 12, 8, 12, tzinfo=UTC))  # o gráfico começa no primeiro dado

    def test_periodo_sem_batida_repete_o_ultimo_valor_conhecido(self):
        c = cotacao([m(1, 1700)], '5h', AGORA, PERIODOS['5D'])
        self.assertEqual((c.pontos, c.abertura, c.atual, c.variacao), ([], 1700, 1700, 0))

    def test_sem_nenhuma_batida_nao_ha_cotacao(self):
        self.assertIsNone(cotacao([m(1, 1700, 'semana')], '5h', AGORA, PERIODOS['Tudo']))

    def test_tudo_comeca_na_primeira_batida(self):
        c = cotacao([m(1, 1700), m(10, 1900)], '5h', AGORA, PERIODOS['Tudo'])
        self.assertEqual((c.abertura, c.inicio), (1700, datetime(2026, 12, 1, 12, tzinfo=UTC)))


if __name__ == '__main__':
    unittest.main()
