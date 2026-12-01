# Second Take

A director's note in plain language becomes checked scene parameters; 3DMMEx (a source port of Microsoft
3D Movie Maker, https://github.com/benstone/3DMMEx) edits the project, saves a new .3mm and renders the next take.

## Run the demo (Docker, CPU only)
    docker build -f secondtake/deploy/Dockerfile -t secondtake .
    docker run --rm -p 7860:7860 secondtake      # http://localhost:7860

The image builds 3DMMEx, our own scene content (src/studio/secondtake_content.cpp) and the source movie,
pulls the local model (Ollama, qwen2.5:7b, Apache-2.0) and keeps only the engine files the pipeline opens
(secondtake/deploy/bootstrap.sh). No Microsoft sample movies or scene content, no Microsoft core fonts.

## Tests
    python3 -m pytest -q secondtake/tests

## Opening a downloaded project
See README.txt inside the ZIP: copy secondtake.3cn to "Microsoft Kids/EXPANSIONS/", then open take.3mm.
