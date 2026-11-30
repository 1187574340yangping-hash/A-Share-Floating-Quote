import ctypes
import sys
from pathlib import Path

if sys.platform == 'win32':
    library = ctypes.CDLL(str(Path(sys._MEIPASS) / 'tcl86t.dll'))
    library.Tcl_FindExecutable.argtypes = [ctypes.c_char_p]
    library.Tcl_FindExecutable(sys.executable.encode('utf-8'))
