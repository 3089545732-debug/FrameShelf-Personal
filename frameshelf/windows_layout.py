"""Small, platform-independent layout calculations for the Windows workspace."""


def preview_height(width, media_width=0, media_height=0):
    """Fit landscape previews naturally and cap the height of portrait footage."""
    width = max(1, int(width))
    try:
        ratio = float(media_width) / float(media_height)
        if not 0.05 <= ratio <= 20:
            raise ValueError
    except (TypeError, ValueError, ZeroDivisionError, OverflowError):
        ratio = 16 / 9
    return max(1, min(360, round(width / ratio)))


def popup_rect(control, desired, screen, margin=8, gap=6):
    """Place a bounded popup below its control, or above it near a screen edge."""
    x, y, control_width, control_height = control
    screen_x, screen_y, screen_width, screen_height = screen
    desired_width, desired_height = desired
    left, top = screen_x + margin, screen_y + margin
    right, bottom = screen_x + screen_width - margin, screen_y + screen_height - margin
    width = max(1, min(max(control_width, desired_width), max(1, right - left)))
    x = max(left, min(x, right - width))
    below = max(0, bottom - (y + control_height + gap))
    above = max(0, y - gap - top)
    use_below = desired_height <= below or below >= above
    available = below if use_below else above
    height = max(1, min(desired_height, available))
    popup_y = y + control_height + gap if use_below else y - gap - height
    return int(x), int(popup_y), int(width), int(height)
