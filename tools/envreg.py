#!/usr/bin/env python3
"""One registry for every setting (environment variable) of a project.

The registry (config/settings.toml) says what each setting is, who uses it and whether it is secret. It never holds a
secret value. Values live in one .env file per environment, outside Git. This file knows nothing about the project it
serves: to use it elsewhere, copy it and write a new settings.toml. Needs Python 3.11 or newer and no packages.

  python tools/envreg.py list                      every setting, without values
  python tools/envreg.py add NAME --about "..."    register a new setting and update the templates
  python tools/envreg.py init dev                  make the .env file, or add settings that are new since then
  python tools/envreg.py check dev                 name what is missing, unknown or wrong; never prints a value
  python tools/envreg.py verify                    code, compose files, registry and templates agree (runs in CI)
  python tools/envreg.py templates                 write the template files again after editing the registry
"""
import argparse
import ast
import base64
import hmac
import json
import os
import re
import secrets
import subprocess
import sys
from pathlib import Path

if sys.version_info < (3, 11):
    sys.exit("STOPPED: this tool needs Python 3.11 or newer; this is " + sys.version.split()[0])
import tomllib  # noqa: E402

NAME = re.compile(r"[A-Z][A-Z0-9_]*")
FIELDS = {"group", "about", "used_by", "environments", "required", "secret", "generate", "type", "choices", "default",
          "values", "notes", "off"}
GENERATORS = {
    # Letters and digits only, so the value is also safe inside a database address.
    "random": lambda: secrets.token_hex(32),
    "fernet": lambda: base64.urlsafe_b64encode(secrets.token_bytes(32)).decode(),
}
TYPES = {
    "text": lambda v: True,
    "number": lambda v: v.isdecimal(),
    "switch": lambda v: v.lower() in ("true", "false"),
}


class Problem(Exception):
    """A message for the person running the tool. Never holds a value."""


class Registry:
    def __init__(self, path: Path, root: Path):
        self.path, self.root = path, root
        with open(path, "rb") as fh:
            data = tomllib.load(fh)
        self.environments = data.get("environments", {})
        self.groups = data.get("groups", {})
        self.scan = data.get("scan", {})
        self.settings = data.get("settings", {})

    def names(self, environment: str) -> list[str]:
        """Settings of one environment, in template order."""
        return [name for group in self.groups for name, s in self.settings.items()
                if s.get("group") == group and environment in s.get("environments", [])]

    def sample(self, name: str, environment: str) -> str:
        s = self.settings[name]
        return str(s.get("values", {}).get(environment, s.get("default", "")))

    def problems(self) -> list[str]:
        found = []
        for name, s in self.settings.items():
            def bad(text, name=name):
                found.append(f"{name}: {text}")
            if not NAME.fullmatch(name):
                bad("use capital letters, digits and _ only")
            for field in s.keys() - FIELDS:
                bad(f"unknown field '{field}'")
            if not s.get("about"):
                bad("needs 'about': one line that says what it is for")
            if s.get("group") not in self.groups:
                bad(f"group '{s.get('group')}' is not in [groups]")
            if s.get("type", "text") not in TYPES:
                bad(f"type must be one of {', '.join(TYPES)}")
            if "generate" in s and s["generate"] not in GENERATORS:
                bad(f"generate must be one of {', '.join(GENERATORS)}")
            if "generate" in s and not s.get("secret"):
                bad("a generated setting must be marked secret")
            environments = s.get("environments", [])
            for field in ("environments", "required", "off", "values", "notes"):
                for env in s.get(field, []):
                    if env not in self.environments:
                        bad(f"'{field}' names the unknown environment '{env}'")
                    elif env not in environments:
                        bad(f"'{field}' names '{env}', which is not in its environments")
            if s.get("secret"):
                # A sample such as "replace-with-..." is fine. Anything that looks like a real secret is not.
                for env in ["", *environments]:
                    value = self.sample(name, env) if env else str(s.get("default", ""))
                    if re.search(r"[A-Za-z0-9+/_=-]{20,}", value) and not re.search(r"replace|your|example", value):
                        bad("looks like it holds a real secret; the registry must never hold one")
                        break
        return found


# ---- Files -----------------------------------------------------------------------------------------------------------

