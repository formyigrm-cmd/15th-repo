"""Hardwood Wire data layer. The site reads the running game directly (no export / import): this module turns the game's state into
(1) a Basketball-GM-shaped league document the site already knows how to read, (2) a live board of every game in progress (True Time nights and
interactive games), (3) live game pages with play-by-play, (4) odds, (5) best props, (6) advanced stats."""
import datetime, math, time
from . import dprops as DP
from .props import p_over

SEASON_YEAR = 2027                         # 2026-27
EPOCH = datetime.date(2026, 10, 20)


def date_of(day): return (EPOCH + datetime.timedelta(days=day)).strftime('%a %b %d')


# ------------------------------------------------------------------------------------------------ ids
_IDS = {}


def ids(L):
    k = (id(L), len(L['players']), len(L.get('fa') or []))
    if _IDS.get('k') != k:
        pl = list(L['players']) + [p['id'] if isinstance(p, dict) else p for p in (L.get('fa') or [])]
        _IDS.clear(); _IDS.update(k=k, p={pid: i for i, pid in enumerate(pl)}, t={ab: i for i, ab in enumerate(L['teams'])})
    return _IDS['p'], _IDS['t']


# ------------------------------------------------------------------------------------------------ league document
def _team_docs(S, L):
    P, T = ids(L); conf = {'East': 0, 'West': 1}; dnames = sorted({S.div_of[a] for a in L['teams'] if a in S.div_of}) if hasattr(S, 'div_of') else []
    won_rounds = {}
    for s in S.series:
        if s.get('done') and s.get('winner'): won_rounds[s['winner']] = won_rounds.get(s['winner'], 0) + 1
    made = {t for c in getattr(S, 'final_seeds', {}).values() for t in c} | {t for c in (S.seeds or {}).values() for t in c[:6]}
    out = []
    for ab, t in L['teams'].items():
        r = S.rec[ab]; city = t.get('city') or ''; nick = t.get('nick') or (t['name'][len(city):].strip() if city and t['name'].startswith(city) else t['name'])
        rw = (4 if S.champion == ab else won_rounds.get(ab, 0)) if ab in made else -1
        out.append(dict(tid=T[ab], cid=conf.get(t.get('conf'), 0), did=(dnames.index(S.div_of[ab]) if ab in getattr(S, 'div_of', {}) and S.div_of[ab] in dnames else 0), region=city, name=nick, abbrev=ab, colors=[t['color'], '#ffffff', '#111111'],
                        seasons=[dict(season=SEASON_YEAR, won=r['w'], lost=r['l'], playoffRoundsWon=rw)]))
    return out, dnames


def _ratings(p):
    r = p.get('ratings') or {}; ht = p.get('ht') or 78

    def g(k, d=50): return int(r.get(k, d))
    return dict(season=SEASON_YEAR, ovr=p['ovr'], pot=p.get('pot') or p['ovr'], pos=p['pos'], skills=[], hgt=int(max(0, min(100, (ht - 66) * 5.2))), stre=g('str'), spd=g('spd'), jmp=g('vert'), endu=g('stam'),
                ins=g('fin'), dnk=g('dunk'), ft=g('ft'), fg=g('mid'), tp=g('three'), oiq=g('oaware', g('iq')), diq=int((g('help') + g('aware') + g('perd')) / 3), drb=g('hand'), pss=g('pass'), reb=int((g('orb') + g('drb')) / 2))


def _stat_row(tid, s, po):
    return dict(season=SEASON_YEAR, tid=tid, playoffs=po, gp=s['gp'], gs=s['gs'], min=round(s['sec'] / 60.0, 1), fg=s['fgm'], fga=s['fga'], tp=s['tpm'], tpa=s['tpa'], ft=s['ftm'], fta=s['fta'], orb=s['orb'], drb=s['drb'], ast=s['ast'], tov=s['tov'], stl=s['stl'], blk=s['blk'], pf=s['pf'], pts=s['pts'])


