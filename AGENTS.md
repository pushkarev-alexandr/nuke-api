# Working on nuke-api

`nuke-api` is an import-only Python 3.10+ library for debugging compositing scripts outside Foundry Nuke. The same user script should run unchanged inside Nuke using `import nuke` and `import nukescripts`. Keep environment configuration outside the user script. Keep the package free of CLI entry points, launchers, and application windows.

The current scope is an in-memory root graph with Read, Blur, and Write nodes. For example, a Read can parse a sequence path and frame range without opening any images. See [Verified behavior](README.md#verified-behavior) for the supported operations and limits.

## Where changes belong

- `src/nuke/__init__.py` exposes the public API. Implement graph operations in `_graph.py`, knob behavior in `_knobs.py`, and node factories in `nodes.py`. Keep the public names and calling conventions compatible with Nuke.
- Preserve the distinction between creation paths. `nuke.nodes.Blur()` preserves selection. `nuke.createNode("Blur")` selects the new node and can insert it between the selected node and its existing downstream connections.
- `_tcl.py` connects Tcl commands to the same nodes and knobs used by Python. A write through either interface must be visible through the other. Tcl uses Python's `tkinter` and can run without a display.
- `src/nukescripts/` contains the public helpers. Keep their imports usable when a script imports `nukescripts` first.
- For changes to node or knob types, check both the factory stubs in `nodes.pyi` and the `createNode` overloads in `_graph.py`. Pylance should infer `File_Knob` from both `read["file"]` and `read.knob("file")` for a known Read node.

## Versions and modes

`_runtime.py` resolves the profile and mode on first import. An explicit `NUKE_API_VERSION` takes precedence. Otherwise `_installations.py` looks for the newest compatible local build, with the newest bundled profile as fallback. An untested patch in a supported major.minor branch reports the requested version and emits a `RuntimeWarning` naming the tested build. Keep profile data, knob defaults, and built-in OCIO menus in `src/nuke/data/`. The runtime expects `profiles.json` entries in newest-first order.

`NUKE_API_MODE` defaults to `terminal`. Terminal imports must work without Qt. GUI support in `_gui.py` uses the optional PySide6 dependency for Nuke 16 and 17 profiles. Reuse an existing `QApplication` and leave window display and event-loop control to the caller.

## Checking a change

From the repository root in an activated virtual environment:

```sh
python -m pip install -e .
python -m unittest discover -s tests -v
```

- `tests/test_parity.py` exercises the public API in both implementations. When investigating a behavioral difference, run the same short scenario in ordinary Python and an available Foundry build. For the reference suite, launch the actual Nuke executable with `-t --safe tests/test_parity.py` and ensure it imports Foundry's modules. Derive expected values and OCIO menu digests from the reference build.
- `tests/test_environment.py` starts fresh Python processes to test import order, profiles, and modes. Install `python -m pip install -e ".[gui]"` to include the PySide6 tests.
- For typing changes, run `pyright tests/typing_contract.py` with the editable package available to Pyright and a Python 3.11+ environment for `typing.assert_type`.
- Document changes to user-visible behavior in the English README. The root `scratch.py` and `.vscode/launch.json` are ignored local files for manual debugging.
