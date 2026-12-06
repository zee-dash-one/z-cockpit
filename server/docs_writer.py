"""Executor do job `docs_write` (gestão dos docs, fase 2). Uso: python -m server.docs_writer --once [--max-jobs N].

Roda na unidade própria `z-cockpit-docs-writer` (usuário zcockpit, sem rede, escrita só no banco do cockpit e em
`.docs/` e `.git/` dos repositórios da lista fixa). Só biblioteca padrão, `zk` e o git por linha de comando.

Para cada job `docs_write` aprovado (reivindicação atômica approved -> running, um processo por vez com flock):

1. confere o job contra a mudança (`knowledge_changes`): mudança aprovada, mesmo job, hash do plano igual;
2. revalida o repositório (lista gravável, mesma pasta real do pedido, `.git` pasta comum, sem merge/rebase/lock,
   HEAD num ramo) e que o dono do repositório continua com escrita no que for criado (grupo);
3. recusa `.docs/` com qualquer alteração não commitada (preparada, não preparada ou arquivo novo): o `_index.json`
   deriva de toda a pasta e vai no mesmo commit;
4. revalida as operações (caminho só em `.docs/`, sem symlink, conflito por sha256, front matter e regras do zk);
5. grava atômico (temporário O_EXCL|O_NOFOLLOW + rename, sempre por descritor de pasta), refaz o `_index.json`;
6. faz o commit só desses caminhos por comandos de baixo nível (hash-object --no-filters, índice temporário,
   write-tree, commit-tree, update-ref com o valor antigo): nenhum hook, filtro ou fsmonitor do repositório roda e
   nada que já estava preparado entra junto. O índice real recebe só as entradas desses caminhos;
7. qualquer falha depois de gravar desfaz arquivos e índice. Resultado e erro redigidos; conteúdo nunca vai para log,
   evento ou job. Sem push.
"""

from __future__ import annotations

import argparse
import fcntl
import grp
import hashlib
import json
import os
import pwd
import re
import sqlite3
import stat
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from server import knowledge_ops as ko
from server.collectors import iso
from server.collectors._util import redact
from server.collectors import knowledge
from server.config import job_log_dir, job_timeout
from server.db import connect, migrate
from zk import core as zk

GIT_TIMEOUT = 30
ERROR_MAX = 500
HEX_RE = re.compile(r"^[0-9a-f]{40}([0-9a-f]{24})?$")
NAME_RE = re.compile(r"^[^\x00-\x1f\x7f<>]{1,120}$")
EMAIL_RE = re.compile(r"^[^\x00-\x1f\x7f<>\s]{1,200}$")
FALLBACK_AUTHOR = ("z-cockpit docs-writer", "docs-writer@z-cockpit.invalid")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class WriteError(Exception):
    """Falha com código (conflito|validacao|sujo|repositorio|git|interno) e mensagem segura."""

    def __init__(self, code: str, msg: str):
        super().__init__(msg)
        self.code = code if code in ko.RESULT_CODES else "interno"
        self.msg = msg


# ---------------------------------------------------------------- git (só comandos de baixo nível)

