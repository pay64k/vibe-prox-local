# Prox Local

### Screenshots

| Library | Upscale |
| --- | --- |
| ![Prox Local Library tab with card grid and single-card preview](./screenshots/library.png) | ![Prox Local Upscale tab with the AI upscale queue](./screenshots/upscale.png) |
| *Browse the card library grid and preview the selected card, cycling through original and upscaled variants.* | *Queue images for local CPU AI upscaling and track per-image progress.* |
| Arrange | Export |
| ![Prox Local Arrange tab with the print-sheet preview and card table](./screenshots/arrange.png) | ![Prox Local Export tab with tinted sheet preview and PDF export controls](./screenshots/export.png) |
| *Arrange cards on the printable sheet, drag them between slots, and pick each card's upscale model.* | *Preview the CMYK tint exactly as exported and print the sheet to PDF.* |

Prox Local is a PySide6 desktop application for arranging local card images into print-ready PDF sheets. It runs on your computer and does not require a web service.

- Import local images with the Library's **Import local images** button or drop image files onto the Library workspace. Files dropped elsewhere are not imported. In Arrange → Cards, manage cards and drag them in the preview to reorder them.
- Use the Arrange sidebar's Cards, Page, and Finish tabs for card management and print settings. Project actions and details (name, description, and decklist URL) are in the always-visible Project panel on the left.
- Use **Save project as** in the Project panel to choose a new project filename. The decklist editor in that panel is also the saved project decklist; there is no duplicate decklist field.
- Save As suggests a normalized filename from the project name.
- Unsaved changes are confirmed before opening another project or exiting.
- Set copy counts and arrange cards in a live sheet preview.
- Adjust card and paper sizes, spacing, bleed, cut lines, and other print settings. Black cut lines continue to the page edge, skipping occupied cards and running through empty slots. Default-on lime-green marks prolong them 5 mm onto exposed card corners, including corners above incomplete rows; an optional checkbox adds green marks to every card. Both settings are in Arrange → Finish.
- Save and reopen projects, or export print-ready PDFs.
- PDF export suggests the saved project filename as the PDF basename. Unsaved projects suggest `unsaved-project.pdf`.
- After a successful PDF export, choose **Open file**, **Open folder**, or **OK**.
- Use the main **Library**, **Upscale**, **Arrange**, and **Export** tabs to move images through the print workflow.
- On first launch, start a quick tour in Library, open decklist guidance in Arrange, or explore on your own. Use the header's **Tutorials** button to revisit the tour or jump to a workflow step.
- The header shows the unsaved-changes indicator followed by the current project name, then icon buttons for Undo, Redo, and Save (also available with Ctrl+Z, Ctrl+Y, and Ctrl+S). The Save button and active workflow tab use the same periwinkle accent as **Fetch card images**, while inactive tabs sit as recessed slots. The workflow selector pairs open-book, ×4, card-arrangement, and folded-sheet icons with Library, Upscale, Arrange, and Export. The persistent Project panel sits to the left of the workflow tabs and console, spans their full height, and stays visible across tabs. The Library, Upscale, Arrange, and Export keep their details or controls on the right; drag rounded handles to resize panels and the bottom console. Window size and panel sizing are restored on the next launch.
- Open the header's cog-wheel **Settings** button to choose the default upscale engine, install local CPU AI models, or change the card-library folder. SPAN Nomos Uni (4×) is the default engine until you choose another; your choice is remembered between launches and is used for new upscale jobs and as the preferred arranger output when available.
- The three-card pink-and-violet logo appears in the app header and as the Windows executable icon.
- The always-visible **Project** panel on the left holds New/Open/Save actions, project name/description/decklist URL, and the decklist editor. Paste a Limitless-format decklist there; editing it automatically syncs Arrange and fetches missing Limitless images. Use the **Basic Energy printing** dropdown below **Fetch card images** to keep the decklist's versions or select HeartGold & SoulSilver (HS), Full Bling, Mega Evolution (MEE), or Scarlet & Violet (SVE); the choice also applies when syncing the current decklist. Changes in Arrange update the decklist. Non-Limitless images use rows in the form `@local <quantity> <JSON-quoted absolute image path>`, for example `@local 2 "C:\\Cards\\example.png"`. Use **Send to upscale** to queue deck images. Search Library card filenames and browse larger thumbnails in a grid; a pink checkmark, 30% transparent, identifies images with an available upscaled version. Select a card and use the preview arrows to compare its original with all available model outputs; the zoom level stays unchanged while cycling versions. The details pane shows image dimensions, category, upscale state/model, and file paths. Drag the divider between preview and details to resize them.
- Use **Refresh library** after adding, removing, or changing files directly in the card-library folder. It checks for changes in the background and updates only affected thumbnails.
- Right-click a Library card for **Add to decklist**, **Upscale**, **Delete**, **Open original**, and **Open upscaled** actions. Add, upscale, and delete apply to all selected cards; open actions use the card under the pointer. Right-click menus highlight the choice under the pointer.
- Queue library images for local CPU AI upscaling with Real-ESRGAN, UltraSharp, SPAN, and Real-CUGAN models. SPAN includes a 2× anime-focused HFA2k LUDVAE model; Real-CUGAN conservative and no-denoise models support native 2× and 4×. The queue shows overall progress, per-image progress, and elapsed time in `0m00s` format.
- Work through the Upscale queue on the left with progress and queue controls on the right. Choose the default engine and install CPU AI from **Settings**; if CPU AI is not installed yet, the upscale button reads **AI engine missing — click to install** and clicking it opens Settings and starts the installation. Arrange keeps its print preview left and card/page/project controls right; the Export tab keeps its preview left and tint/export controls right.
- Add Library images to the decklist and choose each card's upscaled model in the **Upscaled** table column in Arrange. The **Pixels** column reflects the dimensions of the selected original or upscale. The selection is shown per card, saved with the project, and used in previews and exports; choose **Original** to use the source image. Missing upscales can be queued from Arrange. Drag cards between the sheet's grid slots; dropping onto another card swaps slots, while dropping onto an empty slot moves the card there. Use **Reset all card positions** to restore grid placement.
- Review the print-sheet preview in either Arrange or Export, scrolling over it to change sheets. Hold Ctrl while scrolling over the Export or Library image preview to zoom; the Export tab also supports scrolling between sheets without Ctrl. Both previews have Zoom in, Zoom out, and Reset zoom controls; drag a zoomed image with the mouse to pan. The Export preview shows the selected CMYK tint and optional values footer as they will appear on the exported PDF. Tint is on by default, while printing slider values is off by default; saved presets are supported.

