# Test package marker. Importing the package isolates the suite from data/excelcv.db and
# from Gemini under either runner: pytest, or `python -m unittest discover -s tests`.
from tests import conftest  # noqa: F401
