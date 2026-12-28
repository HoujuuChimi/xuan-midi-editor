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


def compensate_input_latency_tick(project, tick: int, latency_ms: float,
                                  playback_speed: float = 1.0) -> int:
    """按 Tempo Map 和播放倍率补偿输入延迟。

    正延迟值表示设备/驱动输入较晚到达，事件向前移动；负值则将事件向后移动。
    延迟以真实毫秒计，乘播放倍率后换算成工程时间，因此 0.5x/2x 录音仍一致。
    """
    source_tick = max(0, int(tick))
    try:
        speed = max(0.25, min(2.0, float(playback_speed)))
        latency_seconds = float(latency_ms) / 1000.0 * speed
        target_seconds = max(0.0, float(project.tick_to_seconds(source_tick)) - latency_seconds)
        return max(0, int(project.seconds_to_tick(target_seconds)))
    except (AttributeError, TypeError, ValueError, OverflowError):
        return source_tick
