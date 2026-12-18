# nuke-api

Debug compositing scripts in Python 3.10 or later without installing Foundry Nuke. Your scripts use the familiar `import nuke` and `import nukescripts` statements. The node graph and knob values live in memory for the duration of the process.

## Installation

### From GitHub

Activate your project's virtual environment and make sure Git is on your PATH. To install from the `main` branch, run:

```powershell
python -m pip install "nuke-api @ git+https://github.com/pushkarev-alexandr/nuke-api.git@main"
```

For PySide6 widgets and dialogs, use the GUI extra:

```powershell
python -m pip install "nuke-api[gui] @ git+https://github.com/pushkarev-alexandr/nuke-api.git@main"
```

Verify both imports and print the selected Nuke version:

```powershell
python -c "import nuke, nukescripts; print(nuke.NUKE_VERSION_STRING)"
```

To use the same revision across machines, pin a commit in your project's `requirements-dev.txt`:

```text
nuke-api @ git+https://github.com/pushkarev-alexandr/nuke-api.git@8298cd0a91fc6bc31408b04b4c820ab9f9865273
```

Install the pinned dependencies with `python -m pip install -r requirements-dev.txt`.

### From a local checkout

Install the library in your project's virtual environment using the path to this repository. If the two project directories are siblings, you can use either command below.

```powershell
python -m pip install ../nuke-api
# Include PySide6 for debugging widgets and dialogs
python -m pip install "../nuke-api[gui]"
```

If you use uv, `uv add --dev ../nuke-api` records the local development dependency in `pyproject.toml`. Use `python -m pip install -e ../nuke-api` when editing the library alongside your scripts. Keep the dependency in your debugging environment. Inside Foundry Nuke, the same scripts import Nuke's own modules.

`nuke.tcl()`, Tcl substitutions, reading NK scripts, and `createNode()` calls with a nonempty knob argument string require a Python installation with `tkinter`. The Windows Python installer lists this component as **tcl/tk and IDLE**. On Linux, your distribution may package it separately. The Tcl interpreter runs without a display.

## Version and mode

| Environment variable | Tested profiles or available modes | Default |
| --- | --- | --- |
| `NUKE_API_VERSION` | `15.1v10`, `16.0v7`, `17.0v5`, `17.1v3` | Newest compatible local installation, then `17.1v3` |
| `NUKE_API_MODE` | `terminal`, `GUI` | `terminal` |
| `NUKE_API_EDITION` | `Nuke`, `NukeX` | `Nuke` |

On the first import of `nuke` or `nukescripts`, the library looks for Nuke installations in Program Files on Windows, `/Applications` on macOS, or `/usr/local` on Linux. It selects the newest installed build whose major and minor version match a tested profile. If none is found, it uses the newest bundled profile. Read `nuke.NUKE_VERSION_STRING` to see the result.

Set `NUKE_API_VERSION` before import to override detection, including for custom installation paths. For example, with `NUKE_API_VERSION=15.1v5`, the script sees `nuke.NUKE_VERSION_STRING == "15.1v5"` and `nuke.NUKE_VERSION_RELEASE == 5`. For either an explicit or an automatically detected 15.1v5 build, the library loads the profile tested on 15.1v10 and issues a `RuntimeWarning` naming both builds. Explicitly requesting a release with no tested profile raises `ValueError` at import.

A major version or a major.minor version selects the newest matching profile. For example, `15.1` selects `15.1v10`, `17.0` selects `17.0v5`, and `17` selects `17.1v3`. To compare versions, run each profile in a separate process.

In a test, set the environment before importing the script under test.

```python
import os

os.environ["NUKE_API_VERSION"] = "16.0v7"
os.environ["NUKE_API_MODE"] = "terminal"

import nuke

assert nuke.NUKE_VERSION_MAJOR == 16
assert nuke.NUKE_VERSION_STRING == "16.0v7"
assert nuke.GUI is nuke.env["gui"] is False
```

### Global environment

`nuke.env` is the single `nuke.GlobalsEnvironment` instance. It exposes 30 keys in the 15.1 and 16.0 profiles. Both 17.x profiles add `VFXReferencePlatform` with the integer value `2025`. Use `env.has_key(key)` or `env.get(key)` to check availability. The optional second argument to `get` must be a string. Direct iteration and `key in env` raise `TypeError`. The methods `keys()`, `values()` and `items()` return lists in key order.

```python
import nuke

snapshot = dict(nuke.env)
if nuke.env.has_key("VFXReferencePlatform"):
    print(nuke.env["VFXReferencePlatform"])
nuke.env["threads"] = 4
assert nuke.tcl("set threads") == "4"
```

