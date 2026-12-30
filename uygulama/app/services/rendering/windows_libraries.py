"""On Windows, find the MSYS2 libraries WeasyPrint needs (kept apart from ``pdf.py``, which may not
touch the file system).

Without this the server needed ``WEASYPRINT_DLL_DIRECTORIES`` in the terminal that started it: a
server started from another terminal could make no PDF and said "service unavailable".
"""

import os

# Where MSYS2 puts the Pango libraries.
WINDOWS_LIBRARY_FOLDERS = (r"C:\msys64\ucrt64\bin", r"C:\msys64\mingw64\bin")


def find_windows_libraries(
    folders: tuple[str, ...] = WINDOWS_LIBRARY_FOLDERS, *, windows: bool | None = None
) -> str | None:
    """Point WeasyPrint at the first MSYS2 folder that exists, unless someone set one already.

    Returns the folder used, or None (not Windows, or no folder found).
    """
    if not (os.name == "nt" if windows is None else windows):
        return None
    if os.environ.get("WEASYPRINT_DLL_DIRECTORIES"):
        return os.environ["WEASYPRINT_DLL_DIRECTORIES"]
    for folder in folders:
        if os.path.isdir(folder):
            os.environ["WEASYPRINT_DLL_DIRECTORIES"] = folder
            return folder
    return None
