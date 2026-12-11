"""A porcentagem oficial do plano, gravada pela barra de status, e quanto trabalho cabe em 1% dela."""
import io
import json
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from medidor import oficial
from medidor.nucleo import Evento

UTC = timezone.utc
RAIZ = Path(__file__).resolve().parent.parent
T0 = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
RENOVA = int((T0 + timedelta(hours=3)).timestamp())


def barra(h5, sem=10.0, renova=RENOVA, modelo='claude-opus-5-5'):
    """O que o Claude Code entrega à barra de status (só os campos que importam aqui)."""
    return {'session_id': 'abc', 'model': {'id': modelo, 'display_name': 'Opus'},
            'rate_limits': {'five_hour': {'used_percentage': h5, 'resets_at': renova},
                            'seven_day': {'used_percentage': sem, 'resets_at': RENOVA + 86400 * 4}}}


def ev(minutos, ue, modelo='claude-opus-5-5'):
    return Evento(ts=T0 + timedelta(minutes=minutos), sessao='abc', projeto='p', modelo=modelo, ue=ue, tokens=1)


class Gravar(unittest.TestCase):
    def setUp(self):
        self.pasta = tempfile.TemporaryDirectory()
        self.addCleanup(self.pasta.cleanup)
        self.arquivo = Path(self.pasta.name) / 'oficial.jsonl'

    def test_grava_so_quando_a_porcentagem_muda_e_mostra_na_barra(self):
        texto = oficial.gravar(barra(20), self.arquivo, T0)
        self.assertEqual(texto, '5h 20% | semana 10%')
        oficial.gravar(barra(20), self.arquivo, T0 + timedelta(minutes=1))
        oficial.gravar(barra(23.5), self.arquivo, T0 + timedelta(minutes=9))
        lidas = oficial.ler(self.arquivo)
        self.assertEqual([(l.h5, l.ts) for l in lidas], [(20, T0), (23.5, T0 + timedelta(minutes=9))])
        self.assertEqual(lidas[0].modelo, 'claude-opus-5-5')
        self.assertEqual(lidas[0].h5_renova, datetime.fromtimestamp(RENOVA, UTC))
        self.assertEqual(lidas[0].sem_renova, datetime.fromtimestamp(RENOVA + 86400 * 4, UTC))

    def test_leitura_velha_de_outra_conversa_nao_entra(self):
        # A conversa A mede 40; a B, parada, repete o 30 da última resposta dela; A volta a mostrar 40.
        for minuto, h5 in ((0, 30), (5, 40), (6, 30), (7, 40), (9, 30)):
            oficial.gravar(barra(h5), self.arquivo, T0 + timedelta(minutes=minuto))
        # e uma conversa parada desde a janela anterior não abre uma janela "nova"
        oficial.gravar(barra(90, renova=RENOVA - 5 * 3600), self.arquivo, T0 + timedelta(minutes=10))
        self.assertEqual([l.h5 for l in oficial.ler(self.arquivo)], [30, 40])

    def test_janela_nova_e_semana_que_sobe_sao_gravadas(self):
        oficial.gravar(barra(80, sem=50), self.arquivo, T0)
        oficial.gravar(barra(80, sem=51), self.arquivo, T0 + timedelta(minutes=5))
        oficial.gravar(barra(2, sem=51, renova=RENOVA + 5 * 3600), self.arquivo, T0 + timedelta(hours=4))
        self.assertEqual([(l.h5, l.sem) for l in oficial.ler(self.arquivo)], [(80, 50), (80, 51), (2, 51)])

    def test_sem_limites_nao_grava_nem_quebra(self):
        self.assertEqual(oficial.gravar({'model': {'id': 'x'}}, self.arquivo, T0), '')
        self.assertEqual(oficial.gravar({'rate_limits': {'five_hour': {'used_percentage': 'muito'}}}, self.arquivo, T0), '')
        self.assertFalse(self.arquivo.exists())

    def test_linha_estragada_no_arquivo_e_pulada(self):
        oficial.gravar(barra(5), self.arquivo, T0)
        with self.arquivo.open('a', encoding='utf-8') as f:
            f.write('{quebrada\n')
        oficial.gravar(barra(7), self.arquivo, T0 + timedelta(minutes=5))
        self.assertEqual([l.h5 for l in oficial.ler(self.arquivo)], [5, 7])

    def test_script_da_barra_nunca_falha(self):
        import os
        script, ambiente = RAIZ / 'barra_status.py', {**os.environ, 'MEDIDOR_OFICIAL': str(self.arquivo)}
        rodar = lambda entrada: subprocess.run([sys.executable, str(script)], input=entrada, capture_output=True, text=True,
                                               timeout=30, env=ambiente)
        for entrada in ('isto nao e json', ''):
            r = rodar(entrada)
            self.assertEqual((r.returncode, r.stdout.strip()), (0, ''), r.stderr)
        r = rodar(json.dumps(barra(42)))
        self.assertEqual((r.returncode, r.stdout.strip()), (0, '5h 42% | semana 10%'), r.stderr)
        self.assertEqual([l.h5 for l in oficial.ler(self.arquivo)], [42])