Only `threads` and `PluginsVerbose` accept writes. Tcl and Python share the thread count. The startup values `nuke.THREADS`, `nuke.NUM_CPUS` and `env["numCPUs"]` stay fixed. These settings describe simulated Nuke state and do not change Python's thread pool or load plug-ins.

The default matches a standard `-t --safe` session with `interactive=True` and `gui=False`. Set `NUKE_API_EDITION=NukeX` before import for `env["nukex"] == True` in either mode. Other product flags remain false. Paths use the detected installation or the expected location for the requested version, which may not exist.

The Windows reference captures for `15.1v10`, `16.0v7`, `17.0v2` and `17.1v2` supply the exact build date and internal number in [builds.json](src/nuke/data/builds.json). For builds without a capture, including `17.0v5` and `17.1v3`, `NukeVersionDate` is `""` and `NukeVersionPhaseNumber` is `0`. The requested version string and release number still identify the selected patch.

## Debugging in VS Code

Select the Python interpreter from the environment where you installed the library. Add the following configuration to `.vscode/launch.json` in the project that contains your script. Open the script, set a breakpoint after the Blur node is created, and press **F5**.

```json
{
  "version": "0.2.0",
  "configurations": [
    {
      "name": "Debug Nuke script",
      "type": "debugpy",
      "request": "launch",
      "program": "${file}",
      "console": "integratedTerminal",
      "env": {
        "NUKE_API_VERSION": "17.1v3",
        "NUKE_API_MODE": "terminal"
      }
    }
  ]
}
```

This example builds a Read → Blur → Write chain in an empty graph.

```python
import nuke
import nukescripts

read = nuke.nodes.Read(name="Plate")
read["file"].fromUserText("shots/010/plate.####.exr 1001-1050")
blur = nuke.nodes.Blur(inputs=[read], size=4)
write = nuke.nodes.Write(inputs=[blur])
write["file"].setValue("renders/010/soft.%04d.exr")

nuke.tcl("knob", blur.name() + ".size", "8")
assert blur["size"].value() == 8.0
assert nuke.toNode("Plate") == read
assert write.input(0) == blur
assert read.knob("file").value() == "shots/010/plate.%04d.exr"
print(read["colorspace"].values())
print(nukescripts.findNextNodeName("Write"))
```

To run the script with your footage, replace the example input path with the path to your sequence. At a breakpoint, inspect `read`, evaluate `nuke.root().nodes()`, or change knob values in the Debug Console. For Read and Write nodes, Pylance recognizes both `node["file"]` and `node.knob("file")` as `nuke.File_Knob` and offers completions for `fromUserText()`, `evaluate()`, and `setValue()`.

## Project format, proxy and timeline

`nuke.root()["format"]` and `proxy_format` expose the project formats.
Set them by format name, for example `nuke.root()["format"].setValue("HD_720")`.
Nodes using the project format follow subsequent changes. Use `proxy_type` to
choose format or scale, and `proxy_scale` to set a uniform scale or an X/Y pair.
`proxySetting` controls Read filename selection in proxy mode using the project
formats. Proxy filename selection uses the project settings.

Root also exposes `lock_range`, `is_live` and `render_mode`. The legacy knobs
`frame_increment`, `playback_fps` and `proxy_to_format` return `None` from
`value()`. Script values for the latter two map to `fps` and `proxy_type`.

## User preferences

The first import of `nuke` or `nukescripts` creates an in-memory copy of the user's preferences. In both terminal and GUI mode, `nuke.toNode("preferences")` returns the same node throughout the process, including after `nuke.scriptClear()`.

```python
import nuke

prefs = nuke.toNode("preferences")
print(prefs["maxPanels"].value())
prefs["maxPanels"].setValue(4)
assert nuke.tcl("value", "preferences.maxPanels") == "4"
```

Defaults come from Foundry Nuke 15.1v10, 16.0v7, 17.0v2 and 17.1v2. The snapshot includes the UI font and palette using the Windows Nuke 17.1 GUI defaults. The library then reads `~/.nuke/uistate.ini` followed by `preferences<major>.<minor>.nk` in the same directory. For example, all 16.0 patches use `preferences16.0.nk`. Set `NUKE_USER_DIR` before import to select another directory. Missing files leave the bundled defaults available.

