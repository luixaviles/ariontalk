# @ariontalk/token-server

## 0.4.1

### Patch Changes

- Upgrade Gemini Live default model to `gemini-4-live` and switch the Live API transport and token minting to `v1beta` (bumps `@google/genai` to `^2.15.0` in `@ariontalk/token-server`).

## 0.4.0

## 0.3.0

### Minor Changes

- Migrate to `gemini-3.1-flash-live-preview`. Drop `Behavior.NON_BLOCKING` from tool config, add `thinkingConfig.thinkingLevel = LOW`. Bumps `@google/genai` to `^1.50.1`.

## 0.2.0

### Minor Changes

- - Version aligned with the rest of the `@ariontalk` package set. Not published to npm (`private: true`); this bump is visible only to repo contributors.
  - App and entry-point split: `src/app.ts` contains the Hono app for testability; `src/index.ts` is the server entry point.
  - Voice assistant system prompt moved to `src/prompts/voice-assistant.md`.
