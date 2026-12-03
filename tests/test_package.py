import fair_publishing


def test_the_version_matches_the_release_metadata():
    assert fair_publishing.__version__ == "0.4.0"


def test_every_release_file_names_the_same_version():
    import json
    import pathlib
    import re
    import tomllib

    root = pathlib.Path(__file__).parent.parent
    version = fair_publishing.__version__
    assert tomllib.loads((root / "pyproject.toml").read_text())["project"]["version"] == version
    assert json.loads((root / ".zenodo.json").read_text())["version"] == version
    assert json.loads((root / "codemeta.json").read_text())["version"] == version
    assert re.search(r'^version: "(.+)"$', (root / "CITATION.cff").read_text(), re.M).group(1) == version
    assert re.search(r"^  version: (.+)$", (root / "docs/openapi.yaml").read_text(), re.M).group(1) == version
