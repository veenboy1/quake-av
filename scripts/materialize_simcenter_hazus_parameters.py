"""Copy pinned SimCenter DLML HAZUS source tables into the project data tree."""
from importlib.metadata import distribution
import hashlib
from pathlib import Path
import shutil

import dlml

ROOT = Path(__file__).resolve().parents[1]
PACKAGE_DATA = Path(dlml.__file__).resolve().parent / "data"
DEST = ROOT / "data" / "model_parameters" / "simcenter-dlml-3.2"
DATASETS = {
    Path("seismic/building/portfolio/Hazus v6.1"): (
        "fragility.csv", "fragility.json", "input_schema.json", "pelicun_config.py",
    ),
    Path("seismic/transportation_network/portfolio/Hazus v5.1"): (
        "fragility.csv", "fragility.json", "pelicun_config.py",
    ),
}


def main() -> None:
    package = distribution("simcenter-dlml")
    if package.version != "3.2":
        raise RuntimeError(f"Expected simcenter-dlml 3.2, found {package.version}")
    copied = []
    for relative, filenames in DATASETS.items():
        source_dir = PACKAGE_DATA / relative
        target_dir = DEST / relative
        target_dir.mkdir(parents=True, exist_ok=True)
        for filename in filenames:
            source = source_dir / filename
            if not source.is_file():
                raise FileNotFoundError(source)
            target = target_dir / filename
            shutil.copy2(source, target)
            copied.append(target)
    license_file = Path(package.locate_file(
        "simcenter_dlml-3.2.dist-info/licenses/LICENSE"))
    shutil.copy2(license_file, DEST / "LICENSE")
    manifest = [
        "SimCenter Damage and Loss Model Library (DLML) 3.2",
        "Repository: https://github.com/NHERI-SimCenter/DamageAndLossModelLibrary",
        "Release commit: 869423b9ad21a8bfe5c40eee8db9eee13e4f61b9",
        "Files below are copied without modification from the installed wheel.",
        "SHA-256:",
    ]
    for path in copied:
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        manifest.append(f"{digest}  {path.relative_to(DEST).as_posix()}")
    (DEST / "SOURCE_MANIFEST.txt").write_text("\n".join(manifest) + "\n",
                                              encoding="utf-8")
    print(f"Copied unmodified parameter files from simcenter-dlml==3.2 to {DEST}")


if __name__ == "__main__":
    main()
