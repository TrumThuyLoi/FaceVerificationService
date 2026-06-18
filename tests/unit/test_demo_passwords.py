"""Demo password hashing (PLAN 11.1)."""

from app.demo.passwords import hash_password, verify_password


def test_hash_password_uses_bcrypt_prefix() -> None:
    digest = hash_password("secret-password")
    assert digest.startswith("$2")


def test_verify_password_accepts_correct_plaintext() -> None:
    digest = hash_password("my-demo-pass")
    assert verify_password("my-demo-pass", digest) is True


def test_verify_password_rejects_wrong_plaintext() -> None:
    digest = hash_password("correct")
    assert verify_password("wrong", digest) is False


def test_verify_password_rejects_invalid_hash() -> None:
    assert verify_password("anything", "not-a-bcrypt-hash") is False
