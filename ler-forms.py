#!/usr/bin/env python3
"""Lê o Forms do ABT-15 (só leitura) e atualiza lista.json, usada pela página.
Uso: ler-forms.py [formulario.html [colunas.json]]   (arquivos locais servem só para teste)"""
import datetime, json, os, re, sys, time, urllib.parse, urllib.request

FORM = 'https://docs.google.com/forms/d/e/1FAIpQLSdOyAPRhsyowR9mreeuGR-L05HiDwJ0lLRDouFgMvD6VDDeHA/viewform'
PLAN = ('https://docs.google.com/spreadsheets/d/15-PgUNOaVSeL4DQHmSmkjgV6fxtfgUlu6VppgVw1HvE/gviz/tq'
        '?gid=325589659&headers=1&tq=' + urllib.parse.quote('select * limit 0'))
SAIDA = os.environ.get('LISTA', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'lista.json'))
FIXOS = {1955120710: 0, 1800519426: 0, 1373740536: 9}  # nome, matrícula, data: id -> tipo
QTD = re.compile(r'\s*[-–]?\s*(\d+)\s*(?:UNIDADES?|UNID|UND?)\.?$', re.I)
norm = lambda t: ' '.join((t or '').split())
nome = lambda t: QTD.sub('', norm(t))


def baixar(url):
    for k in range(3):
        try:
            with urllib.request.urlopen(url, timeout=30) as r:
                return r.read().decode('utf8')
        except Exception:
            if k == 2:
                raise
            time.sleep(10)


