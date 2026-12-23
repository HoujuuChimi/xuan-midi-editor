"""JSON 偏好设置读写；设置与 MIDI 工程数据相互独立。"""
from __future__ import annotations
import copy, json
from pathlib import Path
from PyQt6.QtCore import QStandardPaths
from .defaults import DEFAULT_SETTINGS

class SettingsManager:
    def __init__(self, filename: str | None = None):
        base = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppConfigLocation) or Path.home() / ".xuan_midi_editor")
        base.mkdir(parents=True, exist_ok=True)
        self.path = Path(filename) if filename else base / "preferences.json"
        self.data = copy.deepcopy(DEFAULT_SETTINGS)
        self.load()

    def load(self):
        if self.path.exists():
            try:
                saved = json.loads(self.path.read_text(encoding="utf-8"))
                self._merge(self.data, saved)
            except Exception:
                # 配置损坏时保留默认值，不阻止编辑器启动。
                pass
        return self.data

    @staticmethod
    def _merge(target, source):
        """合并设置：保留默认配置，同时允许 project_views 等动态字典新增键。"""
        for key, value in source.items():
            if key not in target:
                target[key] = copy.deepcopy(value)
            elif isinstance(target[key], dict) and isinstance(value, dict):
                SettingsManager._merge(target[key], value)
            else:
                target[key] = copy.deepcopy(value)

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp = self.path.with_suffix(".tmp")
        temp.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")
        temp.replace(self.path)

    def get(self, section, key, default=None):
        return self.data.get(section, {}).get(key, default)

    def set(self, section, key, value):
        self.data.setdefault(section, {})[key] = value

    def reset(self):
        self.data = copy.deepcopy(DEFAULT_SETTINGS)
        self.save()
