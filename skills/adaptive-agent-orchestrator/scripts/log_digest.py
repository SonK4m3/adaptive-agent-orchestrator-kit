"""Digest decoded log lines into a small, prioritized JSON-serializable summary.

The caller owns file opening and exit-status handling.  ``digest`` only looks
at the text it is given, reads the stream once, and keeps bounded state.
"""
import re
from collections import deque

MAX_EXCERPT_CHARS = 300
# A hard ceiling keeps memory bounded even when a caller passes a huge limit.
MAX_EXCERPTS = 1000
# Only this much of a line is needed to classify it and build an excerpt.
SCAN_CHARS = 8192

_ANSI_RE = re.compile(
    r"\x1b(?:"
    r"\[[0-?]*[ -/]*[@-~]"                    # CSI
    r"|\][^\x07\x1b]*(?:\x07|\x1b\\|$)"       # OSC (links, titles, ...)
    r"|[()#][0-9A-Za-z]"                       # charset / designator
    r"|[@-Z\\-_]"                              # two-character escapes
    r")"
)
_ANSI_8BIT_CSI_RE = re.compile(r"\x9b[0-?]*[ -/]*[@-~]")
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

# Summary lines for common test runners and build tools.
_SUMMARY_RE = re.compile(
    r"""(?ix)
      \bran\s+\d+\s+tests?\s+in\s+[\d.]+\s*s\b
    | \b(?:ok|failed)\s*\([^)]*(?:failures|errors|skipped|expected\s+failures|unexpected\s+successes)
    | ^\s*(?:ok|failed)\s*$
    | ^\s*=+[^=\n]*\b(?:passed|failed|errors?|skipped|warnings?|no\s+tests\s+ran)\b[^=\n]*=+\s*$
    | ^\s*short\s+test\s+summary\s+info\s*$
    | ^\s*test\s+result:\s*(?:ok|failed)\b
    | \b\d+\s+(?:passed|failed|errors?|skipped|xfailed|xpassed)\b
    | ^\s*(?:tests?|test\s+suites?):\s*.*\b(?:passed|failed|total)\b
    | \b(?:tests?|specs?)\s+(?:run|executed)?\s*:?\s*\d+
    | \b(?:tests?|specs?)\s+(?:passed|failed|succeeded)\b
    | \b\d+\s+(?:tests?|specs?)\s+(?:passed|failed)\b
    | \bbuild\s+(?:success|successful|failed|failure)\b
    | \b(?:failed|passed)!\s*[-:]\s*(?:failed|passed):
    | \btests\s+run:\s*\d+,\s*failures:\s*\d+,\s*errors:\s*\d+
    | \b\d+\s+(?:passing|failing|pending)\b
    | ^\s*(?:pass|fail|passed|failed)!?\s*$
    """,
)

_ZERO_COUNT_RE = re.compile(
    r"""(?ix)
      \b(?:0|zero|no)\s+(?:failed|failures?|errors?|fail)\b
    | \b(?:failed|failures?|errors?)\s*[:=]\s*0\b
    | \berror[- ]free\b
    """,
)

# Failure/error diagnostics (used when the line is not a summary/pass/noise).
_FAILURE_RE = re.compile(
    r"""(?ix)
      \btraceback\s*\(most\s+recent\s+call\s+last\)\s*:
    | \b(?:error|errors|exception|fatal|panic|failed|failure|failures|fail
        |assertionerror|assertion\s+failed|assert(?:ion)?\b
        |segfault|segmentation\s+fault|core\s+dumped|unhandled
        |timed\s*out|timeout|crashed|crash|aborted|abort
        |broken\s+pipe|refused|denied
        |no\s+such\s+file\s+or\s+directory|command\s+not\s+found)\b
    | \b\w*(?:error|exception)\b
    | \bERR!
    | \bERR_
    | ^\s*E\s{2,}
    | ^\s*\[?(?:ERROR|FAIL|FAILED|FATAL|CRITICAL)\]?\b
    | ^\s*---\s*FAIL\b
    | \bexit\s+(?:code|status)\s*[:=]?\s*[1-9]\d*
    | \b(?:returned|exited\s+with)\s+(?:non-?zero|code\s+[1-9]|status\s+[1-9])
    """,
)

# Passing tests and success markers are lower value than failures/summaries.
_FAILURE = 0
_SUMMARY = 1


def _clean(raw_line):
    """Remove ANSI escapes and control noise while preserving unicode text."""
    text = raw_line[:SCAN_CHARS]
    text = text.rstrip("\r\n")
    text = _ANSI_RE.sub("", text)
    text = _ANSI_8BIT_CSI_RE.sub("", text)
    if "\r" in text:
        segments = [part for part in text.split("\r") if part.strip()]
        text = segments[-1] if segments else ""
    text = _CONTROL_RE.sub("", text)
    return text


