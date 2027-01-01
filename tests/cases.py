"""Files that fit the standard and files that do not, by the rule each one is about."""

MINIMAL = {
    "format": 1,
    "task": "Sort the new wallpapers by colour",
    "state": "working",
    "updatedAt": "2026-12-15T16:20:00Z",
}
WAITING = {
    **MINIMAL,
    "state": "waiting",
    "waitingFor": ["Where do pictures without a main colour go?"],
}

PROGRESS_VALID = {
    "minimal": MINIMAL,
    "waiting": WAITING,
    "every field": {
        **WAITING,
        "doneWhen": "Every picture is in a folder named after its main colour",
        "startedAt": "2026-12-15T16:02:11Z",
        "agent": "Claude Code",
        "plan": [
            {"name": "Read the pictures", "state": "done"},
            {"name": "Sort them", "state": "current"},
            {"name": "Remove duplicates", "state": "next"},
        ],
        "step": "120 of 400 pictures",
        "stepSince": "2026-12-15T16:10:00Z",
        "decisions": ["Copying instead of moving, so the originals stay"],
        "extensions": ["photo-sorter"],
    },
    "finished": {**MINIMAL, "state": "finished", "finishedAt": "2026-12-15T17:00:00Z"},
    "conditions and timed decisions": {
        **MINIMAL,
        "doneWhen": ["Every picture is sorted", "No duplicates are left"],
        "decisions": [
            "Copying instead of moving",
            {"text": "Grey goes with black", "at": "2026-12-15T16:30:00Z", "agent": "Claude Code"},
            {"text": "Sepia counts as brown"},
        ],
    },
    "long task": {**MINIMAL, "task": "Sort every wallpaper by its colour. " * 50},
    "screenshots": {
        **MINIMAL,
        "plan": [
            {"name": "Sort", "state": "done", "screenshots": [".transparent-agent/screenshots/blue.png", "docs/a..b.png"]},
            {"name": "Check", "state": "current", "screenshots": []},
        ],
    },
    "unknown field": {**MINIMAL, "somethingLater": [1]},
}
PROGRESS_INVALID = {
    "later format": {**MINIMAL, "format": 3},
    "no task": {name: value for name, value in MINIMAL.items() if name != "task"},
    "two-line task": {**MINIMAL, "task": "Sort\nthen copy"},
    "local time": {**MINIMAL, "updatedAt": "2026-12-15T17:20:00+01:00"},
    "step since local time": {**MINIMAL, "stepSince": "2026-12-15T17:20:00+01:00"},
    "unknown state": {**MINIMAL, "state": "sleeping"},
    "waiting for nothing": {**MINIMAL, "state": "waiting"},
    "working with questions": {**WAITING, "state": "working"},
    "part without state": {**MINIMAL, "plan": [{"name": "Sort"}]},
    "unknown part state": {**MINIMAL, "plan": [{"name": "Sort", "state": "paused"}]},
    "two current parts": {
        **MINIMAL,
        "plan": [{"name": "Read", "state": "current"}, {"name": "Sort", "state": "current"}],
    },
    **{
        f"screenshot at {path!r}": {**MINIMAL, "plan": [{"name": "Sort", "state": "done", "screenshots": [path]}]}
        for path in ("../a.png", "docs/../../a.png", "/a.png", "C:/a.png", "docs\\a.png", "..", " ")
    },
    "screenshots as text": {**MINIMAL, "plan": [{"name": "Sort", "state": "done", "screenshots": "a.png"}]},
    "no conditions": {**MINIMAL, "doneWhen": []},
    "two-line condition": {**MINIMAL, "doneWhen": ["Sorted\nand copied"]},
    "decision without text": {**MINIMAL, "decisions": [{"at": "2026-12-15T16:30:00Z"}]},
    "decision at local time": {
        **MINIMAL,
        "decisions": [{"text": "Grey goes with black", "at": "2026-12-15T17:30:00+01:00"}],
    },
    "finished while waiting": {**WAITING, "state": "finished"},
    "extension as path": {**MINIMAL, "extensions": ["../photo-sorter"]},
    "extension twice": {**MINIMAL, "extensions": ["photo-sorter", "photo-sorter"]},
}

EXTENSION_VALID = {
    "lines, labels, and data of its own": {
        "title": "Colours found",
        "items": ["Compared by main colour", {"label": "Blue", "text": "41 pictures"}],
        "threshold": 0.4,
    },
    "flow and progress items": {
        "title": "Workflow",
        "items": [
            {
                "kind": "flow",
                "label": "Spec",
                "steps": [
                    {"name": "Request", "state": "done"},
                    {"name": "Design", "state": "current", "status": "Waiting"},
                    {"name": "Build", "state": "next"},
                ],
            },
            {"kind": "progress", "label": "Build iterations", "done": 1, "total": 3},
            {"label": "Page", "text": "tmp-agent-progress.html"},
        ],
    },
    "kept": {"title": "Sorting state", "keep": True},
}
EXTENSION_INVALID = {
    "no title": {"items": ["Blue: 41"]},
    "two-line item": {"title": "Colours found", "items": ["Blue: 41\nGreen: 22"]},
    "label without text": {"title": "Colours found", "items": [{"label": "Blue"}]},
    "flow without steps": {"title": "Workflow", "items": [{"kind": "flow", "steps": []}]},
    "flow with two current steps": {
        "title": "Workflow",
        "items": [
            {
                "kind": "flow",
                "steps": [{"name": "A", "state": "current"}, {"name": "B", "state": "current"}],
            }
        ],
    },
    "progress with zero total": {
        "title": "Workflow",
        "items": [{"kind": "progress", "done": 0, "total": 0}],
    },
    "unknown item kind": {"title": "Workflow", "items": [{"kind": "chart", "label": "X", "text": "Y"}]},
    "keep as text": {"title": "Colours found", "keep": "yes"},
}


def each(valid, invalid):
    """Every case as its name, its content, and whether it is valid."""
    return [(name, value, True) for name, value in valid.items()] + [
        (name, value, False) for name, value in invalid.items()
    ]


PROGRESS = each(PROGRESS_VALID, PROGRESS_INVALID)
EXTENSION = each(EXTENSION_VALID, EXTENSION_INVALID)
