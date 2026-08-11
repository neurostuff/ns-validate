# The chat backend, and anything else in this repo that needs to run on the server.
# Deliberately thin: the layer is standard library plus PyYAML and the OpenAI client.

FROM python:3.12-slim

WORKDIR /srv

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# The submodule comes along because `record.py` reads the extraction schema and the
# priority inventory out of it. Build with `docker compose build` from `deploy/`,
# whose context is the repo root, after `git submodule update --init`.
COPY . .

# The chat serves the paper texts read-only from a mount, not from the image: they
# are bulk source material and change independently of the code.
CMD ["python", "ls.py", "chat", "--port", "9090", "--files-root", "/srv/files"]
