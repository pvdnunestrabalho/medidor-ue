import tempfile
import unittest
from pathlib import Path

from medidor.config import Config


class ConfigTeste(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.arq = Path(self.tmp.name) / 'sub' / 'config.json'

    def tearDown(self):
        self.tmp.cleanup()

    def test_sem_arquivo_comeca_vazio(self):
        c = Config.carregar(self.arq)
        self.assertEqual((c.renovacao, c.widget), (None, None))

    def test_grava_e_volta_ao_reabrir_ignorando_campos_antigos(self):
        self.arq.parent.mkdir(parents=True)
        self.arq.write_text('{"marcados_5h": [1], "renovacao": [3, 0]}', encoding='utf-8')
        c = Config.carregar(self.arq)
        c.renovacao, c.widget = (3, 14), (10, 20)
        c.salvar()
        d = Config.carregar(self.arq)
        self.assertEqual((d.renovacao, d.widget), ((3, 14), (10, 20)))
        self.assertNotIn('marcados', self.arq.read_text(encoding='utf-8'))

    def test_arquivo_estragado_nao_derruba_o_app(self):
        self.arq.parent.mkdir(parents=True)
        self.arq.write_text('{isto não é json', encoding='utf-8')
        self.assertIsNone(Config.carregar(self.arq).renovacao)
        self.arq.write_text('{"renovacao": [9, 99], "widget": "x"}', encoding='utf-8')
        c = Config.carregar(self.arq)
        self.assertEqual((c.renovacao, c.widget), (None, None))

    def test_idioma_comeca_em_portugues_grava_e_recusa_lingua_desconhecida(self):
        self.assertEqual(Config.carregar(self.arq).idioma, 'pt')
        c = Config.carregar(self.arq)
        c.idioma = 'en'
        c.salvar()
        self.assertEqual(Config.carregar(self.arq).idioma, 'en')
        self.arq.write_text('{"idioma": "klingon"}', encoding='utf-8')
        self.assertEqual(Config.carregar(self.arq).idioma, 'pt')


if __name__ == '__main__':
    unittest.main()
