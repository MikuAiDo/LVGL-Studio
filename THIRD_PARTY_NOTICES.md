# Third-party notices

This project uses and vendors the following dependencies. The Windows build is
tested with the versions listed below.

## LVGL

- Version: **9.2.2**
- Project: https://github.com/lvgl/lvgl
- License: MIT
- License text: `third_party/lvgl/LICENCE.txt`
- Location: `third_party/lvgl`

Only the files needed to build the LVGL library and its SDL/preview drivers are
kept in this repository. The upstream project remains the copyright holder.

## SDL2

- Version: **2.32.10** (MinGW x64 development package)
- Project: https://github.com/libsdl-org/SDL
- License: zlib
- License text: `third_party/SDL2/LICENSE.txt`
- Location: `third_party/SDL2`

Used by the legacy command-line SDL simulator (`lvgl_sim`). The Studio preview
engine is headless and does not open an SDL window.

## PySide6 / Qt

- Version: **PySide6 6.12** (installed separately with pip)
- Project: https://pypi.org/project/PySide6/ and https://www.qt.io/
- License: LGPLv3 / GPLv3 / commercial, depending on use
- The project does not vendor Qt source; it uses the locally installed PySide6
  wheel. If you redistribute a packaged Studio application, you are responsible
  for complying with Qt/PySide6 licensing.

## Legacy simulator toolchain

Earlier Windows simulator packages included the following offline compiler tools. The layout editor package includes the LVGL license.

- MinGW-w64 GCC/G++ 13.1.0 (GPLv3 with GCC Runtime Library Exception)
- CMake 4.3.1 (BSD-3-Clause)
- Ninja 1.13.2 (Apache-2.0)

These are command-line build tools invoked by Studio to compile the user's C UI.
Source code and license texts are available from their upstream projects:

- https://gcc.gnu.org/
- https://cmake.org/
- https://ninja-build.org/

The source launch mode (`run_studio.bat`) does not bundle these tools; it uses
the developer's installed toolchain.

## Python

- Python 3 is required to run the Studio shell.
- License: PSF License.
- Python is not bundled; it is expected on the developer machine.

## Fonts

The sample UI uses LVGL's built-in Montserrat fonts, distributed as part of
LVGL. Studio does not bundle proprietary fonts. If you copy fonts generated for
your device into `user_app/`, make sure their license allows redistribution.

## Image processing

[Pillow](https://python-pillow.org/) reads images and adapts design references.
It is installed via requirements.txt and included in the Windows portable build.

## Sample code

The Studio host, C preview engine, sample UI, scripts, and documentation in this
repository are provided as a working scaffold for embedded LVGL UI development.
They do not include any proprietary board-support package or SDK code.
