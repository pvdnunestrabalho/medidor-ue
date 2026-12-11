import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from medidor.nucleo import (
    Batida, Evento, Leitor, agregar, blocos_5h, calcular_ue, ler_batida, medir, referencia,
    renovacao_detectada, semana, sessoes, tendencia,
)

UTC = timezone.utc


def ts(h, m=0, dia=1):
    return datetime(2026, 12, dia, h, m, tzinfo=UTC)


def ev(t, ue, sessao='s1', acoes=0):
    return Evento(ts=t, sessao=sessao, projeto='p', modelo='claude-opus-5-5', ue=ue, tokens=100, acoes=acoes)


def linha(msg_id, req, quando, model='claude-opus-5-5', usage=None, content=None, sessao='s1', cwd='C:\\x\\meu-app'):
    return json.dumps({
        'sessionId': sessao, 'cwd': cwd, 'requestId': req, 'timestamp': quando,
        'message': {'id': msg_id, 'model': model, 'role': 'assistant', 'content': content or [],
                    'usage': usage or {'input_tokens': 10, 'output_tokens': 10}},
    }) + '\n'


class CalcularUE(unittest.TestCase):
    def test_pesa_cada_tipo_de_token_pelo_preco_do_modelo(self):
        u = {'input_tokens': 1000, 'output_tokens': 1000, 'cache_read_input_tokens': 1_000_000,
             'cache_creation_input_tokens': 1000,
             'cache_creation': {'ephemeral_1h_input_tokens': 1000, 'ephemeral_5m_input_tokens': 0}}
        # (1000*4 + 1000*20 + 1e6*0.2 + 1000*4*2) / 1e6 dólares = 0,232 dólar = 23,2 UE
        self.assertAlmostEqual(calcular_ue(u, 'claude-opus-5-5'), 23.2)

    def test_escrita_de_cache_sem_detalhe_conta_como_5_minutos(self):
        u = {'cache_creation_input_tokens': 1_000_000}
        self.assertAlmostEqual(calcular_ue(u, 'claude-sonnet-5-5'), 2 * 1.25 * 100)

    def test_modelo_desconhecido_da_familia_usa_o_preco_atual_e_sintetico_vale_zero(self):
        u = {'output_tokens': 1_000_000}
        self.assertAlmostEqual(calcular_ue(u, 'haiku'), 0.5 * 100)
        self.assertAlmostEqual(calcular_ue(u, 'claude-opus-4-8'), 25 * 100)
        self.assertEqual(calcular_ue(u, '<synthetic>'), 0)
        self.assertEqual(calcular_ue(u, ''), 0)

    def test_campos_nulos_nao_quebram(self):
        self.assertEqual(calcular_ue({'input_tokens': None, 'cache_creation': None}, 'claude-opus-5-5'), 0)