def read_env(path: Path) -> dict[str, str]:
    values = {}
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        match = re.match(r"\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=(.*)$", line)
        if match:
            value = match[2].strip()
            if len(value) > 1 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            else:
                value = re.sub(r"(^|\s+)#.*$", "", value)  # a comment after the value, as Docker Compose reads it
            values[match[1]] = value
    return values


def comment(text: str) -> list[str]:
    return [f"# {line}".rstrip() for line in text.strip().splitlines()]


def entry(registry: Registry, name: str, environment: str, value: str, off: bool) -> list[str]:
    s = registry.settings[name]
    about = s.get("notes", {}).get(environment, s["about"])
    return [*comment(about), f"{'# ' if off else ''}{name}={value}"]


def render(registry: Registry, environment: str, value_of=None) -> str:
    """The text of an environment's file. value_of(name) gives real values; without it this is the public template."""
    env = registry.environments[environment]
    lines = comment(env.get("header", env.get("about", "")))
    if value_of is None:
        source = registry.path.relative_to(registry.root).as_posix()
        lines += ["#", f"# Generated from {source}. Do not edit: change the registry, then run tools/envreg.py templates."]
    names = registry.names(environment)
    for group, title in registry.groups.items():
        members = [n for n in names if registry.settings[n]["group"] == group]
        if members:
            lines += ["", f"# ---- {title} ----"]
        for name in members:
            off = environment in registry.settings[name].get("off", [])
            value = registry.sample(name, environment) if value_of is None or off else value_of(name)
            lines += entry(registry, name, environment, value, off)
    return "\n".join(lines) + "\n"


def templates(registry: Registry) -> dict[Path, str]:
    return {registry.root / env["template"]: render(registry, name)
            for name, env in registry.environments.items() if env.get("template")}


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


# ---- What the code really uses ---------------------------------------------------------------------------------------

def python_reads(path: Path) -> tuple[set[str], list[int]]:
    """Names read with os.getenv / os.environ, and the lines where the name is not written out."""
    names, unclear = set(), []

    def is_environ(node):
        return (isinstance(node, ast.Attribute) and node.attr == "environ") or (isinstance(node, ast.Name) and node.id == "environ")

    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8-sig"))):
        key = None
        if isinstance(node, ast.Call) and node.args:
            f = node.func
            if (isinstance(f, ast.Attribute) and f.attr == "getenv") or (isinstance(f, ast.Name) and f.id == "getenv"):
                key = node.args[0]
            elif isinstance(f, ast.Attribute) and f.attr in ("get", "pop", "setdefault") and is_environ(f.value):
                key = node.args[0]
        elif isinstance(node, ast.Subscript) and is_environ(node.value) and isinstance(node.ctx, ast.Load):
            key = node.slice
        if key is None:
            continue
        if isinstance(key, ast.Constant) and isinstance(key.value, str):
            names.add(key.value)
        else:
            unclear.append(node.lineno)
    return names, unclear


def scan(registry: Registry) -> list[str]:
    found, root, rules = [], registry.root, registry.scan
    skip = [root / p for p in rules.get("exclude", [])]
    dynamic = set(rules.get("dynamic", []))
    seen_text = []

    def files(patterns):
        for pattern in patterns:
            matches = sorted(p for p in root.glob(pattern) if p.is_file() and not any(p.is_relative_to(s) for s in skip))
            if not matches:
                found.append(f"[scan] '{pattern}' matches no file")
            yield from matches

    def used(name, where):
        if name not in registry.settings:
            found.append(f"{where} uses {name}, which is not registered. Run: tools/envreg.py add {name} --about \"...\"")

    for path in files(rules.get("python", [])):
        where = path.relative_to(root).as_posix()
        seen_text.append(path.read_text(encoding="utf-8-sig"))
        names, unclear = python_reads(path)
        for name in sorted(names):
            used(name, where)
        if unclear and where not in dynamic:
            found.append(f"{where}:{unclear[0]} reads a setting whose name is not written out, so it cannot be checked. "
                         "Write the name out, or list the file under [scan] dynamic")
    for rule in rules.get("patterns", []):
        for path in files(rule["files"]):
            text = path.read_text(encoding="utf-8-sig")
            seen_text.append(text)
            for name in sorted(set(re.findall(rule["find"], text))):
                used(name, path.relative_to(root).as_posix())
    words = set(NAME.findall("\n".join(seen_text)))
    for name in registry.settings:
        if name not in words:
            found.append(f"{name} is registered, but nothing uses it. Remove it from the registry")
    return found


