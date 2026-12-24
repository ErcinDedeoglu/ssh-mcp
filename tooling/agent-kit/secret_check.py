#!/usr/bin/env python3
"""The secrets check of check.sh: no key in what git commits of AGENTS.md, memory, docs and .github (G881, G890-G896).

  secret_check.py ROOT [SKIP [REPO]]   SKIP: folders to leave out, one repo-relative path per line (linked worktrees);
                                       REPO: the checkout, when ROOT is a snapshot of what is staged there

Prints `clean` once everything was read and nothing matched; else one line per refusal, naming files, never what is
in them. check.sh accepts only `clean`, so a check that did not finish is never an ok. commit_scope.py asks `holds`
about the staged logs of a note-only commit.

- Content is what git commits: a file's bytes, and for a symlink its own target text. A link is followed to the files
  git tracks in the repository, since they are committed too and may be checked nowhere else; what lies outside it, or
  is not tracked, is not read. With REPO the staged content counts, also of folders the snapshot leaves out.
- An AWS key id and the RSA, OPENSSH and plain private key headers are refused wherever they stand. The EC, DSA,
  ENCRYPTED and PGP headers are refused with key text after them (40 characters of it): a document may name the header.
- UTF-16 and UTF-32 text is read by dropping its NUL bytes.
"""
import bisect
import os
import re
import stat
import subprocess
import sys
import unicodedata

CHECKED = (b"AGENTS.md", b"memory", b"docs", b".github")
NAMED = 5
CHUNK, OVERLAP = 4 << 20, 32 << 10  # a match is far shorter than the overlap, in UTF-32 too

# Between a header and the key: line ends (also written `\n`), indents, quotes, commas, `>` and `+`; then armor lines
# (`Name: value`), each ending at its line end only, so hostile text cannot make the search slow.
_GAP = rb"(?:[\s\"',>+]|\\+[nrt])"
_ARMOR = rb"(?:[A-Za-z-]{2,20}: [^\r\n\\]{0,200}(?:[\r\n]|\\+[nr])" + _GAP + rb"{0,64}){0,8}"
SECRET = re.compile(
    rb"AKIA[0-9A-Z]{16}|-----BEGIN (?:(?:RSA |OPENSSH )?PRIVATE KEY-----|"
    rb"(?:(?:EC|DSA|ENCRYPTED) PRIVATE KEY|PGP PRIVATE KEY BLOCK)-----" + _GAP + rb"{1,64}" + _ARMOR + rb"[A-Za-z0-9+/=]{40})")
_IN_NAME = re.compile(r"AKIA[0-9A-Z]{16,}|-----BEGIN [A-Z ]*PRIVATE KEY[^/]*")


def holds(data):
    """Whether DATA (bytes) holds a secret-like pattern."""
    return bool(SECRET.search(data) or b"\0" in data and SECRET.search(data.replace(b"\0", b"")))


def file_holds(path):
    with open(path, "rb") as fh:
        tail = b""
        while chunk := fh.read(CHUNK):
            if holds(tail + chunk):
                return True
            tail = (tail + chunk)[-OVERLAP:]
    return False


def shown(rel):
    """A path fit to print: no control, format or undecodable character, and no key-shaped part."""
    text = rel.decode("utf-8", "surrogateescape")
    return _IN_NAME.sub("<withheld>", "".join(c for c in text if unicodedata.category(c) not in ("Cc", "Cf", "Cs", "Zl", "Zp")))


