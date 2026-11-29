"""Web push: ring the browser even when the tab is closed."""

import base64
import json
import logging
from pathlib import Path
from typing import Optional

from cryptography.hazmat.primitives import serialization
from py_vapid import Vapid
from pywebpush import WebPushException, webpush
from sqlmodel import select

from . import db
from .models import PushSubscription
from .settings_repo import get_settings

log = logging.getLogger(__name__)

KEY_DIR = Path(__file__).resolve().parents[1]
PRIVATE_FILE = "vapid_private.pem"
PUBLIC_FILE = "vapid_public.txt"
CLAIMS = {"sub": "mailto:admin@localhost"}


def load_or_create_vapid(key_dir: Optional[Path] = None) -> tuple[str, str]:
    key_dir = Path(key_dir or KEY_DIR)
    priv, pub = key_dir / PRIVATE_FILE, key_dir / PUBLIC_FILE
    if not priv.exists() or not pub.exists():
        v = Vapid()
        v.generate_keys()
        v.save_key(str(priv))
        raw = v.public_key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
        pub.write_text(base64.urlsafe_b64encode(raw).rstrip(b"=").decode())
    return str(priv), pub.read_text().strip()


def send_ring_push(call_id: int, task_title: Optional[str]) -> None:
    priv, _ = load_or_create_vapid(KEY_DIR)
    with db.session_scope() as s:
        agent = get_settings(s).agent_name
        subs = s.exec(select(PushSubscription)).all()
        payload = json.dumps({"call_id": call_id, "title": f"{agent} is calling", "body": task_title or "Incoming call"})
        for sub in subs:
            try:
                webpush(
                    subscription_info={"endpoint": sub.endpoint, "keys": {"p256dh": sub.p256dh, "auth": sub.auth}},
                    data=payload,
                    vapid_private_key=priv,
                    vapid_claims=dict(CLAIMS),
                    ttl=60,
                    timeout=10,
                )
            except WebPushException as e:
                status = getattr(e.response, "status_code", None)
                if status in (404, 410):
                    s.delete(sub)
                    s.commit()
                else:
                    log.warning("push to %s failed: %s", sub.endpoint[:40], e)
            except Exception:
                log.exception("push failed")
