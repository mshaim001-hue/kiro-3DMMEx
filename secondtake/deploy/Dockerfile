# Second Take public demo image. Build from the repository root:
#   docker build -f secondtake/deploy/Dockerfile -t secondtake .
# Stage 1 builds 3DMMEx, our own content and the source movie, and records (strace) which engine files the
# full pipeline actually opens. Stage 2 contains only those files: no Microsoft sample movies or scene
# content (bkgds/tmpls/...), no Microsoft core fonts.
FROM ubuntu:24.04 AS build
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends g++ cmake ninja-build git ca-certificates \
      libsdl2-dev libsdl2-ttf-dev libgstreamer1.0-dev libgstreamer-plugins-base1.0-dev libgtk-3-dev \
      libfontconfig-dev xvfb xauth fonts-dejavu-core ffmpeg python3 && rm -rf /var/lib/apt/lists/*
WORKDIR /src
COPY . .
RUN cmake --preset sdl-debug && cmake --build build/sdl-debug --target install
RUN secondtake/deploy/bootstrap.sh /src/dist/sdl-debug /opt/st

FROM ubuntu:24.04
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends libsdl2-2.0-0 libsdl2-ttf-2.0-0 \
      libgstreamer1.0-0 libgstreamer-plugins-base1.0-0 libgtk-3-0t64 libfontconfig1 xvfb xauth ffmpeg \
      python3 fonts-dejavu-core ca-certificates curl zstd \
      libsndfile1 libsamplerate0 libpulse0 libasound2t64 libunwind8 libdw1t64 libmp3lame0 libmpg123-0t64 \
      libopus0 libvorbisenc2 libflac12t64 libxss1 libdecor-0-0 && rm -rf /var/lib/apt/lists/*
# CPU-only: drop the GPU runtimes the installer adds (several GB)
RUN curl -fsSL https://ollama.com/install.sh | sh && \
    find / -xdev -type d \( -name 'cuda_v*' -o -name 'rocm*' -o -name 'vulkan' \) -path '*ollama*' -prune -exec rm -rf {} + ; \
    du -sh /usr/local/lib/ollama 2>/dev/null || true
ARG LLM_MODEL=qwen2.5:3b
ENV SECONDTAKE_LLM_MODEL=${LLM_MODEL} OLLAMA_MODELS=/opt/ollama
RUN (ollama serve >/tmp/ollama.log 2>&1 &) && sleep 5 && ollama pull ${LLM_MODEL} && mkdir -p /licenses && \
    ollama show --license ${LLM_MODEL} > /licenses/model-${LLM_MODEL}-LICENSE.txt && \
    curl -fsSL https://raw.githubusercontent.com/ollama/ollama/main/LICENSE -o /licenses/ollama-LICENSE.txt
COPY --from=build /opt/st /opt/st
COPY LICENSE /licenses/3DMMEx-LICENSE.txt
COPY THIRD_PARTY_LICENSES.txt /licenses/3DMMEx-THIRD_PARTY_LICENSES.txt
LABEL org.opencontainers.image.source=https://github.com/mshaim001-hue/kiro-3DMMEx \
      org.opencontainers.image.description="Second Take demo (3DMMEx engine + local LLM)"
RUN if ldd /opt/st/dist/3dmovie | grep "not found"; then echo "missing shared libraries"; exit 1; fi
WORKDIR /app
COPY scripts/secondtake-take.sh scripts/
COPY secondtake secondtake
ENV SECONDTAKE_EXE=/opt/st/dist/3dmovie SECONDTAKE_SOURCE=/opt/st/front.3mm \
    SECONDTAKE_CONTENT=/opt/st/dist/Microsoft\ Kids/EXPANSIONS/secondtake.3cn \
    SECONDTAKE_WORK=/tmp/st-work SECONDTAKE_FONT_FALLBACK=1 SECONDTAKE_HEADLESS=1 PORT=7860 HOME=/tmp
EXPOSE 7860
HEALTHCHECK --interval=15s --timeout=5s --start-period=180s --retries=3 CMD curl -fsS http://localhost:7860/healthz || exit 1
CMD ["/app/secondtake/deploy/start.sh"]
