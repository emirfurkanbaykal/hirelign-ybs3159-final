"""Entry point: ``streamlit run frontend/app.py``."""

import sys
from pathlib import Path

# ``streamlit run`` puts this folder on the path, not the project's: add the project's.
ROOT = str(Path(__file__).resolve().parent.parent)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from frontend.ui import main  # noqa: E402

main()
