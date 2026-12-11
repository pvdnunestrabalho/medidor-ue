import unittest


class AppTeste(unittest.TestCase):
    def test_a_tela_importa_e_a_cor_segue_a_porcentagem(self):
        from medidor.app import cor
        from medidor.grafico import seta
        self.assertEqual([seta(7.34), seta(-2), seta(0)], ['▲ +7,3%', '▼ -2,0%', '■ 0,0%'])
        self.assertEqual([cor(None), cor(10), cor(70), cor(90)], ['azul', 'verde', 'amarelo', 'vermelho'])


if __name__ == '__main__':
    unittest.main()
