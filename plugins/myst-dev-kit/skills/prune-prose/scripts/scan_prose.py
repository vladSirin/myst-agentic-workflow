"""Inventory agent-readable files without modifying the scanned tree."""
import argparse
import codecs
from fnmatch import fnmatchcase
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import re
import subprocess
import sys


T1 = "tier1_instruction"
T2 = "tier2_working_doc"
SKIP = "skipped_human_or_protected"
CODE = "skipped_code"
LINK = "skipped_symlink_or_junction"
CACHE = {".git", "node_modules", ".venv", "__pycache__"}
BINARY = set("""
png jpg jpeg gif tif tiff bmp ico webp avif heic svg psd pdf doc docx xls xlsx ppt pptx
mp3 wav ogg opus flac aac m4a mp4 avi mov mkv webm wmv mpeg mpg
zip gz tgz tar bz2 xz 7z rar zst jar whl apk exe dll pdb obj o a lib so dylib class
pyc pyo wasm bin dat iso db sqlite ttf otf woff woff2 uasset umap
""".split())
SOURCE = set("""
py pyi js jsx mjs cjs ts tsx cs c cpp cxx cc h hpp hxx inl m mm java kt kts swift
rs go rb php lua dart scala sql pl r asm vue svelte html htm css scss sass less xml
json jsonc jsonl yaml yml toml ini cfg conf lock ps1 psm1 psd1 sh bash zsh fish bat cmd
gradle cmake csproj sln fs fsx vb ipynb proto graphql tf hcl dockerfile
""".split())


def _is_junction(path: Path) -> bool:
    fn = getattr(path, "is_junction", None)
    return bool(fn()) if fn is not None else False


def linked(path):
    # Before Python 3.12, junctions are visible as Windows reparse points.
    if path.is_symlink() or _is_junction(path):
        return True
    if os.name == "nt" and not hasattr(path, "is_junction"):
        try:
            return bool(path.lstat().st_file_attributes & 0x400)
        except FileNotFoundError:
            pass
    return False


def relative(root, raw):
    path = Path(raw.replace("\\", "/"))
    if path.is_absolute():
        try:
            path = path.relative_to(root)
        except ValueError:
            raise ValueError(f"outside root: {raw}") from None
    if path.anchor or PureWindowsPath(path).drive:
        raise ValueError(f"unsafe path: {raw}")
    parts = []
    for part in path.parts:
        if part == "..":
            if not parts:
                raise ValueError(f"unsafe path: {raw}")
            checked(root, Path(*parts))
            parts.pop()
        elif PureWindowsPath(part).drive:
            raise ValueError(f"unsafe path: {raw}")
        else:
            parts.append(part)
    return Path(*parts).as_posix()


def checked(root, name):
    path = root
    for part in Path(name).parts:
        if PureWindowsPath(part).drive:
            raise ValueError(f"unsafe path: {name}")
        path = path / part
        if linked(path):
            raise ValueError(f"symlink or junction: {path}")
        if path.parent.is_dir() and not path.exists():
            matches = [p for p in path.parent.iterdir() if p.name.casefold() == part.casefold()]
            if len(matches) > 1:
                raise ValueError(f"case collision: {name}")
            if matches:
                path = matches[0]
                if linked(path):
                    raise ValueError(f"symlink or junction: {path}")
    path = path.resolve()
    if not path.is_relative_to(root):
        raise ValueError(f"outside root: {name}")
    return path


def walk(path):
    if linked(path):
        yield path, True
    elif path.is_dir():
        if path.name.casefold() in CACHE:
            return
        for child in sorted(path.iterdir()):
            yield from walk(child)
    elif path.is_file() or not path.exists():
        yield path, False


