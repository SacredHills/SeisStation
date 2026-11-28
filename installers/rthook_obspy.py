# ObsPy resolves its version file relative to the working directory in a frozen app.
import importlib
import os
import sys

_previous = os.getcwd()
try:
    os.chdir(sys._MEIPASS)
    importlib.import_module("obspy")
finally:
    os.chdir(_previous)
