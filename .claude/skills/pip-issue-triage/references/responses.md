# Comment templates

Adapt the wording to the issue and keep only the parts that apply. The workflow
appends its own footer identifying the comment as automated. Never add @mentions.
The redistributor texts are adapted from pip's triage guide
(`docs/html/development/issue-triage.md`) without its `cc @...` lines.

## Missing information

> Thanks for the report. To help a maintainer reproduce it, could you add:
>
> - the full output of the failing command with `--verbose` (`-v`) added;
> - the output of `python -m pip debug --verbose`;
> - <one or two items from the list below that fit this report>.

Items to choose from, following pip's triage guide:

- pip version (`python -m pip -V`) and Python version (`python -VV`);
- how Python and pip were installed (python.org installer, OS package manager,
  conda, pyenv, `get-pip.py`, ...), and whether a virtual environment is used;
- exact reproduction steps, ideally a short script or a minimal requirements file;
- for network errors: proxy settings, whether a custom index or certificate is
  used, and whether `curl` reaches the same URL;
- whether it worked with an earlier pip version, and which one.

If `pip_version.status` is `outdated`, add:

> You are on pip <reported>. Could you check whether it still happens with the
> latest release (`python -m pip install --upgrade pip`)?

## Possible earlier report

> This may be the same problem as #<number> (<short title>). If it is, adding
> your details there helps more than a new issue. A maintainer will decide
> whether to keep this one open.

List at most three issues. Never write "duplicate of".

## Debian or Ubuntu packaged pip

> This looks like it comes from changes Debian/Ubuntu made in their pip
> packaging (the output shows `/usr/lib/python3/dist-packages`). Please report it
> to them as well: `reportbug python3-pip` on Debian or `ubuntu-bug python3-pip`
> on Ubuntu. In the meantime, upgrading pip inside a virtual environment
> (`python -m pip install -U pip`) may work around it.

## Fedora / RHEL packaged pip

> This looks like it comes from changes Fedora/Red Hat made in their pip
> packaging. Please also file a bug at
> https://bugzilla.redhat.com/enter_bug.cgi?product=Fedora&component=python-pip.

(The Bugzilla link is allowed only in this template.)

## Externally managed environment (PEP 668)

> `externally-managed-environment` means your Python is managed by your
> operating system, which asks pip not to install into it. That is intended
> behaviour (PEP 668). Create a virtual environment (`python3 -m venv .venv`)
> and install there, or use your OS package manager. See
> https://packaging.python.org/en/latest/specifications/externally-managed-environments/.

Only use this when the report is about the error itself. If the reporter
describes a pip bug in how it handles the marker, treat it as a bug.

## Third-party build failure

> The error is raised while building `<package>`: pip runs that project's
> build backend, and the failure happens inside it (see the lines under
> `subprocess-exited-with-error`). That project's issue tracker is usually the
> right place. If a pre-built wheel exists for your platform and Python
> version, upgrading pip or Python may let pip use it.

Do not use this if the traceback is inside `pip/_internal` itself.

## Another tool using pip's internals

> The failing import comes from `pip._internal`, which is not a public API and
> can change in any release. pip's documentation ("Using pip from your program",
> https://pip.pypa.io/en/stable/user_guide/#using-pip-from-your-program)
> recommends running pip as a subprocess instead. The fix probably belongs in
> `<tool>`, so please report it there. Meanwhile, pinning pip to a version that
> `<tool>` supports should work.

## Network, TLS or proxy problems

> This looks like a network or certificate problem between your machine and
> the package index (`<error class>`). Could you share the output with
> `--verbose` added, your proxy or index settings (with secrets removed), and
> whether `curl -I https://pypi.org/simple/` works from the same machine? See
> https://pip.pypa.io/en/stable/topics/https-certificates/.

For a `401` or `403` from an index, link
https://pip.pypa.io/en/stable/topics/authentication/ instead.

## Type mismatch

> Note for triagers: this was filed as a bug report, but it reads as a feature
> request (it asks for new behaviour rather than describing a failure).

Use the reverse wording for a bug report filed as a feature request.