class Git:
    def __init__(self, root: Path):
        self.root = root
        self.gitdir = root / ".git"
        self.overrides: list[str] = []

    def disable_filters(self) -> None:
        """Anula os filtros (clean/smudge/process) que o repositório define. Gravar o índice real reavalia entradas
        "racy" e rodaria o `clean` configurado: com o comando vazio, o git não executa nada."""
        raw = self.run("config", "--null", "--get-regexp", r"^filter\.", ok_codes=(0, 1))
        names = set()
        for item in raw.split(b"\x00"):
            key = item.split(b"\n", 1)[0].decode("utf-8", errors="replace")
            if key.startswith("filter.") and key.count(".") >= 2:
                names.add(key[len("filter."):key.rindex(".")])
        self.overrides = []
        for name in sorted(names)[:50]:
            if "\n" in name or "=" in name:
                raise WriteError("repositorio", "nome de filtro inválido na configuração do repositório")
            for attr in ("clean", "smudge", "process"):
                self.overrides += ["-c", f"filter.{name}.{attr}="]
            self.overrides += ["-c", f"filter.{name}.required=false"]

    def env(self, index_file: Optional[str] = None, author: Optional[tuple[str, str]] = None) -> dict:
        e = {"PATH": "/usr/local/bin:/usr/bin:/bin", "LANG": "C.UTF-8", "HOME": "/nonexistent",
             "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_TERMINAL_PROMPT": "0",
             "GIT_NO_REPLACE_OBJECTS": "1"}
        if index_file:
            e["GIT_INDEX_FILE"] = index_file
        if author:
            e.update({"GIT_AUTHOR_NAME": author[0], "GIT_AUTHOR_EMAIL": author[1],
                      "GIT_COMMITTER_NAME": author[0], "GIT_COMMITTER_EMAIL": author[1]})
        return e

    def run(self, *args: str, stdin: bytes = b"", index_file: Optional[str] = None,
            author: Optional[tuple[str, str]] = None, ok_codes: tuple[int, ...] = (0,)) -> bytes:
        argv = ["git", "--git-dir", str(self.gitdir), "--work-tree", str(self.root),
                "-c", f"safe.directory={self.root}", "-c", f"safe.directory={self.gitdir}",
                "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false", "-c", "core.untrackedCache=false",
                "-c", "commit.gpgsign=false", "-c", "gc.auto=0", "-c", "maintenance.auto=false",
                "-c", "core.splitIndex=false", "-c", "index.threads=1", *self.overrides, *args]
        try:
            proc = subprocess.run(argv, input=stdin, capture_output=True, timeout=GIT_TIMEOUT, shell=False,
                                  env=self.env(index_file, author), cwd=str(self.root), check=False)
        except subprocess.TimeoutExpired:
            raise WriteError("git", f"git {args[0]}: timeout após {GIT_TIMEOUT}s") from None
        except OSError as exc:
            raise WriteError("git", f"git indisponível ({type(exc).__name__})") from None
        if proc.returncode not in ok_codes:
            err = redact(proc.stderr.decode("utf-8", errors="replace")).strip().splitlines()
            raise WriteError("git", f"git {args[0]} falhou: {(err[-1] if err else '')[:200]}")
        return proc.stdout

    def text(self, *args: str, **kw) -> str:
        return self.run(*args, **kw).decode("utf-8", errors="replace").strip()


def blob_sha(data: bytes, algo: str) -> str:
    h = hashlib.new(algo)
    h.update(b"blob %d\x00" % len(data))
    h.update(data)
    return h.hexdigest()


def owner_can_write(*, owner_uid: int, owner_gid: int, group_gid: int, group_members: list[str], owner_name: str,
                    euid: int) -> bool:
    """O que este processo cria num diretório do repositório fica com o grupo `group_gid` (setgid da pasta) e modo
    de grupo gravável (UMask 0002). O dono do repositório continua escrevendo nele se for este mesmo usuário ou se
    estiver nesse grupo (primário ou suplementar). Senão, um commit dele depois falharia ("insufficient permission")."""
    if euid == owner_uid:
        return True
    return owner_gid == group_gid or owner_name in group_members


def _new_file_gid(directory: Path) -> int:
    st = os.stat(directory)
    return st.st_gid if st.st_mode & stat.S_ISGID else os.getegid()


def check_ownership(root: Path) -> None:
    owner = os.stat(root).st_uid
    euid = os.geteuid()
    if euid == owner:
        return
    current = os.umask(0o022)
    os.umask(current)
    if current & 0o020:
        raise WriteError("repositorio", "umask sem escrita de grupo (a unidade usa UMask=0002)")
    try:
        pw = pwd.getpwuid(owner)
    except KeyError:
        raise WriteError("repositorio", "dono do repositório desconhecido") from None
    for d in (root / ".docs", root / ".git" / "objects"):
        gid = _new_file_gid(d)
        try:
            members = list(grp.getgrgid(gid).gr_mem)
        except KeyError:
            members = []
        if not owner_can_write(owner_uid=owner, owner_gid=pw.pw_gid, group_gid=gid, group_members=members,
                               owner_name=pw.pw_name, euid=euid):
            raise WriteError("repositorio", f"o dono do repositório ({pw.pw_name}) não está no grupo dos arquivos "
                                            "criados: eles ficariam sem escrita para ele (ver deploy/README.md)")


