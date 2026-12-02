# Second Take

A director's note in plain language becomes checked scene parameters; 3DMMEx (a source port of Microsoft
3D Movie Maker, https://github.com/benstone/3DMMEx) edits the project, saves a new .3mm and renders the next take.

## Text model (Meta Muse, no local LLM)
The script/note is parsed by Meta's Chat Completions API (OpenAI-compatible). Ollama is no longer used.
| Variable | Required | Default |
|---|---|---|
| `MODEL_API_KEY` | yes | none; without it a take fails with an explicit error |
| `MODEL_API_BASE` | no | `https://api.meta.ai/v1` |
| `MUSE_MODEL` | no | `muse-ember-1.0` |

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
No Ollama or local model anywhere in the image or the deploy scripts. `deploy/recover.sh` asks for the key once
(hidden input) and keeps it in `~/.secondtake/model-api-key` (mode 600, outside the repository).
CI:
- `demo-e2e` calls the real Meta API and needs the Actions secret `MODEL_API_KEY`
  (GitHub → Settings → Secrets and variables → Actions → New repository secret). A person adds it in the GitHub UI;
  the value is never written to the repository, logs or reports. Without it `demo-e2e` fails with "MODEL_API_KEY is not set"
  and the T11 demo (Mac + tunnel) cannot take a real script either.
- `chain-e2e` (op chains on the real engine) and `image-build` (Docker image, dummy key) need no secret and no network to Meta.

## Live check of the Meta API (optional, one request)
    python3 scripts/secondtake-live-smoke.py        # reads MODEL_API_KEY from the environment or ./.env
Prints status, model name and the parsed beats only. If it fails with `CERTIFICATE_VERIFY_FAILED`, your Python has no
CA bundle (python.org builds on macOS: run "Install Certificates.command", or use Homebrew's python3). Docker is not affected.

## Tests
    python3 -m pytest -q secondtake/tests

## Opening a downloaded project
See README.txt inside the ZIP: copy secondtake.3cn to "Microsoft Kids/EXPANSIONS/", then open take.3mm.
