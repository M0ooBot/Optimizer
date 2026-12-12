
import sys, json
sys.path.insert(0, '/home/m0obot/repos/Plane-Slicer-pla')
from pathlib import Path
from app import cut as cutting
def main():
    step, jobf, nw = sys.argv[1], sys.argv[2], int(sys.argv[3])
    frame = json.loads(Path(jobf).read_text())['frame']
    cutting.Cut.workers = nw
    c = cutting.Cut(Path(step).resolve(), 0.2, frame).start()
    for m in c:
        if m['t'] == 'progress':
            if m['done'] % 20 == 0: print('cut', m['done'], m['total'], flush=True)
        else:
            print(m, flush=True)
if __name__ == '__main__':
    main()
