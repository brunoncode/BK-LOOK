"""
Event-driven simulator for moving-head disk scheduling.

Algorithms: FCFS, SSTF, SCAN, C-SCAN, LOOK, C-LOOK, and BK-LOOK
(implemented from the BK-LOOK pseudocode), plus ablation switches for
BK-LOOK's individual components.

Disk model (a 7200 RPM hard disk, simplified):
  * C cylinders, S blocks per cylinder laid out around one rotation.
  * seek(d) = 0 if d == 0 else 0.8 + 0.155*sqrt(d)  milliseconds
    (about 0.8 ms track-to-track, ~9.7 ms one-third stroke, ~16.3 ms full stroke)
  * rotation period 8.333 ms; the platter angle is a deterministic function
    of time, so rotational latency depends on where the head lands.
  * transfer time = size/S * rotation period.
"""
import math
import random
from dataclasses import dataclass, field

C = 10000            # cylinders
S = 1000             # blocks per cylinder (one rotation)
T_ROT = 60000.0 / 7200.0   # ms per rotation


def seek_time(d):
    return 0.0 if d == 0 else 0.8 + 0.155 * math.sqrt(d)


@dataclass
class Req:
    rid: int
    pid: int
    arrival: float
    lba: int
    size: int
    members: list = field(default_factory=list)  # (rid, pid, arrival) of merged originals

    @property
    def cyl(self):
        return self.lba // S

    @property
    def ang(self):
        return (self.lba % S) / S

    @property
    def end(self):
        return self.lba + self.size


class Disk:
    def __init__(self):
        self.cyl = C // 2
        self.time = 0.0
        self.total_seek_cyl = 0

    def angle(self, t):
        return (t / T_ROT) % 1.0

    def access_time(self, r, t=None, cyl=None):
        """Estimated positioning + transfer time if r is started at time t from cyl."""
        t = self.time if t is None else t
        cyl = self.cyl if cyl is None else cyl
        sk = seek_time(abs(r.cyl - cyl))
        a = self.angle(t + sk)
        rot = ((r.ang - a) % 1.0) * T_ROT
        xfer = r.size / S * T_ROT
        return sk + rot + xfer

    def serve(self, r):
        d = abs(r.cyl - self.cyl)
        self.total_seek_cyl += d
        self.time += self.access_time(r)
        self.cyl = r.cyl
        return self.time

    def move_to(self, cyl):
        """Pure arm movement with no transfer (SCAN/C-SCAN travel to an edge)."""
        d = abs(cyl - self.cyl)
        self.total_seek_cyl += d
        self.time += seek_time(d)
        self.cyl = cyl


# ----------------------------------------------------------------------------
# Classic schedulers. Each returns the next request (or None) and may move the
# arm (SCAN/C-SCAN edge travel) through the disk object.
# ----------------------------------------------------------------------------
class FCFS:
    name = "FCFS"

    def pick(self, q, disk):
        return min(q, key=lambda r: r.arrival)


class SSTF:
    name = "SSTF"

    def pick(self, q, disk):
        return min(q, key=lambda r: (abs(r.cyl - disk.cyl), r.arrival))


class SCAN:
    name = "SCAN"

    def __init__(self):
        self.up = True

    def pick(self, q, disk):
        for _ in range(3):
            if self.up:
                cand = [r for r in q if r.cyl >= disk.cyl]
                if cand:
                    return min(cand, key=lambda r: (r.cyl, r.arrival))
                if disk.cyl != C - 1:
                    disk.move_to(C - 1)        # travel to the edge
                self.up = False
            else:
                cand = [r for r in q if r.cyl <= disk.cyl]
                if cand:
                    return max(cand, key=lambda r: (r.cyl, -r.arrival))
                if disk.cyl != 0:
                    disk.move_to(0)
                self.up = True
        return None


class LOOK:
    name = "LOOK"

    def __init__(self):
        self.up = True

    def pick(self, q, disk):
        for _ in range(2):
            if self.up:
                cand = [r for r in q if r.cyl >= disk.cyl]
                if cand:
                    return min(cand, key=lambda r: (r.cyl, r.arrival))
            else:
                cand = [r for r in q if r.cyl <= disk.cyl]
                if cand:
                    return max(cand, key=lambda r: (r.cyl, -r.arrival))
            self.up = not self.up                 # reverse at the last request
        return None


