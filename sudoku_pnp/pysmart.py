"""The "smart" solver in pure Python: a line-for-line mirror of the C++ one,
so both backends make exactly the same moves on the same puzzle.

  * Only number that fits: a square with one candidate gets it.
  * Only place left: a number with one possible square in a row, column or box
    goes there.
  * Otherwise guess in the square with the fewest options relative to how much
    "trouble" (contradictions) its row, column and box have caused (dom/wdeg).
  * If a run piles up too many dead ends, wipe every guess and restart,
    choosing differently (randomised restarts, seeded so runs repeat exactly).

Events (kind, idx, val, why, left):
  0 guess          why = options*4 (+ type, always 0 here: a square)
  2 erase          square cleared while undoing guesses
  3 deduction      why 1 = only number that fits; 2/3/4 = only place in row/column/box
  4 contradiction  why 1 = square has no options; 2/3/4 = number has no place in
                   row/column/box (idx = first square of that unit)
  5 dead end       every option of this guess failed
  6 restart        val = restart number
"""
import functools
import time

MASK = (1 << 64) - 1
RESTART = "restart"


@functools.lru_cache(maxsize=None)
def topo(b):
    n = b * b
    peers = []
    for i in range(n * n):
        r, c = divmod(i, n)
        br, bc = (r // b) * b, (c // b) * b
        p = [r * n + cc for cc in range(n) if cc != c]
        p += [rr * n + c for rr in range(n) if rr != r]
        p += [rr * n + cc for rr in range(br, br + b) for cc in range(bc, bc + b) if rr != r and cc != c]
        peers.append(tuple(p))
    units = [tuple(r * n + c for c in range(n)) for r in range(n)]
    units += [tuple(r * n + c for r in range(n)) for c in range(n)]
    for x in range(n):
        br, bc = (x // b) * b, (x % b) * b
        units.append(tuple(r * n + c for r in range(br, br + b) for c in range(bc, bc + b)))
    unit_of = []
    for i in range(n * n):
        r, c = divmod(i, n)
        unit_of.append((r, n + c, 2 * n + (r // b) * b + c // b))
    return peers, units, unit_of


def _ctz(x):
    return (x & -x).bit_length() - 1


def _popcount(x):
    return bin(x).count("1")


class Smart:
    def __init__(self, b, events=None, max_events=0, deadline_ns=None):
        self.b = b
        self.N = n = b * b
        self.C = n * n
        self.peers, self.units, self.unit_of = topo(b)
        self.full = ((1 << (n + 1)) - 1) & ~1
        self.weight = [1] * (3 * n)
        self.rng = 0x9E3779B97F4A7C15
        self.events = events
        self.max_events = max_events
        self.stop = False
        self.deadline = deadline_ns
        self.iter = 0
        self.steps = self.backs = self.deductions = self.restarts = 0
        self.queue = []
        self.qh = 0

    # -- helpers ---------------------------------------------------------
    def emit(self, kind, i, v, why, left):
        ev = self.events
        if ev is None:
            return
        if len(ev) >= self.max_events:
            self.stop = True
            return
        ev.append((kind, i, v, why, left))

    def rand(self):
        x = self.rng
        x ^= x >> 12
        x ^= (x << 25) & MASK
        x ^= x >> 27
        self.rng = x
        return (x * 0x2545F4914F6CDD1D) & MASK

    def rand_below(self, n):
        return (self.rand() >> 33) % n

    def shared_unit(self, i, p):
        n = self.N
        if i // n == p // n:
            return i // n
        if i % n == p % n:
            return n + i % n
        return self.unit_of[i][2]

    def timed_out(self):
        if self.deadline is None:
            return False
        self.iter += 1
        return not self.iter & 15 and time.perf_counter_ns() > self.deadline

    # -- propagation -----------------------------------------------------
    def assign(self, i, v):
        g, cand = self.g, self.cand
        bit = 1 << v
        g[i] = v
        cand[i] = bit
        self.filled += 1
        for p in self.peers[i]:
            if not g[p] and cand[p] & bit:
                cand[p] ^= bit
                if not cand[p]:
                    self.weight[self.shared_unit(i, p)] += 1
                    self.emit(4, p, 0, 1, self.C - self.filled)
                    return False
                if not cand[p] & (cand[p] - 1):
                    self.queue.append(p)
        return True

    def drain(self):
        q, g, cand = self.queue, self.g, self.cand
        while self.qh < len(q):
            p = q[self.qh]
            self.qh += 1
            if g[p]:
                continue
            v = _ctz(cand[p])
            self.deductions += 1
            self.emit(3, p, v, 1, self.C - self.filled - 1)
            if not self.assign(p, v):
                return False
        q.clear()
        self.qh = 0
        return True

    def hidden(self):
        n, g, cand = self.N, self.g, self.cand
        changed = True
        while changed:
            changed = False
            for u, U in enumerate(self.units):
                kind = 2 + u // n
                placed = once = twice = 0
                for c in U:
                    if g[c]:
                        placed |= 1 << g[c]
                    else:
                        twice |= once & cand[c]
                        once |= cand[c]
                missing = self.full & ~(placed | once)
                if missing:
                    self.weight[u] += 1
                    self.emit(4, U[0], _ctz(missing), kind, self.C - self.filled)
                    return False
                hid = once & ~twice & ~placed
                while hid:
                    d = _ctz(hid)
                    hid &= hid - 1
                    bit = 1 << d
                    cnt, cell, done = 0, -1, False
                    for c in U:
                        if g[c] == d:
                            done = True
                            break
                        if not g[c] and cand[c] & bit:
                            cnt += 1
                            if cnt == 1:
                                cell = c
                    if done:
                        continue
                    if cnt == 0:
                        self.weight[u] += 1
                        self.emit(4, U[0], d, kind, self.C - self.filled)
                        return False
                    self.deductions += 1
                    self.emit(3, cell, d, kind, self.C - self.filled - 1)
                    if not self.assign(cell, d) or not self.drain():
                        return False
                    changed = True
        return True

    def propagate(self):
        return self.drain() and self.hidden()

    # -- search ----------------------------------------------------------
    def choose(self):
        g, cand, w, uo = self.g, self.cand, self.weight, self.unit_of
        bn, bd, ties = 0, 1, []
        for i in range(self.C):
            if g[i]:
                continue
            n = _popcount(cand[i])
            r, c, x = uo[i]
            d = w[r] + w[c] + w[x]
            if not ties or n * bd < bn * d:
                bn, bd, ties = n, d, [i]
            elif n * bd == bn * d:
                ties.append(i)
        pick = ties[self.rand_below(len(ties))]
        vals = []
        m = cand[pick]
        while m:
            vals.append(_ctz(m))
            m &= m - 1
        for k in range(len(vals) - 1, 0, -1):
            j = self.rand_below(k + 1)
            vals[k], vals[j] = vals[j], vals[k]
        return pick, vals

    def erase_to(self, target, target_filled):
        if self.events is None:
            return
        g = self.g
        for i in range(self.C):
            if g[i] and not target[i]:
                self.emit(2, i, 0, 0, self.C - target_filled)

    def search(self, budget):
        C = self.C
        stack = []
        run_backs = 0
        while True:
            if self.stop:
                return "truncated"
            if self.filled == C:
                return "solved"
            cell, vals = self.choose()
            stack.append([self.cand[:], self.g[:], self.filled, cell, vals, 0])
            ok = False
            while stack:
                F = stack[-1]
                if F[5] >= len(F[4]):
                    self.backs += 1
                    self.emit(5, F[3], 0, 0, C - self.filled)
                    stack.pop()
                    run_backs += 1
                    if run_backs > budget and stack:
                        return RESTART
                    continue
                v = F[4][F[5]]
                F[5] += 1
                self.steps += 1
                self.erase_to(F[1], F[2])
                self.cand, self.g, self.filled = F[0][:], F[1][:], F[2]
                self.queue.clear()
                self.qh = 0
                self.emit(0, F[3], v, len(F[4]) * 4, C - self.filled - 1)
                if self.assign(F[3], v) and self.propagate():
                    ok = True
                    break
                if self.stop:
                    return "truncated"
                if self.timed_out():
                    return "timeout"
            if not ok:
                return "no solution"
            if self.timed_out():
                return "timeout"

    def solve(self, puzzle):
        """puzzle: flat list of ints. Returns status; final grid in self.g."""
        b, n, C = self.b, self.N, self.C
        self.g = g = list(puzzle)
        self.cand = cand = [0] * C
        self.filled = 0
        rows, cols, boxes = [0] * n, [0] * n, [0] * n
        for i in range(C):
            v = g[i]
            if v:
                r, c = divmod(i, n)
                x = (r // b) * b + c // b
                bit = 1 << v
                if (rows[r] | cols[c] | boxes[x]) & bit:
                    return "invalid"
                rows[r] |= bit
                cols[c] |= bit
                boxes[x] |= bit
                cand[i] = bit
                self.filled += 1
        for i in range(C):
            if g[i]:
                continue
            r, c = divmod(i, n)
            x = (r // b) * b + c // b
            cand[i] = self.full & ~(rows[r] | cols[c] | boxes[x])
            if not cand[i]:
                self.emit(4, i, 0, 1, C - self.filled)
                return "no solution"
            if not cand[i] & (cand[i] - 1):
                self.queue.append(i)
        if not self.propagate():
            return "truncated" if self.stop else "no solution"

        root = (self.cand[:], self.g[:], self.filled)
        budget = 100.0
        while True:
            st = self.search(int(budget))
            if st != RESTART:
                return st
            self.restarts += 1
            budget *= 1.5
            self.erase_to(root[1], root[2])
            self.emit(6, 0, self.restarts, 0, C - root[2])
            self.cand, self.g, self.filled = root[0][:], root[1][:], root[2]
            self.queue.clear()
            self.qh = 0
