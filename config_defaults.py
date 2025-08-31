# config_defaults.py
# Default excludes and constants

DEFAULT_EXCLUDE_DIRS = [
    ".git", ".github", ".vscode", ".idea",
    "out", "build", "dist", "cmake-build-*", "CMakeFiles",
    "node_modules", "__pycache__", ".pytest_cache",
]

DEFAULT_EXCLUDE_FILES = [
    ".gitignore", ".gitattributes", ".gitmodules",
    ".DS_Store", "Thumbs.db",
    "*.pdb", "*.ilk", "*.obj", "*.idb", "*.exp", "*.lib",
    "*.psd", "*.blend", "*.kra", "*.xcf",
]

# Steps under 'steps:' are indented by 6 spaces
INDENT_STEPS = " " * 6
