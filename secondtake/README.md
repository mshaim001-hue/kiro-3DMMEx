# Second Take

A director's note in plain language becomes checked scene parameters; 3DMMEx (a source port of Microsoft
3D Movie Maker, https://github.com/benstone/3DMMEx) edits the project, saves a new .3mm and renders the next take.

## Actions (spatial pack)
The model maps free text (English or Russian, any wording) onto 13 verbs: walk, approach, leave, hide, freeze, peek, hop, rise, land, turn,
shrink, grow, lie. `secondtake/verbs.py` turns them into engine ops (`move`, `wait`, `rotate`, `pull`); scene marks (heights, angles, the frame
next to the post) live in `scenes/own_column.json`. Clauses the list cannot do (running fast, colours, sounds) are dropped with a short note next to
the take; the rest of the script still applies. Example: «заяц подошёл к дереву, постоял, спрятался за дерево» becomes approach, freeze, hide.
Not supported: a second actor, real 3DMM animation clips, the camera. Muse only styles the pictures.

## The page
English and minimal: title, script box, one hint line, **Shoot**, then the engine take (retro, what 3D Movie Maker drew). **Upscale**
(enabled once a take exists) builds the modern version from that take's frames, wall picture and concept art, without a new engine
render, and shows it under the take; the Muse still becomes the poster of the modern player. API: `POST /api/take {"command"}` → `{id}`,
`GET /api/job/<id>` (`state`: running/done/not_applied/error, `message`, `files.mp4`, `upscale.state`, `files.modern_mp4`),
`POST /api/upscale {"id"}`. Shoot never waits for the modern version. `SECONDTAKE_MODERN_STILLS=3` also makes two more Muse stills.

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

## Modern take (post step)
After the engine renders the raw `take.mp4` (retro, unchanged), `secondtake/post.py` makes `take-modern.mp4`:
ffmpeg 2x Lanczos upscale, light unsharp and colour, constant 30 fps (CPU only, no GPU). The `.3mm` and the engine are not touched.
With `MODEL_API_KEY` one key frame is also restyled by Muse Image (`MUSE_IMAGE_MODEL`, default `muse-image-1.0`,
`POST /v1/images/edits`, about 10 s, $0.01) and shown as a poster. If ffmpeg or the Image API fails, the job still succeeds
with what exists; the UI shows `modern: ffmpeg only` or `modern: unavailable`. `SECONDTAKE_MODERN_IMAGE=0` skips Image.
In the page the result has two players: «Дубль» (retro) and «Современный»; the ZIP also contains `take-modern.mp4` and the poster.
API: `job.files.mp4` (raw), `job.files.modern_mp4`, `job.files.poster`, `job.modern.status`.
One image request per take, nothing else is sent to Meta (no video).

## Your own names and concept art (stage 2)
Names outside the scene catalogue are not refused: «заяц» takes the cube slot, «пень»/«дерево» as a 'behind' object takes (the demo word for the column is «столб», an alias of it) the column
slot (only occlusion-verified obstacles). The page shows «Как поняли» (`job.understood`). Only moves outside the vocabulary
(jumps, camera, colour...) are refused. When names were remapped and a key is set, Muse Image makes two concept pictures in
parallel with the render (`job.files.concept_bg`, `concept_actor`, `job.assets.status = degraded`: **not inserted into the engine**,
see `.kiro/decisions/005` item 16) and they anchor the poster.
The background picture also goes **into the engine**: it is scaled to 544x306, mapped to the engine palette (`data/engine.palette`) and
painted onto the wall of a job-private `secondtake.3cn` (the column, its depth map and the camera are unchanged, so the cube still
goes behind it). The actor picture is also put **into the engine**: its plain background is cut away and the character stands in the scene as a flat sprite facing the camera (`SECONDTAKE_ACTOR_SHAPE=billboard`, palette index 0 = transparent; the column still hides it). If the cut-out fails, the picture becomes the texture of the cube (`SECONDTAKE_ACTOR_BMP`), then the flat content.
`assets.status`: `in_engine` = wall and actor both in the engine; `partial` = only one of them; `degraded` = pictures only beside
the take; `skipped` = none. On any error the flat procedural wall is used. This needs an image built from this branch (engine change). `SECONDTAKE_ASSETS=0` turns that off, `=always` makes them for any script.
At most 3 Image requests per take (2 concept + 1 poster, about $0.03).

Modern view: when the wall picture is in the engine, `take-modern.mp4` is a composite: the clean picture the wall was made from (no 256-colour palette, no dither) is the backdrop, and what the engine drew in front of the wall (column, actor) is put over it at 4x smooth scale; motion and occlusion are the engine's. Otherwise it is a plain ffmpeg upscale. The retro MP4 is what the engine drew. The «Современный» player and the three stills are post-processing (ffmpeg grade of the whole take
plus three key frames redrawn by Muse Image from the concept art); they are not engine frames and the page says so.

## Public demo through a tunnel (Mac)
See `deploy/MAC.md`. Short version: `git pull; bash secondtake/deploy/recover.sh` (pulls the pinned image `v0.12.0`;
**do not use `--build` on the campus network: apt fails with Hash Sum mismatch**; it asks once for the GHCR token, the Meta key and the Cloudflare tunnel token, hidden input), then write the public URL into `deploy/public-url.txt`.
No domain: `bash secondtake/deploy/recover.sh --quick-tunnel` starts a cloudflared Quick Tunnel and prints a temporary `https://….trycloudflare.com` address (no token needed).
One render at a time (a second visitor sees «движок занят»). Not run on a Mac yet; CI covers the image and the engine.

## Tests
    python3 -m pytest -q secondtake/tests

## Opening a downloaded project
See README.txt inside the ZIP: copy secondtake.3cn to "Microsoft Kids/EXPANSIONS/", then open take.3mm.
