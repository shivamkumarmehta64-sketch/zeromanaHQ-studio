"""Word-level timing for spoken-text captions."""

from __future__ import annotations

from typing import Any


def align_spoken_words(
    text: str,
    segment_start: float,
    segment_end: float,
    word_events: list[dict[str, Any]] | None = None,
) -> tuple[list[dict[str, Any]], str]:
    words = [word for word in text.split() if word]
    duration = segment_end - segment_start
    if not words or duration <= 0:
        return [], "none"

    events = word_events or []
    boundary_events = [
        event for event in events
        if event.get("timing_source") == "edge-tts-word-boundary"
    ]
    if len(boundary_events) == len(words):
        cues = []
        for word, event in zip(words, boundary_events):
            try:
                start = segment_start + float(event["start"])
                end = segment_start + float(event["end"])
            except (KeyError, TypeError, ValueError):
                cues = []
                break
            start = max(segment_start, min(start, segment_end))
            end = max(segment_start, min(end, segment_end))
            if end <= start:
                cues = []
                break
            cues.append({"start": start, "end": end, "text": word})
        if len(cues) == len(words):
            return cues, "edge-tts-word-boundary"

    weights = [max(1, sum(character.isalnum() for character in word)) for word in words]
    total_weight = sum(weights)
    cues = []
    cursor = segment_start
    for word, weight in zip(words, weights):
        end = cursor + duration * weight / total_weight
        cues.append({"start": cursor, "end": end, "text": word})
        cursor = end
    cues[-1]["end"] = segment_end
    return cues, "script-proportional"
