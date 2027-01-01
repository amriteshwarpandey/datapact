"""Stride Health, a pretend third-party application that gets its data through DataPact.

    cd backend && uv run uvicorn --app-dir ../examples demo_app:app --port 9100

Open http://localhost:9100, connect, then revoke the consent in DataPact and press "Read again".
"""

import base64
import hashlib
import html
import os
import secrets
from urllib.parse import urlencode

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse

API = os.environ.get("DATAPACT_URL", "http://localhost:8000")  # as the browser sees it
DATA_API = os.environ.get("DATAPACT_INTERNAL_URL", API)  # as this server sees it
CLIENT = ("app_demo_health", "dps_demo-secret-for-local-use-only")
RETURN_TO = "http://localhost:9100/callback"
app = FastAPI()
pending: dict[str, str] = {}  # state -> code verifier
session: dict[str, str] = {}  # one visitor is enough for a demo


def page(content: str) -> HTMLResponse:
    return HTMLResponse(
        "<title>Stride Health</title><body style='font:18px/1.6 system-ui;max-width:38rem;margin:4rem auto;padding:0 1rem'>"
        f"<h1>Stride Health</h1>{content}"
    )


@app.get("/")
def home():
    if "access_token" not in session:
        return page("<p>We need a little data to build your training plan.</p><p><a href='/connect'>Connect with DataPact</a></p>")
    rows = ""
    for resource in ("profile", "activity", "location"):
        answer = call(resource)
        text = answer.json().get("data") if answer.is_success else answer.json()["error"]["message"]
        rows += f"<h3>{resource}: {answer.status_code}</h3><pre>{html.escape(str(text))}</pre>"
    return page(f"{rows}<p><a href='/'>Read again</a></p><p><a href='/connect'>Ask for consent again</a></p>")


def call(resource: str) -> httpx.Response:
    def get():
        return httpx.get(f"{DATA_API}/api/v1/data/{resource}", headers={"Authorization": f"Bearer {session['access_token']}"})

    answer = get()
    if answer.status_code == 401:  # the access token is only valid for five minutes
        renewed = httpx.post(
            f"{DATA_API}/api/v1/oauth/token", auth=CLIENT,
            data={"grant_type": "refresh_token", "refresh_token": session["refresh_token"]},
        )  # fmt: skip
        if renewed.is_success:
            session.update(renewed.json())
            answer = get()
    return answer


@app.get("/connect")
def connect():
    state, verifier = secrets.token_urlsafe(16), secrets.token_urlsafe(48)
    pending[state] = verifier
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    query = {
        "response_type": "code", "client_id": CLIENT[0], "redirect_uri": RETURN_TO, "state": state,
        "scope": "profile:read activity:read location:read", "purpose": "Build a training plan",
        "code_challenge": challenge, "code_challenge_method": "S256",
    }  # fmt: skip
    return RedirectResponse(f"{API}/oauth/authorize?{urlencode(query)}")


@app.get("/callback")
def callback(request: Request):
    verifier = pending.pop(request.query_params.get("state", ""), None)
    if verifier is None:
        return page("<p>This answer does not belong to a request we made.</p><p><a href='/'>Start again</a></p>")
    if "code" not in request.query_params:
        return page("<p>You chose not to share your data.</p><p><a href='/'>Back</a></p>")
    answer = httpx.post(
        f"{DATA_API}/api/v1/oauth/token", auth=CLIENT,
        data={"grant_type": "authorization_code", "code": request.query_params["code"],
              "redirect_uri": RETURN_TO, "code_verifier": verifier},
    )  # fmt: skip
    if answer.is_error:
        return page(f"<p>{html.escape(answer.json()['error_description'])}</p>")
    session.clear()
    session.update(answer.json())
    return RedirectResponse("/")