# ---- Commands --------------------------------------------------------------------------------------------------------

def env_file(registry: Registry, args) -> Path:
    if args.environment not in registry.environments:
        raise Problem(f"Unknown environment '{args.environment}'. Known: {', '.join(registry.environments)}")
    path = args.file or registry.environments[args.environment].get("file")
    if not path:
        raise Problem(f"'{args.environment}' has no usual file: add --file <path>")
    return Path(path) if args.file else registry.root / path


def refuse_tracked(path: Path) -> None:
    """A file with secrets must not be one that Git would commit."""
    folder = path.parent
    while not folder.exists():
        folder = folder.parent
    try:
        inside = subprocess.run(["git", "-C", str(folder), "rev-parse", "--is-inside-work-tree"], capture_output=True)
        if inside.returncode:
            return
        tracked = subprocess.run(["git", "-C", str(folder), "ls-files", "--error-unmatch", str(path.resolve())], capture_output=True)
        ignored = subprocess.run(["git", "-C", str(folder), "check-ignore", "-q", str(path.resolve())], capture_output=True)
    except FileNotFoundError:
        return
    if tracked.returncode == 0 or ignored.returncode != 0:
        raise Problem(f"{path} is not ignored by Git, so secrets in it could be committed. Choose another file")


def cmd_list(registry, args):
    for group, title in registry.groups.items():
        print(f"\n{title}")
        for name, s in registry.settings.items():
            if s["group"] == group:
                print(f"  {name:36} {'secret' if s.get('secret') else '':7} {', '.join(s.get('environments', [])) or 'fixed'}")


def cmd_init(registry, args):
    path = env_file(registry, args)
    refuse_tracked(path)
    env = args.environment

    existed = path.exists()

    def value_of(name):
        s = registry.settings[name]
        # In a file that is already in use, make only the secrets it cannot run without: an optional key that suddenly
        # gets a value can make data saved under the old behaviour unreadable.
        if "generate" in s and (not existed or env in s.get("required", [])):
            return GENERATORS[s["generate"]]()
        return registry.sample(name, env)

    if existed:
        # Existing values are never changed; only settings that are new since then are added.
        have = read_env(path)
        new = [n for n in registry.names(env) if n not in have and env not in registry.settings[n].get("off", [])]
        if new:
            old = path.read_text(encoding="utf-8-sig")
            lines = ["", "# ---- Added by tools/envreg.py ----"]
            for name in new:
                lines += entry(registry, name, env, value_of(name), False)
            write(path, old.rstrip("\n") + "\n" + "\n".join(lines) + "\n")
        print(f"{path}: added {', '.join(new) if new else 'nothing, it is up to date'}")
    else:
        write(path, render(registry, env, value_of))
        if os.name != "nt":
            path.chmod(0o600)
        print(f"Made {path}. Generated secrets are new and different from every other environment.")
    values = read_env(path)
    todo = [n for n in registry.names(env) if env in registry.settings[n].get("required", []) and not usable(registry, n, env, values)]
    if todo:
        print("Fill in yourself: " + ", ".join(todo))


def usable(registry, name, environment, values) -> bool:
    value = values.get(name, "")
    s = registry.settings[name]
    # A secret that still has the template's sample text was never filled in.
    return bool(value) and not (s.get("secret") and value == registry.sample(name, environment))


def cmd_check(registry, args):
    path, env = env_file(registry, args), args.environment
    if not path.exists():
        raise Problem(f"{path} does not exist. Make it with: tools/envreg.py init {env}")
    values, found = read_env(path), []
    expected = registry.names(env)
    for name in expected:
        s, value = registry.settings[name], values.get(name, "")
        if env in s.get("required", []) and not usable(registry, name, env, values):
            found.append(f"{name}: needs a value")
        elif value and not TYPES[s.get("type", "text")](value):
            found.append(f"{name}: must be a {s['type']}")
        elif value and s.get("choices") and value.lower() not in s["choices"]:
            found.append(f"{name}: must be one of {', '.join(s['choices'])}")
    for name in values:
        if name not in registry.settings:
            found.append(f"{name}: not in the registry (a typing mistake, or an old setting)")
        elif name not in expected:
            found.append(f"{name}: not used in {env}")
    for other in args.different_from or []:
        theirs = read_env(Path(other))
        for name, s in registry.settings.items():
            mine = values.get(name, "")
            if s.get("secret") and mine and hmac.compare_digest(mine.encode(), theirs.get(name, "").encode()):
                found.append(f"{name}: the same secret is used in {other}")
    absent = [n for n in expected if n not in values and env not in registry.settings[n].get("off", [])
              and env not in registry.settings[n].get("required", [])]
    if absent:
        print(f"Not in the file, so the default is used: {', '.join(absent)}")
    return found


