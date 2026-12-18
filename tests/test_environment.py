import importlib.util
import json
import os
import subprocess
import sys
import textwrap
import unittest
from pathlib import Path


def run_python(script, *, version="17.1v3", mode="terminal", edition="Nuke"):
    env = dict(os.environ, NUKE_API_VERSION=version, NUKE_API_MODE=mode,
               NUKE_API_EDITION=edition, QT_QPA_PLATFORM="offscreen")
    return subprocess.run([sys.executable, "-c", textwrap.dedent(script)], env=env,
                          text=True, capture_output=True, timeout=30)


class EnvironmentTests(unittest.TestCase):
    def test_offline_script_reader(self):
        result = run_python(r'''
            import nukescripts, nuke, sys
            events = []
            nuke.addOnCreate(lambda: events.append(nuke.thisNode().name()), nodeClass="Blur")
            group = nuke.nodes.Group()
            with group:
                nuke.scriptReadText("""
                    NoOp {name Source addUserKnob {1 tag l Tag} tag "shot 01"}
                    Blur {
                        name Soft
                        size 9
                        onCreate {events.append('untrusted')}
                        knobChanged {events.append('changed')}
                        onDestroy {events.append('destroyed')}
                    }
                """)
                assert nuke.tcl("value", "Soft.size") == "9"
                assert group.node("Source")["tag"].value() == "shot 01"
                node = nuke.toNode("Soft")
                assert node.input(0) is group.node("Source")
                node.showControlPanel()
                node["size"].setValue(12)
                nuke.delete(node)
                assert events == ["Soft"], events
                try:
                    nuke.scriptReadText("Group {}\nUnsupportedNode {}")
                except RuntimeError:
                    pass
                else:
                    raise AssertionError("unsupported node accepted")
                assert nuke.thisGroup() is group
            assert "PySide6" not in sys.modules
        ''')
        self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(importlib.util.find_spec("PySide6"), "PySide6 required")
    def test_node_control_panel(self):
        result = run_python(r'''
            import nuke
            from PySide6.QtWidgets import QApplication, QDialog, QLineEdit
            def panels():
                return [w for w in QApplication.topLevelWidgets()
                        if isinstance(w, QDialog) and w.isVisible()]
            nuke.toNode("preferences")["dot_node_scale"].setValue(1)
            for node, size in [(nuke.nodes.Read(), (80, 66)), (nuke.nodes.NoOp(), (80, 20)),
                               (nuke.nodes.Dot(), (12, 12)), (nuke.nodes.Group(), (80, 30))]:
                assert (node.screenWidth(), node.screenHeight()) == size
            blur = nuke.nodes.Blur()
            assert (blur.screenWidth(), blur.screenHeight()) == (80, 32)
            blur["label"].setValue("one\ntwo")
            assert blur.screenHeight() == 58
            assert blur.showControlPanel() is None
            dialog, = panels()
            assert dialog.windowTitle() == blur.name() and not dialog.isModal()
            blur.showControlPanel(forceFloat=True)
            assert panels() == [dialog]
            color = dialog.findChild(QLineEdit, "tile_color")
            color.setText("0xff1122ff")
            color.editingFinished.emit()
            assert blur["tile_color"].value() == 0xff1122ff
            blur["tile_color"].setValue(0x12345600)
            assert color.text() == "0x12345600"
            size = dialog.findChild(QLineEdit, "size")
            size.setText("4 8")
            size.editingFinished.emit()
            assert blur["size"].value() == [4, 8]
            blur["size"].setValue(6)
            assert size.text() == "6", size.text()
            dialog.close()
            assert not panels()
            blur.showControlPanel()
            assert len(panels()) == 1
            nuke.delete(blur)
            assert not panels()
        ''', mode="GUI")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_environment_builds(self):
        script = """
            import nuke, os
            version = os.environ["NUKE_API_VERSION"]
            e = nuke.env
            assert e['NukeVersionString'] == version
            print(repr((e['NukeVersionDate'], e['NukeVersionPhaseNumber'])))
            assert e.has_key('VFXReferencePlatform') == version.startswith('17.')
            assert len(e) == (31 if version.startswith('17.') else 30)
            assert e['ExecutablePath'].endswith(('.exe', version.split('v')[0]))
            assert version.replace('v', '.') in e['NukeLibraryPath']
            assert e['gui'] is False
            assert e['interactive'] is True
            assert e['nukex'] is True
        """
        for version, metadata in [
            ("15.1v10", ("Oct 10 2025", 389583)), ("16.0v7", ("Nov 14 2025", 411728)),
            ("17.0v2", ("Apr  8 2026", 494552)), ("17.1v2", ("Sep 22 2026", 596552)),
            ("17.0v5", ("", 0)), ("17.1v3", ("", 0)), ("15.1v99", ("", 0)),
        ]:
            with self.subTest(version=version):
                result = run_python(script, version=version, edition="NukeX")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.strip(), repr(metadata))

    def test_environment_invalid_threads(self):
        result = run_python("""
            import nuke
            try:
                nuke.env['threads'] = '4'
            except TypeError as exc:
                assert str(exc) == "'str' object cannot be interpreted as an integer"
                assert nuke.env['threads'] == -1
            else:
                raise AssertionError('accepted non-integer thread count')
        """)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_plugin_environment(self):
        result = run_python(r"""
            import os, sys
            from pathlib import Path
            from tempfile import TemporaryDirectory

            with TemporaryDirectory() as temp:
                user, studio, tools = [Path(temp) / name for name in ("user", "studio tools", "extra")]
                for directory in (user, studio, tools):
                    directory.mkdir()
                    for script in ("init.py", "menu.py"):
                        (directory / script).write_text("raise AssertionError('unexpected startup')")
                (studio / "offline_probe.py").write_text("source = 'studio'")
                (tools / "offline_probe.py").write_text("source = 'tools'")
                os.environ["NUKE_USER_DIR"] = str(user)
                os.environ["NUKE_PATH"] = os.pathsep.join([str(studio), "", str(tools), str(studio)])
                import nukescripts, nuke
                expected = [path.as_posix() for path in (user, studio, tools)]
                assert nuke.pluginPath()[:3] == sys.path[:3] == expected
                assert nuke.pluginPath().count(studio.as_posix()) == 1
                os.environ.pop("NUKE_PATH")
                assert nuke.pluginExists("offline_probe")
                assert "offline_probe" not in sys.modules
                import offline_probe
                assert offline_probe.source == "studio"
                assert "tkinter" not in sys.modules
        """)
        self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(importlib.util.find_spec("PySide6"), "PySide6 required")
    def test_plugin_icons(self):
        result = run_python("""
            from pathlib import Path
            from tempfile import TemporaryDirectory
            import nuke
            from PySide6.QtGui import QImage, QColor

            with TemporaryDirectory() as temp:
                for color in ("red", "blue"):
                    directory = Path(temp) / color
                    directory.mkdir()
                    image = QImage(8, 8, QImage.Format.Format_RGB32)
                    image.fill(QColor(color))
                    assert image.save(str(directory / "OfflineIcon.png"))
                    nuke.pluginAddPath(directory.as_posix(), addToSysPath=False)
                menu = nuke.menu("Nuke").addMenu("Studio", icon="OfflineIcon.png")
                item = menu.addCommand("OfflineIcon", "pass")
                for entry in (menu, item):
                    assert entry.icon() == "OfflineIcon.png"
                    assert entry.action().icon().pixmap(8).toImage().pixelColor(0, 0) == QColor("blue")
                nuke.pluginAddPath((Path(temp) / "red").as_posix())
                item.setIcon("OfflineIcon.png")
                assert item.action().icon().pixmap(8).toImage().pixelColor(0, 0) == QColor("red")
        """, mode="GUI")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_tprint_uses_original_stderr(self):
        result = run_python("""
            import contextlib
            import io
            import nuke

            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                nuke.tprint("frame", 42)
        """)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertEqual(result.stderr, "frame 42\n")

    @unittest.skipUnless(os.name == "nt", "Windows HOME initialization")
    def test_windows_home_at_import(self):
        for configured in (None, "D:/custom home"):
            with self.subTest(configured=configured):
                result = run_python(f"configured = {configured!r}\n" + textwrap.dedent("""
                    import os
                    from pathlib import Path

                    if configured is None:
                        os.environ.pop("HOME", None)
                        expected = str(Path.home())
                    else:
                        expected = configured
                        os.environ["HOME"] = expected
                    import nuke
                    assert os.getenv("HOME") == expected
                    assert nuke.tcl("getenv", "HOME") == expected
                """))
                self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(importlib.util.find_spec("PySide6"), "PySide6 required")
    def test_gui_menus(self):
        result = run_python("""
            import nuke
            from PySide6.QtGui import QAction
            assert nuke.menu("Unknown") is None
            root = nuke.menu("Nuke")
            studio = root.addMenu("Studio")
            calls = []
            item = studio.addCommand("Tools/Run", lambda: calls.append(1), "Ctrl+R")
            assert isinstance(item.action(), QAction)
            item.action().trigger()
            assert calls == [1] and item.shortcut() == "Ctrl+R"
            assert nuke.menu("Nuke").findItem("Studio/Tools/Run") is item
            item.setScript("nuke.nodes.Blur(name='MenuBlur')")
            item.invoke()
            assert nuke.toNode("MenuBlur") is not None
            assert studio.addCommand("Tools/Run", "pass") is item
            sep = studio.addSeparator(index=0)
            assert studio.items()[0] is sep and sep.action().isSeparator()
            assert studio.removeItem("Tools/Run") and not studio.removeItem("Tools/Run")
            assert studio.clearMenu() and not studio.items()
            blur = nuke.menu("Nodes").menu("Filter/Blur")
            blur.invoke()
            assert nuke.selectedNode().Class() == "Blur"
            nuke.scriptClear()
            assert root.menu("Studio") is studio
        """, mode="GUI")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_terminal_hotkeys(self):
        result = run_python("""
            import nuke, sys
            try:
                nuke.hotkeys()
            except RuntimeError as exc:
                assert str(exc) == "not in GUI mode"
            else:
                raise AssertionError("expected GUI guard")
            assert "PySide6" not in sys.modules
        """)
        self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(importlib.util.find_spec("PySide6"), "PySide6 required")
    def test_gui_toolbars(self):
        for version in ("16.0v7", "17.1v3"):
            with self.subTest(version=version):
                result = run_python("""
                    import nuke
                    nodes = nuke.toolbar("Nodes", create=False)
                    assert isinstance(nodes, nuke.Menu) and nodes is nuke.menu("Nodes")
                    assert nodes.findItem("Filter/Blur").shortcut() == "B"
                    assert nuke.toolbar("Studio", False) is None
                    assert nuke.menu("Studio") is None
                    studio = nuke.toolbar("Studio")
                    assert type(studio) is nuke.Menu and studio is nuke.menu("Studio")
                    tools = nuke.ToolBar("Tools")
                    assert tools.name() == "Tools"
                    entry = tools.addCommand("Sub/Test", "pass")
                    assert nuke.toolbar("Tools", False).findItem("Sub/Test") is entry
                    assert nuke.menu("Tools").removeItem("Sub/Test")
                    assert tools.findItem("Sub/Test") is None
                    for name in ("Nodes", "Studio", "Tools"):
                        try:
                            nuke.ToolBar(name)
                        except RuntimeError as exc:
                            assert "already exists" in str(exc)
                        else:
                            raise AssertionError("duplicate toolbar")
                    nuke.scriptClear()
                    assert nuke.toolbar("Studio") is studio
                """, mode="GUI", version=version)
                self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(importlib.util.find_spec("PySide6"), "PySide6 required")
    def test_gui_actions_and_hotkeys(self):
        result = run_python(r"""
            import nuke
            from PySide6.QtGui import QAction

            keys = nuke.hotkeys()
            assert keys.startswith(" Nuke\n") and "         Blur\tB\n" in keys
            nuke.toolbar("Custom").addCommand("Standalone", "pass", "F6")
            assert nuke.hotkeys() == keys
            studio = nuke.menu("Nuke").addMenu("Studio")
            action = QAction("&Render")
            calls = []
            action.triggered.connect(lambda: calls.append(1))
            assert studio.addAction(action) is True
            item = studio.findItem("Render")
            assert item.action() is action and item.name() == "&Render"
            item.invoke()
            action.trigger()
            assert calls == [1, 1]
            action.setShortcut("Ctrl+Alt+7")
            item.setEnabled(False)
            assert studio.updateMenuItems() is None
            assert not action.isEnabled() and item.shortcut() == "Ctrl+Alt+7"
            studio.addSeparator()
            studio.addCommand("More/No shortcut", "pass")
            assert ("     Studio\n         Render\tCtrl+Alt+7\n         \n"
                    "         More\n             No shortcut\n\n\n") in nuke.hotkeys()
            item.setShortcut("F8")
            assert "Render\tF8\n" in nuke.hotkeys()
            assert studio.removeItem("Render") and "Render\tF8\n" not in nuke.hotkeys()
            assert nuke.menu("Nuke").removeItem("Studio") and nuke.hotkeys() == keys
        """, mode="GUI")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_viewer_window(self):
        result = run_python("""
            import nuke
            root_window = nuke.activeViewer()
            assert isinstance(root_window, nuke.ViewerWindow)
            group = nuke.nodes.Group()
            with group:
                first = nuke.nodes.Constant()
                second = nuke.nodes.Blur()
                nuke.connectViewer(0, first)
                window = nuke.activeViewer()
                assert window.node().parent() is group
                nuke.connectViewer(3, second)
                assert window.activeInput() == 3 and window.node().input(3) is second
                window.activateInput(0, secondary=True)
                assert window.activeInput(True) == 0
                nuke.connectViewer(3, None)
                assert window.node().input(3) is second
                try:
                    window.activateInput(1)
                except ValueError:
                    pass
                else:
                    raise AssertionError("disconnected Viewer input accepted")
                assert window.showOverlay(False) and not window.isOverlayShown()
                assert not window.showOverlay(False)
                box = dict(x=100, y=20, r=400, t=500)
                window.node().setRoi(box)
                assert window.node().roi() == box
                nuke.frame(22)
                assert window.node()["frame"].value() == 22
                nuke.root()["views"].fromScript("left #ffffff\\nright #ffffff")
                assert window.setView("right") and window.view() == "right"
                assert window.nextView() and window.view() == "left"
            nuke.delete(group)
            assert nuke.activeViewer() is root_window
            nuke.scriptClear()
            assert nuke.activeViewer().node() is nuke.toNode("Viewer1")
        """, mode="GUI", version="15.1v10")
        self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(importlib.util.find_spec("PySide6"), "PySide6 required")
    def test_gui_callback_order(self):
        result = run_python("""
            import nuke
            from PySide6.QtWidgets import QApplication
            events = []
            nuke.addUpdateUI(lambda: events.append(("update", nuke.thisNode())), nodeClass="Blur")
            nuke.addAutolabel(lambda: events.append(("label", nuke.thisNode())), nodeClass="Blur")
            blur = nuke.nodes.Blur()
            blur["size"].setValue(3)
            assert not events
            QApplication.instance().processEvents()
            assert events == [("update", blur), ("label", blur)]
            blur["knobChanged"].setValue("events.append(('knob', nuke.thisKnob().name()))")
            nuke.addKnobChanged(lambda: events.append(("global", nuke.thisKnob().name())), node=blur)
            blur["size"].setValue(4)
            assert events[-2:] == [("knob", "size"), ("global", "size")]
        """, mode="GUI")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_python_panel_model(self):
        result = run_python("""
            import sys
            from nukescripts.panels import PythonPanel
            import nuke, nukescripts
            assert nukescripts.PythonPanel is PythonPanel
            panel = PythonPanel("Settings", "studio.settings")
            knob = nuke.String_Knob("path", "Path")
            panel.addKnob(knob)
            assert panel.knobs()["path"] is knob and isinstance(knob.node(), nuke.PanelNode)
            assert knob.node() not in nuke.allNodes()
            knob.setValue("one two")
            saved = panel.writeKnobs(nuke.TO_SCRIPT | nuke.WRITE_ALL)
            knob.setValue("")
            assert panel.readKnobs(saved) and knob.value() == "one two"
            panel.removeKnob(knob)
            assert "path" not in panel.knobs() and knob.node() is None
            assert "PySide6" not in sys.modules
        """)
        self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(importlib.util.find_spec("PySide6"), "PySide6 required")
    def test_python_panel_modal(self):
        result = run_python("""
            import nuke, nukescripts
            from PySide6 import QtCore, QtWidgets
            changes = []
            class Settings(nukescripts.PythonPanel):
                def knobChanged(self, knob):
                    assert knob is nuke.thisKnob()
                    changes.append(knob.name())
                    if knob is toggle:
                        name.setEnabled(toggle.value())
            panel = Settings("Settings")
            name = nuke.String_Knob("text", "Text")
            toggle = nuke.Boolean_Knob("edit", "Edit")
            panel.addKnob(name)
            panel.addKnob(toggle)
            observed = []
            def edit():
                dialog = QtWidgets.QApplication.activeModalWidget()
                dialog.findChild(QtWidgets.QCheckBox, "edit").click()
                dialog.findChild(QtWidgets.QLineEdit, "text").setText("edited")
                observed.append(name.value())
                dialog.findChild(QtWidgets.QPushButton, "OK").click()
            QtCore.QTimer.singleShot(0, edit)
            assert panel.showModalDialog()
            assert observed == ["edited"] and changes == ["showPanel", "edit", "text", "OK"]
            QtCore.QTimer.singleShot(0, panel.cancel)
            assert panel.showModalDialog() is False and name.value() == "edited"
            panel.show()
            name.setValue("modeless")
            assert changes[-1] == "text"
            panel.close()
        """, mode="GUI")
        self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(importlib.util.find_spec("PySide6"), "PySide6 required")
    def test_int_knob_editors(self):
        result = run_python("""
            import nuke, nukescripts
            from PySide6.QtWidgets import QLineEdit, QSlider
            knob = nuke.Int_Knob("count", "Count")
            knob.setRange(2, 8)
            panel = nukescripts.PythonPanel("Settings")
            panel.addKnob(knob)
            panel.create()
            widget = knob.makeWidget()
            slider = widget.findChild(QSlider)
            slider.setValue(500)
            assert knob.value() == 5
            field = panel._dialog.findChild(QLineEdit, "count")
            assert field.text() == "5"
            field.setText("12")
            field.editingFinished.emit()
            assert knob.value() == 12 and slider.value() == 1000
            knob.setRange(0, 24)
            assert slider.value() == 500
            knob.setName("quantity")
            assert panel.knobs()["quantity"] is knob and field.objectName() == "quantity"
            panel.removeKnob(knob)
            panel.destroy()
        """, mode="GUI")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_temp_dir_at_import(self):
        for configured in (False, True):
            with self.subTest(configured=configured):
                result = run_python(f"configured = {configured}\n" + textwrap.dedent("""
                    import os
                    from pathlib import Path
                    from tempfile import gettempdir

                    if configured:
                        expected = Path(gettempdir()) / "custom Nuke cache"
                        os.environ["NUKE_TEMP_DIR"] = str(expected)
                    else:
                        os.environ.pop("NUKE_TEMP_DIR", None)
                        expected = Path(gettempdir() if os.name == "nt" else "/var/tmp") / "nuke"
                    import nukescripts, nuke
                    assert os.getenv("NUKE_TEMP_DIR") == expected.as_posix()
                    assert nuke.tcl("getenv", "NUKE_TEMP_DIR") == expected.as_posix()
                """))
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_preferences_snapshot(self):
        result = run_python(r"""
            import os
            from pathlib import Path
            from tempfile import TemporaryDirectory

            with TemporaryDirectory() as temp:
                directory = Path(temp)
                os.environ["NUKE_USER_DIR"] = temp
                ini = directory / "uistate.ini"
                ini.write_text("[General]\nmaxPanels=4\nnukeNumberOfThreads=8\n"
                               "[frameserver]\nworkercount=3\n[viewer]\nblob=@ByteArray(abc)\n")
                nk = directory / "preferences16.0.nk"
                nk.write_text('Preferences {\n maxPanels 2\n show_grid true\n'
                              ' Viewer3DHotkeys 2\n NodeColor 0xabcdef00\n'
                              ' addUserKnob {1 note l "Note"}\n note "two\nlines"\n'
                              ' GridWidth invalid\n AutoSaveName "\\[puts hello]"\n}\n')
                (directory / "preferences17.0.nk").write_text("Preferences {\n maxPanels 7\n}\n")
                before = {p: p.read_bytes() for p in directory.iterdir()}
                import nukescripts, nuke
                prefs = nuke.toNode("preferences")
                os.environ["NUKE_TEMP_DIR"] = str(directory / "cache with spaces")
                expected_cache = os.environ["NUKE_TEMP_DIR"] + "/localize"
                assert prefs["localCachePath"].evaluate() == expected_cache
                assert nuke.tcl("value", "preferences.localCachePath") == expected_cache
                assert nuke.tcl("getenv", "NUKE_API_ABSENT_TEST_VAR", "fallback") == "fallback"
                assert prefs.Class() == "Preferences" and prefs.fullName() == "preferences"
                assert prefs not in nuke.allNodes() and prefs not in nuke.root().nodes()
                assert prefs["maxPanels"].value() == 2 and prefs["show_grid"].value() is True
                assert prefs["GridWidth"].value() == 110
                assert prefs["Viewer3DHotkeys"].value() == "2"
                assert prefs["Viewer3DHotkeys"].getValue() == 2
                assert prefs["NodeColor"].value() == 0xabcdef00
                assert prefs["note"].value() == "two\nlines"
                assert prefs["AutoSaveName"].value() == "[puts hello]"
                assert prefs["nukeNumberOfThreads"].value() == 8
                assert prefs["frameserver/workercount"].value() == 3
                assert prefs.knob("viewer/blob") is None
                prefs["nukeNumberOfThreads"].setValue(12)
                nuke.tcl("knob", "preferences.maxPanels", "3")
                nuke.scriptClear()
                assert nuke.toNode("preferences") is prefs
                assert prefs["maxPanels"].value() == 3
                assert prefs["nukeNumberOfThreads"].value() == 12
                assert {p: p.read_bytes() for p in directory.iterdir()} == before
                nk.unlink()
                assert prefs["maxPanels"].value() == 3
        """, version="16.0v7")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_auto_version_selection(self):
        script = """
            import os
            from pathlib import Path
            from tempfile import TemporaryDirectory
            from unittest.mock import patch

            os.environ.pop("NUKE_API_VERSION")
            with TemporaryDirectory() as temp:
                root = Path(temp)
                for version in versions:
                    directory = root / ("Nuke" + version)
                    directory.mkdir()
                    (directory / ("Nuke" + version.split("v")[0] + ".exe")).touch()
                (root / "Nuke17.1v50").mkdir()
                os.environ["ProgramW6432"] = temp
                with patch("sys.platform", "win32"):
                    import nukescripts, nuke
                if nuke.NUKE_VERSION_STRING in versions:
                    plugins = root / ("Nuke" + nuke.NUKE_VERSION_STRING) / "plugins"
                    exe = plugins.parent / ("Nuke" + nuke.NUKE_VERSION_STRING.split("v")[0] + ".exe")
                    assert nuke.env["ExecutablePath"] == exe.as_posix()
                    assert nuke.pluginPath()[-1] == plugins.as_posix()
                    assert (plugins / "icons").as_posix() not in nuke.pluginPath()
                print(nuke.NUKE_VERSION_STRING)
        """
        for versions, expected in [([], "17.1v3"), (["18.0v1"], "17.1v3"),
                                   (["18.0v1", "15.1v9", "15.1v12"], "15.1v12")]:
            with self.subTest(versions=versions):
                result = run_python(f"versions = {versions!r}\n" + textwrap.dedent(script))
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.strip(), expected)
                if expected == "15.1v12":
                    self.assertIn("tested on Nuke 15.1v10", result.stderr)

    def test_import_nukescripts_first_and_freeze_version(self):
        script = """
            import hashlib, os, sys
            import nukescripts
            os.environ["NUKE_API_VERSION"] = "unsupported"
            import nuke
            assert nuke.GUI is nuke.env["gui"] is False
            assert not any(m.startswith(("PySide", "shiboken")) for m in sys.modules)
            assert "tkinter" not in sys.modules
            assert nuke.NUKE_VERSION_MAJOR == nuke.env["NukeVersionMajor"]
            assert nuke.NUKE_VERSION_MINOR == nuke.env["NukeVersionMinor"]
            assert nuke.NUKE_VERSION_RELEASE == nuke.env["NukeVersionRelease"]
            menu = nuke.nodes.Read()["colorspace"].values()
            print(nuke.NUKE_VERSION_STRING, hashlib.sha256("\\n".join(menu).encode()).hexdigest())
            try:
                nuke.getInput("Title")
            except RuntimeError:
                pass
            else:
                raise AssertionError("dialog available in terminal mode")
            try:
                nuke.Panel("Test").show()
            except RuntimeError:
                pass
            else:
                raise AssertionError("panel available in terminal mode")
        """
        menus = json.loads(Path(__file__).with_name("color_digests.json").read_text())
        for version in ("15.1v10", "16.0v7", "17.0v5", "17.1v3"):
            with self.subTest(version=version):
                result = run_python(script, version=version)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.strip(), version + " " + menus[version[:2]]["initial"])

    def test_invalid_configuration(self):
        result = run_python("import nuke", edition="unsupported")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("NUKE_API_EDITION", result.stderr)
        for version, mode, setting in [("99", "terminal", "NUKE_API_VERSION"),
                                       ("15.2v5", "terminal", "NUKE_API_VERSION"),
                                       ("15.1vX", "terminal", "NUKE_API_VERSION"),
                                       ("16.0", "render", "NUKE_API_MODE")]:
            with self.subTest(setting=setting):
                result = run_python("import nukescripts", version=version, mode=mode)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(setting, result.stderr)

    def test_untested_build_uses_same_branch_profile(self):
        script = """
            import warnings
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always", RuntimeWarning)
                import nukescripts, nuke
            print(nuke.NUKE_VERSION_STRING, nuke.env["NukeVersionRelease"])
            print(nuke.root()["OCIO_config"].values(), nuke.nodes.Read()["colorspace"].values())
            print([str(w.message) for w in caught if issubclass(w.category, RuntimeWarning)])
        """
        reference = run_python(script, version="15.1v10")
        result = run_python(script, version="15.1v5")
        self.assertEqual(reference.returncode, 0, reference.stderr)
        self.assertEqual(result.returncode, 0, result.stderr)
        reported, menus, warning = result.stdout.splitlines()
        self.assertEqual(reported, "15.1v5 5")
        self.assertEqual(menus, reference.stdout.splitlines()[1])
        self.assertEqual(reference.stdout.splitlines()[2], "[]")
        self.assertEqual(warning.count("15.1v5"), 1)
        self.assertIn("tested on Nuke 15.1v10", warning)

    @unittest.skipUnless(importlib.util.find_spec("PySide6"), "requires nuke-api[gui]")
    def test_gui_ownership_and_modal_dialog(self):
        script = """
            import nuke, nukescripts
            from PySide6.QtCore import QTimer
            from PySide6.QtWidgets import QApplication, QDialog, QInputDialog, QMessageBox
            app = QApplication.instance()
            assert app is not None and nuke.GUI is nuke.env["gui"] is True
            assert nuke.env["nukex"] is False
            assert not app.topLevelWidgets()
            class ToolDialog(QDialog):
                pass
            dialog = ToolDialog()
            QTimer.singleShot(0, dialog.accept)
            assert dialog.exec() == QDialog.DialogCode.Accepted
            def enter_text():
                widget = app.activeModalWidget()
                assert isinstance(widget, QInputDialog)
                widget.setTextValue("approved")
                widget.accept()
            QTimer.singleShot(0, enter_text)
            assert nuke.getInput("Description", "draft") == "approved"
            buttons = QMessageBox.StandardButton
            def choose(button):
                def click():
                    dialog = app.activeModalWidget()
                    dialog.button(button).click()
                QTimer.singleShot(0, click)
                return nuke.askWithCancel("Proceed?")
            assert choose(buttons.Yes) is True
            assert choose(buttons.No) is False
            try:
                choose(buttons.Cancel)
            except nuke.CancelledError:
                pass
            else:
                raise AssertionError("Cancel should raise CancelledError")
        """
        for existing in (False, True):
            with self.subTest(existing=existing):
                setup = ""
                check = ""
                if existing:
                    setup = "from PySide6.QtWidgets import QApplication\noriginal = QApplication([])\n"
                    check = "\nassert original is app"
                result = run_python(setup + textwrap.dedent(script) + check, mode="GUI")
                self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(importlib.util.find_spec("PySide6"), "requires nuke-api[gui]")
    def test_simple_panel_dialog(self):
        result = run_python(r"""
            import nuke
            from PySide6.QtCore import Qt, QTimer
            from PySide6.QtTest import QTest
            from PySide6.QtWidgets import (
                QApplication, QCheckBox, QComboBox, QLineEdit, QPlainTextEdit, QPushButton,
            )

            panel = nuke.Panel("Output", 500)
            panel.addSingleLineInput("Shot", "010")
            panel.addEnumerationPulldown("Format", r"exr {png preview}")
            panel.addBooleanCheckBox("Preview", 0)
            panel.addMultilineTextInput("Notes", "")
            panel.addExpressionInput("Scale", "3 * 2")
            assert not QApplication.topLevelWidgets()

            def show_and_click(label, shot, expected_buttons, *, press_enter=False):
                errors = []
                def edit():
                    dialog = QApplication.activeModalWidget()
                    try:
                        assert dialog.windowTitle() == "Output"
                        assert dialog.width() >= 500
                        buttons = sorted(dialog.findChildren(QPushButton), key=lambda b: b.x())
                        assert [button.text() for button in buttons] == expected_buttons
                        shot_input = dialog.findChild(QLineEdit, "Shot")
                        shot_input.setText(shot)
                        dialog.findChild(QComboBox, "Format").setCurrentIndex(1)
                        dialog.findChild(QCheckBox, "Preview").setChecked(True)
                        dialog.findChild(QPlainTextEdit, "Notes").setPlainText("one\ntwo")
                        button = next(b for b in buttons if b.text() == label)
                        if press_enter:
                            assert button.isDefault()
                            shot_input.setFocus()
                            QTest.keyClick(shot_input, Qt.Key.Key_Return)
                        else:
                            button.click()
                    except Exception as exc:
                        errors.append(exc)
                        dialog.reject()

                QTimer.singleShot(0, edit)
                code = panel.show()
                if errors:
                    raise errors[0]
                return code

            assert show_and_click("Cancel", "discarded", ["OK", "Cancel"]) == 0
            assert panel.value("Shot") == "010"
            assert panel.value("Format") is None
            assert show_and_click("OK", "020", ["OK", "Cancel"], press_enter=True) == 1
            assert panel.value("Shot") == "020"
            assert panel.value("Format") == "png preview"
            assert panel.value("Preview") is True
            assert panel.value("Notes") == "one\ntwo"
            assert panel.value("Scale") == 6.0
            custom_buttons = ["Back", "Apply", "Save"]
            for name in custom_buttons:
                panel.addButton(name)
            assert show_and_click("Save", "030", custom_buttons) == 2
            assert panel.value("Shot") == "030"
        """, mode="GUI")
        self.assertEqual(result.returncode, 0, result.stderr)
