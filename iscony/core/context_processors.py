"""Environment indicators shared by operator and public HTML pages."""

import re

from django.conf import settings


def environment_badge(request):
    label = settings.ISCONY_ENVIRONMENT_LABEL.strip()
    color = settings.ISCONY_ENVIRONMENT_COLOR
    if not isinstance(color, str) or not re.fullmatch(r"#[0-9A-Fa-f]{3}([0-9A-Fa-f]{3})?", color):
        color = "#c0392b"
    return {
        "environment_label": label,
        "environment_color": color,
        # CSS strings use hex escapes, not HTML/JavaScript escaping. Encode all
        # characters so quotes, newlines and </style> cannot escape @page content.
        "environment_print_label": "".join(f"\\{ord(char):x} " for char in label),
    }
