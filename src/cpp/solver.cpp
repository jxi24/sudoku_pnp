// Depth-first Sudoku solver and single-pass checker, exposed to Python with pybind11.
//
// Grids are flat int8 arrays of N*N cells (N = b*b), 0 = blank.
// Supports box sizes b = 2..7 (grids up to 49x49) using 64-bit masks.
// All timing uses std::chrono::steady_clock (nanosecond ticks on Linux/macOS/Windows).

#include <pybind11/pybind11.h>
#include <pybind11/numpy.h>

#include <algorithm>
#include <chrono>
#include <cstdint>
#include <stdexcept>
#include <vector>
#include <string>
#if defined(_MSC_VER)
#include <intrin.h>
#endif

namespace py = pybind11;
using u64 = std::uint64_t;
using i64 = std::int64_t;
using Arr8 = py::array_t<std::int8_t, py::array::c_style | py::array::forcecast>;

static inline i64 now_ns() {
    return std::chrono::duration_cast<std::chrono::nanoseconds>(
               std::chrono::steady_clock::now().time_since_epoch())
        .count();
}

static inline int ctz64(u64 x) {
#if defined(_MSC_VER)
    unsigned long i; _BitScanForward64(&i, x); return static_cast<int>(i);
#else
    return __builtin_ctzll(x);
#endif
}
static inline int popcount64(u64 x) {
#if defined(_MSC_VER)
    return static_cast<int>(__popcnt64(x));
#else
    return __builtin_popcountll(x);
#endif
}

enum Status { SOLVED = 0, TIMEOUT = 1, NO_SOLUTION = 2, INVALID = 3, TRUNCATED = 4 };

static const char* status_name(int s) {
    switch (s) {
        case SOLVED: return "solved";
        case TIMEOUT: return "timeout";
        case NO_SOLUTION: return "no solution";
        case INVALID: return "invalid";
        default: return "truncated";
    }
}

static std::vector<std::int8_t> read_grid(const Arr8& a, int b) {
    if (b < 2 || b > 7) throw std::invalid_argument("box size b must be between 2 and 7");
    const py::ssize_t N = static_cast<py::ssize_t>(b) * b;
    if (a.size() != N * N) throw std::invalid_argument("grid must contain N*N cells");
    std::vector<std::int8_t> g(a.data(), a.data() + a.size());
    for (auto v : g)
        if (v < 0 || v > N) throw std::invalid_argument("cell value out of range");
    return g;
}

static py::array_t<std::int8_t> to_array(const std::vector<std::int8_t>& g, int N) {
    py::array_t<std::int8_t> out({N, N});
    std::copy(g.begin(), g.end(), out.mutable_data());
    return out;
}

static py::array_t<std::int32_t> events_to_array(const std::vector<std::int32_t>& ev) {
    const py::ssize_t rows = static_cast<py::ssize_t>(ev.size() / 5);
    py::array_t<std::int32_t> out({rows, static_cast<py::ssize_t>(5)});
    std::copy(ev.begin(), ev.end(), out.mutable_data());
    return out;
}

// ---------------------------------------------------------------------------
// Depth-first search with backtracking.
//
// Event callback on(kind, idx, val, why, left):
//   kind 0 = value fits (pencilled in), 1 = value clashes, 2 = dead end (erase, go back)
//   why  1 = row, 2 = column, 3 = box (only for kind 1)
//   left = blanks still to fill
// Returning false from the callback stops the search (status TRUNCATED).
// "steps" counts every value tried; "backs" counts every dead end.
// ---------------------------------------------------------------------------
struct NoEvents {
    static constexpr bool wants_erase = false;
    bool stop = false;
    inline bool operator()(int, int, int, int, int) const { return true; }
};

// Records events for the animation; stops recording (and asks the solver to
// stop) once max_events is reached.
struct Recorder {
    static constexpr bool wants_erase = true;
    std::vector<std::int32_t>& ev;
    long max_events;
    long count = 0;
    bool stop = false;
    bool operator()(int kind, int i, int v, int why, int left) {
        if (count >= max_events) { stop = true; return false; }
        ev.push_back(kind); ev.push_back(i); ev.push_back(v); ev.push_back(why); ev.push_back(left);
        ++count;
        return true;
    }
};

