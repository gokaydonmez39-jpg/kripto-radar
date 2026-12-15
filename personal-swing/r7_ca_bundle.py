"""Existing certifi CA bundle helper for the isolated R7 adapter."""
import os
import ssl
import tempfile
from pathlib import Path
from contextlib import contextmanager

@contextmanager
def ca_bundle(source):
    # Same certifi trust roots, but a short ASCII relative file name for libpq.
    data = Path(source).read_bytes()
    old = Path.cwd()
    with tempfile.TemporaryDirectory(prefix="omega-r7-") as folder:
        try:
            os.chdir(folder)
            path = Path("r7-ca.pem")
            path.write_bytes(data)
            if path.read_bytes() != data:
                raise RuntimeError("CA_COPY_MISMATCH")
            ctx = ssl.create_default_context(cafile=str(path))
            if not ctx.cert_store_stats()["x509_ca"]:
                raise RuntimeError("CA_EMPTY")
            print("CA_BUNDLE_READABLE=True")
            print("CA_COPY_IDENTICAL=True")
            print("CA_COUNT=" + str(ctx.cert_store_stats()["x509_ca"]))
            yield str(path)
        finally:
            os.chdir(old)
