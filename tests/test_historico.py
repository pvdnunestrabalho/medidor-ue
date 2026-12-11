import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from medidor import nucleo
from medidor.historico import Historico
from medidor.nucleo import Batida, Leitor

UTC = timezone.utc
RAIZ = Path(__file__).resolve().parent.parent
USO = {'input_tokens': 1000, 'output_tokens': 2000, 'cache_read_input_tokens': 300_000, 'cache_creation_input_tokens': 900,
       'cache_creation': {'ephemeral_1h_input_tokens': 500, 'ephemeral_5m_input_tokens': 100}}


def linha(n, uuid=None, quando='2026-12-01T10:00:00Z', sessao='s1', modelo='claude-opus-5-5', texto='SEGREDO da conversa'):
    return json.dumps({
        'uuid': uuid or f'u{n}', 'sessionId': sessao, 'cwd': 'C:\\pasta-particular\\meu-app', 'requestId': f'r{n}', 'timestamp': quando,
        'message': {'id': f'm{n}', 'model': modelo, 'role': 'assistant', 'usage': USO,
                    'content': [{'type': 'text', 'text': texto}, {'type': 'tool_use', 'input': {'command': 'SEGREDO do comando'}}]},
    }) + '\n'


def aviso(uuid='a1', quando='2026-12-01T12:00:00Z', renova='3pm'):
    return json.dumps({
        'uuid': uuid, 'isApiErrorMessage': True, 'timestamp': quando,
        'message': {'id': uuid, 'model': '<synthetic>', 'usage': {'input_tokens': 0},
                    'content': [{'type': 'text', 'text': f"You've hit your 5-hour limit · resets {renova} (America/Sao_Paulo)"}]},
    }) + '\n'


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.pasta = Path(tmp.name) / 'projects'
        (self.pasta / 'p').mkdir(parents=True)
        self.jsonl = self.pasta / 'p' / 'a.jsonl'
        self.db = Path(tmp.name) / 'dados' / 'historico.db'
        self.copia = self.db.with_name('historico-copia.db')

    def leitor(self, tz=UTC):
        return Leitor(self.pasta, tz=tz, historico=self.db)

    def abrir_e_ler(self, tz=UTC):
        l = self.leitor(tz)
        return l.atualizar(), l.batidas


class Permanencia(Base):
    def test_apagar_a_conversa_e_reabrir_nao_muda_nada(self):
        self.jsonl.write_text(linha(1) + linha(2, quando='2026-12-01T11:00:00Z') + aviso(), encoding='utf-8')
        l = self.leitor()
        antes = l.atualizar()
        self.assertEqual((len(antes), l.batidas), (2, [Batida(datetime(2026, 12, 1, 12, tzinfo=UTC), '5h', datetime(2026, 12, 1, 15, tzinfo=UTC))]))
        self.jsonl.unlink()
        self.assertEqual(l.atualizar(), antes)           # com o app aberto
        self.assertEqual(self.abrir_e_ler(), (antes, l.batidas))  # depois de fechar e abrir

    def test_sem_historico_o_leitor_continua_funcionando_so_em_memoria(self):
        self.jsonl.write_text(linha(1), encoding='utf-8')
        self.assertEqual(len(Leitor(self.pasta, tz=UTC).atualizar()), 1)
        self.assertFalse(self.db.exists())

    def test_preco_novo_recalcula_o_uso_guardado(self):
        self.jsonl.write_text(linha(1), encoding='utf-8')
        antes = self.abrir_e_ler()[0][0]
        self.jsonl.unlink()
        with mock.patch.object(nucleo, 'PRECOS', [('opus-5-5', (8, 40, 0.4))]):
            depois = self.abrir_e_ler()[0][0]
        self.assertAlmostEqual(depois.ue, 2 * antes.ue)

    def test_modelo_sem_preco_guardado_continua_avisado(self):
        self.jsonl.write_text(linha(1, modelo='claude-novo-9'), encoding='utf-8')
        self.abrir_e_ler()
        self.jsonl.unlink()
        l = self.leitor()
        l.atualizar()
        self.assertEqual(l.sem_preco, {'claude-novo-9': 1})

    def test_nao_guarda_texto_de_conversa_nem_caminho_completo(self):
        self.jsonl.write_text(linha(1) + aviso(), encoding='utf-8')
        self.abrir_e_ler()
        for arq in self.db.parent.iterdir():
            dados = arq.read_bytes()
            for proibido in (b'SEGREDO', b'pasta-particular', b'hit your'):
                self.assertNotIn(proibido, dados, arq.name)


