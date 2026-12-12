"""One module per stage in spec §8 (real bodies, M9). The graph calls `<stage>.run(nodes, state)`
when the episode runs in real mode (see `mode.py`); stub bodies stay inline in graph.py."""

from verticals.encounter.stages import (assemble, frames, guest_look, intake, package, qa,  # noqa: F401
                                        resolve_guest, shot_gen, studio_adapter, voices)
