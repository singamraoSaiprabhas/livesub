import os
import datetime
import bcrypt
import jwt
import requests
from flask import Flask, request, jsonify
from pymongo import MongoClient
from pymongo.errors import DuplicateKeyError
from dotenv import load_dotenv

load_dotenv()

app = Flask(__name__)

JWT_SECRET = os.getenv("JWT_SECRET", "dev-secret-change-in-production")
MONGO_URI = os.getenv("MONGO_URI")
DEEPGRAM_API_KEY = os.getenv("DEEPGRAM_API_KEY", "").strip()
FREE_DAILY_GRANTS = int(os.getenv("FREE_DAILY_GRANTS", "50"))

if not MONGO_URI:
    raise RuntimeError("MONGO_URI environment variable is missing.")

client = MongoClient(MONGO_URI)
db = client["livesub_db"]
users_col = db["users"]
users_col.create_index("email", unique=True)


def create_token(user_doc: dict) -> str:
    payload = {
        "email": user_doc["email"],
        "plan": user_doc.get("plan", "free"),
        "addons": user_doc.get("addons", []),
        "exp": datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=30),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm="HS256")


def get_authenticated_user():
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        return None, (jsonify({"error": "Missing authorization token."}), 401)

    token = auth_header.split(" ", 1)[1]
    try:
        decoded = jwt.decode(token, JWT_SECRET, algorithms=["HS256"])
    except jwt.ExpiredSignatureError:
        return None, (jsonify({"error": "Session expired. Please sign in again."}), 401)
    except jwt.InvalidTokenError:
        return None, (jsonify({"error": "Invalid session token."}), 401)

    user = users_col.find_one({"email": decoded["email"]})
    if not user:
        return None, (jsonify({"error": "Account no longer exists."}), 404)
    return user, None


@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "ok"}), 200


@app.route("/api/register", methods=["POST"])
def register():
    data = request.get_json(silent=True) or {}
    email = data.get("email", "").strip().lower()
    password = data.get("password", "")

    if "@" not in email or "." not in email:
        return jsonify({"error": "Enter a valid email address."}), 400
    if len(password) < 6:
        return jsonify({"error": "Password must be at least 6 characters."}), 400

    pw_hash = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt())
    user_doc = {
        "email": email,
        "password_hash": pw_hash,
        "plan": "free",
        "addons": [],
        "created_at": datetime.datetime.now(datetime.timezone.utc),
    }

    try:
        users_col.insert_one(user_doc)
    except DuplicateKeyError:
        return jsonify({"error": "An account with this email already exists."}), 409

    return jsonify({
        "token": create_token(user_doc),
        "email": email,
        "plan": "free",
        "addons": [],
    }), 201


@app.route("/api/login", methods=["POST"])
def login():
    data = request.get_json(silent=True) or {}
    email = data.get("email", "").strip().lower()
    password = data.get("password", "")

    user = users_col.find_one({"email": email})
    if not user or not bcrypt.checkpw(password.encode("utf-8"), user["password_hash"]):
        return jsonify({"error": "Invalid email or password."}), 401

    return jsonify({
        "token": create_token(user),
        "email": user["email"],
        "plan": user.get("plan", "free"),
        "addons": user.get("addons", []),
    }), 200


@app.route("/api/me", methods=["GET"])
def me():
    user, err = get_authenticated_user()
    if err:
        return err

    return jsonify({
        "email": user["email"],
        "plan": user.get("plan", "free"),
        "addons": user.get("addons", []),
    }), 200


@app.route("/api/deepgram-token", methods=["POST"])
def deepgram_token():
    user, err = get_authenticated_user()
    if err:
        return err

    if not DEEPGRAM_API_KEY:
        return jsonify({"error": "Cloud transcription is not configured on the server."}), 503

    today = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
    if user.get("plan", "free") == "free":
        if user.get("dg_grant_date") == today and user.get("dg_grant_count", 0) >= FREE_DAILY_GRANTS:
            return jsonify({
                "error": "Daily free cloud limit reached. Add your own Deepgram API key or switch to Local mode."
            }), 429

    try:
        resp = requests.post(
            "https://api.deepgram.com/v1/auth/grant",
            headers={"Authorization": f"Token {DEEPGRAM_API_KEY}"},
            json={"ttl_seconds": 30},
            timeout=15,
        )
    except requests.RequestException as e:
        print(f"[LiveSub Deepgram Grant Network Error]: {e}", flush=True)
        return jsonify({"error": "Could not reach Deepgram authentication service."}), 502

    if resp.status_code != 200:
        print(f"[LiveSub Deepgram Grant {resp.status_code}]: {resp.text}", flush=True)
        return jsonify({"error": "Failed to issue cloud transcription token."}), 502

    payload = resp.json()
    access_token = payload.get("access_token")
    if not access_token:
        return jsonify({"error": "Deepgram did not return an access token."}), 502

    if user.get("dg_grant_date") == today:
        users_col.update_one({"_id": user["_id"]}, {"$inc": {"dg_grant_count": 1}})
    else:
        users_col.update_one(
            {"_id": user["_id"]},
            {"$set": {"dg_grant_date": today, "dg_grant_count": 1}},
        )

    return jsonify({
        "access_token": access_token,
        "expires_in": payload.get("expires_in", 30),
    }), 200


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)