import os

# Qt must not need a display in tests
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
