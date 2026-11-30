def pre_find_module_path(hook_api):
    # The build sandbox cannot initialize Tcl in PyInstaller's probe process.
    # Keep tkinter discoverable; the spec explicitly bundles its script libraries.
    pass