Scalar INI settings are also available as additional knobs. Use the bare key for `[General]`, such as `prefs.knob("nukeNumberOfThreads")`, or a qualified key such as `prefs.knob("frameserver/workercount")` for other sections. Serialized Qt objects such as window geometry are skipped. The NK reader handles standard preference assignments and common user-defined scalar knobs. Loading treats expressions and scripts as data. Python and Tcl edits affect only the current process. The library never saves the snapshot to either file.

Use `prefs["localCachePath"].evaluate()` to resolve the localization directory. On first import, the library initializes `os.environ["NUKE_TEMP_DIR"]` using the configured path or Nuke's default temporary directory. Both Python's `os.getenv()` and Tcl's `getenv` read the current process environment.

On Windows, the first import sets `HOME` to the user's home directory if the variable is missing. An existing `HOME` value takes precedence.

## Reading Nuke scripts

`nuke.scriptReadText(text)` adds nodes to the current group, applies Root
settings and returns `None`. Existing nodes and their selection remain in
place. New nodes can specify `selected true`. The node stack carries over
between calls, so use `inputs 0` to start a disconnected branch.

```python
import nuke

nuke.scriptReadText("""
Read {inputs 0 name Plate file "shot 01/plate.%04d.exr"}
Blur {name Soft size {3 7} xpos 80 ypos 120}
""")
soft = nuke.toNode("Soft")
assert soft.input(0) == nuke.toNode("Plate")
soft.selectOnly()
last = nuke.nodePaste("effects.nk")
```

`nodePaste(path)` reads a UTF-8 file, ignores its Root settings and selects
the pasted nodes. The selection before pasting supplies the initial inputs.
For a connected chain, the paste inserts the chain below the selected node
and reconnects its downstream consumers. The return value is the node at
the top of the paste stack, or `None` if that slot is empty.