def _players(S, L, C):
    P, T = ids(L); out = []
    for pid, p in L['players'].items():
        tid = T.get(p['team'], -1); stats = []
        for d, po in ((S.pst, False), (S.pst_po, True)):
            if pid in d and d[pid]['gp']: stats.append(_stat_row(tid, d[pid], po))
        inj = S.out.get(pid, 0)
        out.append(dict(pid=P[pid], uid=pid, tid=tid, name=p['name'], pos=p['pos'], born=dict(year=SEASON_YEAR - 1 - (p.get('age') or 25)), hgt=p.get('ht') or 78, weight=p.get('wt') or 200, college=(p.get('country') or ''),
                        contract=dict(amount=int((p.get('contract') or {}).get('amount', 0) or 0) if isinstance(p.get('contract'), dict) else 0, exp=(p.get('contract') or {}).get('exp', 0) if isinstance(p.get('contract'), dict) else 0),
                        injury=dict(type='Injured' if inj > 0 else 'Healthy', gamesRemaining=int(inj)), jerseyNumber=str(p.get('num') or ''), ratings=[_ratings(p)], stats=stats, archetype=p.get('archetype'), role=p.get('role')))
    return out


def _games(S, L):
    """box scores rebuilt from the per-game logs, newest included."""
    P, T = ids(L); by = {}
    for pid, rows in S.glog.items():
        p = L['players'].get(pid, {})
        for r in rows:
            tm = r[20] if len(r) > 20 else p.get('team')
            by.setdefault((r[0], tm, r[1], int(bool(r[19]))), []).append((pid, p, r))
    games = []
    for po, lg, off in ((0, S.log, 0), (1, S.po_log, 100000)):
        for i, (d, h, a, hs, as_, ot) in enumerate(lg):
            qs = S.qlog.get('%d|%s|%s|%d' % (d, h, a, po)); teams = []
            for ab, opp, pts, side in ((h, a, hs, 0), (a, h, as_, 1)):
                rows = by.get((d, ab, opp, po), []); pl = []
                for pid, p, r in sorted(rows, key=lambda x: -x[2][4]):
                    orb = r[21] if len(r) > 21 else 0; gs = r[22] if len(r) > 22 else 0
                    pl.append(dict(pid=P.get(pid, -1), name=p.get('name', pid), pos=p.get('pos', ''), gs=gs, min=r[4], fg=r[12], fga=r[13], tp=r[14], tpa=r[15], ft=r[16], fta=r[17], orb=orb, drb=r[6] - orb, trb=r[6], ast=r[7], tov=r[10], stl=r[8], blk=r[9], pf=r[11], pts=r[5], pm=r[18]))
                teams.append(dict(tid=T[ab], pts=pts, ptsQtrs=[q[side] for q in qs] if qs else None, players=pl))
            games.append(dict(gid=off + i + 1, season=SEASON_YEAR, day=d + 1, playoffs=bool(po), overtimes=(len(qs) - 4 if qs and len(qs) > 4 else (1 if ot else 0)), teams=teams))
    return games


def _events(S, L, C):
    P, T = ids(L); ev = []; n = 1
    link = lambda pid: '<a href="/l/1/player/%d">%s</a>' % (P.get(pid, -1), L['players'].get(pid, {}).get('name', pid))
    for i in S.injlog[-200:]:
        pid = i['pid']; p = L['players'].get(pid)
        if not p: continue
        ev.append(dict(eid=i['day'] * 100 + n, type='injured', season=SEASON_YEAR, text='%s (%s) is out %s games with %s.' % (link(pid), p['team'], i['games'], i.get('injury', 'an injury')), tids=[T.get(p['team'], -1)], pids=[P[pid]])); n += 1
    if C:
        for t in (C.trades + C.cpu_trades)[-80:]:
            gv = ', '.join(map(str, t.get('gave', []))) or 'assets'; gt = ', '.join(map(str, t.get('got', []))) or 'assets'
            ev.append(dict(eid=(t.get('day') or 0) * 100 + n, type='trade', season=SEASON_YEAR, text='%s acquire %s from %s for %s.' % (t.get('team_name') or '?', gt, t.get('my_name') or 'trade partner', gv), tids=[], pids=[])); n += 1
    if S.champion: ev.append(dict(eid=10**7, type='award', season=SEASON_YEAR, text='%s are the %d champions.' % (L['teams'][S.champion]['name'], SEASON_YEAR), tids=[T[S.champion]], pids=[]))
    ev.sort(key=lambda e: e['eid'])
    for i, e in enumerate(ev): e['eid'] = i + 1
    return ev