def p4_names(root, text, prefix):
    if prefix:
        prefix = prefix.replace("\\", "/").rstrip("/") + "/"
        if not re.fullmatch(r"//[^/]+(?:/[^/]+)*/", prefix):
            raise ValueError("invalid --p4-depot-prefix")
    # A full describe may also contain a message and diff hunks.
    section = re.search(r"(?m)^Affected files \.\.\.\s*$", text)
    if section:
        text = text[section.end():]
    for line in text.splitlines():
        if section and not line.startswith("... //"):
            if line.strip():
                break
            continue
        name = re.sub(r"^\.\.\.\s+", "", line.strip())
        if not name:
            continue
        action = None
        revision = re.search(r"#\d+(?:\s+(?:-\s+)?(\S+).*)?$", name)
        if revision:
            action = revision.group(1)
            name = name[:revision.start()]
        name = name.strip('"').replace("\\", "/")
        depot = name.startswith("//")
        mapped = False
        error = (f"Cannot resolve {name} under {root}. Supply --p4-depot-prefix "
                 "or workspace-relative paths and verify the workspace files.")
        if depot:
            parts = name[2:].split("/")
            if len(parts) < 2 or any(part in ("", ".", "..") for part in parts):
                raise ValueError(f"unsafe depot path: {name}")
            if prefix:
                if not os.path.normcase(name).startswith(os.path.normcase(prefix)):
                    raise ValueError(error)
                name = name[len(prefix):]
                mapped = True
            else:
                name = "/".join(parts[1:])
        deleted = action in {"delete", "move/delete", "purge"}
        if (depot and not mapped) or (not deleted and (action or depot)):
            if not checked(root, relative(root, name)).is_file():
                raise ValueError(error)
        yield name, deleted


def disk_files(args, warnings):
    names = ((name, False) for name in (args.paths or ["."]))
    if args.p4_files:
        text = (sys.stdin.read() if args.p4_files == "-" else
                Path(args.p4_files).read_text(encoding="utf-8-sig"))
        names = p4_names(args.root, text, args.p4_depot_prefix)
    requested = {}
    for raw, deleted in names:
        name = relative(args.root, raw)
        previous = requested.setdefault(name.casefold(), name)
        if previous != name:
            raise ValueError(f"case collision: {previous} and {name}")
        path = checked(args.root, name)
        entries = [(path, False)] if deleted else walk(path)
        for file, is_link in entries:
            rel = file.relative_to(args.root).as_posix()
            if is_link:
                warnings.append(f"Skipped symlink or junction: {rel}")
                yield rel, None, None, True
                continue
            base = None
            if args.base_dir:
                old = checked(args.base_dir, rel)
                if old.is_file():
                    base = old.stat().st_size
                else:
                    warnings.append(f"Missing base file, assuming added: {rel}")
                    base = 0
            yield rel, file if not deleted and file.is_file() else None, base, False


def git_files(root, revision, warnings):
    def git(*args):
        result = subprocess.run(["git", "-c", "core.quotepath=false", *args],
                                cwd=root, capture_output=True)
        if result.returncode:
            raise RuntimeError(result.stderr.decode(errors="replace").strip() or "git failed")
        return result.stdout

    staged = revision == "--staged"
    if revision.startswith("-") and not staged:
        raise ValueError("invalid Git revision")
    snapshot = staged or ".." in revision
    refs = ["--cached"] if staged else [revision or "HEAD"]
    # Raw records supply both blob IDs, even for ranges and staged changes.
    records = git("diff", "--relative", "--raw", "-z", "--no-abbrev", "--no-renames",
                  "--no-ext-diff", *refs, "--", ".").split(b"\0")
    for header, raw in zip(records[::2], records[1::2]):
        old_mode, mode, old, new, status = header.split()
        name = relative(root, os.fsdecode(raw))
        if mode in (b"120000", b"160000") or old_mode == b":160000":
            warnings.append(f"Skipped link or submodule: {name}")
            yield name, None, None, True
            continue
        base = 0 if status == b"A" else int(git("cat-file", "-s", old.decode()))
        if status == b"D":
            data = None
        elif snapshot:
            with subprocess.Popen(["git", "cat-file", "blob", new.decode()],
                                  cwd=root, stdout=subprocess.PIPE) as proc:
                yield name, proc.stdout, base, False
                if proc.wait():
                    raise RuntimeError(f"Cannot read Git blob for {name}")
            continue
        else:
            data = checked(root, name)
        yield name, data, base, False
    if not snapshot:
        for raw in git("ls-files", "--others", "--exclude-standard", "-z", "--", ".").split(b"\0"):
            if raw:
                name = relative(root, os.fsdecode(raw))
                path = root / name
                if linked(path):
                    warnings.append(f"Skipped symlink or junction: {name}")
                    yield name, None, None, True
                else:
                    yield name, checked(root, name), 0, False


def matches(name, patterns):
    for pattern in patterns:
        pattern = pattern.casefold().replace("\\", "/")
        if fnmatchcase(name, pattern) or (pattern.startswith("**/") and fnmatchcase(name, pattern[3:])):
            return True
    return False


BOMS = (
    (codecs.BOM_UTF32_LE, "utf-32", "utf-32-le"),
    (codecs.BOM_UTF32_BE, "utf-32", "utf-32-be"),
    (codecs.BOM_UTF16_LE, "utf-16", "utf-16-le"),
    (codecs.BOM_UTF16_BE, "utf-16", "utf-16-be"),
    (codecs.BOM_UTF8, "utf-8-sig", "utf-8"),
)