template <class On>
static int dfs(std::vector<std::int8_t>& g, int b, i64 deadline, u64& steps, u64& backs, On& on) {
    const int N = b * b;
    std::vector<u64> rows(N, 0), cols(N, 0), boxes(N, 0);
    std::vector<int> E, ER, EC, EX;
    for (int i = 0; i < N * N; ++i) {
        const int r = i / N, c = i % N, x = (r / b) * b + c / b, v = g[i];
        if (v) {
            const u64 bit = u64(1) << v;
            if ((rows[r] | cols[c] | boxes[x]) & bit) return INVALID;
            rows[r] |= bit; cols[c] |= bit; boxes[x] |= bit;
        } else {
            E.push_back(i); ER.push_back(r); EC.push_back(c); EX.push_back(x);
        }
    }
    const long M = static_cast<long>(E.size());
    long k = 0;
    u64 iter = 0;
    while (k >= 0 && k < M) {
        const int i = E[k], r = ER[k], c = EC[k], x = EX[k];
        const int v = g[i];
        if (v) {  // revisiting: take back the old value before trying the next one
            const u64 bit = u64(1) << v;
            rows[r] ^= bit; cols[c] ^= bit; boxes[x] ^= bit; g[i] = 0;
        }
        bool placed = false;
        for (int n = v + 1; n <= N; ++n) {
            ++steps;
            const u64 bit = u64(1) << n;
            const int why = (rows[r] & bit) ? 1 : (cols[c] & bit) ? 2 : (boxes[x] & bit) ? 3 : 0;
            if (!why) {
                rows[r] |= bit; cols[c] |= bit; boxes[x] |= bit;
                g[i] = static_cast<std::int8_t>(n);
                placed = true;
                if (!on(0, i, n, 0, static_cast<int>(M - k - 1))) return TRUNCATED;
                break;
            }
            if (!on(1, i, n, why, static_cast<int>(M - k))) return TRUNCATED;
        }
        if (placed) {
            ++k;
        } else {
            ++backs;
            if (!on(2, i, 0, 0, static_cast<int>(M - k))) return TRUNCATED;
            --k;
        }
        if (deadline > 0 && ((++iter) & 4095) == 0 && now_ns() > deadline) return TIMEOUT;
    }
    return k == M ? SOLVED : NO_SOLUTION;
}


// ---------------------------------------------------------------------------
// "Smart" solver: logic first, guess only when stuck.
//
//   * Only number that fits: a square with one candidate gets it.
//   * Only place left: a number with one possible square in a row, column or
//     box goes there.
//   * Otherwise guess, choosing whichever has the fewest options: a square
//     (which number goes here?) or a number in a row/column/box (where does
//     it go?). Undo on contradiction.
//
// Events (kind, idx, val, why, left):
//   0 guess          why = options*4 + type (type 0: which number in this square;
//                    1/2/3: where this number goes in the row/column/box)
//   2 erase          square cleared while undoing a guess
//   3 deduction      why 1 = only number that fits; 2/3/4 = only place in row/column/box
//   4 contradiction  why 1 = square has no options; 2/3/4 = number has no place in row/column/box
//                    (for 2/3/4, idx = first square of that row/column/box)
//   5 dead end       every option of this choice failed (why = type)
//   6 restart        too many dead ends: wipe all guesses and start over (val = restart number)
// "steps" counts guesses tried; "backs" counts dead ends; deductions and restarts
// are counted separately. Ties and the order of alternatives come from a seeded
// xorshift64* generator, so every run of a given puzzle is identical.
// The Python backend implements exactly the same order of operations.
// ---------------------------------------------------------------------------
struct Topo {
    int b = 0, N = 0, np = 0;
    std::vector<int> peers;  // C x np
    std::vector<int> units;  // 3N x N: rows, columns, boxes
};

