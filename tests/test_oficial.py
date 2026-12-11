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

    def test_porcentagem_fora_de_0_a_100_e_recusada(self):
        # Bug já visto no Claude Code: used_percentage trazia o horário de renovação (epoch) no lugar da porcentagem.
        self.assertEqual(oficial.gravar(barra(RENOVA), self.arquivo, T0), '')
        self.assertEqual(oficial.gravar(barra(-3), self.arquivo, T0), '')
        self.assertFalse(self.arquivo.exists())
        # semana estragada não derruba a leitura de 5 h, só fica sem semana
        self.assertEqual(oficial.gravar(barra(30, sem=RENOVA), self.arquivo, T0), '5h 30%')
        self.assertEqual([(l.h5, l.sem) for l in oficial.ler(self.arquivo)], [(30, None)])

    def test_renovacao_que_varia_um_segundo_e_a_mesma_janela(self):
        oficial.gravar(barra(20, renova=RENOVA), self.arquivo, T0)
        oficial.gravar(barra(30, renova=RENOVA + 1), self.arquivo, T0 + timedelta(minutes=5))
        oficial.gravar(barra(25, renova=RENOVA - 1), self.arquivo, T0 + timedelta(minutes=6))  # velha: não entra
        lidas = oficial.ler(self.arquivo)
        self.assertEqual([l.h5 for l in lidas], [20, 30])
        self.assertEqual([i.pontos for i in oficial.cambio(lidas, [ev(2, 500)])], [10])  # as duas na mesma janela

    def test_arquivo_antigo_com_renovacao_quebrada_em_segundos_e_agrupado_ao_ler(self):
        with self.arquivo.open('w', encoding='utf-8') as f:
            for minuto, h5, renova in ((0, 10, RENOVA), (30, 20, RENOVA + 1)):
                f.write(json.dumps({'ts': (T0 + timedelta(minutes=minuto)).isoformat(), 'h5': h5, 'h5_renova': renova,
                                    'sem': None, 'sem_renova': None, 'modelo': 'claude-opus-5-5'}) + '\n')
        r = oficial.cambio(oficial.ler(self.arquivo), [ev(10, 500)])
        self.assertEqual([i.pontos for i in r], [10])

    def test_leitura_digitada_entra_como_manual(self):
        h5_renova, sem_renova = T0 + timedelta(hours=3), T0 + timedelta(days=4)
        self.assertTrue(oficial.registrar(35, 12, h5_renova, sem_renova, self.arquivo, T0))
        self.assertTrue(oficial.registrar(48, None, h5_renova, sem_renova, self.arquivo, T0 + timedelta(minutes=40)))
        lidas = oficial.ler(self.arquivo)
        self.assertEqual([(l.h5, l.sem, l.modelo) for l in lidas], [(35, 12, 'manual'), (48, None, 'manual')])
        self.assertEqual(lidas[0].h5_renova, h5_renova)
        self.assertEqual(lidas[0].sem_renova, sem_renova)

    def test_leitura_digitada_invalida_ou_menor_e_recusada(self):
        h5_renova = T0 + timedelta(hours=3)
        self.assertFalse(oficial.registrar(120, None, h5_renova, None, self.arquivo, T0))
        self.assertFalse(oficial.registrar(-1, None, h5_renova, None, self.arquivo, T0))
        self.assertFalse(oficial.registrar(30, None, None, None, self.arquivo, T0))  # sem janela aberta não dá para situar
        self.assertFalse(self.arquivo.exists())
        self.assertTrue(oficial.registrar(30, None, h5_renova, None, self.arquivo, T0))
        self.assertFalse(oficial.registrar(25, None, h5_renova, None, self.arquivo, T0 + timedelta(minutes=5)))
        self.assertEqual([l.h5 for l in oficial.ler(self.arquivo)], [30])

    def test_digitada_e_barra_com_renovacoes_diferentes_sao_a_mesma_janela(self):
        # O medidor calcula a janela pelo 1º uso deste PC (15:40); a oficial começou antes, no site (renova 15:00).
        self.assertTrue(oficial.registrar(40, None, datetime.fromtimestamp(RENOVA, UTC) + timedelta(minutes=40), None,
                                          self.arquivo, T0))
        oficial.gravar(barra(46), self.arquivo, T0 + timedelta(minutes=30))
        oficial.gravar(barra(44), self.arquivo, T0 + timedelta(minutes=31))  # velha: não entra
        self.assertEqual([l.h5 for l in oficial.ler(self.arquivo)], [40, 46])
        self.assertEqual([i.pontos for i in oficial.cambio(oficial.ler(self.arquivo), [ev(10, 600)])], [6])

    def test_semana_digitada_sem_dia_de_renovacao_nao_e_gravada(self):
        oficial.registrar(40, 20, T0 + timedelta(hours=3), None, self.arquivo, T0)
        self.assertEqual([(l.h5, l.sem) for l in oficial.ler(self.arquivo)], [(40, None)])

    def test_renovacao_absurda_no_arquivo_nao_derruba_a_leitura(self):
        with self.arquivo.open('w', encoding='utf-8') as f:
            f.write(json.dumps({'ts': T0.isoformat(), 'h5': 10, 'h5_renova': 1e20, 'sem': None, 'sem_renova': None}) + '\n')
        oficial.gravar(barra(20), self.arquivo, T0 + timedelta(minutes=5))
        self.assertEqual([(l.h5, l.h5_renova) for l in oficial.ler(self.arquivo)], [(10, None), (20, datetime.fromtimestamp(RENOVA, UTC))])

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

    def test_leituras_de_1_em_1_ponto_formam_um_intervalo(self):
        # Com a barra rodando, a % sobe 1 ponto por leitura: os pontos se acumulam até dar 5 ou mais.
        leituras = self.leituras(*[(5 * k, 20 + k) for k in range(11)])
        r = oficial.cambio(leituras, [ev(12, 400), ev(37, 600)])
        self.assertEqual([(i.pontos, i.inicio, i.fim) for i in r],
                         [(5, T0, T0 + timedelta(minutes=25)), (5, T0 + timedelta(minutes=25), T0 + timedelta(minutes=50))])
        self.assertEqual([round(i.por_ponto) for i in r], [80, 120])

    def test_leitura_velha_intercalada_com_outra_janela_nao_entra(self):
        velha = datetime.fromtimestamp(RENOVA - 5 * 3600, UTC)
        leituras = (self.leituras((0, 30)) + [oficial.Leitura(T0 + timedelta(minutes=1), 90, velha, None, None, 'x')]
                    + self.leituras((2, 25), (20, 40)))
        r = oficial.cambio(leituras, [ev(10, 1000)])
        self.assertEqual([(i.pontos, round(i.por_ponto)) for i in r], [(10, 100)])

    def test_leitura_sem_renovacao_nao_quebra_o_intervalo(self):
        w = datetime.fromtimestamp(RENOVA + 86400 * 4, UTC)
        leituras = [oficial.Leitura(T0 + timedelta(minutes=m), 1, None, s, r, 'x') for m, s, r in ((0, 30, w), (30, 31, None), (60, 40, w))]
        r = oficial.cambio(leituras, [ev(20, 2000)], janela='semana')
        self.assertEqual([i.pontos for i in r], [10])

    def test_intervalo_que_chega_a_100_nao_entra(self):
        # Em 100% o medidor para de subir: o gasto depois disso não mexe nos pontos e a conta sairia inflada.
        r = oficial.cambio(self.leituras((0, 90), (20, 100)), [ev(10, 5000)])
        self.assertEqual(r, [])

    def test_semana_tambem_tem_cambio(self):
        sem_renova = datetime.fromtimestamp(RENOVA + 86400 * 4, UTC)
        leituras = [oficial.Leitura(ts=T0 + timedelta(minutes=m), h5=1, h5_renova=None, sem=s, sem_renova=sem_renova,
                                    modelo='claude-opus-5-5') for m, s in ((0, 10), (60, 16))]
        r = oficial.cambio(leituras, [ev(30, 3000)], janela='semana')
        self.assertEqual([(i.pontos, round(i.por_ponto)) for i in r], [(6, 500)])


if __name__ == '__main__':
    unittest.main()
