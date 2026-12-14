# uv, not pip: the lock file is what makes a rebuild on the day produce the
# same agent that was rehearsed with.
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.9.9 /uv /usr/local/bin/uv

WORKDIR /app

# Dependencies before source, so editing the agent does not reinstall them.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY *.py ./

# CrewAI writes memory and telemetry state under $HOME on import. Without a
# writable one the container dies on startup with
# PermissionError: '/.local' — before any of the agent's own code runs.
RUN mkdir -p /home/app/.local && chown -R 1000:1000 /home/app

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    HOME=/home/app \
    CREWAI_STORAGE_DIR=/home/app/.crewai
# Unbuffered because the demo reads these logs live: Python buffers stdout
# when it is a pipe, and kubectl logs is a pipe. Without this the tool lines
# arrive in a burst after the run, which is the wrong story entirely.

# A kill is the demo, so make it fast and complete: no shell between the
# signal and the process, and no root in a public image.
USER 1000:1000
EXPOSE 5001 8081
CMD ["python", "app.py"]