static const Topo& topo(int b) {
    static Topo cache[8];
    Topo& t = cache[b];
    if (t.b == b) return t;
    const int N = b * b, C = N * N;
    Topo nt;
    nt.b = b; nt.N = N; nt.np = 2 * (N - 1) + (b - 1) * (b - 1);
    nt.peers.reserve(static_cast<size_t>(C) * nt.np);
    for (int i = 0; i < C; ++i) {
        const int r = i / N, c = i % N, br = (r / b) * b, bc = (c / b) * b;
        for (int cc = 0; cc < N; ++cc) if (cc != c) nt.peers.push_back(r * N + cc);
        for (int rr = 0; rr < N; ++rr) if (rr != r) nt.peers.push_back(rr * N + c);
        for (int rr = br; rr < br + b; ++rr)
            for (int cc = bc; cc < bc + b; ++cc)
                if (rr != r && cc != c) nt.peers.push_back(rr * N + cc);
    }
    for (int r = 0; r < N; ++r) for (int c = 0; c < N; ++c) nt.units.push_back(r * N + c);
    for (int c = 0; c < N; ++c) for (int r = 0; r < N; ++r) nt.units.push_back(r * N + c);
    for (int x = 0; x < N; ++x) {
        const int br = (x / b) * b, bc = (x % b) * b;
        for (int r = br; r < br + b; ++r) for (int c = bc; c < bc + b; ++c) nt.units.push_back(r * N + c);
    }
    t = std::move(nt);
    return t;
}

template <class On>
struct Smart {
    static constexpr int RESTART = 100;
    const Topo& T;
    On& on;
    int N, C;
    u64 full;
    std::vector<u64> cand;
    std::vector<std::int8_t> g;
    int filled = 0;
    std::vector<int> queue;
    size_t qh = 0;
    u64 deductions = 0, restarts = 0;
    u64 rng = 0x9E3779B97F4A7C15ULL;  // fixed seed: runs are repeatable
    std::vector<u64> weight;          // "trouble points" per row/column/box

    Smart(const Topo& t, On& o) : T(t), on(o), N(t.N), C(t.N * t.N) {
        full = 0;
        for (int v = 1; v <= N; ++v) full |= u64(1) << v;
        weight.assign(3 * N, 1);
    }
    int left() const { return C - filled; }
    int row_of(int i) const { return i / N; }
    int col_of(int i) const { return N + i % N; }
    int box_of(int i) const { return 2 * N + ((i / N) / T.b) * T.b + (i % N) / T.b; }
    // The row, column or box that a square i and its peer p share.
    int shared_unit(int i, int p) const {
        if (i / N == p / N) return row_of(i);
        if (i % N == p % N) return col_of(i);
        return box_of(i);
    }

    // xorshift64*: tiny, fast, and easy to reproduce exactly in Python.
    u64 next_rand() {
        rng ^= rng >> 12; rng ^= rng << 25; rng ^= rng >> 27;
        return rng * 0x2545F4914F6CDD1DULL;
    }
    int rand_below(int n) { return static_cast<int>((next_rand() >> 33) % static_cast<u64>(n)); }

    bool assign(int i, int v) {
        const u64 bit = u64(1) << v;
        g[i] = static_cast<std::int8_t>(v);
        cand[i] = bit;
        ++filled;
        const int* P = &T.peers[static_cast<size_t>(i) * T.np];
        for (int k = 0; k < T.np; ++k) {
            const int p = P[k];
            if (!g[p] && (cand[p] & bit)) {
                cand[p] &= ~bit;
                if (!cand[p]) { ++weight[shared_unit(i, p)]; on(4, p, 0, 1, left()); return false; }
                if (!(cand[p] & (cand[p] - 1))) queue.push_back(p);
            }
        }
        return true;
    }

    bool drain() {
        while (qh < queue.size()) {
            const int p = queue[qh++];
            if (g[p]) continue;
            const int v = ctz64(cand[p]);
            ++deductions;
            on(3, p, v, 1, left() - 1);
            if (!assign(p, v)) return false;
        }
        queue.clear(); qh = 0;
        return true;
    }

