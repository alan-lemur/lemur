"""
WHAT THIS FILE DOES:
The login API (the logic lives in security.py):

  GET  /api/auth/status    -> is a password set? are you logged in? is network access on?
  POST /api/auth/setup     -> create the password (only works the very first time)
  POST /api/auth/login     -> type the password, get a session cookie
  POST /api/auth/logout    -> throw the session cookie away
  POST /api/auth/password  -> change the password (needs the current one)
  POST /api/auth/network   -> turn network access on/off (needs the password)

A "cookie" is a small note the server asks the app to keep and show again with
every request, like a wristband at an event. Ours is marked:
  HttpOnly  -> the page's JavaScript can't read it, so injected code can't steal it
  SameSite=Strict -> it's never sent along with requests that start on other websites
"""

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel

import activity
import security

router = APIRouter(prefix="/api/auth", tags=["auth"])


class PasswordBody(BaseModel):
    password: str


class ChangePassword(BaseModel):
    current_password: str
    new_password: str


class NetworkBody(BaseModel):
    password: str
    on: bool


def _give_cookie(response: Response, token: str):
    # No max_age: it's a "session cookie" that's forgotten when Lemur quits.
    response.set_cookie(security.COOKIE_NAME, token, httponly=True, samesite="strict", path="/")


@router.get("/status")
def status(request: Request):
    return {
        "has_password": security.has_password(),
        "logged_in": security.is_logged_in(request),
        "network_access": security.network_access_on(),
        "serving_network": getattr(request.app.state, "serving_network", False),
        "min_length": security.MIN_PASSWORD_LENGTH,
    }


@router.post("/setup")
def setup(body: PasswordBody, response: Response):
    # Only allowed while no password exists, so nobody can replace yours this way.
    if security.has_password():
        raise HTTPException(400, "A password is already set. Log in instead.")
    try:
        security.set_password(body.password)
    except ValueError as e:
        raise HTTPException(400, str(e))
    activity.log("security", "Password created")
    _give_cookie(response, security.new_session())
    return {"ok": True}


@router.post("/login")
def login(body: PasswordBody, response: Response):
    if not security.has_password():
        raise HTTPException(400, "No password yet. Create one first.")
    try:
        token = security.try_login(body.password)
    except ValueError as e:
        activity.log("security", "Login failed", str(e), "failed")
        raise HTTPException(401, str(e))
    activity.log("security", "Logged in")
    _give_cookie(response, token)
    return {"ok": True}


@router.post("/logout")
def logout(request: Request, response: Response):
    security.end_session(request)
    activity.log("security", "Logged out")
    response.delete_cookie(security.COOKIE_NAME, path="/")
    return {"ok": True}


@router.post("/password")
def change_password(body: ChangePassword, request: Request, response: Response):
    if not security.check_password(body.current_password):
        raise HTTPException(400, "Your current password is wrong.")
    try:
        security.set_password(body.new_password)
    except ValueError as e:
        raise HTTPException(400, str(e))
    # Log out every other session (e.g. one on another device), keep this one.
    activity.log("security", "Password changed")
    security.end_all_sessions()
    _give_cookie(response, security.new_session())
    return {"ok": True}


@router.post("/network")
def set_network(body: NetworkBody):
    if not security.check_password(body.password):
        raise HTTPException(400, "Wrong password.")
    import database
    database.set_setting("network_access", "on" if body.on else "off")
    activity.log("security", "Network access turned " + ("ON" if body.on else "off"), "takes effect after restart")
    return {"network_access": body.on, "note": "Quit and reopen Lemur for this to take effect."}
