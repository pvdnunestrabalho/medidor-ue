import unittest


class AppTeste(unittest.TestCase):
    def test_a_tela_importa_e_a_cor_segue_a_porcentagem(self):
        from medidor.app import cor
        from medidor.idioma import variacao as seta
        self.assertEqual([seta(7.34), seta(-2), seta(0)], ['▲ +7,3%', '▼ -2,0%', '■ 0,0%'])
        self.assertEqual([cor(None), cor(10), cor(70), cor(90)], ['azul', 'verde', 'amarelo', 'vermelho'])


    def test_porcentagem_digitada_aceita_virgula_e_sinal_e_recusa_lixo(self):
        from medidor.app import pct_digitado
        self.assertEqual([pct_digitado(t) for t in ('35', ' 35% ', '35,5', '')], [35, 35, 35.5, None])
        for ruim in ('abc', '120', '-4', '1e9'):
            with self.subTest(ruim=ruim), self.assertRaises(ValueError):
                pct_digitado(ruim)

    def test_cor_da_variacao_e_neutra_quando_estavel(self):
        from medidor.app import cor_variacao
        from medidor.grafico import APAGADO, DESCE, SOBE
        self.assertEqual([cor_variacao(v, ruim_se_sobe=True) for v in (None, 5.6, -6.9, 7, -12)],
                         [APAGADO, APAGADO, APAGADO, DESCE, SOBE])
        self.assertEqual([cor_variacao(v, ruim_se_sobe=False) for v in (8, -8)], [SOBE, DESCE])


if __name__ == '__main__':
    unittest.main()
