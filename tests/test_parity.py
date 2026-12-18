"""The same assertions run under stock Nuke -t and the installed wheel."""
import hashlib
import io
import json
import shutil
import subprocess
import sys
import unittest
from tempfile import TemporaryDirectory
from pathlib import Path

import nuke
import nukescripts


def menu_digest(items):
    return hashlib.sha256("\n".join(items).encode("utf-8")).hexdigest()


class EnvironmentBehavior(unittest.TestCase):
    def test_environment_contents(self):
        env = nuke.env
        self.assertIs(type(env), nuke.GlobalsEnvironment)
        self.assertNotIsInstance(env, dict)
        flags = {"64bit", "ExternalPython", "LINUX", "MACOS", "PluginsVerbose", "WIN32",
                 "assist", "gui", "hiero", "hieroNuke", "hieroStudio", "indie", "interactive",
                 "nc", "nukex", "ple", "studio"}
        expected = {
            "ARCHITECTURE", "ExecutablePath", "NukeLibraryPath", "NukeVersionDate",
            "NukeVersionMajor", "NukeVersionMinor", "NukeVersionPhase", "NukeVersionPhaseNumber",
            "NukeVersionRelease", "NukeVersionString", "PluginExtension", "numCPUs", "threads",
        } | flags
        if nuke.NUKE_VERSION_MAJOR == 17:
            expected.add("VFXReferencePlatform")
            self.assertEqual(env["VFXReferencePlatform"], 2025)
        self.assertEqual(env.keys(), sorted(expected))
        self.assertEqual(len(env), len(expected))
        self.assertEqual(env.items(), [(k, env[k]) for k in sorted(expected)])
        self.assertEqual(env.values(), [env[k] for k in sorted(expected)])
        self.assertEqual(repr(env), repr(dict(env)))
        for key in flags:
            self.assertIs(type(env[key]), bool, key)
        self.assertIs(env["gui"], nuke.GUI)
        self.assertIs(env["interactive"], nuke.INTERACTIVE)
        self.assertTrue(env["interactive"])
        self.assertEqual(env["numCPUs"], nuke.NUM_CPUS)
        self.assertEqual(env["threads"], nuke.THREADS)
        self.assertEqual(env["ExecutablePath"], nuke.EXE_PATH)
        self.assertEqual(env["PluginExtension"], nuke.PLUGIN_EXT)
        self.assertIsNone(env["NukeVersionPhase"])
        self.assertEqual(nuke.NUKE_VERSION_PHASE, "")
        self.assertEqual(env["NukeVersionPhaseNumber"], nuke.NUKE_VERSION_PHASENUMBER)
        self.assertEqual(env["NukeVersionDate"], nuke.NUKE_VERSION_DATE)
        self.assertEqual(env["NukeVersionString"], nuke.NUKE_VERSION_STRING)
        if sys.platform == "win32":
            self.assertTrue(env["WIN32"])
            self.assertFalse(env["MACOS"] or env["LINUX"])
            branch = f"{nuke.NUKE_VERSION_MAJOR}.{nuke.NUKE_VERSION_MINOR}"
            self.assertTrue(nuke.EXE_PATH.endswith(f"/Nuke{branch}.exe"))
            self.assertEqual(env["NukeLibraryPath"], nuke.EXE_PATH.rsplit("/", 1)[0]
                             + f"/nuke-{branch}.{nuke.NUKE_VERSION_RELEASE}.dll")

    def test_environment_access(self):
        env = nuke.env
        with self.assertRaisesRegex(RuntimeError, r"^already initialised\.$"):
            nuke.GlobalsEnvironment()
        self.assertTrue(env.has_key("gui"))
        self.assertTrue(env.__contains__("gui"))
        self.assertFalse(env.has_key("missing"))
        self.assertIs(env.get("gui", "fallback"), nuke.GUI)
        self.assertIsNone(env.get("NukeVersionPhase", "fallback"))
        self.assertIsNone(env.get("missing"))
        self.assertEqual(env.get("missing", "fallback"), "fallback")
        with self.assertRaisesRegex(TypeError, "argument 2 must be str, not bool"):
            env.get("gui", False)
        with self.assertRaisesRegex(TypeError, "argument 1 must be str, not int"):
            env.has_key(2)
        with self.assertRaisesRegex(TypeError, "not iterable"):
            "gui" in env
        with self.assertRaises(TypeError):
            list(env)
        with self.assertRaises(AttributeError):
            env.copy()
        with self.assertRaisesRegex(KeyError, "key not found: missing"):
            env["missing"]
        with self.assertRaisesRegex(KeyError, "key not found: missing"):
            env["missing"] = 1
        with self.assertRaisesRegex(TypeError, "expected a string object, int found"):
            env["NukeVersionString"] = 1
        for key in env.keys():
            if key not in {"threads", "PluginsVerbose"}:
                with self.assertRaisesRegex(ValueError, "^read only variable$"):
                    env[key] = env[key]

    def test_environment_writes(self):
        env = nuke.env
        for key in ("threads", "PluginsVerbose"):
            self.addCleanup(env.__setitem__, key, env[key])
        initial = nuke.THREADS, env["numCPUs"]
        for value in (1, 0, False, "False", "", None):
            env["PluginsVerbose"] = value
            self.assertIs(env["PluginsVerbose"], bool(value))
        for value in (True, 0, -1, 3):
            env["threads"] = value
            self.assertIs(type(env["threads"]), int)
            self.assertEqual(nuke.tcl("set threads"), str(int(value)))
        self.assertEqual(nuke.tcl("set threads 2"), "2")
        self.assertEqual(env["threads"], 2)
        with self.assertRaisesRegex(RuntimeError, "variable must have integer value"):
            nuke.tcl("set threads abc")
        self.assertEqual(env["threads"], 2)
        self.assertEqual((nuke.THREADS, env["numCPUs"]), initial)


