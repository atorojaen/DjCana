"""Recortes de audio guardados (nombre, enlace, inicio y duración)."""

import json
import os
from pathlib import Path

from .sources import classify
from .track import SourceError, Track

DEFAULTS = Path(__file__).with_name("lqsa.json")
MAX_SECONDS = 30


class ClipStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        source = path if path.exists() else DEFAULTS
        self.clips: dict[str, dict] = json.loads(source.read_text(encoding="utf-8"))

    def names(self, text: str = "") -> list[str]:
        return sorted(name for name in self.clips if text.lower() in name)

    def track(self, name: str) -> Track:
        clip = self.clips.get(name.strip().lower())
        if clip is None:
            matches = self.names(name.strip())
            if not matches:
                raise SourceError("No tengo ningún audio con ese nombre. Mira `/lqsa_lista`.")
            name, clip = matches[0], self.clips[matches[0]]
        title = f"🎭 {name.strip().lower()}"
        if "file" not in clip:
            return Track(title, clip["url"], clip["start"], clip["duration"])
        path = self.path.parent / "clips" / clip["file"]
        if not path.is_file():
            raise SourceError(f"Falta el fichero del audio: {clip['file']}")
        return Track(title, str(path), clip["start"], clip["duration"], local=True)

    def add(self, name: str, url: str, start: float, duration: float) -> str:
        name = " ".join(name.lower().split())
        if not 0 < len(name) <= 50:
            raise SourceError("El nombre debe tener entre 1 y 50 caracteres.")
        url = url.strip().strip("<>")
        if classify(url) != "url":
            raise SourceError("Necesito el enlace de un audio de SoundCloud.")
        if not (start >= 0 and 1 <= duration <= MAX_SECONDS):
            raise SourceError(f"El inicio no puede ser negativo y la duración va de 1 a {MAX_SECONDS} segundos.")
        self.clips[name] = {"url": url, "start": start, "duration": duration}
        self._save()
        return name

    def remove(self, name: str) -> bool:
        if self.clips.pop(name.strip().lower(), None) is None:
            return False
        self._save()
        return True

    def _save(self) -> None:
        _write_json(self.path, self.clips)


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporary, path)
