"""Build the disposable window test from checked Java and two local ARM64 libraries."""

from pathlib import Path

from continuity import avd_apk
from continuity.reims.build import LIB, LIB_DIGEST
from deploy.common import file_sha, require

HERE = Path(__file__).resolve().parent
PACKAGE = "lab.yingtian.window"
APP = {
    "AndroidManifest.xml": "e0262d47cccdbdc96ccd03c1f63fec8bbb79deb5790aaed41efa3f0c3a8bd804",
    "Check.java": "b3d70054c11cecede4f55415fb47316ebb6303576ac01794a9ef2ff59159dab2",
    "Panel.java": "cd2d0441ab4a93b1bc4dcc6a44940cdd9ee2178f058c894760aa1f0e5dbc32f2",
}


def build(work: Path, flow: Path, reims: Path) -> Path:
    require(flow.name == "libflow.so" and reims.name == LIB, "Unexpected window library names")
    require(file_sha(reims) == LIB_DIGEST, "Expected the pinned Reims library")
    return avd_apk.assemble(work, HERE, APP, lambda *_: (flow, reims))
