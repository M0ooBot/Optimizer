
import sys, json, time
sys.path.insert(0, '/home/m0obot/repos/Plane-Slicer-pla')
from pathlib import Path
from app import jobs, worker, export as ex
def main(path):
    p = Path(path).resolve()
    job = jobs.load(p)
    errs = jobs.validate(job, p.parent)
    if errs:
        print('VALIDATE', json.dumps(errs, indent=1)); return 2
    h = jobs.hash(job, p.parent)
    b = worker.Build(job, p.parent).start()
    nwarn = 0; nerr = 0; last = None; warns = []
    t0 = time.time()
    while True:
        m = b.get(5)
        if m is None:
            if not b.thread.is_alive(): print('build thread died'); return 3
            continue
        if m['t'] == 'layer':
            nwarn += len(m['warnings']); warns += [(m['i'], w) for w in m['warnings'][:2]]
        if m['t'] == 'error':
            print('ERROR', m); nerr += 1
        if m['t'] in ('done', 'error', 'cancelled'):
            last = m; break
    print('build', last['t'], round(time.time()-t0), 's; layer warnings', nwarn)
    for w in warns[:15]: print('  warn', w)
    if last['t'] != 'done': return 4
    s = last['summary']
    print('SUMMARY', json.dumps(s, default=str)[:3000])
    w, keep = ex.Weighing(job, b.kept(), h, 'scratch').run()
    w = {k: v for k, v in w.items() if k != 'start'}
    print('WEIGHT', json.dumps(w, default=str))
    return 0
if __name__ == '__main__':
    sys.exit(main(sys.argv[1]))