def ler(html, cols, ant, agora):
    """html do Forms + {coluna: título} da planilha (ou None) + lista anterior -> lista nova"""
    i = html.find('FB_PUBLIC_LOAD_DATA_ = ')
    if i < 0:
        return dict(ant, problema='O Forms não abriu sem login ou não está aceitando respostas.')
    qs = json.JSONDecoder().raw_decode(html[i + 23:])[0][1][1]
    velhos = {x['e']: x for s in ant['secoes'] for x in s['itens']}
    secV = {s['e']: s for s in ant['secoes']}
    porTit = {x['titulo']: x for x in velhos.values()}
    prob, secs, atual, eDiv, fixos = [], [], None, None, set()
    if 'type="email"' not in html:
        prob.append('o campo de e-mail mudou')
    for q in qs:
        tipo, tit = q[3], norm(q[1])
        if tipo == 8:
            atual = {'t': tit, 'titulo': tit, 'e': None, 'itens': []}
            secs.append(atual)
            continue
        if not q[4]:
            continue  # texto ou imagem, sem resposta
        campo = q[4][0]
        e, obrig = campo[0], campo[2]
        if e in FIXOS and tipo == FIXOS[e]:
            fixos.add(e)
        elif tipo == 2 and [norm(o[0]) for o in campo[1]] == ['SEM ALTERAÇÃO', 'COM ALTERAÇÃO'] and atual:
            v = velhos.get(e) or porTit.get(tit)
            m = QTD.search(tit)
            x = {'e': e, 'titulo': tit, 'n': nome(tit), 'd': '', 'q': int(m.group(1)) if m else 1}
            if v and nome(v['titulo']) == nome(tit):
                x.update(n=v['n'], d=v['d'])
            if not m or x['q'] < 1:
                x.update(q=1, sq=1)
            if e in velhos:
                x['col'] = v.get('col')
                antes = [n for n in [v['n']] + v.get('antes', []) if n != x['n']][:3]
                if antes:
                    x['antes'] = antes
            atual['itens'].append(x)
        elif tipo == 1 and atual and atual['itens'] and not atual['e'] and tit == 'Alterações':
            atual['e'] = e
        elif tipo == 1 and atual and not atual['itens'] and (e == ant['eDiv'] or not eDiv):
            eDiv = e
        elif obrig:
            prob.append('há uma pergunta nova que o checklist não conhece: "%s"' % tit)
    paginas = 1 + sum(q[3] == 8 for q in qs)
    secs = [s for s in secs if s['itens']]
    if not secs:
        prob.append('nenhum item foi encontrado')
    if fixos != set(FIXOS):
        prob.append('nome, matrícula ou data mudaram')
    if not eDiv:
        prob.append('o campo de alterações diversas mudou')
    prob += ['o compartimento "%s" ficou sem campo de alterações' % s['t'] for s in secs if not s['e']]
    if prob:
        return dict(ant, problema='O Forms mudou de um jeito que o checklist não sabe ajustar: ' + '; '.join(prob) + '.')

    for s in secs:
        v = secV.get(s['e'])
        s['col'] = v and v.get('col')
        if v and v['titulo'] == s['titulo']:
            s['t'] = v['t']

    # colunas da planilha: servem só para mostrar a resposta da última vez
    todos = [(x, x['titulo'], velhos.get(x['e'], x)['titulo']) for s in secs for x in s['itens']]
    todos += [(s, 'Alterações', 'Alterações') for s in secs]
    colDiv, cab = ant['colDiv'], dict(ant['cab'])
    if cols:
        usadas = {colDiv}
        for x, novo, velho in todos:
            if x.get('col') and cols.get(x['col']) in (novo, velho):
                usadas.add(x['col'])
            else:
                x['col'] = None
        for x, novo, _ in todos:
            if not x['col']:  # o Forms cria a coluna nova sempre à direita
                livres = [c for c, t in cols.items() if t == novo and c not in usadas]
                x['col'] = livres[-1] if livres else None
                usadas.add(x['col'])
        cab = {c: t for c, t in cols.items() if c in usadas}

    hoje, mud = agora[:10], []
    novos = {x['e']: (x, s) for s in secs for x in s['itens']}
    qt = lambda x: '' if x.get('sq') else ' (%d)' % x['q']
    sairam = {x['titulo'] for x in velhos.values() if x['e'] not in novos}
    entraram = {x['titulo'] for x, _ in novos.values() if x['e'] not in velhos}
    for e, (x, s) in novos.items():
        v = velhos.get(e)
        if not v:
            if x['titulo'] not in sairam:
                mud.append('Item novo em %s: %s%s' % (s['t'], x['n'], qt(x)))
            continue
        if x['n'] != v['n']:
            mud.append('%s%s agora é %s%s' % (v['n'], qt(v), x['n'], qt(x)))
        elif (x['q'], x.get('sq')) != (v['q'], v.get('sq')):
            mud.append('%s: %s' % (x['n'], 'quantidade não informada no Forms' if x.get('sq')
                                   else 'de %d para %d' % (v['q'], x['q'])))
    for s in ant['secoes']:
        mud += ['Item retirado de %s: %s' % (s['t'], x['n']) for x in s['itens']
                if x['e'] not in novos and x['titulo'] not in entraram]
    corte = (datetime.date.fromisoformat(hoje) - datetime.timedelta(days=7)).isoformat()
    guard = [m for m in ant.get('mudancas', []) if m['em'] > corte]
    return {'lidoEm': agora, 'problema': None, 'mudancas': [{'em': hoje, 'txt': t} for t in mud] + guard,
            'paginas': paginas, 'eDiv': eDiv, 'colDiv': colDiv, 'cab': cab, 'secoes': secs}


def colunas():
    try:
        t = baixar(PLAN)
        c = json.loads(t[t.index('(') + 1:t.rindex(')')])['table']['cols']
        return {x['id']: norm(x['label']) for x in c}
    except Exception as erro:
        print('aviso: planilha não lida, colunas mantidas:', erro)
        return None


if __name__ == '__main__':
    a = sys.argv[1:]
    html = open(a[0], encoding='utf8').read() if a else baixar(FORM)
    cols = json.load(open(a[1], encoding='utf8')) if len(a) > 1 else colunas()
    agora = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=-3))).isoformat(timespec='seconds')
    nova = ler(html, cols, json.load(open(SAIDA, encoding='utf8')), agora)
    nova['lidoEm'] = agora
    with open(SAIDA, 'w', encoding='utf8') as f:
        json.dump(nova, f, ensure_ascii=False, indent=1)
        f.write('\n')
    print(agora, sum(len(s['itens']) for s in nova['secoes']), 'itens;', nova['problema'] or 'sem problema')
    for m in nova['mudancas']:
        print(m['em'], m['txt'])
