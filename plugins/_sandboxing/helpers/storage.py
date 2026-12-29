"""Immutable image preparation, sparse guest storage, UID leases and binding ACLs."""
from __future__ import annotations

import collections
import contextlib
import errno
import fcntl
import functools
import grp
import os
from pathlib import Path
import pwd
import stat
import struct
import subprocess
import sys

from helpers.sandbox_types import SandboxError


def walk(root: Path):
    yield root
    for directory, dirs, files in os.walk(root, followlinks=False):
        for name in dirs + files:
            yield Path(directory) / name


def lease_uid(registry: Path, owner: Path) -> int:
    """Persistent leases are never recycled: stopped guests also own private files."""
    if os.geteuid() != 0:
        raise PermissionError('PRoot sandbox management needs root to assign separate Linux users; run A0 in Docker')
    registry.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (registry / '.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        occupied = set()
        for record in registry.iterdir():
            if record.name.isdigit() and 20000 <= int(record.name) < 60000:
                identity = int(record.name)
                if record.read_text() == str(owner):
                    return identity
                occupied.add(identity)
        occupied.update(entry.pw_uid for entry in pwd.getpwall())
        occupied.update(entry.gr_gid for entry in grp.getgrall())
        occupied.update(entry.pw_gid for entry in pwd.getpwall())
        for process in Path('/proc').iterdir():
            if process.name.isdigit():
                try:
                    for line in (process / 'status').read_text().splitlines():
                        if line.startswith(('Uid:', 'Gid:', 'Groups:')):
                            occupied.update(map(int, line.split()[1:]))
                except (FileNotFoundError, ProcessLookupError):
                    pass
        for uid in range(20000, 60000):
            record = registry / str(uid)
            # An unrelated live process must never become part of an A0 UID group.
            if uid in occupied:
                continue
            with record.open('x') as handle:
                handle.write(str(owner))
                handle.flush()
                os.fsync(handle.fileno())  # a sandbox whose record a power cut emptied could never start again
            record.chmod(0o600)
            return uid
    raise RuntimeError('No sandbox UIDs available')


def prepare(root: Path, control: Path, uid: int) -> None:
    """Only allocate the upper directory and its controls for a new guest."""
    for path in (root, control, control / 'whiteouts'):
        path.mkdir(mode=0o700)
        os.chown(path, uid, uid)
    lock = control / 'lock'
    lock.touch(mode=0o600)
    os.chown(lock, uid, uid)


def freeze(root: Path) -> None:
    """Only image-import/build code calls this, before publishing the immutable base."""
    aliases = collections.defaultdict(list)
    for path in walk(root):
        info = path.lstat()
        os.chown(path, 0, 0, follow_symlinks=False)
        if stat.S_ISREG(info.st_mode):
            if info.st_nlink > 1:
                aliases[info.st_ino].append(os.fsencode('/' + str(path.relative_to(root))))
            path.chmod((stat.S_IMODE(info.st_mode) & 0o755) | 0o444 | ((info.st_mode & 0o100) >> 6))
        elif stat.S_ISDIR(info.st_mode):
            path.chmod((stat.S_IMODE(info.st_mode) | 0o755) & ~0o022)
        elif not stat.S_ISLNK(info.st_mode):
            path.chmod(stat.S_IMODE(info.st_mode) & ~0o022)
    index = root.parent / 'overlay-links'
    index.mkdir(exist_ok=True)
    index.chmod(0o755)
    for inode, paths in aliases.items():
        if len(paths) > 1:
            entry = index / str(inode)
            entry.write_bytes(b'\0'.join(paths) + b'\0')
            entry.chmod(0o444)


def adopt(root: Path, control: Path, uid: int) -> None:
    """Existing disk roots are already private: retain every file and ownership access."""
    for path in walk(root):
        os.chown(path, uid, uid, follow_symlinks=False)
    root.chmod(0o700)
    control.mkdir(mode=0o700, exist_ok=True)
    (control / 'aliases').mkdir(exist_ok=True)
    (control / 'lock').touch()
    for path in walk(control):
        os.chown(path, uid, uid, follow_symlinks=False)


def prepare_workspace(path: Path, seed: Path | None = None, *, gid: int | None = None, mode=0o770) -> bool:
    """Publish once, with creation credentials local to a child process."""
    try:
        os.close(open_directory(path))
        return False
    except FileNotFoundError:
        pass
    script = Path(__file__).with_name('binding_directory.py')
    command = [sys.executable, '-I', str(script), str(path), oct(mode)]
    if seed is not None:
        command.append(str(seed))
    result = subprocess.run(command, group=gid, umask=0, capture_output=True, text=True)
    if result.returncode not in (0, errno.EEXIST):
        raise OSError(f'Cannot create sandbox directory {path}: {result.stderr.strip()}')
    os.close(open_directory(path))
    return result.returncode == 0


def adopt_binding(path: Path, gid: int, mode: int, *, uid: int | None = None, child_gid: int | None = None,
                  leased_only=False) -> bool:
    """Hand a kept managed directory to its current guest when its Linux group is not the leased one.

    A recreated container or a restored backup keeps the files while the leases start over.
    leased_only limits this to groups from the lease range, for folders a user may own.
    """
    fd = open_directory(path)
    try:
        root = f'/proc/self/fd/{fd}'
        group = os.fstat(fd).st_gid
        if group == gid or _has_acl(root) or leased_only and not 20000 <= group < 60000:
            return False
        if child_gid is not None:
            def own(child, _path, info):
                if child != fd and not (stat.S_ISREG(info.st_mode) and info.st_nlink > 1):
                    os.chown(f'/proc/self/fd/{child}', -1 if uid is None else uid, child_gid)
            _visit_tree(fd, path, own, children_first=True)
        # The top directory changes last: an interrupted pass is repeated on the next launch.
        os.chown(root, -1, gid)
        os.chmod(root, mode)
        return True
    finally:
        os.close(fd)


def link_sandbox_data(link: Path, data: Path) -> None:
    target = Path(os.path.relpath(data, link.parent))
    try:
        link.symlink_to(target, target_is_directory=True)
    except FileExistsError:
        if not link.is_symlink() or link.readlink() != target:
            raise SandboxError(f"Sandbox data shortcut already exists with different contents: {link}") from None


def _open(path: Path, *, create_dirs: bool = False) -> int:
    fd = os.open('/', os.O_PATH | os.O_DIRECTORY)
    try:
        for part in path.parts[1:]:
            flags = os.O_PATH | os.O_NOFOLLOW
            try:
                next_fd = os.open(part, flags, dir_fd=fd)
            except FileNotFoundError:
                if not create_dirs:
                    raise
                try:
                    os.mkdir(part, mode=0o755, dir_fd=fd)
                except FileExistsError:
                    pass
                next_fd = os.open(part, flags | os.O_DIRECTORY, dir_fd=fd)
            os.close(fd); fd = next_fd
            if stat.S_ISLNK(os.fstat(fd).st_mode):
                raise PermissionError('Refusing a symlink in a binding source')
        return fd
    except BaseException:
        os.close(fd)
        raise


def open_directory(path: Path) -> int:
    fd = _open(path)
    if not stat.S_ISDIR(os.fstat(fd).st_mode):
        os.close(fd)
        raise NotADirectoryError(str(path))
    return fd


def _has_acl(path, name='access'):
    try:
        os.getxattr(path, 'system.posix_acl_' + name)
        return True
    except OSError as exc:
        if exc.errno in (errno.ENODATA, errno.ENOTSUP):
            return False
        raise


def _mode_allows(fd, uid, bits):
    info = os.fstat(fd)
    if info.st_uid == uid:
        return (info.st_mode >> 6) & bits == bits
    if _has_acl(f'/proc/self/fd/{fd}'):
        return False
    shift = 3 if info.st_gid == uid else 0
    return (info.st_mode >> shift) & bits == bits


def _acl(fd: int, uid: int, permissions: str, *, default=False, augment=False, who='user') -> None:
    # Descriptor paths pin the inode: a concurrent guest rename cannot redirect ACL changes.
    import ctypes
    library = ctypes.CDLL('libacl.so.1', use_errno=True)
    library.acl_get_file.argtypes = [ctypes.c_char_p, ctypes.c_int]
    library.acl_get_file.restype = ctypes.c_void_p
    library.acl_to_text.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    library.acl_to_text.restype = ctypes.c_void_p
    library.acl_from_text.argtypes = [ctypes.c_char_p]
    library.acl_from_text.restype = ctypes.c_void_p
    library.acl_set_file.argtypes = [ctypes.c_char_p, ctypes.c_int, ctypes.c_void_p]
    library.acl_free.argtypes = [ctypes.c_void_p]
    path = f'/proc/self/fd/{fd}'.encode()
    kind = 0x4000 if default else 0x8000
    original = library.acl_get_file(path, kind)
    text = ''
    if not original and ctypes.get_errno() not in (errno.ENODATA, errno.ENOTSUP):
        raise OSError(ctypes.get_errno(), 'Cannot read sandbox binding ACL', os.fsdecode(os.readlink(path)))
    if original:
        buffer = library.acl_to_text(original, None)
        if buffer:
            text = ctypes.string_at(buffer).decode(); library.acl_free(buffer)
        library.acl_free(original)
    entries = [line.split()[0] for line in text.splitlines() if line and not line.startswith('#')]
    if not entries:
        mode = os.fstat(fd).st_mode
        entries = [f'{label}::' + ''.join(c if mode & (bit << shift) else '-' for c,bit in [('r',4),('w',2),('x',1)])
                   for label,shift in [('user',6),('group',3),('other',0)]]
    old_mask = next((line.split(':')[2] for line in entries if line.startswith('mask:')), 'rwx')
    principal = f'{who}:{uid}:'
    if augment:
        previous = next((line.split(':')[2] for line in entries if line.startswith(principal)), '')
        permissions = ''.join(c if c in permissions or c in previous and c in old_mask else '-' for c in 'rwx')
    updated = []
    for line in entries:
        if line.startswith(('mask:', principal)):
            continue
        label, identifier, perms = line.split(':')
        if label == 'group' or label == 'user' and identifier:
            perms = ''.join(c if c in old_mask else '-' for c in perms)
        updated.append(f'{label}:{identifier}:{perms}')
    updated.append(principal + permissions)
    mask = set(permissions)
    for line in updated:
        label, identifier, perms = line.split(':')
        if label == 'group' or label == 'user' and identifier:
            mask.update(perms)
    updated.append('mask::' + ''.join(c if c in mask else '-' for c in 'rwx'))
    acl = library.acl_from_text(('\n'.join(updated) + '\n').encode())
    if not acl:
        raise OSError(ctypes.get_errno(), 'Invalid sandbox access ACL')
    try:
        if library.acl_set_file(path, kind, acl):
            raise OSError(ctypes.get_errno(), 'Cannot grant sandbox binding access via ACL', os.fsdecode(os.readlink(path)))
    finally:
        library.acl_free(acl)


def traverse(path: Path, uid: int, *, root: Path) -> None:
    for parent in (*reversed(path.parents), path):
        if parent != root and root not in parent.parents:
            continue
        fd = _open(parent)
        try:
            if not _mode_allows(fd, uid, 1):
                _acl(fd, uid, '--x', augment=True)
        finally:
            os.close(fd)


def _visit_tree(root_fd, path, apply, *, children_first=False):
    def visit(fd, logical):
        info = os.fstat(fd)
        if not (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode)):
            return
        if not children_first:
            apply(fd, logical, info)
        if stat.S_ISDIR(info.st_mode):
            directory = os.open('.', os.O_RDONLY | os.O_DIRECTORY, dir_fd=fd)
            try:
                for name in os.listdir(directory):
                    try:
                        child = os.open(name, os.O_PATH | os.O_NOFOLLOW, dir_fd=directory)
                    except FileNotFoundError:
                        continue
                    try:
                        visit(child, logical / name)
                    finally:
                        os.close(child)
            finally:
                os.close(directory)
        if children_first:
            apply(fd, logical, info)
    visit(root_fd, path)


