"""Histórico próprio do medidor: o uso já lido continua contando depois que a conversa é apagada.

SQLite em ~/.medidor-ue/historico.db, só local. Guarda identificadores, horários, modelo, contagens de tokens, sessão,
nome da pasta do projeto e número de ações; nunca texto de conversa. A UE não é gravada: sai das contagens, então um
preço corrigido vale também para o passado. Nada é apagado nem alterado aqui, só acrescentado.
"""
from __future__ import annotations

import os
import random
import shutil
import sqlite3
import time
from contextlib import closing
from datetime import datetime
from pathlib import Path

ESPERA_S = 5         # quanto esperar por outro medidor que esteja gravando
COPIA_S = 3600       # idade em que a cópia de segurança é refeita

ESQUEMA = '''
CREATE TABLE IF NOT EXISTS pedidos (id TEXT, req TEXT, ts TEXT, sessao TEXT, projeto TEXT, modelo TEXT, entrada INTEGER,
    saida INTEGER, leitura INTEGER, escrita INTEGER, escrita_5m INTEGER, escrita_1h INTEGER, PRIMARY KEY (id, req));
CREATE TABLE IF NOT EXISTS acoes (linha TEXT PRIMARY KEY, id TEXT, req TEXT, n INTEGER);
CREATE TABLE IF NOT EXISTS avisos (linha TEXT PRIMARY KEY, ts TEXT, tipo TEXT, renova TEXT);
'''
# tabela -> (colunas, quantas delas formam a chave). A ordem importa: a ação se soma a um pedido que já existe.
TABELAS = {'pedidos': (12, 2), 'acoes': (4, 1), 'avisos': (4, 1)}


class Danificado(sqlite3.DatabaseError):
    pass


class Sumiu(Danificado):
    pass


def _danificado(e: sqlite3.Error) -> bool:
    return isinstance(e, Danificado) or getattr(e, 'sqlite_errorcode', 0) & 0xff in (sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB)


def _conferir(con: sqlite3.Connection) -> None:
    try:
        ok = con.execute('PRAGMA quick_check(1)').fetchone() == ('ok',)
    except sqlite3.OperationalError as e:
        if e.sqlite_errorcode != sqlite3.SQLITE_ERROR:
            raise  # ocupado, sem permissão, disco: não é estrago
        ok = False  # formato que o SQLite não entende
    if not ok:
        raise Danificado('o arquivo não passou na conferência')


def _marcar(con: sqlite3.Connection) -> int:
    versao = random.randrange(1, 2 ** 31)
    con.execute(f'PRAGMA user_version = {versao}')
    return versao


