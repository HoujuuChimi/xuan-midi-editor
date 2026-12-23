"""MIDI 录音与播放传输中不依赖 Qt 的数值工具。"""
from __future__ import annotations


def quantize_note_range(start_tick: int, end_tick: int, grid: int = 120,
                        enabled: bool = True) -> tuple[int, int]:
    """将录制音符的起止 Tick 吸附到最近网格，返回 (start, duration)。"""
    start = max(0, int(start_tick))
    end = max(start + 1, int(end_tick))
    if enabled:
        step = max(1, int(grid))
        # 使用 half-up 而不是 Python round 的 ties-to-even，避免半格位置出现偶数偏置。
        start = max(0, ((start * 2 + step) // (step * 2)) * step)
        end = max(0, ((end * 2 + step) // (step * 2)) * step)
        if end <= start:
            end = start + step
    return start, max(1, end - start)


def scaled_elapsed_seconds(elapsed_seconds: float, playback_speed: float) -> float:
    """返回应用播放倍率后的时间；倍率限制在 0.25×–2.0×。"""
    elapsed = max(0.0, float(elapsed_seconds))
    speed = max(0.25, min(2.0, float(playback_speed)))
    return elapsed * speed