def _legacy_grants(fd, users, group):
    """Only convert ACLs whose group mode already equals the old guests' effective access."""
    lines = subprocess.check_output(
        ['getfacl', '-cnEp', f'/proc/self/fd/{fd}'], pass_fds=(fd,), text=True,
    ).splitlines()
    access = dict(line.rsplit(':', 1) for line in lines if line and not line.startswith('default:'))
    mask = access.get('mask:')
    named = {who for who in access if not who.endswith(':')}
    if not mask or named.isdisjoint(users) or named - users - {group}:
        return False
    effective = set(mask) - {'-'}
    if any(not effective.issubset(access[who]) for who in named):
        return False

    defaults = {line.removeprefix('default:') for line in lines if line.startswith('default:')}
    if not defaults:
        return True
    # The old manager seeded defaults from the directory mode after granting guest access.
    stock = {'user::rwx', 'group::rwx', 'mask::rwx', f"other::{access['other:']}"}
    stock.update(f'{who}:rwx' for who in named)
    return access['user:'] == 'rwx' and defaults == stock


def migrate_shared_group(path: Path, gid: int, registry: Path, *, recursive=False) -> None:
    """Convert traversal on the common parent or read/write access in the built-in exchange."""
    fd = open_directory(path)
    try:
        root = f'/proc/self/fd/{fd}'
        if not _has_acl(root):
            return
        with (registry / str(gid)).open('rb') as lease:
            fcntl.flock(lease, fcntl.LOCK_EX)
            users = {f'user:{p.name}' for p in registry.iterdir() if p.name.isdecimal()}
            group = f'group:{gid}'
            required = 0o070 if recursive else 0o010
            info = os.fstat(fd)
            if info.st_gid and f'user:{info.st_gid}' not in users:
                return
            if info.st_mode & 0o070 != required or not _legacy_grants(fd, users, group):
                return

            def convert(child, _path, info):
                target = f'/proc/self/fd/{child}'
                if info.st_gid not in (0, gid) and f'user:{info.st_gid}' not in users:
                    return
                if not info.st_mode & 0o070:
                    return
                if stat.S_ISREG(info.st_mode) and (info.st_nlink > 1 or info.st_mode & 0o6000
                                                   or 'security.capability' in os.listxattr(target)):
                    return
                if child != fd and (not _has_acl(target) or not _legacy_grants(child, users, group)):
                    return
                os.chown(target, -1, gid)
                if _has_acl(target, 'default'):
                    os.removexattr(target, 'system.posix_acl_default')
                # Linux keeps the ACL mask as the group mode when removing the access ACL.
                os.removexattr(target, 'system.posix_acl_access')

            if recursive:
                _visit_tree(fd, path, convert, children_first=True)
            else:
                convert(fd, path, info)
    finally:
        os.close(fd)


