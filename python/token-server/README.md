# ArionTalk Token Server (Python / FastAPI)

Lightweight async **FastAPI** server that mints single-use, short-lived ephemeral tokens for Gemini Live sessions. It is a 1:1 drop-in alternative to [`packages/token-server`](../../packages/token-server) (Node.js / Hono), keeping your `GEMINI_API_KEY` on the server so it never reaches the browser.

## Prerequisites

- **Python 3.11+**
- [`uv`](https://docs.astral.sh/uv/) (recommended) or standard `pip` + `venv`

## Quick Start

```bash
cd python/token-server
cp .env.example .env
# Edit .env and set GEMINI_API_KEY=your-api-key-here
```

### Run with `uv`

```bash
uv sync
uv run ariontalk-token-server
```

### Run with `pip`

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
ariontalk-token-server
```

The server listens on `http://localhost:3001` by default.

## Connect the Widget

Point `<ariontalk-widget>` at `/api/token` — no frontend changes required:

```html
<ariontalk-widget
  engine="gemini"
  token-server="http://localhost:3001/api/token"
  interactive-highlights
></ariontalk-widget>
<script
  type="module"
  src="https://cdn.jsdelivr.net/npm/@ariontalk/widget@latest/dist/ariontalk.js"
  async
></script>
```

## Environment Variables

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `GEMINI_API_KEY` | Yes | — | Google AI API key used to mint ephemeral tokens. |
| `GEMINI_LIVE_MODEL` | No | `gemini-4-live` | Default Gemini Live model identifier. |
| `PORT` | No | `3001` | HTTP listen port. |
| `HOST` | No | `0.0.0.0` | HTTP bind host. |
| `CORS_ORIGIN` | No | `*` | Comma-separated allowed CORS origin(s), e.g. `https://example.com`. |

## Docker

`python/token-server` is self-contained and builds directly from its own directory:

```bash
docker build -t ariontalk-token-server python/token-server
docker run --rm -p 3001:3001 -e GEMINI_API_KEY=your-api-key-here ariontalk-token-server
```

## Development & Tests

```bash
cd python/token-server
uv run ruff check
uv run pytest
```
