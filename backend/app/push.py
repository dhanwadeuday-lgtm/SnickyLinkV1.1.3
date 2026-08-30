"""FCM HTTP v1 push delivery. No message content is ever used for chat pushes."""
import json, os, time, urllib.request
from .config import settings
from . import models

def _access_token():
    if not settings.FCM_SERVICE_ACCOUNT_JSON or not settings.FCM_PROJECT_ID:
        return None
    try:
        from google.oauth2 import service_account
        from google.auth.transport.requests import Request
        info=json.loads(settings.FCM_SERVICE_ACCOUNT_JSON)
        creds=service_account.Credentials.from_service_account_info(
            info, scopes=["https://www.googleapis.com/auth/firebase.messaging"])
        creds.refresh(Request())
        return creds.token
    except Exception:
        return None

def send_fcm(token, title, body, data=None):
    token_access=_access_token()
    if not token_access: return False
    payload={"message":{"token":token,"notification":{"title":title,"body":body},
                         "data":{str(k):str(v) for k,v in (data or {}).items()}}}
    req=urllib.request.Request(
        f"https://fcm.googleapis.com/v1/projects/{settings.FCM_PROJECT_ID}/messages:send",
        data=json.dumps(payload).encode(),
        headers={"Authorization":f"Bearer {token_access}","Content-Type":"application/json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r: return 200 <= r.status < 300
    except Exception:
        return False

def deliver_notification(db, notification_id):
    n=db.get(models.Notification, notification_id)
    if not n: return
    tokens=db.query(models.PushToken).filter_by(user_id=n.user_id).all()
    if not tokens or not settings.PUSH_ENABLED: return
    for t in tokens:
        send_fcm(t.token, n.title, n.body, {"notification_id":n.id,"kind":n.kind})
