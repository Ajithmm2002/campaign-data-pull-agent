"""Manual OAuth for Google Ads ADC.
  python adc_login.py url            -> prints sign-in URL, saves PKCE verifier
  python adc_login.py exchange URL   -> exchanges the code from the redirected URL, writes ADC file
"""
import base64, hashlib, json, os, secrets, sys, urllib.parse, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
STATE_FILE = os.path.join(HERE, "pkce_state.json")
CLIENT = json.load(open(os.path.join(os.path.dirname(HERE), "client_secret.json")))["installed"]
REDIRECT = "http://localhost:8085/"
SCOPES = "https://www.googleapis.com/auth/adwords https://www.googleapis.com/auth/cloud-platform"
ADC = os.path.expanduser("~/.config/gcloud/application_default_credentials.json")

if sys.argv[1] == "url":
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(16)
    json.dump({"verifier": verifier, "state": state}, open(STATE_FILE, "w"))
    q = dict(response_type="code", client_id=CLIENT["client_id"], redirect_uri=REDIRECT, scope=SCOPES,
             state=state, access_type="offline", prompt="consent", code_challenge=challenge,
             code_challenge_method="S256")
    print(CLIENT["auth_uri"] + "?" + urllib.parse.urlencode(q))
else:
    st = json.load(open(STATE_FILE))
    params = urllib.parse.parse_qs(urllib.parse.urlparse(sys.argv[2]).query)
    if "error" in params:
        sys.exit("Google returned error: " + params["error"][0])
    if params.get("state", [""])[0] != st["state"]:
        sys.exit("State mismatch: this link is from an older sign-in.")
    data = urllib.parse.urlencode(dict(code=params["code"][0], client_id=CLIENT["client_id"],
        client_secret=CLIENT["client_secret"], redirect_uri=REDIRECT, grant_type="authorization_code",
        code_verifier=st["verifier"])).encode()
    tok = json.load(urllib.request.urlopen(CLIENT["token_uri"], data))
    if "refresh_token" not in tok:
        sys.exit("No refresh token returned: " + ", ".join(tok.keys()))
    os.makedirs(os.path.dirname(ADC), exist_ok=True)
    fd = os.open(ADC, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump({"type": "authorized_user", "client_id": CLIENT["client_id"],
                   "client_secret": CLIENT["client_secret"], "refresh_token": tok["refresh_token"],
                   "quota_project_id": CLIENT["project_id"]}, f)
    os.remove(STATE_FILE)
    print("Credentials saved to", ADC, "| scopes:", tok.get("scope"))
