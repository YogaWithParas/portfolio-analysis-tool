# Dockerfile -- BUILD_BACKLOG.md ticket 6.12.
#
# BUILD_BACKLOG.md ticket 6.12 (read directly this session), verbatim:
# "Dockerfile; `debug=False`; **no import-time network I/O**; `/health`" --
# acceptance criterion "Container starts clean; no fetch on import."
#
# TECH_SPEC.md §11 "Deployment" (read directly this session):
#   "Single container. Free-tier PaaS. No database, no queue, no worker."
#   "Dockerfile, multi-stage, non-root user."
#   "Uvicorn behind the platform's proxy. debug=False. No import-time
#   network I/O -- V1 called load_initial_data() at module import,
#   outside any __main__ guard, causing a double fetch on every start
#   under the Dash reloader."
#   "Configuration via environment variables with sane defaults; secrets
#   none required."
#   "/health for the platform's check."
#
# `api/app.py`'s own module docstring, section "Ticket 6.12", covers the
# `debug=False` / `/health` / no-import-time-network-I/O half of this
# ticket -- this file is the other half: the container itself.
#
# --- Why two stages -------------------------------------------------------
#
# Stage 1 ("builder") resolves and installs every dependency declared in
# `pyproject.toml`'s own `[project] dependencies` list -- the single
# source of truth for versions; nothing here duplicates that list into a
# separate, potentially drifting `requirements.txt` -- into an isolated
# virtual environment. Stage 2 ("runtime") copies only that already-built
# virtual environment plus the actual application source tree into a
# fresh, minimal base image; pip's build cache, wheel cache, and anything
# the resolver needed transiently never reach the final image.
#
# --- Why the application source is copied again in stage 2, not served
# purely from the `pip install .`-installed copy ---------------------------
#
# `pyproject.toml`'s own `[tool.setuptools.packages.find]` (read directly
# this session) discovers Python *packages* only -- directories
# containing `__init__.py`. `fixtures/`, `config/` and `web/` are plain
# directories holding CSV/YAML/HTML/CSS data files, not Python packages
# (confirmed this session: none of them contain an `__init__.py`), so a
# `pip install .`-installed copy of `portfolio_decision_engine` in
# site-packages would be missing every fixture, mandate config, template
# and stylesheet the running application actually reads from local disk
# at request time -- see `api/app.py`'s own `FIXTURES_DIR`/
# `TEMPLATES_DIR`/`STATIC_DIR`, each resolved as a sibling directory of
# the installed package, not as packaged resource data. Stage 2 therefore
# copies the complete `portfolio_decision_engine/` source tree verbatim
# and puts it ahead of the (dependency-complete but data-incomplete)
# installed copy on `sys.path` via `PYTHONPATH=/app`, so the application
# actually served always has every data file it needs, while every
# dependency is still installed correctly, once, from the one real
# `pyproject.toml`.

# ---- Stage 1: builder ----
FROM python:3.12-slim AS builder

WORKDIR /build

# `pyproject.toml`'s own `readme = "README.md"` makes setuptools read
# this file during the build below; `portfolio_decision_engine` is
# copied in full so pip can genuinely resolve/install `[project]
# dependencies` (this ticket's own copy in stage 2 also needs the real
# source tree -- see comment above -- but the copy here only needs to
# exist long enough for `pip install .` to succeed).
COPY pyproject.toml README.md ./
COPY portfolio_decision_engine ./portfolio_decision_engine

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:${PATH}"

RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir .

# ---- Stage 2: runtime ----
FROM python:3.12-slim AS runtime

# TECH_SPEC.md §11: "Dockerfile, multi-stage, non-root user." A
# dedicated system user/group, no login shell -- the application process
# never runs as root.
RUN groupadd --system appgroup \
    && useradd --system --gid appgroup --create-home --shell /usr/sbin/nologin appuser

WORKDIR /app

COPY --from=builder /opt/venv /opt/venv
COPY --chown=appuser:appgroup portfolio_decision_engine ./portfolio_decision_engine

# TECH_SPEC.md §11: "Configuration via environment variables with sane
# defaults; secrets none required." `PORT` is the one runtime knob this
# container genuinely needs: most free-tier PaaS platforms (Render,
# Railway, Heroku-style buildpacks) inject their own `$PORT` at runtime
# and expect the process to bind to it; `8000` is the sane default for
# running this image directly (e.g. `docker run -p 8000:8000 ...`) with
# no platform-injected override. No other environment variable exists in
# this codebase yet (confirmed this session: no `os.environ`/`os.getenv`
# call anywhere under `portfolio_decision_engine/`), so none is invented
# here beyond this one genuinely necessary knob.
ENV PATH="/opt/venv/bin:${PATH}" \
    PYTHONPATH="/app" \
    PYTHONUNBUFFERED="1" \
    PYTHONDONTWRITEBYTECODE="1" \
    PORT="8000"

RUN chown -R appuser:appgroup /app

USER appuser

EXPOSE 8000

# TECH_SPEC.md §11: "Uvicorn behind the platform's proxy. debug=False."
# `api/app.py`'s own `FastAPI(..., debug=False)` (see that module's
# docstring, "Ticket 6.12") sets the application-level flag explicitly;
# no `--reload` here either -- V1's own defect named in that same
# TECH_SPEC.md sentence was `load_initial_data()` called at bare
# module-import time, causing a double fetch on every start under the
# Dash reloader (repaired here by never invoking `--reload`, and in
# `api/app.py` by never calling a fetch at module import at all -- see
# `tests/test_no_import_time_network_io.py`). `$PORT` is read from the
# environment at container start (`sh -c` so the shell expands it), with
# the sane default set above.
CMD ["sh", "-c", "exec uvicorn portfolio_decision_engine.api.app:app --host 0.0.0.0 --port ${PORT}"]
