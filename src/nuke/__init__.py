"""Offline implementation of a small, versioned subset of Nuke's Python API."""
from ._runtime import (
    gui as GUI,
    major as NUKE_VERSION_MAJOR,
    minor as NUKE_VERSION_MINOR,
    release as NUKE_VERSION_RELEASE,
    version as NUKE_VERSION_STRING,
    version_date as NUKE_VERSION_DATE,
    version_phase_number as NUKE_VERSION_PHASENUMBER,
)
from . import callbacks as callbacks
from .callbacks import (
    thisNode, thisKnob, thisClass,
    addOnUserCreate, removeOnUserCreate, onUserCreate,
    addOnCreate, removeOnCreate, onCreate,
    addOnDestroy, removeOnDestroy, onDestroy,
    addKnobChanged, removeKnobChanged, knobChanged,
    addUpdateUI, removeUpdateUI, updateUI,
    addAutolabel, removeAutolabel, autolabel,
    addOnScriptLoad, removeOnScriptLoad, onScriptLoad,
    addOnScriptSave, removeOnScriptSave, onScriptSave,
    addOnScriptClose, removeOnScriptClose, onScriptClose,
    addBeforeRender, removeBeforeRender, beforeRender,
    addBeforeFrameRender, removeBeforeFrameRender, beforeFrameRender,
    addAfterFrameRender, removeAfterFrameRender, afterFrameRender,
    addAfterRender, removeAfterRender, afterRender,
    addRenderProgress, removeRenderProgress, renderProgress,
    addBeforeRecording, removeBeforeRecording, beforeRecording,
    addAfterRecording, removeAfterRecording, afterRecording,
    addBeforeReplay, removeBeforeReplay, beforeReplay,
    addAfterReplay, removeAfterReplay, afterReplay,
    addBeforeBackgroundRender, removeBeforeBackgroundRender, beforeBackgroundRender,
    addAfterBackgroundRender, removeAfterBackgroundRender, afterBackgroundRender,
    addAfterBackgroundFrameRender, removeAfterBackgroundFrameRender, afterBackgroundFrameRender,
    addFilenameFilter, removeFilenameFilter, filenameFilter,
    addValidateFilename, removeFilenameValidate, validateFilename,
    addDefaultColorspaceMapper, removeDefaultColorspaceMapper, defaultColorspaceMapper,
    addAutoSaveFilter, removeAutoSaveFilter, autoSaveFilter,
    addAutoSaveRestoreFilter, removeAutoSaveRestoreFilter, autoSaveRestoreFilter,
    addAutoSaveDeleteFilter, removeAutoSaveDeleteFilter, autoSaveDeleteFilter,
)
from . import nodes as nodes
from ._graph import (
    EXPRESSIONS as EXPRESSIONS, INPUTS as INPUTS, HIDDEN_INPUTS as HIDDEN_INPUTS,
    LINKINPUTS as LINKINPUTS, LINKNODE_INPUTS as LINKNODE_INPUTS,
    Group as Group, Node as Node, PanelNode as PanelNode, Root as Root, allNodes as allNodes,
    thisGroup as thisGroup,
    createNode as createNode, delete as delete, frame as frame, root as root, scriptClear as scriptClear,
    selectedNode as selectedNode, selectedNodes as selectedNodes, toNode as toNode, views as views,
)
from ._exceptions import CancelledError as CancelledError, ColorspaceLookupError as ColorspaceLookupError
from ._gui import ask as ask, askWithCancel as askWithCancel, getInput as getInput, message as message, tprint as tprint
TO_SCRIPT, TO_VALUE, WRITE_USER_KNOB_DEFS, WRITE_ALL, WRITE_NON_DEFAULT_ONLY = 1, 2, 4, 8, 16

from ._animation import AnimationCurve as AnimationCurve, AnimationKey as AnimationKey
from ._knobs import (
    DISABLED as DISABLED, NO_ANIMATION as NO_ANIMATION, INVISIBLE as INVISIBLE,
    Tab_Knob as Tab_Knob, TABKNOB as TABKNOB, TABBEGINGROUP as TABBEGINGROUP,
    TABBEGINCLOSEDGROUP as TABBEGINCLOSEDGROUP, TABENDGROUP as TABENDGROUP,
    STARTLINE as STARTLINE, ENDLINE as ENDLINE, NO_UNDO as NO_UNDO, READ_ONLY as READ_ONLY,
    ALWAYS_SAVE as ALWAYS_SAVE, Text_Knob as Text_Knob, Script_Knob as Script_Knob,
    PyScript_Knob as PyScript_Knob,
    AColor_Knob as AColor_Knob, XY_Knob as XY_Knob, BBox_Knob as BBox_Knob,
    PythonKnob as PythonKnob, Obsolete_Knob as Obsolete_Knob, Format as Format, Format_Knob as Format_Knob, ShuffleLinks as ShuffleLinks,
    Array_Knob as Array_Knob, Boolean_Knob as Boolean_Knob,
    Channel_Knob as Channel_Knob, ChannelMask_Knob as ChannelMask_Knob,
    ColorChip_Knob as ColorChip_Knob,
    Disable_Knob as Disable_Knob, Double_Knob as Double_Knob,
    EditableEnumeration_Knob as EditableEnumeration_Knob,
    Enumeration_Knob as Enumeration_Knob, EvalString_Knob as EvalString_Knob,
    File_Knob as File_Knob, Int_Knob as Int_Knob, Knob as Knob, Link_Knob as Link_Knob,
    Multiline_Eval_String_Knob as Multiline_Eval_String_Knob,
    String_Knob as String_Knob, Unsigned_Knob as Unsigned_Knob,
    Vec2_Knob as Vec2_Knob, WH_Knob as WH_Knob,
)
from ._tcl import tcl as tcl
from ._script import nodePaste as nodePaste, scriptReadText as scriptReadText
from ._gizmo import Gizmo as Gizmo
from ._plugins import (
    ALL as ALL, NODIR as NODIR, REGISTERED as REGISTERED, NOREADERWRITER as NOREADERWRITER,
    PLUGIN_EXT as PLUGIN_EXT, pluginPath as pluginPath, pluginAddPath as pluginAddPath,
    pluginAppendPath as pluginAppendPath, pluginExists as pluginExists, plugins as plugins,
)
from ._menu import (
    Menu as Menu, MenuBar as MenuBar, MenuItem as MenuItem, ToolBar as ToolBar,
    hotkeys as hotkeys, menu as menu, toolbar as toolbar,
)
from ._panel import Panel as Panel
from ._filename import REPLACE as REPLACE, filename as filename
from ._execute import execute as execute
from ._ranges import FrameRange as FrameRange, FrameRanges as FrameRanges

MONITOR, VIEWER, INT8, INT16, LOG, FLOAT = range(6)

from ._env import (
    GlobalsEnvironment as GlobalsEnvironment, env as env, EXE_PATH as EXE_PATH,
    INTERACTIVE as INTERACTIVE, NUM_CPUS as NUM_CPUS, THREADS as THREADS,
    NUKE_VERSION_PHASE as NUKE_VERSION_PHASE,
)

from ._viewer import (
    Viewer as Viewer, ViewerProcess as ViewerProcess, ViewerWindow as ViewerWindow, activeViewer as activeViewer,
    connectViewer as connectViewer, _default_viewer,
)

_default_viewer()
