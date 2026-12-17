"""Textos da tela em português e inglês, e o formato de números e datas de cada língua."""
from __future__ import annotations

from datetime import date, datetime, tzinfo

TEXTOS: dict[str, dict] = {
    'pt': {
        'titulo_janela': 'Medidor UE · uso do Claude',
        'nome': 'MEDIDOR UE',
        'atualizar': 'Atualizar', 'widget': 'Widget',
        'lendo': 'Lendo os registros…',
        'aba_painel': 'Painel', 'aba_limites': 'Limites', 'aba_sessoes': 'Sessões', 'aba_historico': 'Histórico',
        'periodos': {'5D': '5D', '1S': '1S', '1M': '1M', '3M': '3M', '1A': '1A', 'Tudo': 'Tudo'},
        # fita de cotações
        'f_hoje': 'UE HOJE', 'f_5h': 'JANELA 5H', 'f_sem': 'SEMANA', 'f_um': '1% DO PLANO', 'f_mes': 'UE NO MÊS',
        'media7': 'média 7d {v}', 'ano': 'ano {v}', 'renova_em': 'renova em {t}', 'sem_janela': 'nenhuma janela aberta',
        'sem_teto': 'sem histórico', 'de_ue': '{v} UE', 'limite_5h': 'limite de 5h', 'limite_sem': 'limite semanal',
        'poucos': 'poucos dados',
        # painel Eu
        'eu_titulo': 'EU · MEU USO', 'eu_sub': 'UE gasta por dia · linha azul = média de 7 dias',
        'eu_caiu': 'Você gastou {v}% MENOS por dia na última semana que nas semanas anteriores',
        'eu_subiu': 'Você gastou {v}% MAIS por dia na última semana que nas semanas anteriores',
        'eu_estavel': 'Seu uso está estável ({v}% em relação às semanas anteriores)',
        'eu_poucos': 'Poucos dados: precisa de pelo menos uma semana de uso antes da última',
        'base_eu': 'média antes', 't_eu': 'ÚLTIMOS 7 DIAS · POR DIA', 'sem_uso': 'Sem uso no período.',
        # painel Claude
        'cl_titulo': 'CLAUDE · VALOR DE 1% DO PLANO', 'cl_sub': 'Quanto trabalho (UE) cabe em 1% do limite',
        'cl_caiu': '1% do {lim} vale {v}% MENOS UE: o mesmo trabalho consome mais do limite',
        'cl_subiu': '1% do {lim} vale {v}% MAIS UE: o mesmo trabalho consome menos do limite',
        'cl_estavel': 'O {lim} está do mesmo tamanho ({v}%)',
        'cl_poucos': 'Poucos dados: precisa de 2 batidas do {lim} na última semana e 2 nas 3 anteriores',
        'pela_oficial': ' (pela % oficial)',
        't_5h': 'JANELA DE 5H', 't_sem': 'SEMANA',
        'sem_medicao': 'sem medição', 'uma_so': 'uma medição só', 'sem_medicao_em': 'sem medição em {p}',
        'sem_base': 'sem base para comparar', 'em_periodo': '{v} em {p}',
        'sit_nenhuma': 'nenhuma medição ainda', 'sit_uma': 'uma única medição, em {d}',
        'sit_velha': 'sem medição em {p}; a última foi em {d}',
        'info': 'mín {a} · máx {b} · {n}', 'medicao': '{n} medição', 'medicoes': '{n} medições',
        'legenda': '● batida de limite   ◆ leitura oficial   ┄ sem medição',
        'sem_limite': 'Ainda não há medição deste limite.\nA linha começa na primeira vez que ele for atingido.',
        # diagnóstico
        'diag': 'DIAGNÓSTICO', 'd_uso': 'Seu uso', 'd_valor': 'Valor de 1%', 'd_plano': '% do limite gasto',
        'dg_mais_rapido_limite': 'O plano está acabando mais rápido por causa do limite, não do seu uso.',
        'dg_mais_rapido_uso': 'O plano está acabando mais rápido porque você está usando mais.',
        'dg_mais_rapido_ambos': 'O plano está acabando mais rápido: você usa mais e o limite encolheu.',
        'dg_mais_devagar_limite': 'O plano está durando mais porque o limite cresceu.',
        'dg_mais_devagar_uso': 'O plano está durando mais porque você está usando menos.',
        'dg_mais_devagar_ambos': 'O plano está durando mais: você usa menos e o limite cresceu.',
        'dg_estavel': 'O plano está rendendo como antes.',
        'dg_poucos': 'Poucos dados para o diagnóstico: veja o que falta nos dois gráficos acima.',
        # explicações
        'aj_titulo': 'O que é isto?',
        'aj_hoje': 'UE (Unidade de Esforço) mede o trabalho do Claude Code: 1 UE = US$ 0,01 em preço de API. Cada tipo de '
                   'token pesa o que custa; reler cache pesa bem menos que escrever. "Média 7d" é a média por dia dos 7 '
                   'dias antes de hoje.',
        'aj_5h': 'O Claude limita o uso em janelas de 5 horas, que começam na primeira mensagem. A % compara o gasto desta '
                 'janela com o tamanho medido do limite (mediana das últimas batidas).',
        'aj_sem': 'Além da janela de 5 horas, há um limite por semana. A % compara o gasto desde a última renovação com o '
                  'tamanho medido do limite semanal.',
        'aj_um_pct': 'Quanto trabalho cabe em 1% do limite: o gasto até bater o limite dividido por 100, ou o gasto entre '
                     'duas leituras da % oficial dividido pelos pontos que ela subiu. Se esse valor cai, o mesmo trabalho '
                     'consome mais do plano: o limite encolheu.',
        'aj_mes': 'Soma da UE gasta desde o dia 1º deste mês, e desde 1º de janeiro.',
        'aj_eu': 'Barras: UE gasta em cada dia. Linha azul: média dos últimos 7 dias. Tracejado: média por dia das até 4 '
                 'semanas antes da última. O veredito compara a última semana (sem hoje, que está pela metade) com essa '
                 'média; diferença menor que 7% conta como estável.',
        'aj_claude': 'Cada ponto é uma vez em que você bateu o limite: o que tinha gasto na janela, dividido por 100. '
                     'Losangos são leituras da % oficial. Clique em JANELA DE 5H ou SEMANA para trocar de limite. O veredito '
                     'compara a mediana dos últimos 7 dias com a das 3 semanas anteriores.',
        'aj_diag': '% do limite gasto = UE que você gasta ÷ UE que cabe em 1%. Se ela sobe, o plano acaba mais rápido. '
                   'O diagnóstico diz qual dos dois lados explica a mudança: o seu uso ou o tamanho do limite.',
        'rodape': 'As porcentagens são uma estimativa: contam só o Claude Code deste PC, sem as conversas do site claude.ai, '
                  'que usam o mesmo limite. 1 UE = US$ 0,01 de preço de API; reler cache pesa bem menos que escrever.',
        'sem_preco': '{n} pedidos de modelo sem preço (0 UE)',
        'barra': '{nome}: {ue} UE de {teto} ({tipo}) · ≈ {pct}%', 'barra_sem': '{nome}: {ue} UE · ainda sem histórico para comparar',
        'teto_medido': 'limite medido', 'teto_recorde': 'seu recorde; nenhuma batida ainda',
        'j5_nome': 'Janela de 5 horas', 'sem_nome': 'Semana',
        'erro_ler': 'Erro ao ler os registros: {e}', 'erro_mostrar': 'Erro ao mostrar os dados: {e}',
        # aba Limites
        'lim_titulo': '{nome}: {veredito} ({v}) · agora {a} UE ({na} batidas) contra {b} UE antes ({nb} batidas)',
        'lim_poucos': '{nome}: poucos dados para comparar (nenhuma batida {falta})',
        'falta_recente': 'nos últimos 7 dias', 'falta_base': 'nas 3 semanas anteriores',
        'nome_5h': 'Limite de 5h', 'nome_sem': 'Limite semanal',
        'veredito': {'caiu': 'caiu', 'subiu': 'subiu', 'estável': 'estável'},
        'cols_semana': ['Semana', 'UE gasta', 'Batidas de 5h', 'Limite de 5h medido', 'Limite semanal medido'],
        'lim_explica': 'Cada vez que você bate um limite, o Claude Code grava um aviso. O medidor soma o que foi gasto na '
                       'janela até aquele momento: esse é o tamanho do limite. O veredito compara a mediana dos últimos 7 '
                       'dias com a das 3 semanas anteriores; diferença menor que 7% conta como estável.',
        'tam_titulo': 'Quanto vale 100% (últimas 4 semanas)',
        'cols_tam': ['Limite', 'Método', 'Modelo', 'Mediana (UE)', 'Faixa típica (UE)', 'Medições', ''],
        'j_5h': '5 horas', 'j_sem': 'Semana', 'm_avisos': 'Avisos', 'm_oficial': 'Oficial', 'faixa': '{a} a {b}',
        'discordam': 'Métodos discordam',
        'digite': 'Digite o que aparece em Configurações > Uso:  5 h', 'pct_semana': '%   semana', 'gravar': 'Gravar leitura',
        'tam_explica': 'Avisos: o gasto até cada aviso de limite. Oficial: o gasto entre duas leituras da % oficial dividido '
                       'pelos pontos que ela subiu, vezes 100 (leituras da barra de status ou digitadas aqui; precisa subir '
                       '5 pontos ou mais). A faixa típica vai do 1º ao 3º quartil. "Métodos discordam" aparece quando as '
                       'faixas não se encostam: uso em outro aparelho ou no site também sobe a % oficial.',
        'renova': 'Renova:', 'renova_auto': 'Renova (detectado):',
        'dias': ['segunda', 'terça', 'quarta', 'quinta', 'sexta', 'sábado', 'domingo'],
        'sem_dia': 'não sei (7 dias corridos)',
        # aba Sessões e Histórico
        'cols_sessoes': ['Início', 'Projeto', 'Modelos', 'UE', 'Tokens', 'Ações', 'UE por ação', '1ª à última'],
        'h_dia': 'Dia (30 dias)', 'h_mes': 'Mês', 'h_ano': 'Ano', 'sem_dados': 'Sem dados ainda.',
        'total_media': 'Total: {t} UE · média {m} UE',
        # mensagens
        'err_pct': 'Digite porcentagens de 0 a 100, por exemplo 35 ou 35,5.',
        'err_pct_5h': 'Digite pelo menos a porcentagem da janela de 5 horas.',
        'err_sem_janela': 'Nenhuma janela de 5 horas aberta agora: a leitura não teria a que se referir.',
        'err_gravar_leitura': 'Não consegui gravar a leitura: {e}',
        'leitura_igual': 'Leitura não gravada: é igual ou menor que a última desta janela.',
        'err_config': 'Não consegui gravar a configuração: {e}',
        # widget
        'w_5h': '5h', 'w_sem': 'Sem', 'w_abrir': 'Abrir painel', 'w_esconder': 'Esconder widget', 'w_sair': 'Sair do Medidor',
    },
    'en': {
        'titulo_janela': 'UE Meter · Claude usage',
        'nome': 'UE METER',
        'atualizar': 'Refresh', 'widget': 'Widget',
        'lendo': 'Reading the logs…',
        'aba_painel': 'Dashboard', 'aba_limites': 'Limits', 'aba_sessoes': 'Sessions', 'aba_historico': 'History',
        'periodos': {'5D': '5D', '1S': '1W', '1M': '1M', '3M': '3M', '1A': '1Y', 'Tudo': 'All'},
        'f_hoje': 'UE TODAY', 'f_5h': '5H WINDOW', 'f_sem': 'WEEK', 'f_um': '1% OF PLAN', 'f_mes': 'UE THIS MONTH',
        'media7': '7d avg {v}', 'ano': 'year {v}', 'renova_em': 'resets in {t}', 'sem_janela': 'no open window',
        'sem_teto': 'no history', 'de_ue': '{v} UE', 'limite_5h': '5h limit', 'limite_sem': 'weekly limit',
        'poucos': 'not enough data',
        'eu_titulo': 'ME · MY USAGE', 'eu_sub': 'UE spent per day · blue line = 7-day average',
        'eu_caiu': 'You spent {v}% LESS per day last week than in the weeks before',
        'eu_subiu': 'You spent {v}% MORE per day last week than in the weeks before',
        'eu_estavel': 'Your usage is steady ({v}% against the weeks before)',
        'eu_poucos': 'Not enough data: needs at least one week of usage before the last one',
        'base_eu': 'average before', 't_eu': 'LAST 7 DAYS · PER DAY', 'sem_uso': 'No usage in this period.',
        'cl_titulo': 'CLAUDE · VALUE OF 1% OF THE PLAN', 'cl_sub': 'How much work (UE) fits in 1% of the limit',
        'cl_caiu': '1% of the {lim} is worth {v}% LESS UE: the same work uses more of the limit',
        'cl_subiu': '1% of the {lim} is worth {v}% MORE UE: the same work uses less of the limit',
        'cl_estavel': 'The {lim} is the same size ({v}%)',
        'cl_poucos': 'Not enough data: needs 2 hits of the {lim} last week and 2 in the 3 weeks before',
        'pela_oficial': ' (from the official %)',
        't_5h': '5H WINDOW', 't_sem': 'WEEK',
        'sem_medicao': 'no measurement', 'uma_so': 'a single measurement', 'sem_medicao_em': 'no measurement in {p}',
        'sem_base': 'no baseline to compare', 'em_periodo': '{v} in {p}',
        'sit_nenhuma': 'no measurement yet', 'sit_uma': 'a single measurement, on {d}',
        'sit_velha': 'no measurement in {p}; the last was on {d}',
        'info': 'min {a} · max {b} · {n}', 'medicao': '{n} measurement', 'medicoes': '{n} measurements',
        'legenda': '● limit hit   ◆ official reading   ┄ no measurement',
        'sem_limite': 'This limit has not been measured yet.\nThe line starts the first time you hit it.',
        'diag': 'DIAGNOSIS', 'd_uso': 'Your usage', 'd_valor': 'Value of 1%', 'd_plano': '% of limit used',
        'dg_mais_rapido_limite': 'The plan is running out faster because of the limit, not your usage.',
        'dg_mais_rapido_uso': 'The plan is running out faster because you are using more.',
        'dg_mais_rapido_ambos': 'The plan is running out faster: you use more and the limit shrank.',
        'dg_mais_devagar_limite': 'The plan is lasting longer because the limit grew.',
        'dg_mais_devagar_uso': 'The plan is lasting longer because you are using less.',
        'dg_mais_devagar_ambos': 'The plan is lasting longer: you use less and the limit grew.',
        'dg_estavel': 'The plan is going as far as before.',
        'dg_poucos': 'Not enough data for a diagnosis: see what is missing in the two charts above.',
        'aj_titulo': 'What is this?',
        'aj_hoje': 'UE (effort unit) measures Claude Code work: 1 UE = US$ 0.01 at API prices. Each kind of token weighs '
                   'what it costs; re-reading cache weighs far less than writing. "7d avg" is the daily average of the 7 '
                   'days before today.',
        'aj_5h': 'Claude limits usage in 5-hour windows that start at your first message. The % compares this window\'s '
                 'spend with the measured size of the limit (median of the last hits).',
        'aj_sem': 'Besides the 5-hour window there is a weekly limit. The % compares the spend since the last reset with '
                  'the measured size of the weekly limit.',
        'aj_um_pct': 'How much work fits in 1% of the limit: the spend until you hit the limit divided by 100, or the spend '
                     'between two official % readings divided by the points it rose. If this value falls, the same work '
                     'uses more of the plan: the limit shrank.',
        'aj_mes': 'UE spent since the 1st of this month, and since January 1st.',
        'aj_eu': 'Bars: UE spent each day. Blue line: average of the last 7 days. Dashed: daily average of up to 4 weeks '
                 'before the last one. The verdict compares last week (without today, which is half over) with that '
                 'average; a difference under 7% counts as steady.',
        'aj_claude': 'Each point is a time you hit the limit: what you had spent in the window, divided by 100. Diamonds '
                     'are official % readings. Click 5H WINDOW or WEEK to switch limits. The verdict compares the median of '
                     'the last 7 days with the 3 weeks before.',
        'aj_diag': '% of limit used = UE you spend ÷ UE that fits in 1%. If it rises, the plan runs out faster. The '
                   'diagnosis says which side explains the change: your usage or the size of the limit.',
        'rodape': 'The percentages are an estimate: they count only Claude Code on this PC, not conversations on the '
                  'claude.ai site, which share the same limit. 1 UE = US$ 0.01 at API prices; re-reading cache weighs far '
                  'less than writing.',
        'sem_preco': '{n} model requests without a price (0 UE)',
        'barra': '{nome}: {ue} UE of {teto} ({tipo}) · ≈ {pct}%', 'barra_sem': '{nome}: {ue} UE · no history to compare yet',
        'teto_medido': 'measured limit', 'teto_recorde': 'your record; no hits yet',
        'j5_nome': '5-hour window', 'sem_nome': 'Week',
        'erro_ler': 'Error reading the logs: {e}', 'erro_mostrar': 'Error showing the data: {e}',
        'lim_titulo': '{nome}: {veredito} ({v}) · now {a} UE ({na} hits) against {b} UE before ({nb} hits)',
        'lim_poucos': '{nome}: not enough data to compare (no hits {falta})',
        'falta_recente': 'in the last 7 days', 'falta_base': 'in the 3 weeks before',
        'nome_5h': '5h limit', 'nome_sem': 'Weekly limit',
        'veredito': {'caiu': 'fell', 'subiu': 'rose', 'estável': 'steady'},
        'cols_semana': ['Week', 'UE spent', '5h hits', 'Measured 5h limit', 'Measured weekly limit'],
        'lim_explica': 'Each time you hit a limit, Claude Code writes a notice. The meter adds up what was spent in the '
                       'window until then: that is the size of the limit. The verdict compares the median of the last 7 '
                       'days with the 3 weeks before; a difference under 7% counts as steady.',
        'tam_titulo': 'What 100% is worth (last 4 weeks)',
        'cols_tam': ['Limit', 'Method', 'Model', 'Median (UE)', 'Typical range (UE)', 'Measurements', ''],
        'j_5h': '5 hours', 'j_sem': 'Week', 'm_avisos': 'Notices', 'm_oficial': 'Official', 'faixa': '{a} to {b}',
        'discordam': 'Methods disagree',
        'digite': 'Type what Settings > Usage shows:  5 h', 'pct_semana': '%   week', 'gravar': 'Save reading',
        'tam_explica': 'Notices: the spend until each limit notice. Official: the spend between two official % readings '
                       'divided by the points it rose, times 100 (readings from the status line or typed here; it must '
                       'rise 5 points or more). The typical range goes from the 1st to the 3rd quartile. "Methods '
                       'disagree" shows when the ranges do not touch: usage on another device or the site also raises the '
                       'official %.',
        'renova': 'Resets:', 'renova_auto': 'Resets (detected):',
        'dias': ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'],
        'sem_dia': "don't know (rolling 7 days)",
        'cols_sessoes': ['Start', 'Project', 'Models', 'UE', 'Tokens', 'Actions', 'UE per action', 'First to last'],
        'h_dia': 'Day (30 days)', 'h_mes': 'Month', 'h_ano': 'Year', 'sem_dados': 'No data yet.',
        'total_media': 'Total: {t} UE · average {m} UE',
        'err_pct': 'Type percentages from 0 to 100, for example 35 or 35.5.',
        'err_pct_5h': 'Type at least the 5-hour window percentage.',
        'err_sem_janela': 'No 5-hour window is open now: the reading would have nothing to refer to.',
        'err_gravar_leitura': 'Could not save the reading: {e}',
        'leitura_igual': 'Reading not saved: it is equal to or lower than the last one in this window.',
        'err_config': 'Could not save the settings: {e}',
        'w_5h': '5h', 'w_sem': 'Wk', 'w_abrir': 'Open dashboard', 'w_esconder': 'Hide widget', 'w_sair': 'Quit the meter',
    },
}

