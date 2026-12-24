FROM python:3.13-slim

WORKDIR /app
ENV FASTEMBED_CACHE_PATH=/app/.cache/models PYTHONUNBUFFERED=1

COPY pyproject.toml README.md LICENSE ./
COPY src src
RUN pip install --no-cache-dir ".[server]"

# Bake in the dataset, embedding model and index so the container starts offline.
RUN useradd --create-home app && chown app /app
USER app
RUN veriquant data && veriquant index

EXPOSE 8000
CMD ["sh", "-c", "veriquant load && exec veriquant serve --host 0.0.0.0"]
