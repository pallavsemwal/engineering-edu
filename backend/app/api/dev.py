"""Pages for trying the API by hand. Only exist when PROVEIT_ENV is local."""

from html import escape

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

from app.core.config import settings

router = APIRouter(prefix="/dev", include_in_schema=False)

SIGN_IN_PAGE = """<!doctype html>
<meta charset="utf-8">
<title>Try sign-in</title>
<style>body { font: 16px system-ui; max-width: 40rem; margin: 3rem auto } pre { white-space: pre-wrap }</style>
<h1>Try sign-in</h1>
<p>Sign in, then copy the session token into <b>Authorize</b> on the <a href="/docs">docs page</a>.</p>
<div id="g_id_onload" data-client_id="CLIENT_ID" data-callback="signedIn" data-auto_prompt="false"></div>
<div class="g_id_signin"></div>
<pre id="result"></pre>
<script>
async function signedIn(google) {
  const show = (title, value) =>
    document.getElementById("result").textContent += title + "\\n" + JSON.stringify(value, null, 2) + "\\n\\n";
  const response = await fetch("/v1/auth/google", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ id_token: google.credential }),
  });
  const session = await response.json();
  show("POST /v1/auth/google", session);
  if (!response.ok) return;
  const me = await fetch("/v1/me", { headers: { authorization: "Bearer " + session.session_token } });
  show("GET /v1/me", await me.json());
}
</script>
<script src="https://accounts.google.com/gsi/client" async></script>
"""  # noqa: E501


@router.get("/sign-in")
def try_sign_in() -> HTMLResponse:
    return HTMLResponse(SIGN_IN_PAGE.replace("CLIENT_ID", escape(settings.google_client_id)))