Both functions read the node classes listed under [Verified behavior](#verified-behavior),
including nested groups. They support knob assignments, common scalar
`addUserKnob` declarations, explicit input counts, `push 0` and branches
saved with `set N1 [stack 0]` and restored with `push $N1`. Unknown knobs
and embedded Python callbacks are skipped. Unsupported commands and node
classes raise `RuntimeError`. Earlier changes can remain after an error.
The reader does not run arbitrary Tcl commands, load plug-ins or read the
system clipboard. As with other graph operations, callbacks registered by
your Python code can run.

## Node graph methods

Use `dependencies()` for upstream inputs and `dependent()` for downstream
consumers. The offline graph tracks explicit input pipes (`nuke.INPUTS`).
`canSetInput()` checks a connection without changing the graph;
`connectInput()` uses the requested slot or looks for an available input.
`selectOnly()` selects a node within its group. The position methods
`xpos()`, `ypos()`, `setXpos()`, `setYpos()` and `setXYpos()` share the
same coordinates as the Python and Tcl position knobs. Nodes without
explicit positions get a simple horizontal layout on first position lookup.

In terminal mode, `screenWidth()` and `screenHeight()` both return zero and
`showControlPanel()` returns `None` without opening a window. In GUI mode,
the size methods estimate DAG dimensions in pixels at 1:1 zoom using default
Nuke 17.1 node sizes, plain label lines and the Dot scale preference.
Custom fonts, rich text and dynamic autolabels can change the actual size
in Nuke. On PySide6 profiles, `node.showControlPanel(forceFloat=False)`
opens a modeless editor for the node's knobs. Both values of `forceFloat`
use a floating dialog. Repeated calls bring the existing editor forward.

### Node tile color

Every supported DAG node has a `tile_color` knob of type `nuke.ColorChip_Knob`.
The default value `0` uses the node class color. Set a packed 32-bit integer
to override it. The offline graph stores the color without drawing a DAG.

```python
import nuke

blur = nuke.nodes.Blur(tile_color=0xFF8833FF)
color = blur["tile_color"]
assert color.value() == 0xFF8833FF
color.setValue(0x336699FF)
assert nuke.tcl("value", blur.name() + ".tile_color") == "0x336699ff"
color.setValue(0)
```

`setValue()` writes the integer directly. Factory arguments, `createNode()`,
and NK import also accept hexadecimal strings and interpret small values
as legacy palette indices, as in Nuke. For example, `tile_color 1` in an
NK file sets the color to `0xff000000`.

`firstFrame()`, `lastFrame()` and `frameRange()` expose the output range.
For example, a Reformat follows its Read input, including Read start-at and
offset modes. `pixelAspect()` returns the aspect of the offline output format.
Use `knob.notDefault()` to check whether a supported knob differs from its
default, including after resetting the value.

## User knobs and source metadata

`node.removeKnob(knob)` removes a knob previously added to that node with
`addKnob()`. The knob can be added to another node. Attempting to remove a
built-in knob or a knob belonging to another node raises `ValueError`.

`node.metadata()` returns the available metadata. Pass a key, frame and
optionally a view to look up one value. A typical proxy script uses
`read.metadata("input/frame_rate", first) or nuke.root().fps()`.
Local MOV, MP4 and M4V files expose the video frame rate when available.
The offline implementation uses the optional FFmpeg **ffprobe** executable on
PATH to inspect the selected file on demand. It also exposes basic input
fields such as file size and image dimensions for PNG, JPEG, DPX and EXR.
Queries use the Read's proxy path, frame mapping and view substitutions.
Downstream nodes pass through metadata from their image input. Missing keys,
unreadable sources and unavailable ffprobe yield `None` on keyed lookup.
Format-specific metadata coverage is partial.

## Resolving Read and Write filenames

Write supports `frame_mode`, `frame`, `premultiplied`, and `create_directories`. Output numbering uses the Write frame expression or offset. In `start at` mode timeline frame 1 maps to the specified output frame. Directory creation and premultiplication are stored as settings during offline execution.

Selecting a Write `file_type` installs the matching format controls. EXR exposes `metadata`, `compression`, `datatype`, and `dw_compression_level`. PNG and TIFF have their own datatype menus, TIFF also has compression, and JPEG exposes `_jpeg_quality` and `_jpeg_sub_sampling`. DPX exposes `datatype`, `bigEndian`, `fill`, and `transfer`. Switching writers removes the previous controls from Python and Tcl. Switching back creates fresh controls with their defaults. Look up format knobs after selecting the writer. Calling `fromUserText()` on the file or proxy knob selects the writer from the extension. Assigning a path with `setValue()` preserves the current writer.

For MOV, set `mov64_codec` to `appr` (Apple ProRes) or `h264`. For example:

```python
write = nuke.nodes.Write(file_type="mov")
write["mov64_codec"].setValue("appr")
write["mov_prores_codec_profile"].setValue("ProRes 4:2:2 Proxy 10-bit")
```

Both codec profile knobs remain accessible across codec switches. Selecting H.264
applies its High preset. Its quality presets update bitrate, tolerance and the
minimum/maximum quantizers. Editing any of these four values selects Custom.
GOP size and B-frame count are independent. Shared MOV settings include FPS
(initially the project FPS), fast start, timecode, audio file and offset/units,
YCbCr matrix and data range. Nuke 17 profiles also include color primaries and
transfer function menus with custom values. These settings are kept in memory
during dry-run execution.


`nuke.execute(write, first, last, incr=1)` simulates a Write over an inclusive integer frame range. It accepts a node or its name and defaults to the Root frame range. It evaluates output paths for the requested project views, respects the Write frame limits, and reports missing output names and disconnected inputs. With `continueOnError=True`, execution continues after a frame error and raises the last error. A successful call returns `None` and preserves the timeline frame. The simulation creates no files and does not render upstream pixels.

Use `nuke.execute(write, ranges)` for a discontinuous frame selection. For example, `nuke.FrameRanges("1001-1003 1010 1020-1024x2").toFrameList()` returns `[1001, 1002, 1003, 1010, 1020, 1022, 1024]`. Iterating a collection yields individual `FrameRange` objects. Iterating each range yields its frames in order, including for descending ranges. Overlaps are preserved until `compact()` sorts and groups the unique frames.

`nuke.filename(node)` chooses the file or proxy path using the root proxy flag and preserves the sequence pattern as entered. A relative path is resolved against `project_directory` on the root. When that knob is empty, the path stays relative. Resolution works for paths to files that have yet to be created.

```python
import nuke

nuke.root()["project_directory"].setValue("Z:/show/shot")
read = nuke.nodes.Read(file="./plates/shot.######.exr", first=1001, last=1050)
nuke.frame(1012)
assert nuke.filename(read) == "Z:/show/shot/plates/shot.######.exr"
assert nuke.filename(read, nuke.REPLACE) == "Z:/show/shot/plates/shot.001012.exr"
```

For Read nodes, filename lookup applies `frame_mode` and `frame` before the frame range and before/after rules. Use `start at` to place the first source frame on the timeline, or `offset` to add a signed frame offset. In `expression` mode, an empty string uses the current frame. The evaluator supports numeric constants, `frame`, `first`, `last`, parentheses and arithmetic (`+`, `-`, `*`, `/`, `%`, `**`). Filename resolution uses the main view and the library's supported Tcl substitutions.

Read nodes also expose `localizationPolicy`, `on_error`, `premultiplied`, and `auto_alpha` as in-memory settings for scripts that inspect or configure footage.

`nuke.views()` returns a fresh list of project view names in order. A new project starts with `["main"]`. For stereo, set `nuke.root()["views"].fromScript("left #ff0000\nright #00ff00")` and `nuke.views()` will return `["left", "right"]`.

## Project colorspaces

Configure the Root node before creating Read or Write nodes. In this example, index `0` selects the first built-in OCIO configuration for the chosen Nuke version. To select by name, use the identifier before the first tab in the menu entry.

```python
import nuke

project = nuke.root()
print(project["OCIO_config"].values())
project["colorManagement"].setValue("OCIO")
project["OCIO_config"].setValue(0)
read = nuke.nodes.Read()
print(project["OCIO_config"].value())
print(read["colorspace"].values())
```

Each profile preserves its Nuke build's menu order, role names, labels, and aliases. After a configuration change, new Read and Write nodes use the updated project menu. In the tested terminal workflow, existing nodes retain their original menus. This release covers built-in configurations. Loading custom `.ocio` files and applying color transforms are outside its scope.

## Callbacks

Register and remove Python functions with the Nuke callback API. For example:

```python
import nuke

def set_blur_size():
    nuke.thisNode()["size"].setValue(12)

nuke.addOnCreate(set_blur_size, nodeClass="Blur")
blur = nuke.nodes.Blur()
assert blur["size"].value() == 12
nuke.removeOnCreate(set_blur_size, nodeClass="Blur")
```

The graph dispatches creation, destruction and knob changes. The node factories
run `onCreate` before applying keyword knobs. `createNode` also runs
`onUserCreate` and runs `onCreate` after applying the knob string.
Handlers can use `thisNode()`, `thisKnob()`, `thisClass()` and `thisGroup()`.
Node-local Python callback knobs run first, followed by class-specific and
wildcard handlers. Registrations persist across `scriptClear()`.

`execute()` dispatches Write render and per-frame callbacks with the current
render frame, filters output paths, and validates filenames during the dry run.
In Qt GUI mode pending node changes dispatch updateUI and autolabel when the
caller's event loop runs. The callback module also provides explicit dispatch
for script load/save, autosave filters, colorspace mappers, background rendering
and Viewer recording/replay. These operations have no automatic event source in
the offline library.

## Viewer

Both creation paths support `Viewer`. In terminal mode `nuke.activeViewer()`
returns `None` and `nuke.connectViewer()` raises a UI-side-effects error, as in
Nuke. Use `viewer.setInput(index, source)` to replace an input or
`viewer.connectInput(index, source)` to use the next available slot.

In GUI mode the offline project starts with a Viewer1 and tracks Viewer panels
in memory. For example:

```python
source = nuke.nodes.Constant()
nuke.connectViewer(2, source)
window = nuke.activeViewer()
assert window.node().input(window.activeInput()) is source
window.node()["gain"].setValue(1.5)
```

ViewerWindow supports A/B input selection, view switching, overlay state and
basic frame controls. Viewer nodes expose frame ranges, ROI, zoom and common
display knobs including channels, gain, gamma, saturation and viewerProcess.
ViewerProcess supports registering, listing and unregistering process names.
Pixel display, GPU process execution, automatic playback and 3D interaction
are outside the offline implementation.

## Plug-in paths and discovery

On first import, `nuke.pluginPath()` starts with `NUKE_USER_DIR` (default
`~/.nuke`), then the directories in `NUKE_PATH` and the system plug-in
directory for the selected major.minor version. Separate `NUKE_PATH` entries
with `;` on Windows or `:` on Linux and macOS. If the selected build is
installed, the search also includes its plug-in directories and, in GUI mode,
its icons. The installation's main plug-in directory goes at the end of
`sys.path` so the offline `nukescripts` package keeps precedence.

```python
import nuke

nuke.pluginAddPath("./studio/python")
nuke.pluginAppendPath("./studio/icons", addToSysPath=False)
print(nuke.pluginPath())
print(nuke.pluginExists("studio_tools"))
print(nuke.plugins(nuke.ALL | nuke.NODIR, "*.py", "*.gizmo"))
```

`pluginAddPath()` moves a directory to the front. `pluginAppendPath()` leaves
existing entries in place. Both accept a string, list or tuple and update
`sys.path` for newly registered directories unless `addToSysPath=False`.
`scriptClear()` preserves the search path. The Tcl commands `plugin_path`,
`plugin_addpath`, `plugin_appendpath`, `plugin_exists` and `plugins` share
the same search state. Tcl path changes leave `sys.path` alone.

`pluginExists()` checks a filename or tries the platform plug-in extension,
`.py`, `.tcl` and `.gizmo` for a bare name. By default, `plugins()` lists
files found by successful lookups. `ALL` scans directory entries without
recursion, `NODIR` returns unique names, `NOREADERWRITER` filters reader
and writer filenames, and `REGISTERED` includes the built-in node classes
supported by the offline graph. Menu icons resolve in search order when
assigned. Discovery does not run `init.py` or `menu.py` or load native libraries.

### Creating gizmos

Both creation APIs look for the first matching `.gizmo` file in
`pluginPath()` when the class is absent from the built-in profile.
For example, given `StudioSoft.gizmo` with a numeric `amount` knob,

```python
import nuke

nuke.pluginAddPath("./studio/gizmos", addToSysPath=False)
source = nuke.createNode("Read", inpanel=False)
soft = nuke.createNode("StudioSoft", "amount 0.5", inpanel=False)
other = nuke.nodes.StudioSoft(inputs=[source], amount=0.25)
assert soft.input(0) is source
assert nuke.selectedNode() is soft
```

Both `nuke.createNode("StudioSoft.gizmo")` and
`getattr(nuke.nodes, "StudioSoft.gizmo")()` accept the filename.
For a `Gizmo` header, `Class()` preserves the requested spelling, including
the optional `.gizmo` suffix. Both spellings share the same sequence of
default node names (`StudioSoft1`, `StudioSoft2`, ...).

Only the header is interpreted. A `Gizmo` header creates a `nuke.Gizmo`
(a subclass of `nuke.Group`). A `Group` header keeps the class `Group`.
Each instance has its own knob values. Supported user knobs include
strings, files, integers, doubles,
booleans, menus, XY, WH, bounding boxes, RGBA colors, tabs and text.
Linked controls (type 41) are local `Link_Knob` placeholders. Unsupported
knob types are skipped. Loading does not run embedded Python or Tcl.

The offline graph uses the header's `inputs` count (default 1), which can
differ from the number of internal Input nodes in Nuke. The internal graph
is skipped, so `nodes()` starts empty and image properties pass through
from input 0. Loading gizmo instances from `.nk` scripts is outside this scope.

## Menus

In GUI mode on Nuke 16 and 17 profiles, `nuke.menu(name)` returns a persistent
`Menu` for Nuke, Nodes, Viewer, Node Graph, Properties, Animation, Pane, and Axis.
An unknown name returns `None`. Terminal mode raises `RuntimeError("not in GUI mode")`.

```python
import nuke

if nuke.GUI:
    tools = nuke.menu("Nuke").addMenu("Studio")
    tools.addCommand("Create Blur", lambda: nuke.createNode("Blur"), "Ctrl+Alt+B")
    nuke.menu("Nuke").findItem("Studio/Create Blur").invoke()
```

Use `nuke.toolbar("Nodes")` to access the same menu as `nuke.menu("Nodes")`.
`nuke.toolbar(name)` creates a missing toolbar and returns its `Menu`. Pass
`create=False` to look it up without creating it. A custom toolbar also becomes
available through `nuke.menu(name)`. The `nuke.ToolBar(name)` constructor requires
a new name and returns a `ToolBar` sharing that menu's entries. Nuke owns
`MenuBar` instances, so calling `nuke.MenuBar()` raises `TypeError`.

Menu paths support nested registration, lookup, removal, separators and insertion
by index. Commands accept Python callables and script strings. Items expose a
PySide6 `QAction` through `action()`. Use `addAction(action)` to attach an existing
action. The item retains its shortcut and triggers its connected slots on
`invoke()`. Qt propagates changes to actions directly. `updateMenuItems()`
requests a widget refresh.

`nuke.hotkeys()` returns an indented listing of the built-in menu trees, with
shortcuts separated from labels by tabs. It includes commands added under those
roots and omits separate custom toolbars. In terminal mode, `toolbar()`,
`ToolBar(name)` and `hotkeys()` raise `RuntimeError("not in GUI mode")`.

The offline menu tree includes common
top-level sections and a subset of node creation shortcuts such as `Filter/Blur`.
Built-in node commands run through the offline graph. The library does not load
studio menu files, display a main menu bar, or emulate Nuke's undo groups,
read-only contexts, and toolbar tags.

## Terminal output

`nuke.tprint("frame", 42)` writes `frame 42` followed by a newline to the
original standard error stream in both terminal and GUI mode. Python's
`redirect_stdout()` and `redirect_stderr()` leave this output unchanged.
Use `file=` to target a text stream and `sep=` and `end=` to control formatting.

## PySide6

For Nuke 16 and 17 profiles, install the `[gui]` extra and set `NUKE_API_MODE=GUI`. Importing the library on the main thread reuses an existing `QApplication` or creates one if needed. Your code controls when windows appear and when the event loop runs.

```python
import nuke

if nuke.GUI:
    from PySide6.QtWidgets import QDialog, QLabel, QVBoxLayout

    class ShotDialog(QDialog):
        def __init__(self):
            super().__init__()
            self.setWindowTitle("Shot")
            QVBoxLayout(self).addWidget(QLabel("010"))

    dialog = ShotDialog()
    dialog.exec()
```

GUI mode also provides `nuke.message()`, `nuke.ask()`, `nuke.askWithCancel()`, and `nuke.getInput()`. For `askWithCancel(prompt)`, Yes returns `True`, No returns `False`, and Cancel raises `nuke.CancelledError`. In terminal mode, `askWithCancel()` returns `None`, `message()` prints its argument, and dialogs requiring interaction raise an error. Terminal imports and graph operations require no Qt installation. The 15.1 profile supports GUI flags and graph operations. PySide2 integration is outside the scope of this release.

Scripts can also raise or catch `nuke.ColorspaceLookupError` for colorspace lookup failures. Both public exception classes inherit directly from Python's `Exception`.

### PythonPanel

Subclass `nukescripts.PythonPanel` to build a dialog whose controls are Nuke
knobs. Both `nukescripts.PythonPanel` and `nukescripts.panels.PythonPanel`
refer to the same class.

```python
import nuke
import nukescripts

class ExportPanel(nukescripts.PythonPanel):
    def __init__(self):
        super().__init__("Export settings", "studio.export")
        self.path = nuke.File_Knob("path", "Output file")
        self.addKnob(self.path)

if nuke.GUI:
    panel = ExportPanel()
    if panel.showModalDialog():
        print(panel.path.value())
```

`show()` opens a modeless dialog. `showModalDialog()` returns True for OK
and False for Cancel. Edits update the original knobs immediately and remain
available after Cancel. Override `knobChanged(self, knob)` to react to edits
or button clicks. The callback has the panel's own node and knob context.

The panel model works in terminal mode. Display uses PySide6 in GUI mode
with a Nuke 16 or 17 profile. Supported controls include text, numbers,
checkboxes, enumerations, file paths and script buttons. `readKnobs()` and
`writeKnobs(nuke.TO_SCRIPT | nuke.WRITE_ALL)` round-trip existing knob values.
Docking into a Nuke workspace, native tab layouts and serialization of user
knob definitions are outside this implementation.

### Simple panels

`nuke.Panel` builds a modal form with text, password, multiline and notepad fields, checkboxes, enumeration menus, numeric expressions, script fields, and file, clip, font, and color pickers. This example works in Foundry Nuke and in this library with `NUKE_API_MODE=GUI` and a Nuke 16 or 17 profile.

```python
import nuke

panel = nuke.Panel("Output settings", 420)
panel.addSingleLineInput("Shot", "010")
panel.addEnumerationPulldown("Format", "exr png")
panel.addBooleanCheckBox("Preview", 1)
if panel.show():
    print(panel.value("Shot"), panel.value("Format"), panel.value("Preview"))
```

`show()` returns `0` for Cancel and `1` for OK by default. Custom buttons replace the defaults and return their zero-based position. Panel setup, `value()`, `clear()`, and Python script expressions via `execute()` also work in terminal mode. An enumeration has a value after the dialog is accepted. The clip picker uses the standard file dialog and accepts manually entered sequence paths.

## Verified behavior

`nuke.root().proxy()` reads the root's proxy flag and `setProxy(True)` enables it. Both methods use the same value as `root["proxy"]` when `root = nuke.root()`. Use `root.setFrame(1001)` to change the current frame read by `nuke.frame()` and `root["frame"].value()`.

| Area | Behavior checked |
| --- | --- |
| Graph | Read, Blur, Write, Reformat, Merge2, Switch, Dot, NoOp, Constant, Transform, Crop, Grade, Shuffle2, Copy, Premult, Unpremult, Group, Input, and Output support both creation APIs. Selected nodes can be inserted into chains and branches. Deletion reconnects downstream nodes to input 0 when available. |
| Groups | Use `with group:` or `begin()` and `end()` to create internal nodes. Numbered Input nodes correspond to external slots. Use `group.output()`, `group.node(name)`, dotted names with `nuke.toNode()`, and `nuke.allNodes(group=group, recurseGroups=True)` to inspect nested graphs. |
| Image setup | Configure built-in formats, Reformat scaling and target boxes, Transform and Crop coordinates, per-channel Grade controls, Shuffle2 mappings, Copy channel pairs, and premultiplication settings in memory. Width and height can be queried through a Reformat, Switch or Group. Read dimensions use the offline default. |
| Selection | `nodes.*` preserves the current selection. `createNode()` selects the new node and connects it to the selected source when the new node accepts an input. Inserting a node also reconnects the source's downstream nodes. |
| Knobs | Lookup by key and through `knob()`, paths containing spaces, `####` and `%04d` sequence patterns, frame ranges, scalar and two-component Blur sizes, and user-defined string knobs |
| OCIO | Root, Read, and Write menus for each built-in configuration. Tests compare checksums of the complete menus against those captured from Nuke. |
| Tcl | Graph commands include `knob`, `value`, `input`, `exists`, `class`, `node`, `nodes`, `full_name`, `selected_node`, `selected_nodes`, and `frame`. Tcl handles variables, lists, expressions, and substitutions. |
| nukescripts | `replaceHashes`, `findNextNodeName`, `clear_selection_recursive` |

In the tested terminal workflow for 15.1, 16.0, and 17.0, `File_Knob.evaluate()` uses the frame at which the node was created, even after the current frame changes. The Tcl `value` command uses the current frame. In 17.1v3, both calls use the current frame.

The same comparison tests ran on Windows in Foundry Nuke **15.1v10, 16.0v7, 17.0v5, and 17.1v3** with `-t --safe`. Separate GUI tests run in standard Python with PySide6 and cover reuse of an existing application. To test the installed package, run `python -m unittest discover -s tests -v` from the repository root. To repeat the comparison in Foundry Nuke, run the Nuke executable with `-t --safe tests/test_parity.py`. [Comparison tests](tests/test_parity.py)

Public API names and method behavior were checked against the Foundry reference. [Python API index](https://learn.foundry.com/nuke/developers/70/pythonreference/identifier-index.html) · [Node methods](https://learn.foundry.com/nuke/developers/70/pythonreference/nuke.Node-class.html)

This release focuses on debugging script logic in memory. Rendering, pixel sampling, writing `.nk` files, and the DAG user interface are outside its scope.

`nuke.Tab_Knob` supports named tabs and groups on nodes and PythonPanel. In GUI panels, `TABBEGINGROUP` and `TABBEGINCLOSEDGROUP` start collapsible sections, and `TABENDGROUP` ends the current section.

### Numeric knobs and animation

`Int_Knob`, `Double_Knob`, and other `Array_Knob` subclasses share slider ranges,
defaults, and animation methods. The slider follows `setRange()`. The numeric
field and Python can still set values outside that range.

```python
node = nuke.nodes.Blur()
count = nuke.Int_Knob("count", "Count")
node.addKnob(count)
count.setRange(2, 8)
count.setValue(12)
assert (count.min(), count.max(), count.value()) == (2, 8, 12)

count.setAnimated()
count.setValueAt(2, 1)
count.setValueAt(7, 11)
assert count.getKeyList() == [1, 11]
assert count.valueAt(6) == 4.5
```

`Int_Knob.value()` returns an integer. `getValue()` and `valueAt()` preserve
fractional values. Call `setAnimated()` before `setValueAt()` to record keys,
or call `setKeyAt()` to key an existing value. Vector knobs support separate
curves per component. Use `splitView()` to give a configured secondary view
its own values and curves. `resetToDefault()` is available in Nuke 17 profiles.

The curve evaluator supports smooth keys with constant extrapolation, numeric
expressions, Tcl math functions, `frame`, `curve`, and scalar references such as
`Blur1.mix`. Expression derivatives through order three and integrals are
numerical approximations. In profiles through 17.0, numeric knobs on ordinary
nodes use the node's creation frame and `getIntegral()` uses the last stored
component value. In 17.1 the current frame and evaluated curve are used.

Use `setName()` to rename a user knob and `fullyQualifiedName()` to get its
node path. Diagnostics go to Python's `nuke` logger. `makeWidget()` uses the
same PySide6 controls as PythonPanel in GUI mode. The caller owns the widget
and controls when it is shown.
