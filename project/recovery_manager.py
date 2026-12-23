"""独立 MIDI 恢复快照；采用临时文件替换，避免半写入文件破坏旧快照。"""
from __future__ import annotations
import json
from pathlib import Path
from datetime import datetime
from PyQt6.QtCore import QStandardPaths
from midi_model import MidiProject

class RecoveryManager:
    def __init__(self):
        root=Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation) or Path.home()/".xuan_midi_editor")
        self.root=root/"recovery"; self.root.mkdir(parents=True,exist_ok=True)
        self.midi_path=self.root/"recovery.mid"; self.meta_path=self.root/"recovery.json"
    def has_recovery(self): return self.midi_path.exists() and self.meta_path.exists()
    def metadata(self):
        try: return json.loads(self.meta_path.read_text(encoding="utf-8"))
        except Exception: return {}
    def write(self, project: MidiProject):
        temp=self.root/"recovery.tmp.mid"
        original=project.file_path
        try:
            project.save(str(temp))
            if not temp.exists() or temp.stat().st_size < 14: raise IOError("恢复文件写入不完整")
            temp.replace(self.midi_path)
            meta={"original_path":original,"saved_at":datetime.now().astimezone().isoformat(),"format":"midi"}
            mt=self.meta_path.with_suffix(".tmp"); mt.write_text(json.dumps(meta,ensure_ascii=False,indent=2),encoding="utf-8"); mt.replace(self.meta_path)
        finally:
            project.file_path=original
            if temp.exists(): temp.unlink(missing_ok=True)
    def load(self):
        project=MidiProject(); project.load(str(self.midi_path)); project.file_path=self.metadata().get("original_path") or None; return project
    def clear(self):
        self.midi_path.unlink(missing_ok=True); self.meta_path.unlink(missing_ok=True)
