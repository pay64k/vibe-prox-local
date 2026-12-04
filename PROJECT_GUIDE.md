# Prox Local Project Guide

This is the maintained project reference for future development. Keep it current whenever application behavior, defaults, architecture, project data, or development workflows change. Record durable decisions and current behavior here; do not turn it into a dated session log.

## Purpose and platform

Prox Local is a Python desktop application for arranging local card images into print-ready PDF sheets. It runs locally on Windows and is not a website or web service.

Launch with `py -3.15 prox_local.py` or `start.bat`; with Just installed, `just run` runs `just init` first to install runtime dependencies from `requirements.txt`. Just uses Python 3.15 by default for install, run, test, and build recipes; set `PYTHON` to override the interpreter. Run `just init` alone to install dependencies without launching. On Windows, Just runs recipes with PowerShell and does not require a POSIX `sh`. Run tests with `py -3.15 -m unittest discover -s tests -v` or `just test`. On Windows, `just build` also runs `just init`, installs `requirements-build.txt`, and creates a versioned PyInstaller build in `dist/ProxLocal-<version>/`.

## Architecture

- `prox_local.py`: PySide6 desktop launcher and compatibility exports.
- `prox_local_core/app.py`: Qt main window, application state, shortcuts, saved window/splitter geometry, and composition of workflow mixins.
- `prox_local_core/config.py`: app name/version, defaults, card and paper dimensions, grid layout, and position validation. The root `VERSION` file is the single release-version source and is included in PyInstaller builds.
- `.github/workflows/release.yml`: pull requests run tests and build the Windows executable; a matching `v<VERSION>` tag additionally packages it and publishes a GitHub Release.
- `prox_local_core/ui.py`, `theme.py`: PySide6 widgets, the persistent app header/console, and the fixed dark theme.
- `prox_local_core/splitters.py`: resizable panel splitters with rounded, custom-painted handles.
- `prox_local_core/preview.py`: Qt preview widget, rendering jobs, caching, scrolling, hit testing, and card dragging.
- `prox_local_core/rendering.py`: image preparation, card/page rendering, bleed, and cut lines.
- `prox_local_core/debug_dimensions.py`: technical-drawing annotations used on PDF exports when Debug mode is enabled.
- `prox_local_core/exporting.py`: asynchronous PDF export and Qt progress dialog.
- `prox_local_core/projects.py`: project open/save.
- `prox_local_core/library.py`: image import, card table, and per-card upscaled-image selection.
- `prox_local_core/library_workflow.py`: persistent image library, Limitless/local imports, per-card original/upscale preview carousel, image details, and transfers to other tabs.
- `prox_local_core/upscaler/`: integrated CardSharp library, model-specific upscale file paths, decklist, Limitless download, image-engine, and local CPU AI runtime modules.
- `prox_local_core/upscaler_workflow.py`: upscaling queue, per-image status/progress/timing, CPU AI installation, and library refresh.
- `prox_local_core/tint_workflow.py`, `tinting.py`: CMYK controls, preset persistence, and vector-overlay PDF tinting through PyMuPDF.
- `tests/test_app.py`, `tests/test_rendering.py`: application and rendering regression tests.
- `tests/upscaler/`, `tests/exporter/`: migrated image-library/upscaling regressions and PDF tint/export workflow tests.

The desktop UI uses PySide6 6.12 or newer and PyMuPDF for optional PDF tinting; `rendering.py` and the project file format remain independent of the GUI toolkit. PySide6 offers LGPLv3/GPL/commercial licensing and PyMuPDF is offered under AGPL or commercial terms; review the applicable terms and preserve required notices when redistributing builds. Keep changes in the existing modules when practical and preserve the separation between UI, layout, rendering, preview, project persistence, and export.

## Layout and print behavior

- New-project defaults: 0 mm margins, 0 mm card gap, 0 mm row/column offsets, 1 mm bleed, 1200 DPI, and 10 px cut-line width.
- Export DPI range: 72–1200. Cut-line width range: 1–20 px.
- Card gap is the shared gap between grid slots. Row/column offsets are separate positional adjustments, not per-boundary gap amounts.
- In the Page tab, **Adjust row/column offsets…** opens numeric controls in millimeters for each grid row and column. Each offset moves the whole row/column from its normal position: positive moves columns right and rows down; negative moves them left/up.
- Row and column offsets apply by index on every page. Missing offset entries mean 0 mm; new projects show all offsets as 0 mm. Offsets are saved in project settings.
- `layout_for` calculates the positions shared by rendering and preview hit testing. It rejects layouts where offsets make rows/columns overlap or move cards outside paper margins.
- Images are scaled up or down to fill card bounds, preserving aspect ratio with a centered crop where needed; low-resolution images may appear soft when enlarged. Bleed extends image pixels outside the unchanged trim size. Cut lines are outside-only and extend toward paper edges only in the direction of the corresponding outside edge; they must not cross neighboring card artwork. Preview scales line width to its preview DPI.
- Cut lines are enabled by default with a 10 px width; their width range is 1–20 px.
- Finish → Print Options includes a default-off **Debug mode** setting. When enabled, exported PDF pages show per-card trim and overall dimensions, bleed, horizontal/vertical gaps, and total active-layout dimensions, with small bleed/gap spans enlarged as leader-connected callouts. The dimension marks are drawn in the top and left areas of the sheet and are not added to previews. The setting is saved in project files; older files use the default-off setting.
- PDF export is suggested with the same basename as the saved project file, in the project file's directory, with `.pdf` as the extension. Unsaved projects use `unsaved-project.pdf` regardless of project-name text.
- Other settings include card dimensions/presets, paper and orientation, rounded corners, and sorting.

