"""Per-draft temporary output. Never remove files from an application directory."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
import re
import secrets
import shutil
import stat
import tempfile
import unicodedata


# The directory component is generated here, never taken from a path argument.
MARKER = ".chwippohaja-work"
TRANSIENT = re.compile(
    r"(?:\d+_)?(?:신규작성_)?(?:"
    r"(?:packet|reader|writer|fact-packet|fact-review|독자입력|독자응답|입력|응답)\d*\.(?:json|in|out|log)"
    r"|(?:inventory|precheck|body\d*|final|본문검사|제출후보검사)\.json"
    r"|(?:집필|집필자료)\.md"
    r"|(?:brief|compose|edit|end|lib|plan|read|records|revise)\.py"
    r")", re.IGNORECASE
)


def _link(path):
    info = path.lstat()
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def _key(draft):
    name = unicodedata.normalize("NFC", os.path.normcase(str(draft.resolve())))
    return hashlib.sha256(name.encode()).hexdigest()


def _directory(draft, token):
    if not isinstance(token, str) or not re.fullmatch("[0-9a-f]{32}", token):
        raise ValueError("임시 작업 폴더 식별자를 확인하세요.")
    root = Path(tempfile.gettempdir()).resolve()
    if root.is_relative_to(draft.resolve().parent.parent):
        raise ValueError("시스템 임시 경로를 지원 건 밖으로 지정하세요.")
    return root / ("chwippohaja-" + token)


def owned(draft, run):
    """Resolve a directory only under the current system temp root, with matching ownership."""
    token = run.get("scratch")
    if token is None:
        return None
    path = _directory(draft, token)
    if not os.path.lexists(path):
        return None  # the OS may have removed temporary files between sessions
    marker = path / MARKER
    if (_link(path) or not path.is_dir() or not marker.is_file() or _link(marker)
            or marker.read_text(encoding="ascii") != _key(draft) + ":" + token):
        raise ValueError("임시 폴더의 소유 표시가 이 작성본과 다릅니다. 내용을 보존했습니다.")
    return path


def ensure(draft, run):
    if "seal" in run:
        raise ValueError("완료 판본에는 작업 폴더를 만들지 않습니다.")
    path = owned(draft, run)
    if path is None:
        token = secrets.token_hex(16)
        path = _directory(draft, token)
        path.mkdir(mode=0o700)
        try:
            (path / MARKER).write_text(_key(draft) + ":" + token, encoding="ascii")
        except OSError:
            (path / MARKER).unlink(missing_ok=True)
            path.rmdir()
            raise
        run["scratch"] = token
    return path


def remove(draft, run):
    path = owned(draft, run)
    if path is not None:
        shutil.rmtree(path)
    run.pop("scratch", None)


def reader_file(draft, run, filename):
    directory = owned(draft, run)
    if (directory is None or filename.parent.resolve() != directory or filename.name == MARKER
            or not filename.is_file() or _link(filename)):
        raise ValueError("독자 응답은 해당 작성본의 workdir 바로 아래에 저장하세요.")
    return filename


def traces(app):
    """Return names only. Previously present outputs do not invalidate a new draft."""
    found = set()
    for parent, dirs, files in os.walk(app):
        base = Path(parent)
        dirs[:] = [d for d in dirs if not d.startswith(".") and not _link(base / d)]
        for name in files:
            if TRANSIENT.fullmatch(unicodedata.normalize("NFC", name)):
                found.add(unicodedata.normalize("NFC", (base / name).relative_to(app).as_posix()))
    return found


def check_traces(app, run, plan):
    if "prior_traces" not in run:
        return
    protected = {v for v in run["inputs"].values() if v}
    protected.update(ref["file"] for ref in plan["sources"].values())
    extra = traces(app) - set(run["prior_traces"]) - {unicodedata.normalize("NFC", f) for f in protected}
    if extra:
        raise ValueError("지원 폴더에 새 임시 출력이 남았습니다. 소유자와 용도를 확인하세요. "
                         + ", ".join(sorted(extra)))
