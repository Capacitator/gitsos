import os
import sys

if __package__ in (None, ""):  # `python3 /path/to/gitsos/gitsos`, from a clone that is not installed
    sys.path[0] = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

from gitsos.cli import main

sys.exit(main())