def measure(stream, binary, skill):
    digest = hashlib.sha256()
    size = raw_lines = text_lines = 0
    raw_tail, text_tail = b"", ""
    header = []
    chunk = stream.read(65536)
    codec, encoding = next(((codec, label) for bom, codec, label in BOMS
                            if chunk.startswith(bom)), ("utf-8", "utf-8"))
    if binary or (codec == "utf-8" and b"\0" in chunk):
        encoding = "binary"
    decoder = codecs.getincrementaldecoder(codec)()
    while True:
        if chunk:
            size += len(chunk)
            digest.update(chunk)
            # Count CRLF once even when it crosses a chunk boundary.
            raw_lines += chunk.count(b"\r") + chunk.count(b"\n") - chunk.count(b"\r\n")
            raw_lines -= raw_tail == b"\r" and chunk.startswith(b"\n")
            raw_tail = chunk[-1:]
        if encoding not in ("binary", "non-utf8"):
            try:
                text = decoder.decode(chunk, final=not chunk)
            except UnicodeDecodeError:
                encoding = "non-utf8"
            else:
                if text:
                    if skill and text_lines < 50:
                        header.append(text)
                    text_lines += text.count("\r") + text.count("\n") - text.count("\r\n")
                    text_lines -= text_tail == "\r" and text.startswith("\n")
                    text_tail = text[-1:]
        if not chunk:
            break
        chunk = stream.read(65536)
    if encoding in ("binary", "non-utf8"):
        lines = raw_lines + (raw_tail not in b"\r\n")
    else:
        lines = text_lines + (text_tail not in "\r\n")
    return size, digest.hexdigest(), lines, encoding, "".join(header)


def skill_exposure(text):
    lines = text.splitlines()[:50]
    if lines and lines[0] == "---" and "---" in lines[1:]:
        for line in lines[1:lines.index("---", 1)]:
            if re.fullmatch(r"disable-model-invocation:\s*true\s*(?:#.*)?", line, re.I):
                return "explicit-only"
    return "discoverable"


def inventory(args, path, data, base, link, warnings):
    name = path.casefold()
    full = "/" + name
    leaf = name.split("/")[-1]
    ext = Path(leaf).suffix[1:]
    imported = "/references/upstream/" in full
    if imported:
        owner = "imported"
    elif leaf == "changelog.md" or "/docs/adr-" in full or "/docs/adr/" in full:
        owner = "historical"
    elif matches(name, args.product_glob) or name.startswith("skills/") or fnmatchcase(name, "plugins/*/skills/**"):
        owner = "product"
    elif "/reference/" in full or "/templates/" in full:
        owner = "template"
    else:
        owner = "governing"

    protected = (imported or "/_raw/" in full or leaf == "license" or leaf.startswith(("license.", "copying"))
                 or CACHE.intersection(name.split("/")) or matches(name, args.skip_glob))
    skill = leaf == "skill.md" and not protected
    if data is None:
        size, sha, lines, header = 0, None, 0, ""
        encoding = "binary" if link else "deleted"
    elif isinstance(data, Path):
        size = data.stat().st_size
        with data.open("rb") as stream:
            measured, sha, lines, encoding, header = measure(stream, ext in BINARY, skill)
        if measured != size:
            raise RuntimeError(f"File changed during scan: {path}")
    else:
        size, sha, lines, encoding, header = measure(data, ext in BINARY, skill)
    if encoding == "non-utf8":
        warnings.append(f"Non-UTF-8 text: {path}")

    injected = leaf in {"agents.md", "claude.md", ".cursorrules"} or full.endswith(
        "/.github/copilot-instructions.md")
    instruction = (injected or leaf == "skill.md" or "/.cursor/rules/" in full
                   or "/docs/agents/" in full or matches(leaf, ["glossary*.md", "context*.md"])
                   or matches(name, args.tier1_glob))
    if link:
        kind = LINK
    elif protected or leaf == "changelog.md" or encoding == "binary" or ext in BINARY:
        kind = SKIP
    elif instruction:
        kind = T1
    elif ext in SOURCE or leaf in {"makefile", "dockerfile"}:
        kind = CODE
    else:
        kind = T2

    exposure = "unknown"
    if kind == T1 and injected:
        exposure = "injected"
    elif kind == T1 and leaf == "skill.md":
        exposure = skill_exposure(header)
    elif kind in (T1, T2):
        exposure = "conditional"
    eligibility = "eligible"
    if protected or link or encoding == "binary":
        eligibility = "protected"
    elif owner in ("product", "historical"):
        eligibility = "owner-decision"
    return {
        "path": path, "classification": kind, "ownership": owner, "exposure": exposure,
        "modification_eligibility": eligibility, "bytes": size, "base_bytes": base,
        "delta_bytes": None if base is None else size - base,
        "lines": lines, "encoding": encoding,
        "sha256": sha,
    }