## Workflow tabs, projects, and interaction

- The main window has four workflow tabs: Library, Upscaler, Arranger, and Exporter. The full-width top row holds Prox Local branding at the left and workflow tabs beside it. A timestamped console stays below the tabs and aggregates status messages from each workflow; a vertical rounded-handle splitter lets the user resize it. Side-by-side panels in every workflow use horizontal rounded-handle splitters: the Library grid, Upscaler queue, Arranger preview, and Exporter preview are on the left, while card details or workflow controls are on the right. The Library's card preview and detail area are separated by a vertical rounded-handle splitter. Splitter panels have no imposed minimum size and may be collapsed completely. Window geometry and all six splitter states are saved in `%LOCALAPPDATA%\\ProxLocal\\ui-state.ini` and restored at startup.
- The Library imports local image files into the card library or fetches full-size Limitless card art from pasted decklists. It presents larger thumbnails in a selectable grid with a case-insensitive filename search; a pink check badge, drawn at 30% transparency, marks images with any available model-specific upscale. Adjacent left/right preview controls cycle through the original and all upscaled variants for the selected card. Its title, controls, and status align with the workspace edges, and the title has 14 px top spacing. Selecting a card shows image dimensions, category, upscale state/model, and original/upscaled file paths. The open, transfer, and delete actions are grouped in the right-hand sidebar panel below the preview/details area. Open actions launch the corresponding image in the system image viewer; transfer actions queue it for upscaling or send it to the Arranger. Delete selected asks for confirmation, then deletes selected originals and all associated upscaled versions.
- The Upscaler accepts Library selections and reports overall progress, per-image progress/state, and elapsed processing time. It uses 4× Detail, Smooth, and Pixel art filters; local CPU Real-ESRGAN General/Anime and UltraSharp models; 4× NomosUni and 2× HFA2k LUDVAE SPAN models; and Real-CUGAN Conservative/No-denoise models at native 2× or 4×. New AI model outputs use model-specific filenames so variants can coexist with the original 4× output.
- The Arranger manages copy counts and print layout. Its **Upscaled** table column selects Original or an available model output independently for each card and displays the selected model; **Pixels** shows the dimensions of the currently selected image. The selection is preserved when more model outputs are generated or the same library card is sent again. The selected path is saved as `upscaled_path` in the project; preview and export use it while it exists, otherwise they fall back to the original. Export warns about cards without an available upscale.
- The Exporter shows a live print-sheet preview that follows Arranger's current page and supports scrolling between sheets. When tint is enabled, the preview shows the same CMYK-derived RGB overlay, opacity, and optional slider-values footer as the PDF export. The PDF uses a transparent vector overlay. Tint is off by default. Saved presets are stored under `%APPDATA%\\ProxLocal\\tint-presets.json`; an earlier PDF CMYK Tint preset file is read and migrated.
- Import images individually, from folders, or by dragging files/folders from Windows Explorer into the Arranger.
- The card library shows each card's quantity. Cards can be reordered by dragging in preview, duplicated, or removed. Right-click a preview card to set 1–4 copies or a custom amount from 5–60. **Clear all cards** asks for confirmation and is undoable.
- Projects use `.proxlocal.json` files and reference source images by path. Keep the image files available when reopening a project.
- New project entries can also store `upscaled_path`; older project files without it continue to use their original image path. Missing upscale files fall back to originals.
- The card-library root defaults to `%LOCALAPPDATA%\\ProxLocal\\Card Library`, saved in `%LOCALAPPDATA%\\ProxLocal\\library.json`. A previous CardSharp library configuration is reused. An earlier CPU AI runtime under `%LOCALAPPDATA%\\CardSharp\\ai` is reused when present; otherwise the CPU runtimes and AI models are installed under `%LOCALAPPDATA%\\ProxLocal\\ai`. Library selection prefers an available 4× output and falls back to 2×.
- Opening older project files without row/column offset arrays uses zero offsets. Legacy crop, rotation, and card-back fields are ignored; saved copy counts are retained. Legacy trim-mark settings are migrated to cut-line settings. New project files store each image path and copy count.
- Undo/redo applies to card edits.

## Preview and export engineering

