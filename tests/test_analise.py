import unittest
from datetime import date, datetime, timedelta, timezone

from medidor.analise import Diagnostico, comparar_uso, media_movel, oficiais, serie_diaria, valor_1pct
from medidor.nucleo import MIN_BATIDAS, Medida
from medidor.oficial import Intervalo

HOJE = date(2026, 12, 17)
AGORA = datetime(2026, 12, 17, 12, tzinfo=timezone.utc)


def dias(de: int, ate: int, ue: float) -> dict[str, float]:
    """UE igual em cada dia de `de` a `ate` dias atrás (inclusive)."""
    return {(HOJE - timedelta(days=d)).isoformat(): ue for d in range(ate, de - 1, -1)}


class Uso(unittest.TestCase):
    def test_media_movel_usa_o_que_tem_no_comeco(self):
        self.assertEqual(media_movel([2, 4, 6, 8], 2), [2, 3, 5, 7])
        self.assertEqual(media_movel([], 7), [])

    def test_serie_diaria_poe_zero_nos_dias_sem_uso(self):
        s = serie_diaria({'2026-12-15': 5.0}, HOJE, 3)
        self.assertEqual(s, [(date(2026, 12, 15), 5.0), (date(2026, 12, 16), 0.0), (date(2026, 12, 17), 0.0)])

    def test_compara_a_ultima_semana_com_as_4_anteriores_sem_contar_o_dia_de_hoje(self):
        por_dia = {**dias(8, 35, 100), **dias(1, 7, 80), HOJE.isoformat(): 5000}
        c = comparar_uso(por_dia, HOJE)
        self.assertEqual((c.recente, c.base, c.veredito), (80, 100, 'caiu'))
        self.assertAlmostEqual(c.variacao, -20)

    def test_base_comeca_no_primeiro_dia_de_uso(self):
        # quem começou há 15 dias: a base são 8 dias, não 28 com zeros que inventariam alta
        c = comparar_uso({**dias(8, 15, 100), **dias(1, 7, 100)}, HOJE)
        self.assertEqual((c.base, c.veredito), (100, 'estável'))

    def test_menos_de_uma_semana_de_base_sao_poucos_dados(self):
        c = comparar_uso({**dias(8, 12, 100), **dias(1, 7, 300)}, HOJE)
        self.assertEqual(c.veredito, 'poucos dados')
        self.assertIsNone(c.variacao)
        self.assertEqual(comparar_uso({}, HOJE).veredito, 'poucos dados')

    def test_base_zerada_nao_divide_por_zero(self):
        c = comparar_uso({(HOJE - timedelta(days=40)).isoformat(): 0.0, **dias(1, 7, 50)}, HOJE)
        self.assertEqual(c.veredito, 'poucos dados')


def batidas(ues_recentes, ues_base, tipo='semana'):
    return ([Medida(AGORA - timedelta(days=1, hours=i), tipo, v) for i, v in enumerate(ues_recentes)]
            + [Medida(AGORA - timedelta(days=10 + i), tipo, v) for i, v in enumerate(ues_base)])


class Valor(unittest.TestCase):
    def test_valor_de_1pct_e_o_limite_dividido_por_100(self):
        v = valor_1pct(batidas([800] * MIN_BATIDAS, [1000] * MIN_BATIDAS), [], 'semana', AGORA)
        self.assertEqual((v.atual, v.fonte, v.tendencia.veredito), (8, 'avisos', 'caiu'))
        self.assertAlmostEqual(v.tendencia.variacao, -20)

    def test_leitura_oficial_vira_ue_por_ponto_vezes_100(self):
        i = Intervalo(inicio=AGORA - timedelta(hours=3), fim=AGORA - timedelta(hours=1), pontos=10, ue=95, modelo='m')
        self.assertEqual(oficiais([i], 'semana'), [Medida(i.fim, 'semana', 950)])

    def test_sem_batidas_suficientes_usa_as_leituras_oficiais(self):
        ofi = batidas([900] * MIN_BATIDAS, [1000] * MIN_BATIDAS)
        v = valor_1pct(batidas([700], []), ofi, 'semana', AGORA)
        self.assertEqual((v.fonte, v.tendencia.veredito), ('oficial', 'caiu'))
        self.assertEqual(v.atual, 9)

    def test_sem_nada_nao_ha_valor(self):
        v = valor_1pct([], [], '5h', AGORA)
        self.assertEqual((v.atual, v.fonte, v.tendencia.veredito), (None, None, 'poucos dados'))

    def test_so_conta_o_limite_escolhido(self):
        v = valor_1pct(batidas([500] * MIN_BATIDAS, [500] * MIN_BATIDAS, '5h'), [], 'semana', AGORA)
        self.assertIsNone(v.atual)


class Diag(unittest.TestCase):
    def test_plano_por_semana_e_uso_dividido_pelo_valor(self):
        d = Diagnostico(uso=-12, valor=-18)
        self.assertAlmostEqual(d.plano, 100 * (0.88 / 0.82 - 1))
        self.assertEqual((d.rumo, d.causa), ('mais_rapido', 'limite'))

    def test_causas(self):
        casos = {(20, 0): ('mais_rapido', 'uso'), (20, -20): ('mais_rapido', 'ambos'), (-20, 0): ('mais_devagar', 'uso'),
                 (0, 25): ('mais_devagar', 'limite'), (-20, 20): ('mais_devagar', 'ambos'), (3, -2): ('estavel', None),
                 (20, 20): ('estavel', None)}
        for (u, v), esperado in casos.items():
            with self.subTest(uso=u, valor=v):
                d = Diagnostico(uso=u, valor=v)
                self.assertEqual((d.rumo, d.causa), esperado)

    def test_sem_um_dos_lados_sao_poucos_dados(self):
        for u, v in ((None, -10), (10, None), (None, None)):
            d = Diagnostico(uso=u, valor=v)
            self.assertEqual((d.rumo, d.causa, d.plano), ('poucos', None, None))

    def test_valor_que_cai_100_por_cento_nao_quebra(self):
        self.assertEqual(Diagnostico(uso=0, valor=-100).rumo, 'poucos')


if __name__ == '__main__':
    unittest.main()
