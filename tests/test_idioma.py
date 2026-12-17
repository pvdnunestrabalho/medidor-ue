import string
import unittest
from datetime import datetime, timezone

from medidor import idioma
from medidor.resumo import fmt


class Idioma(unittest.TestCase):
    def tearDown(self):
        idioma.definir('pt')

    def test_as_duas_linguas_tem_as_mesmas_chaves_e_os_mesmos_campos(self):
        pt, en = idioma.TEXTOS['pt'], idioma.TEXTOS['en']
        self.assertEqual(set(pt), set(en))
        campos = lambda s: {c for _, c, _, _ in string.Formatter().parse(s) if c} if isinstance(s, str) else None  # noqa: E731
        for k in pt:
            with self.subTest(chave=k):
                self.assertEqual(type(pt[k]), type(en[k]))
                if isinstance(pt[k], (list, tuple)):
                    self.assertEqual(len(pt[k]), len(en[k]))
                else:
                    self.assertEqual(campos(pt[k]), campos(en[k]))
                self.assertTrue(pt[k] and en[k])

    def test_troca_de_lingua_muda_texto_e_numero(self):
        self.assertEqual((idioma.tr('aba_painel'), fmt(27852.4), fmt(3.14)), ('Painel', '27.852', '3,1'))
        idioma.definir('en')
        self.assertEqual((idioma.tr('aba_painel'), fmt(27852.4), fmt(3.14)), ('Dashboard', '27,852', '3.1'))

    def test_lingua_desconhecida_cai_no_portugues(self):
        idioma.definir('xx')
        self.assertEqual(idioma.atual(), 'pt')

    def test_campos_sao_preenchidos(self):
        self.assertEqual(idioma.tr('renova_em', t='2h14'), 'renova em 2h14')
        idioma.definir('en')
        self.assertEqual(idioma.tr('renova_em', t='2h14'), 'resets in 2h14')

    def test_data_curta_segue_a_lingua(self):
        t = datetime(2026, 12, 3, 15, tzinfo=timezone.utc)
        self.assertEqual(idioma.data(t, timezone.utc), '03/12')
        idioma.definir('en')
        self.assertEqual(idioma.data(t, timezone.utc), '12/03')

    def test_porcentagem_com_sinal(self):
        self.assertEqual([idioma.variacao(v) for v in (7.34, -2, 0)], ['▲ +7,3%', '▼ -2,0%', '■ 0,0%'])
        idioma.definir('en')
        self.assertEqual(idioma.variacao(-2), '▼ -2.0%')


if __name__ == '__main__':
    unittest.main()
