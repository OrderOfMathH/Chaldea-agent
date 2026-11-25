"""Guard the current support row at consumption and at the original native send."""


def _is_valid_ms(value: object) -> bool:
    """Return True if value is an integer millisecond value (excluding bool)."""
    return isinstance(value, int) and not isinstance(value, bool)


def _is_nonempty_str(value: object) -> bool:
    """Return True if value is a string containing non-whitespace content."""
    return isinstance(value, str) and bool(value.strip())


def check_dispatch_window(
    captured_ms: int,
    now_ms: int,
    grant_deadline_ms: int,
    session_owner: str,
    op_owner: str,
    row_generation: str,
    op_generation: str,
) -> None:
    if (
        not _is_valid_ms(captured_ms)
        or not _is_valid_ms(now_ms)
        or not _is_valid_ms(grant_deadline_ms)
        or captured_ms < 0
        or now_ms < 0
        or now_ms < captured_ms
    ):
        raise ValueError('s1_clock_invalid')

    if now_ms >= grant_deadline_ms:
        raise ValueError('s1_window_expired')

    if now_ms - captured_ms > 1500:
        raise ValueError('s1_frame_expired')

    if (
        not _is_nonempty_str(session_owner)
        or not _is_nonempty_str(op_owner)
        or session_owner != op_owner
    ):
        raise ValueError('s1_owner_changed')

    if (
        not _is_nonempty_str(row_generation)
        or not _is_nonempty_str(op_generation)
        or row_generation != op_generation
    ):
        raise ValueError('s1_row_generation_changed')