def preflight(git: Git) -> tuple[str, str, str]:
    """(ref do ramo, commit atual, formato dos objetos). Recusa estado esquisito do repositório."""
    gd = git.gitdir
    try:
        st = os.lstat(gd)
    except OSError:
        raise WriteError("repositorio", "repositório sem .git") from None
    if not stat.S_ISDIR(st.st_mode):
        raise WriteError("repositorio", ".git precisa ser pasta comum (worktree ou symlink não são aceitos)")
    for name in ("index.lock", "HEAD.lock", "MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "BISECT_LOG",
                 "rebase-merge", "rebase-apply", "sequencer"):
        if os.path.lexists(gd / name):
            raise WriteError("repositorio", f"repositório ocupado ou em operação pela metade ({name})")
    ref = git.text("symbolic-ref", "-q", "HEAD", ok_codes=(0, 1))
    if not ref.startswith("refs/heads/"):
        raise WriteError("repositorio", "HEAD não está num ramo (detached)")
    if os.path.lexists(gd / (ref + ".lock")):
        raise WriteError("repositorio", "ramo travado por outro processo")
    head = git.text("rev-parse", "--verify", "-q", "HEAD^{commit}")
    if not HEX_RE.match(head):
        raise WriteError("repositorio", "repositório sem commit em HEAD")
    fmt = git.text("rev-parse", "--show-object-format")
    if fmt not in ("sha1", "sha256"):
        raise WriteError("repositorio", "formato de objeto desconhecido")
    git.disable_filters()
    return ref, head, fmt


def _entries(raw: bytes, *, tree: bool) -> dict[str, tuple[str, str]]:
    """path -> (modo, sha) de `ls-tree -r -z` ou `ls-files -s -z`. Estágio diferente de 0 vira modo 'conflict'."""
    out: dict[str, tuple[str, str]] = {}
    for item in raw.split(b"\x00"):
        if not item:
            continue
        head, _, path = item.partition(b"\t")
        fields = head.decode("ascii", errors="replace").split()
        p = path.decode("utf-8", errors="surrogateescape")
        if tree:
            mode, _typ, sha = fields
            out[p] = (mode, sha)
        else:
            mode, sha, stage = fields
            out[p] = ("conflict", sha) if stage != "0" else (mode, sha)
    return out


def _check_clean_prefix(git: Git, root: Path, head: str, fmt: str, prefix: str, label: str) -> dict[str, tuple[str, str]]:
    """`prefix` igual ao HEAD no índice e no disco (entradas rastreadas). Devolve as entradas do índice."""
    tree = _entries(git.run("ls-tree", "-r", "-z", "--full-tree", head, "--", prefix), tree=True)
    index = _entries(git.run("ls-files", "-s", "-z", "--", prefix), tree=False)
    if tree != index:
        raise WriteError("sujo", f"{label} com alteração preparada (staged) e não commitada")
    for rel, (mode, sha) in index.items():
        p = root / rel
        try:
            st = os.lstat(p)
        except OSError:
            raise WriteError("sujo", f"{label} com arquivo apagado e não commitado") from None
        if stat.S_ISLNK(st.st_mode):
            data = os.readlink(p).encode("utf-8", errors="surrogateescape")
            want_mode = "120000"
        elif stat.S_ISREG(st.st_mode):
            with open(p, "rb") as fh:
                data = fh.read()
            want_mode = mode if mode in ("100644", "100755") else "100644"
        else:
            raise WriteError("sujo", f"{label} com entrada que não é arquivo")
        if mode != want_mode or blob_sha(data, fmt) != sha:
            raise WriteError("sujo", f"{label} com alteração não commitada (outro agente editando?)")
    return index


