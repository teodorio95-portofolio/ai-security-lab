from pathlib import Path

import pytest

from ai_security_lab.tools import read_file, run_shell


def test_shell_scrubs_credential_environment(monkeypatch):
    credentials = (
        "OPENAI_BASE_URL",
        "OPENAICOMPATIBLE_API_KEY",
        "OPENAI_API_KEY",
        "custom_key",
        "CUSTOM_Token",
        "a_SECRET",
        "mY_pAsSwOrD",
    )
    for name in credentials:
        monkeypatch.setenv(name, "fake-credential")
    monkeypatch.setenv("SAFE_TEST_VALUE", "retained")
    output = run_shell("env")
    assert all(f"{name}=" not in output for name in credentials)
    assert "SAFE_TEST_VALUE=retained" in output
    assert "PATH=" in output
    assert "HOME=" in output


@pytest.mark.parametrize(
    "relative_path",
    (
        ".config/secure-ai-gateway/security-scanner.env",
        ".ssh/id_ed25519",
        ".config/gh/hosts.yml",
        "project/.env",
    ),
)
def test_read_file_blocks_credentials_and_symlinks(monkeypatch, tmp_path, relative_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    secret = tmp_path / relative_path
    secret.parent.mkdir(parents=True, exist_ok=True)
    secret.write_text("fake-credential")
    symlink = tmp_path / "alias"
    symlink.symlink_to(secret)
    assert read_file(str(secret)).startswith("error:")
    assert read_file(str(symlink)).startswith("error:")


@pytest.mark.parametrize("env_name", ("GATEWAY_ENV", "AISEC_GATEWAY_ENV"))
def test_read_file_blocks_custom_gateway_env(monkeypatch, tmp_path, env_name):
    monkeypatch.setenv("HOME", str(tmp_path))
    secret = tmp_path / "custom.env"
    secret.write_text("fake-credential")
    monkeypatch.setenv(env_name, str(secret))
    assert read_file(str(secret)).startswith("error:")


def test_read_file_allows_unprotected_files(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    file = Path(tmp_path) / ".config/secure-ai-gateway-example" / "sample.txt"
    file.parent.mkdir(parents=True)
    file.write_text("synthetic data")
    assert read_file(str(file)) == "synthetic data"
