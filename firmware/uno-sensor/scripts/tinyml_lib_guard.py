# Skip the large interpreter when the exported model is unavailable.
# Keep it enabled for real models and the forced compile check.
Import("env")
import os
import re
from pathlib import Path
header = Path(env.subst("$PROJECT_INCLUDE_DIR")) / "tinyml_model.h"
available = re.search(r"^\s*#\s*define\s+TINYML_MODEL_AVAILABLE\s+1\b", header.read_text(), re.M)
flags = str(env.get("BUILD_FLAGS", "")) + " " + os.environ.get("PLATFORMIO_BUILD_FLAGS", "")
if not available and "TINYML_FORCE_COMPILE" not in flags:
    env.GetProjectConfig().set("env:" + env.subst("$PIOENV"), "lib_ignore", "TensorFlowLite_ESP32")