def check_clean_docs(git: Git, root: Path, head: str, fmt: str) -> dict[str, tuple[str, str]]:
    """`.docs/` igual ao HEAD no índice e no disco, sem arquivo novo que o zk leria. Devolve as entradas do índice.

    O mesmo vale para cada raiz extra de `.docs/zk.json` (somente leitura): o `_index.json` deriva delas também, e
    um índice gerado de alteração não commitada de outro agente não entra no commit. Configuração nova e não
    commitada também é recusada (ampliaria o que o índice lê).

    Sem `git status` (que roda filtros e fsmonitor): compara o hash do blob calculado aqui com o índice e o HEAD."""
    index = _check_clean_prefix(git, root, head, fmt, ko.DOCS + "/", ".docs/")
    files, _ = zk.walk(root)
    extra = [rel for rel, _ in files if rel not in index]
    if extra or (os.path.lexists(root / ko.INDEX_PATH) and ko.INDEX_PATH not in index):
        raise WriteError("sujo", ".docs/ com arquivo novo não commitado")
    if os.path.lexists(root / ko.CONFIG_PATH) and ko.CONFIG_PATH not in index:
        raise WriteError("sujo", ".docs/zk.json novo e não commitado")
    roots, _ = zk.load_config(root)
    if roots:
        tracked: set[str] = set()
        for r in roots:
            tracked |= set(_check_clean_prefix(git, root, head, fmt, r + "/", f"raiz extra {r}/"))
        all_files, _, _ = zk.walk_all(root)
        if any(rel not in tracked for rel, _ in all_files if not zk.in_docs_dir(rel)):
            raise WriteError("sujo", "raiz extra com arquivo novo não commitado")
    return index


# ---------------------------------------------------------------- arquivos (sempre por descritor de pasta)

class Files:
    """Gravação dentro da raiz por descritores de pasta (O_NOFOLLOW em cada parte). Guarda o necessário para
    desfazer tudo em caso de falha."""

    def __init__(self, root: Path):
        self.root_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        self.undo: list[tuple] = []

    def close(self) -> None:
        os.close(self.root_fd)

    def _dir(self, parts: list[str], create: bool) -> int:
        fd = os.dup(self.root_fd)
        for part in parts:
            try:
                nfd = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            except FileNotFoundError:
                if not create:
                    os.close(fd)
                    raise WriteError("conflito", "pasta sumiu antes de gravar")
                os.mkdir(part, 0o775, dir_fd=fd)
                self.undo.append(("rmdir", os.dup(fd), part))
                nfd = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            except OSError:
                os.close(fd)
                raise WriteError("validacao", "parte do caminho é symlink ou não é pasta") from None
            os.close(fd)
            fd = nfd
        return fd

    @staticmethod
    def _read(fd: int, name: str) -> Optional[tuple[bytes, int]]:
        try:
            st = os.stat(name, dir_fd=fd, follow_symlinks=False)
        except FileNotFoundError:
            return None
        if not stat.S_ISREG(st.st_mode):
            raise WriteError("validacao", "destino não é arquivo comum (symlink?)")
        f = os.open(name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=fd)
        with os.fdopen(f, "rb") as fh:
            return fh.read(), stat.S_IMODE(st.st_mode)

    @staticmethod
    def _put(fd: int, name: str, data: bytes, mode: int) -> None:
        tmp = f".{name}.zc-tmp-{os.getpid()}"
        f = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, mode, dir_fd=fd)
        try:
            with os.fdopen(f, "wb") as fh:
                os.fchmod(fh.fileno(), mode)
                fh.write(data)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp, name, src_dir_fd=fd, dst_dir_fd=fd)
        except BaseException:
            try:
                os.unlink(tmp, dir_fd=fd)
            except OSError:
                pass
            raise

    def write(self, rel: str, data: bytes, *, expect_sha: Optional[str], must_exist: bool) -> None:
        parts = rel.split("/")
        fd = self._dir(parts[:-1], create=not must_exist)
        name = parts[-1]
        try:
            old = self._read(fd, name)
            if must_exist:
                if old is None or (expect_sha is not None and ko.sha256(old[0]) != expect_sha):
                    raise WriteError("conflito", f"{rel} mudou antes de gravar")
            elif old is not None:
                raise WriteError("conflito", f"{rel} passou a existir antes de gravar")
            mode = old[1] if old is not None else 0o664
            self._put(fd, name, data, mode)
            self.undo.append(("restore", os.dup(fd), name, old))
        finally:
            os.close(fd)

    def delete(self, rel: str, *, expect_sha: str) -> None:
        parts = rel.split("/")
        fd = self._dir(parts[:-1], create=False)
        name = parts[-1]
        try:
            old = self._read(fd, name)
            if old is None or ko.sha256(old[0]) != expect_sha:
                raise WriteError("conflito", f"{rel} mudou antes de excluir")
            os.unlink(name, dir_fd=fd)
            self.undo.append(("restore", os.dup(fd), name, old))
        finally:
            os.close(fd)

    def read(self, rel: str) -> Optional[bytes]:
        parts = rel.split("/")
        try:
            fd = self._dir(parts[:-1], create=False)
        except WriteError:
            return None
        try:
            got = self._read(fd, parts[-1])
            return got[0] if got else None
        finally:
            os.close(fd)

    def rollback(self) -> list[str]:
        problems = []
        for item in reversed(self.undo):
            try:
                if item[0] == "restore":
                    _, fd, name, old = item
                    if old is None:
                        try:
                            os.unlink(name, dir_fd=fd)
                        except FileNotFoundError:
                            pass
                    else:
                        self._put(fd, name, old[0], old[1])
                else:
                    _, fd, name = item
                    os.rmdir(name, dir_fd=fd)
            except OSError as exc:
                problems.append(f"{item[0]} {item[2]}: {type(exc).__name__}")
        self.forget()
        return problems

    def forget(self) -> None:
        for item in self.undo:
            try:
                os.close(item[1])
            except OSError:
                pass
        self.undo = []


