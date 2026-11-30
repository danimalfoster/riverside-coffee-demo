"""Create a key pair for each Snowflake service user.

Private keys go to ~/.snowflake/keys (outside the repo, never committed). The script prints
the ALTER USER statements to paste into Snowsight, which register the public keys.

Usage:
    python snowflake/make_keys.py
"""

from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

KEY_DIR = Path.home() / ".snowflake" / "keys"
USERS = ["riverside_loader", "riverside_dbt", "riverside_reporter"]


def main() -> None:
    KEY_DIR.mkdir(parents=True, exist_ok=True)
    print("-- Paste these into a Snowsight worksheet and run them as ACCOUNTADMIN:\n")
    for user in USERS:
        private_path = KEY_DIR / f"{user}.p8"
        if private_path.exists():
            key = serialization.load_pem_private_key(private_path.read_bytes(), password=None)
        else:
            key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
            private_path.write_bytes(key.private_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PrivateFormat.PKCS8,
                encryption_algorithm=serialization.NoEncryption(),
            ))
        public_pem = key.public_key().public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        ).decode()
        body = "".join(line for line in public_pem.splitlines() if "-----" not in line)
        print(f"alter user {user} set rsa_public_key = '{body}';")
    print(f"\n-- Private keys are in {KEY_DIR}. Keep them out of the repo.")


if __name__ == "__main__":
    main()