    bool hidden() {
        bool changed = true;
        while (changed) {
            changed = false;
            for (int u = 0; u < 3 * N; ++u) {
                const int* U = &T.units[static_cast<size_t>(u) * N];
                const int kind = 2 + u / N;
                u64 placed = 0, once = 0, twice = 0;
                for (int k = 0; k < N; ++k) {
                    const int c = U[k];
                    if (g[c]) placed |= u64(1) << g[c];
                    else { twice |= once & cand[c]; once |= cand[c]; }
                }
                const u64 missing = full & ~(placed | once);
                if (missing) { ++weight[u]; on(4, U[0], ctz64(missing), kind, left()); return false; }
                u64 hid = once & ~twice & ~placed;
                while (hid) {
                    const int d = ctz64(hid);
                    hid &= hid - 1;
                    const u64 bit = u64(1) << d;
                    int cnt = 0, cell = -1;
                    bool done = false;
                    for (int k = 0; k < N; ++k) {
                        const int c = U[k];
                        if (g[c] == d) { done = true; break; }
                        if (!g[c] && (cand[c] & bit)) { if (++cnt == 1) cell = c; }
                    }
                    if (done) continue;
                    if (cnt == 0) { ++weight[u]; on(4, U[0], d, kind, left()); return false; }
                    ++deductions;
                    on(3, cell, d, kind, left() - 1);
                    if (!assign(cell, d) || !drain()) return false;
                    changed = true;
                }
            }
        }
        return true;
    }

    bool propagate() { return drain() && hidden(); }

    // Pick the square to guess in: fewest options relative to how much trouble
    // its row, column and box have caused so far (options / trouble points,
    // known as dom/wdeg). Ties are broken at random, and the options are
    // tried in random order.
    void choose(std::vector<int>& cells, std::vector<int>& vals, int& type) {
        u64 bn = 0, bd = 1;  // best score as the fraction bn/bd
        std::vector<int> ties;
        for (int i = 0; i < C; ++i) {
            if (g[i]) continue;
            const u64 n = static_cast<u64>(popcount64(cand[i]));
            const u64 d = weight[row_of(i)] + weight[col_of(i)] + weight[box_of(i)];
            if (ties.empty() || n * bd < bn * d) { bn = n; bd = d; ties.clear(); ties.push_back(i); }
            else if (n * bd == bn * d) ties.push_back(i);
        }
        const int pick = ties[rand_below(static_cast<int>(ties.size()))];
        type = 0;
        cells.clear(); vals.clear();
        for (u64 m = cand[pick]; m; m &= m - 1) { cells.push_back(pick); vals.push_back(ctz64(m)); }
        for (int k = static_cast<int>(cells.size()) - 1; k > 0; --k) {
            const int j = rand_below(k + 1);
            std::swap(vals[k], vals[j]);
        }
    }

    void erase_to(const std::vector<std::int8_t>& target, int target_filled) {
        if (On::wants_erase)
            for (int i = 0; i < C; ++i)
                if (g[i] && !target[i]) on(2, i, 0, 0, C - target_filled);
    }

