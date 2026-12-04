# Second Take
Pick up to three actions with timing, shoot the take in the real 3D Movie Maker engine (3DMMEx, a source port of Microsoft
3D Movie Maker, https://github.com/benstone/3DMMEx), then Render it as a Pixar-style film with Meta Muse Image.
## How it works
1. **Build** (the page). The scene is a fixed playground: one hare and one post. Up to 3 beats, in time order. Each beat is the hare, a
   verb and 1 to 5 seconds.
2. **Shoot.** The engine edits its own project (`secondtake/verbs.py` turns the verbs into engine ops), saves a new `.3mm`, reopens it and
   renders the take: 45 frames, 6 fps, 7.5 s, shown in the retro player. Time that does not fit in the take is trimmed, with one quiet line
   under the player.
3. **Render.** Restyles the finished take as Pixar-style 3D animation. No new engine run.
## Verbs
walk, approach, leave, hide, freeze, peek, hop, rise, land, turn, shrink, grow, lie. Seconds means how long the beat lasts on screen:
walk and leave keep walking; hide, freeze and peek stay put; hop makes 1 to 3 hops on the spot (and stands for the rest); approach, rise,
land, turn, shrink, grow and lie do it, then hold. A verb that cannot happen (peek when not hidden, land when not lifted) is skipped with a
short note. Scene marks (heights, angles, the frame next to the post) are in `scenes/own_column.json`.
Not supported: a second actor, the camera, real 3DMM animation clips.
## Render (Pixar restyle)
The engine frames of the take are the reference. Every 2nd frame is restyled by Muse Image (`POST /v1/images/edits`), so a 45-frame take
makes 23 calls (first and last frame always included). Each call is given:
1. the current engine frame (pose, staging, occlusion),
2. the previous restyled frame (same character design, materials and light; the first key anchors everything),
3. the concept art of the hare and the wall.

After the first key, four lanes of consecutive keys run in parallel; inside a lane every key sees the one before it. A failed key is
tried twice, then holds the nearest restyled one; fewer than two restyled keys is an error. ffmpeg holds each restyled still until the next
key and cuts (no cross-fade, so the hare is never doubled), 6 fps held to 30 fps, 1280x720, same length as the take. The poster is the middle
still. One Render at a time. Rendering takes a few minutes; the page shows "Rendering… n of 23".

| Variable | Default | Meaning |
|---|---|---|
| `SECONDTAKE_RENDER_MAX_CALLS` | `23` | Muse Image calls per Render, 2 to 30. 12 = every 4th frame (cheaper, steppier); 23 = every 2nd frame |
| `MUSE_IMAGE_MODEL` | `muse-image-1.0` | image model |

## The page
Brand, one line, the beat builder, **Shoot**, one status line, the engine player (with a quiet download), **Render** (enabled once a take
exists), and the Pixar player (with a download). English only. Fonts are served by the app itself (`/fonts/`).
API used by the page: `POST /api/take {"beats":[{"verb","duration_s"}]}` returns `{id}`; `GET /api/job/<id>` (`state`:
running/done/not_applied/error, `message`, `note`, `files.mp4`, `pixar.state`/`pixar.message`, `files.modern_mp4`, `files.poster`);
`POST /api/render {"id"}`.
## Wall and hare
The wall picture and the hare are made once by Muse Image (stored in the work directory and reused for every take). The wall goes into the
engine: scaled to 544x306 and mapped to the engine palette (`data/engine.palette`) on a job-private `secondtake.3cn`; the post, its depth map
and the camera are unchanged, so the hare still goes behind the post. The hare is a flat sprite facing the camera. If a picture cannot be
made, the take falls back to the flat procedural content and still shoots.
## Keys
| Variable | Required | Default |
|---|---|---|
| `MODEL_API_KEY` | yes (wall, hare, Render) | none; without it Shoot still works with the flat scene and Render says why it cannot run |
| `MODEL_API_BASE` | no | `https://api.meta.ai/v1` |

Copy `.env.example` to `.env`, put your key there (`.env` is git-ignored; never commit it).
## Run the demo (Docker, CPU only)
    cp .env.example .env && $EDITOR .env
    set -a; . ./.env; set +a
    secondtake/deploy/up.sh 8080                 # builds the image, passes MODEL_API_KEY by name; http://127.0.0.1:8080
or by hand:
    docker build -f secondtake/deploy/Dockerfile -t secondtake .
    docker run --rm -p 7860:7860 -e MODEL_API_KEY secondtake      # http://localhost:7860
The image builds 3DMMEx, our own scene content (src/studio/secondtake_content.cpp) and the source movie and keeps only the engine files the
pipeline opens (secondtake/deploy/bootstrap.sh). No Microsoft sample movies or scene content, no Microsoft core fonts.
`deploy/recover.sh` asks for the key once (hidden input) and keeps it in `~/.secondtake/model-api-key` (mode 600, outside the repository).
## Public demo through a tunnel (Mac)
See `deploy/MAC.md`. Short version: `git pull; bash secondtake/deploy/recover.sh` (pulls the pinned image `v0.13.0` from `deploy/image.lock`;
**do not use `--build` on the campus network: apt fails with Hash Sum mismatch**; it asks once for the GHCR token, the Meta key and the
Cloudflare tunnel token, hidden input), then write the public URL into `deploy/public-url.txt`.
No domain: `bash secondtake/deploy/recover.sh --quick-tunnel` starts a cloudflared Quick Tunnel and prints a temporary
`https://….trycloudflare.com` address (no token needed). One take at a time (a second visitor is told the engine is busy).
## CI
- `demo-e2e` runs the real engine and the real Meta API (Actions secret `MODEL_API_KEY`, added by a person in GitHub → Settings → Secrets;
  the value is never written to the repository, logs or reports). A note that starts with `{` is sent as the beats request and then
  Rendered, e.g. `{"beats":[{"verb":"hop","duration_s":2},{"verb":"approach","duration_s":2},{"verb":"hide","duration_s":3}]}`.
- `chain-e2e` (op chains on the real engine), `bkgd-e2e` and `image-build` need no secret.
## Tests
    python3 -m pytest -q secondtake/tests
## Opening a downloaded project
See README.txt inside the ZIP: copy secondtake.3cn to "Microsoft Kids/EXPANSIONS/", then open take.3mm. The ZIP also holds the Pixar video
and its poster once Render has run.