class Historico:
    def __init__(self, arquivo: Path):
        self.arquivo = Path(arquivo).absolute()
        self.copia = self.arquivo.with_name(self.arquivo.stem + '-copia.db')
        self.aviso: str | None = None
        self._recuperado: str | None = None
        self._conferido = False
        self._versao: int | None = None  # muda quando o arquivo é refeito, para os outros medidores perceberem
        self._conhecidos: dict[str, dict[tuple, tuple]] = {t: {} for t in TABELAS}
        self._pendentes: dict[str, list[tuple]] = {t: [] for t in TABELAS}
        self._ultimo = dict.fromkeys(TABELAS, 0)  # rowid até onde já li

    def sincronizar(self, novos: dict[str, list[tuple]]) -> dict[str, list[tuple]]:
        """Grava `novos` e devolve o que entrou no arquivo desde a última vez, por este medidor ou por outro.
        Se não der para gravar, avisa e guarda na memória para a próxima tentativa."""
        for t, linhas in novos.items():
            for x in linhas:
                if self._conhecidos[t].setdefault(x[:TABELAS[t][1]], x) is x:
                    self._pendentes[t].append(x)
        erro: Exception | None = None
        for tentativa in range(3):
            try:
                if tentativa:
                    self._recuperar(conferir_antes=tentativa == 1 or isinstance(erro, Sumiu))
                lidos = self._trocar()
                self.aviso = self._recuperado
                return lidos
            except (sqlite3.Error, OSError) as e:
                erro = e
                if not (isinstance(e, sqlite3.Error) and _danificado(e)):
                    break
        self.aviso = f'O histórico não está sendo gravado ({erro}).'
        return {t: [] for t in TABELAS}

    def _abrir(self) -> sqlite3.Connection:
        # Com cópia, o arquivo tem de existir: criar um vazio aqui esconderia o histórico que a cópia guarda.
        modo = 'rw' if self.copia.exists() else 'rwc'
        con = sqlite3.connect(f'{self.arquivo.as_uri()}?mode={modo}', uri=True, timeout=ESPERA_S)
        con.text_factory = lambda b: b.decode('utf-8', 'replace')
        return con

    def _sumiu(self) -> bool:
        return not self.arquivo.exists() or not self.arquivo.stat().st_size

    def _trocar(self) -> dict[str, list[tuple]]:
        self.arquivo.parent.mkdir(parents=True, exist_ok=True)
        if self.copia.exists() and self._sumiu():
            raise Sumiu('o arquivo sumiu ou ficou vazio')
        with closing(self._abrir()) as con:
            if not self._conferido:
                _conferir(con)
                self._conferido = True
            con.executescript(ESQUEMA)
            versao = con.execute('PRAGMA user_version').fetchone()[0]
            if self._versao not in (None, versao) or any(
                    con.execute(f'SELECT coalesce(max(rowid), 0) FROM {t}').fetchone()[0] < self._ultimo[t] for t in TABELAS):
                self._regravar_tudo()  # o arquivo foi trocado por outro
            if not versao:  # banco novo
                versao = _marcar(con)
            self._versao = versao
            if any(self._pendentes.values()):
                with con:  # uma transação: ou entra tudo, ou nada
                    for t, (n, _) in TABELAS.items():
                        con.executemany(f'INSERT OR IGNORE INTO {t} VALUES ({",".join("?" * n)})', self._pendentes[t])
                self._pendentes = {t: [] for t in TABELAS}
            with con:
                con.execute('BEGIN')  # as três tabelas no mesmo instante: ação nunca chega antes do pedido dela
                brutos = {t: con.execute(f'SELECT rowid, * FROM {t} WHERE rowid > ? ORDER BY rowid', (self._ultimo[t],)).fetchall()
                          for t in TABELAS}
        lidos = {}
        for t, linhas in brutos.items():
            if linhas:
                self._ultimo[t] = linhas[-1][0]
            lidos[t] = [x[1:] for x in linhas]
            for x in lidos[t]:
                self._conhecidos[t].setdefault(x[:TABELAS[t][1]], x)
        return lidos

    def _regravar_tudo(self) -> None:
        self._ultimo = dict.fromkeys(TABELAS, 0)
        self._pendentes = {t: list(c.values()) for t, c in self._conhecidos.items()}

    def _recuperar(self, conferir_antes: bool = True) -> None:
        """Guarda o arquivo ruim ao lado, volta para a cópia (se ela estiver boa) e regrava o que está na memória."""
        self._conferido = False
        if conferir_antes and not self._sumiu():
            try:
                with closing(self._abrir()) as con:
                    _conferir(con)
                return  # outro medidor já recuperou
            except sqlite3.DatabaseError as e:
                if not _danificado(e):
                    raise
        ruim = self.arquivo.with_name(f'{self.arquivo.stem}-danificado-{datetime.now():%Y%m%d-%H%M%S-%f}.db')
        for fim in ('', '-journal'):
            parte = Path(f'{self.arquivo}{fim}')
            if parte.exists():
                parte.rename(f'{ruim}{fim}')
        origem = 'refeito com as conversas que ainda existem'
        if self.copia.exists():
            provisorio = self.arquivo.with_suffix(f'.{os.getpid()}-{id(self)}.tmp')
            try:
                shutil.copyfile(self.copia, provisorio)
                with closing(sqlite3.connect(provisorio)) as con:
                    _conferir(con)
                    _marcar(con)
                os.replace(provisorio, self.arquivo)
                origem = 'recuperado da cópia de segurança'
            except sqlite3.DatabaseError as e:
                if not _danificado(e):
                    raise
                self.copia.rename(ruim.with_name(ruim.stem + '-copia.db'))
            finally:
                provisorio.unlink(missing_ok=True)
        self._recuperado = f'O histórico estava danificado e foi {origem}.'
        self._regravar_tudo()

    def copiar(self) -> None:
        """Refaz a cópia de segurança se ela estiver velha. Só depois de uma leitura que gravou sem erro."""
        if self.aviso != self._recuperado or not self._conhecidos['pedidos']:
            return
        try:
            if not self.copia.exists() or time.time() - self.copia.stat().st_mtime >= COPIA_S:
                self._copiar()
        except (sqlite3.Error, OSError) as e:
            self.aviso = f'A cópia de segurança do histórico não foi feita ({e}).'

    def _copiar(self) -> None:
        provisorio = self.copia.with_suffix(f'.{os.getpid()}-{id(self)}.tmp')
        try:
            with closing(self._abrir()) as con, closing(sqlite3.connect(provisorio)) as destino:
                con.backup(destino)
                _conferir(destino)
            os.replace(provisorio, self.copia)
        finally:
            provisorio.unlink(missing_ok=True)