_EXP = {}


def export(ctx):
    S, L, C = ctx['S'], ctx['L'], ctx.get('C')
    if not S: return dict(noseason=True)
    k = (id(S), S.gid, S.po_games, len(S.out), len(S.injlog), id(L), (len(C.trades) + len(C.cpu_trades)) if C else 0, S.phase, S.champion, len(S.qlog))
    if _EXP.get('k') == k: return _EXP['v']
    teams, dnames = _team_docs(S, L); P, T = ids(L)
    ph = dict(regular=1, playin=3, playoffs=3, done=7).get(S.phase, 1)
    v = dict(version=46, meta=dict(name=(ctx.get('name') or 'GM Lab League'), phaseText='%s · %s' % ({'regular': 'Regular season', 'playin': 'Play-in', 'playoffs': 'Playoffs', 'done': 'Season complete'}.get(S.phase, ''), date_of(max(0, S.day - 1)))), startingSeason=SEASON_YEAR,
             gameAttributes=dict(season=SEASON_YEAR, phase=ph, userTid=T.get(S.my, 0), leagueName=ctx.get('name') or 'GM Lab League', confs=[dict(cid=0, name='East'), dict(cid=1, name='West')], divs=[dict(did=i, cid=(0 if n in ('Atlantic', 'Central', 'Southeast') else 1), name=n) for i, n in enumerate(dnames)]),
             teams=teams, players=_players(S, L, C), games=_games(S, L), events=_events(S, L, C), my=S.my, day=S.day, dayLabel=date_of(max(0, S.day - 1)))
    _EXP.clear(); _EXP.update(k=k, v=v); return v


# ------------------------------------------------------------------------------------------------ live
def _el(g):
    if g.over: return 1e9
    z = g.clock <= 0.05
    return (g.q - 1) * 720 + (0 if z else 720 - g.clock) if g.q <= 4 else 2880 + (g.q - 5) * 300 + (0 if z else 300 - g.clock)


def _eev(e):
    q = e['q']; sec = e.get('sec', 0)
    return (q - 1) * 720 + (720 - sec) if q <= 4 else 2880 + (q - 5) * 300 + (300 - sec)