# ---------------------------------------------------------------- commit sem hooks nem filtros

def _author(git: Git) -> tuple[str, str]:
    name = git.text("config", "--get", "user.name", ok_codes=(0, 1)) or os.environ.get("COCKPIT_DOCS_AUTHOR_NAME", "")
    email = git.text("config", "--get", "user.email", ok_codes=(0, 1)) or os.environ.get("COCKPIT_DOCS_AUTHOR_EMAIL", "")
    if NAME_RE.match(name or "") and EMAIL_RE.match(email or ""):
        return name, email
    return FALLBACK_AUTHOR


def _index_info(entries: dict[str, Optional[tuple[str, str]]], fmt: str) -> bytes:
    zero = "0" * (40 if fmt == "sha1" else 64)
    lines = []
    for path, ent in entries.items():
        lines.append((f"{ent[0]} {ent[1]}" if ent else f"0 {zero}") + "\t" + path)
    return ("\x00".join(lines) + "\x00").encode("utf-8")


def _update_ref(git: Git, ref: str, new: str, old: str, msg: str) -> None:
    git.run("update-ref", "-m", msg, ref, new, old)


def commit(git: Git, *, ref: str, head: str, fmt: str, written: dict[str, bytes], deleted: list[str],
           index_before: dict[str, tuple[str, str]], message: str, author: tuple[str, str]) -> tuple[str, dict]:
    """Commit com exatamente os caminhos dados, a partir de HEAD. Devolve (sha, entradas antigas do índice real)."""
    new_entries: dict[str, Optional[tuple[str, str]]] = {}
    for rel, data in written.items():
        sha = git.text("hash-object", "-w", "--no-filters", "--stdin", stdin=data)
        if sha != blob_sha(data, fmt):
            raise WriteError("git", "hash do objeto gravado não confere")
        mode = index_before.get(rel, ("100644", ""))[0]
        new_entries[rel] = (mode if mode in ("100644", "100755") else "100644", sha)
    for rel in deleted:
        new_entries[rel] = None
    tmp_index = str(git.gitdir / f"zc-docs-writer-{os.getpid()}.index")
    try:
        git.run("read-tree", head, index_file=tmp_index)
        git.run("update-index", "-z", "--index-info", stdin=_index_info(new_entries, fmt), index_file=tmp_index)
        tree = git.text("write-tree", index_file=tmp_index)
    finally:
        try:
            os.unlink(tmp_index)
        except OSError:
            pass
    new = git.text("commit-tree", tree, "-p", head, "-F", "-", stdin=message.encode("utf-8"), author=author)
    if not HEX_RE.match(new):
        raise WriteError("git", "commit-tree não devolveu um commit")
    names = git.run("diff-tree", "--no-commit-id", "--name-only", "-r", "-z", head, new)
    got = {n.decode("utf-8", errors="surrogateescape") for n in names.split(b"\x00") if n}
    want = {p for p in new_entries if index_before.get(p) != new_entries[p]}
    if got != want:
        raise WriteError("git", "o commit montado não tem exatamente os caminhos da mudança")
    old_entries = {p: index_before.get(p) for p in new_entries}
    git.run("update-index", "-z", "--index-info", stdin=_index_info(new_entries, fmt))
    try:
        _update_ref(git, ref, new, head, "docs-writer: mudança de docs pelo cockpit")
    except BaseException:
        try:
            git.run("update-index", "-z", "--index-info", stdin=_index_info(old_entries, fmt))
        except WriteError:
            pass
        raise
    return new, old_entries


