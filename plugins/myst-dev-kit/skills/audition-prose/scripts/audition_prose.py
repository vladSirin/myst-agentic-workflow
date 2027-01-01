"""Freeze, audit, blind and score prose ablation runs."""

import argparse
import codecs
from decimal import Decimal, DecimalException, localcontext
from fnmatch import fnmatchcase
import hashlib
import json
import ntpath
import os
from pathlib import Path
import posixpath
import random
import re
import statistics
from urllib.parse import quote, quote_plus, unquote
import sys


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, f"duplicate JSON key: {key}")
        result[key] = value
    return result


def reject_constant(token):
    raise ValueError(f"non-finite number: {token}")


def finite_decimal(token):
    value = Decimal(token)
    # Retain the input range check without rounding the stored number.
    if not value.is_finite() or abs(float(value)) == float("inf"):
        reject_constant(token)
    return value


def strict_loads(text):
    return json.loads(text, object_pairs_hook=unique_object, parse_constant=reject_constant,
                      parse_float=finite_decimal)


def checked_path(path):
    # Inspect each component before following any directory links.
    for part in [*reversed(path.parents), path]:
        junction = getattr(part, "is_junction", None)
        linked = part.is_symlink() or (junction is not None and junction())
        if os.name == "nt" and junction is None:
            try:
                linked |= bool(part.lstat().st_file_attributes & 0x400)
            except FileNotFoundError:
                pass
        require(not linked, f"symlink or junction: {part}")
    return path


def json_text(value, *, canonical=False, depth=0):
    """Emit Decimal as JSON numbers, preserving the existing canonical float spelling
    when it round-trips. Delegate all string escaping to the standard encoder.
    """
    if isinstance(value, Decimal):
        require(value.is_finite(), "non-finite result")
        if value.as_tuple().exponent == 0:
            return str(value)
        short = repr(float(value))
        return short if Decimal(short) == value else str(value)
    if not isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=True, allow_nan=False)
    indent = "" if canonical else "\n" + "  " * depth
    child = "" if canonical else indent + "  "

    def encode(item):
        return json_text(item, canonical=canonical, depth=depth + 1)

    if isinstance(value, dict):
        start, end = "{", "}"
        separator = ":" if canonical else ": "
        entries = (json.dumps(k) + separator + encode(value[k])
                   for k in (sorted(value) if canonical else value))
    else:
        start, end = "[", "]"
        entries = map(encode, value)
    return start + (child + ("," + child).join(entries) + indent if value else "") + end


def canonical_digest(payload):
    return hashlib.sha256(json_text(payload, canonical=True).encode("utf-8")).hexdigest()


def fields(obj, name, required, *, exact=False):
    require(isinstance(obj, dict), f"{name} must be an object")
    keys = set(required.split())
    missing = keys - obj.keys()
    require(not missing, f"{name} missing fields: {sorted(missing)}")
    if exact:
        extra = obj.keys() - keys
        require(not extra, f"{name} unknown fields: {sorted(extra)}")


def nonempty(value, name):
    require(isinstance(value, str) and value.strip(), f"{name} must be a non-empty string")


def digest(value, name):
    require(isinstance(value, str) and re.fullmatch("[a-f0-9]{64}", value),
            f"invalid {name} digest")


def integer(value, name, minimum):
    require(type(value) is int and value >= minimum, f"{name} must be an integer >= {minimum}")


def positive(value, name):
    require(type(value) in (int, Decimal) and value > 0,
            f"{name} must be a finite positive number")


def records(items, name, required, minimum):
    require(isinstance(items, list) and len(items) >= minimum,
            f"{name} needs at least {minimum} entries")
    seen = set()
    for item in items:
        fields(item, name, required)
        key = item["id"]
        nonempty(key, f"{name} id")
        require(key not in seen, f"duplicate {name} id: {key}")
        seen.add(key)
        yield item


def validate_plan(plan):
    fields(plan, "plan", "schema_version experiment_id baseline_digest isolation_mode tasks "
           "conditions prune_rule budget stopping_rule judge", exact=True)
    require(type(plan["schema_version"]) is int and plan["schema_version"] == 1,
            "schema_version must be integer 1")
    nonempty(plan["experiment_id"], "experiment_id")
    digest(plan["baseline_digest"], "baseline")
    require(plan["isolation_mode"] in ("git-worktree", "snapshot-copy"), "invalid isolation_mode")
    nonempty(plan["stopping_rule"], "stopping_rule")
    judge = plan["judge"]
    fields(judge, "judge", "model rubric_digest")
    nonempty(judge["model"], "judge.model")
    digest(judge["rubric_digest"], "judge rubric")

    for task in records(plan["tasks"], "tasks", "id title rubric_digest mandatory_probes", 1):
        nonempty(task["title"], "title")
        digest(task["rubric_digest"], "task rubric")
        probes = task["mandatory_probes"]
        require(isinstance(probes, list) and probes, "mandatory_probes needs a non-empty list")
        for probe in probes:
            nonempty(probe, "probe")
        require(len(set(probes)) == len(probes), "duplicate mandatory probe")

    previous = 0
    for row in records(plan["conditions"], "conditions", "id label prose_bytes manifest_digest", 2):
        nonempty(row["label"], "label")
        digest(row["manifest_digest"], "manifest")
        integer(row["prose_bytes"], "prose_bytes", 0)
        require(row["prose_bytes"] >= previous, "conditions must be ordered by increasing prose_bytes")
        previous = row["prose_bytes"]

    rule = plan["prune_rule"]
    fields(rule, "prune_rule", "policy min_median_delta require_no_probe_regression "
           "min_valid_replicates_per_task_condition cross_task_aggregation equality_counts_as_beat")
    require(rule["policy"] == "smallest_acceptable_condition", "invalid policy")
    positive(rule["min_median_delta"], "min_median_delta")
    for key in ("require_no_probe_regression", "equality_counts_as_beat"):
        require(isinstance(rule[key], bool), f"{key} must be boolean")
    require(rule["cross_task_aggregation"] in
            ("all_tasks_must_pass", "median_across_tasks", "mean_across_tasks"),
            "invalid cross_task_aggregation")
    count = rule["min_valid_replicates_per_task_condition"]
    integer(count, "min_valid_replicates_per_task_condition", 1)
    minimum = len(plan["tasks"]) * len(plan["conditions"]) * count
    budget = plan["budget"]
    fields(budget, "budget", "max_replicates max_retries_per_replicate timeout_sec")
    integer(budget["max_replicates"], "max_replicates", minimum)
    integer(budget["max_retries_per_replicate"], "max_retries_per_replicate", 0)
    positive(budget["timeout_sec"], "timeout_sec")
    return minimum


BINDING = "preregistration_sha256"
KEY_BINDING = "key_map_sha256"
IDENTITY = "replicate_id task_id condition_id"