class LeitorTeste(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.pasta = Path(self.tmp.name)
        (self.pasta / 'proj').mkdir()
        self.arq = self.pasta / 'proj' / 'a.jsonl'

    def tearDown(self):
        self.tmp.cleanup()

    def test_mensagem_repetida_conta_uma_vez_mas_soma_as_acoes(self):
        q = '2026-12-01T10:00:00Z'
        self.arq.write_text(
            linha('m1', 'r1', q, content=[{'type': 'text'}])
            + linha('m1', 'r1', q, content=[{'type': 'tool_use'}])
            + linha('m1', 'r1', q, content=[{'type': 'tool_use'}])
            + 'isto não é json\n'
            + '{"type":"user","message":{"role":"user","content":"oi"}}\n',
            encoding='utf-8')
        eventos = Leitor(self.pasta).atualizar()
        self.assertEqual(len(eventos), 1)
        self.assertEqual(eventos[0].acoes, 2)
        self.assertEqual(eventos[0].projeto, 'meu-app')
        self.assertEqual(eventos[0].tokens, 20)

    def test_le_so_o_que_foi_acrescentado_e_espera_a_linha_terminar(self):
        leitor = Leitor(self.pasta)
        inteira = linha('m1', 'r1', '2026-12-01T10:00:00Z')
        segunda = linha('m2', 'r2', '2026-12-01T10:01:00Z')
        self.arq.write_text(inteira + segunda[:20], encoding='utf-8')
        self.assertEqual(len(leitor.atualizar()), 1)
        with self.arq.open('a', encoding='utf-8') as f:
            f.write(segunda[20:])
        self.assertEqual(len(leitor.atualizar()), 2)

    def test_le_subpastas_de_subagentes(self):
        sub = self.pasta / 'proj' / 'sessao' / 'subagents'
        sub.mkdir(parents=True)
        (sub / 'b.jsonl').write_text(linha('m9', 'r9', '2026-12-01T10:00:00Z'), encoding='utf-8')
        self.assertEqual(len(Leitor(self.pasta).atualizar()), 1)

    def test_linha_copiada_para_outra_sessao_nao_conta_acoes_de_novo(self):
        def l(uuid):
            d = json.loads(linha('m1', 'r1', '2026-12-01T10:00:00Z', content=[{'type': 'tool_use'}]))
            d['uuid'] = uuid
            return json.dumps(d) + '\n'
        self.arq.write_text(l('u1') + l('u2'), encoding='utf-8')
        (self.pasta / 'proj' / 'retomada.jsonl').write_text(l('u1') + l('u2'), encoding='utf-8')
        self.assertEqual(Leitor(self.pasta).atualizar()[0].acoes, 2)

    def test_conta_pedidos_de_modelo_sem_preco(self):
        self.arq.write_text(linha('m1', 'r1', '2026-12-01T10:00:00Z', model='claude-novo-9')
                            + linha('m2', 'r2', '2026-12-01T10:00:00Z', model='<synthetic>'), encoding='utf-8')
        leitor = Leitor(self.pasta)
        leitor.atualizar()
        self.assertEqual(leitor.sem_preco, {'claude-novo-9': 1})

    def test_pasta_inexistente_devolve_vazio(self):
        self.assertEqual(Leitor(self.pasta / 'nao-existe').atualizar(), [])


class Blocos5h(unittest.TestCase):
    # Regra conferida com 15 renovações reais: a janela abre no múltiplo de 10 min da primeira mensagem.
    def test_bloco_comeca_no_multiplo_de_10_min_da_primeira_mensagem_e_dura_5h(self):
        bs = blocos_5h([ev(ts(10, 27), 1), ev(ts(11), 2), ev(ts(15, 30), 4)])
        self.assertEqual([(b.inicio, b.fim, b.ue) for b in bs],
                         [(ts(10, 20), ts(15, 20), 3), (ts(15, 30), ts(20, 30), 4)])

    def test_intervalo_longo_abre_bloco_novo_na_proxima_mensagem(self):
        bs = blocos_5h([ev(ts(10, 20), 1), ev(ts(18, 45), 1)])
        self.assertEqual([b.inicio for b in bs], [ts(10, 20), ts(18, 40)])


class Batidas(unittest.TestCase):
    def test_le_o_aviso_de_5h_com_e_sem_minutos_e_virando_o_dia(self):
        self.assertEqual(ler_batida("You've hit your 5-hour limit · resets 3:40am (America/Sao_Paulo)", ts(23, 59), UTC),
                         ('5h', ts(3, 40, dia=2)))
        self.assertEqual(ler_batida("You've hit your 5-hour limit · resets 3pm (America/Sao_Paulo)", ts(12), UTC),
                         ('5h', ts(15)))
        self.assertEqual(ler_batida("You've hit your 5-hour limit · resets 12:20am", ts(21), UTC),
                         ('5h', ts(0, 20, dia=2)))

    def test_le_o_aviso_semanal_com_data(self):
        self.assertEqual(ler_batida("You've hit your weekly limit · resets Dec 3, 2am (America/Sao_Paulo)", ts(14), UTC),
                         ('semana', datetime(2026, 12, 3, 2, tzinfo=UTC)))

    def test_texto_que_nao_e_aviso_de_limite_e_ignorado(self):
        self.assertIsNone(ler_batida('API Error: 400 algo', ts(10), UTC))
        self.assertIsNone(ler_batida("You've hit your weekly limit · resets Dec 32, 2am", ts(10), UTC))
        self.assertIsNone(ler_batida("You've hit your 5-hour limit · resets 3:75am", ts(10), UTC))
        self.assertIsNone(ler_batida("You've hit your 5-hour limit · resets sometime", ts(10), UTC))

    def test_leitor_acha_a_batida_uma_vez_mesmo_repetida(self):
        with tempfile.TemporaryDirectory() as tmp:
            pasta = Path(tmp)
            (pasta / 'p').mkdir()
            msg = {'isApiErrorMessage': True, 'timestamp': '2026-12-01T12:00:00Z', 'error': 'rate_limit',
                   'message': {'id': 'x', 'model': '<synthetic>', 'role': 'assistant',
                               'usage': {'input_tokens': 0, 'output_tokens': 0},
                               'content': [{'type': 'text', 'text': "You've hit your 5-hour limit · resets 3pm (America/Sao_Paulo)"}]}}
            linha_ = json.dumps(msg) + '\n'
            (pasta / 'p' / 'a.jsonl').write_text(linha_ + linha_.replace('12:00:00', '12:05:00'), encoding='utf-8')
            leitor = Leitor(pasta, tz=UTC)
            leitor.atualizar()
            self.assertEqual(leitor.batidas, [Batida(ts(12), '5h', ts(15))])

    def test_resposta_que_cita_o_aviso_continua_contando_como_uso(self):
        with tempfile.TemporaryDirectory() as tmp:
            pasta = Path(tmp)
            (pasta / 'p').mkdir()
            txt = [{'type': 'text', 'text': "o regex lê \"hit your 5-hour limit\" quando isApiErrorMessage é true"}]
            d = json.loads(linha('m1', 'r1', '2026-12-01T10:00:00Z', content=txt))
            d['isApiErrorMessage'] = False
            (pasta / 'p' / 'a.jsonl').write_text(json.dumps(d) + '\n', encoding='utf-8')
            leitor = Leitor(pasta, tz=UTC)
            self.assertEqual(len(leitor.atualizar()), 1)
            self.assertEqual(leitor.batidas, [])

    def test_batida_semanal_com_historico_incompleto_nao_vira_medida(self):
        eventos = [ev(ts(10, dia=5), 100)]
        b = Batida(ts(12, dia=6), 'semana', ts(2, dia=10))  # semana começa dia 3, mas o registro só começa dia 5
        self.assertEqual(medir(eventos, [b]), [])

    def test_mede_o_gasto_dentro_da_janela_ate_a_batida(self):
        antes = ev(datetime(2026, 11, 29, 12, tzinfo=UTC), 1000)  # registro completo: começa antes da semana
        eventos = [antes, ev(ts(9), 100), ev(ts(10, 30), 2), ev(ts(14), 3), ev(ts(14, 30), 50)]
        b5 = Batida(ts(14, 10), '5h', ts(15, 30))         # janela 10:30-15:30
        bs = Batida(ts(14, 10), 'semana', ts(12, dia=7))  # semana 30/11 12h a 07/12 12h
        self.assertEqual([(m.tipo, m.ue) for m in medir(eventos, [b5, bs])], [('5h', 5), ('semana', 105)])

    def test_renovacao_semanal_sai_da_ultima_batida(self):
        b = [Batida(ts(14), 'semana', datetime(2026, 12, 3, 2, tzinfo=UTC))]
        self.assertEqual(renovacao_detectada(b, UTC), (3, 2))  # quinta 02h
        self.assertIsNone(renovacao_detectada([], UTC))


class Tendencia(unittest.TestCase):
    def m(self, dia, ue, tipo='5h'):
        from medidor.nucleo import Medida
        return Medida(ts(12, dia=dia), tipo, ue)

    def test_compara_a_mediana_da_ultima_semana_com_as_tres_anteriores(self):
        ms = [self.m(1, 4000), self.m(5, 3900), self.m(10, 4100), self.m(20, 3400), self.m(22, 3500)]
        t = tendencia(ms, '5h', datetime(2026, 12, 24, tzinfo=UTC))
        self.assertEqual((t.recente, t.base, t.n_recente, t.n_base), (3450, 4000, 2, 3))
        self.assertAlmostEqual(t.variacao, -13.75)
        self.assertEqual(t.veredito, 'caiu')

    def test_variacao_pequena_e_estavel_e_sem_dados_dos_dois_lados_nao_julga(self):
        ms = [self.m(9, 4000), self.m(10, 4000), self.m(20, 4100), self.m(21, 4000)]
        self.assertEqual(tendencia(ms, '5h', datetime(2026, 12, 24, tzinfo=UTC)).veredito, 'estável')
        # uma batida de cada lado não basta para dizer que o limite caiu
        um_a_um = [self.m(10, 4000), self.m(20, 3000)]
        self.assertEqual(tendencia(um_a_um, '5h', datetime(2026, 12, 24, tzinfo=UTC)).veredito, 'poucos dados')


class Semana(unittest.TestCase):
    def test_sem_dia_de_renovacao_soma_os_ultimos_7_dias(self):
        agora = ts(12, dia=8)
        eventos = [ev(ts(11, dia=1), 100), ev(ts(13, dia=1), 1), ev(ts(9, dia=8), 2)]
        ue, inicio, fim = semana(eventos, agora, renovacao=None)
        self.assertEqual(ue, 3)
        self.assertEqual(inicio, agora - timedelta(days=7))
        self.assertIsNone(fim)

    def test_com_dia_de_renovacao_soma_desde_a_ultima(self):
        # 2026-12-01 é terça (weekday 1). Renovação às terças 9h.
        agora = ts(12, dia=3)
        eventos = [ev(ts(8, dia=1), 50), ev(ts(10, dia=1), 1), ev(ts(10, dia=3), 2)]
        ue, inicio, fim = semana(eventos, agora, renovacao=(1, 9), tz=UTC)
        self.assertEqual((ue, inicio, fim), (3, ts(9, dia=1), ts(9, dia=8)))


class Referencia(unittest.TestCase):
    def test_usa_a_mediana_das_ultimas_5_batidas_e_sem_batida_o_recorde(self):
        self.assertEqual(referencia([10, 40, 25], []), (40, 'recorde'))
        self.assertEqual(referencia([10, 40, 25], [1, 3000, 2700, 3600, 3800, 4000]), (3600, 'medido'))
        self.assertEqual(referencia([], []), (None, 'sem dados'))


class Agrupar(unittest.TestCase):
    def test_sessoes_somam_ue_e_acoes(self):
        ss = sessoes([ev(ts(10), 2, 'a', 3), ev(ts(11), 4, 'a', 1), ev(ts(9), 1, 'b')])
        self.assertEqual([(s.sessao, s.ue, s.acoes, s.inicio) for s in ss],
                         [('a', 6, 4, ts(10)), ('b', 1, 0, ts(9))])

    def test_agrega_por_dia_mes_e_ano(self):
        eventos = [ev(ts(23, dia=1), 1), ev(ts(1, dia=2), 2), ev(ts(5, dia=2), 3)]
        self.assertEqual(agregar(eventos, 'dia', UTC), {'2026-12-01': 1, '2026-12-02': 5})
        self.assertEqual(agregar(eventos, 'mes', UTC), {'2026-12': 6})
        self.assertEqual(agregar(eventos, 'ano', UTC), {'2026': 6})


if __name__ == '__main__':
    unittest.main()
