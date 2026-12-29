"""Web push, so an alert reaches a phone even when the app is closed."""
import base64
import json
import logging

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from pywebpush import WebPushException, webpush

from . import config, text

log = logging.getLogger("nivas.push")


class Push:
    def __init__(self, store) -> None:
        self.store, self.path = store, config.DATA / "vapid.pem"
        if not self.path.exists():
            key = ec.generate_private_key(ec.SECP256R1())
            self.path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
            self.path.chmod(0o600)
        key = serialization.load_pem_private_key(self.path.read_bytes(), None)
        raw = key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
        self.public = base64.urlsafe_b64encode(raw).rstrip(b"=").decode()

    def send(self, alert: dict) -> int:
        """Blocking, so call it from a thread. Returns how many were delivered."""
        n = 0
        for lang, sub in self.store.subscribers(alert["to"]):
            sub = json.loads(sub)
            body = {"title": text.say("alert", alert["key"], lang, **alert["params"]), "level": alert["level"], "id": alert["id"]}
            try:
                webpush(sub, json.dumps(body, ensure_ascii=False), vapid_private_key=str(self.path),
                        vapid_claims={"sub": "mailto:nivas@example.com"}, ttl=300, headers={"Urgency": "high"}, timeout=8)
                n += 1
            except WebPushException as e:
                if e.response is not None and e.response.status_code in (404, 410):
                    self.store.unsubscribe(sub["endpoint"])
                else:
                    log.warning("push failed: %s", e)
            except Exception as e:  # a bad subscription must never stop the others
                log.warning("push failed: %s", type(e).__name__)
        return n