def grant_worker_input(path: Path, uid: int, *, root: Path) -> None:
    """Private worker requests are replaced by the manager while the guest runs."""
    traverse(path.parent, uid, root=root)

    def apply(fd, logical, info):
        is_dir = stat.S_ISDIR(info.st_mode)
        execute = is_dir or bool(info.st_mode & 0o111)
        bits = 4 | int(execute)
        if _mode_allows(fd, uid, bits):
            return
        permissions = 'r-x' if execute else 'r--'
        _acl(fd, uid, permissions)
        if is_dir:
            _acl(fd, uid, 'r-x', default=True)

    fd = _open(path)
    try:
        _visit_tree(fd, path, apply)
    finally:
        os.close(fd)


@functools.lru_cache(maxsize=1024)  # a tree repeats a handful of distinct ACLs
def _missing(raw: bytes, grants: tuple) -> dict[tuple[int, int], int]:
    """The grants an ACL lacks, counting its mask."""
    entries = list(struct.iter_unpack('<HHI', raw[4:]))  # tag 2 is a named user, 8 a named group, 16 the mask
    mask = next((perm for tag, perm, _ in entries if tag == 16), 7)
    # A named user is matched before any group: a guest's narrower entry would hide the shared grant from it.
    shared = max((bits for (tag, _), bits in grants if tag == 8), default=0)
    wanted = {(2, ident): shared for tag, _, ident in entries if tag == 2 and 20000 <= ident < 60000} | dict(grants)
    held = {(tag, ident): perm & mask for tag, perm, ident in entries}
    return {who: bits for who, bits in wanted.items() if held.get(who, 0) & bits != bits}


