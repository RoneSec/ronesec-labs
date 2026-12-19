#!/usr/bin/env python3
"""Stand-in identity provider for the MCP Gateway lab.

In a real company an identity provider (Entra ID, Okta, Keycloak...) signs a
token for each user that says who they are and which role they have. This
script plays that part:

  1. creates an RSA signing key (private.pem) once,
  2. publishes the matching public key as jwks.json (the gateway uses it to
     check signatures),
  3. signs one token per lab user into tokens/<user>.jwt.

Users and roles (match the interactive demo at ronesec.com/demos):
  guest     role=guest     no tools
  analyst   role=analyst   Mcp-Tool-Read
  engineer  role=engineer  Mcp-Tool-Read and Mcp-Tool-Write
  Nobody gets Mcp-Tool-Super-Admin through the gateway.

Tokens are lab-only and expire after 365 days; run this again to reissue.
"""
import json
import time
from pathlib import Path

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

DIR = Path(__file__).resolve().parent
ISSUER = "lab-idp"
AUDIENCE = "mcp-gateway"
KID = "lab-key-1"
USERS = {"guest": "guest", "analyst": "analyst", "engineer": "engineer"}

key_file = DIR / "private.pem"
if not key_file.exists():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    key_file.write_bytes(key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    key_file.chmod(0o600)
key = serialization.load_pem_private_key(key_file.read_bytes(), password=None)

jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key()))
jwk.update({"kid": KID, "use": "sig", "alg": "RS256"})
(DIR / "jwks.json").write_text(json.dumps({"keys": [jwk]}, indent=2))
print(f"wrote {DIR / 'jwks.json'}")

out = DIR / "tokens"
out.mkdir(exist_ok=True)
now = int(time.time())
for user, role in USERS.items():
    token = jwt.encode(
        {"iss": ISSUER, "aud": AUDIENCE, "sub": user, "role": role,
         "iat": now, "exp": now + 365 * 24 * 3600},
        key, algorithm="RS256", headers={"kid": KID})
    (out / f"{user}.jwt").write_text(token + "\n")
    print(f"wrote {out / (user + '.jwt')}  (sub={user}, role={role})")
