from __future__ import annotations

from pathlib import Path

import yaml

WF = Path(".github/workflows/release.yml")


def test_release_workflow_signs_and_sboms():
    data = yaml.safe_load(WF.read_text())
    image_job = data["jobs"]["image"]
    steps = image_job["steps"]
    uses = [s.get("uses", "") for s in steps]
    names = [s.get("name", "") for s in steps]
    assert any(u.startswith("sigstore/cosign-installer") for u in uses)
    assert any("Sign image" in n for n in names)
    assert any(u.startswith("anchore/sbom-action") for u in uses)
    assert any("Attach SBOM" in n for n in names)


def test_release_workflow_build_has_provenance_and_sbom():
    data = yaml.safe_load(WF.read_text())
    image_job = data["jobs"]["image"]
    build_step = next(
        s for s in image_job["steps"] if s.get("uses", "").startswith("docker/build-push-action")
    )
    w = build_step["with"]
    assert w.get("sbom") is True
    assert w.get("provenance") is True
    assert "linux/amd64,linux/arm64" in str(w.get("platforms"))
