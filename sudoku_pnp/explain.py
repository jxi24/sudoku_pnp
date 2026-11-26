EXPLANATION = """\
CHECKING AN ANSWER IS EASY. FINDING ONE IS HARD.

The solver: a very patient pencil
  The solver goes square by square. In each blank square it pencils in the
  smallest number that doesn't clash with its row, column or box, and moves on.
  Sometimes it reaches a square where nothing fits. That means an earlier guess
  was wrong, so it erases and goes back to try the next number there. This is
  "depth-first search with backtracking": dive as deep as you can, and retreat
  when you hit a wall. A 9x9 grid with 40 blanks has up to 9^40 ways to fill it
  in. The solver stops as soon as something clashes, so it doesn't try them all,
  but every extra blank square can multiply the work.

A smarter solver
  The "smart" solver reasons like a person first: if a square has only one
  possible number, fill it in; if a number has only one possible spot in a
  row, column or box, put it there. Only when logic runs out does it guess,
  in the square with the fewest options and the most trouble around it, and
  if it racks up too many dead ends it wipes its guesses and starts over,
  choosing differently. It beats the naive solver by factors of thousands
  to millions, and solves 49x49 grids in a fraction of a millisecond when
  30% of squares are blank.

  But try `sudoku-pnp sweep --size 25`. With few blanks, logic does all the
  work. With lots of blanks, there are so many answers it soon stumbles onto
  one. In between, around 50-60% blank, the puzzle is just constrained enough
  to be brutally hard: about 20,000 times slower than the easy end at 25x25,
  and beyond a minute at 36x36 and 49x49. Cleverness pushed the wall back;
  it didn't remove it.

The checker: one quick pass
  The checker reads the grid once, square by square, keeping a running tally of
  which numbers each row, column and box has already had. If a number is already
  in its row's, column's or box's tally, the grid is wrong. A 9x9 grid is always
  81 looks. Double the side of the grid and the work goes up about four times.

P and NP, in plain words
  P is the club of problems a computer can SOLVE quickly: the work grows
  politely as the problem gets bigger, like the checker.
  NP is the club of problems where a proposed answer can be CHECKED quickly.
  Sudoku is in NP. On bigger and bigger grids it is "NP-complete", one of the
  hardest problems in NP: a truly fast Sudoku solver could be turned into a
  fast solver for every other NP problem too.

  The question: if an answer is always easy to check, is it always easy to
  find? Is P the same as NP? Nobody knows. It was formally posed in 1971, and
  the Clay Mathematics Institute has offered $1,000,000 for a proof either way
  since 2000. Most experts suspect the answer is no.

Why anyone cares
  Route planning, scheduling, packing and circuit design all have this "easy to
  check, hard to find" shape, and much of online security relies on puzzles that
  are easy to verify but believed hard to crack. If P = NP with a practical
  method, many of those locks could in principle be picked quickly.

C++ versus Python (and naive versus smart)
  The C++ backend runs the exact same steps as the Python one, just many times
  faster. Run `sudoku-pnp bench --backend both` and look at the chart: the
  faster computer shifts the solving curve down, but it bends up just as
  steeply. A faster machine buys you a slightly bigger puzzle, not an escape
  from the explosion. Better ideas (the smart solver) do the same thing on
  a bigger scale. P vs NP asks whether ANY idea could flatten the curve for
  every puzzle, the way the checker's curve is flat.

A fair warning
  Real Sudoku apps use much cleverer tricks than this solver and handle everyday
  9x9 puzzles instantly. But nobody has found a method guaranteed to stay fast on
  every puzzle as the grid keeps growing, and nobody has proved one can't exist.
"""
