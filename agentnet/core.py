"""Keys, signing and the hash-chained audit log."""
import hashlib, json, sqlite3, time, uuid
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.exceptions import InvalidSignature

def canon(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()

def digest(obj) -> str:
    return hashlib.sha256(canon(obj)).hexdigest()

def agent_id(pub_hex: str) -> str:
    """The ID is derived from the key, so nobody can claim another agent's ID."""
    return "agent:" + hashlib.sha256(bytes.fromhex(pub_hex)).hexdigest()[:16]

class Key:
    def __init__(self):
        self._key = Ed25519PrivateKey.generate()
        self.pub = self._key.public_key().public_bytes_raw().hex()

    def sign(self, obj) -> str:
        return self._key.sign(canon(obj)).hex()

def verify(pub_hex: str, obj, sig: str) -> bool:
    try:
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(pub_hex)).verify(bytes.fromhex(sig), canon(obj))
        return True
    except (InvalidSignature, ValueError):
        return False

class Ledger:
    def __init__(self, path=":memory:", reset=True):
        self.db = sqlite3.connect(path)
        if reset:
            self.db.execute("DROP TABLE IF EXISTS log")
        self.db.execute("CREATE TABLE IF NOT EXISTS log(seq INTEGER PRIMARY KEY, body TEXT, prev TEXT, hash TEXT)")
        self.head = "0" * 64

    def add(self, event: str, who: str, why: str):
        body = {"time": round(time.time(), 3), "event": event, "who": who, "why": why}
        new = digest([self.head, body])
        with self.db:
            self.db.execute("INSERT INTO log(body,prev,hash) VALUES(?,?,?)", (json.dumps(body), self.head, new))
        self.head = new

    def rows(self):
        return [(json.loads(b), p, h) for b, p, h in self.db.execute("SELECT body,prev,hash FROM log ORDER BY seq")]

    def verify_chain(self, expected_head=None) -> bool:
        head = "0" * 64
        for body, prev, stored in self.rows():
            if prev != head or digest([prev, body]) != stored:
                return False
            head = stored
        return expected_head in (None, head)

def envelope(key: Key, sender: str, to: str, action: str, payload: dict, ttl=60) -> dict:
    msg = {"from": sender, "to": to, "action": action, "payload": payload,
           "nonce": uuid.uuid4().hex, "expires": time.time() + ttl}
    return {**msg, "sig": key.sign(msg)}