_atual = 'pt'


def definir(lingua: str) -> None:
    global _atual
    _atual = lingua if lingua in TEXTOS else 'pt'


def atual() -> str:
    return _atual


def tr(chave: str, **campos):
    v = TEXTOS[_atual][chave]
    return v.format(**campos) if campos else v


def num(v: float) -> str:
    """27852.4 -> '27.852' (pt) ou '27,852' (en); 3.14 -> '3,1' ou '3.1'."""
    texto = f'{v:,.0f}' if abs(v) >= 100 or v == int(v) else f'{v:.1f}'
    return texto.translate(str.maketrans(',.', '.,')) if _atual == 'pt' else texto


def data(t: date | datetime, tz: tzinfo | None = None, hora: bool = False) -> str:
    if isinstance(t, datetime):
        t = t.astimezone(tz)
    formato = '%d/%m' if _atual == 'pt' else '%m/%d'
    return t.strftime(formato + (' %H:%M' if hora else ''))


def variacao(v: float) -> str:
    seta = '▲ +' if v > 0 else '▼ ' if v < 0 else '■ '
    texto = f'{v:.1f}%'
    return seta + (texto.replace('.', ',') if _atual == 'pt' else texto)


def periodo(chave: str) -> str:
    return TEXTOS[_atual]['periodos'][chave]
