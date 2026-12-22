from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def test_frontend_upload_preserves_the_backend_file_multipart_contract() -> None:
    client_source = (ROOT / "apps" / "web" / "lib" / "document-client.ts").read_text(encoding="utf-8")
    api_source = (ROOT / "apps" / "web" / "lib" / "api-client.ts").read_text(encoding="utf-8")

    assert 'form.append("file", file, file.name)' in client_source
    assert 'body instanceof FormData ? body : JSON.stringify(body)' in api_source
