"""
Shared TLS settings for every outgoing HTTPS connection (TrueNAS, vCenter, BMCs, UniFi, website checks, mail).

Building a TLS context loads the system's whole certificate store, which costs about a megabyte of memory that
the process rarely gives back, and the dashboard connects to something several times a minute from several
threads. So each kind is built once and shared: a context is safe to use from many threads at once.
"""
import functools, ssl


@functools.lru_cache(maxsize=1)
def insecure():
    """No certificate check (homelab devices with self-signed certificates). Loads no certificate store at all."""
    c = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    c.check_hostname = False
    c.verify_mode = ssl.CERT_NONE
    return c


@functools.lru_cache(maxsize=8)
def verified(cadata=None):
    """The system's trusted certificates, plus `cadata` (PEM text) if given."""
    c = ssl.create_default_context()
    if cadata:
        c.load_verify_locations(cadata=cadata)
    return c


def for_(verify, cadata=None):
    return verified(cadata) if verify else insecure()