## Run

Install Python 3.15 and the app dependencies, then launch the app:

```powershell
py -3.15 -m pip install -r requirements.txt
py -3.15 prox_local.py
```

With Just installed, `just run` installs the runtime dependencies first, then launches the app. Just uses Python 3.15 by default; set the `PYTHON` environment variable to use another compatible interpreter. Run `just init` to install dependencies without launching. On Windows, you can also double-click `start.bat` after installing the dependencies.

## Build executable

The release version is stored in [VERSION](VERSION). On Windows, run `just build` to install runtime and build dependencies, then package the app with PyInstaller. The build runs `just init` first and includes the version in the release folder and executable name, such as `dist/ProxLocal-1.0.0/ProxLocal-1.0.0.exe`. The branded three-card logo is included in the app and embedded as the executable icon.

To create the Windows installer, install Inno Setup 6 (`winget install --id JRSoftware.InnoSetup`) and run `just installer`. It runs `just build`, then compiles [installer.iss](installer.iss) into `dist/ProxLocal-<version>-Setup.exe`. The installer is per-user (no administrator rights needed), installs to `%LOCALAPPDATA%\Programs\ProxLocal`, adds Start Menu and optional desktop shortcuts, and associates `.proxlocal.json` project files so double-clicking a project opens it in Prox Local. During setup you can optionally check **Download and install CPU AI upscale engines** (weights are fetched from GitHub and Hugging Face); leaving it unchecked skips the large download, and the engines can be installed later from the app's **Settings** → **Install CPU AI**. Pull-request workflows compile the installer against the test build as a check, and releases publish the installer executable alongside the zip.

To publish a release, push a tag matching the version with a `v` prefix (for example, `v1.0.0`). GitHub Actions checks that the tag matches `VERSION`, runs the tests, builds the Windows executable, and attaches a zip of the packaged app and the `ProxLocal-<version>-Setup.exe` installer to the GitHub Release.

## Tests

Run the saved regression tests with:

