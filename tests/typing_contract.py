"""Consumer-side checks for Pyright / Pylance (Python 3.11+)."""
from typing import assert_type

import nuke

assert_type(nuke.env, nuke.GlobalsEnvironment)
assert_type(nuke.env["gui"], bool)
assert_type(nuke.env["threads"], int)
assert_type(nuke.env["ExecutablePath"], str)
assert_type(nuke.env.has_key("WIN32"), bool)
assert_type(nuke.env.keys(), list[str])

assert_type(nuke.pluginPath(), list[str])
assert_type(nuke.pluginAddPath(["tools"], addToSysPath=False), None)
assert_type(nuke.pluginAppendPath("icons"), None)
assert_type(nuke.pluginExists("tool"), bool)
assert_type(nuke.plugins(nuke.ALL | nuke.NODIR, "*.py"), list[str])

assert_type(nuke.toolbar("Nodes"), nuke.Menu)
assert_type(nuke.toolbar("Studio", create=False), nuke.Menu | None)
assert_type(nuke.hotkeys(), str)
assert_type(nuke.ToolBar("Studio").addMenu("Tools"), nuke.Menu)
assert_type(nuke.toolbar("Nodes").updateMenuItems(), None)

assert_type(nuke.toNode("preferences"), nuke.Node)

read = nuke.nodes.Read()
assert_type(nuke.scriptReadText("Blur {}"), None)
assert_type(nuke.nodePaste("nodes.nk"), nuke.Node | None)
assert_type(read.screenWidth(), int)
assert_type(read.screenHeight(), int)
assert_type(read.showControlPanel(forceFloat=True), None)
count = nuke.Int_Knob("count")
assert_type(count.setRange(1, 10), None)
assert_type(count.minimum(), float)
assert_type(count.value(), int)
assert_type(count.getKeyList(), list[int])
assert_type(count.animation(0), nuke.AnimationCurve | None)
assert_type(read["first"].max(), float)
assert_type(nuke.createNode("Read").knob("last"), nuke.Int_Knob)
assert_type(nuke.createNode("Blur").knob("size"), nuke.WH_Knob)
assert_type(nuke.nodes.Write()["last"], nuke.Array_Knob)
assert_type(nuke.nodes.Group(), nuke.Group)
assert_type(nuke.createNode("Group"), nuke.Group)
assert_type(nuke.filename(read, nuke.REPLACE), str | None)
assert_type(read.knob("proxy"), nuke.File_Knob)
assert_type(nuke.root()["project_directory"], nuke.File_Knob)
assert_type(read["file"], nuke.File_Knob)
assert_type(read.knob("file"), nuke.File_Knob)
assert_type(read["colorspace"], nuke.Enumeration_Knob)
assert_type(nuke.root()["OCIO_config"], nuke.Enumeration_Knob)
assert_type(nuke.nodes.Blur()["size"], nuke.WH_Knob)
assert_type(nuke.nodes.Write().knob("compression"), nuke.Enumeration_Knob | None)
assert_type(nuke.createNode("Write")["dw_compression_level"], nuke.Array_Knob)

read.knob("file").fromUserText("plate.####.exr 1-10")

created = nuke.createNode("Read")
assert_type(created["frame"], nuke.String_Knob)
assert_type(read.knob("frame_mode"), nuke.Enumeration_Knob)
assert_type(created.knob("auto_alpha"), nuke.Boolean_Knob)
assert_type(created["file"], nuke.File_Knob)
assert_type(created.knob("file"), nuke.File_Knob)
created["file"].fromUserText("plates/shot.####.exr 1001-1012")

assert_type(nuke.root()["format"], nuke.Format_Knob)
assert_type(nuke.root().knob("proxy_format"), nuke.Format_Knob)
assert_type(nuke.root()["render_mode"], nuke.Enumeration_Knob)

assert_type(nuke.nodes.Viewer(), nuke.Viewer)
assert_type(nuke.createNode("Viewer"), nuke.Viewer)
assert_type(nuke.activeViewer(), nuke.ViewerWindow | None)

assert_type(nuke.thisNode(), nuke.Node)
assert_type(nuke.thisKnob(), nuke.Knob | None)

assert_type(nuke.createNode("Write")["mov_prores_codec_profile"], nuke.Enumeration_Knob)
assert_type(nuke.nodes.Write().knob("mov64_audiofile"), nuke.File_Knob | None)