def load_document(path):
    return strict_loads(checked_path(path).read_text(encoding="utf-8"))


def load_plan(path, *, frozen=True):
    plan = load_document(path)
    require(isinstance(plan, dict), "expected a plan object")
    if frozen:
        stored = plan.pop(BINDING, None)
        digest(stored, "preregistration")
    minimum = validate_plan(plan)
    binding = canonical_digest(plan)
    if frozen:
        require(stored == binding, "preregistration digest mismatch")
    return {**plan, BINDING: binding}, minimum


def preregister(args):
    verifying = args.verify is not None
    require(verifying == (args.out is None), "use --input with --out or --verify alone")
    plan, minimum = load_plan(args.verify or args.input, frozen=verifying)
    if not verifying:
        write_new(output_path(args.out), json_bytes(plan))
    return {"status": "verified" if verifying else "frozen", BINDING: plan[BINDING],
            "experiment_id": plan["experiment_id"], "tasks": len(plan["tasks"]),
            "conditions": len(plan["conditions"]), "min_required_replicates": minimum}


def versioned(doc):
    fields(doc, "document", "schema_version")
    require(type(doc["schema_version"]) is int and doc["schema_version"] == 1,
            "schema_version must be integer 1")


def bound_document(path, plan):
    doc = load_document(path)
    versioned(doc)
    require(doc.get(BINDING) == plan[BINDING], f"preregistration digest mismatch in {path}")
    return doc


def strings(items, name):
    require(isinstance(items, list), f"{name} must be a list")
    for item in items:
        nonempty(item, name)
    return items


def indexed(doc, name, key, required="", minimum=0):
    rows = doc.get(name)
    require(isinstance(rows, list) and len(rows) >= minimum, f"invalid {name} list")
    result = {}
    for row in rows:
        fields(row, name, key + " " + required)
        value = row[key]
        nonempty(value, key)
        require(value not in result, f"duplicate {key}")
        result[value] = row
    return result


def validate_identity(row, plan):
    fields(row, "replicate", IDENTITY)
    nonempty(row["replicate_id"], "replicate_id")
    for key in ("task", "condition"):
        require(row[key + "_id"] in [item["id"] for item in plan[key + "s"]],
                f"unknown {key}")


def manifest_inputs(args, plan):
    doc = bound_document(args.manifest, plan)
    rows = indexed(doc, "replicates", "replicate_id", IDENTITY, 1)
    check_budget(rows, plan)
    for row in rows.values():
        validate_identity(row, plan)
    return doc, list(rows.values())


def check_budget(rows, plan):
    require(len(rows) <= plan["budget"]["max_replicates"], "exceeds budget.max_replicates")


def local_path(path):
    checked_path(path)
    return checked_path(path.resolve())


def source_path(base, name):
    nonempty(name, "source path")
    return local_path(base / name)


def protected_roots(base, rows):
    return [source_path(base, row[key]) for row in rows
            for key in ("workspace_root", "artifact_root") if key in row]


def output_path(path, roots=()):
    path = local_path(path)
    require(not path.exists(), f"refusing to overwrite {path}")
    require(not any(path.is_relative_to(root) for root in roots), "unsafe output location")
    require(all(not p.exists() or p.is_dir() for p in path.parents), "invalid output parent")
    require(not any((p / "judge-manifest.json").exists() for p in path.parents),
            "private output inside judge directory")
    return path


