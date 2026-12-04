BK-LOOK disk scheduling simulator (Python 3, matplotlib for figures)

disksim.py      Disk model, FCFS, SSTF, SCAN, C-SCAN, LOOK, C-LOOK and BK-LOOK
                (BKLOOK class; expiry_batch=True gives the refined BK-LOOK+),
                plus the random, mixed and burst workload generators.
experiments.py  Runs every experiment in the paper (5 seeds each) and writes results.json.
figures.py      Draws Fig. 1-3 of the paper from results.json.

Run:
  python3 experiments.py     (about 1 minute on 2 cores)
  python3 figures.py
