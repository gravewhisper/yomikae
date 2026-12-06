<p align="center"><img src="docs/media/icon.png" alt="Yomikae icon" width="128"></p>

# Yomikae

[![license: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)
![Chrome: MV3 extension](https://img.shields.io/badge/Chrome-MV3%20extension-4285F4?logo=googlechrome&logoColor=white)
![Python: 3.12+](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)
![TypeScript: strict](https://img.shields.io/badge/TypeScript-strict-3178C6?logo=typescript&logoColor=white)
![translator: local LLM, OpenAI-compatible, Claude or Codex](https://img.shields.io/badge/translator-local%20LLM%20%7C%20OpenAI--compatible%20%7C%20Claude%20%7C%20Codex-6E40C9)

Yomikae translates raw Japanese manga into English while you read it in Chrome. A browser extension sends each page image to a server on your own computer. The server finds the text, reads it, translates it with a local LLM, your Claude subscription or your ChatGPT account through Codex, erases the Japanese, and letters the English into the speech balloons. The extension then shows the translated page in place of the original.

The name comes from 読み替え (yomikae), Japanese for "reading something as something else."

![A manga page changing from Japanese to English as Yomikae translates it](docs/media/demo.gif)

*Demo pages from the OpenMantra dataset (Hinami et al., AAAI 2021), CC BY-NC 4.0, translated by Yomikae.*

## Pick a translator

Yomikae does the image work on your computer and hands the Japanese text to a translator. Pick one before you install. You can switch later.

| | Local LLM | Claude | Codex |
| --- | --- | --- | --- |
| **You need** | An NVIDIA GPU, 16 GB for the default model | A Claude subscription | A ChatGPT account, free works |
| **GPU** | Required | Optional | Optional |
| **Cost** | Free | Uses your subscription's limit | Uses Codex's monthly allowance |
| **Privacy** | Nothing leaves your computer | Page text goes to Anthropic | Page text goes to OpenAI |

Page images never leave your computer with any of them. With a smaller GPU, load a smaller model in LM Studio, or move the image models to the CPU with `YOMIKAE_DETECT_DEVICE=cpu` or `YOMIKAE_LOW_VRAM=1`. [server/README.md](server/README.md#configuration) lists every setting.

## Install

Run each block as it is, in order.

### 1. Get the tools

- **Linux.** Other systems are untested.
- **[uv](https://docs.astral.sh/uv/)**, **git** and a **C++ compiler** (`build-essential` on Ubuntu and Debian, `base-devel` on Arch).
- **Node.js** 22.23.4, 24.22.1 or 26.12.1 or newer, and **[pnpm](https://pnpm.io/)**.
- **Chrome** or **Chromium** 116 or newer.
- Your translator:
  - Local LLM: [LM Studio](https://lmstudio.ai/).
  - Claude: [Claude Code](https://claude.com/claude-code). Run `claude` once and sign in.
  - Codex: [Codex](https://developers.openai.com/codex). Run `codex` once and sign in.

### 2. Install the server

Pick the block that matches your computer.

**With an NVIDIA GPU** (about 6 GB of disk, and an NVIDIA driver for CUDA 13, version 580 or newer):

```sh
git clone https://github.com/gravewhisper/yomikae.git
cd yomikae/server
uv sync --locked --python 3.12 --extra gpu --extra test
```

**Without one** (about 2 GB of disk, Claude or Codex only):

```sh
git clone https://github.com/gravewhisper/yomikae.git
cd yomikae/server
uv sync --locked --python 3.12 --extra cpu --extra test
```

Stay in `yomikae/server` for steps 3 to 5.

### 3. Download the image models

Every translator needs these. They find, read and erase the Japanese. About 300 MB:

```sh
mkdir -p models
curl -L -o models/comictextdetector.pt.onnx https://github.com/zyddnys/manga-image-translator/releases/download/beta-0.3/comictextdetector.pt.onnx
curl -L -o models/lama_large_512px.ckpt https://huggingface.co/dreMaz/AnimeMangaInpainting/resolve/main/lama_large_512px.ckpt
```

The bubble model needs a one-time conversion. This block does it in a throwaway folder and cleans up after itself:

```sh
uv venv --python 3.12 .venv-export
uv pip install --python .venv-export/bin/python --torch-backend cpu ultralytics onnx onnxslim
curl -L -o best.pt https://huggingface.co/huyvux3005/manga109-segmentation-bubble/resolve/main/best.pt
.venv-export/bin/yolo export model=best.pt format=onnx imgsz=1600 opset=17 simplify=True
mv best.onnx models/manga109-bubble-seg.onnx
rm -rf best.pt .venv-export
```

It ends with `export success`. A fourth model, for reading Japanese, downloads itself the first time the server starts.

To translate Korean webtoons too, download AnimeText, which finds the Korean lines (80 MB, GPL-3.0), and PaddleOCR's Korean models, which read them (23 MB, Apache-2.0). The server loads them with the first Korean page, and without them Korean pages fail with `reader_missing`:

```sh
curl -L -o models/animetext_yolo12m.onnx https://huggingface.co/Library-Mutsumi/AnimeText_yolo/resolve/e3a6e6b08b39e9bc9eeb7033f78c36689b351a24/yolo12m_animetext/model.onnx
mkdir -p models/paddleocr
curl -L -o models/paddleocr/PP-OCRv6_det_small.onnx https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/v3.10.0/onnx/PP-OCRv6/det/PP-OCRv6_det_small.onnx
curl -L -o models/paddleocr/korean_PP-OCRv5_rec_mobile.onnx https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/v3.10.0/onnx/PP-OCRv5/rec/korean_PP-OCRv5_rec_mobile.onnx
```

### 4. Start the server

Pick the line for your translator and computer:

```sh
# Local LLM. Start LM Studio's server first (see below).
.venv/bin/uvicorn yomikae.app:app --host 127.0.0.1 --port 7878

# Claude, with an NVIDIA GPU
YOMIKAE_TRANSLATOR=claude .venv/bin/uvicorn yomikae.app:app --host 127.0.0.1 --port 7878

# Claude, without a GPU
YOMIKAE_TRANSLATOR=claude YOMIKAE_LOW_VRAM=1 .venv/bin/uvicorn yomikae.app:app --host 127.0.0.1 --port 7878
```

For Codex, use the Claude lines with `codex` in place of `claude`.

<details>
<summary>Local LLM: start LM Studio's server first</summary>

Install LM Studio, then download Gemma 4 12B, load it and start the server:

```sh
lms get google/gemma-4-12b
lms load google/gemma-4-12b -y
lms server start
```

Any OpenAI-compatible endpoint and model work; set `YOMIKAE_OPENAI_BASE_URL` and `YOMIKAE_OPENAI_MODEL`.

</details>

The first start takes about a minute. Leave this terminal open, and check the server from another one:

```sh
curl http://127.0.0.1:7878/v1/health
```

You should see `"ok": true`. If you see `"ok": false`, the `detail` says what is wrong. Usually LM Studio isn't running, or `claude` or `codex` isn't installed.

### 5. Add the extension to Chrome

```sh
cd ../extension
pnpm install
pnpm build
```

1. Open `chrome://extensions` and switch on **Developer mode** in the top right.
2. Click **Load unpacked** and pick the `extension/dist` folder.
3. Open a manga page and click the Yomikae icon in the toolbar.
4. Switch on **Translate** for the site, and allow access when Chrome asks.
5. Choose **Every page, automatically** or **Only images I click Translate on**.

Done. Pages turn into English as you read.

**Next time**, just start the server again (and LM Studio, if you use it). The extension stays installed.

> **A page failed or keeps waiting?** Hover it to see why. With Claude or Codex, `Not logged in` or a usage limit means you're signed out or out of usage. Run `claude` or `codex` to fix it. Waiting pages then continue on their own, and a failed page needs **Retry**. [Troubleshooting](#troubleshooting) covers the rest.

### Optional: the Anime Ace font

Dialogue is set in Shantell Sans by default. Anime Ace 2 is the usual manga lettering face, but it is free for personal use only, so the repo does not include it. To use it, get it from [Blambot](https://blambot.com/), put `animeace2_reg.ttf` in `server/fonts/`, and restart the server.

## Read with Yomikae

- Switch Yomikae on for a site and read as usual. In automatic mode, each page shows up in English in the same place on the site.
- While you read a page, the extension translates the pages after it, so they can be ready before you turn to them.
- Hold **Alt** to see the original Japanese page. Let go to go back to English.
- Hover a page to see its chip in the top right corner. The chip shows progress while the page translates, and **Retry** if it failed.
- To fix some bubbles, click **Retranslate** in the chip or press **Alt+T**. Click the bubbles to translate again, add a hint such as "Lene is a girl" or fix a name in Japanese and English, and press Enter. Only those bubbles change.
- To report a bad page, click **Report** in the chip or press **Alt+R**. Click the bubbles that are wrong or drag a box around text that was missed, type a note, and press Enter. The server saves the page and your marks to `~/.local/share/yomikae/reports/`.
- The cast sheet in Chrome's side panel lists the characters and terms of the work you are reading, with their English spellings. Open it from the popup. You can respell, delete, or add an entry, and pages that use an old spelling are redone the next time you look at them.
- If the server stops, pages show "Waiting for server…" and continue when it comes back.
- The server caches every translated page on disk, so a page you have read before loads at once.

## Troubleshooting

Hover a page to see its chip. Hovering the chip's status shows the full error.

- **"No access to" a host.** Click the toolbar icon and click **Allow access**, or switch **Translate** off and on for the site. The page retries by itself.
- **"Waiting for server…"** The server isn't running, or the translator behind it isn't answering. Start the server, and check that LM Studio has the model loaded (`lms ps`) or that `claude` or `codex` is on the server's `PATH`. Waiting pages continue by themselves.
- **"Translation failed".** Read the error in the chip. A timeout usually means the model is thinking first or no longer fits on the GPU: keep `YOMIKAE_OPENAI_REASONING_EFFORT` at `none`. `exceeds the available context size` means LM Studio needs a larger context, such as `lms load <model> -c 16384`. For anything else, look in the server's terminal, then click **Retry**.
- **The Translate chip never appears.** Check that **Translate** is on for the site and that the site is in click mode. On sites without an adapter, the chip appears only on images at least 200 px on each side.
- **The screen stutters while you read.** The GPU is nearly full. Keep 1 to 2 GB free in `nvidia-smi`, with a shorter LM Studio context, `YOMIKAE_DETECT_DEVICE=cpu` or `YOMIKAE_LOW_VRAM=1`.
- **Sites are switched off after you moved the extension folder.** Chrome treats a moved unpacked extension as a new one. Remove the old entry, load the folder again, and switch the sites back on.
- **Text in a tiny bubble is small.** That's by design: lettering never leaves its bubble. Hold **Alt** to read the original.

If a page keeps going wrong, report it with **Report** in its chip (or **Alt+R**). The report stays on your computer.

## Sites

Yomikae has built-in adapters for pixiv and X (x.com and twitter.com). An adapter finds the pages of a work, fetches the full-size originals, and gives the translator earlier pages as context. Both sites start in click-to-translate mode, so nothing is translated until you click **Translate** on an image.

Any other site works in click-to-translate mode. Hover an image that is at least 200 px on each side and click **Translate** in its chip. In the popup you can switch a site to translate every page automatically.

[docs/adapters.md](docs/adapters.md) explains how to write an adapter for another site.

## How it works

The extension finds page images, fetches them with your browser session, and posts them to the local server. The server never fetches a URL itself. For each page, the server does the following:

1. comic-text-detector finds the text blocks and a mask of the lettering.
2. A YOLO11 segmentation model trained on manga finds each speech balloon's outline.
3. manga-ocr reads the Japanese in each block. Sound effects and unsure readings are dropped.
4. The translator gets the whole page in one call, with up to two earlier pages of the same work and the names already used in it as context.
5. Plain bubbles are filled with their own color. Text on screentone or art is erased with a manga-tuned LaMa model.
6. The English is set in the balloon's shape. Shouts are set larger in Bangers.

[docs/contract.md](docs/contract.md) is the HTTP API and the extension's behavior.

## Security

The server listens on `127.0.0.1` and answers only the Yomikae extension and tools on your own computer. Web pages you visit cannot use it. [SECURITY.md](SECURITY.md) explains what the server and the extension guard against, and how to report a problem.

## Status

Yomikae translates Japanese into English, and Korean webtoons as an early preview. Choose Korean in the popup's Language menu, or let a page that declares `<html lang="ko">` pick it. It leaves sound effects drawn into the art untranslated on purpose.

Korean finds and reads almost every line: on held-out webtoon pages it missed 1 of 80 dialogue lines and misread 1% of characters. Its English is weaker than Japanese with the local Gemma 12B model. A judge rated about 70% of lines fully right and 90% right or nearly right, where Gemma given perfectly typed Korean reaches about 92%. One misread syllable can turn a word into a name or another word, and a box that spans a caption and bubbles puts all of their English in one place.

These are planned but not built yet:

- A batch mode that translates a folder of images.
- Chinese.

## More docs

- [Server settings](server/README.md#configuration) lists every `YOMIKAE_*` environment variable, including the translator settings.
- [Design decisions](docs/decisions.md) records why Yomikae works the way it does and what was tried and dropped.
- [Credits and licenses](docs/credits.md) lists the code, models, fonts, and libraries Yomikae uses.

## Contributing

[CONTRIBUTING.md](CONTRIBUTING.md) explains how to propose a change, run the tests, and the rules for contributors.

## License

Yomikae is licensed under the MIT License, see [LICENSE](LICENSE). [docs/credits.md](docs/credits.md) lists the code, models and media from other projects and their licenses.

## Disclaimer

Yomikae translates images that your browser already shows you, on your own computer. You are responsible for following the terms of the sites you read and for having the right to translate what you read. This project is not affiliated with any site it has an adapter for.
