"""Review public files without displaying matched values. Standard library only."""
import argparse
import os
from pathlib import Path
import re
import subprocess
import sys
import unicodedata
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
os.chdir(ROOT)


def git(*args):
    return subprocess.check_output(["git", *args], stderr=subprocess.DEVNULL)


def paths(*args):
    return {os.fsdecode(x) for x in git("ls-files", "-z", *args).split(b"\0") if x}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--staged", action="store_true", help="Check complete index, not working files")
    parser.add_argument("--identity", action="store_true", help="Require GitHub noreply addresses")
    args = parser.parse_args()
    names = paths("--cached")
    if not args.staged:
        names |= paths("--others", "--exclude-standard")
    if not names:
        sys.exit("Нет файлов для проверки.")

    def data(name):
        return git("show", ":" + name) if args.staged else Path(name).read_bytes()

    errors = 0
    license_contacts = 0
    vendor = "core/skills/edgy/"
    notice = vendor + "NOTICE"
    notice_text = data(notice).decode() if notice in names else ""
    credit = re.search(r"^Copyright 2026 Roope Ahola <([^<>\s]+@[^<>\s]+)>$", notice_text, re.M)
    rules = {
        "email": r"[\w.+%-]+@[\w.-]+\.[a-z]{2,}",
        "phone": r"(?<![\w.])(?:\+\d{1,3}|8)[ (.-]*\d{3}[ ).-]*\d{3}[ .-]*\d{2}[ .-]*\d{2}(?!\w)",
        "home": r"(?:/(?:Users|home|private/var/folders)/|[a-z]:[\\/]+Users[\\/])[^\s/\\]+",
        "personal link": r"https?://(?:www\.)?(?:t\.me|max\.ru|vk\.ru|perplexity\.ai/(?:projects|computer))/",
        "credential marker": r"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----|(?:gh[pousr]_|github_pat_|sk-)[A-Za-z0-9_-]{20,}|AKIA[A-Z0-9]{16}",
        "embedded credentials": r"https?://[^\s/<>:@]+:[^\s/<>@]+@",
    }
    patterns = {k: re.compile(v, re.I) for k, v in rules.items()}
    unsafe = paths("--cached", "--ignored", "--exclude-standard")
    if args.staged:
        for entry in git("ls-files", "-s", "-z").split(b"\0"):
            if entry and not entry.startswith((b"100644 ", b"100755 ")):
                unsafe.add(os.fsdecode(entry.split(b"\t", 1)[1]))
    identities = set()
    for role in ("GIT_AUTHOR_IDENT", "GIT_COMMITTER_IDENT"):
        try:
            ident = git("var", role).decode()
        except subprocess.CalledProcessError:
            ident = ""
        match = re.match(r"(.+) <([^<>]+)>", ident)
        if args.identity and (not match or not match[2].lower().endswith("@users.noreply.github.com")):
            print(role, "не настроена приватная почта GitHub")
            errors += 1
        if match and len(match[1]) >= 5 and not match[2].endswith("@users.noreply.github.com"):
            identities.add(match[1].casefold())
    home = Path.home().name.casefold()
    if len(home) >= 6 and home not in {"runner", "ubuntu", "docker", "developer"}:
        identities.add(home)
    for name in sorted(names):
        path = Path(name)
        if name in unsafe or (not args.staged and (path.is_symlink() or not path.is_file())):
            print("Недопустимый файл или ссылка:", name)
            errors += 1
            continue
        raw = data(name)
        try:
            text = raw.decode("utf-8")
            if b"\0" in raw:
                raise ValueError
        except ValueError:
            print("Ручная проверка бинарного файла:", name)
            errors += 1
            continue
        if credit and name in {notice, vendor + "CITATION.cff", vendor + "examples/explorer/index.html"}:
            prefix, suffix = ("&lt;", "&gt;") if name.endswith(".html") else ("<", ">")
            expected = ("    email: " + credit[1] if name.endswith(".cff") else
                        "Copyright 2026 Roope Ahola " + prefix + credit[1] + suffix)
            if expected in text.splitlines():
                text = text.replace(expected, "", 1)
                license_contacts += 1
        normalized = unicodedata.normalize("NFKC", unquote(name + "\n" + text))
        for label, pattern in patterns.items():
            hit = pattern.search(normalized)
            if hit:
                print(name, label, "строка", normalized.count("\n", 0, hit.start()))
                errors += 1
        if any(word in normalized.casefold() for word in identities):
            print(name, "возможное совпадение с локальным автором")
            errors += 1
    print(f"Файлов: {len(names)}; атрибуция: {license_contacts}; замечаний: {errors}")
    return int(bool(errors))


if __name__ == "__main__":
    sys.exit(main())
