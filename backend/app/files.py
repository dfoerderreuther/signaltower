"""File management inside a project folder (tree, view, edit, create, move, delete).

Every path is relative to the project folder and resolved with symlinks followed; anything
that ends up outside the project folder is rejected.
"""

import mimetypes
import os
import shutil
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from . import repositories, store
from .auth import require_user

router = APIRouter(prefix="/api/projects/{project_id}", dependencies=[Depends(require_user)])

MAX_TEXT = 2 * 1024 * 1024  # larger files are offered as download only
MAX_ENTRIES = 5000


def _root(project_id: str) -> Path:
    project = store.get_project(project_id)
    if not project:
        raise HTTPException(404, "Project not found")
    root = Path(project["folder"]).resolve()
    if not root.is_dir():
        raise HTTPException(404, "Project folder does not exist")
    return root


def _resolve(project_id: str, rel: str, must_exist: bool = True, follow: bool = True) -> tuple[Path, Path]:
    """Path inside the project. The parent folder is resolved (symlinks followed) and must
    be inside the project. follow=True (reading/writing) also requires the target of a
    symlink to be inside; follow=False (delete/move) acts on the link itself."""
    root = _root(project_id)
    rel = (rel or "").strip().strip("/")
    parts = [x for x in rel.split("/") if x not in ("", ".")]
    if "\x00" in rel or ".." in parts:
        raise HTTPException(400, "Invalid path")
    if not parts:
        p = root
    else:
        parent = root.joinpath(*parts[:-1]).resolve()
        if parent != root and root not in parent.parents:
            raise HTTPException(400, "Path is outside the project folder")
        p = parent / parts[-1]
    if follow:
        target = p.resolve()
        if target != root and root not in target.parents:
            raise HTTPException(400, "Path is outside the project folder")
    if must_exist and not (p.exists() or p.is_symlink()):
        raise HTTPException(404, "Not found")
    return root, p


def _rel(root: Path, p: Path) -> str:
    return "" if p == root else str(p.relative_to(root))


def _entry(root: Path, p: Path) -> dict:
    try:
        st = p.stat()
    except OSError:
        st = None
    is_dir = p.is_dir()
    return {
        "name": p.name,
        "path": _rel(root, p),
        "dir": is_dir,
        "size": None if is_dir or not st else st.st_size,
        "mtime": st.st_mtime if st else None,
    }


@router.get("/files")
async def list_dir(project_id: str, path: str = ""):
    root, p = _resolve(project_id, path)
    if not p.is_dir():
        raise HTTPException(400, "Not a folder")
    entries = []
    for child in os.scandir(p):
        if len(entries) >= MAX_ENTRIES:
            break
        # Follow symlinks only when they stay inside the project.
        target = Path(child.path).resolve()
        if target != root and root not in target.parents:
            continue
        entry = _entry(root, Path(child.path))
        if entry["dir"] and not child.is_symlink():
            entry["repository"] = await repositories.repository_info(root, Path(child.path))
        entries.append(entry)
    entries.sort(key=lambda e: (not e["dir"], e["name"].lower()))
    return {"path": _rel(root, p), "entries": entries, "truncated": len(entries) >= MAX_ENTRIES}


@router.get("/file")
async def read_file(project_id: str, path: str):
    root, p = _resolve(project_id, path)
    if not p.is_file():
        raise HTTPException(400, "Not a file")
    st = p.stat()
    mime = mimetypes.guess_type(p.name)[0] or ""
    out = {"path": _rel(root, p), "name": p.name, "size": st.st_size, "mtime": st.st_mtime, "mime": mime, "text": None, "binary": False}
    if st.st_size > MAX_TEXT:
        out["too_large"] = True
        return out
    data = p.read_bytes()
    if b"\x00" in data[:8192]:
        out["binary"] = True
        return out
    try:
        out["text"] = data.decode("utf-8")
    except UnicodeDecodeError:
        out["binary"] = True
    return out


@router.post("/readme")
async def open_readme(project_id: str):
    _resolve(project_id, "README.md", must_exist=False)
    store.ensure_project_readme(store.get_project(project_id))
    return await read_file(project_id, "README.md")


DOCS_FILE = "docs.yaml"  # in .agentsproject: favorite documents of the Docs tab


def _favorites_path(root: Path) -> Path:
    return store._apdir(root) / DOCS_FILE


DEFAULT_FAVORITES = ["README.md"]  # until the project saves its own list


def _read_favorites(root: Path) -> list[str]:
    path = _favorites_path(root)
    if not path.exists():
        return list(DEFAULT_FAVORITES)
    try:
        raw = store._read_yaml(path).get("favorites") or []
    except store.StoreError:
        return []
    return [x for x in raw if isinstance(x, str)] if isinstance(raw, list) else []


def _write_favorites(root: Path, favorites: list[str]) -> None:
    store._write_yaml(_favorites_path(root), {"favorites": favorites}, "Favorite documents in the Docs tab")


@router.get("/docs/favorites")
async def get_favorites(project_id: str):
    root = _root(project_id)
    return {"favorites": [f for f in _read_favorites(root) if (root / f).is_file()]}


class FavoriteIn(BaseModel):
    path: str = Field(min_length=1, max_length=1000)
    favorite: bool = True