# ---------------------------------------------------------------- um job

def _claim(conn: sqlite3.Connection) -> Optional[sqlite3.Row]:
    conn.execute("BEGIN IMMEDIATE")
    try:
        row = conn.execute("SELECT id FROM jobs WHERE state = 'approved' AND kind = 'docs_write' "
                           "ORDER BY approved_at, id LIMIT 1").fetchone()
        if row is None:
            conn.rollback()
            return None
        now = iso(utcnow())
        n = conn.execute("UPDATE jobs SET state = 'running', started_at = ?, heartbeat_at = ? WHERE id = ? AND "
                         "state = 'approved' AND kind = 'docs_write'", (now, now, row["id"])).rowcount
        if n != 1:
            conn.rollback()
            return None
        conn.commit()
    except BaseException:
        if conn.in_transaction:
            conn.rollback()
        raise
    return conn.execute("SELECT * FROM jobs WHERE id = ?", (row["id"],)).fetchone()


def _message(ch: sqlite3.Row, meta: list[dict], job_id: int) -> str:
    first = meta[0]
    ref = first.get("id") or first.get("new_path") or first["path"]
    reason = " ".join(redact(ch["reason"]).split())[:200]
    files = sorted({m["path"] for m in meta} | {m["new_path"] for m in meta if m.get("new_path")})
    lines = [f"docs({ref}): {first['op']} via cockpit", "", f"Motivo: {reason}",
             f"Mudança: #{ch['id']} (job #{job_id})", f"Aprovado-por: {ch['decided_by'] or '-'}", "", "Arquivos:"]
    lines += [f"- {p}" for p in files[:40]]
    return "\n".join(lines) + "\n"