    // One run of the search. Gives up with RESTART after `budget` dead ends.
    int search(i64 deadline, u64& steps, u64& backs, u64 budget, u64& iter) {
        struct Frame {
            std::vector<u64> cand; std::vector<std::int8_t> g; int filled;
            std::vector<int> cells, vals; size_t next; int type;
        };
        std::vector<Frame> stack;
        u64 run_backs = 0;
        for (;;) {
            if (on.stop) return TRUNCATED;
            if (filled == C) return SOLVED;
            Frame F{cand, g, filled, {}, {}, 0, 0};
            choose(F.cells, F.vals, F.type);
            stack.push_back(std::move(F));
            bool ok = false;
            while (!stack.empty()) {
                Frame& Fr = stack.back();
                if (Fr.next >= Fr.cells.size()) {
                    ++backs;
                    on(5, Fr.cells[0], 0, Fr.type, left());
                    stack.pop_back();
                    if (++run_backs > budget && !stack.empty()) return RESTART;
                    continue;
                }
                const int cell = Fr.cells[Fr.next], v = Fr.vals[Fr.next];
                ++Fr.next;
                ++steps;
                erase_to(Fr.g, Fr.filled);
                cand = Fr.cand; g = Fr.g; filled = Fr.filled;
                queue.clear(); qh = 0;
                on(0, cell, v, static_cast<int>(Fr.cells.size()) * 4 + Fr.type, left() - 1);
                if (assign(cell, v) && propagate()) { ok = true; break; }
                if (on.stop) return TRUNCATED;
                if (deadline > 0 && ((++iter) & 15) == 0 && now_ns() > deadline) return TIMEOUT;
            }
            if (!ok) return NO_SOLUTION;
            if (deadline > 0 && ((++iter) & 15) == 0 && now_ns() > deadline) return TIMEOUT;
        }
    }

    int solve(const std::vector<std::int8_t>& puz, i64 deadline, u64& steps, u64& backs) {
        g = puz;
        cand.assign(C, 0);
        std::vector<u64> rows(N, 0), cols(N, 0), boxes(N, 0);
        const int b = T.b;
        for (int i = 0; i < C; ++i) {
            const int r = i / N, c = i % N, x = (r / b) * b + c / b, v = g[i];
            if (v) {
                const u64 bit = u64(1) << v;
                if ((rows[r] | cols[c] | boxes[x]) & bit) return INVALID;
                rows[r] |= bit; cols[c] |= bit; boxes[x] |= bit;
                cand[i] = bit;
                ++filled;
            }
        }
        for (int i = 0; i < C; ++i) {
            if (g[i]) continue;
            const int r = i / N, c = i % N, x = (r / b) * b + c / b;
            cand[i] = full & ~(rows[r] | cols[c] | boxes[x]);
            if (!cand[i]) { on(4, i, 0, 1, left()); return NO_SOLUTION; }
            if (!(cand[i] & (cand[i] - 1))) queue.push_back(i);
        }
        if (!propagate()) return on.stop ? TRUNCATED : NO_SOLUTION;

        // Randomised restarts: if a run hits too many dead ends, it has probably
        // made a bad early guess. Wipe every guess and start again, choosing
        // differently, with a budget 1.5x larger each time.
        const std::vector<u64> root_cand = cand;
        const std::vector<std::int8_t> root_g = g;
        const int root_filled = filled;
        double budget = 100;
        u64 iter = 0;
        for (;;) {
            const int st = search(deadline, steps, backs, static_cast<u64>(budget), iter);
            if (st != RESTART) return st;
            ++restarts;
            budget *= 1.5;
            erase_to(root_g, root_filled);
            on(6, 0, static_cast<int>(restarts), 0, C - root_filled);
            cand = root_cand; g = root_g; filled = root_filled;
            queue.clear(); qh = 0;
        }
    }
};

// Run either solver. Returns status; g receives the final grid.
template <class On>
static int run_solver(bool smart, std::vector<std::int8_t>& g, int b, i64 deadline,
                      u64& steps, u64& backs, u64& deductions, u64& restarts, On& on) {
    if (!smart) return dfs(g, b, deadline, steps, backs, on);
    Smart<On> S(topo(b), on);
    const int st = S.solve(g, deadline, steps, backs);
    g = S.g;
    deductions = S.deductions;
    restarts = S.restarts;
    return st;
}

static bool is_smart(const std::string& solver) {
    if (solver == "smart") return true;
    if (solver == "naive") return false;
    throw std::invalid_argument("solver must be 'naive' or 'smart'");
}

