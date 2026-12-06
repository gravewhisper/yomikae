# Contributing to Yomikae

Thanks for helping. Yomikae is a small project, so the process is light.

## Before you start

- For a bug, open an issue with the bug report form first, unless the fix is a few lines.
- For a new feature or a change to how translation or lettering works, open an issue to talk it over before you write much code. [docs/decisions.md](docs/decisions.md) explains why things work as they do, and what was tried and dropped.
- To report a security problem, follow [SECURITY.md](SECURITY.md) instead of opening an issue.

## Set up

Follow the README's [Install](README.md#install) steps. [docs/architecture.md](docs/architecture.md) walks through the layout and follows one page from the browser to the server and back.

## Make a change

1. Fork the repo and create a branch from `main`.
2. Make the change, with tests for any behavior you add or fix.
3. Run the checks:
   - Server, from `server/`: `CUDA_VISIBLE_DEVICES= PYTHONPATH=$PWD .venv/bin/python -m pytest -q`
   - Extension, from `extension/`: `pnpm test`, `pnpm typecheck` and `pnpm build`
   - Browser tests, from `extension/` after `pnpm build`: `node tools/e2e-<name>.mjs "$(mktemp -d)"`
4. Update the docs the change touches, such as `docs/contract.md` for the HTTP API, and raise `PIPELINE_VERSION` in `server/yomikae/pipeline.py` when the output changes.
5. If you change translation or lettering, measure it as [docs/benchmarks.md](docs/benchmarks.md) describes, and put the before and after numbers in the pull request.
6. Open a pull request against `main`.

CI runs the extension checks, ruff on the server with the rules in `server/pyproject.toml`, the commit message check, and the server tests that need no models on every pull request. Tests marked `models` need the model files and take about 40 minutes on GitHub's machines, so CI skips them. Run the whole suite yourself before you open a pull request.

## Commit messages

Commits and pull request titles follow [Conventional Commits](https://www.conventionalcommits.org/):

```
type(scope): description
```

For example `fix(typeset): keep lettering inside its bubble`. Use the imperative, no trailing period, and at most 100 characters. Add `!` for a change that breaks the HTTP API in `docs/contract.md`.

Pull requests are squash-merged, so the title becomes the commit on `main`, and CI checks it. To check commits as you write them:

```sh
git config core.hooksPath .githooks
```

## Rules

Pull requests that break these rules can't be merged:

- No code comments. Keep pragmas such as `# noqa`.
- Match the style of the code around your change.
- Never commit model weights, fonts other than the bundled ones, datasets, benchmark pages, reports or manga images of any kind. Tests use synthetic pages from `server/tools/make_test_page.py`.
- Site adapters are accepted only for legitimate platforms where artists publish their own work. Keep any other adapter in a private folder, as [docs/adapters.md](docs/adapters.md) explains.

## License

Yomikae is licensed under the MIT License. By sending a pull request, you agree that your contribution is licensed the same way.