def _classify(text):
    """Return 0 for failure/error, 1 for a test/build summary, else None."""
    if _SUMMARY_RE.search(text):
        return _SUMMARY
    if _FAILURE_RE.search(_ZERO_COUNT_RE.sub("", text)):
        return _FAILURE
    return None


def _pick_failures(first, last, count, slots):
    """Choose representative failures: first and last when slots allow."""
    if slots <= 0:
        return []
    if count <= slots:
        return first[:count]
    if slots == 1:
        return [first[0]]
    first_slots = (slots + 1) // 2
    last_slots = slots - first_slots
    chosen = first[:first_slots]
    if last_slots:
        chosen.extend(list(last)[-last_slots:])
    return chosen


def _pick_summaries(first, last, count, slots):
    """Choose summaries, preferring the most recent ones when truncated."""
    if slots <= 0:
        return []
    if count <= slots:
        return first[:count]
    return list(last)[-slots:]


def _format_excerpt(line_no, text):
    """Number an excerpt and cap the whole string at MAX_EXCERPT_CHARS."""
    prefix = f"{line_no}: "
    room = MAX_EXCERPT_CHARS - len(prefix)
    if room <= 0:
        return prefix[:MAX_EXCERPT_CHARS]
    if len(text) > room:
        if room > 3:
            text = text[: room - 3] + "..."
        else:
            text = text[:room]
    return prefix + text


def digest(stream, limit: int) -> dict:
    """Summarize an iterable of decoded text lines.

    ``stream`` is consumed once.  The returned dict has:
      - ``lines``: total input lines (including blank lines)
      - ``matched``: failure/error diagnostics plus test/build summary lines
      - ``excerpts``: at most ``limit`` numbered lines, each <= 300 chars
      - ``omitted``: matched lines not included in ``excerpts``

    Failure/error diagnostics outrank summaries, which outrank noisy progress
    and passing tests.  First and last failures are retained when space allows.
    When nothing is matched, the tail of the log is returned instead.
    """
    if not isinstance(limit, int) or isinstance(limit, bool):
        raise TypeError("limit must be an integer")
    if limit < 0:
        raise ValueError("limit must be non-negative")

    capacity = min(limit, MAX_EXCERPTS)
    total_lines = 0
    failure_count = 0
    summary_count = 0

    first_failures = []
    last_failures = deque(maxlen=capacity) if capacity else None
    first_summaries = []
    last_summaries = deque(maxlen=capacity) if capacity else None
    tail = deque(maxlen=capacity) if capacity else None

    for raw_line in stream:
        total_lines += 1
        if not isinstance(raw_line, str):
            raise TypeError("stream must yield decoded text lines")
        text = _clean(raw_line)
        if not text.strip():
            continue
        item = (total_lines, text[:MAX_EXCERPT_CHARS])
        if capacity:
            tail.append(item)
        kind = _classify(text)
        if kind == _FAILURE:
            failure_count += 1
            if capacity:
                if len(first_failures) < capacity:
                    first_failures.append(item)
                last_failures.append(item)
        elif kind == _SUMMARY:
            summary_count += 1
            if capacity:
                if len(first_summaries) < capacity:
                    first_summaries.append(item)
                last_summaries.append(item)

    matched = failure_count + summary_count
    chosen = []
    shown_matched = 0

    if capacity:
        if matched:
            failure_slots = 0
            summary_slots = 0
            if failure_count and summary_count:
                if capacity < 3:
                    failure_slots = min(failure_count, capacity)
                    summary_slots = min(summary_count, capacity - failure_slots)
                else:
                    summary_slots = min(summary_count, max(1, capacity // 2))
                    failure_slots = capacity - summary_slots
                    if failure_slots > failure_count:
                        failure_slots = failure_count
                        summary_slots = min(summary_count, capacity - failure_slots)
                    if failure_slots < min(failure_count, 2):
                        failure_slots = min(failure_count, 2)
                        summary_slots = min(summary_count, capacity - failure_slots)
            elif failure_count:
                failure_slots = min(failure_count, capacity)
            elif summary_count:
                summary_slots = min(summary_count, capacity)

            chosen.extend(_pick_failures(
                first_failures, last_failures, failure_count, failure_slots))
            chosen.extend(_pick_summaries(
                first_summaries, last_summaries, summary_count, summary_slots))
            chosen.sort(key=lambda pair: pair[0])
            shown_matched = len(chosen)
        else:
            # No diagnostics or summaries: fall back to the tail of the log.
            chosen = list(tail)

    excerpts = [_format_excerpt(line_no, text) for line_no, text in chosen]
    omitted = matched - shown_matched
    return {
        "lines": total_lines,
        "matched": matched,
        "excerpts": excerpts,
        "omitted": omitted,
    }