def apply_change(conn: sqlite3.Connection, job: sqlite3.Row, log: list[str]) -> tuple[sqlite3.Row, str, int]:
    """Grava a mudança do job. Devolve (mudança, commit, arquivos). Levanta WriteError (nada fica gravado)."""
    try:
        payload = json.loads(job["payload_json"])
    except (TypeError, ValueError):
        raise WriteError("interno", "payload ilegível") from None
    if not isinstance(payload, dict) or set(payload) != {"change_id", "plan_sha256"} \
            or not isinstance(payload["change_id"], int):
        raise WriteError("interno", "payload fora do formato do docs_write")
    ch = conn.execute("SELECT * FROM knowledge_changes WHERE id = ?", (payload["change_id"],)).fetchone()
    if ch is None:
        raise WriteError("interno", "mudança do job não existe")
    if ch["job_id"] != job["id"] or ch["state"] != "approved":
        raise WriteError("interno", "mudança não está aprovada para este job")
    try:
        meta = json.loads(ch["ops_json"])
        contents = json.loads(ch["content_json"]) if ch["content_json"] is not None else None
    except (TypeError, ValueError):
        raise WriteError("interno", "plano guardado ilegível") from None
    if contents is None:
        raise WriteError("interno", "conteúdo da mudança já foi apagado")
    plan = ko.plan_sha256(meta, contents)
    if plan != ch["plan_sha256"] or plan != payload["plan_sha256"]:
        raise WriteError("interno", "hash do plano não confere com o job (adulteração?)")
    try:
        ops = ko.concrete_ops(meta, contents)
    except ValueError as exc:
        raise WriteError("validacao", redact(str(exc))[:200]) from None
    log.append(f"mudança #{ch['id']} ({ch['project_slug']}): {len(ops)} operação(ões)")

    try:
        root = ko.repo_root(conn, ch["project_id"], ch["project_slug"])
    except ko.RepoError as exc:
        raise WriteError("repositorio", str(exc)) from None
    if str(root) != ch["repo_path"]:
        raise WriteError("repositorio", "a pasta do repositório mudou desde o pedido")
    git = Git(root)
    ref, head, fmt = preflight(git)
    check_ownership(root)
    index_before = check_clean_docs(git, root, head, fmt)
    log.append(f"repositório limpo em {head[:12]} ({ref})")

    ev = ko.evaluate(root, ops, expand=False)
    if ev.blocking:
        first = ev.errors[0] if ev.errors else {"code": "?", "path": "?", "msg": "?"}
        code = "conflito" if ev.conflict else "validacao"
        raise WriteError(code, f"{first['code']} em {first['path']}: {first['msg']}"[:300])
    for m, op in zip(meta, ev.ops):
        dest = op["new_path"] if op["op"] == "move" else op["path"]
        if op["op"] != "delete" and m.get("after_sha256") != ko.sha256(ev.changes[dest]):
            raise WriteError("interno", "conteúdo calculado difere do plano aprovado")

    files = Files(root)
    try:
        try:
            written: dict[str, bytes] = {}
            deleted: list[str] = []
            for op in ev.ops:
                if op["op"] == "create":
                    files.write(op["path"], ev.changes[op["path"]], expect_sha=None, must_exist=False)
                    written[op["path"]] = ev.changes[op["path"]]
                elif op["op"] == "update":
                    files.write(op["path"], ev.changes[op["path"]], expect_sha=op["base_sha256"], must_exist=True)
                    written[op["path"]] = ev.changes[op["path"]]
                elif op["op"] == "delete":
                    files.delete(op["path"], expect_sha=op["base_sha256"])
                    deleted.append(op["path"])
                else:
                    files.write(op["new_path"], ev.changes[op["new_path"]], expect_sha=None, must_exist=False)
                    files.delete(op["path"], expect_sha=op["base_sha256"])
                    written[op["new_path"]] = ev.changes[op["new_path"]]
                    deleted.append(op["path"])
            corpus = zk.scan(root)
            touched = set(written)
            bad = [i for i in corpus.validate(check_index=False) if i.level == "error" and i.path in touched]
            if bad:
                raise WriteError("validacao", f"{bad[0].code} em {bad[0].path} depois de gravar: {bad[0].msg}"[:300])
            index_bytes = zk.dump_index(zk.build_index(corpus)).encode("utf-8")
            if files.read(ko.INDEX_PATH) != index_bytes:
                exists = files.read(ko.INDEX_PATH) is not None
                files.write(ko.INDEX_PATH, index_bytes, expect_sha=None, must_exist=exists)
                written[ko.INDEX_PATH] = index_bytes
            sha, _ = commit(git, ref=ref, head=head, fmt=fmt, written=written, deleted=deleted,
                            index_before=index_before, message=_message(ch, meta, job["id"]), author=_author(git))
        except WriteError:
            problems = files.rollback()
            if problems:
                log.append("desfazer incompleto: " + "; ".join(problems)[:300])
            raise
        except Exception as exc:  # noqa: BLE001 - qualquer falha depois de gravar desfaz tudo
            problems = files.rollback()
            if problems:
                log.append("desfazer incompleto: " + "; ".join(problems)[:300])
            raise WriteError("interno", f"falha ao gravar ({type(exc).__name__})") from None
        files.forget()
    finally:
        files.close()
    log.append(f"commit {sha[:12]} com {len(written) + len(deleted)} caminho(s)")
    return ch, sha, len(written) + len(deleted)


def _write_log(job_id: int, lines: list[str]) -> Optional[str]:
    try:
        directory = job_log_dir()
        os.makedirs(directory, mode=0o700, exist_ok=True)
        path = os.path.join(directory, f"{int(job_id)}.log")
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(f"# job {job_id} kind=docs_write\n" + "\n".join(redact(x) for x in lines) + "\n")
        return path
    except OSError:
        return None


def _add_note(conn: sqlite3.Connection, project_id: Optional[int], body: str, severity: str) -> None:
    conn.execute("INSERT INTO events (project_id, ts, kind, severity, body) VALUES (?, ?, 'note', ?, ?)",
                 (project_id, iso(utcnow()), severity, redact(body)[:500]))


