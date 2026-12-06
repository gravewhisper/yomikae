# Yomikae server

Local HTTP server that takes a raw Japanese manga page and returns the same page in English. It detects text blocks, OCRs them, translates the whole page in one LLM call, inpaints the original text away, and typesets English inside each bubble. The browser extension in `../extension/` is its only client. The HTTP contract is `../docs/contract.md`.

## Run

On a fresh clone, follow [Install](#install) first. Then, from this directory (`server/`):

```sh
.venv/bin/uvicorn yomikae.app:app --host 127.0.0.1 --port 7878
```

Startup loads all models and warms them, which takes about 6 s once weights are on disk. The first start on a new machine also downloads the manga-ocr weights (about 30 s) and pays a one-time cuDNN autotune (about 12 s). The server answers on `http://127.0.0.1:7878`. Check it with `curl http://127.0.0.1:7878/v1/health`.

The default translator is LM Studio with `google/gemma-4-12b`. Start it first:

```sh
lms get google/gemma-4-12b
lms load google/gemma-4-12b -y
lms server start
```

`lms` is LM Studio's command line tool. Any OpenAI-compatible endpoint and model work instead; see `YOMIKAE_OPENAI_BASE_URL` and `YOMIKAE_OPENAI_MODEL` below.

## Configuration

All configuration is environment variables. There is no settings UI.

| Variable | Default | Meaning |
| --- | --- | --- |
| `YOMIKAE_TRANSLATOR` | `openai` | `openai` (any OpenAI-compatible endpoint), `claude` (runs `claude -p` on the account it is signed in to), `codex` (runs `codex exec` on the ChatGPT account it is signed in to), or `fake` (tests). The cache gives a page only to the translator that made it, so the server translates a page again when another translator made its cached copy. |
| `YOMIKAE_OPENAI_BASE_URL` | `http://localhost:1234/v1` | LM Studio, Ollama (`http://localhost:11434/v1`), or Gemini's compat endpoint. |
| `YOMIKAE_OPENAI_MODEL` | `google/gemma-4-12b` | Model name sent to the endpoint. Any OpenAI-compatible model works. The model is part of the translator's name, so the server translates a page again when another model made its cached copy. |
| `YOMIKAE_OPENAI_API_KEY` | `lm-studio` | Bearer token. |
| `YOMIKAE_OPENAI_REASONING_EFFORT` | `none` | Sent as `reasoning_effort`. `none` stops Gemma from thinking first, which cut a call from 7.6 s to 0.7 s. Set it empty to omit the field for endpoints that reject it. |
| `YOMIKAE_CLAUDE_MODEL` | `claude-sonnet-5-5` | Model that `claude -p` uses with `YOMIKAE_TRANSLATOR=claude`. |
| `YOMIKAE_CLAUDE_EFFORT` | `low` | Effort that `claude -p` uses: `low`, `medium`, `high`, `xhigh` or `max`. |
| `YOMIKAE_CLAUDE_COMMAND` | `claude` | Command to run, if `claude` is not on `PATH`. |
| `YOMIKAE_CLAUDE_LOG_DIR` | unset | Folder where each `claude` call is saved as JSON, with the instructions, the request and the whole reply. Unset saves nothing. |
| `YOMIKAE_CODEX_MODEL` | unset | Model that `codex exec` uses with `YOMIKAE_TRANSLATOR=codex`. Unset uses Codex's default, and the cache records it as `codex:default`. |
| `YOMIKAE_CODEX_EFFORT` | `none` | Reasoning effort that `codex exec` uses: `none`, `low`, `medium`, `high`, `xhigh` or `max`. |
| `YOMIKAE_CODEX_COMMAND` | `codex` | Command to run, if `codex` is not on `PATH`. |
| `YOMIKAE_CASE` | `upper` | `upper` sets dialogue in all caps in Anime Ace 2 when `fonts/animeace2_reg.ttf` exists, else in Shantell Sans Medium (the closest open-licensed match), and shouts in Bangers. `mixed` keeps the translation's casing in Comic Neue Regular, with shouts in Comic Neue Bold. The translation in the JSON response keeps its casing either way. |
| `YOMIKAE_DIALOGUE_FONT` | unset | Path to any font file to set dialogue in, overriding the face `YOMIKAE_CASE` picks. |
| `YOMIKAE_SHOUT_FONT` | unset | Path to any font file to set shouts in. |
| `YOMIKAE_BUBBLE_MODEL` | `manga109-bubble-seg.onnx` | File name in `models/` of the Ultralytics YOLO segmentation export that finds speech balloons. |
| `YOMIKAE_BALLOON_DETECT` | off | Set to `1` to OCR balloons the segmenter finds with no detected text block. It recovers tiny hand-drawn balloons but also reads some hand-drawn SFX as dialogue. |
| `YOMIKAE_DETECT_DEVICE` | `cuda` | Where the text detector and the balloon segmenter run: `cuda` or `cpu`. `YOMIKAE_LOW_VRAM=1` and a machine without CUDA always use `cpu`. On the CPU they take about 0.95 s per page (about 0.8 s for the detector's two passes, 0.15 s for the segmenter on a Ryzen 7 7800X3D) and hold no GPU memory. Their ONNX Runtime CPU sessions run without a memory arena, which keeps about 1.6 GB out of RAM between pages for about 70 ms more per page. With `cuda`, each session's CUDA arena grows only by what it asks for and stops at 1.5 GB. |
| `YOMIKAE_LOW_VRAM` | off | Set to `1` to run every model on the CPU, so the server holds no GPU memory at all. OCR takes about 0.6 to 0.75 s for a page with 4 bubbles, and LaMa about 0.9 s per region it fills, so a page with 11 such regions took 12 s in all. |
| `YOMIKAE_CACHE_DIR` | `server/cache` | Where `v<PIPELINE_VERSION>/<page_id>/result.json` and the rendered page (`rendered.webp`, `rendered.jpg` past WebP's 16383 px limit, or `rendered.png` past JPEG's 65535 px limit) go. `pipeline.PIPELINE_VERSION` goes up whenever rendering or translation output changes, so older renders are never served. The server deletes older version folders at startup, after it copies their `result.json` files into the current one, so a page opened again reuses its translations from the line memory. `pipeline.TRANSLATION_VERSION` goes up when translation output changes, and then the copies are skipped. `DELETE /v1/cache` clears the current one. |
| `YOMIKAE_CACHE_MAX_BYTES` | `2147483648` (2 GiB) | Size cap for the current version's cache. Past it, the least recently read pages are evicted after each new page. |
| `YOMIKAE_REPORTS_DIR` | `~/.local/share/yomikae/reports` | Where page reports from the extension's **Report** button are saved: the original page, the render, and the reader's marks. |
| `YOMIKAE_EXTENSION_ID` | any | Accept requests with a `chrome-extension://` origin only from these extension ids, comma-separated. Requests from web pages are always refused; see [contract.md](../docs/contract.md#who-may-call-the-server). |

## Install

From `server/` in a fresh clone, create `.venv` and install the server with [uv](https://docs.astral.sh/uv/). It installs the versions pinned in `uv.lock`:

```sh
uv sync --locked --python 3.12 --extra gpu --extra test
```

The `gpu` extra takes CUDA 12.8 `torch` and `onnxruntime-gpu`. With no NVIDIA GPU, use `--extra cpu` instead, which takes CPU `torch` and `onnxruntime`, then run with `YOMIKAE_LOW_VRAM=1`. The two extras cannot be installed together. After you change a dependency in `pyproject.toml`, run `uv lock` and commit `uv.lock` with it.

`pydensecrf` is built from source from a pinned git commit, so the install needs `git` and a C++ compiler. Add the `bench` extra, as in `-e '.[test,bench]'`, to install `sacrebleu` for `tools/translation_bench.py`.

The fonts are committed under `fonts/`, all OFL: `ShantellSans-Medium.ttf` (google/fonts `ofl/shantellsans`, the weight 500 instance, license `OFL-ShantellSans.txt`), `Bangers-Regular.ttf` (google/fonts `ofl/bangers`, license `OFL-Bangers.txt`), `ComicNeue-Regular.ttf` and `ComicNeue-Bold.ttf` (google/fonts `ofl/comicneue`, license `OFL.txt`), and `NotoSansSymbols2-Regular.ttf` plus `NotoSansSymbols-Variable.ttf` (google/fonts `ofl/notosanssymbols2` and `ofl/notosanssymbols`, license `OFL-NotoSansSymbols.txt`). Anime Ace 2 (Blambot) is free for personal use only, so it is not committed: put `animeace2_reg.ttf` in `fonts/` to use it. Typesetting draws any glyph the lettering face lacks, such as ♡ ♥ ♪ ★, from the first symbol font that has it.

The server needs three model files, which are not committed. Two download directly:

- `models/comictextdetector.pt.onnx` from the zyddnys/manga-image-translator `beta-0.3` release.
- `models/lama_large_512px.ckpt`, the manga-tuned LaMa that manga-image-translator uses as `lama_large`.

Download them with:

```sh
mkdir -p models
curl -L -o models/comictextdetector.pt.onnx https://github.com/zyddnys/manga-image-translator/releases/download/beta-0.3/comictextdetector.pt.onnx
curl -L -o models/lama_large_512px.ckpt https://huggingface.co/dreMaz/AnimeMangaInpainting/resolve/main/lama_large_512px.ckpt
```

The third is `models/manga109-bubble-seg.onnx`, the speech balloon segmenter. The Hugging Face repo `huyvux3005/manga109-segmentation-bubble` ships only PyTorch weights, so export them once with Ultralytics in a throwaway venv: download `https://huggingface.co/huyvux3005/manga109-segmentation-bubble/resolve/main/best.pt`, run `yolo export model=best.pt format=onnx imgsz=1600 opset=17 simplify=True`, and save the result as `models/manga109-bubble-seg.onnx`. The file used here was exported by Ultralytics 8.4.118 and has sha256 `760146a01c3e9f547bc271751bedacd30ae973bfa043dd7761069be7ae0b1336`. Set `YOMIKAE_BUBBLE_MODEL` to another file name in `models/` to use a different Ultralytics segmentation export, such as `kitsumed/yolov8m_seg-speech-bubble`. The input size comes from the model's metadata.

manga-ocr downloads its weights from Hugging Face on first start.

`onnxruntime-gpu` needs CUDA 13's runtime, cuBLAS and NVRTC, which the `gpu` extra installs next to PyTorch's CUDA 12. Without them the text detector and the balloon segmenter run on the CPU. onnxruntime's CUDA provider also needs cuDNN, which it finds only after `torch` is imported and `onnxruntime.preload_dlls()` runs. `detect.load_session` does both.

## Tests

```sh
CUDA_VISIBLE_DEVICES= PYTHONPATH=$PWD .venv/bin/python -m pytest -q
```

`CUDA_VISIBLE_DEVICES=` hides the GPU, so the tests run on the CPU next to a running server and LLM. Add `-m "not models"` to skip the tests that need the model files, as CI does.

The tests build synthetic pages with `tools/make_test_page.py` and use the `fake` translator. `test_lm_studio_translates_a_page` uses the real endpoint and skips when it is unreachable.

## Tools

- `tools/make_test_page.py OUT_DIR --count 3` writes synthetic pages and ground-truth JSON.
- `tools/bubble_shapes.py [SEEDS]` scores labeled synthetic bubble outlines (ellipses, tailed and merged bubbles, boxes, notched caption boxes, angular polygons, wobbly ovals, clouds, star bursts, jagged boxes) for burst detection and prints how well bursts separate from the rest.
- `tools/real_bursts.py OPENMANTRA_DIR [LABELS]` runs detection and balloon segmentation on the [OpenMantra](https://github.com/mantra-inc/open-mantra-dataset) pages (CC BY-NC 4.0, not in this repo) and scores burst detection against `tools/openmantra_bursts.json`: hand labels for each text block that is a burst, a flash background, a thought cloud, a plain balloon, text on art, or unsure. Unlisted blocks were only skimmed and count as `rest`. Run it with `python -I`, since it reads a downloaded dataset.
- `tools/strip_bench.py` builds long strips from synthetic pages and reports text recall, timings, and GPU memory per strip. It runs without a translator.
- `tools/translate_file.py OUT_DIR IMAGE...` runs the pipeline on local files without HTTP and prints per-stage timings and bubbles.
- `tools/bubble_proto.py {compare,time,tally} INPUTS... --out DIR --model NAME=PATH.onnx:IMGSZ` compares balloon segmentation ONNX models with the region growing in `typeset.find_region`. `compare` writes a side-by-side mask sheet per page, `blocks.json`, and a `judgments.json` to fill in by hand, `time` measures each model's speed and GPU memory, and `tally` counts the filled-in verdicts by bubble type. Keep its pages outside the repo.
- `tools/gpu_memory.py PROBE [--cap MIB] [--floor MIB]` measures the GPU memory of one pipeline component under a hard allocator cap, and stops at once when the device's free memory falls under the floor.
- `tools/eval_pages.py PAGES_DIR OUT_DIR [--baseline DIR] [--replay SUMMARY]` runs a directory of pages as one work, bypassing the cache, and writes renders, original-vs-render contact sheets (with an earlier run's render in the middle when `--baseline` is given), and `summary.json` with bubbles, skipped blocks, chosen font sizes, and timings. `--replay` reuses an earlier run's translations so typesetting changes compare on identical text. Keep eval pages outside the repo.

## Credits

The inpainting network in `lama.py` is adapted from advimman/lama `saicinpainting/training/modules/ffc.py` and `saicinpainting/training/trainers/default.py`, Apache-2.0, with its license in `licenses/LaMa-Apache-2.0.txt`. The text mask refinement in `inpaint.block_mask`, the halving retry in `translate.aligned`, the source-size floor in `typeset.SOURCE_SHARE`, and the two detection recall passes in `detect.py` (`uncovered_lines` and the inverted second pass) follow techniques from zyddnys/manga-image-translator. The code was written for Yomikae from a description of their behavior, see [docs/decisions.md](../docs/decisions.md#mit-license). The `lama_large_512px.ckpt` weights are dreMaz/AnimeMangaInpainting. The balloon segmenter is huyvux3005/manga109-segmentation-bubble, a YOLO11n-seg model. Its model card says Apache-2.0, while the Ultralytics export stamps AGPL-3.0 in the ONNX metadata. It was trained on Manga109 and MS92/MangaSegmentation, and Manga109 may be used for non-commercial research only, so these weights suit personal use, not a commercial product.