class CSCAN:
    name = "C-SCAN"

    def pick(self, q, disk):
        cand = [r for r in q if r.cyl >= disk.cyl]
        if not cand:
            if disk.cyl != C - 1:
                disk.move_to(C - 1)            # finish the sweep at the edge
            disk.move_to(0)                    # return stroke, no service
            cand = q
        return min(cand, key=lambda r: (r.cyl, r.arrival))


class CLOOK:
    name = "C-LOOK"

    def pick(self, q, disk):
        cand = [r for r in q if r.cyl >= disk.cyl]
        if not cand:
            cand = q                           # jump back to lowest pending request
        return min(cand, key=lambda r: (r.cyl, r.arrival))


# ----------------------------------------------------------------------------
# BK-LOOK, following the pseudocode line by line.
# ----------------------------------------------------------------------------
class BKLOOK:
    def __init__(self, max_wait=250.0, rotational=True, fairness=True,
                 deadline=True, merge=True, adaptive_batch=True,
                 quantum=8, expiry_batch=False, name=None):
        self.max_wait = max_wait
        self.rotational = rotational
        self.fairness = fairness
        self.deadline = deadline
        self.merge = merge
        self.adaptive_batch = adaptive_batch
        self.quantum = quantum
        self.expiry_batch = expiry_batch      # refinement: batch after an expired dispatch
        self.up = True
        self.batch_left = 0
        self.last_pid = None
        self.run_len = 0
        self.lat_ewma = 0.0
        self.recent_seq = []                  # 1 if arrival was sequential to previous from same pid
        self.last_end = {}
        self.name = name or "BK-LOOK"
        self.n_expired = 0
        self.n_decisions = 0

    # --- statistics hooks ------------------------------------------------------
    def on_arrival(self, r):
        seq = 1 if self.last_end.get(r.pid) == r.lba else 0
        self.last_end[r.pid] = r.end
        self.recent_seq.append(seq)
        if len(self.recent_seq) > 64:
            self.recent_seq.pop(0)

    def update_performance_statistics(self, resp):
        self.lat_ewma = 0.9 * self.lat_ewma + 0.1 * resp

    # --- helpers -------------------------------------------------------------
    def _in_dir(self, q, disk):
        if self.up:
            return [r for r in q if r.cyl >= disk.cyl]
        return [r for r in q if r.cyl <= disk.cyl]

    def _select(self, cand, disk):
        if self.rotational:
            return min(cand, key=lambda r: (disk.access_time(r), r.arrival))
        return min(cand, key=lambda r: (abs(r.cyl - disk.cyl), r.arrival))

    def adjust_batch_size(self, qdepth):
        if not self.adaptive_batch:
            return 1
        b = max(1, min(8, math.ceil(qdepth / 8)))
        seq_frac = sum(self.recent_seq) / max(1, len(self.recent_seq))
        if seq_frac > 0.5:
            b *= 2
        if self.lat_ewma > self.max_wait / 2:
            b *= 2
        return min(16, b)

    def _note_dispatch(self, r):
        if r.pid == self.last_pid:
            self.run_len += 1
        else:
            self.last_pid, self.run_len = r.pid, 1

    # --- main entry ------------------------------------------------------------
    def pick(self, q, disk):
        self.n_decisions += 1
        now = disk.time
        # Continue an in-progress batch in the current LOOK direction.
        if self.batch_left > 0:
            cand = self._in_dir(q, disk)
            if cand:
                self.batch_left -= 1
                r = self._select(cand, disk)
                self._note_dispatch(r)
                return r
            self.batch_left = 0

        # if exists request exceeding maximum_wait: dispatch oldest expired request
        if self.deadline:
            oldest = min(q, key=lambda r: r.arrival)
            if now - oldest.arrival > self.max_wait:
                self.n_expired += 1
                # LOOK direction follows the arm toward the expired request
                if oldest.cyl != disk.cyl:
                    self.up = oldest.cyl > disk.cyl
                if self.expiry_batch:
                    self.batch_left = self.adjust_batch_size(len(q)) - 1
                self._note_dispatch(oldest)
                return oldest

        # enforce_process_fairness(): exclude a process that has had `quantum`
        # consecutive dispatches while other processes are waiting.
        pool = q
        if self.fairness and self.run_len >= self.quantum:
            others = [r for r in q if r.pid != self.last_pid]
            if others:
                pool = others
                self.run_len = 0

        cand = self._in_dir(pool, disk)
        if not cand:
            self.up = not self.up
            cand = self._in_dir(pool, disk)
        if not cand:                          # nothing left on either side of pool
            cand = pool
        r = self._select(cand, disk)
        self.batch_left = self.adjust_batch_size(len(q)) - 1
        self._note_dispatch(r)
        return r


