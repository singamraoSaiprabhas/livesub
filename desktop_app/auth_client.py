import os
import requests
import keyring

# Step 1: Test locally with http://127.0.0.1:5000
# Step 2: Before building the .exe, replace this with your live Render URL
API_BASE = os.getenv("LIVESUB_API_URL", "https://livesub-api.onrender.com")
SERVICE_NAME = "LiveSubDesktopApp"
REQUEST_TIMEOUT = 65


def save_token(token: str) -> None:
    keyring.set_password(SERVICE_NAME, "jwt_token", token)


def get_token():
    return keyring.get_password(SERVICE_NAME, "jwt_token")


def clear_token() -> None:
    try:
        keyring.delete_password(SERVICE_NAME, "jwt_token")
    except Exception:
        pass


def authenticate(endpoint: str, email: str, password: str):
    """endpoint is '/api/login' or '/api/register'."""
    try:
        res = requests.post(
            f"{API_BASE}{endpoint}",
            json={"email": email, "password": password},
            timeout=REQUEST_TIMEOUT,
        )
        data = res.json()
        if res.status_code in (200, 201):
            save_token(data["token"])
            return True, data
        return False, data.get("error", "Authentication failed.")
    except requests.exceptions.Timeout:
        return False, "Server timed out while waking up. Please click again."
    except Exception as e:
        return False, f"Could not reach server: {e}"


def verify_session():
    token = get_token()
    if not token:
        return False, None
    try:
        res = requests.get(
            f"{API_BASE}/api/me",
            headers={"Authorization": f"Bearer {token}"},
            timeout=REQUEST_TIMEOUT,
        )
        if res.status_code == 200:
            return True, res.json()
        if res.status_code in (401, 404):
            clear_token()
        return False, None
    except Exception:
        return False, None