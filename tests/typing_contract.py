"""Consumer-side checks for Pyright / Pylance (Python 3.11+)."""
from typing import assert_type

import nuke

read = nuke.nodes.Read()
assert_type(read["file"], nuke.File_Knob)
assert_type(read.knob("file"), nuke.File_Knob)
assert_type(read["colorspace"], nuke.Enumeration_Knob)
assert_type(nuke.root()["OCIO_config"], nuke.Enumeration_Knob)
assert_type(nuke.nodes.Blur()["size"], nuke.WH_Knob)

read.knob("file").fromUserText("plate.####.exr 1-10")
