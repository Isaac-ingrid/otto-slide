"""Build a complete offline delivery beside the requested directory before publishing."""
from contextlib import contextmanager
from dataclasses import dataclass
from itertools import count
from pathlib import Path
from tempfile import TemporaryDirectory


@dataclass
class OutputRun:
    stage: Path
    path: Path


@contextmanager
def staged_output(requested):
    """A failed export leaves previous runs, inputs and previews intact."""
    dest = Path(requested).absolute()
    if dest == Path.cwd() or not dest.name:
        dest = dest / "otto-slide"
    dest.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=dest.parent, prefix=".otto-build-") as temp:
        run = OutputRun(Path(temp) / "output", dest)
        run.stage.mkdir()
        yield run
        # Never share media trees between deliveries, even for an identical theme.
        for i in count(1):
            target = dest if i == 1 else dest.with_name(f"{dest.name}-{i:03d}")
            if target.exists() or target.is_symlink():
                continue
            try:
                run.stage.rename(target)
            except OSError:
                if target.exists() or target.is_symlink():
                    continue
                raise
            run.path = target
            break
