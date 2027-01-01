"""Local-only HTTPS for browser journeys."""

import socket
import ssl
import threading
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from http.server import ThreadingHTTPServer

import pytest


@pytest.fixture
def local_tls(tmp_path, monkeypatch):
    pytest.importorskip("cryptography")
    pytest.importorskip("playwright")
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    host = "fixture.example"
    key = ec.generate_private_key(ec.SECP256R1())
    now = datetime.now(UTC)
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, host)])
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=1))
        .not_valid_after(now + timedelta(hours=1))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(host)]), False)
        .sign(key, hashes.SHA256())
    )
    pem, private = tmp_path / "cert", tmp_path / "key"
    pem.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    private.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.load_cert_chain(pem, private)
    client = ssl.create_default_context(cafile=str(pem))

    @contextmanager
    def serve(Site):
        from testos_gui import web_boundary

        server = ThreadingHTTPServer(("127.0.0.1", 0), Site)
        server.socket = tls.wrap_socket(server.socket, server_side=True)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        def connect(domain, ip):
            assert domain == host and ip == "127.0.0.1"
            sock = socket.create_connection((ip, server.server_port), timeout=4)
            return client.wrap_socket(sock, server_hostname=domain)

        monkeypatch.setattr(web_boundary, "resolve", lambda domain: "127.0.0.1")
        monkeypatch.setattr(web_boundary, "tls_socket", connect)
        try:
            yield
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

    return serve
