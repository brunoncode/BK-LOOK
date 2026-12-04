"""Runs every experiment reported in the paper and writes results.json."""
import json
import statistics as st
from multiprocessing import Pool
from disksim import *

SEEDS = [11, 22, 33, 44, 55]
N = 5000
MW = 500.0   # BK-LOOK maximum_wait (ms) used in all main experiments


def make(name):
    return {
        "FCFS": FCFS, "SSTF": SSTF, "SCAN": SCAN, "C-SCAN": CSCAN,
        "LOOK": LOOK, "C-LOOK": CLOOK,
        "BK-LOOK": lambda: BKLOOK(max_wait=MW, name="BK-LOOK"),
        "BK-LOOK+": lambda: BKLOOK(max_wait=MW, expiry_batch=True, name="BK-LOOK+"),
        "BK-LOOK+/S": lambda: BKLOOK(max_wait=MW, expiry_batch=True, rotational=False, name="BK-LOOK+/S"),
        "-rotation": lambda: BKLOOK(max_wait=MW, expiry_batch=True, rotational=False),
        "-merge": lambda: BKLOOK(max_wait=MW, expiry_batch=True, merge=False),
        "-fairness": lambda: BKLOOK(max_wait=MW, expiry_batch=True, fairness=False),
        "-deadline": lambda: BKLOOK(max_wait=MW, expiry_batch=True, deadline=False),
        "-adaptive batch": lambda: BKLOOK(max_wait=MW, expiry_batch=True, adaptive_batch=False),
        "mw250": lambda: BKLOOK(max_wait=250, expiry_batch=True),
        "mw500": lambda: BKLOOK(max_wait=500, expiry_batch=True),
        "mw1000": lambda: BKLOOK(max_wait=1000, expiry_batch=True),
        "mwinf": lambda: BKLOOK(max_wait=1e12, expiry_batch=True),
    }[name]()


def metrics(done, disk, pids=None):
    rs = sorted(c - a for (_, p, a, c, _) in done if pids is None or p in pids)
    n = len(rs)
    t0 = min(a for (_, _, a, _, _) in done)
    t1 = max(c for (_, _, _, c, _) in done)
    return dict(mean=sum(rs) / n, p95=rs[int(.95 * n)], p99=rs[int(.99 * n)],
                max=rs[-1], tput=len(done) / (t1 - t0) * 1000.0,
                seek=disk.total_seek_cyl / len(done))


def job(args):
    exp, alg, param, seed, merge_mode = args
    if exp == "sweep":
        arr = random_workload(param, N, seed)
    elif exp == "mixed":
        arr = mixed_workload(50, 150, 3000, seed)
    elif exp == "burst":
        arr = burst_workload(40, 3000, seed, burst_n=150)
    elif exp == "rand180":
        arr = random_workload(180, N, seed)
    elif exp == "rand160":
        arr = random_workload(160, N, seed)
    s = make(alg)
    if merge_mode == "auto":
        merge = isinstance(s, BKLOOK) and s.merge
    else:
        merge = merge_mode
    done, disk = run(s, clone(arr), merge=merge)
    out = {"all": metrics(done, disk)}
    if exp in ("mixed", "burst"):
        out["fg"] = metrics(done, disk, {0, 1, 2})      # random readers
        out["bg"] = metrics(done, disk, {99})           # stream / hog
    out["expired"] = getattr(s, "n_expired", 0)
    return (exp, alg, param, seed, str(merge_mode)), out


def avg(rows):
    keys = rows[0].keys()
    res = {}
    for k in keys:
        if isinstance(rows[0][k], dict):
            res[k] = avg([r[k] for r in rows])
        else:
            res[k] = st.mean(r[k] for r in rows)
    return res


def static_example():
    """Textbook queue: head at 53, cylinders 0-199 (Silberschatz et al.)."""
    q = [98, 183, 37, 122, 14, 124, 65, 67]
    h0, top = 53, 199
    res = {}
    # FCFS
    h, tot, order = h0, 0, []
    for c in q:
        tot += abs(c - h); h = c; order.append(c)
    res["FCFS"] = (tot, order)
    # SSTF
    rem, h, tot, order = q[:], h0, 0, []
    while rem:
        c = min(rem, key=lambda x: abs(x - h)); tot += abs(c - h); h = c; rem.remove(c); order.append(c)
    res["SSTF"] = (tot, order)
    lower = sorted([c for c in q if c < h0], reverse=True)
    upper = sorted([c for c in q if c >= h0])
    # SCAN toward 0 first, then up
    res["SCAN"] = ((h0 - 0) + (max(upper) - 0), lower + upper)
    # LOOK toward 0 first
    res["LOOK"] = ((h0 - min(lower)) + (max(upper) - min(lower)), lower + upper)
    # C-SCAN upward; return stroke counted separately
    lo_up = sorted([c for c in q if c < h0])
    cscan_serv = (top - h0) + (max(lo_up) - 0)
    res["C-SCAN"] = (cscan_serv + top, upper + lo_up, cscan_serv)
    clook_serv = (max(upper) - h0) + (max(lo_up) - min(lo_up))
    res["C-LOOK"] = (clook_serv + (max(upper) - min(lo_up)), upper + lo_up, clook_serv)
    res["BK-LOOK"] = res["LOOK"]
    return res


if __name__ == "__main__":
    jobs = []
    sweep_algs = ["FCFS", "SSTF", "SCAN", "C-SCAN", "LOOK", "C-LOOK", "BK-LOOK", "BK-LOOK+", "BK-LOOK+/S"]
    rates = [20, 40, 60, 80, 100, 120, 140, 160, 180, 200]
    for a in sweep_algs:
        for r in rates:
            for s in SEEDS:
                jobs.append(("sweep", a, r, s, "auto"))
    for a in ["SSTF", "SCAN", "C-SCAN", "LOOK", "C-LOOK", "BK-LOOK+", "BK-LOOK+/S"]:
        for s in SEEDS:
            jobs.append(("mixed", a, 0, s, True))        # merging on for everyone
    for a in ["LOOK", "C-LOOK", "BK-LOOK+"]:
        for s in SEEDS:
            jobs.append(("mixed", a, 0, s, False))       # merging off
    abl = ["BK-LOOK", "BK-LOOK+", "-rotation", "-merge", "-fairness", "-deadline", "-adaptive batch"]
    for exp in ["burst", "rand180"]:
        for a in abl + ["LOOK", "C-LOOK"]:
            for s in SEEDS:
                jobs.append((exp, a, 0, s, "auto"))
    for a in ["mw250", "mw500", "mw1000", "mwinf", "LOOK", "C-LOOK"]:
        for s in SEEDS:
            jobs.append(("rand160", a, 0, s, "auto"))

    with Pool() as p:
        results = p.map(job, jobs, chunksize=1)

    groups = {}
    for (exp, alg, param, seed, mm), out in results:
        groups.setdefault((exp, alg, param, mm), []).append(out)
    final = {}
    for (exp, alg, param, mm), rows in groups.items():
        final.setdefault(exp, {}).setdefault(alg + ("" if mm in ("auto",) else f"|merge={mm}"), {})[str(param)] = avg(rows)
    final["static"] = static_example()
    with open("results.json", "w") as f:
        json.dump(final, f, indent=1)
    print("done", len(results), "runs")