class Cambio(unittest.TestCase):
    """Quanto trabalho (UE) cabe em 1 ponto da janela de 5 horas."""

    def leituras(self, *pontos, renova=RENOVA):
        return [oficial.Leitura(ts=T0 + timedelta(minutes=m), h5=p, h5_renova=datetime.fromtimestamp(renova, UTC),
                                sem=None, sem_renova=None, modelo='claude-opus-5-5') for m, p in pontos]

    def test_ue_entre_duas_leituras_dividida_pelos_pontos(self):
        eventos = [ev(5, 300), ev(15, 600), ev(25, 999)]
        r = oficial.cambio(self.leituras((0, 20), (20, 30)), eventos)
        self.assertEqual(len(r), 1)
        self.assertAlmostEqual(r[0].por_ponto, 90)  # 900 UE em 10 pontos
        self.assertEqual(r[0].modelo, 'claude-opus-5-5')

    def test_arquivo_antigo_com_leitura_velha_no_meio_e_limpo_na_conta(self):
        eventos = [ev(10, 900), ev(21.5, 1)]
        r = oficial.cambio(self.leituras((0, 30), (20, 40), (21, 30), (22, 40)), eventos)
        self.assertEqual([round(i.por_ponto) for i in r], [90])  # o 30 velho não cria um salto de 10 pontos com 1 UE

    def test_pula_intervalos_que_nao_dizem_nada(self):
        eventos = [ev(5, 100), ev(35, 100, 'claude-sonnet-5-5'), ev(36, 100), ev(75, 100)]
        r = oficial.cambio(self.leituras((0, 20), (10, 21), (30, 21), (40, 30), (60, 30), (70, 33)), eventos)
        # 0-10 e 60-70 subiram menos de 5 pontos, que o arredondamento distorce; 10-30 não subiu; 30-40 tem dois modelos meio a meio; 60-70 sem gasto local não entra
        self.assertEqual(r, [])

    def test_janela_que_renovou_no_meio_nao_entra(self):
        leituras = self.leituras((0, 80)) + self.leituras((30, 5), renova=RENOVA + 5 * 3600)
        self.assertEqual(oficial.cambio(leituras, [ev(10, 500)]), [])

    def test_resumo_por_semana_e_modelo_usa_a_mediana(self):
        eventos = [ev(m, ue) for m, ue in ((5, 500), (25, 750), (45, 2500))]
        r = oficial.cambio(self.leituras((0, 10), (20, 15), (40, 20), (60, 25)), eventos)
        semanas = oficial.por_semana(r)
        self.assertEqual(len(semanas), 1)
        self.assertEqual(semanas[0].modelo, 'claude-opus-5-5')
        self.assertAlmostEqual(semanas[0].por_ponto, 150)  # mediana de 100, 150 e 500
        self.assertEqual(semanas[0].intervalos, 3)


if __name__ == '__main__':
    unittest.main()
