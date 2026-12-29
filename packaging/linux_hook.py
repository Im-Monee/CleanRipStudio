"""Runs first in the Linux programs, to work with the system it is on."""

import os

# PyInstaller points this to the libraries inside the program. The browser, the file manager and
# nodtool must use those of the system instead.
original = os.environ.pop("LD_LIBRARY_PATH_ORIG", None)
os.environ.pop("LD_LIBRARY_PATH", None)
if original:
    os.environ["LD_LIBRARY_PATH"] = original

# Each distribution keeps the certificates for secure downloads in its own place.
if "SSL_CERT_FILE" not in os.environ:
    for path in ("/etc/ssl/certs/ca-certificates.crt", "/etc/pki/tls/certs/ca-bundle.crt",
                 "/etc/ssl/ca-bundle.pem", "/etc/ssl/cert.pem"):
        if os.path.exists(path):
            os.environ["SSL_CERT_FILE"] = path
            break
