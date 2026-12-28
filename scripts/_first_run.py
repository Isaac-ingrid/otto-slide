"""Local capability checks. Network access is opt-in and only used for pip."""
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile
from io import BytesIO

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "assets/annual/bookstore.md"
DEMO_BRIEF = "做三页中文汇报，第二页用折线图，第三页用原生表格。不要转场，保留页内动画。"


def installation(root=ROOT):
    """Resolve relative to the installed Skill, never an unrelated working tree."""
    required = ("SKILL.md", "scripts/quick_start.py", "scripts/_brief.py",
                "scripts/_cdp_dom.py", "scripts/_quick_charts.py", "scripts/_chart_requests.py",
                "assets/annual/bookstore.md", "assets/annual/plates/consult.png")
    missing = [name for name in required if not (root/name).is_file()]
    return {"ready": not missing and sys.version_info >= (3, 10), "missing": missing}


def workbook_status():
    """A discoverable module can still have broken native or writer dependencies."""
    try:
        from pptx import Presentation
        from pptx.chart.data import CategoryChartData
        from pptx.enum.chart import XL_CHART_TYPE
        data = CategoryChartData()
        data.categories = ["A"]
        data.add_series("Count", [1])
        prs = Presentation()
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        slide.shapes.add_chart(XL_CHART_TYPE.LINE, 0, 0, 1000000, 1000000, data)
        stream = BytesIO()
        prs.save(stream)
        with ZipFile(stream) as package:
            if any(name.endswith(".xlsx") for name in package.namelist()):
                return "ready"
    except ModuleNotFoundError as exc:
        if exc.name == "pptx":
            return "missing"
    except Exception:
        # Report only capability, never the importing user's paths or pip configuration.
        pass
    return "broken"


def prepare_charts(install=False):
    status = workbook_status()
    if status == "missing" and install:
        print("正在为当前 Python 安装图表依赖 python-pptx…", file=sys.stderr, flush=True)
        try:
            pip = [sys.executable, "-m", "pip"]
            if sys.platform == "win32":
                # platform.uname() can block in a WMI query before pip starts its
                # network timeout. Use platform's non-WMI fallback in this child only.
                pip = [sys.executable, "-c",
                       "import sys, runpy; sys.modules['_wmi'] = None; "
                       "runpy.run_module('pip', run_name='__main__', alter_sys=True)"]
            subprocess.run([*pip, "install", "--disable-pip-version-check",
                            "--no-input", "--only-binary=:all:", "--timeout", "20", "--retries", "1",
                            "python-pptx"], timeout=120, check=True, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError):
            return "安装图表依赖失败或超时，请检查网络和当前 Python 的 pip。"
        import importlib
        import site
        if (site.ENABLE_USER_SITE and site.getusersitepackages() not in sys.path
                and Path(site.getusersitepackages()).is_dir()):
            site.addsitedir(site.getusersitepackages())
        importlib.invalidate_caches()
        status = workbook_status()
    if status == "broken":
        return "当前 Python 的图表依赖不完整，请检查 python-pptx、Pillow 和 XlsxWriter。"
    if status == "missing":
        return "当前 Python 未安装 python-pptx。需要编辑数据时，在同一条生成命令后加 --install-charts 再运行。"
    return ""
