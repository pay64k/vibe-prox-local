# Prox Local

Prox Local is a Windows desktop app for turning trading-card images into print-ready PDF sheets. It is entirely vibe coded.

Its main feature is importing a deck list from Limitless or PTCGL format, then fetching the matching card images automatically.

## Features

1. Import Limitless/PTCGL deck lists and fetch matching card artwork.
2. Manage local card images in a searchable library.
3. Upscale cards locally with Real-ESRGAN, UltraSharp, or SPAN CPU AI models, or use Vulkan GPU upscaling with RealESRGAN General v3, AnimeVideo v3, Nomos8kSC, or HFA2k.
4. Arrange cards, quantities, and print settings in a live sheet preview.
5. Save projects and export print-ready PDFs with cut lines and optional tint.

## Screenshots

### Library

![Prox Local Library tab](./screenshots/library.png)

### Upscale

![Prox Local Upscale tab](./screenshots/upscale.png)

### Arrange

![Prox Local Arrange tab](./screenshots/arrange.png)

### Export

![Prox Local Export tab](./screenshots/export.png)


## Run

Install Python 3.15 and the dependencies, then start the app:

```powershell
py -3.15 -m pip install -r requirements.txt
py -3.15 prox_local.py
```

With Just installed:

```powershell
just run
```

`just init` installs dependencies without launching the app and repairs PySide6 Essentials if QtCore cannot be imported. `start.bat` also launches the app after setup.

AI runtimes and model downloads are optional and can be installed from Settings.
Vulkan GPU upscaling requires a Vulkan-compatible graphics card and current
graphics driver.
Each engine saves a separate output, so the same image can be upscaled with
another model without replacing earlier results.
If a saved upscale engine is no longer supported, the app warns and resets it
to the default engine.

## Shortcuts

- `Ctrl+O`: import images
- `Ctrl+S`: save project
- `Ctrl+Shift+S`: save project as
- `Ctrl+E`: export PDF
- `Ctrl+Z` / `Ctrl+Y`: undo / redo card edits
- `Delete`: remove selected card

Development commands, architecture, behavior details, and build/release procedures are maintained in [PROJECT_GUIDE.md](PROJECT_GUIDE.md). Third-party license notices are in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