class ReferenceBehavior(unittest.TestCase):
    def setUp(self):
        nuke.scriptClear()

    def test_tile_color(self):
        self.assertIsNone(nuke.root().knob("tile_color"))
        self.assertIsNone(nuke.toNode("preferences").knob("tile_color"))
        for cls in ("Read", "Write", "Blur", "Viewer", "Reformat", "Merge2", "Switch",
                    "Dot", "NoOp", "Constant", "Transform", "Crop", "Grade", "Shuffle2",
                    "Copy", "Premult", "Unpremult", "Group", "Input", "Output"):
            with self.subTest(cls=cls):
                node = getattr(nuke.nodes, cls)()
                color = node["tile_color"]
                self.assertIsInstance(color, nuke.ColorChip_Knob)
                self.assertEqual(color.label(), "Color")
                self.assertEqual(color.value(), 0)
                self.assertFalse(color.notDefault())
                self.assertTrue(color.setValue(0xFF1234FF))
                self.assertFalse(color.setValue(0xFF1234FF))
                self.assertEqual(node.knob("tile_color").value(), 0xFF1234FF)
                self.assertEqual(color.toScript(), "0xff1234ff")
                self.assertTrue(color.notDefault())
                color.setValue(0)
                self.assertFalse(color.notDefault())

    def test_tile_color_script_and_tcl(self):
        node = nuke.nodes.NoOp(tile_color=0xFF1122FF)
        color = node["tile_color"]
        path = node.name() + ".tile_color"
        self.assertEqual(nuke.tcl("value", path), "0xff1122ff")
        nuke.tcl("knob", path, "0x33445500")
        self.assertEqual(color.value(), 0x33445500)
        color.setValue(-1)
        self.assertEqual(color.value(), 0xFFFFFFFF)
        color.setValue(1)
        self.assertEqual(color.toScript(), "1")
        with self.assertRaises(TypeError):
            color.setValue("0x112233ff")
        blur = nuke.createNode("Blur", "tile_color 0xabcdef00", False)
        self.assertEqual(blur["tile_color"].value(), 0xABCDEF00)
        nuke.scriptReadText("Dot {name ColoredDot tile_color 0xffcc00ff}")
        self.assertEqual(nuke.toNode("ColoredDot")["tile_color"].value(), 0xFFCC00FF)
        with TemporaryDirectory() as temp:
            path = Path(temp) / "color.nk"
            path.write_text("Grade {tile_color 4294967295}\n", encoding="utf-8")
            grade = nuke.nodePaste(path.as_posix())
            self.assertEqual(grade["tile_color"].value(), 0xFFFFFFFF)

    def test_tile_color_palette(self):
        self.assertEqual(nuke.nodes.NoOp(tile_color=1)["tile_color"].value(), 0xFF000000)
        color = nuke.nodes.Blur()["tile_color"]
        palette = []
        for index in range(256):
            color.setValue(0)
            color.fromScript(hex(index))
            palette.append(color.value())
        self.assertEqual(hashlib.sha256(str(palette).encode()).hexdigest(),
                         "579db48e4081bb1d8850ef488195247bcbde19203fe8e36588cce30bf91bcb5d")

    def test_terminal_node_display(self):
        for node in (nuke.root(), nuke.nodes.Read(), nuke.nodes.Blur(), nuke.nodes.Dot()):
            self.assertEqual((node.screenWidth(), node.screenHeight()), (0, 0))
            self.assertIsNone(node.showControlPanel())
            self.assertIsNone(node.showControlPanel(forceFloat=True))
        nuke.delete(node)
        for method in (node.screenWidth, node.screenHeight, node.showControlPanel):
            with self.assertRaises(ValueError):
                method()

    def test_script_read_text(self):
        existing = nuke.nodes.NoOp(name="Plate")
        existing.setSelected(True)
        text = r'''# NK fragment
version 15.1 v1
Root {first_frame 1001 last_frame 1010}
Read {
 inputs 0
 file "shot 01/plate.%04d.exr"
 first 1001
 last 1010
 name Plate
}
set N1 [stack 0]
Blur {size {3 7} name Soft label "two words" xpos -30 ypos 40}
push $N1
Merge2 {inputs 2 name Mix}
Write {name Result selected true}
'''
        self.assertIsNone(nuke.scriptReadText(text))
        plate, blur, merge, out = map(nuke.toNode, ("Plate1", "Soft", "Mix", "Result"))
        self.assertEqual(nuke.root().firstFrame(), 1001)
        self.assertEqual(plate["file"].value(), "shot 01/plate.%04d.exr")
        self.assertEqual((plate["first"].value(), plate["last"].value()), (1001, 1010))
        self.assertEqual(blur["size"].value(), [3.0, 7.0])
        self.assertEqual(blur["label"].value(), "two words")
        self.assertEqual((blur.xpos(), blur.ypos()), (-30, 40))
        self.assertEqual(blur.input(0), plate)
        self.assertEqual((merge.input(0), merge.input(1)), (plate, blur))
        self.assertEqual(out.input(0), merge)
        self.assertEqual(nuke.selectedNodes(), [out, existing])
        nuke.scriptReadText("Blur {name After}")
        self.assertEqual(nuke.toNode("After").input(0), out)

    def test_script_group_and_mask(self):
        nuke.scriptReadText("""
Constant {name Mask}
push 0
Group {inputs 0 name Inner}
 Constant {name Source}
 Blur {name Filter}
 Output {}
end_group
Merge2 {inputs 2+1 name Mix}
""")
        group = nuke.toNode("Inner")
        self.assertEqual(nuke.thisGroup(), nuke.root())
        self.assertEqual(group.output().input(0), group.node("Filter"))
        self.assertEqual(group.node("Filter").input(0), group.node("Source"))
        merge = nuke.toNode("Mix")
        self.assertEqual([merge.input(i) for i in range(3)], [group, None, nuke.toNode("Mask")])

    def test_node_paste(self):
        source = nuke.nodes.Constant()
        source.setXYpos(100, 300)
        write = nuke.nodes.Write(inputs=[source])
        source.setSelected(True)
        with TemporaryDirectory() as temp:
            path = Path(temp) / "paste nodes.nk"
            path.write_text("""set cut_paste_input [stack 0]
version 15.1 v1
Root {first_frame 42}
push $cut_paste_input
Blur {name Soft size 8 xpos 35 ypos -22}
NoOp {name End selected false xpos 45 ypos 30}
""", encoding="utf-8")
            end = nuke.nodePaste(path.as_posix())
        blur = nuke.toNode("Soft")
        self.assertEqual(end, nuke.toNode("End"))
        self.assertEqual(nuke.selectedNodes(), [end, blur])
        self.assertEqual(write.input(0), end)
        self.assertEqual(end.input(0), blur)
        self.assertEqual(blur.input(0), source)
        self.assertEqual(blur["size"].value(), 8)
        self.assertEqual((blur.xpos(), blur.ypos()), (100, 306))
        self.assertEqual((end.xpos(), end.ypos()), (110, 358))
        self.assertEqual(nuke.root().firstFrame(), 1)

    def test_script_input_errors(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "test.nk"
            with self.assertRaisesRegex(RuntimeError, "couldn't read file"):
                nuke.nodePaste(path.as_posix())
            path.write_text("# empty graph\n", encoding="utf-8")
            self.assertIsNone(nuke.nodePaste(path.as_posix()))
        with self.assertRaisesRegex(RuntimeError, "missing close-brace"):
            nuke.scriptReadText("Blur {")
        for function in (nuke.scriptReadText, nuke.nodePaste):
            with self.assertRaises(TypeError):
                function(None)

    def test_plugin_paths(self):
        original = nuke.pluginPath()
        nuke.pluginPath().clear()
        self.assertEqual(nuke.pluginPath(), original)
        with TemporaryDirectory(prefix="plugin paths ") as temp:
            a, b, c, d = [(Path(temp) / name).as_posix() for name in "abcd"]
            self.addCleanup(sys.path.__setitem__, slice(None), sys.path.copy())
            self.assertIsNone(nuke.pluginAddPath([a + "/", "", b]))
            self.assertEqual(nuke.pluginPath(), [b, a, *original])
            self.assertEqual(sys.path[:2], [a, b])
            self.assertIsNone(nuke.pluginAppendPath((b, c)))
            self.assertEqual(nuke.pluginPath(), [b, a, *original, c])
            self.assertEqual(sys.path[-1], c)
            nuke.pluginAddPath(c)
            self.assertEqual(sys.path[-1], c)
            nuke.pluginAppendPath(d, addToSysPath=False)
            nuke.pluginAddPath(d)
            self.assertNotIn(d, sys.path)
            nuke.scriptClear()
            self.assertEqual(nuke.pluginPath(), [d, c, b, a, *original])
            self.assertEqual(nuke.tcl("lindex [plugin_path] 0"), d)
            self.assertIsNone(nuke.tcl("plugin_addpath", a, b))
            self.assertEqual(nuke.pluginPath()[:2], [a, b])
            self.assertIsNone(nuke.tcl("plugin_appendpath", a + "/extra"))
            self.assertEqual(nuke.pluginPath()[-1], a + "/extra")
            self.assertNotIn(a + "/extra", sys.path)

    def test_gizmo_creation(self):
        with TemporaryDirectory(prefix="gizmo tools ") as temp:
            path = Path(temp) / "ParityGizmo.gizmo"
            path.write_text("""version 15.1 v1
Gizmo {
 inputs 1
 addUserKnob {20 User}
 addUserKnob {7 amount l Amount R 0 5}
 amount 0.25
 addUserKnob {4 mode l Mode M {First "Second choice"}}
 mode "Second choice"
 addUserKnob {6 enabled}
 enabled true
 addUserKnob {1 tag}
 tag "test value"
}
Input {inputs 0}
Output {}
end_group
""", encoding="utf-8")
            nuke.pluginAddPath(path.parent.as_posix(), addToSysPath=False)
            source = nuke.createNode("Read", inpanel=False)
            downstream = nuke.nodes.NoOp(inputs=[source])
            first = nuke.createNode("ParityGizmo", "amount 1.5", inpanel=False)
            self.assertIsInstance(first, nuke.Gizmo)
            self.assertIsInstance(first, nuke.Group)
            self.assertEqual((first.Class(), first.name()), ("ParityGizmo", "ParityGizmo1"))
            self.assertEqual((first.minInputs(), first.maxInputs()), (1, 1))
            self.assertIs(first.input(0), source)
            self.assertIs(downstream.input(0), first)
            self.assertEqual(first["amount"].value(), 1.5)
            self.assertEqual(first["amount"].maximum(), 5)
            self.assertEqual(first["mode"].value(), "Second choice")
            self.assertTrue(first["enabled"].value())
            self.assertEqual(first["tag"].value(), "test value")
            second = nuke.nodes.ParityGizmo(inputs=[source], disable=True)
            self.assertEqual(second.name(), "ParityGizmo2")
            self.assertTrue(second["disable"].value())
            self.assertIs(second.input(0), source)
            self.assertEqual(second.knob("amount").value(), 0.25)
            self.assertEqual(nuke.selectedNodes(), [first])
            self.assertCountEqual(nuke.allNodes("ParityGizmo"), [first, second])
            nuke.tcl("knob", "ParityGizmo2.amount", "2")
            self.assertEqual(second["amount"].value(), 2)
            self.assertEqual(first["amount"].value(), 1.5)

    def test_gizmo_filename(self):
        with TemporaryDirectory(prefix="gizmo tools ") as temp:
            path = Path(temp) / "ParitySoft.gizmo"
            path.write_text("""Gizmo {
 inputs 1
 addUserKnob {20 User}
 addUserKnob {7 amount}
 amount 0.25
}
Input {inputs 0}
Output {}
end_group
""", encoding="utf-8")
            nuke.pluginAddPath(path.parent.as_posix(), addToSysPath=False)
            first = nuke.createNode("ParitySoft.gizmo", inpanel=False)
            second = nuke.createNode("ParitySoft", inpanel=False)
            third = getattr(nuke.nodes, "ParitySoft.gizmo")(amount=0.5)
            self.assertIsInstance(first, nuke.Gizmo)
            self.assertEqual((first.Class(), first.name()), ("ParitySoft.gizmo", "ParitySoft1"))
            self.assertEqual((second.Class(), second.name()), ("ParitySoft", "ParitySoft2"))
            self.assertEqual((third.Class(), third.name()), ("ParitySoft.gizmo", "ParitySoft3"))
            self.assertEqual((first["amount"].value(), third["amount"].value()), (0.25, 0.5))
            self.assertIs(second.input(0), first)
            self.assertEqual(nuke.selectedNodes(), [second])
            self.assertCountEqual(nuke.allNodes("ParitySoft.gizmo"), [first, third])
            self.assertEqual(nuke.allNodes("ParitySoft"), [second])

    def test_plugin_discovery(self):
        self.assertEqual((nuke.ALL, nuke.NODIR, nuke.REGISTERED, nuke.NOREADERWRITER), (1, 2, 4, 8))
        with TemporaryDirectory(prefix="plugin files ") as temp:
            a, b = Path(temp) / "a", Path(temp) / "b"
            a.mkdir()
            b.mkdir()
            files = ["ParityTool A.py", "ParityToolB.tcl", "ParityToolC.gizmo",
                     "ParityToolD.png", "ParityToolReader.py", "ParityToolE." + nuke.PLUGIN_EXT]
            for name in files:
                (a / name).touch()
            (b / files[0]).touch()
            nuke.pluginAddPath([a.as_posix(), b.as_posix()], addToSysPath=False)
            pattern = "ParityTool*"
            flags = nuke.ALL | nuke.NODIR
            self.assertEqual(nuke.plugins(0, pattern), [])
            self.assertEqual(nuke.plugins(flags, pattern), sorted(files))
            self.assertEqual(nuke.plugins(flags | nuke.NOREADERWRITER, pattern),
                             sorted(set(files) - {"ParityToolReader.py"}))
            self.assertEqual(nuke.plugins(flags, "ParityTool*.py", "ParityTool*.tcl"),
                             ["ParityTool A.py", "ParityToolB.tcl", "ParityToolReader.py"])
            self.assertIn("Blur", nuke.plugins(nuke.REGISTERED, pattern))
            self.assertEqual(nuke.plugins(nuke.ALL, "ParityTool A.py"),
                             [(root / files[0]).as_posix() for root in (a, b)])
            self.assertTrue(nuke.pluginExists("ParityTool A"))
            self.assertEqual(nuke.plugins(0, pattern), [(b / files[0]).as_posix()])
            self.assertTrue(nuke.pluginExists((a / "ParityToolB").as_posix()))
            self.assertTrue(nuke.pluginExists("ParityToolC"))
            self.assertTrue(nuke.pluginExists("ParityToolE"))
            self.assertFalse(nuke.pluginExists("ParityToolD"))
            self.assertTrue(nuke.pluginExists("ParityToolD.png"))
            self.assertFalse(nuke.pluginExists("ParityToolMissing"))
            self.assertEqual(nuke.tcl("plugin_exists", "ParityToolC"), "1")
            self.assertEqual(nuke.tcl("plugin_exists", "ParityToolMissing"), "0")
            self.assertEqual(nuke.tcl("llength [plugins -all -nodir {ParityTool A.py}]"), "2")
            self.assertEqual(nuke.tcl("lindex [plugins -n {ParityTool A.py}] 0"), files[0])

    @unittest.skipIf(nuke.GUI, "terminal behavior")
    def test_terminal_menu(self):
        for name in ("Nuke", "Nodes", "Unknown"):
            with self.assertRaisesRegex(RuntimeError, "not in GUI mode"):
                nuke.menu(name)
            for create in (True, False):
                with self.assertRaisesRegex(RuntimeError, "not in GUI mode"):
                    nuke.toolbar(name, create)
            with self.assertRaisesRegex(RuntimeError, "not in GUI mode"):
                nuke.ToolBar(name)
        with self.assertRaisesRegex(TypeError, "cannot create 'MenuBar' instances"):
            nuke.MenuBar()
        for cls in (nuke.Menu, nuke.ToolBar, nuke.MenuBar):
            self.assertTrue(callable(cls.addAction))
            self.assertTrue(callable(cls.updateMenuItems))

    def test_tprint(self):
        stream = io.StringIO()
        self.assertIsNone(nuke.tprint(file=stream))
        nuke.tprint("frame", 42, None, sep=" | ", end="!", file=stream)
        nuke.tprint("a", "b", sep=None, end=None, file=stream)
        self.assertEqual(stream.getvalue(), "\nframe | 42 | None!a b\n")
        with self.assertRaises(AttributeError):
            nuke.tprint("frame", file=None)
        with self.assertRaises(TypeError):
            nuke.tprint("frame", flush=True, file=stream)

    def test_node_frame_range_and_aspect(self):
        r = nuke.nodes.Read(first=1001, last=1050)
        ref = nuke.nodes.Reformat(inputs=[r])
        for mode, value, first, last in (("expression", "", 1001, 1050), ("offset", "3", 998, 1047),
                                         ("start at", "1", 1, 50)):
            r["frame_mode"].setValue(mode)
            r["frame"].setValue(value)
            self.assertEqual((ref.firstFrame(), ref.lastFrame()), (first, last))
            self.assertEqual(str(ref.frameRange()), f"{first}-{last}")
        c = nuke.nodes.Constant(format="PAL", first=10, last=20)
        switch = nuke.nodes.Switch(inputs=[r, c], which=1)
        self.assertEqual(str(switch.frameRange()), "10-20")
        self.assertAlmostEqual(switch.pixelAspect(), c["format"].value().pixelAspect())

    def test_graph_connection_methods(self):
        a, b = nuke.nodes.Constant(), nuke.nodes.Read()
        blur = nuke.nodes.Blur()
        self.assertTrue(blur.canSetInput(0, a))
        self.assertIsNone(blur.input(0))
        self.assertTrue(blur.connectInput(0, a))
        self.assertTrue(blur.connectInput(0, b))
        self.assertEqual(blur.dependencies(nuke.INPUTS), [a, b])
        self.assertEqual(blur.dependencies(nuke.HIDDEN_INPUTS | nuke.EXPRESSIONS), [])
        self.assertFalse(a.canSetInput(0, blur))
        self.assertEqual(b.dependent(nuke.INPUTS, False), [blur])
        blur.setInput(1, a)
        self.assertEqual(blur.dependencies(), [a])
        self.assertEqual(b.dependent(), [])
        self.assertFalse(b.connectInput(0, a))

    def test_dag_position_selection_and_defaults(self):
        a, b = nuke.nodes.Blur(), nuke.nodes.Blur()
        a.setXYpos(-30, 71)
        a.setXpos(-40)
        a["ypos"].setValue(80)
        self.assertEqual((a.xpos(), a.ypos()), (-40, 80))
        self.assertEqual(a["xpos"].value(), -40)
        a.setYpos(-9)
        self.assertEqual(a["ypos"].value(), -9)
        a.setSelected(True)
        b.selectOnly()
        self.assertEqual(nuke.selectedNodes(), [b])
        self.assertTrue(b["name"].notDefault())
        self.assertFalse(b["size"].notDefault())
        b["size"].setValue(10)
        self.assertTrue(b["size"].notDefault())
        b["size"].setValue(0)
        self.assertFalse(b["size"].notDefault())
        self.assertTrue(b["selected"].notDefault())

    def test_knob_identity_and_non_numeric_animation(self):
        knob = nuke.String_Knob("original", "Label")
        self.assertEqual(knob.fullyQualifiedName(), "parent.original")
        node = nuke.nodes.Blur()
        node.addKnob(knob)
        knob.setName("renamed")
        self.assertIsNone(node.knob("original"))
        self.assertEqual(node["renamed"].fullyQualifiedName(), node.name() + ".renamed")
        self.assertEqual(knob.ClassID(), 1)
        self.assertEqual(knob.getAuthorModes(), [])
        with self.assertRaises(RuntimeError):
            knob.getAuthorMode()
        with self.assertRaises(RuntimeError):
            knob.setAuthorMode(0)
        self.assertFalse(knob.setAnimated())
        self.assertFalse(knob.setExpression("frame"))
        self.assertFalse(knob.setValueAt(2, 1))
        self.assertFalse(knob.isKey())
        self.assertEqual(knob.getKeyList(), [])
        self.assertEqual(hasattr(knob, "toScriptPrefix"), nuke.NUKE_VERSION_MAJOR >= 16)
        self.assertEqual(hasattr(knob, "resetToDefault"), nuke.NUKE_VERSION_MAJOR >= 17)
        if nuke.NUKE_VERSION_MAJOR >= 16:
            self.assertEqual(knob.toScriptPrefix(), "")
        node.removeKnob(knob)

    def test_int_knob_range_and_defaults(self):
        knob = nuke.Int_Knob("count", "Count")
        self.assertIs(nuke.Int_Knob.setRange, nuke.Array_Knob.setRange)
        self.assertEqual(knob.ClassID(), 3)
        self.assertEqual((knob.min(), knob.max()), (0, 1))
        self.assertIsNone(knob.setRange(2, 8))
        self.assertEqual((knob.minimum(), knob.maximum()), (2, 8))
        self.assertTrue(knob.setValue(12))
        self.assertEqual(knob.value(), 12)
        self.assertEqual(knob.array(), [12.0])
        self.assertEqual(knob.vect(), [12.0])
        self.assertFalse(knob.resize(2, 1))
        self.assertEqual((knob.width(), knob.height(), knob.dimensions()), (1, 1, 1))
        knob.setDefaultValue([-3])
        self.assertEqual((knob.min(), knob.max(), knob.defaultValue()), (-3, 8, -3))
        self.assertFalse(knob.notDefault())
        self.assertEqual(knob.value(), -3)
        self.assertEqual(nuke.nodes.Blur()["size"].max(), 100)
        self.assertEqual(nuke.nodes.Read()["first"].max(), 2147483647)

    def test_int_knob_animation(self):
        nuke.frame(6)
        node = nuke.nodes.Blur()
        knob = nuke.Int_Knob("count")
        node.addKnob(knob)
        nuke.frame(9)
        live = (nuke.NUKE_VERSION_MAJOR, nuke.NUKE_VERSION_MINOR) >= (17, 1)
        self.assertEqual(knob.frame(), 9 if live else 6)
        nuke.frame(6)
        self.assertEqual(knob.frame(), 6)
        self.assertEqual(knob.getKeyIndex(6), -1)
        self.assertEqual(knob.getKeyTime(0), 6)
        knob.setAnimated()
        knob.setValueAt(2.5, 1)
        knob.setValueAt(9, 11)
        self.assertEqual((knob.value(), knob.getValue(), knob.valueAt(6)), (5, 5.75, 5.75))
        self.assertEqual(nuke.tcl("value", knob.fullyQualifiedName()), "5.75")
        self.assertEqual(knob.getNumKeys(), 2)
        self.assertEqual([knob.getKeyIndex(t) for t in (0, 1, 6, 11)], [-1, 0, 0, 1])
        self.assertEqual(knob.getKeyTime(1), 11)
        self.assertAlmostEqual(knob.getDerivative(6), .65)
        self.assertAlmostEqual(knob.getNthDerivative(2, 6), 0)
        self.assertAlmostEqual(knob.getIntegral(1, 11), 57.5 if live else 90)
        self.assertEqual(knob.removeKeyAt(5), not live)
        knob.setKeyAt(6)
        self.assertTrue(knob.isKey())
        self.assertTrue(knob.removeKey())
        self.assertEqual(knob.getKeyList(), [1, 11])
        other = nuke.Double_Knob("other")
        node.addKnob(other)
        other.copyAnimations(knob.animations())
        self.assertEqual(other.valueAt(6), 5.75)
        other.setValueAt(4, 1)
        self.assertEqual(knob.valueAt(1), 2.5)
        with self.assertRaises(ValueError):
            other.deleteAnimation(knob.animation(0))
        other.deleteAnimation(other.animation(0))
        self.assertFalse(other.isAnimated())
        other.setAnimated()
        other.setValueAt(2, 1)
        other.fromScript("8")
        self.assertEqual(other.value(), 8)
        self.assertEqual(other.animations(), [])
        self.assertTrue(other.isAnimated())
        self.assertFalse(other.isAnimated(0))
        self.assertTrue(other.clearAnimated())
        knob.setDefaultValue([7])
        self.assertTrue(knob.isAnimated())
        if nuke.NUKE_VERSION_MAJOR >= 17:
            knob.resetToDefault()
            self.assertFalse(knob.isAnimated())
            self.assertEqual(knob.value(), 7)
            self.assertFalse(knob.notDefault())

    def test_independent_knob_channels(self):
        node = nuke.nodes.Blur()
        knob = nuke.XY_Knob("point")
        node.addKnob(knob)
        self.assertEqual((knob.width(), knob.height(), knob.dimensions()), (2, 1, 1))
        self.assertEqual(knob.fullyQualifiedName(1), node.name() + ".point.y")
        knob.setValue([1, 2])
        knob.setAnimated(1)
        knob.setValueAt(10, 1, 1)
        knob.setValueAt(20, 11, 1)
        self.assertEqual(knob.animation(1).knobIndex(), 1)
        self.assertFalse(knob.isAnimated(0))
        self.assertEqual(knob.getKeyList(), [1, 11])
        self.assertEqual(knob.valueAt(6), [1, 15])
        self.assertEqual(knob.getNumKeys(1), 2)
        script = knob.toScript()
        knob.clearAnimated()
        knob.fromScript(script)
        self.assertEqual(knob.valueAt(6), [1, 15])
        knob.copyAnimation(0, knob.animation(1))
        self.assertEqual(knob.valueAt(6), [15, 15])
        size = node["size"]
        self.assertTrue(size.singleValue())
        size.setValue(4)
        self.assertEqual(size.array(), [4, 4])
        self.assertTrue(size.setSingleValue(False))
        self.assertEqual(size.value(), [4, 4])

    def test_split_numeric_view(self):
        nuke.root()["views"].fromScript("left #ff0000\nright #00ff00")
        node = nuke.nodes.Blur()
        knob = nuke.Int_Knob("count")
        node.addKnob(knob)
        knob.setValue(7)
        knob.splitView("right")
        knob.setValueAt(17, 4, 0, "right")
        self.assertEqual(knob.getValueAt(4, 0, "right"), 17)
        self.assertEqual(knob.value(), 7)
        script = knob.toScript()
        knob.unsplitView("right")
        self.assertEqual(knob.getValueAt(4, 0, "right"), 7)
        knob.fromScript(script)
        self.assertEqual(knob.getValueAt(4, 0, "right"), 17)

    def test_double_knob(self):
        node = nuke.nodes.Blur()
        k = nuke.Double_Knob("gain")
        node.addKnob(k)
        self.assertEqual((k.minimum(), k.maximum()), (0, 1))
        k.setRange(-1, 2)
        self.assertEqual((k.min(), k.max()), (-1, 2))
        k.setValue(4, 0)
        self.assertEqual(k.getValue(0), 4)
        k.setDefaultValue([1.5])
        self.assertEqual((k.value(0), k.defaultValue()), (1.5, 1.5))
        self.assertFalse(k.notDefault())
        self.assertEqual((k.width(), k.height(), k.dimensions(), k.singleValue()), (1, 1, 1, False))
        k.setValueAt(7, 20)
        self.assertFalse(k.isAnimated())
        self.assertEqual(k.getValueAt(1), 7)
        self.assertIsNone(k.animation(0))
        self.assertTrue(k.setAnimated())
        self.assertFalse(k.setAnimated())
        for time, value in [(1, 0), (11, 10), (21, 30)]:
            k.setValueAt(value, time)
        self.assertTrue(k.isKeyAt(11))
        self.assertEqual(k.getKeyList(), [1, 11, 21])
        curve = k.animations()[0]
        self.assertEqual([(key.x, key.y) for key in curve.keys()], [(1, 0), (11, 10), (21, 30)])
        self.assertAlmostEqual(curve.evaluate(6), 4.0625)
        self.assertEqual(k.valueAt(30), 30)
        self.assertTrue(k.removeKeyAt(21))
        self.assertFalse(k.isKeyAt(21))
        self.assertTrue(k.setExpression("curve + frame * 2"))
        self.assertTrue(k.hasExpression())
        self.assertEqual(k.animation(0).expression(), "curve + frame * 2")
        self.assertAlmostEqual(k.getValueAt(6), 17)
        script = k.toScript()
        k.clearAnimated()
        self.assertEqual(k.animations(), [])
        k.fromScript(script)
        self.assertAlmostEqual(k.valueAt(6), 17)

    def test_tab_knob(self):
        node = nuke.nodes.Blur()
        for mode in (nuke.TABKNOB, nuke.TABBEGINGROUP, nuke.TABBEGINCLOSEDGROUP, nuke.TABENDGROUP):
            knob = nuke.Tab_Knob("section" + str(abs(mode)) + str(mode < 0), "Section", mode)
            node.addKnob(knob)
            initial = mode != nuke.TABBEGINCLOSEDGROUP
            self.assertEqual(knob.value(), initial)
            self.assertEqual(knob.getValue(), 0.0)
            knob.setValue(not initial)
            self.assertEqual(knob.notDefault(), mode in (1, 2))
            self.assertTrue(knob.fromScript(str(int(initial))))
            self.assertEqual(knob.toScript(), str(int(initial)))

    def test_remove_user_knob(self):
        read, other = nuke.nodes.Read(), nuke.nodes.Blur()
        knob = nuke.String_Knob("proxy_state", "Proxy state")
        knob.setValue("saved")
        read.addKnob(knob)
        for node, invalid in ((other, knob), (read, read["file"])):
            with self.assertRaises(ValueError):
                node.removeKnob(invalid)
        self.assertIsNone(read.removeKnob(knob))
        self.assertIsNone(read.knob("proxy_state"))
        with self.assertRaises(ValueError):
            read.removeKnob(knob)
        other.addKnob(knob)
        self.assertEqual(other["proxy_state"].value(), "saved")
        self.assertIs(knob.node(), other)

    def test_missing_metadata(self):
        read = nuke.nodes.Read()
        self.assertEqual(read.metadata(), {})
        self.assertIsNone(read.metadata("input/frame_rate", 1001))
        self.assertIsNone(nuke.nodes.Blur(inputs=[read]).metadata("missing"))
        self.assertIsNone(nuke.nodes.NoOp().metadata())

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "requires FFmpeg tools")
    def test_movie_metadata(self):
        with TemporaryDirectory() as directory:
            movie = Path(directory) / "plate.mov"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=size=32x24:rate=24000/1001",
                            "-frames:v", "2", "-c:v", "mjpeg", str(movie)], check=True)
            read = nuke.nodes.Read(file=movie.as_posix(), first=1, last=2)
            blur = nuke.nodes.Blur(inputs=[read])
            self.assertAlmostEqual(read.metadata("input/frame_rate", 1), 24000 / 1001)
            data = blur.metadata(time=2, view="main")
            self.assertEqual((data["input/width"], data["input/height"], data["input/frame"]), (32, 24, 2))
            self.assertEqual(data["input/filename"], movie.as_posix())
            self.assertEqual(data["input/filesize"], movie.stat().st_size)
            del data["input/width"]
            self.assertEqual(read.metadata("input/width", 2), 32)
            nuke.delete(blur)
            nuke.delete(read)

    def test_root_format_proxy_and_timeline(self):
        r = nuke.root()
        source = nuke.nodes.Constant()
        self.assertEqual(r["format"].value().name(), "2K_Super_35(full-ap)")
        self.assertEqual(r["proxy_format"].value().name(), "1K_Super_35(full-ap)")
        self.assertEqual(r["proxy_type"].values(), ["format", "scale"])
        self.assertEqual(r["proxySetting"].values(), ["never", "if larger", "if nearest", "always"])
        self.assertEqual(r["render_mode"].values(), ["top-down", "classic"])
        self.assertEqual(r["render_mode"].value(), "classic")
        r["render_mode"].setValue("top-down")
        for key in ("lock_range", "is_live"):
            self.assertFalse(r[key].value())
            r[key].setValue(True)
            self.assertTrue(r[key].value())
        for key in ("frame_increment", "playback_fps", "proxy_to_format"):
            self.assertEqual(r[key].Class(), "Obsolete_Knob")
            self.assertIsNone(r[key].setValue(1))
            self.assertIsNone(r[key].value())
            self.assertEqual(r[key].toScript(), "")
        r["playback_fps"].fromScript("30")
        self.assertEqual(r.fps(), 30)
        r["proxy_to_format"].fromScript("0")
        self.assertEqual(r["proxy_type"].value(), "format")
        r["format"].setValue("HD_720")
        self.assertEqual((r.width(), r.height()), (1280, 720))
        self.assertEqual(source.format().name(), "HD_720")
        self.assertEqual(source["format"].toScript(), "0")
        self.assertFalse(r["format"].setValue("HD_720"))
        self.assertEqual(nuke.tcl("knob", "root.format"), r["format"].toScript())
        scale = r["proxy_scale"]
        self.assertEqual((scale.Class(), scale.arraySize(), scale.value()), ("Array_Knob", 2, 0.5))
        scale.setValue([0.25, 0.5])
        self.assertEqual(scale.toScript(), "0.25 0.5")

    def test_root_proxy_filename_settings(self):
        r = nuke.root()
        read = nuke.nodes.Read(file="full.exr", proxy="small.exr")
        r.setProxy(True)
        for setting, scale, expected in (("never", 0.5, "full.exr"), ("always", 1, "small.exr"),
                                         ("if larger", 0.6, "full.exr"), ("if nearest", 0.6, "small.exr")):
            r["proxySetting"].setValue(setting)
            r["proxy_scale"].setValue(scale)
            self.assertEqual(nuke.filename(read), expected)

    @unittest.skipIf(nuke.GUI, "terminal behavior")
    def test_viewer_graph_without_window(self):
        c = nuke.nodes.Constant()
        c.setSelected(True)
        v = nuke.nodes.Viewer(inputs=[c])
        self.assertIsInstance(v, nuke.Viewer)
        self.assertIs(nuke.selectedNode(), c)
        self.assertIsNone(nuke.activeViewer())
        if nuke.NUKE_VERSION_MAJOR >= 17:
            self.assertIsNone(v.getZoomLevel())
        self.assertEqual((v.minInputs(), v.maxInputs()), (1, 10000))
        self.assertTrue(v.connectInput(0, c))
        self.assertIs(v.input(1), c)
        self.assertEqual(v.inputs(), 2)
        self.assertFalse(v.setInput(10000, c))
        other = nuke.createNode("Viewer", "gain 2 gamma 0.5", inpanel=False)
        self.assertIs(other.input(0), c)
        self.assertIs(v.input(0), c)
        self.assertEqual(other["gamma"].value(), 0.5)
        self.assertEqual(str(v.playbackRange()), "1-1")
        self.assertEqual(str(v.visibleRange()), "0-0")
        with self.assertRaisesRegex(RuntimeError, "UI side effects"):
            nuke.connectViewer(0, c)
        nuke.ViewerProcess.register("Test process", nuke.nodes.NoOp, ())
        try:
            self.assertIn("Test process", nuke.nodes.Viewer()["viewerProcess"].values())
        finally:
            nuke.ViewerProcess.unregister("Test process")

    def test_callbacks_for_creation_and_knob_changes(self):
        events = []
        def created(stage):
            events.append((stage, nuke.thisClass(), nuke.thisNode()["size"].value()))

        def changed():
            events.append((nuke.thisKnob().name(), nuke.thisNode().name()))
            nuke.thisNode()["label"].setValue("from callback")

        for add, remove, stage in ((nuke.addOnUserCreate, nuke.removeOnUserCreate, "user"),
                                   (nuke.addOnCreate, nuke.removeOnCreate, "created")):
            add(created, (stage,), nodeClass="Blur")
            self.addCleanup(remove, created, (stage,), nodeClass="Blur")
        a = nuke.nodes.Blur(size=4)
        b = nuke.createNode("Blur", "size 5", inpanel=False)
        self.assertEqual(events, [("created", "Blur", 0), ("user", "Blur", 0), ("created", "Blur", 5)])
        events.clear()
        nuke.addKnobChanged(changed, node=a)
        try:
            a["size"].setValue(8)
            b["size"].setValue(8)
            self.assertEqual(events, [("size", a.name())])
            self.assertEqual(a["label"].value(), "from callback")
        finally:
            nuke.removeKnobChanged(changed, node=a)
        self.assertIsNone(nuke.thisKnob())
        self.assertIs(nuke.thisNode(), nuke.root())

    def test_render_callbacks_and_filters(self):
        events = []
        def record(stage):
            events.append((stage, nuke.thisClass(), nuke.frame()))

        for name in ("BeforeRender", "BeforeFrameRender", "AfterFrameRender", "AfterRender"):
            args = (record, (name,))
            getattr(nuke, "add" + name)(*args)
            self.addCleanup(getattr(nuke, "remove" + name), *args)
        with TemporaryDirectory() as directory:
            nuke.frame(12)
            w = nuke.nodes.Write(inputs=[nuke.nodes.Constant()],
                                 file=(Path(directory) / "cb.####.png").as_posix())
            nuke.execute(w, 2, 3)
        self.assertEqual(events, [(stage, "Write", frame) for stage, frame in (
            ("BeforeRender", 12), ("BeforeFrameRender", 2), ("AfterFrameRender", 2),
            ("BeforeFrameRender", 3), ("AfterFrameRender", 3), ("AfterRender", 3))])
        def suffix(path, text):
            return path + text
        for text in ("a", "b"):
            nuke.addFilenameFilter(suffix, (text,))
            self.addCleanup(nuke.removeFilenameFilter, suffix, (text,))
        self.assertEqual(nuke.callbacks.filenameFilter("file"), "fileba")

    def test_write_format_controls(self):
        w = nuke.nodes.Write(file="output.exr")
        self.assertIsNone(w.knob("metadata"))
        self.assertFalse(w["create_directories"].value())
        self.assertFalse(w["premultiplied"].value())
        w["file"].fromUserText("output.exr")
        self.assertEqual(w["metadata"].value(), "default metadata")
        self.assertEqual(w["dw_compression_level"].value(), 45)
        w["metadata"].setValue("all metadata")
        w["compression"].setValue("DWAA")
        w["dw_compression_level"].setValue(60)
        w["file"].setValue("other.png")
        self.assertEqual(w["compression"].value(), "DWAA")
        old = w["datatype"]
        nuke.tcl("knob", w.name() + ".file_type", "png")
        self.assertIsNone(w.knob("compression"))
        self.assertNotIn("metadata", w.knobs())
        with self.assertRaises(NameError):
            w["dw_compression_level"]
        self.assertEqual(w["datatype"].values(), ["8 bit", "16 bit"])
        self.assertIsNot(old, w["datatype"])
        w["file_type"].setValue("exr")
        self.assertEqual(w["compression"].value(), "Zip (1 scanline)")
        self.assertEqual(w["dw_compression_level"].value(), 45)
        w["file_type"].setValue("tiff")
        self.assertEqual(w["compression"].value(), "Deflate")
        self.assertIn("32 bit float", w["datatype"].values())
        w["proxy"].fromUserText("proxy.jpg")
        self.assertEqual(w["_jpeg_quality"].value(), 0.75)
        w["file_type"].setValue("mov")
        w["mov64_format"].setValue("mp4 (MP4 (MPEG-4 Part 14))")
        w["mov64_codec"].setValue("h264")
        self.assertEqual(w["mov64_codec"].value(), "h264")
        self.assertIsNone(w.knob("_jpeg_quality"))

    def test_write_jpeg_dpx_controls(self):
        w = nuke.nodes.Write()
        w["file"].fromUserText("image.jpg")
        self.assertEqual(w["_jpeg_sub_sampling"].values(), ["4:1:1", "4:2:2", "4:4:4"])
        w["_jpeg_sub_sampling"].setValue("4:4:4")
        self.assertEqual(w["_jpeg_sub_sampling"].value(), "4:4:4")
        w["file_type"].setValue("dpx")
        self.assertIsNone(w.knob("_jpeg_sub_sampling"))
        self.assertTrue(w["bigEndian"].value())
        self.assertFalse(w["fill"].value())
        self.assertEqual(w["transfer"].value(), "(auto detect)")
        self.assertEqual(len(w["transfer"].values()), 14)
        w["transfer"].setValue("printing density")
        self.assertEqual(w["transfer"].value(), "printing density")
        w["file_type"].setValue("jpeg")
        self.assertEqual(w["_jpeg_sub_sampling"].value(), "4:1:1")
        for key in ("bigEndian", "fill", "transfer"):
            self.assertIsNone(w.knob(key))

    def test_mov_profiles_and_settings(self):
        nuke.root()["fps"].setValue(25)
        w = nuke.nodes.Write(file_type="mov")
        self.assertEqual(w["mov64_fps"].value(), 25)
        self.assertEqual(w["mov64_units"].values(), ["Seconds", "Frames"])
        self.assertTrue(w["mov64_write_timecode"].value())
        self.assertTrue(w["mov64_fast_start"].value())
        self.assertFalse(w["dataRange"].enabled())
        w["mov64_audiofile"].setValue("mix.wav")
        w["mov64_audio_offset"].setValue(1.5)
        w["mov64_codec"].setValue("h264")
        prores = w["mov_prores_codec_profile"]
        self.assertFalse(prores.visible())
        self.assertFalse(prores.enabled())
        prores.setValue("ProRes 4:2:2 Proxy 10-bit")
        w["mov_h264_codec_profile"].setValue("Main 4:2:0 8-bit")
        self.assertTrue(w["mov64_quality"].visible())
        w["mov64_gop_size"].setValue(24)
        w["mov64_b_frames"].setValue(2)
        for preset, bitrate, minimum, maximum in (
            ("Best", 50000, 1, 1), ("High", 28000, 1, 3), ("Medium", 18000, 3, 7),
            ("Low", 11000, 6, 15), ("Least", 4000, 12, 23)
        ):
            w["mov64_quality"].setValue(preset)
            self.assertEqual([w[k].value() for k in ("mov64_bitrate", "mov64_bitrate_tolerance",
                                                      "mov64_quality_min", "mov64_quality_max")],
                             [bitrate, 0, minimum, maximum])
        w["mov64_quality"].setValue("Custom")
        self.assertEqual(w["mov64_bitrate"].value(), 4000)
        w["mov64_quality"].setValue("High")
        nuke.tcl("knob", w.name() + ".mov64_bitrate", "9000")
        self.assertEqual(w["mov64_quality"].value(), "Custom")
        w["mov64_codec"].setValue("appr")
        self.assertEqual(prores.value(), "ProRes 4:2:2 Proxy 10-bit")
        self.assertTrue(prores.visible())
        self.assertFalse(w["mov64_bitrate"].visible())
        self.assertEqual(w["mov64_bitrate"].value(), 9000)
        w["mov64_codec"].setValue("h264")
        self.assertEqual(w["mov64_quality"].value(), "High")
        self.assertEqual(w["mov64_bitrate"].value(), 28000)
        self.assertEqual(w["mov64_gop_size"].value(), 24)
        self.assertEqual(w["mov64_b_frames"].value(), 2)
        if nuke.NUKE_VERSION_MAJOR >= 17:
            for suffix in ("color_primaries", "transfer_function"):
                custom = w["mov64_custom_" + suffix]
                self.assertFalse(custom.visible())
                w["mov64_" + suffix].setValue("Custom")
                self.assertTrue(custom.visible())
                self.assertTrue(custom.enabled())
        else:
            self.assertIsNone(w.knob("mov64_color_primaries"))
        w["file_type"].setValue("jpeg")
        self.assertIsNone(w.knob("mov64_audiofile"))

    def test_write_frame_numbering(self):
        w = nuke.nodes.Write(file="out.[frame].####.exr")
        nuke.frame(15)
        for mode, text, number in (("start at", "1001", 1015), ("offset", "-4", 11),
                                   ("expression", "frame * 2", 30), ("expression", "-2.9", -2)):
            w["frame_mode"].setValue(mode)
            w["frame"].setValue(text)
            self.assertEqual(nuke.filename(w, nuke.REPLACE), f"out.{number}.{number:04d}.exr")
        self.assertEqual(nuke.frame(), 15)

    def test_delete_node(self):
        source = nuke.nodes.Read()
        mask = nuke.nodes.Read()
        blur = nuke.nodes.Blur(inputs=[source, mask])
        write = nuke.nodes.Write(inputs=[blur])
        branch = nuke.nodes.Blur(inputs=[mask, blur])
        name = blur.name()
        mask.setSelected(True)
        blur.setSelected(True)
        self.assertIsNone(nuke.delete(blur))
        self.assertIs(write.input(0), source)
        self.assertIs(branch.input(1), source)
        self.assertIs(branch.input(0), mask)
        self.assertIsNone(nuke.toNode(name))
        self.assertEqual(nuke.selectedNodes(), [mask])
        with self.assertRaises(ValueError):
            nuke.delete(blur)
        with self.assertRaises(ValueError):
            write.setInput(0, blur)
        nuke.delete(source)
        self.assertIsNone(write.input(0))
        self.assertIsNone(branch.input(1))
        self.assertIsNone(nuke.delete(None))
        with self.assertRaises(TypeError):
            nuke.delete(name)

    def test_frame_ranges(self):
        ranges = nuke.FrameRanges("7-2x-2 3 8-10")
        self.assertEqual(ranges.toFrameList(), [7, 5, 3, 3, 8, 9, 10])
        self.assertEqual([str(r) for r in ranges], ["7-2x-2", "3-3", "8-10"])
        part = ranges.getRange(0)
        self.assertEqual((part.first(), part.last(), part.increment()), (7, 2, -2))
        self.assertEqual((part.minFrame(), part.maxFrame(), part.frames(), part.stepFrame()), (3, 7, 3, 2))
        self.assertFalse(part.isInRange(2))
        self.assertEqual(part.getFrame(1), 5)
        part.setLast(1)
        self.assertEqual(ranges.minFrame(), 3)
        ranges.add(part)
        self.assertEqual((ranges.size(), ranges.minFrame(), ranges.maxFrame()), (4, 1, 10))
        ranges.compact()
        self.assertEqual(str(ranges), "1-7x2 8-10")
        ranges.clear()
        self.assertIsNone(ranges.toFrameList())
        self.assertEqual((ranges.minFrame(), ranges.maxFrame()), (-1, -1))
        ranges.add([5, 3, 1, 10])
        self.assertEqual(str(ranges), "5-1x-2 10-10")
        with self.assertRaises(RuntimeError):
            ranges.add("1-4x0")
        self.assertEqual(ranges.size(), 2)

    def test_execute_write_range(self):
        with TemporaryDirectory() as directory:
            path = Path(directory)
            source = path / "pixel.gif"
            read = nuke.nodes.Read(file=source.as_posix(), on_error="black")
            write = nuke.nodes.Write(inputs=[read], file=(path / "out.####.png").as_posix())
            nuke.frame(17)
            self.assertIsNone(nuke.execute(write, 3, 1, -2))
            self.assertIsNone(nuke.execute(write.name(), 1, 1, views=["main"]))
            ranges = nuke.FrameRanges("1 3-5x2")
            self.assertIsNone(nuke.execute(write, ranges, ["main"], False))
            with self.assertRaisesRegex(RuntimeError, "Empty frame range"):
                nuke.execute(write, nuke.FrameRanges())
            self.assertEqual(nuke.frame(), 17)
            with self.assertRaises(ValueError):
                nuke.execute(write, 1, 2, 0)
            with self.assertRaisesRegex(RuntimeError, "cannot be executed"):
                nuke.execute(read, 1, 1)
            write.setInput(0, None)
            with self.assertRaisesRegex(RuntimeError, r"out\.0003\.png: Write requires an input"):
                nuke.execute(write, 1, 3, 2, continueOnError=True)
            with self.assertRaisesRegex(RuntimeError, r"out\.0005\.png: Write requires an input"):
                nuke.execute(write, ranges, ["main"], True)

    def test_filename_relative_sequence_and_proxy(self):
        project = nuke.root()
        read = nuke.nodes.Read(file="./plates/shot.######.exr", first=1001, last=1050)
        project.setFrame(1012)
        self.assertEqual(nuke.filename(read), "./plates/shot.######.exr")
        project["project_directory"].setValue("Z:/show/shot")
        self.assertEqual(nuke.filename(read), "Z:/show/shot/plates/shot.######.exr")
        self.assertEqual(nuke.filename(read, nuke.REPLACE), "Z:/show/shot/plates/shot.001012.exr")
        read["proxy"].setValue("../proxy/shot.%04d.exr")
        project.setProxy(True)
        self.assertEqual(nuke.filename(read), "Z:/show/proxy/shot.%04d.exr")
        project.setFrame(1500)
        self.assertEqual(nuke.filename(read, nuke.REPLACE), "Z:/show/proxy/shot.1050.exr")
        write = nuke.nodes.Write(file="C:/out/shot.[frame].%04d.exr")
        self.assertEqual(nuke.filename(write, nuke.REPLACE), "C:/out/shot.1500.1500.exr")
        self.assertIsNone(nuke.filename(nuke.nodes.Blur()))
        self.assertIsNone(nuke.filename(nuke.nodes.Read()))

    def test_exceptions_and_terminal_question(self):
        self.assertIs(nuke.CancelledError.__base__, Exception)
        self.assertIs(nuke.ColorspaceLookupError.__base__, Exception)
        self.assertIsNot(nuke.CancelledError, nuke.ColorspaceLookupError)
        if not nuke.GUI:
            self.assertIsNone(nuke.askWithCancel("Proceed?"))

    def test_read_settings_and_retiming(self):
        read = nuke.nodes.Read(file="plates/a.%04d.exr", first=1001, last=1010)
        settings = {
            "frame_mode": ("Enumeration_Knob", "expression", "start at"),
            "frame": ("String_Knob", "", "2"),
            "localizationPolicy": ("Enumeration_Knob", "fromAutoLocalizePath", "onDemand"),
            "on_error": ("Enumeration_Knob", "error", "nearest frame"),
            "premultiplied": ("Boolean_Knob", False, True),
            "auto_alpha": ("Boolean_Knob", False, True),
        }
        for key, (kind, default, value) in settings.items():
            knob = read[key]
            self.assertEqual((knob.Class(), knob.value()), (kind, default))
            knob.setValue(value)
            saved = knob.toScript()
            knob.setValue(default)
            knob.fromScript(saved)
            self.assertEqual(knob.value(), value)
        for mode, value, timeline, source in (
            ("start at", "2", 5, 1004),
            ("offset", "-2", 1005, 1003),
            ("expression", "first + (frame - 2) / 2", 7, 1003),
            ("expression", "last + 2", 7, 1010),
            ("expression", "", 1006, 1006),
        ):
            with self.subTest(mode=mode, value=value):
                read["frame_mode"].setValue(mode)
                read["frame"].setValue(value)
                nuke.frame(timeline)
                self.assertEqual(nuke.filename(read, nuke.REPLACE), f"plates/a.{source}.exr")

    def test_project_views(self):
        names = nuke.views()
        self.assertEqual(names, ["main"])
        names.clear()
        self.assertEqual(nuke.views(), ["main"])
        knob = nuke.root()["views"]
        knob.fromScript("right #00ff00\nleft #ff0000")
        self.assertEqual(nuke.views(), ["right", "left"])
        nuke.tcl("knob", "root.views", "{{camera left} red} {right blue}")
        self.assertEqual(nuke.views(), ["camera left", "right"])
        knob.fromScript("")
        self.assertEqual(nuke.views(), [])
        nuke.scriptClear()
        self.assertEqual(nuke.views(), ["main"])

    def test_root_proxy_and_frame(self):
        root = nuke.root()
        self.assertFalse(root.proxy())
        self.assertIsNone(root.setProxy(True))
        self.assertIs(root["proxy"].value(), True)
        nuke.tcl("knob", "root.proxy", "false")
        self.assertFalse(root.proxy())
        self.assertIsNone(root.setFrame(-3.9))
        self.assertEqual(nuke.frame(), -3)
        self.assertEqual(root["frame"].value(), -3.0)
        nuke.frame(1001)
        self.assertEqual(root["frame"].value(), 1001.0)
        root["frame"].setValue(12)
        self.assertEqual(nuke.frame(), 12)
        root.setProxy(True)
        nuke.scriptClear()
        self.assertFalse(root.proxy())

    def test_preferences_lookup(self):
        prefs = nuke.toNode("preferences")
        self.assertEqual(prefs.Class(), "Preferences")
        self.assertEqual(prefs.fullName(), "preferences")
        self.assertNotIn(prefs, nuke.allNodes())
        self.assertNotIn(prefs, nuke.root().nodes())
        self.assertEqual(prefs["NodeColor"].Class(), "ColorChip_Knob")
        self.assertIsInstance(prefs["NodeColor"].value(), int)
        self.assertEqual(prefs["maxPanels"].Class(), "Array_Knob")
        self.assertEqual(prefs["maxPanels"].value(), float(nuke.tcl("value", "preferences.maxPanels")))
        self.assertIn("manual", prefs["localizationMode"].values())

    def test_simple_panel_values(self):
        panel = nuke.Panel("Output", 420)
        self.assertEqual(panel.title(), "Output")
        self.assertEqual(panel.width(), 420)
        self.assertTrue(panel.setTitle("Output settings"))
        self.assertTrue(panel.setWidth(500))
        self.assertEqual((panel.title(), panel.width()), ("Output settings", 500))
        self.assertTrue(panel.addSingleLineInput("Shot", 10))
        self.assertTrue(panel.addSingleLineInput("Shot", "duplicate"))
        self.assertTrue(panel.addEnumerationPulldown("Format", "exr png"))
        self.assertTrue(panel.addBooleanCheckBox("Preview", 1))
        self.assertTrue(panel.addBooleanCheckBox("Disabled", 0))
        self.assertTrue(panel.addExpressionInput("Scale", "1.5"))
        self.assertTrue(panel.addRGBColorChip("Tint", "0xff0000ff"))
        self.assertTrue(panel.addScriptCommand("Command", "nuke.frame(37) and None"))
        self.assertTrue(panel.addButton("Cancel"))
        self.assertEqual(panel.value("Shot"), "10")
        self.assertIsNone(panel.value("Format"))
        self.assertIs(panel.value("Preview"), True)
        self.assertIs(panel.value("Disabled"), False)
        self.assertEqual(panel.value("Scale"), 1.5)
        self.assertEqual(panel.value("Tint"), 0xFF0000FF)
        self.assertIsNone(panel.value("Cancel"))
        previous_frame = nuke.frame()
        try:
            self.assertIsNone(panel.execute("Command"))
            self.assertEqual(nuke.frame(), 37)
        finally:
            nuke.frame(previous_frame)
        self.assertIsNone(panel.clear())
        self.assertEqual((panel.title(), panel.width()), ("", 0))
        self.assertIsNone(panel.value("Shot"))

    def test_standard_nodes(self):
        names = ("Reformat", "Merge2", "Switch", "Dot", "NoOp", "Constant",
                 "Transform", "Crop", "Grade", "Shuffle2", "Copy", "Premult",
                 "Unpremult", "Group", "Input", "Output")
        for cls in names:
            with self.subTest(cls=cls):
                nuke.scriptClear()
                source = nuke.nodes.Constant(format="HD_1080")
                source.setSelected(True)
                self.assertEqual(getattr(nuke.nodes, cls)().Class(), cls)
                self.assertEqual(nuke.selectedNodes(), [source])
                created = nuke.createNode(cls, inpanel=False)
                self.assertEqual(created.Class(), cls)
                if created.maxInputs():
                    self.assertIs(created.input(1 if cls in ("Copy", "Merge2") else 0), source)

    def test_proxy_graph_and_channels(self):
        source = nuke.nodes.Constant(format="HD_1080")
        source.setSelected(True)
        half = nuke.createNode("Reformat", "type scale scale 0.5", inpanel=False)
        self.assertEqual((half.width(), half.height()), (960, 540))
        grade = nuke.nodes.Grade(inputs=[half])
        grade["multiply"].setValue(2, 1)
        self.assertEqual(grade["multiply"].value(), [1., 2., 1., 1.])
        shuffle = nuke.nodes.Shuffle2(inputs=[grade])
        shuffle["mappings"].setValue([(0, "rgba.blue", "rgba.red")])
        self.assertEqual(shuffle["mappings"].value()[0], (0, "rgba.blue", "rgba.red"))
        self.assertEqual(len(shuffle["mappings"].value()), 4)
        switch = nuke.nodes.Switch(inputs=[source, shuffle], which=1)
        self.assertEqual(switch.width(), 960)
        self.assertIn("rgba.alpha", switch.channels())

    def test_nested_group_connections(self):
        group = nuke.nodes.Group(name="Outer")
        with group:
            inlet = nuke.nodes.Input()
            inner = nuke.nodes.Group(name="Inner")
            with inner:
                inp = nuke.nodes.Input()
                dot = nuke.nodes.Dot(inputs=[inp])
                nuke.nodes.Output(inputs=[dot])
            inner.setInput(0, inlet)
            out = nuke.nodes.Output(inputs=[inner])
            self.assertIs(group.output(), out)
            self.assertEqual(dot.fullName(), "Outer.Inner.Dot1")
        source = nuke.nodes.Constant(format="HD_1080")
        group.setInput(0, source)
        self.assertEqual(group.width(), 1920)
        self.assertIs(nuke.toNode(dot.fullName()), dot)
        self.assertIn(dot, nuke.allNodes(group=group, recurseGroups=True))
        nuke.delete(group)
        self.assertIsNone(nuke.toNode("Outer.Inner.Dot1"))

    def test_compositing_controls(self):
        source = nuke.nodes.Constant(format="HD_1080")
        transform = nuke.nodes.Transform(inputs=[source], translate="12 24", rotate=15)
        self.assertEqual(transform["translate"].value(), (12., 24.))
        cropped = nuke.nodes.Crop(inputs=[transform], box="10 20 330 200", reformat=True)
        self.assertEqual((cropped.width(), cropped.height()), (320, 180))
        straight = nuke.nodes.Unpremult(inputs=[cropped])
        grade = nuke.nodes.Grade(inputs=[straight], mix=0.5)
        premult = nuke.nodes.Premult(inputs=[grade])
        merge = nuke.nodes.Merge2(inputs=[source, premult], operation="plus")
        self.assertIs(merge.input(1), premult)
        copy = nuke.nodes.Copy(inputs=[source, merge], from0="rgba.red", to0="rgba.alpha")
        self.assertEqual((copy["from0"].value(), copy["to0"].value()), ("red", "alpha"))
        control = nuke.nodes.NoOp(inputs=[copy])
        control.addKnob(nuke.String_Knob("shot"))
        nuke.tcl("knob", control.fullName() + ".shot", "sh010")
        self.assertEqual(control["shot"].value(), "sh010")

    def test_node_creation_and_insertion(self):
        read = nuke.createNode("Read", "name Plate", False)
        blur = nuke.nodes.Blur()
        self.assertIsNone(blur.input(0))
        self.assertEqual(nuke.selectedNodes(), [read])
        self.assertTrue(blur.setInput(0, read))
        write = nuke.nodes.Write(inputs=[read])
        inserted = nuke.createNode("Blur", 'label "soft focus" size {2 3}', False)
        self.assertEqual(inserted.input(0), read)
        self.assertEqual(write.input(0), inserted)
        self.assertEqual(blur.input(0), inserted)
        self.assertEqual(inserted["size"].value(), [2.0, 3.0])
        self.assertEqual(inserted["label"].value(), "soft focus")
        self.assertEqual(nuke.selectedNodes(), [inserted])
        read.setSelected(True)
        self.assertEqual(nuke.selectedNode(), read)
        self.assertEqual(nuke.root().nodes(), [read, blur, write, inserted])
        self.assertEqual(nuke.allNodes("Blur"), [inserted, blur])
        self.assertFalse(read.setInput(0, write))
        self.assertTrue(write.setInput(0, None))
        self.assertEqual(write.inputs(), 0)
        read.setName("Source")
        self.assertIsNone(nuke.toNode("Plate"))
        self.assertEqual(nuke.toNode("root.Source"), read)
        self.assertEqual(read.knob("file"), read["file"])
        self.assertIsInstance(read["file"], nuke.File_Knob)
        self.assertIsNone(read.knob("absent"))
        with self.assertRaises(NameError):
            read["absent"]

    def test_sequence_and_tcl(self):
        nuke.frame(12)
        read = nuke.nodes.Read()
        filename = read["file"]
        filename.fromUserText("missing plates/shot.####.exr 1001-1012")
        self.assertEqual(filename.value(), "missing plates/shot.%04d.exr")
        self.assertEqual([read[k].value() for k in ("first", "last", "origfirst", "origlast")],
                         [1001, 1012, 1001, 1012])
        nuke.frame(1003)
        file_frame = "1003" if (nuke.NUKE_VERSION_MAJOR, nuke.NUKE_VERSION_MINOR) == (17, 1) else "0012"
        self.assertEqual(filename.evaluate(), f"missing plates/shot.{file_frame}.exr")
        self.assertEqual(nuke.tcl("value Read1.file"), "missing plates/shot.1003.exr")
        name = "dir with spaces/file.$literal.####.exr"
        self.assertIsNone(nuke.tcl("knob", "Read1.file", name))
        self.assertEqual(filename.toScript(), name)
        self.assertIsNone(nuke.tcl("knob Read1.first [expr {1000 + 7}]"))
        self.assertEqual(read["first"].value(), 1007)
        read["first"].setValue(3)
        self.assertEqual(nuke.tcl("value", "Read1.first"), "3")
        self.assertEqual(nuke.tcl("set kept {hello world}"), "hello world")
        self.assertEqual(nuke.tcl("set kept"), "hello world")
        with self.assertRaisesRegex(RuntimeError, "absent"):
            nuke.tcl("knob", "Read1.absent", "3")
        blur = nuke.nodes.Blur(inputs=[read])
        self.assertEqual(nuke.tcl("value [input Blur1 0].name"), read.name())
        self.assertEqual(nuke.tcl("class [node Blur1]"), blur.Class())

    def test_project_colors(self):
        profiles = json.loads(Path(__file__).with_name("color_digests.json").read_text())
        expected = profiles[str(nuke.NUKE_VERSION_MAJOR)]
        root = nuke.root()
        self.assertIsInstance(root, nuke.Group)
        old = nuke.nodes.Read()
        old_menu = old["colorspace"].values()
        self.assertEqual(menu_digest(old_menu), expected["restored"])
        config = root["OCIO_config"]
        self.assertEqual(menu_digest(config.values()), expected["configs"])
        root["colorManagement"].setValue("OCIO")
        for idx, entry in enumerate(config.values()):
            name = entry.split("\t")[0]
            if name == "custom":
                continue
            with self.subTest(config=name):
                config.setValue(idx)
                self.assertEqual(config.value(), name)
                read = nuke.nodes.Read()
                items = read["colorspace"].values()
                self.assertEqual(menu_digest(items), expected[name])
                self.assertEqual(nuke.nodes.Write()["colorspace"].values(), items)
                read["colorspace"].setValue(1)
                self.assertEqual(read["colorspace"].value(), items[1].split("\t")[0])
                self.assertEqual(read["colorspace"].getValue(), 1.0)
                self.assertEqual(old["colorspace"].values(), old_menu)

        # values() includes menu metadata. Nuke treats the full row as an
        # unknown item when written back, and falls back to its default config.
        entry = config.values()[0]
        self.assertFalse(config.setValue(entry))
        self.assertEqual(config.value(), entry.split("\t")[0])
        fallback = nuke.nodes.Read()["colorspace"].values()
        self.assertEqual(menu_digest(fallback), expected["nuke-default"])
        self.assertTrue(config.setValue(0))
        self.assertEqual(menu_digest(config.values()), expected["configs"])

    def test_selection_utilities_and_user_knobs(self):
        a = nuke.createNode("Read")
        b = nuke.createNode("Blur")
        w = nuke.createNode("Write")
        self.assertEqual(w.input(0), b)
        self.assertEqual(b.input(0), a)
        self.assertEqual(nuke.selectedNodes(), [w])
        a["selected"].setValue(True)
        self.assertEqual(nuke.selectedNodes(), [a, w])
        nukescripts.clear_selection_recursive()
        self.assertEqual(nuke.selectedNodes(), [])
        with self.assertRaises(ValueError):
            nuke.selectedNode()
        self.assertEqual(nukescripts.findNextNodeName("Read"), "Read2")
        self.assertEqual(nukescripts.replaceHashes("v#/shot.####.exr"), "v%01d/shot.%04d.exr")
        a.addKnob(nuke.String_Knob("artist", "Artist"))
        nuke.tcl("knob Read1.artist {A B}")
        self.assertEqual(a.knob("artist").value(), "A B")


if __name__ == "__main__":
    unittest.main(argv=[__file__])