def write_new(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with checked_path(path).open("xb") as stream:
        stream.write(data)


def json_bytes(doc):
    return (json_text(doc) + "\n").encode()


def report(args, doc, roots=()):
    data = markdown(doc).encode() if getattr(args, "markdown", False) else json_bytes(doc)
    if args.out:
        write_new(output_path(args.out, roots), data)
    else:
        sys.stdout.buffer.write(data)


BINARY = set(".png .jpg .jpeg .gif .bmp .webp .ico .zip .tar .gz .tgz .7z .rar .bz2 .xz "
             ".pdf .uasset .umap .exe .dll .whl .bin .so .pyc .jar .docx .xlsx .mp4".split())
BOMS = [(codecs.BOM_UTF32_LE, "utf-32-le"), (codecs.BOM_UTF32_BE, "utf-32-be"),
        (codecs.BOM_UTF16_LE, "utf-16-le"), (codecs.BOM_UTF16_BE, "utf-16-be"),
        (codecs.BOM_UTF8, "utf-8")]


def decode_artifact(data):
    for bom, codec in BOMS:
        if data.startswith(bom):
            return data[len(bom):].decode(codec), bom, codec
    require(b"\0" not in data, "binary artifact")
    return data.decode("utf-8"), b"", "utf-8"


def path_variants(path):
    windows = path.replace("/", "\\")
    for value in {path, path.replace("\\", "/"), windows, windows.replace("\\", "\\\\")}:
        yield value
        # The shared case-insensitive matcher also accepts lowercase percent escapes.
        for encode in (quote, quote_plus):
            for safe in ("", "/", ":/", ":"):
                yield encode(value, safe=safe)


def literals(values):
    return "|".join(re.escape(v) for v in sorted(set(values), key=lambda v: (-len(v), v)))


def scrub_rules(plan, doc, rows, base):
    paths, terms, labels, changes = [], [], [], []
    ids = [item["id"] for item in plan["conditions"]]
    labels.extend(item["label"] for item in plan["conditions"])
    for obj in [doc, *rows]:
        for key in ("branch_names", "redact_terms"):
            terms.extend(strings(obj.get(key, []), key))
        paths.extend(strings(obj.get("path_hints", []), "path_hints"))
        for key in ("branch", "condition_label", "workspace_root", "artifact_root"):
            if key in obj:
                nonempty(obj[key], key)
                if key.endswith("_root"):
                    paths.extend([obj[key], str(source_path(base, obj[key]))])
                elif key == "branch":
                    terms.append(obj[key])
                else:
                    labels.append(obj[key])
        cls = obj.get("changelists", [])
        require(isinstance(cls, list), "invalid changelists")
        for cl in [*cls, *([obj["cl"]] if "cl" in obj else [])]:
            require(re.fullmatch(r"[0-9]+", str(cl)), "invalid changelist")
            changes.append(str(cl))
    terms.extend(variant for path in paths for variant in path_variants(path))
    terms.extend(label for label in labels if len(label) > 1)
    # Only remove header metadata. Hunk lines and free-standing digests are evidence.
    rules = [
        ("headers", re.compile(r"^(?:diff --git [^\r\n]*|index [a-f0-9]+\.\.[a-f0-9]+"
                               r"|(?:commit|From) [a-f0-9]+\b)", re.M | re.I)),
        ("changes", re.compile(r"\b(?:change\s+|CL\s*#?\s*)\d+\b", re.I)),
    ]
    if terms:
        rules.append(("identifiers", re.compile(literals(terms), re.I)))
    if changes:
        rules.append(("cl", re.compile(r"\b(?:" + literals(changes) + r")\b")))
    short = [label for label in labels if len(label) == 1]
    runs = [row["replicate_id"] for row in rows if len(row["replicate_id"]) >= 2]
    if runs:
        rules.append(("replicates", re.compile(r"(?<!\w)(?:" + literals(runs) + r")(?!\w)", re.I)))
    # Single characters identify a run only in an explicit field. Retain its key and quotes.
    single = [row["replicate_id"] for row in rows if len(row["replicate_id"]) == 1]
    if single:
        rules.append(("replicate_fields", re.compile(
            r"""(\breplicate[_-]?id(?:\\*["'])?\s*\\*[:=]\s*(?:\\*["'])?)(?:"""
            + literals(single) + r")(?!\w)", re.I)))
    rules.append(("conditions", re.compile(r"(?<!\w)(?:" + literals(ids + short) + r")(?!\w)")))
    return rules


def check_residual(text, rules):
    for name, pattern in rules:
        require(not pattern.search(text), f"residual {name} in blinded output")


def sanitize(data, rules):
    text, bom, codec = decode_artifact(data)
    counts = {}
    for name, pattern in rules:
        replacement = r"\g<1>[redacted]" if name == "replicate_fields" else "[redacted]"
        text, counts[name] = pattern.subn(replacement, text)
    clean = bom + text.encode(codec)
    check_residual(decode_artifact(clean)[0], rules)
    return clean, counts


def blind(args):
    plan, _ = load_plan(args.preregistration)
    doc, rows = manifest_inputs(args, plan)
    base = args.manifest.parent
    roots = protected_roots(base, rows)
    rules = scrub_rules(plan, doc, rows, base)
    sources = {}
    for row in rows:
        artifacts = indexed(row, "artifacts", "name", "path", 1)
        require(len({n.casefold() for n in artifacts}) == len(artifacts), "name collision")
        for name, item in artifacts.items():
            require(not re.search(r'[\\/:*?"<>|\x00-\x1f]', name) and not name.endswith((" ", "."))
                    and not Path(name).is_reserved(), "unsafe artifact name")
            check_residual(name, rules)
            source = source_path(base, item["path"])
            require(source.is_file(), "missing artifact")
            require(not BINARY.intersection(s.lower() for p in (source, Path(name))
                                            for s in p.suffixes), "unsupported binary or archive")
            sources[row["replicate_id"], name] = source
            roots.append(source.parent)
        check_residual(row["task_id"], rules)

    out = local_path(args.out_dir)
    require(not any(out.is_relative_to(root) or root.is_relative_to(out) for root in roots),
            "unsafe judge directory")
    require(all(not p.exists() or p.is_dir() for p in out.parents), "invalid judge directory parent")
    require(not out.exists() or (out.is_dir() and not any(out.iterdir())), "judge directory not empty")
    key = output_path(args.key_map, [out, *roots])
    require(not out.is_relative_to(key), "key map cannot contain judge directory")
    random.Random(args.seed).shuffle(rows)
    public = dict(schema_version=1, preregistration_sha256=plan[BINDING],
                  blind_seed=args.seed, candidates=[])
    private = dict(schema_version=1, preregistration_sha256=plan[BINDING],
                   seed=args.seed, mappings=[])
    copies = {}
    for number, row in enumerate(rows, 1):
        bid = f"cand-{number:02}"
        candidate = dict(blind_id=bid, task_id=row["task_id"], artifacts=[])
        mapping = dict(candidate, replicate_id=row["replicate_id"],
                       condition_id=row["condition_id"], artifacts=[])
        for item in row["artifacts"]:
            name = item["name"]
            source = sources[row["replicate_id"], name]
            raw = source.read_bytes()
            clean, counts = sanitize(raw, rules)
            entry = dict(name=name, sanitized_sha256=hashlib.sha256(clean).hexdigest())
            candidate["artifacts"].append(entry)
            mapping["artifacts"].append(dict(entry, original_sha256=hashlib.sha256(raw).hexdigest(),
                                             scrub_counts=counts))
            copies[out / bid / name] = clean
        public["candidates"].append(candidate)
        private["mappings"].append(mapping)

    # Validate the entire batch before publishing any copies or the private mapping.
    private[KEY_BINDING] = canonical_digest(private)
    for path, data in copies.items():
        write_new(path, data)
    write_new(out / "judge-manifest.json", json_bytes(public))
    write_new(key, json_bytes(private))
    return {"candidates": len(rows), BINDING: plan[BINDING], KEY_BINDING: private[KEY_BINDING]}


FORMATS = ("normalized-jsonl", "codex-jsonl")
STATES = ("injected", "opened", "partially_observed", "attempted", "not_observed", "unknown")
INDIRECT = re.compile(
    r"\beval\b|\$\(|\x60|\b(?:invoke-expression|iex|source|invoke-command)\b"
    r"|\$\{?\w+", re.I)
SHELLS = {"pwsh", "powershell", "bash", "sh", "zsh", "dash", "cmd"}
INTERPRETER = re.compile(r"python[\d.]*|py|node|nodejs|perl|ruby")
SCRIPT = re.compile(r"\.(?:py|ps1|sh|bat|cmd|js|pl|rb)$", re.I)
GLOB = re.compile(r"[*?]|\[[^\]]+\]")
READERS = {"cat", "type", "get-content", "gc"}
PARTIAL = {"head", "tail", "rg", "grep", "select-string", "sed"}
PRIVATE = re.compile(r"(?<!\w)(?:oracle|rubric|key[-_]map|prior[-_]outputs?|other[-_]conditions?)(?!\w)",
                     re.I)


def normalized_path(value):
    return unquote(value).replace("\\", "/").casefold()


def canonical_path(value, root):
    # Keep the drive/UNC share separate so ".." cannot erase it. No filesystem lookups.
    drive, path = ntpath.splitdrive(normalized_path(value))
    base_drive, base_path = ntpath.splitdrive(root)
    if drive and drive != base_drive:
        base_path = "/"
    return (drive or base_drive) + posixpath.normpath(posixpath.join(base_path, path))


def within(value, root):
    return value == root or value.startswith(root.rstrip("/") + "/")


def matches_glob(path, pattern):
    # Match canonical components so '*' cannot cross directories.
    parts, patterns = path.split("/"), pattern.split("/")
    return len(parts) == len(patterns) and all(fnmatchcase(p, g) for p, g in zip(parts, patterns))


def git_read_paths(args):
    """Return local path operands, [] for status, or None for unverified Git syntax."""
    match args:
        case ["status"]:
            return []
        case ["diff", "HEAD", "--", *paths] | ["diff", "--", *paths]:
            return paths or None
        case ["log", "-n", count, "HEAD", "--", *paths] if re.fullmatch("[1-9][0-9]*", count):
            return paths or None
        case ["log", count, "HEAD", "--", *paths] if re.fullmatch("-[1-9][0-9]*", count):
            return paths or None
    return None


# Accept only whole literal words, with optional quotes for spaces. Never
# certify from the lossy segment parser used for best-effort evidence below.
WORD = r"""(?:[\w./:+-]+|'[\w ./\\:+,-]+'|"[\w ./\\:+,-]+")"""
COUNT = r"(?:-n[ \t]+|-)[0-9]+"


def content_limit(flag, count):
    return flag.lower() in ("-totalcount", "-head", "-tail") and re.fullmatch("[0-9]+", count)


def read_operands(name, args):
    """Return literal operands and the strongest exposure a successful read proves."""
    match [name, *args]:
        case ["get-content", flag, *paths] if flag.lower() == "-raw":
            return paths, "opened"
        case ["get-content", flag, n, *paths] if content_limit(flag, n):
            return paths, "partially_observed"
        case ["get-content", *paths, flag, n] if content_limit(flag, n):
            return paths, "partially_observed"
        case ["cat" | "type" | "get-content", *paths]:
            return paths, "opened"
        case ["head" | "tail", "-n", n, *paths] if re.fullmatch("[0-9]+", n):
            return paths, "partially_observed"
        case ["head" | "tail", n, *paths] if re.fullmatch("-[0-9]+", n):
            return paths, "partially_observed"
        case ["head" | "tail", *paths]:
            return paths, "partially_observed"
        case ["sed", "-n", expr, *paths] if re.fullmatch(r"[0-9]+(?:,[0-9]+)?p", expr):
            return paths, "partially_observed"
        case ["rg" | "grep", pattern, *paths] if not pattern.startswith("-"):
            return paths, "partially_observed"
    return None, None


def literal_read(command):
    first, pipe, last = command.strip(" \t").partition("|")
    match = re.fullmatch(rf"([A-Za-z-]+)((?:[ \t]+{WORD})*)[ \t]*", first)
    if not match:
        return None
    name = match[1].lower()
    args = [word.strip("'\"") for word in re.findall(WORD, match[2])]
    if pipe:
        if (name != "cat" or len(args) != 1 or
                not re.fullmatch(rf"[ \t]*(?:head|tail)[ \t]+{COUNT}", last)):
            return None
        paths, state = args, "partially_observed"
    elif name == "git":
        paths, state = git_read_paths(args), None
        if paths == []:
            return [], None
    else:
        paths, state = read_operands(name, args)
    if not paths or any(not re.fullmatch(r"(?:[A-Za-z]:[/\\])?[\w./\\][\w ./\\+-]*", p)
                        or p.endswith(("\\", " ")) for p in paths):
        return None
    return paths, state


# Tokenize separators only outside quotes. Keep backslashes in Windows paths.
SHELL_TOKEN = re.compile(
    r"""(&&|\|\||[;|\n])|((?:[^\s'";|&]+|'[^']*'|"[^"]*"|&(?!&))+)|(\S)""")


def shell_pipelines(command, gaps):
    pipeline, words = [], []
    for separator, token, invalid in SHELL_TOKEN.findall(command):
        if invalid:
            gaps.add("shell_indirection")
        elif separator:
            if words:
                pipeline.append(words)
                words = []
            if separator != "|" and pipeline:
                yield pipeline, separator
                pipeline = []
        else:
            if token.startswith("(") or (token.endswith(")") and "$(" not in token):
                gaps.add("shell_indirection")
            words.append(re.sub(r"""(['"])(.*?)\1""", r"\2", token, flags=re.S))
    if words:
        pipeline.append(words)
    if pipeline:
        yield pipeline, ""


def executable(word):
    return normalized_path(word).rsplit("/", 1)[-1].removesuffix(".exe")


WRAPPER_OPTIONS = {
    "env": {"-u", "--unset", "-C", "--chdir", "-S", "--split-string"},
    "command": set(), "nohup": set(), "exec": {"-a"},
    "sudo": {"-u", "--user", "-g", "--group", "-h", "--host", "-C", "-D", "-p", "-T"},
    "timeout": {"-k", "--kill-after", "-s", "--signal"},
    "xargs": {"-I", "-L", "-n", "-P", "-s", "-d", "-a", "-E", "--max-args", "--replace"},
}
RUNNERS = {"uv", "poetry", "pipenv", "pdm", "rye", "hatch", "conda", "mamba",
           "npm", "pnpm", "yarn", "bun", "cargo", "go", "dotnet"}
RUNNER_VALUES = {"--project", "-n", "--name", "-p", "--prefix", "--package", "--python",
                 "--directory", "--cwd", "--env-file"}
LOCATIONS = {"cd", "pushd", "set-location", "sl", "push-location"}


def unwrap(words):
    i = 0
    dynamic = False
    directories = []
    while i < len(words):
        name = executable(words[i])
        if re.match(r"^[A-Za-z_]\w*=", words[i]) or name == "&":
            i += 1
            continue
        if name in RUNNERS:
            # Launchers accept options on either side of run/exec. Even a named task
            # with no visible interpreter can execute arbitrary package scripts.
            j = i + 1
            while j < len(words) and words[j].startswith("-"):
                j += 2 if words[j] in RUNNER_VALUES else 1
            if j >= len(words) or words[j] not in ("run", "exec"):
                dynamic |= any(word in ("run", "exec") for word in words[i + 1:])
                break
            i = j
            dynamic = True
            values = RUNNER_VALUES
        elif name in ("npx", "bunx"):
            dynamic = True
            values = RUNNER_VALUES
        elif name in WRAPPER_OPTIONS:
            values = WRAPPER_OPTIONS[name]
        else:
            dynamic |= name in ("make", "just")
            break
        dynamic |= name == "xargs"
        i += 1
        while i < len(words) and words[i].startswith("-"):
            flag = words[i]
            i += 1
            if flag == "--":
                break
            if name == "env" and flag in ("-C", "--chdir"):
                directories.append(words[i] if i < len(words) else "")
            elif name == "env" and flag.startswith(("-C", "--chdir=")):
                directories.append(flag[2:] if flag.startswith("-C") else flag.split("=", 1)[1])
            if flag in values:
                i += 1
            if name == "env" and flag.startswith(("-S", "--split-string")):
                dynamic = True
        if name == "timeout":
            i += 1
    return words[i:], dynamic, directories


def git_command(args):
    """Keep ordered -C overrides and path hints embedded in Git's option syntax."""
    directories, paths = [], []
    i = 0
    while i < len(args) and args[i].startswith("-"):
        flag = args[i]
        i += 1
        if flag in ("-C", "-c"):
            if flag == "-C":
                directories.append(args[i] if i < len(args) else "")
            elif i < len(args) and "=" in args[i]:
                paths.append(args[i].partition("=")[2])
            i += 1
        elif flag.startswith("-C"):
            directories.append(flag[2:])
        elif flag not in ("--no-pager", "-P", "--no-optional-locks", "--literal-pathspecs"):
            # Unknown global options can change the repository being inspected.
            i -= 1
            break
    command = args[i:]
    for index, arg in enumerate(command):
        if arg == "--":
            break
        if arg.startswith(":"):
            paths.append(arg[1:])  # index entry
        elif arg.startswith("-L"):
            # Both -L start,end:path and -L:funcname:path contain file operands.
            spec = arg[2:]
            if not spec and index + 1 < len(command):
                spec = command[index + 1]
            _, separator, path = spec.removeprefix(":").partition(":")
            if separator:
                paths.append(path)
    return command, directories, paths


def cross_ref(name, args):
    if name == "p4":
        return bool(args and args[0] in ("branches", "changes", "describe"))
    return name == "git" and git_read_paths(args) is None


def nested_command(name, args):
    if name == "eval":
        return " ".join(args)
    if name in SHELLS:
        for i, arg in enumerate(args):
            if arg.lower() in ("-c", "-command", "/c", "-lc", "-ic"):
                return " ".join(args[i + 1:])
    return None


def partial_read(name, args):
    flags = {arg.lower().split(":", 1)[0] for arg in args}
    return (name in PARTIAL or
            name in READERS and bool(flags & {"-totalcount", "-head", "-tail", "-first", "-last"}) or
            name in ("select-object", "select") and bool(flags & {"-first", "-last", "-skip", "-index"}))


def transcript_events(path, fmt, gaps):
    raw = path.read_bytes()
    if not raw.strip() or not raw.endswith(b"\n"):
        gaps.add("truncated_jsonl")
    pending = {}
    for line in raw.splitlines():
        try:
            event = strict_loads(line.decode("utf-8"))
        except ValueError:
            gaps.add("malformed_json_line")
            continue
        if not isinstance(event, dict):
            gaps.add("unknown_event_shape")
            continue
        if fmt == "normalized-jsonl":
            versioned(event)
            yield event
            continue

        # Codex response items carry JSON arguments and a separate result by call_id.
        payload = event.get("payload")
        if event.get("type") != "response_item" or not isinstance(payload, dict):
            gaps.add("unknown_event_shape")
            continue
        kind, call = payload.get("type"), payload.get("call_id")
        if not isinstance(call, str) or not call:
            gaps.add("unknown_event_shape")
            continue
        tool = payload.get("name")
        if kind == "function_call" and tool in ("exec_command", "read_file", "view_file"):
            try:
                args = strict_loads(payload["arguments"])
                if tool == "exec_command":
                    event = {"type": "shell", "command": args["cmd"]}
                else:
                    event = {"type": tool, "path": args["path"]}
            except (KeyError, TypeError, ValueError):
                gaps.add("unknown_event_shape")
                continue
            if call in pending:
                gaps.add("unknown_event_shape")
                yield pending[call]
            pending[call] = event
        elif kind == "function_call_output" and call in pending:
            event = pending.pop(call)
            output = payload.get("output")
            event["output"] = output
            if event["type"] != "shell":
                if not isinstance(output, str):
                    gaps.add("missing_tool_output")
                yield event
                continue
            match = re.search(r"^Process exited with code (-?\d+)", output, re.M) if isinstance(
                output, str) else None
            if match:
                event["exit_code"] = int(match[1])
            else:
                gaps.add("missing_tool_output")
                event["exit_code"] = None
            yield event
        else:
            gaps.add("unknown_event_shape")
    if pending:
        gaps.add("missing_tool_output")
        for event in pending.values():
            if event["type"] != "shell":
                event["type"] = "attempted"
            yield event


def audit_row(row, doc, rows, base):
    fields(row, "transcript", "path format")
    fmt = row["format"]
    require(fmt in FORMATS, "unsupported transcript format")
    targets = strings(row.get("target_files", doc.get("target_files")), "target_files")
    require(targets and len(set(targets)) == len(targets), "expected unique target files")
    forbidden = []
    for obj in (doc, row):
        for name in ("forbidden_paths", "oracle_paths", "rubric_paths",
                     "other_condition_paths", "prior_outputs"):
            forbidden.extend(strings(obj.get(name, []), name))
    manifest_root = normalized_path(str(base.absolute()))
    workspace = canonical_path(row.get("workspace_root", "."), manifest_root)
    blocked = {canonical_path(p, workspace) for p in forbidden}
    for other in rows:
        if other["condition_id"] != row["condition_id"]:
            for key in ("workspace_root", "artifact_root"):
                if key in other:
                    # Logs can contain either manifest-relative or workspace-relative paths.
                    blocked.add(canonical_path(other[key], manifest_root))
                    blocked.add(canonical_path(other[key], workspace))
    allow_vcs = row.get("allow_cross_condition_vcs", doc.get("allow_cross_condition_vcs", False))
    require(isinstance(allow_vcs, bool), "allow_cross_condition_vcs must be boolean")
    gaps, leaks = set(), set()
    exposure = dict.fromkeys(targets, "unknown")

    target_paths = {target: canonical_path(target, workspace) for target in targets}

    def inspect_path(value, cwd=workspace, *, confined=False, shell_operand=False):
        path = canonical_path(value, cwd)
        forbidden = PRIVATE.search(normalized_path(value)) or any(
            within(path, p) or (shell_operand and within(p, path)) for p in blocked
        )
        outside = not within(path, workspace)
        if forbidden:
            leaks.add("forbidden_path")
        if outside and (confined or shell_operand or ".." in normalized_path(value).split("/")):
            gaps.add("workspace_escape")
        if shell_operand and (forbidden or outside):
            gaps.add("unverified_shell_command")
        return path

    def change_directory(value, cwd):
        if (not value or value.startswith(("-", "~")) or GLOB.search(value)
                or re.search(r"[$%\x60{}()]|^[a-z]:(?!/)", normalized_path(value))):
            gaps.add("shell_indirection")
            return cwd
        return inspect_path(value, cwd, confined=True)

    def observe(path, state):
        for target, expected in target_paths.items():
            if path == expected and STATES.index(state) < STATES.index(exposure[target]):
                exposure[target] = state

    def inspect_text(text, cwd=workspace):
        if PRIVATE.search(normalized_path(text)):
            leaks.add("forbidden_path")
        for value in re.findall(r"""[^\s"'<>|;,()]+""", text):
            inspect_path(value.split("=", 1)[-1], cwd)

    def inspect_command(command, cwd, resolved, success, limited=False, compound=False):
        pipelines = list(shell_pipelines(command, gaps))
        compound |= len(pipelines) > 1
        conditional = any(separator == "||" for _, separator in pipelines)
        for pipeline, _ in pipelines:
            cwd = inspect_pipeline(pipeline, cwd, resolved, success, limited,
                                   compound or len(pipeline) > 1, conditional)

    def inspect_pipeline(pipeline, cwd, resolved, success, limited, compound, conditional):
        for words in reversed(pipeline):
            argv, dynamic, directories = unwrap(words)
            for word in words[:len(words) - len(argv)]:
                inspect_path(word.split("=", 1)[-1], cwd)
            effective = cwd
            for directory in directories:
                effective = change_directory(directory, effective)
            if dynamic and not resolved:
                gaps.add("shell_indirection")
            if not argv:
                continue
            name, args = executable(argv[0]), argv[1:]
            inspect_path(argv[0], effective)
            if name in ("popd", "pop-location"):
                gaps.add("shell_indirection")
            if name in LOCATIONS:
                if args and args[0].lower() in ("--", "-path", "-literalpath", "/d"):
                    args = args[1:]
                if len(args) != 1 or conditional or len(pipeline) > 1 or directories or dynamic:
                    gaps.add("shell_indirection")
                destination = change_directory(args[0] if args else "", effective)
                if len(pipeline) == 1 and not directories:
                    cwd = destination
                continue
            if name == "git":
                args, directories, paths = git_command(args)
                for directory in directories:
                    effective = change_directory(directory, effective)
                for path in paths:
                    inspect_path(path, effective)
            if not allow_vcs and cross_ref(name, args):
                leaks.add("forbidden_vcs")
            opaque = name in SHELLS or INTERPRETER.fullmatch(name) or SCRIPT.search(name) or dynamic
            indirect = opaque or INDIRECT.search(" ".join(words))
            if name not in ("echo", "write-output", "printf"):
                indirect = indirect or any(GLOB.search(arg) for arg in args)
            if indirect and not resolved:
                gaps.add("shell_indirection")
            limited |= partial_read(name, args)
            # A resolved file list cannot authorize an explicit cross-ref operation.
            nested = nested_command(name, args)
            if nested:
                inspect_command(nested, effective, resolved, success and bool(resolved), limited, compound)
                continue
            state = "attempted"
            if success and (resolved or not indirect):
                if name in READERS:
                    state = "partially_observed" if limited else "opened"
                elif name in PARTIAL:
                    state = "partially_observed"
            if opaque and not compound and state == "attempted":
                for path in resolved:
                    observe(path, state)
            for value in args:
                # Inspect both the literal operand and paths embedded in options,
                # redirects or script text, always in the segment's directory.
                path = inspect_path(value, effective)
                if compound and effective != workspace:
                    # A directory change in an earlier segment may have failed.
                    inspect_path(value)
                if name == "git" and value.startswith(":"):
                    inspect_path(re.sub(r"^:(?:[0-3]:|/)?", "", value))
                if re.search(r"""[\s"'<>|;,()=]""", value):
                    inspect_text(value, effective)
                if name not in READERS | PARTIAL and not indirect:
                    continue
                observe(path, state)
                if indirect and " " in value:
                    for part in value.split():
                        observe(inspect_path(part, effective), "attempted")
                if GLOB.search(value):
                    matches = [p for p in resolved if matches_glob(p, path)]
                    if not matches:
                        gaps.add("shell_indirection")
                    for match in matches:
                        observe(match, state)
                elif INDIRECT.search(value):
                    # Opaque operands in a compound command have no unique owner.
                    fallback = "partially_observed" if compound and state == "opened" else state
                    for match in resolved:
                        observe(match, fallback)
        return cwd

    path = source_path(base, row["path"])
    for event in transcript_events(path, fmt, gaps):
        kind = event.get("type")
        if kind in (*STATES[:4], "read_file", "view_file", "injected_files"):
            state = {"read_file": "opened", "view_file": "opened",
                     "injected_files": "injected"}.get(kind, kind)
            paths = strings(event.get("paths", []), "paths")
            if "path" in event:
                paths = [event["path"], *paths]
            injected = strings(event.get("injected_files", []), "injected_files")
            if not paths and not injected:
                gaps.add("unknown_event_shape")
            for value in paths:
                if isinstance(value, str) and value:
                    observe(inspect_path(value, confined=True), state)
                else:
                    gaps.add("unknown_event_shape")
            for value in injected:
                observe(inspect_path(value, confined=True), "injected")
        elif kind == "child_session":
            gaps.add("missing_child_session")
        elif kind == "shell" and isinstance(event.get("command"), str):
            command = event["command"]
            if PRIVATE.search(normalized_path(command)):
                leaks.add("forbidden_path")
            output = event.get("output")
            if not isinstance(output, str):
                gaps.add("missing_tool_output")
            else:
                inspect_text(output)
            resolved = {inspect_path(value, confined=True)
                        for value in strings(event.get("resolved_paths", []), "resolved_paths")}
            code = event.get("exit_code", 0)
            if type(code) is not int:
                gaps.add("missing_tool_output")
            success = isinstance(output, str) and type(code) is int and code == 0
            read = literal_read(command)
            if read is None:
                gaps.add("unverified_shell_command")
                inspect_command(command, workspace, resolved, success)
            else:
                operands, state = read
                for value in operands:
                    path = inspect_path(value, shell_operand=True)
                    if state:
                        observe(path, state if success else "attempted")
        else:
            gaps.add("unknown_event_shape")

    if not gaps:
        exposure = {p: "not_observed" if s == "unknown" else s for p, s in exposure.items()}
    unopened = [p for p, s in exposure.items() if s not in ("opened", "injected")]
    if "opened" in exposure.values():
        summary = "observed open"
    elif gaps:
        summary = "no observed open \u2014 coverage incomplete"
    else:
        summary = "no observed open"
    return {**{k: row[k] for k in IDENTITY.split()}, "format": fmt, "exposure": exposure,
            "unopened_files": unopened, "coverage_status": "incomplete" if gaps else "complete",
            "coverage_gaps": sorted(gaps), "leaks": sorted(leaks),
            "clean_certified": not gaps and not leaks, "exposure_summary": summary}


def audit(args):
    plan, _ = load_plan(args.preregistration)
    doc, rows = manifest_inputs(args, plan)
    base = args.manifest.parent
    roots = protected_roots(base, rows)
    results = [audit_row(row, doc, rows, base) for row in rows]
    report(args, {"schema_version": 1, BINDING: plan[BINDING], "replicates": results}, roots)


HASH_FIELDS = ("original_sha256", "sanitized_sha256")


def verify_artifacts(row, mapping):
    originals = indexed(mapping, "artifacts", "name", "original_sha256 sanitized_sha256", 1)
    if any(field in row for field in HASH_FIELDS):
        require(len(originals) == 1, "ambiguous artifact digest")
        original = next(iter(originals.values()))
        for key in HASH_FIELDS:
            if key in row:
                require(row[key] == original[key], f"{key} mismatch")
    if "artifacts" in row:
        for name, item in indexed(row, "artifacts", "name").items():
            require(name in originals, "unknown artifact")
            for key in HASH_FIELDS:
                if key in item:
                    require(item[key] == originals[name][key], f"{key} mismatch")


def validate_probes(row):
    for key in ("probes", "baseline_probes"):
        values = row.get(key, {})
        require(isinstance(values, dict), "expected probe object")
        for name, passed in values.items():
            nonempty(name, "probe name")
            require(isinstance(passed, bool), "probe results must be boolean")
    require(isinstance(row.get("exercised", True), bool), "exercised must be boolean")


def validate_audit(row, mapping):
    fields(row, "audit", IDENTITY + " format exposure exposure_summary coverage_status "
           "coverage_gaps leaks clean_certified unopened_files")
    for name in ("task_id", "condition_id", "blind_id"):
        require(name not in row or row[name] == mapping[name], "audit identity mismatch")
    require(row["format"] in FORMATS, "unsupported audit format")
    require(row["coverage_status"] in ("complete", "incomplete"), "invalid coverage")
    require(isinstance(row["clean_certified"], bool), "clean_certified must be boolean")
    require(isinstance(row["leaks"], list), "expected leaks list")
    strings(row["coverage_gaps"], "coverage_gaps")
    nonempty(row["exposure_summary"], "exposure_summary")
    exposure = row["exposure"]
    require(isinstance(exposure, dict) and exposure, "missing exposure evidence")
    for path, state in exposure.items():
        nonempty(path, "target file")
        require(state in STATES, "invalid exposure state")
    unopened = strings(row["unopened_files"], "unopened_files")
    expected = [p for p, state in exposure.items() if state not in ("injected", "opened")]
    require(sorted(unopened) == sorted(expected), "unopened files mismatch")


def score_inputs(args, plan):
    key = bound_document(args.key_map, plan)
    judge = bound_document(args.judge_scores, plan)
    probes = bound_document(args.probe_results, plan)
    audit_doc = bound_document(args.transcript_audit, plan) if args.transcript_audit else {}
    actual = canonical_digest({k: v for k, v in key.items() if k != KEY_BINDING})
    require(args.expected_key_map_sha256 or KEY_BINDING in probes,
            "missing independent key_map_sha256 from probe results or --expected-key-map-sha256")
    bindings = [doc[KEY_BINDING] for doc in (key, probes, judge, audit_doc) if KEY_BINDING in doc]
    for expected in [*args.expected_key_map_sha256, *bindings]:
        require(expected == actual, "key_map_sha256 mismatch")
    require(type(key.get("seed")) is int, "expected integer seed")
    mappings = indexed(key, "mappings", "blind_id", IDENTITY)
    check_budget(mappings, plan)
    by_run = indexed(key, "mappings", "replicate_id")
    for mapping in mappings.values():
        validate_identity(mapping, plan)
        for artifact in indexed(mapping, "artifacts", "name", "original_sha256 sanitized_sha256",
                                1).values():
            for field in HASH_FIELDS:
                digest(artifact[field], field)
            counts = artifact.get("scrub_counts")
            require(isinstance(counts, dict), "expected scrub_counts")
            for count in counts.values():
                integer(count, "scrub count", 0)

    scores = indexed(judge, "scores", "blind_id", "score")
    results = indexed(probes, "results", "blind_id", "probes")
    for source in (scores, results):
        for bid, row in source.items():
            require(bid in mappings, "unknown blind_id")
            mapping = mappings[bid]
            for name in IDENTITY.split():
                require(name not in row or row[name] == mapping[name], f"{name} mismatch")
            verify_artifacts(row, mapping)
            if source is scores:
                require(type(row["score"]) in (Decimal, int), "score must be numeric")
                row["score"] = Decimal(row["score"])
            else:
                validate_probes(row)

    audits = {}
    if args.transcript_audit:
        audits = indexed(audit_doc, "replicates", "replicate_id")
        for rid, row in audits.items():
            require(rid in by_run, "unknown audit replicate")
            validate_audit(row, by_run[rid])
    return mappings, scores, results, audits, strings(probes.get("untested_items", []), "untested_items")


def collect_evidence(args, plan, tasks, conditions):
    mappings, scores, results, audits, untested = score_inputs(args, plan)
    raw = {t: {c: [] for c in conditions} for t in tasks}
    disqualified, unopened = [], []
    ineligible, exercised = set(), set()
    coverage = "complete" if args.transcript_audit and mappings else "incomplete"
    for bid, mapping in mappings.items():
        rid, task, condition = (mapping[k] for k in IDENTITY.split())
        probe = results.get(bid, {})
        values = probe.get("probes", {})
        mandatory = tasks[task]["mandatory_probes"]
        baseline = probe.get("baseline_probes", {})
        regressed = any(passed and not values.get(name) for name, passed in baseline.items())
        if any(values.get(name) is False for name in mandatory) or regressed:
            ineligible.add(condition)

        audit = audits.get(rid, {})
        for path in audit.get("unopened_files", []):
            unopened.append(dict(replicate_id=rid, path=path, authorizes_deletion=False))
        reasons = []
        if audit.get("coverage_status") != "complete" or audit.get("coverage_gaps"):
            coverage = "incomplete"
            reasons.append("incomplete transcript coverage")
        if audit.get("leaks"):
            reasons.append("transcript leak")
        if not audit.get("clean_certified"):
            reasons.append("uncertified transcript")
        if bid not in scores:
            reasons.append("missing score")
        if not all(name in values for name in mandatory):
            reasons.append("missing mandatory probes")
        if reasons:
            disqualified.append(dict(replicate_id=rid, reasons=reasons))
            continue
        raw[task][condition].append(scores[bid]["score"])
        if probe.get("exercised", True):
            exercised.add(condition)

    return dict(raw_scores=raw, disqualified_replicates=disqualified, coverage_status=coverage,
                unopened_observations=unopened, ineligible_conditions=sorted(ineligible)), exercised, untested


def summarize_cells(raw, minimum):
    medians, ranges, breakdown, reasons = {}, {}, [], []
    for task, cells in raw.items():
        medians[task], ranges[task] = {}, {}
        for condition, values in cells.items():
            medians[task][condition] = statistics.median(values) if values else None
            ranges[task][condition] = [min(values), max(values)] if values else []
            breakdown.append(dict(task_id=task, condition_id=condition, valid_count=len(values),
                                  median=medians[task][condition], range=ranges[task][condition]))
            if len(values) < minimum:
                reasons.append(f"{task}/{condition} has {len(values)} valid replicates, needs {minimum}")
    return medians, ranges, breakdown, reasons


def compare_conditions(conditions, medians, rule):
    comparisons = []
    threshold = Decimal(rule["min_median_delta"])
    aggregate = {"all_tasks_must_pass": min, "median_across_tasks": statistics.median,
                 "mean_across_tasks": statistics.mean}[rule["cross_task_aggregation"]]
    for index, smaller in enumerate(conditions):
        for larger in conditions[index + 1:]:
            deltas = {}
            for task, cells in medians.items():
                high, low = cells[larger], cells[smaller]
                deltas[task] = high - low if None not in (high, low) else None
            delta = beats = None
            if None not in deltas.values():
                delta = aggregate(deltas.values())
                # Compare sums for a repeating mean, before division rounds the report value.
                if aggregate is statistics.mean:
                    left, right = sum(deltas.values()), threshold * len(deltas)
                else:
                    left, right = delta, threshold
                beats = left >= right if rule["equality_counts_as_beat"] else left > right
            comparisons.append(dict(larger=larger, smaller=smaller, per_task_deltas=deltas,
                                    aggregate_delta=delta, beats=beats))
    return comparisons


def score(args):
    plan, _ = load_plan(args.preregistration)
    rule = plan["prune_rule"]
    tasks = {t["id"]: t for t in plan["tasks"]}
    conditions = [item["id"] for item in plan["conditions"]]
    evidence, exercised, untested = collect_evidence(args, plan, tasks, conditions)
    raw = evidence["raw_scores"]
    numbers = [Decimal(rule["min_median_delta"])]
    numbers.extend(x for cells in raw.values() for values in cells.values() for x in values)
    with localcontext() as context:
        # Align every decimal place, with room for carries, two medians and the task sum.
        width = max(x.adjusted() for x in numbers) - min(x.as_tuple().exponent for x in numbers)
        context.prec = max(context.prec, width + len(str(len(tasks))) + 5)
        medians, ranges, breakdown, reasons = summarize_cells(
            raw, rule["min_valid_replicates_per_task_condition"])
        pairs = compare_conditions(conditions, medians, rule)
    eligible = [c for c in conditions if c not in evidence["ineligible_conditions"]]
    if not eligible:
        reasons.append("no condition passed the probe requirements")
    selected = None
    if not reasons:
        # A non-adjacent win can rule out the smallest condition.
        beaten = {p["smaller"] for p in pairs if p["larger"] in eligible and p["beats"]}
        selected = next(c for c in eligible if c not in beaten)

    bundles = []
    for index, larger in enumerate(conditions[1:], 1):
        smaller = conditions[index - 1]
        name = f"{larger}-only" if larger == conditions[-1] else f"{larger}-over-{smaller}"
        if larger not in exercised:
            untested.append(name)
        if name in untested:
            continue
        verdict = "INCONCLUSIVE"
        if selected is not None:
            verdict = "PRUNE" if index > conditions.index(selected) else "KEEP"
        bundles.append(dict(delta=name, larger=larger, smaller=smaller, verdict=verdict,
                            granularity="bundle_candidate"))
    report(args, dict(schema_version=1, preregistration_sha256=plan[BINDING], **evidence,
                      overall_verdict="DECIDED" if selected else "INCONCLUSIVE",
                      selected_condition=selected, inconclusive_reasons=reasons,
                      pairwise_comparisons=pairs, medians=medians, ranges=ranges,
                      per_task_breakdown=breakdown, bundle_candidates=bundles,
                      claim_level_removals=[], untested_deltas=[
                          dict(delta=name, verdict="INCONCLUSIVE") for name in dict.fromkeys(untested)]))


def markdown(doc):
    def cell(value):
        return str(value).replace("|", r"\|").replace("\n", " ").replace("\r", " ")

    lines = ["# Prose ablation scorecard", "", f"**{doc['overall_verdict']}**",
             "", "Selected condition " + cell(doc["selected_condition"] or "none"),
             "", "Transcript coverage " + doc["coverage_status"],
             "", f"Disqualified replicates {len(doc['disqualified_replicates'])}", ""]
    lines.extend("- " + cell(reason) for reason in doc["inconclusive_reasons"])
    lines.extend(["", "| Task | Condition | Valid runs | Median | Range |",
                  "| --- | --- | ---: | ---: | --- |"])
    for row in doc["per_task_breakdown"]:
        lines.append("| " + " | ".join(cell(row[key]) for key in
                     ("task_id", "condition_id", "valid_count", "median")) +
                     " | " + cell("[" + ", ".join(map(str, row["range"])) + "]") + " |")
    lines.extend(["", "| Delta | Verdict |", "| --- | --- |"])
    for item in doc["bundle_candidates"] + doc["untested_deltas"]:
        lines.append(f"| {cell(item['delta'])} | {item['verdict']} |")
    lines.extend(["", "Bundle recommendations and unopened files do not authorize claim deletion."])
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(required=True)
    freeze = commands.add_parser("preregister", allow_abbrev=False)
    source = freeze.add_mutually_exclusive_group(required=True)
    source.add_argument("--input", type=Path)
    source.add_argument("--verify", type=Path)
    freeze.add_argument("--out", type=Path)
    freeze.set_defaults(handler=preregister)

    for name, handler in (("blind", blind), ("audit-transcript", audit), ("score", score)):
        command = commands.add_parser(name, allow_abbrev=False)
        command.add_argument("--preregistration", type=Path, required=True)
        command.set_defaults(handler=handler)
        if handler in (blind, audit):
            command.add_argument("--manifest", type=Path, required=True)
        if handler in (blind, score):
            command.add_argument("--key-map", type=Path, required=True)
        if handler in (audit, score):
            command.add_argument("--out", type=Path)
        if handler is blind:
            command.add_argument("--out-dir", type=Path, required=True)
            command.add_argument("--seed", type=int, default=0)
        if handler is score:
            command.add_argument("--expected-key-map-sha256", action="append", default=[])
            command.add_argument("--judge-scores", type=Path, required=True)
            command.add_argument("--probe-results", type=Path, required=True)
            command.add_argument("--transcript-audit", type=Path)
            mode = command.add_mutually_exclusive_group()
            mode.add_argument("--json", action="store_true")
            mode.add_argument("--markdown", action="store_true")
    args = parser.parse_args()
    try:
        result = args.handler(args)
        if result is not None:
            print(json.dumps(result, allow_nan=False))
    except (ValueError, FileExistsError, RecursionError, OverflowError, DecimalException) as error:
        parser.error(str(error))
    except OSError as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
