"""Verified BLS HTTPS on Windows and Linux; never disables TLS verification.

Windows Python/requests may use different CA stores. Merge the OS-trusted roots
with requests' bundled roots for this session only. On other platforms use the
shared session unchanged. Explicit REQUESTS_CA_BUNDLE/CURL_CA_BUNDLE settings
take precedence on every platform. No packages or machine trust settings change.
"""
from contextlib import contextmanager
import os
from pathlib import Path
import ssl
import tempfile

import requests

from fetch_bls_data import create_session


@contextmanager
def create_budget_session():
    with create_session() as session:
        explicit_ca = os.getenv("REQUESTS_CA_BUNDLE") or os.getenv("CURL_CA_BUNDLE")
        if os.name != "nt" or explicit_ca:
            yield session
            return
        trust = ssl.create_default_context()
        trust.load_verify_locations(cafile=requests.certs.where())
        roots = trust.get_ca_certs(binary_form=True)
        if not roots:
            raise RuntimeError("No trusted CA roots available; configure REQUESTS_CA_BUNDLE before refreshing.")
        with tempfile.TemporaryDirectory(prefix="budget-bls-ca-") as temporary:
            bundle = Path(temporary) / "trusted-roots.pem"
            bundle.write_text("".join(ssl.DER_cert_to_PEM_cert(root) for root in roots), encoding="ascii")
            session.verify = str(bundle)
            yield session