class SemDuplicar(Base):
    def test_reabrir_com_o_arquivo_ainda_la(self):
        self.jsonl.write_text(linha(1) + linha(1, uuid='u1b') + aviso() + aviso('a2', '2026-12-01T12:05:00Z'), encoding='utf-8')
        primeira = self.abrir_e_ler()
        self.assertEqual((len(primeira[0]), primeira[0][0].acoes, len(primeira[1])), (1, 2, 1))
        self.assertEqual(self.abrir_e_ler(), primeira)
        self.assertEqual(self.abrir_e_ler(), primeira)

    def test_sessao_retomada_copia_o_historico_depois_que_o_original_sumiu(self):
        self.jsonl.write_text(linha(1), encoding='utf-8')
        antes = self.abrir_e_ler()
        self.jsonl.unlink()
        (self.pasta / 'p' / 'retomada.jsonl').write_text(linha(1, sessao='s2'), encoding='utf-8')
        self.assertEqual(self.abrir_e_ler(), antes)

    def test_linha_sem_uuid_nao_soma_acoes_ao_reabrir(self):
        d = json.loads(linha(1))
        del d['uuid']
        self.jsonl.write_text((json.dumps(d) + '\n') * 2, encoding='utf-8')
        self.assertEqual([self.abrir_e_ler()[0][0].acoes for _ in range(3)], [2, 2, 2])

    def test_arquivo_reescrito_maior_nao_duplica_nem_perde(self):
        self.jsonl.write_text(linha(1), encoding='utf-8')
        l = self.leitor()
        l.atualizar()
        self.jsonl.write_text(linha(2, texto='x' * 900) + linha(3) + linha(1), encoding='utf-8')
        self.assertEqual(len(l.atualizar()), 3)

    def test_trocar_o_fuso_do_pc_nao_cria_batida_nova(self):
        self.jsonl.write_text(aviso() + aviso('a2', '2026-12-01T12:05:00Z'), encoding='utf-8')
        antes = self.abrir_e_ler()[1]
        self.assertEqual(self.abrir_e_ler(timezone(timedelta(hours=-3)))[1], antes)

    def test_dois_medidores_abertos_ficam_iguais(self):
        a, b = self.leitor(), self.leitor()
        self.jsonl.write_text(linha(1) + aviso(), encoding='utf-8')
        a.atualizar()
        self.jsonl.unlink()  # b nunca viu o arquivo
        self.assertEqual((b.atualizar(), b.batidas), (a.atualizar(), a.batidas))
        self.assertEqual(len(b.atualizar()), 1)

    def test_dois_medidores_gravando_ao_mesmo_tempo(self):
        self.jsonl.write_text(''.join(linha(n) for n in range(400)), encoding='utf-8')
        leitores, tam = [self.leitor() for _ in range(4)], []
        ts = [threading.Thread(target=lambda l=l: tam.append(len(l.atualizar()))) for l in leitores]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        self.assertEqual((tam, [l.aviso for l in leitores]), ([400] * 4, [None] * 4))
        self.jsonl.unlink()
        self.assertEqual([e.acoes for e in self.abrir_e_ler()[0]], [1] * 400)