@router.post("/docs/favorites")
async def set_favorite(project_id: str, body: FavoriteIn):
    root, p = _resolve(project_id, body.path)
    if not p.is_file() or p.suffix.lower() not in (".md", ".markdown", ".mdx"):
        raise HTTPException(400, "Only markdown files can be favorites")
    rel = _rel(root, p)
    favorites = [f for f in _read_favorites(root) if f != rel]
    if body.favorite:
        favorites.append(rel)
    _write_favorites(root, favorites)
    return {"favorites": [f for f in favorites if (root / f).is_file()]}


def _forget_favorites(root: Path, rel: str, new: str | None = None) -> None:
    """Keep favorites in step when a file or folder is deleted (new=None) or moved."""
    favorites = _read_favorites(root)
    if not favorites:
        return
    out = []
    for f in favorites:
        if f == rel or f.startswith(rel + "/"):
            if new is None:
                continue
            f = new + f[len(rel):]
        out.append(f)
    if out != favorites:
        _write_favorites(root, out)


@router.get("/raw")
async def raw_file(project_id: str, path: str, download: bool = False):
    _, p = _resolve(project_id, path)
    if not p.is_file():
        raise HTTPException(400, "Not a file")
    media = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
    # Never render HTML/SVG from the app's origin inline: download them instead.
    inline_ok = (media.startswith("image/") and media != "image/svg+xml") or media.startswith("video/") or media == "application/pdf"
    return FileResponse(
        p, media_type=media if inline_ok else "application/octet-stream",
        filename=p.name, content_disposition_type="attachment" if download or not inline_ok else "inline",
        headers={"X-Content-Type-Options": "nosniff", "Content-Security-Policy": "sandbox"},
    )


class WriteIn(BaseModel):
    path: str = Field(min_length=1)
    text: str = Field(max_length=MAX_TEXT)
    mtime: float | None = None  # last mtime the client saw; mismatch -> 409


@router.put("/file")
async def write_file(project_id: str, body: WriteIn):
    root, p = _resolve(project_id, body.path, must_exist=False)
    if p.is_dir():
        raise HTTPException(400, "Is a folder")
    if body.mtime is not None and not p.exists():
        raise HTTPException(410, "The file was deleted or moved")  # don't bring it back unasked
    if body.mtime is not None and abs(p.stat().st_mtime - body.mtime) > 1e-3:
        raise HTTPException(409, "The file changed on disk since you opened it")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(body.text, encoding="utf-8")
    return _entry(root, p)


class CreateIn(BaseModel):
    path: str = Field(min_length=1, max_length=1000)
    dir: bool = False


@router.post("/files", status_code=201)
async def create(project_id: str, body: CreateIn):
    root, p = _resolve(project_id, body.path, must_exist=False)
    if p.exists():
        raise HTTPException(409, f"{p.name} already exists")
    if body.dir:
        p.mkdir(parents=True)
    else:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.touch()
    return _entry(root, p)


MAX_UPLOAD = 1024 * 1024 * 1024  # 1 GiB per file


@router.put("/upload", status_code=201)
async def upload(project_id: str, request: Request, path: str = Query(min_length=1, max_length=1000), overwrite: bool = False):
    """Store the raw request body as a file. The folder is created if needed; an existing
    file is only replaced with overwrite=true."""
    root, p = _resolve(project_id, path, must_exist=False)
    if p.is_dir():
        raise HTTPException(400, "Is a folder")
    if p.exists() and not overwrite:
        raise HTTPException(409, f"{p.name} already exists")
    length = request.headers.get("content-length")
    if length and length.isdigit() and int(length) > MAX_UPLOAD:
        raise HTTPException(413, "File is larger than 1 GB")
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f".{p.name}.upload")
    size = 0
    try:
        with tmp.open("wb") as f:
            async for chunk in request.stream():
                size += len(chunk)
                if size > MAX_UPLOAD:
                    raise HTTPException(413, "File is larger than 1 GB")
                f.write(chunk)
        os.replace(tmp, p)
    finally:
        tmp.unlink(missing_ok=True)
    return _entry(root, p)


class MoveIn(BaseModel):
    src: str = Field(min_length=1)
    dst: str = Field(min_length=1)


@router.post("/files/move")
async def move(project_id: str, body: MoveIn):
    root, src = _resolve(project_id, body.src, follow=False)
    _, dst = _resolve(project_id, body.dst, must_exist=False, follow=False)
    if src == root:
        raise HTTPException(400, "Can't move the project folder")
    if dst.exists() or dst.is_symlink():
        raise HTTPException(409, f"{dst.name} already exists")
    if src.is_dir() and (dst == src or src in dst.parents):
        raise HTTPException(400, "Can't move a folder into itself")
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(src), str(dst))
    _forget_favorites(root, _rel(root, src), _rel(root, dst))
    return _entry(root, dst)


@router.delete("/files", status_code=204)
async def delete(project_id: str, path: str = Query(min_length=1)):
    root, p = _resolve(project_id, path, follow=False)
    if p == root:
        raise HTTPException(400, "Can't delete the project folder")
    if p.is_dir() and not p.is_symlink():
        shutil.rmtree(p)
    else:
        p.unlink()
    _forget_favorites(root, _rel(root, p))
