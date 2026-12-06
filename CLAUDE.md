# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

Yomikae translates raw Japanese manga (and, as a preview, Korean webtoons) into English in place while reading in Chrome. Two parts: a Chrome MV3 extension (`extension/`, TypeScript) and a local Python server (`server/`, FastAPI on `127.0.0.1:7878`) that detects, OCRs, translates, inpaints and letters each page.

## Commands

Server, from `server/` (venv made by `uv sync --locked --python 3.12 --extra gpu --extra test`, or `--extra cpu`; the two extras conflict):

```sh
CUDA_VISIBLE_DEVICES= PYTHONPATH=$PWD .venv/bin/python -m pytest -q                 # full suite, on the CPU
CUDA_VISIBLE_DEVICES= PYTHONPATH=$PWD .venv/bin/python -m pytest -q -m "not models" # what CI runs
CUDA_VISIBLE_DEVICES= PYTHONPATH=$PWD .venv/bin/python -m pytest -q tests/test_typeset.py::test_name
pipx run ruff==0.17.2 check server                                                  # lint, from repo root (rules in server/pyproject.toml)
.venv/bin/uvicorn yomikae.app:app --host 127.0.0.1 --port 7878                       # run; YOMIKAE_TRANSLATOR=claude|codex|openai|fake
```

- `CUDA_VISIBLE_DEVICES=` keeps tests on the CPU so they can run next to a live server and LLM. `PYTHONPATH=$PWD` makes a shared venv import this checkout (matters in worktrees).
- Tests marked `models` need `server/models/` (gitignored, see README Install) and the manga-ocr weights; they are slow (~40 min on CI hardware) and CI skips them. Tests build synthetic pages with `tools/make_test_page.py` and use the `fake` translator.
- After changing a dependency in `pyproject.toml`, run `uv lock` and commit `uv.lock`.
- All server configuration is `YOMIKAE_*` env vars, documented in `server/README.md`.

Extension, from `extension/`:

```sh
pnpm test        # node:test over test/, adapters/ and any local adapters (tools/test.mjs)
pnpm typecheck
pnpm build       # esbuild -> dist/, load unpacked in chrome://extensions
pnpm mock        # mock server on :7878 that stands in for the real one
node --experimental-strip-types --no-warnings --test test/works.test.ts   # one test file
```

Browser end-to-end tests drive Chromium over CDP (`CHROMIUM` env var overrides the binary): `node tools/e2e-<name>.mjs "$(mktemp -d)"`. Most load `dist/`, so build first; `e2e-sites.mjs` builds its own `dist-sites/` with `ML_EXTRA_HOSTS`. `e2e-local.mjs` checks the server's request guard in a real browser.

## Architecture

`docs/contract.md` is the HTTP API and the extension's page/site behavior; `docs/decisions.md` records why things work as they do and what was tried and dropped. Read decisions.md before changing translation, detection or lettering behavior.

**Extension.** Only the service worker (`background.ts`) talks to the server. It holds the job queue (2 in flight, nearest page first), fetches originals with the browser's session (hedged mirrors, stall timeouts, refuses local-network URLs), polls `/v1/health` during outages, and sends renders to tabs as base64 over a port. The content script (`content.ts`) never calls the server: its requests carry the web page's origin, which the server refuses. It finds page images, tracks per-image job state, swaps `img.src`, and draws the status chip, Alt peek, and the report/retranslate pick modes. Site adapters (`adapter.ts`, `adapters.ts`) decide which images are pages, the `contextKey` naming a work, `pageKey`, mirrors and prefetch. Private adapters compile in from gitignored `extension/adapters.local/` or `$YOMIKAE_ADAPTERS` via the `#adapter` import and the plugin in `build.mjs` (`docs/adapters.md`). `site-modes.ts` must stay free of `tldts` so the content script doesn't carry the suffix list.

**Server pipeline** (`server/yomikae/`):

