# Sudoku and P vs NP

**Checking an answer is easy. Finding one is hard.** This project makes that gap visible.

- **Solving.** A computer solves Sudoku in one of two ways. The naive way is to guess, hit a dead end, erase, and try again. The smart way reasons like a person first and guesses only when stuck.
- **Checking.** The computer then checks the finished grid in one quick pass.
- **Measuring.** Benchmarks show how the cost of each job grows with the grid size and with the number of blank squares.

| Naive solver, 9×9 | Smart solver, 16×16 |
| --- | --- |
| ![Naive solve then check](docs/demo.gif) | ![Smart solve then check](docs/demo-smart.gif) |

The heavy lifting is done in C++, exposed to Python with pybind11. If no compiler is available, the project falls back to a pure-Python/NumPy backend. The two backends make exactly the same moves on the same puzzle, and the tests check this step for step.

## Install

You need Python 3.9 or newer. For the fast backend you also need a C++17 compiler:

- **Linux:** `sudo apt install g++`
- **macOS:** `xcode-select --install`
- **Windows:** "Desktop development with C++" from the Visual Studio Build Tools

With [uv](https://docs.astral.sh/uv/) (recommended):

```bash
uv sync                          # creates .venv, builds the C++ backend, installs pytest
uv run sudoku-pnp info           # shows which backends were built
uv run pytest                    # run the tests
uv build                         # build an sdist and wheel into dist/
uv tool install .                # or: install the `sudoku-pnp` command globally
```

uv rebuilds the C++ backend automatically whenever `src/cpp/` or the build config changes. To force a rebuild, run `uv sync --reinstall-package sudoku-pnp`.

Or with plain pip:

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e .                 # builds the C++ backend automatically
sudoku-pnp info                  # shows which backends were built
```

If no compiler is found, installation still succeeds (with a warning) and everything runs on the Python backend.

## Use it

```bash
sudoku-pnp watch                                  # animated 9×9 naive solve, then check
sudoku-pnp watch --solver smart --size 25         # watch the smart solver reason and guess
sudoku-pnp watch --save demo.gif                  # record a GIF to send to family

sudoku-pnp bench                                  # naive vs smart, 4×4 up to 49×49
sudoku-pnp bench --solver smart --blank 0.3       # 49×49 in well under a millisecond
sudoku-pnp bench --backend both --solver naive    # C++ vs Python on the same puzzles

sudoku-pnp sweep --size 25                        # the easy–hard–easy curve
sudoku-pnp bench --record bench.gif               # save the chart filling in, as a GIF
sudoku-pnp explain                                # the plain-language explanation
```

You can also run everything as `python -m sudoku_pnp ...`.

### The watch window

Buttons: New, Size, Solve/Pause, Step, Skip to answer, Check, Sneak in a mistake, Naive/smart, Slower, Faster.

| Key | Action |
| --- | --- |
| space | play / pause |
| → | one step |
| ↑ / ↓ | faster / slower |
| n | new puzzle |
| z | change size |
| x | switch between naive and smart |
| s | skip to the answer |
| c | check |
| m | sneak in a mistake |

The colours in the grid mean:

- **Yellow:** a guess.
- **White:** a number worked out by logic (or pencilled in by the naive solver).
- **Pink:** a clash or a dead end.
- **Green:** a square the checker has confirmed.
- **Red:** a duplicate the checker found.

"Skip to answer" gives up after 15 seconds. The window doesn't respond while it runs.

### Live charts

`bench` and `sweep` open a chart window right away and redraw it as each puzzle finishes:

- **Faint dots:** individual puzzles.
- **Points and lines:** medians.
- **Bars (and a shaded band in `sweep`):** confidence intervals for the median, which tighten as results come in.
- **Title:** what's being solved right now.

The axes are fixed from the start, so nothing jumps around. You can watch the solving curve climb, the smart solver hit its wall one size later than the naive one, and the hard peak appear in the middle of the sweep.

Close the window to stop early. The run finishes its current puzzle (at most `--limit` seconds), then prints and saves the results gathered so far.

**How it stays responsive:**

- The benchmark runs in a background thread while the window redraws a few times a second.
- The C++ solver releases Python's global interpreter lock while it works, so even a long, hard solve doesn't freeze the window.
- The Python solver shares that lock, but the window still refreshed at least every half-second in testing.

**Other modes:**

- **`--record FILE.gif`:** runs without a window and saves one frame per puzzle, giving you a GIF of the chart building up to share.
- **`--no-live`:** draws the chart once at the end.
- **`--no-show`:** skips the window entirely.

If no window can open (for example over SSH without a display), the chart is drawn once at the end instead. A window needs a matplotlib GUI backend, such as Tk (`python3-tk` on Debian and Ubuntu) or Qt.

| Benchmark filling in | Sweep filling in |
| --- | --- |
| ![Live benchmark](docs/live-bench.gif) | ![Live sweep](docs/live-sweep.gif) |

### Benchmark options

- **`--solver naive|smart|both`:** which solver(s) to time. The default is `both`.
- **`--blank`:** the fraction of squares left empty.
- **`--limit`:** the give-up time per solve, in seconds. There is no maximum.
- **`--runs`:** puzzles per size. Use at least 6 for 95% confidence intervals.
- **`--min-time`:** how long quick jobs are repeated before averaging.
- **`--seed`:** makes runs repeatable.
- **`--csv`:** saves every individual timing.

If a solver gives up on every puzzle at one size, it is skipped at larger sizes. Use `--no-skip` to run them anyway.

## The two solvers

**Naive.** This solver goes square by square in reading order. In each square it tries 1, 2, 3… until one doesn't clash, and it backs up when nothing fits. This is depth-first search with backtracking, in its plainest form.

**Smart.** This solver uses what puzzle fans and constraint-solving researchers use:

1. **Only number that fits.** If a square has exactly one possible number, fill it in.
2. **Only place left.** If a number has just one possible square in a row, column or box, put it there.
3. **Guess where the trouble is.** When logic runs out, guess in the square with the fewest options. Weight that choice by how many contradictions its row, column and box have caused so far, so the solver tackles the troublemakers first. (Researchers call this "dom/wdeg".)
4. **Restart when stuck.** A single bad early guess can trap a search in a huge dead region. So after too many dead ends, the solver wipes every guess and starts again, choosing differently. The trouble points are kept across restarts, and each restart gets a 1.5× larger budget.

The "random" choices come from a fixed-seed generator, so a given puzzle is always solved the same way.

I also tried *locked candidates*: if a number can only go in one row of a box, cross it off the rest of that row. It made each step slower without saving enough guesses, so it isn't used.

## What we found

Here are typical medians with the C++ backend, giving up after 2–5 seconds (see the Uncertainty section for how much they vary):

| | 16×16 | 25×25 | 36×36 | 49×49 |
| --- | --- | --- | --- | --- |
| Naive, 50% blank | ~10–30 ms | gives up | gives up | gives up |
| Smart, 30% blank | ~5 µs | ~12 µs | ~80 µs | ~0.2 ms |
| Smart, 50% blank | ~20 µs | ~1–5 ms | gives up | gives up |
| Smart, 90% blank | ~0.4 ms | ~2 ms | ~50 ms | ~0.4 s to ≥ 5 s |
| Checking (any) | ~0.6 µs | ~1.5 µs | ~3 µs | ~5 µs |

So 49×49 is feasible with the smart solver, but only at the easy ends.

![Benchmark chart](docs/bench.png)

**The hard middle is real.** Run `sudoku-pnp sweep --size 25`:

![Easy-hard-easy curve](docs/sweep.png)

- **Few blanks:** logic alone fills in everything, in microseconds.
- **Lots of blanks:** there are so many valid answers that the solver soon stumbles onto one.
- **In between (around 50–60% blank):** the puzzle is constrained just enough to be extremely hard.

At 25×25, the peak is about 20,000 times slower than the easy end. At 36×36 and 49×49, even a minute and 20+ restarts aren't enough in the middle. Researchers have seen this same easy–hard–easy pattern in Latin squares with holes, a close cousin of Sudoku.

## About the timing

The browser version sometimes showed 0 because browsers deliberately round their clock, as a security measure. Here, the C++ backend uses `std::chrono::steady_clock` and Python uses `time.perf_counter_ns()`. Both tick in nanoseconds on Linux and macOS; on Windows they tick in roughly 100 ns steps. Run `sudoku-pnp info` to see your machine's tick size.

Even so, a single 100 ns check is shorter than the cost of reading the clock. So jobs faster than `--min-time` (20 ms by default) are repeated in doubling batches, and the total is divided by the number of repeats. The C++ backend does this repetition inside C++, so Python's call overhead isn't counted.

## Uncertainty

Every timing comes with a confidence interval, in the tables, on the charts, and in the watch window's captions.

**Why medians rather than averages.** Solve times are extremely skewed: most puzzles are quick, and a few take 100× or 1,000× longer. Some solves give up at the time limit, so all we know is that they took *at least* that long. An average would be dragged around by the rare slow puzzles and can't handle give-ups honestly. So the central number is the **median**: half the puzzles were faster, half slower.

**How the interval works.** Sort the n timings. Then the range from the j-th smallest to the j-th largest contains the true median with a probability you can work out exactly from coin-flip (binomial) odds. This holds whatever shape the timings have; it needs no random resampling; and it handles give-ups naturally, because they sort after every completed solve. Any number that depends on a give-up is shown with "≥", meaning "only a lower bound".

The tests confirm by simulation that on skewed, heavy-tailed data these intervals contain the true median at least as often as claimed.

**How many runs you need.** With few puzzles, 95% confidence isn't reachable, so the actual level is always printed:

| Runs | 3 | 4 | 5 | 6 | 10 | 20 |
| --- | --- | --- | --- | --- | --- | --- |
| Confidence reached | 75% | 87.5% | 93.8% | 96.9% | 97.9% | 95.9% |

The defaults (10 runs for `bench`, 6 for `sweep`) reach at least 95%.

**What the intervals show.**

- **Checking is tight.** At 16×16, for example, the median is 586 ns with an interval of 566–603 ns, about ±3%. Every grid takes the same amount of work, so the only variation is timing noise.
- **Solving is wide.** The naive 16×16 median was 14 ms, with an interval from 264 µs to 391 ms. That isn't measurement noise: search really is that unpredictable from one puzzle to the next.
- **The hard middle is real.** In the 25×25 sweep, the interval at 55% blank (8 ms – 923 ms) sits entirely above the one at 45% blank (25–69 µs), so the peak can't be explained by chance.

**Two kinds of variation.**

- **`bench` and `sweep`:** puzzle-to-puzzle variation. Each puzzle is new, and each timing is already an average over many repeats.
- **`watch` captions:** run-to-run variation on the *same* puzzle. Quick timings are repeated 7 times and shown as "48 µs (repeat runs: 47–48 µs, 98% CI)".

The CSV from `--csv` includes a `gave_up` column, so you can run your own analysis.

## Where NumPy helps (and where it doesn't)

**Solving.** Search is a chain of decisions where each one depends on the last. There's nothing to vectorise, so both Python solvers use plain integers and bitmasks.

**Checking.** Every row, column and box can be checked independently. The Python backend's timed check is therefore vectorised with NumPy: it sorts every row, column and box at once and compares them to 1..N. NumPy adds a fixed cost of about 10 µs per call, so on tiny grids the Python check can be slower than the Python solve.

**The C++ checker** uses the single pass: it visits each square once and keeps a running tally for every row, column and box.

## What's going on (plain words)

**P** is the set of problems a computer can *solve* quickly: the work grows politely as the problem gets bigger, like the checker. **NP** is the set of problems where a proposed answer can be *checked* quickly.

Sudoku is in NP. On ever-larger grids it is *NP-complete*, which means it is among the hardest problems in NP: a truly fast Sudoku solver could be turned into a fast solver for every other NP problem.

Is P the same as NP? Nobody knows. The question was posed formally in 1971. Since 2000, the Clay Mathematics Institute has offered $1,000,000 for a proof either way. Most experts suspect the answer is no.

This project shows two kinds of improvement, and neither removes the wall:

- **Faster hardware:** C++ is about 40–50 times faster than Python on the same steps.
- **Better ideas:** the smart solver beats the naive one by factors of thousands or millions.

Both push the wall back. Neither removes it; the curve still bends steeply upward, just later. The deep question behind P vs NP is whether *any* idea could flatten that curve for every puzzle, the way the checker's curve is flat. Nobody has found one, and nobody has proved that one can't exist.

The puzzles here are made by blanking random squares of a valid grid, so some have more than one solution. The checker only cares that the rules are followed.

## Project layout

```
src/cpp/solver.cpp      C++: naive and smart solvers, single-pass checker, ns timing (pybind11)
sudoku_pnp/pysolver.py  Python naive solver, NumPy-vectorised check, single-pass check trace
sudoku_pnp/pysmart.py   Python smart solver, a step-for-step mirror of the C++ one
sudoku_pnp/backends.py  Picks C++ if built, else Python; identical interface
sudoku_pnp/puzzle.py    NumPy puzzle generator
sudoku_pnp/visual.py    matplotlib animation (window or GIF)
sudoku_pnp/bench.py     Benchmark and blank-fraction sweep: tables, charts, CSV
sudoku_pnp/live.py      Live-updating chart window (background thread) and GIF recording
sudoku_pnp/cli.py       `sudoku-pnp` command
tests/                  pytest: correctness, C++/Python agreement (including restarts), live charts
```

To run the tests: `pip install -e ".[test]" && pytest`.

Grids from 4×4 up to 49×49 are supported. Squares beyond 9 are labelled with letters.
