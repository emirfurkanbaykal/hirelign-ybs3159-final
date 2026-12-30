"""Which test files are slow: the ``slow`` and ``fast`` markers come from this list.

The list is the measurement of S8-0 (``pytest --durations=0``, the files whose tests add up to more
than three seconds): the real PDF engine, the whole API through the test client, the Streamlit
``AppTest`` pages, and the tests that start another program. Everything else is ``fast``: a run of
``pytest -m fast`` takes about a sixth of the full run and still covers the logic of every module.

A file is added to the list when it becomes slow; ``tests/test_speed_markers.py`` fails when a name
here no longer exists. The full run (no ``-m``) stays the gate before a push.
"""

from pathlib import PurePosixPath

SLOW_FILES = frozenset(
    {
        "tests/test_pdf_render.py",
        "tests/test_frontend_results_app.py",
        "tests/test_match_api.py",
        "tests/test_match_failure_set.py",
        "tests/test_frontend_references_app.py",
        "tests/test_cv_upload_api.py",
        "tests/test_frontend_match_app.py",
        "tests/test_auth_api.py",
        "tests/test_frontend_contract.py",
        "tests/test_frontend_editor_v2_app.py",
        "tests/test_frontend_editor_app.py",
        "tests/test_consent_api.py",
        "tests/test_frontend_app.py",
        "tests/test_frontend_attested.py",
        "tests/test_render_api.py",
        "tests/test_render_full_cv.py",
        "tests/test_repository_typing.py",
        "tests/test_frontend_privacy_app.py",
        "tests/test_account_erasure_api.py",
        "tests/test_cover_letter_service.py",
        "tests/test_cv_upload_disk.py",
        "tests/test_render_pdf_script.py",
        "tests/test_create_user_script.py",
        "tests/test_frontend_whole_flow.py",
        "tests/test_harvard_pagination.py",
    }
)
SLOW_FOLDERS = ("tests/integration/",)  # the ATS round trip and the fidelity run: real PDFs


def is_slow(path: str) -> bool:
    """Is this test file (a path from the project folder, with ``/``) one of the slow ones?"""
    name = PurePosixPath(path).as_posix()
    return name in SLOW_FILES or name.startswith(SLOW_FOLDERS)
