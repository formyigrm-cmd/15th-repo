"""Fit per-player calibration multipliers so the simulation reproduces each player's BASELINE line (real 2026-27 YTD stats, or the
scouting-report estimate for the Hawks) and each team's real pace.  Writes data/cal.json and merges it into data/league.json.
Run:  python3 tools/calibrate_players.py [iterations] [games_per_iteration]"""
import json, sys, random, statistics as S, time, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from sim.engine import Game
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KEYS = ['mn', 'ug', 'ag', 'tv', 'rb', 'sl', 'bk']
LIM = dict(mn=(.5, 1.25), ug=(.02, 24.0), ag=(.25, 90.0), tv=(.25, 3.0), rb=(.3, 3.5), sl=(.3, 3.5), bk=(.2, 4.0))
def clamp(x, lo, hi): return max(lo, min(hi, x))
def real_pace(L):
    out = {}
    for ab in L['teams']:
        fp = os.path.join(ROOT, 'data', 'rawtxt', ab + '.txt'); v = 99.0
        try:
            h = open(fp).read().split('\n')[0].split('|'); v = float(h[3]) if h[3] not in ('?', '') else 99.0
        except Exception: pass
        out[ab] = v
    return out
def simulate(L, n, seed):
    ab = list(L['teams']); rng = random.Random(seed); acc = {}; pace = {a: [0.0, 0.0] for a in ab}
    for i in range(n):
        h, a = rng.sample(ab, 2); g = Game(L, h, a, seed=seed * 7919 + i); g.sim_all()
        mins = sum(p.sec for p in g.sides['H'].roster) / 60.0 / 5.0
        poss = g.tposs['H'] + g.tposs['A']
        for sd, t in (('H', h), ('A', a)): pace[t][0] += 48.0 * (poss / 2.0) / mins; pace[t][1] += 1
        for tm in g.sides.values():
            for p in tm.roster:
                if p.sec <= 0: continue
                d = acc.setdefault(p.id, dict(gp=0, min=0.0, pts=0, reb=0, ast=0, tov=0, stl=0, blk=0, fga=0, tpm=0))
                st = g.pstat(p); d['gp'] += 1; d['min'] += p.sec / 60.0
                for k in ('pts', 'reb', 'ast', 'tov', 'stl', 'blk', 'fga', 'tpm'): d[k] += st[k]
    return acc, {a: v[0] / v[1] for a, v in pace.items() if v[1]}
def main(iters=6, n=1500):
    L = json.load(open(os.path.join(ROOT, 'data', 'league.json'))); rp = real_pace(L)
    cal = {pid: ({} if os.environ.get('RESET') else dict(p.get('cal') or {})) for pid, p in L['players'].items()}
    for t in L['teams'].values(): t.setdefault('pace_cal', 1.0)
    targets = {pid: p for pid, p in L['players'].items() if p.get('line') and p.get('g') and (p.get('mpg') or 0) >= 6}
    for it in range(iters):
        t0 = time.time(); acc, pace = simulate(L, n, 100 + it)
        err = {k: [] for k in ('min', 'pts', 'reb', 'ast', 'tov')}
        for pid, p in targets.items():
            d = acc.get(pid); ln = p['line']
            if not d or d['gp'] < 12: continue
            g = d['gp']; mn = d['min'] / g; sim = {k: d[k] / g for k in d}; c = cal[pid]
            bm = p['mpg']
            err['min'].append(abs(mn - bm)); err['pts'].append(abs(sim['pts'] - ln['pts'])); err['reb'].append(abs(sim['reb'] - ln['reb'])); err['ast'].append(abs(sim['ast'] - ln['ast'])); err['tov'].append(abs(sim['tov'] - ln['tov']))
            def upd(key, base_rate, sim_rate, pw=.85, floor=.02):
                cur = c.get(key, 1.0); r = (base_rate + floor) / (sim_rate + floor)
                c[key] = clamp(cur * r ** pw, *LIM[key])
            upd('mn', bm, mn, .9, .5)
            upd('ug', ln['pts'] * 0.96 / bm, sim['pts'] / max(mn, 1), .9, .02)
            upd('ag', ln['ast'] / bm, sim['ast'] / max(mn, 1), .9, .01)
            upd('tv', ln['tov'] / bm, sim['tov'] / max(mn, 1), .8, .01)
            upd('rb', ln['reb'] / bm, sim['reb'] / max(mn, 1), .9, .02)
            upd('sl', ln['stl'] / bm, sim['stl'] / max(mn, 1), .8, .005)
            upd('bk', ln['blk'] / bm, sim['blk'] / max(mn, 1), .8, .005)
            # a man who is still over his line at the lowest usage weight gets a small accuracy handicap ('ef', in make-probability points); it eases off when he is under
            over = sim['pts'] - ln['pts']
            if c.get('ug', 1) <= .06 and over > 1.0: c['ef'] = min(.09, c.get('ef', 0.0) + min(.012, over * .0016))
            elif c.get('ef', 0) > 0 and over < -1.0: c['ef'] = max(0.0, c['ef'] + max(-.012, over * .0016))
        for a, t in L['teams'].items():
            if a in pace: t['pace_cal'] = clamp(t['pace_cal'] * (rp[a] / pace[a]) ** .9, .8, 1.25)
        for pid, c in cal.items(): L['players'][pid]['cal'] = {k: round(v, 3) for k, v in c.items()}
        pe = S.mean(abs(pace[a] - rp[a]) for a in pace)
        print('iter %d (%.0fs): MAE min %.2f pts %.2f reb %.2f ast %.2f tov %.2f | team pace MAE %.2f (league sim %.1f real %.1f)' % (
            it + 1, time.time() - t0, S.mean(err['min']), S.mean(err['pts']), S.mean(err['reb']), S.mean(err['ast']), S.mean(err['tov']), pe, S.mean(pace.values()), S.mean(rp[a] for a in pace)), flush=True)
        json.dump(dict(players={pid: L['players'][pid]['cal'] for pid in cal}, pace={a: t['pace_cal'] for a, t in L['teams'].items()}), open(os.path.join(ROOT, 'data', 'cal.json'), 'w'))
        json.dump(L, open(os.path.join(ROOT, 'data', 'league.json'), 'w'))
if __name__ == '__main__':
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 6, int(sys.argv[2]) if len(sys.argv) > 2 else 1500)
