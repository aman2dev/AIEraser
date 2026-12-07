"""Processing engines.

Each engine takes (input_path, output_path, info, options, on_progress).
Add a new file + entry here to support another backend.
"""

from .unblend import UnblendEngine
from .delogo import DelogoEngine
from .crop import CropEngine
from .replicate import ReplicateEngine

ENGINES = {
    e.name: e
    for e in (
        UnblendEngine(),
        DelogoEngine(),
        CropEngine(),
        ReplicateEngine(),
    )
}
