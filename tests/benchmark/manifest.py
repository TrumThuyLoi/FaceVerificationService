"""Load ``data/manifest.csv`` for CFBD benchmark runs."""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MANIFEST = REPO_ROOT / "data" / "manifest.csv"


@dataclass(frozen=True)
class ManifestEntry:
    identity: str
    role: str
    path: str


@dataclass(frozen=True)
class ManifestBundle:
    entries: tuple[ManifestEntry, ...]
    references: dict[str, ManifestEntry]
    probes_by_identity: dict[str, tuple[ManifestEntry, ...]]

    @property
    def identities(self) -> list[str]:
        return sorted(self.references.keys())

    @property
    def probe_entries(self) -> list[ManifestEntry]:
        probes: list[ManifestEntry] = []
        for identity in self.identities:
            probes.extend(self.probes_by_identity.get(identity, ()))
        return probes


def resolve_manifest_path(path: Path | None = None) -> Path:
    if path is not None:
        return path.expanduser().resolve()
    return DEFAULT_MANIFEST


def load_manifest(path: Path | None = None) -> ManifestBundle:
    manifest_path = resolve_manifest_path(path)
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Manifest not found: {manifest_path}")

    entries: list[ManifestEntry] = []
    with manifest_path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            entries.append(
                ManifestEntry(
                    identity=row["identity"].strip(),
                    role=row["role"].strip(),
                    path=row["path"].strip(),
                )
            )

    references: dict[str, ManifestEntry] = {}
    probes_by_identity: dict[str, list[ManifestEntry]] = {}
    for entry in entries:
        if entry.role == "reference":
            references[entry.identity] = entry
        elif entry.role == "probe_live":
            probes_by_identity.setdefault(entry.identity, []).append(entry)

    missing_refs = sorted(set(probes_by_identity) - set(references))
    if missing_refs:
        raise ValueError(f"Manifest missing reference rows for: {', '.join(missing_refs)}")

    frozen_probes = {
        identity: tuple(sorted(probes, key=lambda item: item.path))
        for identity, probes in probes_by_identity.items()
    }
    return ManifestBundle(
        entries=tuple(entries),
        references=references,
        probes_by_identity=frozen_probes,
    )


def entry_image_path(entry: ManifestEntry, *, repo_root: Path = REPO_ROOT) -> Path:
    return (repo_root / entry.path).resolve()
