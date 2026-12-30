# ArionTalk — Python Components

Python services and integrations for [ArionTalk](../README.md), kept outside the TypeScript `pnpm` workspace so Python contributors only need **Python 3.11+** (`uv` or `pip`) with no Node.js install required.

## Available Packages

| Path | Description |
|------|-------------|
| [`token-server/`](./token-server) | Async FastAPI ephemeral token server for the Gemini Live cloud engine (1:1 drop-in alternative to [`packages/token-server`](../packages/token-server)). |
