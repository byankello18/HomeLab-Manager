import sys; sys.path.insert(0, "/home/claude/updash2/server")
import registry
DIG = {"jc21/nginx-proxy-manager:latest":"sha256:NEW","portainer/portainer-ce:latest":"sha256:CURRENT","ghcr.io/gethomepage/homepage:latest":"sha256:HP"}
def rd(ref, timeout=10):
    if ref in DIG: return DIG[ref]
    raise RuntimeError("private image or no access")
registry.remote_digest = rd
sys.path.insert(0, "/tmp/t"); import dnsdc, fakedc; dnsdc.run = fakedc.run
import vsphere                              # ESXi hosts (https://<host>.example.home) -> a second fake on :8447
_Client = vsphere.Client
class _Mapped(_Client):
    def __init__(self, url, *a, **k):
        if url.endswith(".example.home"): url, k = "http://127.0.0.1:8447", dict(k, verify=False)
        super().__init__(url, *a, **k)
vsphere.Client = _Mapped
import runpy; runpy.run_path("/home/claude/updash2/server/api.py", run_name="__main__")