- `guard.py`: ASGI middleware; admits only loopback clients with a loopback `Host` and a `chrome-extension://` `Origin`. There is no token by design.
- `app.py`: routes; maps exceptions to the contract's error codes.
- `pipeline.py` `Engine`: loads models once, dedupes concurrent uploads by SHA-256 of the image bytes (the `page_id`), and runs the stages. All GPU stages share one single-thread executor plus a lock that empties the CUDA cache, with CPU fallback on OOM. Translation overlaps inpainting. Pages of one `context_key` translate one at a time in arrival order (`Engine.turn`), so each page sees the previous page's lines and names.
- Stages: `detect.py` (comic-text-detector ONNX, per-bubble block splitting, reading order) → `balloon.py` (YOLO balloon segmentation) → `ocr.py` (manga-ocr; drops SFX and unsure reads) / `ruby.py` (furigana) → `translate.py` → `inpaint.py`/`lama.py` → `typeset.py`/`lining.py`. Korean uses `animetext.py` plus PaddleOCR via rapidocr, chosen by `language.py`.
- `translate.py`: the `Translator` protocol with `OpenAICompatible` (LM Studio by default), `ClaudeCLI` (`claude -p`), Codex CLI (`codex exec`) and `Fake`. The whole page goes in one call with up to 2 earlier pages, the work's names and terms, and recalled lines as context. The reply must be `{"translations": [...]}`; a misaligned count retries in halves. Only OCR text goes to the translator, never the image.
- `cache.py`: `PageCache` stores `cache/v{PIPELINE_VERSION}/<page_id>/` (`rendered.webp` + `result.json`, stamped with the translator; LRU at 2 GiB). `ContextStore` is in memory, rebuilt from cached `result.json` at startup, and holds per-work pages, line memory and cast; only user and furigana names persist separately under `cache/names/`.

**Version constants** in `pipeline.py`: bump `PIPELINE_VERSION` whenever rendering or translation output changes (old renders are never served). Also bump `TRANSLATION_VERSION` when translation output changes; then old `result.json` files are no longer carried into the new cache's line memory.

## Rules

- No code comments. Keep pragmas such as `# noqa`. Match the surrounding style.
- Never commit model weights, fonts beyond the bundled ones, datasets, benchmark pages, reports, or manga images of any kind. Tests use synthetic pages only.
- Site adapters in the repo only for legitimate platforms where artists publish their own work (currently pixiv and X). Anything else stays in `adapters.local/`.
- Update the docs a change touches: `docs/contract.md` for the HTTP API or extension behavior, `server/README.md` for env vars, `docs/decisions.md` for behavior choices.
- Commit messages and PR titles are Conventional Commits, max 100 chars, no trailing period, checked by `.github/scripts/check-commit-message.sh` (enable locally with `git config core.hooksPath .githooks`). Scopes: `server`, `extension`, `detect`, `ocr`, `translate`, `inpaint`, `typeset`, `adapters`, `bench`, `docs`, `ci`, `deps`. Use `!` for breaking changes to the HTTP contract.

## Measuring quality changes

Changes to translation or lettering need before/after numbers against a run of the base commit with the same translator. All tools are in `server/tools/` and run from `server/`; datasets, pages and run output stay outside the repo.

- `benchmark.py PAGES_DIR --out-root RUNS_DIR --label NAME` runs the whole pipeline on held-out pages (one subfolder per work); fill in `review.json`, then rerun with `--score`. `--replay RUN_DIR` reuses an earlier run's translations, `--device cpu` hides the GPU, `--limit N` for a smoke run.
- `translation_bench.py` scores translation alone on OpenMantra (needs the `bench` extra, `uv sync --extra bench`).
- `eval_pages.py PAGES_DIR OUT_DIR [--baseline DIR] [--replay SUMMARY]` is for development pages while you work.

Pitfalls:
- Don't debug from held-out renders or tune thresholds against them.
- Compare typesetting with `--replay` so translations stay fixed; wording varies a lot between runs.
- Use the same dialogue font in both checkouts: Anime Ace is gitignored, so link `server/fonts/animeace2_reg.ttf` into worktrees and check `dialogue_font` in `meta.json`.
- Run tools with `PYTHONPATH=$PWD` in a worktree, and label GPU vs CPU timings (`meta.json` records the device).
- Load only one model at a time in LM Studio; a second one causes intermittent HTTP 400 "Channel Error".
- Treat a COMET gap under ~0.01 as noise, and read the samples rather than trusting COMET alone.