// ---------------------------------------------------------------------------
// Single-pass checker: visit each square once, keeping a running tally of the
// numbers each row, column and box has already seen.
// ---------------------------------------------------------------------------
static bool check_ptr(const std::int8_t* g, int b) {
    const int N = b * b;
    u64 rows[49] = {0}, cols[49] = {0}, boxes[49] = {0};
    for (int r = 0; r < N; ++r) {
        const int br = (r / b) * b;
        for (int c = 0; c < N; ++c) {
            const int v = g[r * N + c];
            if (v < 1 || v > N) return false;
            const u64 bit = u64(1) << v;
            const int x = br + c / b;
            if ((rows[r] | cols[c] | boxes[x]) & bit) return false;
            rows[r] |= bit; cols[c] |= bit; boxes[x] |= bit;
        }
    }
    return true;
}

// ---------------------------------------------------------------------------
// Python-facing functions
// ---------------------------------------------------------------------------
static py::dict time_solve(const Arr8& puzzle, int b, double limit, double min_time,
                           const std::string& solver) {
    const bool smart = is_smart(solver);
    const auto g0 = read_grid(puzzle, b);
    const int N = b * b;
    if (smart) topo(b);  // build the lookup tables while holding the GIL
    auto g = g0;
    u64 steps = 0, backs = 0, deds = 0, rsts = 0;
    int st;
    double secs;
    i64 reps = 1;
    {
        py::gil_scoped_release release;
        NoEvents ne;
        const i64 t0 = now_ns();
        const i64 deadline = limit > 0 ? t0 + static_cast<i64>(limit * 1e9) : 0;
        st = run_solver(smart, g, b, deadline, steps, backs, deds, rsts, ne);
        i64 el = now_ns() - t0;
        secs = el * 1e-9;
        const i64 min_ns = static_cast<i64>(min_time * 1e9);
        // Very quick solves: repeat in batches (doubling) until the batch is
        // clearly measurable, then divide. Keeps clock overhead out of the result.
        if (st == SOLVED && el < min_ns) {
            volatile u64 sink = 0;
            for (reps = 1;; reps *= 2) {
                const i64 t = now_ns();
                for (i64 r = 0; r < reps; ++r) {
                    auto h = g0;
                    u64 s = 0, bk = 0, dd = 0, rr = 0;
                    run_solver(smart, h, b, 0, s, bk, dd, rr, ne);
                    sink = sink + s + dd;
                }
                el = now_ns() - t;
                if (el >= min_ns) { secs = static_cast<double>(el) * 1e-9 / static_cast<double>(reps); break; }
            }
        }
    }
    py::dict d;
    d["status"] = status_name(st);
    d["steps"] = steps;
    d["backtracks"] = backs;
    d["deductions"] = deds;
    d["restarts"] = rsts;
    d["seconds"] = secs;
    d["repeats"] = reps;
    d["grid"] = to_array(g, N);
    return d;
}

static py::dict solve_trace(const Arr8& puzzle, int b, long max_events, const std::string& solver) {
    const bool smart = is_smart(solver);
    auto g = read_grid(puzzle, b);
    const int N = b * b;
    if (smart) topo(b);
    std::vector<std::int32_t> ev;
    ev.reserve(static_cast<size_t>(std::min<long>(max_events, 1 << 16)) * 5);
    u64 steps = 0, backs = 0, deds = 0, rsts = 0;
    int st;
    {
        py::gil_scoped_release release;
        Recorder rec{ev, max_events};
        st = run_solver(smart, g, b, 0, steps, backs, deds, rsts, rec);
        if (rec.stop) st = TRUNCATED;
    }
    py::dict d;
    d["status"] = status_name(st);
    d["steps"] = steps;
    d["backtracks"] = backs;
    d["deductions"] = deds;
    d["restarts"] = rsts;
    d["events"] = events_to_array(ev);
    d["grid"] = to_array(g, N);
    return d;
}

static bool check(const Arr8& grid, int b) {
    const auto g = read_grid(grid, b);
    return check_ptr(g.data(), b);
}

