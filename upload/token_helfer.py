"""YouTube-Zugang fuer einen weiteren Kanal erzeugen, ohne dass der PC die client_secret.json braucht.

Schritt 1 (url):   python -m upload.token_helfer url
                   -> druckt den Google-Anmeldelink (Weiterleitung auf http://localhost:8765, Seite laedt nicht – egal).
Schritt 2 (tausch): python -m upload.token_helfer tausch <code> <public_key_b64>
                   -> tauscht den Code gegen den Zugang und gibt ihn NUR verschluesselt (Sealed Box, PyNaCl) aus.
                      Entschluesseln kann nur, wer den passenden privaten Schluessel hat (bleibt am PC);
                      der setzt daraus das GitHub-Secret YOUTUBE_TOKEN_<KANAL>.
"""
import base64
import json
import sys
import urllib.parse

import requests

SCOPES = ["https://www.googleapis.com/auth/youtube", "https://www.googleapis.com/auth/youtube.force-ssl"]
REDIRECT = "http://localhost:8765/"


def _client():
    d = json.load(open("client_secret.json", encoding="utf-8"))
    kind = "installed" if "installed" in d else "web"
    return kind, d[kind]


def url():
    kind, c = _client()
    print("Client-Typ:", kind)
    q = {"client_id": c["client_id"], "redirect_uri": REDIRECT, "response_type": "code", "scope": " ".join(SCOPES),
         "access_type": "offline", "prompt": "consent select_account", "include_granted_scopes": "true"}
    print("ANMELDELINK:", "https://accounts.google.com/o/oauth2/auth?" + urllib.parse.urlencode(q))


def tausch(code, pub_b64):
    from nacl.public import PublicKey, SealedBox
    _, c = _client()
    r = requests.post(c.get("token_uri", "https://oauth2.googleapis.com/token"), data={
        "code": urllib.parse.unquote(code), "client_id": c["client_id"], "client_secret": c["client_secret"],
        "redirect_uri": REDIRECT, "grant_type": "authorization_code"}, timeout=30)
    if r.status_code != 200:
        sys.exit(f"Tausch fehlgeschlagen: {r.status_code} {r.json().get('error')}")
    t = r.json()
    if not t.get("refresh_token"):
        sys.exit("Kein refresh_token erhalten (Zugriff vorher in myaccount.google.com/permissions entfernen und neu anmelden).")
    # Format wie google.oauth2.credentials.Credentials.to_json() -> passt zu upload/youtube_auth.py
    tok = {"token": t["access_token"], "refresh_token": t["refresh_token"], "token_uri": c.get("token_uri", "https://oauth2.googleapis.com/token"),
           "client_id": c["client_id"], "client_secret": c["client_secret"], "scopes": SCOPES, "universe_domain": "googleapis.com"}
    # Kanal zur Kontrolle (Name ist nicht geheim)
    me = requests.get("https://www.googleapis.com/youtube/v3/channels?part=snippet&mine=true",
                      headers={"Authorization": f"Bearer {t['access_token']}"}, timeout=30).json()
    for it in me.get("items", []):
        print("KANAL:", it["id"], it["snippet"]["title"])
    box = SealedBox(PublicKey(base64.b64decode(pub_b64)))
    print("VERSCHLUESSELT:", base64.b64encode(box.encrypt(json.dumps(tok).encode())).decode())


if __name__ == "__main__":
    if sys.argv[1] == "url":
        url()
    else:
        tausch(sys.argv[2], sys.argv[3])
