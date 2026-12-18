"""Offline-only checks for opaque gizmos and deliberately incomplete files."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import nuke


class GizmoTests(unittest.TestCase):
    def setUp(self):
        nuke.scriptClear()
        directory = TemporaryDirectory(prefix="offline gizmos ")
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name)
        nuke.pluginAddPath(self.folder.as_posix(), addToSysPath=False)

    def test_only_header_is_loaded(self):
        (self.folder / "StudioTool.gizmo").write_text("""
# A header may follow other records.
add_layer {test test.r}
Gizmo {
 inputs 1+1
 selected true
 onCreate {nuke.thisNode()["tag"].setValue("executed")}
 knobChanged {nuke.thisNode()["tag"].setValue("changed")}
 addUserKnob {1 tag}
 tag "initial"
 addUserKnob {2 plate l "Source image"}
 plate "shots/first frame.exr"
 addUserKnob {3 steps l R R 1 8}
 steps 4
 addUserKnob {41 soft l Softness T Blur1.size}
 addUserKnob {22 button T "print(42)"}
}
MissingVendorPlugin {
 addUserKnob {1 internal}
""", encoding="utf-8-sig")
        source = nuke.createNode("Read", inpanel=False)
        with nuke.nodes.Group() as parent:
            a = nuke.nodes.StudioTool(steps=5)
            self.assertEqual(nuke.selectedNodes(), [])
            b = nuke.createNode("StudioTool", "soft 3", inpanel=False)
            self.assertEqual(nuke.selectedNodes(), [b])
            self.assertEqual(parent.nodes(), [a, b])
            self.assertEqual((a.minInputs(), a.maxInputs()), (2, 2))
            self.assertTrue(b.setInput(1, a))
            self.assertIs(b.input(1), a)
            self.assertEqual(a.nodes(), [])
            self.assertIsNone(a.knob("internal"))
            self.assertIsNone(a.knob("button"))
            self.assertIsInstance(a["plate"], nuke.File_Knob)
            self.assertEqual(a["plate"].value(), "shots/first frame.exr")
            self.assertEqual((a["steps"].value(), b["steps"].value()), (5, 4))
            self.assertEqual((a["steps"].minimum(), a["steps"].maximum()), (1, 8))
            self.assertIsInstance(a["soft"], nuke.Link_Knob)
            a["soft"].setValue(2.5)
            self.assertEqual((a["soft"].value(), b["soft"].value()), (2.5, "3"))
            self.assertEqual((a["tag"].value(), b["tag"].value()), ("initial", "initial"))
        self.assertEqual(nuke.selectedNodes(), [source])

    def test_path_order_and_builtin_precedence(self):
        lower = self.folder / "lower"
        lower.mkdir()
        nuke.pluginAppendPath(lower.as_posix(), addToSysPath=False)
        (lower / "PriorityTool.gizmo").write_text("Group {inputs 0}", encoding="utf-8")
        (self.folder / "PriorityTool.gizmo").write_text("Gizmo {label first}", encoding="utf-8")
        (self.folder / "PriorityTool.py").write_text("raise AssertionError", encoding="utf-8")
        (self.folder / "Blur.gizmo").write_text("Gizmo {label shadow}", encoding="utf-8")
        self.assertEqual(nuke.createNode("Blur", inpanel=False).Class(), "Blur")
        self.assertNotIsInstance(nuke.nodes.Blur(), nuke.Gizmo)
        a = nuke.createNode("PriorityTool", inpanel=False)
        self.assertEqual(a["label"].value(), "first")
        self.assertEqual(a.maxInputs(), 1)
        nuke.pluginAddPath(lower.as_posix(), addToSysPath=False)
        b = nuke.createNode("PriorityTool", inpanel=False)
        self.assertEqual((b.Class(), b.name(), b.maxInputs()), ("Group", "Group1", 0))
        self.assertIsNone(b.input(0))

    def test_errors_leave_graph_unchanged(self):
        source = nuke.createNode("NoOp", inpanel=False)
        with self.assertRaises(AttributeError):
            nuke.nodes.UnavailableTool()
        with self.assertRaisesRegex(RuntimeError, "UnavailableTool: Unknown command"):
            nuke.createNode("UnavailableTool", inpanel=False)
        path = self.folder / "BrokenTool.gizmo"
        for text in ("", "Gizmo {", "Gizmo {selected true inputs invalid}"):
            path.write_text(text, encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "BrokenTool.gizmo"):
                nuke.createNode("BrokenTool", inpanel=False)
            self.assertEqual(nuke.selectedNodes(), [source])
            self.assertEqual(nuke.allNodes(), [source])