- Arranger and Exporter display synchronized print-sheet previews; only the Arranger canvas handles card dragging and hit testing. The Exporter sheet and Library image previews support centered 1.25× zoom in/out steps between fit-to-view and 4× through buttons or Ctrl+wheel, Reset zoom, and left-button drag panning constrained to the image bounds; the Arranger remains fit-to-view. Exporter zoom levels rerender the sheet at a matching DPI asynchronously instead of scaling a fit-resolution raster. Exporter preview cache keys include active tint values and zoom scale, and tint compositing plus its optional footer are applied to the preview image before display. Preview pages render asynchronously, with background prefetching and bounded caches. Qt widgets and `QPixmap` objects must only be accessed on the Qt main thread; workers return Pillow images through a queue polled by `QTimer`.
- Preview page cache keys must remain hashable when settings or layout data include lists.
- PDF pages render at the selected export DPI. Export runs in a background worker; progress/error events go through a queue and Qt updates happen on the main thread. The progress dialog can cancel between rendered pages; output is written to a temporary directory and replaces the destination only after rendering and tinting succeed. Keep the progress dialog responsive and surface failures visibly.
- Image-resolution warnings appear when an image is more than 10% below the required pixel width or height for the selected export DPI; unavailable image files remain warnings.
- Large-image behavior matters. A reported stress case is 60 PNGs at 2944×4096, around 15 MB each. Validate performance changes against large image sets where practical.

## Visual direction

This is a desktop application, not a website. Preserve the existing visual style unless the user asks for a redesign. The user previously rejected unsolicited visual redesigns.
- The top-level workflow tabs keep the existing fixed dark theme, periwinkle controls, and pink primary export action. The header holds the PX brand/version beside compact, pink-filled workflow tabs; the workflow selector occupies 70% of the header's usable width. The Library, Arranger, Upscaler, and Exporter split-panel workspaces align to the page edges; Library heading/actions/status align to the workspace edges, preview panels share consistent padding, and the Exporter controls match the Arranger sidebar padding. The Arranger's right sidebar holds its Cards, Page, Finish, and Actions tabs. The bottom console aggregates timestamped messages from the Library, Upscaler, Arranger, and Exporter statuses and can be resized vertically. Side-by-side workflow panels can be resized horizontally with rounded handles that match the panel corners. The window size and main, Library, Library preview, Upscaler, Arranger, and Exporter splitter sizes persist between launches.
- Print-preview headers show the card count and sheet number, without duplicate per-sheet capacity or grid-dimension text. Scrolling over either canvas changes sheets without previous/next buttons. PDF export and tint controls appear beside the Exporter preview.
- The Actions tab shows project actions first, followed by unboxed project details for name, description, decklist, and decklist URL. New Project prompts before discarding dirty changes and resets cards, settings, metadata, and project-file state to the fresh-project defaults. Open Project and Save Project prompt or persist existing projects; Save Project writes to the current project file; Save Project As opens the save dialog with a normalized suggested filename. The READY/status label remains at the bottom of the tab. These values are saved in the project JSON and restored when reopening it.
- Save As suggests a Windows-safe, lowercase hyphenated filename based on the project name, with `.proxlocal.json` appended; untitled projects default to `untitled.proxlocal.json`.
- Projects are not saved automatically. Opening another project or exiting prompts to save, discard, or cancel changes when the current project is dirty.
- Right-clicking a card in the preview opens the copy-count menu. Left-clicking selects cards and dragging reorders cards in the preview.
- The app always uses its dark theme. Text and row selections use transparent backgrounds so they do not add black or colored highlight blocks behind selected content. Labels and checkbox/radio text use transparent backgrounds rather than inheriting the app canvas fill, and preview pages have no extra black shadow behind the rendered sheet.

## Maintenance

- Update this guide in the same change whenever a durable behavior, default, architecture boundary, project setting, or development command changes.
- Keep `README.md` focused on running the app and user-facing features; link to this guide for implementation and behavior details.
- Keep `justfile` recipes and `requirements-build.txt` in sync when changing run, test, or executable packaging workflows.
- Runtime GUI dependencies are Pillow, PySide6, and PyMuPDF; keep the minimum Qt binding version compatible with the Python version used in the Windows release workflow. The packaged build includes the standalone AI worker file; AI worker, installer, and Real-CUGAN subprocesses do not open console windows on Windows. Installing CPU AI from a packaged app requires the Windows Python launcher and Python 3.11–3.15. CPU AI installation fetches verified Real-ESRGAN, UltraSharp, and SPAN weights, plus the pinned Real-CUGAN Windows CPU bundle.
- Publish releases by manually running the **Release** workflow from the Actions UI. It uses the selected ref and publishes a GitHub Release tagged `v<VERSION>` from the root `VERSION` file.
- Add or update focused tests for behavior changes. Run `python -m unittest discover -s tests -v` before considering a code change complete.
- Keep `.gitignore` focused on generated caches, environments, build/test output, and OS files. Do not ignore user PDFs or project files by default.
