# Second Take

A director's note in plain language becomes checked scene parameters; 3DMMEx (a source port of Microsoft
3D Movie Maker, https://github.com/benstone/3DMMEx) edits the project, saves a new .3mm and renders the next take.

## Text model (Meta Muse, no local LLM)
The script/note is parsed by Meta's Chat Completions API (OpenAI-compatible). Ollama is no longer used.
| Variable | Required | Default |
|---|---|---|
| `MODEL_API_KEY` | yes | none; without it a take fails with an explicit error |
| `MODEL_API_BASE` | no | `https://api.meta.ai/v1` |
| `MUSE_MODEL` | no | `muse-spark-1.3` |

Copy `.env.example` to `.env`, put your key there (`.env` is git-ignored; never commit it).

## Run the demo (Docker, CPU only)
    cp .env.example .env && $EDITOR .env
    set -a; . ./.env; set +a
    secondtake/deploy/up.sh 8080                 # builds the image, passes MODEL_API_KEY by name; http://127.0.0.1:8080
or by hand:

    docker build -f secondtake/deploy/Dockerfile -t secondtake .
    docker run --rm -p 7860:7860 -e MODEL_API_KEY secondtake      # http://localhost:7860

The image builds 3DMMEx, our own scene content (src/studio/secondtake_content.cpp) and the source movie
and keeps only the engine files the pipeline opens (secondtake/deploy/bootstrap.sh).
No Microsoft sample movies or scene content, no Microsoft core fonts.
Known leftover: `deploy/Dockerfile`, `make-usb.sh` and `recover.sh` still contain the old Ollama steps
(unused by the entrypoint; cleanup is task T4 in `.kiro/specs/script-to-film/tasks.md`).

## Tests
    python3 -m pytest -q secondtake/tests

## Opening a downloaded project
See README.txt inside the ZIP: copy secondtake.3cn to "Microsoft Kids/EXPANSIONS/", then open take.3mm.