```powershell
py -3.15 -m unittest discover -s tests -v
```

Or, with Just installed, run `just test`.

## Code layout

- `prox_local.py` is the desktop launcher and compatibility entry point.
- `prox_local_core/config.py` and `rendering.py` contain card settings, layout calculations, and image/PDF rendering.
- `prox_local_core/ui.py`, `theme.py`, and `preview.py` contain the window widgets, dark styling, and preview interactions.
- `prox_local_core/library.py`, `projects.py`, and `exporting.py` contain card management, project persistence, and PDF export.
- `prox_local_core/library_workflow.py`, `upscaler_workflow.py`, `tint_workflow.py`, and `tinting.py` implement the integrated workflow tabs.
- `prox_local_core/upscaler/` contains the migrated library, decklist, Limitless-import, image-engine, and CPU AI modules.
- `prox_local_core/app.py` composes those responsibilities into the application class.

## Included features

- Import local images into the Library individually or drop image files onto the Library workspace. In Library, use **Add to decklist** to add selected images to the project without leaving Library; arrange cards by dragging them on the preview.
- Clear all cards in one confirmed action; this change can be undone.
- Set standard/custom card dimensions, paper size, orientation, margins, card gap, and individual row/column offsets in millimeters.
- Automatically paginate and export at a selectable DPI with page-level progress feedback; PDF exports can be cancelled without replacing an existing PDF. Preview sheets are cached and prefetched in the background for responsive browsing. Scroll over the preview to change sheets; start PDF export in the Export tab.
- Export warns about image resolution only when an image is more than 10% below the pixel dimensions required at the selected DPI.
- The integrated image library copies local originals, fetches Limitless card art, records upscale engine metadata, and sends selected files to Upscale or Arrange.
- Local CPU AI models create PNGs with Real-ESRGAN, UltraSharp, NomosUni SPAN, and Real-CUGAN. SPAN also includes a 2× HFA2k LUDVAE anime model; Real-CUGAN adds conservative and no-denoise models at native 2× and 4×. AI runtimes and weights are installed on request; inference runs locally after setup.
- Export applies a CMYK overlay and optional printed tint values by default; tint can be turned off in Export. Tint presets are stored in `%LOCALAPPDATA%\\ProxLocal\\tint-presets.json`.
- Enable **Debug mode** in Finish → Print Options to add technical dimension marks to exported PDFs, including card trim and overall sizes, bleed, gaps, and total layout size; previews are unchanged.
- Save and reopen project files (`.proxlocal.json`).
- The card library shows each card's quantity. Right-click a card in the preview to set 1–4 copies or choose a custom amount from 5–60. Duplicate or remove cards, reorder them in the preview, and use undo/redo shortcuts.
- Images are scaled up or down to fill the card while preserving their aspect ratio; mismatched image proportions are center-cropped, and low-resolution images may look soft when enlarged. Configure edge-extended bleed outside the unchanged trim size, cut lines, and rounded corners.
- Sort by name and export print-ready PDF sheets with cut lines.
- Use the fixed dark charcoal theme with periwinkle controls and a pink PDF export action.
- Buttons use beveled raised/inset lighting while retaining their existing colors. Colored buttons use matching diagonal gradients in their pink or periwinkle palette; hover changes immediately, while pressing adds no visual highlight or animation.

New projects default to 0 mm margins, 0 mm card gap, 0 mm row/column offsets, 1 mm bleed, 1200 DPI, and 10 px cut lines. Export supports 72–1200 DPI; outside-only cut lines extend to the paper edges. Cut-line width is adjustable from 1–20 px.

Projects reference the original image files by path; keep those files available when reopening a project. The card-library root defaults to `%LOCALAPPDATA%\\ProxLocal\\Card Library` and can be changed in **Settings**. Project cards use an upscaled image when its saved path is available and otherwise fall back to the original.

For maintained architecture and behavior details, see [PROJECT_GUIDE.md](PROJECT_GUIDE.md).
Real-ESRGAN and PDF rendering notices are in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Shortcuts

- `Ctrl+O`: import images
- `Ctrl+S`: save project
- `Ctrl+Shift+S`: save project as
- `Ctrl+E`: export PDF
- `Ctrl+Z` / `Ctrl+Y`: undo / redo card edits
- `Delete`: remove selected card
