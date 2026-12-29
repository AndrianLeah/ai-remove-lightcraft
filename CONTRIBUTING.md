# Contributing

Thanks for looking. AI Remove is a small project with one maintainer, and an unofficial plug-in: it is not made,
sponsored or endorsed by the ArtCraft team, who make LightCraft, nor by Chromaforge's contributors.

## What helps most

- **Reports from real graphics cards.** CI runs only LaMa, with stand-ins for the large models, so it never sees how
  they use a card's memory; several reports so far were memory running out on 8 GB cards. An issue with the output
  of `airemove-cli --check` and the end of the log is usually enough to fix one: the issue form says where to find
  both.
- **AI Remove in your language.** A language is one file: [Adding a language](#adding-a-language) says how.
- **Ideas** go in [Discussions](https://github.com/AndrianLeah/ai-remove-lightcraft/discussions), so others can add
  to them.

## Running it from source

AI Remove runs with the Python of an install, which has PyTorch and the models. Install it once (README,
[Install](README.md#install)), then from a clone:

```sh
~/AIRemove/venv/bin/python airemove/airemove.py --check
```

On Windows the Python is `%USERPROFILE%\AIRemove\venv\Scripts\python.exe`.

## What is where

| Path | What |
|---|---|
| `airemove/` | The app: `airemove.py` (session, RAW pipeline, CLI; a removal's area and its place in the photo in `removal.py` and `areas.py`, its variants in `fills.py`, the models' table in `modelspecs.py`, the ones loaded in `holder.py`; its errors in `errors.py`, the bridge to LightCraft and Chromaforge in `lc.py`, orientations and masks in `geometry.py`, file names in `names.py`, the log, times and choices kept in `work/` in `kept.py`), `ui.py` (Tk window; its look, model tables and widgets in `uitheme.py`, `uimodels.py`, `uiwidgets.py`, the pictures it draws in `uiicons.py`; the selection in `selection.py`; a generation's parts and their progress, the panel's too, in `generation.py` and `progress.py`), `engines.py` (SAM 3, LaMa, SDXL, FLUX), `model_files.py` (each model's files, sizes and licence, and where they are), `rawdng.py` (DNG read/write, sensor noise), `imagefile.py` (JPEG, PNG, TIFF, WebP, HEIC, AVIF read/write, with the same calls), `blend.py` (seamless blending), `project.py` (`.airemove` files), `system.py` (per-OS paths; `Host`: each app's names old and new, ports, token, settings, program and command line), `panel.py` (the panel beside the app), `settings.py` (the Settings window), `i18n.py` + `locales/` (translations) |
| `installer/` | `bootstrap.ps1` / `bootstrap.sh` (fetch uv, then run `install.py`), `install.py` (the steps, status, uninstall; standard library only, as the modules it uses: `console.py`, `folder.py`, `computer.py`, `pyenv.py`, `choosing.py`, `launchers.py`, `hookup.py`), `fetch_models.py` |
| `mcp/` | The MCP server and its launchers |
| `assets/icon/` | The icon, and how it was made ([assets/icon/README.md](assets/icon/README.md)) |
| `assets/marketing/` | The raccoon drawn large, the repository's social preview, and the README's moving picture (the web page's opening, recorded without its words). Not in the release packages |
| `site/` | The [web page](https://andrianleah.github.io/ai-remove-lightcraft/), in English and Italian: `page.html`, its words in `texts/`, its pictures in `img/`, and in `art/` the scripts that draw the raccoon. `python tools/build_site.py --serve` builds it into `dist/site/` and shows it on http://localhost:8765; not in the release packages |
| `design/` | The web page's approved design, for FigCraft (Git LFS); the page itself has changed since in small ways. Not in the release packages |
| `tests/` | Unit tests (pytest) of what needs no model and no app: projects, the result's file, tiles, blending, orientation, the shared settings files, the installer's and the MCP server's checks, the window's event loops. `python -m pytest tests`; not in the release packages |
| `tools/` | `build_dist.py` (release packages), `check_dist.py` (checks them), `i18n_check.py` (translation catalogs), `repo_check.py` (no model weights, file over 5 MB outside Git LFS or token in the repository), `build_site.py` (the web page), `ci_smoke.py` and `ci_removal.py` (CI: a real install, then one removal end to end), `ci_fill.py` (CI: Generative fill with a stand-in FLUX), `ci_status.py` (CI: the install's status file read while it is written), `ci_settings.py` (CI: Chromaforge's names, its port clash and the Settings window's choices, with made-up apps) |

## Checking a change

What CI's first job runs, with Python 3 and no install (the unit tests need `pip install pytest numpy scipy pillow
tifffile imagecodecs pyflakes`, no model and no app):

```sh
git ls-files -z '*.py' | xargs -0 python3 -m py_compile
python3 tools/i18n_check.py
python3 tools/ci_settings.py
python3 tools/repo_check.py
shellcheck installer/bootstrap.sh mcp/run_mcp.sh "Install on Mac.command" "Install on Linux.sh"
python3 -m pytest tests
```

A fix comes with a test in `tests/` when what it fixes can be tested without a model or an app.

## What the code keeps to

Each of these was a bug more than once; `tests/test_rules.py` checks what a program can.

- **A step that must not stop half way** (a photo shown without its crop to be read, a result or a project being written)
  is wrapped in `not_cut`: the window and the panel wait for it before the process ends.
- **An app may refuse a command.** Its answer goes through `must` or `refused`, never dropped.
- **Two paths are the same file** when `same_file` says so, not when their texts are equal.
- **A model belongs to the process, not to a photo**: it is loaded and freed through the holder (`holder.py`) only.
- **What somebody else may read is written whole**: `system.write_json`, or a temporary name and a rename; a download
  counts as complete only once its mark is gone (`model_files.PARTIAL`).
- **An error reaches the user in words** (`in_words`), and every thread that works for the window answers it.
- **The window and the panel make a removal in the same way**: what one learns goes in `generation.py`.
- **The installer puts back what it replaces**, and runs commands through `console.py`: in the tests none ever runs.

Then CI installs AI Remove for real on Windows, macOS and Linux and runs removals end to end, with each kind of
picture and with stand-ins for the large models (the `tools/ci_*.py` scripts; [`ci.yml`](.github/workflows/ci.yml) says
what each one checks). They make their own synthetic photos, so no photo or token is needed. A pull request has to pass
them.

## Adding a language

Translations are `airemove/locales/<code>.json` catalogs that map each English text to its translation, the way
LightCraft and Chromaforge do it. To add a language:

1. copy `airemove/locales/it.json` to `<code>.json` and translate its values, keeping the `{fields}`;
2. add the code and the language's own name to `LANGUAGES` in `airemove/i18n.py`;
3. run `python tools/i18n_check.py`. It lists missing or unused texts and broken placeholders, and `--update` adds
   new texts to every catalog.

## Pull requests

Keep them small and about one thing, and say what you tested, on which system and graphics card.

Text the app shows is written as `_("…")` and needs its Italian line in
[`airemove/locales/it.json`](airemove/locales/it.json): `python3 tools/i18n_check.py --update` adds the new texts for
you to translate, and CI checks that none is missing.

A change in what AI Remove does goes into the guide, in both languages: [GUIDE.md](GUIDE.md) and
[GUIDE.it.md](GUIDE.it.md). [README.md](README.md) and [README.it.md](README.it.md) are the short presentation: they
change together, and only when what they say does.

## Packages, releases and the web page

Build the release zips into `dist/` and check them:

```bash
python tools/build_dist.py
python tools/check_dist.py
```

Releases are built by GitHub Actions (`.github/workflows/release.yml`). Set `VERSION` in `airemove/system.py`, then
push a tag `v<VERSION>`: the workflow builds the four packages from the tag, checks them, writes `SHA256SUMS` and
attaches everything to a draft release. Write its notes on GitHub, then publish it.

The web page goes online by itself when a change to `site/` reaches `main` (`.github/workflows/pages.yml`).

## Security

For a security problem, don't open an issue: see [SECURITY.md](SECURITY.md).
