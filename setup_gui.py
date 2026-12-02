"""Build the GUI edition as a Windows executable with cx_Freeze.

Same build system as upstream setup.py, only the entry script differs:
upstream builds main.py -> DouK-Downloader.exe, this builds
gui.py -> DouK-GUI.exe. Run on Windows (or via the GitHub Actions
workflow .github/workflows/build-gui-exe.yml):

    uv run python setup_gui.py build_exe --build-exe dist/DouK-GUI
"""

from cx_Freeze import Executable, setup

build_exe_options = {
    "packages": [
        "rich",
        "uvicorn",
        "websocket",
    ],
    "include_files": [
        ("locale", "locale"),
        ("static", "static"),
    ],
    "include_msvcr": True,
}

executables = [
    Executable(
        script="gui.py",
        icon="./static/images/DouK-Downloader",
        target_name="DouK-GUI",
        base="Win32GUI",
    )
]

setup(
    name="DouK-GUI",
    options={"build_exe": build_exe_options},
    executables=executables,
)