def report(args):
    warnings = []
    if args.git_diff is not None:
        mode = "git-diff"
        source = git_files(args.root, args.git_diff, warnings)
    else:
        mode = "p4-files" if args.p4_files else "paths"
        source = disk_files(args, warnings)
    rows = {}
    for name, data, base, link in source:
        key = name.casefold()
        if key in rows and rows[key]["path"] != name:
            raise ValueError(f"case collision: {rows[key]['path']} and {name}")
        rows[key] = inventory(args, name, data, base, link, warnings)
    files = sorted(rows.values(), key=lambda row: row["path"])
    counts = {kind: sum(row["classification"] == kind for row in files)
              for kind in (T1, T2, SKIP, CODE, LINK)}
    counts["deleted"] = sum(row["encoding"] == "deleted" for row in files)
    counts["eligible_count"] = counts[T1] + counts[T2]

    def total(field, kind=None):
        values = [row[field] for row in files if kind is None or row["classification"] == kind]
        return None if None in values else sum(values)

    totals = {field: total(field) for field in ("bytes", "base_bytes", "delta_bytes")}
    for tier, kind in (("tier1", T1), ("tier2", T2)):
        for field in ("bytes", "delta_bytes"):
            totals[f"{tier}_{field}"] = total(field, kind)
    return {
        "schema_version": 1, "root": str(args.root), "mode": mode,
        "preflight_action": "check" if counts["eligible_count"] else "skip",
        "counts": counts, "totals": totals, "warnings": warnings, "files": files,
    }


def markdown(result):
    lines = ["# Prose inventory", "", f"Preflight: {result['preflight_action']}", "",
             "| Path | Classification | Bytes | Delta |", "| --- | --- | ---: | ---: |"]
    for row in result["files"]:
        path = row["path"].replace("|", r"\|").replace("\n", " ")
        delta = row["delta_bytes"]
        change = "-" if delta is None else f"{delta:+d}"
        lines.append(f"| {path} | {row['classification']} | {row['bytes']} | {change} |")
    if result["warnings"]:
        lines.extend(["", "## Warnings", ""])
        lines.extend("- " + message for message in result["warnings"])
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--root", type=Path, required=True)
    inputs = parser.add_mutually_exclusive_group()
    inputs.add_argument("--paths", nargs="+")
    inputs.add_argument("--git-diff", nargs="?", const="")
    inputs.add_argument("--p4-files")
    parser.add_argument("--p4-depot-prefix")
    parser.add_argument("--base-dir", type=Path)
    for flag in ("skip", "tier1", "product"):
        parser.add_argument(f"--{flag}-glob", action="append", default=[])
    formats = parser.add_mutually_exclusive_group()
    formats.add_argument("--json", action="store_true")
    formats.add_argument("--markdown", action="store_true")
    parser.add_argument("--out", type=Path)
    argv = sys.argv[1:]
    for i in range(len(argv) - 1):
        if argv[i:i + 2] == ["--git-diff", "--staged"]:
            argv[i:i + 2] = ["--git-diff=--staged"]
            break
    args = parser.parse_args(argv)
    try:
        args.root = args.root.resolve()
        if not args.root.is_dir():
            parser.error("root must be a directory")
        if args.out and args.out.resolve().is_relative_to(args.root):
            parser.error("output must be outside root")
        if args.p4_files is not None and args.p4_files != "-" and not Path(args.p4_files).is_file():
            parser.error("missing Perforce list")
        if args.base_dir:
            if not args.p4_files or not args.base_dir.is_dir():
                parser.error("--base-dir needs --p4-files and an existing directory")
            args.base_dir = args.base_dir.resolve()
        result = report(args)
        output = markdown(result) if args.markdown else json.dumps(result, indent=2)
        if args.out:
            args.out.write_text(output + "\n", encoding="utf-8")
        else:
            print(output)
    except ValueError as exc:
        parser.error(str(exc))
    except (OSError, RuntimeError) as exc:
        parser.exit(1, f"scan failed: {exc}\n")


if __name__ == "__main__":
    main()
