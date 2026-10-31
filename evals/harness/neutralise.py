"""Make copied issue text safe to post in the sandbox.

Replayed pip issues must not notify real people or create cross-references
on pypa/pip. A zero-width space breaks @mentions, #123 / owner/repo#123
references and github.com issue URLs without visibly changing the text.
"""

from __future__ import annotations

import re

ZWSP = "\u200b"
_MENTION = re.compile(r"(?<![\w`/.@-])@(?=[A-Za-z0-9])")
_REF = re.compile(r"(?<![\w&])#(?=\d)")
_REPO_REF_ANY = re.compile(r"\b([\w.-]+/[\w.-]+)#(\d)")
_GITHUB_URL = re.compile(r"github\.com(?=/[\w.-]+/[\w.-]+/(?:issues|pull|discussions|commit)/)")


def neutralise(text: str) -> str:
    text = _MENTION.sub("@" + ZWSP, text)
    text = _REF.sub("#" + ZWSP, text)
    text = _REPO_REF_ANY.sub(lambda m: f"{m.group(1)}#{ZWSP}{m.group(2)}", text)
    return _GITHUB_URL.sub("github" + ZWSP + ".com", text)
