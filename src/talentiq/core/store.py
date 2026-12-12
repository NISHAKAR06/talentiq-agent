"""Persistent LangGraph Store for cross-run user preferences (currency, work mode)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from langgraph.store.memory import InMemoryStore


class PersistentPreferencesStore(InMemoryStore):
    """InMemoryStore backed by a local JSON file so preferences survive process restarts."""

    def __init__(self, file_path: str | Path = "data/preferences_store.json") -> None:
        super().__init__()
        self._file_path = Path(file_path)
        self._load_from_disk()

    def _load_from_disk(self) -> None:
        if not self._file_path.exists():
            return
        try:
            data = json.loads(self._file_path.read_text(encoding="utf-8"))
        except Exception:
            return
        for entry in data.get("items", []):
            ns = tuple(entry.get("namespace", []))
            key = entry.get("key")
            val = entry.get("value")
            if ns and key and isinstance(val, dict):
                super().put(ns, key, val)

    def _flush_to_disk(self) -> None:
        self._file_path.parent.mkdir(parents=True, exist_ok=True)
        items: list[dict[str, Any]] = []
        for ns in self.list_namespaces():
            for item in self.search(ns, limit=100):
                items.append(
                    {
                        "namespace": list(item.namespace),
                        "key": item.key,
                        "value": item.value,
                    }
                )
        self._file_path.write_text(json.dumps({"items": items}, indent=2), encoding="utf-8")

    def put(self, namespace: tuple[str, ...], key: str, value: dict[str, Any], index=None, *, ttl=None) -> None:
        super().put(namespace, key, value, index=index, ttl=ttl)
        self._flush_to_disk()