class Falhas(Base):
    def preparar(self):
        """Histórico bom com 2 pedidos cuja conversa já foi apagada."""
        self.jsonl.write_text(linha(1) + linha(2), encoding='utf-8')
        antes = self.abrir_e_ler()[0]
        self.jsonl.unlink()
        return antes

    def test_queda_no_meio_da_gravacao_preserva_o_que_havia(self):
        antes = self.preparar()
        codigo = ("import sqlite3, os, sys\n"
                  "c = sqlite3.connect(sys.argv[1]); c.execute('PRAGMA cache_size=1'); c.execute('BEGIN IMMEDIATE')\n"
                  "c.execute('DELETE FROM pedidos')\n"
                  "c.executemany('INSERT INTO acoes VALUES (?,?,?,1)', [(f'x{i}', 'm', 'r') for i in range(20000)])\n"
                  "os._exit(1)")
        subprocess.run([sys.executable, '-c', codigo, str(self.db)], cwd=RAIZ)
        self.assertEqual(self.abrir_e_ler()[0], antes)

    def test_arquivo_danificado_volta_da_copia_e_o_ruim_e_guardado(self):
        antes = self.preparar()
        for estrago in (b'isto nao e um banco' * 500, b''):
            with self.subTest(tamanho=len(estrago)):
                self.db.write_bytes(estrago)
                l = self.leitor()
                self.assertEqual(l.atualizar(), antes)
                self.assertIn('danificado', l.aviso)
                self.assertTrue(any(p.read_bytes() == estrago for p in self.db.parent.glob('historico-danificado-*')))
                self.assertEqual(self.abrir_e_ler()[0], antes)

    def test_estrago_no_meio_do_arquivo_tambem_e_percebido(self):
        self.jsonl.write_text(''.join(linha(n) for n in range(500)), encoding='utf-8')
        antes = self.abrir_e_ler()[0]
        self.jsonl.unlink()
        dados = bytearray(self.db.read_bytes())
        dados[4096:-4096] = b'\xff' * (len(dados) - 8192)
        self.db.write_bytes(dados)
        self.assertEqual(self.abrir_e_ler()[0], antes)

    def test_sem_copia_boa_recomeca_pelos_registros_que_existem(self):
        self.preparar()
        self.db.write_bytes(b'lixo' * 5000)
        self.copia.write_bytes(b'lixo' * 5000)
        self.jsonl.write_text(linha(3), encoding='utf-8')
        self.assertEqual(len(self.abrir_e_ler()[0]), 1)
        self.assertEqual(len(self.abrir_e_ler()[0]), 1)

    def test_estrago_com_o_app_aberto_regrava_o_que_esta_na_memoria(self):
        self.jsonl.write_text(linha(1), encoding='utf-8')
        l = self.leitor()
        l.atualizar()
        self.jsonl.write_text(linha(1) + linha(2), encoding='utf-8')
        antes = l.atualizar()  # o pedido 2 ainda não está na cópia
        self.jsonl.unlink()
        self.db.write_bytes(b'lixo' * 5000)
        self.assertEqual(l.atualizar(), antes)
        self.assertEqual(self.abrir_e_ler()[0], antes)

    def test_banco_ocupado_avisa_segue_mostrando_e_grava_depois(self):
        self.jsonl.write_text(linha(1), encoding='utf-8')
        l = self.leitor()
        l.atualizar()
        with self.jsonl.open('a', encoding='utf-8') as f:
            f.write(linha(2))
        with closing(sqlite3.connect(self.db)) as outro, mock.patch('medidor.historico.ESPERA_S', 0.05):
            outro.execute('BEGIN EXCLUSIVE')
            self.assertEqual(len(l.atualizar()), 2)
            self.assertIn('não', l.aviso)
            outro.rollback()
        self.jsonl.unlink()
        self.assertEqual(len(l.atualizar()), 2)
        self.assertIsNone(l.aviso)
        self.assertEqual(len(self.abrir_e_ler()[0]), 2)
        self.assertEqual(list(self.db.parent.glob('*danificado*')), [])

    def test_pasta_que_nao_pode_ser_criada_nao_trava(self):
        self.db.parent.write_text('sou um arquivo', encoding='utf-8')
        self.jsonl.write_text(linha(1), encoding='utf-8')
        l = self.leitor()
        self.assertEqual(len(l.atualizar()), 1)
        self.assertIsNotNone(l.aviso)

    def test_registro_estranho_nao_envenena_o_historico(self):
        sem_fuso = linha(1, quando='2026-12-01T10:00:00')
        d = json.loads(linha(2))
        d['message']['usage'] = {'output_tokens': 10 ** 30}
        d['sessionId'], d['cwd'] = {'a': 1}, 'C:\\x\\\ud800'
        self.jsonl.write_text(sem_fuso + json.dumps(d) + '\n' + linha(3), encoding='utf-8')
        l = self.leitor()
        self.assertEqual((len(l.atualizar()), l.aviso), (3, None))
        self.jsonl.unlink()
        self.assertEqual(len(self.abrir_e_ler()[0]), 3)

    def test_arquivo_que_some_na_hora_de_abrir_nao_vira_um_banco_vazio(self):
        self.preparar()
        self.db.unlink()  # como se outro medidor tivesse acabado de guardar o arquivo ruim
        with self.assertRaises(sqlite3.OperationalError):
            Historico(self.db)._abrir()
        self.assertFalse(self.db.exists())

    def test_nao_descarta_o_arquivo_que_outro_medidor_ja_recuperou(self):
        antes = self.preparar()
        Historico(self.db)._recuperar()
        self.assertEqual(list(self.db.parent.glob('*danificado*')), [])
        self.assertEqual(self.abrir_e_ler()[0], antes)

    def test_um_registro_ilegivel_nao_esconde_os_outros(self):
        self.jsonl.write_text(''.join(linha(n) for n in range(10)), encoding='utf-8')
        self.abrir_e_ler()
        self.jsonl.unlink()
        for n, ruim in enumerate((None, 'ontem', '2026-12-01T10:00:00')):
            with closing(sqlite3.connect(self.db)) as c, c:
                c.execute('UPDATE pedidos SET ts = ? WHERE id = ?', (ruim, f'm{n}'))
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute("UPDATE pedidos SET projeto = CAST(x'6dff' AS TEXT) WHERE id = 'm9'")
        l = self.leitor()
        self.assertEqual(len(l.atualizar()), 7)
        self.assertIn('3 registros', l.aviso)
        self.assertEqual(len(l.atualizar()), 7)

    def test_data_absurda_fica_de_fora_venha_da_conversa_ou_do_historico(self):
        absurdas = ('0026-12-01T10:00:00Z', '3026-12-01T10:00:00Z', '9999-12-31T23:59:59Z')
        self.jsonl.write_text(linha(1) + ''.join(linha(n + 2, quando=q) for n, q in enumerate(absurdas)), encoding='utf-8')
        self.assertEqual(len(self.abrir_e_ler()[0]), 1)
        self.jsonl.write_text(''.join(linha(n) for n in range(10, 13)), encoding='utf-8')
        self.abrir_e_ler()
        self.jsonl.unlink()
        with closing(sqlite3.connect(self.db)) as c, c:
            for n, q in enumerate(absurdas):
                c.execute('UPDATE pedidos SET ts = ? WHERE id = ?', (q.replace('Z', '+00:00'), f'm{n + 10}'))
        self.assertEqual(len(self.abrir_e_ler()[0]), 1)

    def test_aviso_ilegivel_no_historico_nao_bloqueia_o_da_conversa(self):
        self.jsonl.write_text(linha(1) + aviso(), encoding='utf-8')
        antes = self.abrir_e_ler()[1]
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute("UPDATE avisos SET renova = 'nunca'")
        self.assertEqual((self.abrir_e_ler()[1], len(antes)), (antes, 1))

    def test_banco_refeito_do_zero_por_outro_medidor_tambem_e_percebido(self):
        self.jsonl.write_text(''.join(linha(n) for n in range(10)), encoding='utf-8')
        b = self.leitor()
        b.atualizar()
        self.db.write_bytes(b'lixo' * 5000)
        self.copia.write_bytes(b'lixo' * 5000)
        self.jsonl.write_text(''.join(linha(n) for n in range(20, 32)), encoding='utf-8')
        self.assertEqual(len(self.abrir_e_ler()[0]), 12)
        self.jsonl.unlink()
        self.assertEqual(len(b.atualizar()), 22)

    def test_sumico_de_um_instante_nao_faz_descartar_o_banco_bom(self):
        antes = self.preparar()
        l = self.leitor()
        with mock.patch.object(Historico, '_trocar', autospec=True, side_effect=self.some_duas_vezes(Historico._trocar)):
            self.assertEqual(l.atualizar(), antes)
        self.assertEqual(list(self.db.parent.glob('*danificado*')), [])

    @staticmethod
    def some_duas_vezes(original):
        from medidor.historico import Sumiu
        faltas = [Sumiu('x'), Sumiu('x')]

        def trocar(h):
            if faltas:
                raise faltas.pop()
            return original(h)
        return trocar

    def test_medidor_aberto_percebe_que_outro_restaurou_a_copia(self):
        self.jsonl.write_text(''.join(linha(n) for n in range(10)), encoding='utf-8')
        b = self.leitor()
        b.atualizar()  # a cópia fica com 10
        self.jsonl.write_text(''.join(linha(n) for n in range(15)), encoding='utf-8')
        self.assertEqual(len(b.atualizar()), 15)
        self.db.write_bytes(b'lixo' * 5000)
        self.jsonl.write_text(''.join(linha(n) for n in range(20, 28)), encoding='utf-8')
        self.assertEqual(len(self.abrir_e_ler()[0]), 18)  # outro medidor: 10 da cópia + 8 novos
        self.jsonl.unlink()
        self.assertEqual(len(b.atualizar()), 23)
        self.assertEqual(len(self.abrir_e_ler()[0]), 23)

    def test_tudo_apagado_com_o_app_aberto_e_regravado_da_memoria(self):
        self.jsonl.write_text(linha(1), encoding='utf-8')
        l = self.leitor()
        antes = l.atualizar()
        for arq in (self.jsonl, self.db, self.copia):
            arq.unlink()
        self.assertEqual((l.atualizar(), l.aviso), (antes, None))
        self.assertEqual(self.abrir_e_ler()[0], antes)

    def test_contagem_negativa_absurda_nao_trava(self):
        d = json.loads(linha(1))
        d['message']['usage'] = {'output_tokens': -10 ** 30}
        self.jsonl.write_text(json.dumps(d) + '\n', encoding='utf-8')
        l = self.leitor()
        self.assertEqual((l.atualizar()[0].ue, l.aviso), (0, None))

    def test_cabecalho_de_formato_desconhecido_aciona_a_recuperacao(self):
        antes = self.preparar()
        dados = bytearray(self.db.read_bytes())
        dados[44:48] = (99).to_bytes(4, 'big')  # versão de esquema que o SQLite não entende
        self.db.write_bytes(dados)
        self.assertEqual(self.abrir_e_ler()[0], antes)

    def test_copia_e_refeita_de_hora_em_hora(self):
        self.preparar()
        velha = datetime.now().timestamp() - 61 * 60
        feita = self.copia.stat().st_mtime
        self.jsonl.write_text(linha(3), encoding='utf-8')
        self.abrir_e_ler()
        self.assertEqual(self.copia.stat().st_mtime, feita)
        os.utime(self.copia, (velha, velha))
        self.abrir_e_ler()
        with closing(sqlite3.connect(self.copia)) as c:
            self.assertEqual(c.execute('SELECT count(*) FROM pedidos').fetchone(), (3,))


if __name__ == '__main__':
    unittest.main()