def _mode_acl(mode: int, grants: dict[tuple[int, int], int]) -> bytes:
    """The ACL of an entry that has only mode bits, with named users and groups added."""
    group = mode >> 3 & 7
    mask = group
    for bits in grants.values():
        mask |= bits
    named = [(tag, bits, ident) for (tag, ident), bits in sorted(grants.items())]
    entries = [(1, mode >> 6 & 7, 0xFFFFFFFF), *(entry for entry in named if entry[0] == 2),
               (4, group, 0xFFFFFFFF), *(entry for entry in named if entry[0] == 8),
               (16, mask, 0xFFFFFFFF), (32, mode & 7, 0xFFFFFFFF)]
    return struct.pack('<I', 2) + b''.join(struct.pack('<HHI', *entry) for entry in entries)


def _grant(target: str, info: os.stat_result, grants: dict[tuple[int, int], int], kind: str) -> None:
    name = 'system.posix_acl_' + kind
    try:
        raw = os.getxattr(target, name, follow_symlinks=False)
    except OSError as exc:
        if exc.errno != errno.ENODATA:
            raise
        # The common case needs no merge: write the mode bits and the grants in one call.
        os.setxattr(target, name, _mode_acl(info.st_mode, grants), follow_symlinks=False)
        return
    missing = _missing(raw, tuple(grants.items()))
    if missing:
        fd = os.open(target, os.O_PATH | os.O_NOFOLLOW)
        try:
            for (tag, ident), bits in missing.items():
                _acl(fd, ident, ''.join(c if bits & bit else '-' for c, bit in (('r', 4), ('w', 2), ('x', 1))),
                     default=kind == 'default', who='group' if tag == 8 else 'user')
        finally:
            os.close(fd)