def cmd_add(registry, args):
    if args.name in registry.settings:
        raise Problem(f"{args.name} is already registered")
    fields = {"group": args.group, "about": args.about, "used_by": args.used_by}
    # Unless told otherwise, a new setting belongs to every environment that has a template.
    fields["environments"] = args.environments or [n for n, e in registry.environments.items() if e.get("template")]
    if args.required:
        fields["required"] = args.required
    if args.secret or args.generate:
        fields["secret"] = True
    for field in ("generate", "type", "default"):
        if getattr(args, field) is not None:
            fields[field] = getattr(args, field)
    old = registry.path.read_text(encoding="utf-8")
    block = f"\n[settings.{args.name}]\n" + "".join(f"{k} = {json.dumps(v, ensure_ascii=False)}\n" for k, v in fields.items())
    write(registry.path, old.rstrip("\n") + "\n" + block)
    updated = Registry(registry.path, registry.root)
    problems = updated.problems()
    if problems:
        write(registry.path, old)
        raise Problem("Not added. " + "; ".join(problems))
    cmd_templates(updated, args)
    print(f"Registered {args.name}. Next: read it in the code, pass it in the compose files that need it, and run "
          "'init' for each environment to add it there.")


def cmd_templates(registry, args):
    for path, text in templates(registry).items():
        write(path, text)
        print(f"Wrote {path.relative_to(registry.root).as_posix()}")


def cmd_verify(registry, args):
    found = registry.problems()
    if found:
        return found  # the rest needs a sound registry
    found = scan(registry)
    for path, text in templates(registry).items():
        if not path.exists() or path.read_text(encoding="utf-8").replace("\r\n", "\n") != text:
            found.append(f"{path.relative_to(registry.root).as_posix()} does not match the registry. Run: tools/envreg.py templates")
    return found


def main(argv=None) -> int:
    root = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--registry", type=Path, help="default: config/settings.toml beside tools/")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list").set_defaults(run=cmd_list)
    commands.add_parser("verify").set_defaults(run=cmd_verify)
    commands.add_parser("templates").set_defaults(run=cmd_templates)
    for name, run in (("init", cmd_init), ("check", cmd_check)):
        p = commands.add_parser(name)
        p.add_argument("environment")
        p.add_argument("--file", help="default: the environment's own file from the registry")
        p.set_defaults(run=run)
        if name == "check":
            p.add_argument("--different-from", action="append", metavar="FILE", help="also fail when a secret is shared with this file")
    p = commands.add_parser("add")
    p.add_argument("name")
    p.add_argument("--about", required=True)
    p.add_argument("--group", default="other")
    p.add_argument("--used-by", nargs="+", default=[])
    p.add_argument("--environments", nargs="+", help="default: every environment that has a template")
    p.add_argument("--required", nargs="+", help="environments that cannot run without it")
    p.add_argument("--secret", action="store_true")
    p.add_argument("--generate", choices=GENERATORS)
    p.add_argument("--type", choices=TYPES)
    p.add_argument("--default", help="never a secret")
    p.set_defaults(run=cmd_add)
    args = parser.parse_args(argv)
    try:
        path = (args.registry or root / "config" / "settings.toml").resolve()
        # The registry sits in <project>/config/, so the project is two levels up.
        found = args.run(Registry(path, path.parent.parent), args)
    except (Problem, OSError, tomllib.TOMLDecodeError, SyntaxError) as exc:
        print(f"STOPPED: {exc}", file=sys.stderr)
        return 1
    if found:
        print("\n".join(f"PROBLEM  {line}" for line in found), file=sys.stderr)
        return 1
    if args.command in ("check", "verify"):
        print("OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