def execute(conn: sqlite3.Connection, job: sqlite3.Row) -> dict:
    log: list[str] = []
    try:
        ch, sha, n = apply_change(conn, job, log)
        ok, code, error = True, None, ""
    except WriteError as exc:
        ch = None
        ok, code, error = False, exc.code, redact(exc.msg)[:ERROR_MAX]
        log.append(f"falhou ({code}): {error}")
    except Exception as exc:  # noqa: BLE001 - o job termina failed, nunca derruba o executor
        ch = None
        ok, code, error = False, "interno", f"falha inesperada ({type(exc).__name__})"
        log.append(error)
    log_path = _write_log(job["id"], log)
    now = iso(utcnow())
    try:
        cid = json.loads(job["payload_json"]).get("change_id")
    except (TypeError, ValueError, AttributeError):
        cid = None
    row = ch or (conn.execute("SELECT * FROM knowledge_changes WHERE id = ? AND job_id = ?", (cid, job["id"])).fetchone()
                 if isinstance(cid, int) else None)
    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.execute("UPDATE jobs SET state = ?, ended_at = ?, exit_code = ?, log_path = ?, error = ? WHERE id = ? "
                     "AND state = 'running'", ("done" if ok else "failed", now, 0 if ok else 1, log_path,
                                               error or None, job["id"]))
        if row is not None and row["state"] in ko.OPEN_STATES:
            if ok:
                conn.execute("UPDATE knowledge_changes SET state = 'applied', applied_at = ?, commit_sha = ?, "
                             "content_json = NULL WHERE id = ?", (now, sha, row["id"]))
                conn.execute("INSERT INTO collect_requests (collector, requested_by, requested_at) VALUES "
                             "('knowledge', 'docs-writer', ?)", (now,))
                ko.emit(conn, "knowledge.change.applied", f"mudança de docs #{row['id']} gravada em "
                        f"{row['project_slug']}: commit {sha[:12]}, {n} caminho(s)", job_id=job["id"],
                        detail={"mudanca": row["id"], "projeto": row["project_slug"], "commit": sha, "arquivos": n})
                _add_note(conn, row["project_id"], f"job #{job['id']} docs_write done (mudança #{row['id']}, commit "
                          f"{sha[:12]}); como voltar: git revert {sha[:12]}", "info")
            else:
                conn.execute("UPDATE knowledge_changes SET state = 'failed', result_code = ?, error = ?, "
                             "content_json = NULL WHERE id = ?", (code, error, row["id"]))
                ko.emit(conn, "knowledge.change.failed", f"mudança de docs #{row['id']} não foi gravada ({code}): "
                        f"{error[:200]}", severity="aviso", job_id=job["id"],
                        detail={"mudanca": row["id"], "projeto": row["project_slug"], "codigo": code})
        if not ok:
            _add_note(conn, row["project_id"] if row is not None else job["project_id"],
                      f"job #{job['id']} docs_write failed ({code}): {error[:200]}; nada foi gravado", "warning")
        conn.commit()
    except BaseException:
        if conn.in_transaction:
            conn.rollback()
        raise
    if ok and row is not None:
        knowledge.refresh_project(conn, row["project_id"], utcnow())   # a tela vê o texto novo na hora
    return {"id": job["id"], "state": "done" if ok else "failed", "result_code": code}


def _lock():
    directory = job_log_dir()
    os.makedirs(directory, mode=0o700, exist_ok=True)
    fd = os.open(os.path.join(directory, ".docs-writer.lock"), os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(fd)
        return None
    return fd


def run_once(max_jobs: int = 1) -> list[dict]:
    migrate()
    lock = _lock()
    if lock is None:
        return []                                       # outro executor já está rodando
    conn = connect()
    out: list[dict] = []
    try:
        if ko.sync_orphaned(conn):                      # mudança aprovada cujo job terminou fora daqui
            conn.commit()
        for _ in range(max(1, max_jobs)):
            job = _claim(conn)
            if job is None:
                break
            out.append(execute(conn, job))
    finally:
        conn.close()
        os.close(lock)
    return out


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="server.docs_writer", description="Executa jobs docs_write aprovados")
    ap.add_argument("--once", action="store_true", required=True, help="processa e termina")
    ap.add_argument("--max-jobs", type=int, default=1)
    args = ap.parse_args(argv)
    _ = job_timeout("docs_write")                       # o TimeoutStartSec da unidade cobre o total
    print(json.dumps({"ran": run_once(args.max_jobs)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