class Tracked:
    """What git tracks in REPO, and its content: as staged with STAGED, else as on disk. ROOT: the tree being checked."""

    def __init__(self, root, repo, staged):
        self.roots, self.repo, self.staged, self.batch = (root, repo), repo, staged, None
        out = subprocess.run(["git", "-C", repo, "ls-files", "-s", "-z"], capture_output=True, check=True, timeout=60).stdout
        rows = (row.split(b"\t", 1) for row in out.split(b"\0") if row)
        # Sorted by the lower-case path: where the system ignores case, so does a link. One file more read is harmless.
        self.rows = sorted((path.lower(), path, *meta.split()[:2]) for meta, path in rows)

    def content(self, path, oid):
        """The bytes of the tracked file or link at PATH, whole or an OSError; None when no such file is on disk."""
        if not self.staged:
            full = os.path.join(self.repo, path)
            try:
                mode = os.lstat(full).st_mode
                if stat.S_ISLNK(mode):
                    return os.readlink(full)
                if not stat.S_ISREG(mode):
                    return None
                with open(full, "rb") as fh:
                    return fh.read()
            except (FileNotFoundError, NotADirectoryError):
                return None
        self.batch = self.batch or subprocess.Popen(["git", "-C", self.repo, "cat-file", "--batch"],
                                                    stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.batch.stdin.write(oid + b"\n")
        self.batch.stdin.flush()
        size = int(self.batch.stdout.readline().split()[2])  # `<oid> missing` has no size: no answer, so no ok
        data = self.batch.stdout.read(size + 1)
        if len(data) != size + 1:
            raise OSError("short read")
        return data[:size]

    def leads(self, link):
        """(repo-relative place, whether it is out of reach) LINK leads to, as the snapshot and as the checkout resolve it.
        realpath stops without a word at a folder it may not enter, so what it gives then is no answer."""
        for base in self.roots:
            real = os.path.realpath(os.path.join(base, link))
            try:
                os.stat(real)
                shut = False
            except OSError as error:
                shut = isinstance(error, PermissionError)
            for root in self.roots:
                top, rest = real, b""
                while True:  # the same folder by identity, not by name: a disk can ignore the case of letters
                    try:
                        same = os.path.samefile(top, root)
                    except OSError:
                        same = False
                    if same:
                        yield rest, shut
                        break
                    up, name = os.path.split(top)
                    if up == top:
                        break
                    top, rest = up, os.path.join(name, rest) if rest else name

    def below(self, place):
        """(path, mode, oid) of the tracked file at PLACE, or of every one below it."""
        low = place.lower()
        i = bisect.bisect_left(self.rows, (low,))
        prefix = low + b"/" if low else b""
        while i < len(self.rows) and self.rows[i][0].startswith(low):
            if self.rows[i][0] == low or self.rows[i][0].startswith(prefix):
                yield self.rows[i][1:]
            i += 1


def scan(root, skip=(), repo=None):
    """(paths that hold a secret, paths that could not be read), repo-relative, those behind links last. With REPO,
    ROOT is a snapshot of what is staged there."""
    found, unread, links, todo = [], [], [], list(reversed(CHECKED))
    while todo:
        rel = todo.pop()
        if rel in skip:
            continue
        path = os.path.join(root, rel)
        try:
            mode = os.lstat(path).st_mode
            if stat.S_ISDIR(mode):
                todo += [os.path.join(rel, n) for n in sorted(os.listdir(path), reverse=True) if n != b".git"]
            elif stat.S_ISLNK(mode):
                target = os.readlink(path)
                found.append(rel) if holds(target) else links.append((rel, rel))
            elif stat.S_ISREG(mode) and file_holds(path):
                found.append(rel)
        except (FileNotFoundError, NotADirectoryError):
            continue  # not there, or gone since its folder was listed
        except OSError:
            unread.append(rel)
    if links:
        follow(Tracked(root, repo or root, bool(repo)), links, found, unread)
    return found, unread


def follow(tracked, links, found, unread):
    """Judge what LINKS, [(name shown, link)], lead to: each tracked place once, under the name that led there."""
    places, read = set(), set()
    links.reverse()
    while links:
        shown_as, link = links.pop()
        for place, shut in tracked.leads(link):
            if shut and shown_as not in unread:
                unread.append(shown_as)
            if place in places:
                continue
            places.add(place)
            for path, mode, oid in tracked.below(place):
                if path in read or mode == b"160000" or path.split(b"/")[0] in CHECKED:
                    continue  # a file of a checked folder is judged under its own name
                read.add(path)
                name = shown_as + path[len(place):] if place else os.path.join(shown_as, path)
                try:
                    data = tracked.content(path, oid)
                except OSError:
                    unread.append(name)
                    continue
                if data is not None and holds(data):
                    found.append(name)
                elif data is not None and (mode == b"120000" if tracked.staged else
                                           os.path.islink(os.path.join(tracked.repo, path))):
                    links.append((name, path))


def named(rels):
    more = f", and {len(rels) - NAMED} more" if len(rels) > NAMED else ""
    return ", ".join(map(shown, rels[:NAMED])) + more


def main(argv):
    if not argv:
        print(__doc__, file=sys.stderr)
        return 2
    skip = {line for line in os.fsencode(argv[1]).split(b"\n") if line} if len(argv) > 1 else ()
    if not os.path.isdir(argv[0]):
        print(f"no folder to check: {argv[0]}", file=sys.stderr)
        return 2
    found, unread = scan(os.fsencode(argv[0]), skip, os.fsencode(argv[2]) if len(argv) > 2 else None)
    lines = []
    if found:
        lines.append(f"secret-like pattern in kit files: {named(found)}")
    if unread:
        lines.append(f"the secrets check could not read: {named(unread)} (make it readable or move it out)")
    sys.stdout.buffer.write(("\n".join(lines or ["clean"]) + "\n").encode())
    return 1 if lines else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
