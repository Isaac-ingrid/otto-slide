"""Build a complete offline delivery beside the requested directory before publishing."""
from contextlib import contextmanager
from dataclasses import dataclass
from itertools import count
from pathlib import Path
from tempfile import TemporaryDirectory
import time


@dataclass
class OutputRun:
    stage: Path
    path: Path


@contextmanager
def staged_output(requested):
    """A failed export leaves previous runs, inputs and previews intact."""
    dest = Path(requested).resolve()
    if dest == Path.cwd().resolve() or not dest.name:
        dest = dest / "otto-slide"
    dest.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=dest.parent, prefix=".otto-build-", ignore_cleanup_errors=True) as temp:
        run = OutputRun(Path(temp) / "output", dest)
        run.stage.mkdir()
        yield run
        # Never share media trees between deliveries, even for an identical theme.
        for i in count(1):
            target = dest if i == 1 else dest.with_name(f"{dest.name}-{i:03d}")
            if target.exists() or target.is_symlink():
                continue
            for attempt in range(6):
                try:
                    run.stage.rename(target)
                    break
                except PermissionError:
                    if target.exists() or target.is_symlink():
                        break
                    if attempt == 5:
                        raise
                    time.sleep(.15 * (attempt + 1))
                except OSError:
                    if target.exists() or target.is_symlink():
                        break
                    raise
            else:
                continue
            if not target.exists():
                continue
            if run.stage.exists():
                continue
            run.path = target
            break