static py::dict time_check(const Arr8& grid, int b, double min_time) {
    const auto g = read_grid(grid, b);
    bool ok;
    double secs = 0;
    i64 reps = 1;
    {
        py::gil_scoped_release release;
        ok = check_ptr(g.data(), b);
        const i64 min_ns = static_cast<i64>(min_time * 1e9);
        // Read the pointer through a volatile so the compiler must redo every check.
        const std::int8_t* volatile gp = g.data();
        volatile int sink = 0;
        for (reps = 1;; reps *= 2) {
            const i64 t = now_ns();
            for (i64 r = 0; r < reps; ++r) sink = sink + (check_ptr(gp, b) ? 1 : 0);
            const i64 el = now_ns() - t;
            if (el >= min_ns) { secs = static_cast<double>(el) * 1e-9 / static_cast<double>(reps); break; }
        }
    }
    py::dict d;
    d["ok"] = ok;
    d["seconds"] = secs;
    d["repeats"] = reps;
    return d;
}

// Events: (kind, idx, val, other, where)
//   kind 0 = looked, fine; 1 = duplicate found (other = earlier square, where 1/2/3 = row/col/box);
//   2 = blank or out-of-range square.
static py::dict check_trace(const Arr8& grid, int b) {
    const auto g = read_grid(grid, b);
    const int N = b * b;
    std::vector<int> rowPos(N * (N + 1), -1), colPos(N * (N + 1), -1), boxPos(N * (N + 1), -1);
    std::vector<std::int32_t> ev;
    bool ok = true;
    for (int i = 0; i < N * N; ++i) {
        const int r = i / N, c = i % N, x = (r / b) * b + c / b, v = g[i];
        if (v < 1 || v > N) {
            ev.insert(ev.end(), {2, i, v, -1, 0});
            ok = false;
            break;
        }
        int other = -1, where = 0;
        if (rowPos[r * (N + 1) + v] >= 0) { other = rowPos[r * (N + 1) + v]; where = 1; }
        else if (colPos[c * (N + 1) + v] >= 0) { other = colPos[c * (N + 1) + v]; where = 2; }
        else if (boxPos[x * (N + 1) + v] >= 0) { other = boxPos[x * (N + 1) + v]; where = 3; }
        if (where) {
            ev.insert(ev.end(), {1, i, v, other, where});
            ok = false;
            break;
        }
        rowPos[r * (N + 1) + v] = i; colPos[c * (N + 1) + v] = i; boxPos[x * (N + 1) + v] = i;
        ev.insert(ev.end(), {0, i, v, -1, 0});
    }
    py::dict d;
    d["ok"] = ok;
    d["looks"] = static_cast<long>(ev.size() / 5);
    d["events"] = events_to_array(ev);
    return d;
}

static double clock_resolution_ns() {
    using P = std::chrono::steady_clock::period;
    return 1e9 * static_cast<double>(P::num) / static_cast<double>(P::den);
}

PYBIND11_MODULE(_sudoku_cpp, m) {
    m.doc() = "Compiled depth-first Sudoku solver and single-pass checker";
    m.def("time_solve", &time_solve, py::arg("puzzle"), py::arg("b"), py::arg("limit") = 2.0,
          py::arg("min_time") = 0.02, py::arg("solver") = "naive",
          "Solve once with a time limit (seconds) using solver 'naive' or 'smart'. Quick solves "
          "are repeated until min_time has passed and averaged. Returns status, steps, "
          "backtracks, deductions, seconds, repeats, grid.");
    m.def("solve_trace", &solve_trace, py::arg("puzzle"), py::arg("b"), py::arg("max_events") = 1000000,
          py::arg("solver") = "naive",
          "Solve while recording every step as rows of (kind, idx, val, why, left).");
    m.def("check", &check, py::arg("grid"), py::arg("b"), "Single-pass validity check.");
    m.def("time_check", &time_check, py::arg("grid"), py::arg("b"), py::arg("min_time") = 0.02,
          "Average seconds per single-pass check, repeated until min_time has passed.");
    m.def("check_trace", &check_trace, py::arg("grid"), py::arg("b"),
          "Single-pass check recording rows of (kind, idx, val, other, where).");
    m.def("clock_resolution_ns", &clock_resolution_ns, "Tick size of std::chrono::steady_clock in ns.");
}
