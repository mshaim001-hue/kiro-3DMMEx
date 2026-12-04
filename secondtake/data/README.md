# secondtake/data
`engine.palette`: the 256 colours (`r g b` per line, index = line number from 0) of the engine's palette, as dumped by
`SECONDTAKE_DUMP_PALETTE=<file>` (src/studio/secondtake_headless.cpp, `GPT::PglclrGetPalette()`) in CI run
47045264663 (workflow `bkgd-e2e`, step "Own content, source movie, engine palette dump", build `sdl-debug`, headless mode as in
the Docker image). sha256 `4ebe3cf9e024f2003226f337430b6c2393a438ccecd16d445b8f6e32cbedc02f`.
It is only a table of colour values (the same table that every `secondtake.3cn` we publish already carries as its colour
table); no bitmaps or other content from 3D Movie Maker. Index 0 is the transparent index and is never used by `art.py`.
`bkgd-e2e` fails if a fresh engine dump differs from this file.