def view(S, g):
    """What a viewer should see right now. The sim runs up to one possession ahead of the wall clock, so for a game night the clock, score,
    play-by-play and win probability are cut back to real time (events are revealed at the second they happen)."""
    N = S.night if S else None
    o = next((x for x in N['games'] if x['g'] is g), None) if N else None
    if o is None or g.over:
        return dict(el=_el(g), hs=g.score['H'], as_=g.score['A'], q=g.q, clock=max(0.0, g.clock), n=len(g.events), live=False)
    el = max(0.0, min(time.time() - N['start'] - o['tip'], _el(g))); n = 0; sc = (0, 0)
    for e in g.events:
        if _eev(e) > el: break
        n += 1
        if e.get('score'): sc = e['score']
    if el < 2880: q = int(el // 720) + 1; clock = 720 - (el - (q - 1) * 720)
    else: k = int((el - 2880) // 300); q = 5 + k; clock = 300 - (el - 2880 - 300 * k)
    return dict(el=el, hs=sc[0], as_=sc[1], q=q, clock=max(0.0, clock), n=n, live=True)


def win_prob(S, g, h, a, v=None):
    """live home win probability: pregame prior (rating gap) turned into an expected margin, then the standard lead / sqrt(time left) normal model."""
    try: pre = DP.win_prob(S, h, a)
    except Exception: pre = .5
    exp = 12.0 * _ninv(pre)                                       # expected final margin in points
    v = v or view(S, g)
    rem = max(0.0, 1.0 - v['el'] / 2880.0) if not g.over else 0.0
    lead = v['hs'] - v['as_']
    if g.over: return 1.0 if lead > 0 else 0.0
    sd = max(1.0, 12.0 * math.sqrt(max(rem, .004)))
    return min(.999, max(.001, _ncdf((lead + exp * rem) / sd)))


def _ncdf(x): return .5 * (1 + math.erf(x / math.sqrt(2)))


def _ninv(p):
    p = min(.999, max(.001, p)); lo, hi = -4.0, 4.0
    for _ in range(40):
        m = (lo + hi) / 2
        if _ncdf(m) < p: lo = m
        else: hi = m
    return (lo + hi) / 2


def american(p):
    p = min(.985, max(.015, p)); return int(round(-100 * p / (1 - p))) if p >= .5 else int(round(100 * (1 - p) / p))


def _row(S, L, sid, g, state, tip_in=0, ctx='', mode='night'):
    P, T = ids(L); h, a = g.sides['H'].abbr, g.sides['A'].abbr; v = view(S, g) if state == 'live' else view(None, g)
    if state == 'pre': v = dict(v, hs=0, as_=0, q=1, clock=720.0, n=0)
    return dict(sid=sid, mode=mode, home=h, away=a, htid=T.get(h), atid=T.get(a), hs=v['hs'], as_=v['as_'], q=v['q'], clock=round(v['clock'], 1), ot=v['q'] > 4, over=g.over, state=state, tip_in=tip_in, ctx=ctx, n=v['n'], mine=S.my in (h, a),
                wp=round(win_prob(S, g, h, a, v), 3) if state != 'pre' else round(DP.win_prob(S, h, a), 3), el=round(v['el']) if not g.over else None)


def board(ctx):
    """every game the site should show as live / upcoming / just finished for the current slate."""
    S, L = ctx['S'], ctx['L']
    if not S: return dict(active=False, games=[])
    rows = []
    if S.night:
        for x, o in zip(S.night_view(), S.night['games']): rows.append(_row(S, L, o['sid'], o['g'], x['state'], x['tip_in'], o.get('ctx', ''), 'night'))
    elif S.live:
        rows.append(_row(S, L, ctx['live_sid'](S.live['g']), S.live['g'], 'final' if S.live['g'].over else 'live', 0, '', 'play'))
        for o in S.live['others']: rows.append(_row(S, L, o['sid'], o['g'], 'final' if o['g'].over else 'live', 0, '', 'play'))
    return dict(active=True, tt=S.tt, night=bool(S.night), day=S.day, date=date_of(S.day), phase=S.phase, my=S.my, games=rows, now=time.time(), po_games=S.po_games, gp=sum(r['w'] + r['l'] for r in S.rec.values()) // 2)


def _flow(g, n=None):
    out = []
    for e in (g.events if n is None else g.events[:n]):
        sc = e.get('score')
        if not sc: continue
        q = e['q']; out.append([round((q - 1) * 720 + (720 - e['sec']) if q <= 4 else 2880 + (q - 5) * 300 + (300 - e['sec'])), sc[0] - sc[1]])
    return out[::2] if len(out) > 260 else out


def game(ctx, sid, since=0):
    S, L, G = ctx['S'], ctx['L'], ctx['GAMES']; g = G.get(sid)
    if g is None: return dict(error='That game is not on the live board.')
    P, T = ids(L); sn = g.snapshot(); h, a = g.sides['H'].abbr, g.sides['A'].abbr; rows = {}
    for side, tm in g.sides.items():
        rows[side] = sorted([dict(pid=P.get(p.id, -1), uid=p.id, name=p.name, pos=p.pos, num=p.num, on=p.on, gs=p in tm.starters, out=p.out, dq=p.dq, energy=round(p.energy), **g.pstat(p)) for p in tm.roster if p.sec or p.on], key=lambda x: (-x['on'], -x['min']))
    state = 'final' if g.over else 'live'
    if S.night:
        for o in S.night['games']:
            if o['sid'] == sid: state = 'pre' if (time.time() - S.night['start'] - o['tip']) < 0 and not g.over else state
    v = view(S, g)
    if state == 'pre': v = dict(v, hs=0, as_=0, q=1, clock=720.0, n=0)
    ev = [dict(i=e['i'], q=e['q'], clock=e['clock'], kind=e['kind'], text=e['text'], score=e['score'], team=e['team'], pts=e.get('pts', 0)) for e in g.events[since:v['n']]]
    teams = {k: dict(abbr=v['abbr'], name=v['name'], color=v['color'], tid=T.get(v['abbr']), to=v['timeouts'], bonus=v['bonus'], rec='%d-%d' % (S.rec[v['abbr']]['w'], S.rec[v['abbr']]['l'])) for k, v in sn['teams'].items()}
    return dict(id=sid, state=state, q=v['q'], clock=round(v['clock'], 1), over=g.over, ot=v['q'] > 4, score=dict(H=v['hs'], A=v['as_']), teams=teams, rows=rows, qs=sn['qscores'], totals=g.team_totals(), poss=dict(g.tposs), events=ev, next=v['n'], flow=_flow(g, v['n']),
                wp=round(win_prob(S, g, h, a, v), 3), lead_changes=g.lead_changes, ties=g.ties, el=round(v['el']) if not g.over else None, mine=S.my in (h, a))


# ------------------------------------------------------------------------------------------------ odds
def _team_ppg(S, ab):
    r = S.rec[ab]; g = r['w'] + r['l']
    if g >= 5 and 'T' in r: return r['T']['pts'] / g, r['O']['pts'] / g
    ps = sorted((S.L['players'][i] for i in S.L['teams'][ab]['players']), key=lambda p: -(p.get('tmin') or 0))[:9]
    pts = sum((p.get('line') or {}).get('pts', 0) * min(1.0, (p.get('tmin') or 0) / max(1.0, p.get('mpg') or p.get('tmin') or 30)) for p in ps)
    pts = max(100.0, min(128.0, pts)); return pts, 113.0


def odds(ctx):
    S, L = ctx['S'], ctx['L']
    if not S: return dict(games=[])
    d = S.slate_day(); out = []
    st = S.game_states() if S.night else {}
    for h, a in (S.sched[d] if S.phase == 'regular' and d < len(S.sched) else []):
        ph = DP.win_prob(S, h, a); mh = 12.0 * _ninv(ph)
        ph_ppg, ph_opp = _team_ppg(S, h); pa_ppg, pa_opp = _team_ppg(S, a)
        tot = round(((ph_ppg + pa_opp) + (pa_ppg + ph_opp)) / 2 * 2) / 2.0
        state = st.get('%s@%s' % (a, h), 'pre'); row = dict(home=h, away=a, state=state, p_home=round(ph, 3), ml_home=american(ph), ml_away=american(1 - ph), spread=round(-mh * 2) / 2.0, total=tot, rec_home='%d-%d' % (S.rec[h]['w'], S.rec[h]['l']), rec_away='%d-%d' % (S.rec[a]['w'], S.rec[a]['l']), rating_home=round(DP.team_rating(S, h), 1), rating_away=round(DP.team_rating(S, a), 1))
        if state in ('live', 'final'):
            g = S.night_game(h, a); v = view(S, g); wp = win_prob(S, g, h, a, v); rem = max(.0, 1 - v['el'] / 2880.0); sc = v['hs'] + v['as_']; el = max(60.0, v['el'])
            w = min(1.0, el / 1200.0) * .6; rate = w * (sc / el) + (1 - w) * (tot / 2880.0); fin = sc + rate * max(0.0, 2880 - v['el']) if rem > 0 else sc
            row.update(live=state == 'live', hs=v['hs'], as_=v['as_'], p_home=round(wp, 3), ml_home=american(wp), ml_away=american(1 - wp), total=round(fin * 2) / 2.0, q=v['q'], clock=round(v['clock'], 1))
            row['spread'] = (round(-12.0 * _ninv(wp) * max(rem, .05) * 2) / 2.0) if rem > 0 else float(v['as_'] - v['hs'])
        out.append(row)
    return dict(day=d, games=out, tt=S.tt)


# ------------------------------------------------------------------------------------------------ best props
def _hist(S, pid, stat, n=10):
    rows = [r for r in S.glog.get(pid, []) if not r[19] and r[4] > 0][-n:]
    return [DP.gval(r, stat) for r in rows]


def best_props(ctx, n=14):
    """props ranked by edge: our projection (season model blended with recent form and the opponent's defence) against the posted line. Overs and unders."""
    S, L = ctx['S'], ctx['L']; bd = DP.board(S) if S else None
    if not bd: return dict(picks=[], day=None)
    adv = ctx['adv']()['teams'] if S.gid else {}
    lg = [t['drtg'] for t in adv.values()] or [113.0]; lgm = sum(lg) / len(lg); rk = sorted(adv.values(), key=lambda t: t['drtg']) if adv else []
    picks = []
    for x in bd['props']:
        stat = x['stat']; h10 = _hist(S, x['pid'], stat, 10); h5 = h10[-5:]
        mean, vf, nn = DP._model(S, x['pid'], stat)
        live = x.get('live'); cur = x.get('cur', 0) if live else 0
        if live: proj = x['mean']                                         # live: already current + expected remainder
        else:
            l10 = sum(h10) / len(h10) if len(h10) >= 5 else mean; l5 = sum(h5) / len(h5) if len(h5) >= 3 else l10
            proj = .55 * mean + .30 * l10 + .15 * l5
            o = adv.get(x['opp'])
            if o and stat in ('pts', 'pra'): proj *= 1 + (o['drtg'] - lgm) / 100.0 * .55
        rem_mean = max(.05, proj - cur) if live else proj
        po = min(.97, max(.03, p_over(cur, rem_mean, vf, x['line'])))
        side = 'over' if po >= .5 else 'under'; p = po if side == 'over' else 1 - po; price = x['over'] if side == 'over' else x['under']
        ev = p * price - 1
        if ev <= .015: continue
        why = []
        if live: why.append('%s now · projects %.1f vs %.1f line' % (cur, proj, x['line']))
        else:
            if len(h10) >= 5:
                hit = sum(1 for v in h10 if (v > x['line']) == (side == 'over'))
                why.append('%s the %.1f in %d of last %d' % ('Over' if side == 'over' else 'Under', x['line'], hit, len(h10)))
                why.append('L10 avg %.1f' % (sum(h10) / len(h10)))
            o = adv.get(x['opp'])
            if o and stat in ('pts', 'pra'):
                r = [t['team'] for t in rk].index(x['opp']) + 1; why.append('%s defense %d%s in DRtg' % (x['opp'], r, 'st' if r % 10 == 1 and r != 11 else 'nd' if r % 10 == 2 and r != 12 else 'rd' if r % 10 == 3 and r != 13 else 'th'))
        picks.append(dict(x, side=side, prob=round(p, 3), price=price, edge=round(ev, 3), proj=round(proj, 1), why=why, uid=x['pid']))
    picks.sort(key=lambda r: -r['edge'])
    sel = []; per = {}; sides = {'over': 0, 'under': 0}
    for r in picks:                                           # variety: one pick per player, at most two per game, and not all of one side
        if per.get(r['pid']) or sum(1 for q in sel if q['gi'] == r['gi']) >= 3 or sides[r['side']] >= max(4, int(n * .65)): continue
        per[r['pid']] = 1; sides[r['side']] += 1; sel.append(r)
        if len(sel) >= n: break
    return dict(picks=sel, day=bd['day'], live=any(p.get('live') for p in sel))


def adv_tables(ctx):
    S = ctx['S']
    if not S or not S.gid: return dict(teams=[], players=[])
    c = ctx['adv'](); P, T = ids(ctx['L'])
    return dict(teams=[dict(r, tid=T.get(r['team'])) for r in c['teams'].values()], players=[dict(r, uid=r['pid'], pid=P.get(r['pid'], -1), tid=T.get(r['team'])) for r in c['players']], league=c.get('lg'))


def handle(path, q, ctx):
    p = path[len('/api/hw/'):]
    if p == 'league': return export(ctx)
    if p == 'board': return board(ctx)
    if p == 'game': return game(ctx, q.get('id'), int(q.get('since', 0)))
    if p == 'odds': return odds(ctx)
    if p == 'props': return best_props(ctx)
    if p == 'adv': return adv_tables(ctx)
    return dict(error='unknown endpoint')
