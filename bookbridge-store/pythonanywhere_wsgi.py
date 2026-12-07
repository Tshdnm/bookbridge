"""Contents of the WSGI configuration linked on PythonAnywhere's Web tab."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path.home() / "bookbridge-store"))
from hosted import build_application

application = build_application()
