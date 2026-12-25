import os
import datetime
import bcrypt
import jwt
from flask import Flask, request, jsonify
from pymongo import MongoClient
from pymongo.errors import DuplicateKeyError
from dotenv import load_dotenv

load_dotenv()

app = Flask(__name__)

JWT_SECRET = os.getenv("JWT_SECRET", "dev-secret-change-in-production")
MONGO_URI = os.getenv("MONGO_URI")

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
        "addons": [],  # Future paid add-ons e.g. ["pro_cloud", "regional_langs"]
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
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        return jsonify({"error": "Missing authorization token."}), 401

    token = auth_header.split(" ", 1)[1]
    try:
        decoded = jwt.decode(token, JWT_SECRET, algorithms=["HS256"])
        user = users_col.find_one({"email": decoded["email"]})
        if not user:
            return jsonify({"error": "Account no longer exists."}), 404
        return jsonify({
            "email": user["email"],
            "plan": user.get("plan", "free"),
            "addons": user.get("addons", []),
        }), 200
    except jwt.ExpiredSignatureError:
        return jsonify({"error": "Session expired. Please sign in again."}), 401
    except jwt.InvalidTokenError:
        return jsonify({"error": "Invalid session token."}), 401


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)