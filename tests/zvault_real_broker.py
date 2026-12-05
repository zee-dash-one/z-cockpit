"""Sobe um broker REAL do zvault num diretório temporário, para o teste de integração do cockpit.

Roda com /usr/bin/python3 (que tem python3-cryptography); o cockpit em si não importa o zvault.
Uso: zvault_real_broker.py <z-vault repo> <workdir> <socket> <token_out> <ready_file>

Tudo é sintético: senha de teste, valores de teste, cofre em <workdir>. O consumer_token vai para <token_out>
(0400), nunca para stdout. Para quando o processo recebe SIGTERM.
"""

import base64
import os
import signal
import sys
import threading

repo, workdir, sock, token_out, ready = sys.argv[1:6]
sys.path.insert(0, repo)

from zvault import crypto, keys as keysmod  # noqa: E402
from zvault.api import Vault  # noqa: E402
from zvault.broker import Broker, b64, request  # noqa: E402

PASS = "synthetic-pass-123"
VALUES = {
    ("alpha", "dev", "API_KEY"): "SYNTH-COCKPIT-dev-5e1f",
    ("alpha", "homol", "API_KEY"): "SYNTH-COCKPIT-homol-77aa",
    ("alpha", "prod", "API_KEY"): "SYNTH-COCKPIT-prod-c0fe",
}

os.umask(0o077)
crypto.SCRYPT_N = 2 ** 14
vdir = os.path.join(workdir, "vault")
os.mkdir(vdir, 0o700)
keys_path, db_path = os.path.join(vdir, "keys.enc"), os.path.join(vdir, "vault.db")
keysmod.init(keys_path, PASS)
k = keysmod.unlock(keys_path, PASS)
data_key, tok = bytes(k.data_key), crypto.consumer_token(k.admin_key)
with Vault(db_path, k, actor="seed") as v:
    for (ns, env, key), val in VALUES.items():
        v.put(ns, env, key, val)

fd = os.open(token_out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o400)
os.write(fd, base64.b64encode(tok) + b"\n")
os.close(fd)

me = os.getuid()
b = Broker(db_path, admin_uids=[me], consumer_uids=[me], idle_seconds=600)
stop, up = threading.Event(), threading.Event()
signal.signal(signal.SIGTERM, lambda *_: stop.set())
t = threading.Thread(target=b.serve, args=(sock,), kwargs={"stop": stop, "poll": 0.05, "ready": up}, daemon=True)
t.start()
up.wait(5)
r = request(sock, {"op": "unlock", "data_key": b64(data_key), "consumer_token": b64(tok)})
del data_key, tok
with open(ready, "w") as fh:
    fh.write("ok" if r.get("ok") else "fail")
stop.wait()
t.join(5)