# ----------------------------------------------------------------------------
# Simulation driver
# ----------------------------------------------------------------------------
def run(sched, arrivals, merge=False):
    """arrivals: list of Req sorted by arrival time. Returns per-request records."""
    disk = Disk()
    q = []
    i = 0
    n = len(arrivals)
    done = []      # (rid, pid, arrival, completion, cyl)
    busy = 0.0
    while i < n or q:
        if not q:
            disk.time = max(disk.time, arrivals[i].arrival)
        while i < n and arrivals[i].arrival <= disk.time:
            r = arrivals[i]
            i += 1
            if hasattr(sched, "on_arrival"):
                sched.on_arrival(r)
            merged = False
            if merge:
                for p in q:                       # back-merge with a contiguous pending request
                    if p.end == r.lba and p.size + r.size <= 256:
                        p.size += r.size
                        p.members.append((r.rid, r.pid, r.arrival))
                        merged = True
                        break
            if not merged:
                r.members = [(r.rid, r.pid, r.arrival)]
                q.append(r)
        if not q:
            continue
        r = sched.pick(q, disk)
        if r is None:
            continue
        q.remove(r)
        t0 = disk.time
        t = disk.serve(r)
        busy += t - t0
        for (rid, pid, arr) in r.members:
            done.append((rid, pid, arr, t, r.cyl))
            if hasattr(sched, "update_performance_statistics"):
                sched.update_performance_statistics(t - arr)
    return done, disk


# ----------------------------------------------------------------------------
# Workloads
# ----------------------------------------------------------------------------
def random_workload(rate_per_s, n, seed, nproc=4, size=8):
    rng = random.Random(seed)
    t = 0.0
    out = []
    for k in range(n):
        t += rng.expovariate(rate_per_s) * 1000.0
        lba = rng.randrange(0, C * S - size)
        out.append(Req(k, rng.randrange(nproc), t, lba, size))
    return out


def mixed_workload(rand_rate, seq_rate, n_rand, seed, nproc=3, size=8, seq_size=8):
    """Random readers plus one asynchronous sequential stream (process id 99)."""
    rng = random.Random(seed)
    out = []
    t = 0.0
    for k in range(n_rand):
        t += rng.expovariate(rand_rate) * 1000.0
        lba = rng.randrange(0, C * S - size)
        out.append(Req(k, rng.randrange(nproc), t, lba, size))
    horizon = t
    t = 0.0
    lba = rng.randrange(0, C * S // 2)
    k = n_rand
    while True:
        t += rng.expovariate(seq_rate) * 1000.0
        if t > horizon:
            break
        out.append(Req(k, 99, t, lba, seq_size))
        lba += seq_size
        k += 1
    out.sort(key=lambda r: r.arrival)
    return out


def clone(arrs):
    return [Req(r.rid, r.pid, r.arrival, r.lba, r.size) for r in arrs]


def burst_workload(rand_rate, n_rand, seed, burst_every_ms=1000.0, burst_n=150,
                   band=40, nproc=3, size=8):
    """Random readers plus a 'hog' process (pid 99) that periodically dumps a
    burst of requests into a narrow band of cylinders (e.g. a log flush)."""
    rng = random.Random(seed)
    out = []
    t = 0.0
    for k in range(n_rand):
        t += rng.expovariate(rand_rate) * 1000.0
        lba = rng.randrange(0, C * S - size)
        out.append(Req(k, rng.randrange(nproc), t, lba, size))
    horizon = t
    k = n_rand
    tb = rng.uniform(0, burst_every_ms)
    while tb < horizon:
        c0 = rng.randrange(0, C - band)
        for j in range(burst_n):
            cyl = c0 + rng.randrange(band)
            lba = cyl * S + rng.randrange(0, S - size)
            out.append(Req(k, 99, tb + j * 0.01, lba, size))
            k += 1
        tb += burst_every_ms
    out.sort(key=lambda r: r.arrival)
    return out
