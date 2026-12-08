# Deploying Verity without Next.js or Vercel

Verity is a Python API (FastAPI) that also serves the built React viewer, plus a database. It needs no Node at runtime.

## What runs where

| Part | Needs |
| --- | --- |
| API and viewer | the image built by `Dockerfile` (Python 3.12, the viewer is built in a first stage) |
| Database | SQLite file by default; PostgreSQL through `DATABASE_URL` (migrations run automatically at start) |
| Run files | a persistent volume mounted at `/data` (`/data/runs` holds every investigation, uploads and logs) |
| Model stages | `DEEPSEEK_API_KEY` and `MOONSHOT_API_KEY` in the environment |
| Voice (optional) | `STT_API_KEY` (and `STT_BASE_URL`, `STT_MODEL`); without it the browser's recognition or typing is used |
| Code execution (optional) | a Docker daemon: see the limit below |

## Docker Compose (any machine with Docker)

```bash
export VERITY_TOKEN=$(openssl rand -hex 24)      # required: the server refuses to listen publicly without a token
export POSTGRES_PASSWORD=$(openssl rand -hex 16)
export DEEPSEEK_API_KEY=... MOONSHOT_API_KEY=...  # optional until you want model stages
docker compose up --build
```

Open http://localhost:8000 and enter the token when asked (the viewer keeps it in the browser only). Check `/api/health`
(no token needed): it reports whether model keys, speech to text and the code sandbox are available.

## A VPS, Coolify or Render with a Dockerfile

Point the platform at this repository's `Dockerfile`, set the environment variables above, attach a volume at `/data` and
(optionally) a PostgreSQL database whose URL goes into `DATABASE_URL` as `postgresql+psycopg://...`. The container listens on
port 8000. Put it behind HTTPS (the platform's proxy); the access token is sent in a header and in event-stream URLs.

## Railway

Same as above: deploy from the Dockerfile, add the PostgreSQL plugin and set `DATABASE_URL` to its connection string with the
`postgresql+psycopg://` scheme, add a volume at `/data`, set `VERITY_TOKEN` and the keys.

## The code sandbox is not available on managed platforms

Supplied code runs only inside a separate Docker container (no network, read-only root file system, dropped capabilities).
That needs a Docker daemon. Managed platforms do not provide one inside a container, and the image does not contain the Docker
client, so there **supplied code is reported as "could not be executed in the review environment"**: static review of the code
still runs, and nothing is executed on the server. For full code reproduction run Verity on a machine you control with Docker,
build the sandbox image once with `sei build-sandbox`, and run `sei serve` on the host (or mount the Docker socket into the
container yourself, knowing that this gives the container control of the host's Docker).

## Operations

- Back up the `/data` volume (the run files are the source of truth) and the PostgreSQL database (a mirror that `sei rebuild-db`
  can recreate from the files).
- `sei serve` refuses a non-local `--host` without `VERITY_TOKEN` (use `--no-auth` only on a trusted network).
- After a restart, runs that were still going are shown as interrupted and can be resumed from the viewer or with
  `POST /api/runs/{id}/resume`; model answers come from the cache, so no tokens are spent again.
