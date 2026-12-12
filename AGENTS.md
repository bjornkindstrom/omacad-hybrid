# Omacad Hybrid: agent rules

Read `omacad.md` first: rules, code map, how to test, and the recent diary. Older fixes are in `SOLUTIONS_LOG.md`;
search it (grep), never read it whole. `docs/HYBRID.md` covers the Python/Rust boundary.

- Work only here; never edit the sibling `omacad` or `omacad-rs` checkouts. Keep the NumPy fallback and parity tests.
- Test narrowly: the feature's test file, then `.venv/bin/python tools/pick_tests.py` before a commit. GUI tests run
  headless (offscreen or xvfb), never on the user's screen.
- Stage only the files you changed; never untracked `.omacad`/`.step`/`.stl`/`video/` files. Never push, build or
  publish unless asked.