@contextlib.contextmanager
def _keeps_host_permissions():
    """Pass over an entry that vanished or takes no access rule."""
    try:
        yield
    except OSError as exc:
        if exc.errno not in (errno.ENOENT, errno.ENOTDIR, errno.ENOTSUP, errno.EROFS, errno.EPERM, errno.EACCES,
                             errno.ENOSPC):
            raise


def _private_key(target: str, info: os.stat_result) -> bool:
    if info.st_mode & 0o007 or info.st_size > 65536:
        return False
    fd = os.open(target, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        head = os.read(fd, 64)
    finally:
        os.close(fd)
    return head.startswith(b'-----BEGIN ') and b'PRIVATE KEY-----' in head


def grant_binding(path: Path, gid: int, *, root: Path, skip=()) -> None:
    """Let guests read and write a user folder through their common group, now and for files created there later.

    The folder's owner keeps the same access, so host edits never need another user's files unlocked.
    Managed trees named in skip keep their own ownership. A live folder changes during the walk: an entry
    that vanishes, or takes no access rule as on a read-only mount, a filesystem without ACLs or a full
    ACL, keeps its host permissions and the walk goes on. So do private keys and .ssh folders: ssh refuses
    them once anyone but their owner has access.
    """
    skip = {str(item) for item in skip}
    for parent in reversed(path.parents):
        if parent == root or root in parent.parents:
            with _keeps_host_permissions():
                info = parent.lstat()
                # Reaching the folder needs no rule where the mode already lets everyone through.
                if _has_acl(parent) or not info.st_mode & 1:
                    _grant(str(parent), info, {(8, gid): info.st_mode & 7 | 1}, 'access')

    def visit(directory, logical):
        base = f'/proc/self/fd/{directory}'
        # Entry names resolve under the pinned directory; a swapped-in symlink is never followed.
        with os.scandir(directory) as scan:
            entries = list(scan)
        for entry in entries:
            child = f'{logical}/{entry.name}'
            if child in skip or entry.name == '.ssh':
                continue
            with _keeps_host_permissions():
                info = entry.stat(follow_symlinks=False)
                apply(f'{base}/{entry.name}', info)
                if stat.S_ISDIR(info.st_mode):
                    fd = os.open(entry.name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=directory)
                    try:
                        visit(fd, child)
                    finally:
                        os.close(fd)

    def apply(target, info):
        is_dir = stat.S_ISDIR(info.st_mode)
        if not is_dir and (not stat.S_ISREG(info.st_mode) or info.st_nlink > 1 or _private_key(target, info)):
            return
        bits = 6 | int(is_dir or bool(info.st_mode & 0o111))
        _grant(target, info, {who: bits for who in principals if who != (2, info.st_uid)}, 'access')
        if is_dir:
            _grant(target, info, dict.fromkeys(principals, 7), 'default')

    pinned = open_directory(path)
    try:
        info = os.fstat(pinned)
        principals = {(8, gid)} | ({(2, info.st_uid)} - {(2, 0)})
        with _keeps_host_permissions():
            apply(f'/proc/self/fd/{pinned}/.', info)
            fd = os.open('.', os.O_RDONLY | os.O_DIRECTORY, dir_fd=pinned)
            try:
                visit(fd, str(path))
            finally:
                os.close(fd)
    finally:
        os.close(pinned)


def grant_binding_apart(path: Path, gid: int, *, root: Path, skip=()) -> None:
    """Run grant_binding in its own process.

    The walk makes several short system calls per file. Inside Agent Zero each of them waits for the
    interpreter lock, so other busy threads, as after a restart, stretch seconds into minutes.
    """
    result = subprocess.run(
        [sys.executable, '-m', __name__, str(path), str(gid), str(root), *map(str, skip)],
        cwd=Path(__file__).resolve().parents[3], capture_output=True, text=True,
    )
    if result.returncode:
        raise OSError(f'Cannot open {path} to sandboxes: {result.stderr.strip()}')


def ensure_base(root: Path) -> None:
    with (root.parent / '.cow.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        marker = root.parent / '.overlay-ready'
        if not marker.exists():
            freeze(root)
            marker.touch(mode=0o600)


def private_bytes(root: Path, uid: int | None) -> int:
    seen = set()
    total = 0
    for path in walk(root):
        try:
            info = path.lstat()
        except FileNotFoundError:
            continue
        key = (info.st_dev, info.st_ino)
        if key in seen:
            continue
        seen.add(key)
        if uid and stat.S_ISREG(info.st_mode) and info.st_uid == 0 and info.st_nlink > 1:
            continue
        total += info.st_blocks * 512
    return total


if __name__ == '__main__':
    target, group, top, *kept = sys.argv[1:]
    try:
        grant_binding(Path(target), int(group), root=Path(top), skip=kept)
    except OSError as exc:
        sys.exit(str(exc))
