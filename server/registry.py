"""
Check whether a container image has a newer version in its registry, without
pulling it: ask the registry for the tag's current manifest digest and compare
it to the digest the VM has locally. Works anonymously with Docker Hub,
ghcr.io, lscr.io, quay.io, gcr.io and other OCI registries for public images.
Docker Hub doesn't count these HEAD requests against its pull rate limit.
"""
import fcntl, json, os, re, tempfile, time, urllib.error, urllib.parse, urllib.request
import tlsctx

CACHE_FILE = os.environ.get("HOMELABMGR_REGISTRY_CACHE", "/var/lib/homelabmgr/registry-cache.json")
CACHE_TTL = int(os.environ.get("HOMELABMGR_REGISTRY_TTL", str(6 * 3600)))
ACCEPT = ", ".join([
    "application/vnd.oci.image.index.v1+json",
    "application/vnd.docker.distribution.manifest.list.v2+json",
    "application/vnd.oci.image.manifest.v1+json",
    "application/vnd.docker.distribution.manifest.v2+json",
])
UA = "homelabmgr/1.0 (+HomeLab Manager)"


def parse_ref(ref):
    """'nginx' -> ('registry-1.docker.io', 'library/nginx', 'latest', None)"""
    digest = None
    if "@" in ref:
        ref, digest = ref.split("@", 1)
    name, tag = ref, "latest"
    if ":" in ref.rsplit("/", 1)[-1]:
        name, tag = ref.rsplit(":", 1)
    first, _, rest = name.partition("/")
    if rest and ("." in first or ":" in first or first == "localhost"):
        registry, repo = first, rest
    else:
        registry, repo = "docker.io", name
    if registry in ("docker.io", "index.docker.io"):
        registry = "registry-1.docker.io"
        if "/" not in repo:
            repo = "library/" + repo
    return registry, repo, tag, digest


def _parse_www_auth(h):
    scheme, _, params = (h or "").partition(" ")
    return scheme.lower(), dict(re.findall(r'(\w+)="([^"]*)"', params))


def _request(url, method="HEAD", token=None, timeout=10):
    req = urllib.request.Request(url, method=method,
                                 headers={"Accept": ACCEPT, "User-Agent": UA})
    if token:
        req.add_header("Authorization", "Bearer " + token)
    return urllib.request.urlopen(req, timeout=timeout, context=tlsctx.verified())


def remote_digest(ref, timeout=10):
    registry, repo, tag, _ = parse_ref(ref)
    url = f"https://{registry}/v2/{repo}/manifests/{urllib.parse.quote(tag)}"
    token = None
    for attempt in range(2):
        try:
            with _request(url, token=token, timeout=timeout) as r:
                d = r.headers.get("Docker-Content-Digest")
            if d:
                return d
            # some registries omit the header on HEAD; fall back to GET and hash
            import hashlib
            with _request(url, method="GET", token=token, timeout=timeout) as r:
                return "sha256:" + hashlib.sha256(r.read()).hexdigest()
        except urllib.error.HTTPError as e:
            if e.code == 401 and attempt == 0:
                scheme, p = _parse_www_auth(e.headers.get("WWW-Authenticate"))
                if scheme != "bearer" or "realm" not in p:
                    raise RuntimeError("registry needs credentials")
                q = {"service": p.get("service", "")}
                q["scope"] = p.get("scope") or f"repository:{repo}:pull"
                turl = p["realm"] + "?" + urllib.parse.urlencode({k: v for k, v in q.items() if v})
                with urllib.request.urlopen(urllib.request.Request(turl, headers={"User-Agent": UA}),
                                            timeout=timeout, context=tlsctx.verified()) as tr:
                    tj = json.load(tr)
                token = tj.get("token") or tj.get("access_token")
                if not token:
                    raise RuntimeError("no token from registry")
                continue
            if e.code in (401, 403):
                raise RuntimeError("private image or no access")
            if e.code == 404:
                raise RuntimeError("tag not found in registry")
            raise RuntimeError(f"registry HTTP {e.code}")
        except urllib.error.URLError as e:
            raise RuntimeError(f"can't reach {registry}: {e.reason}")
    raise RuntimeError("registry auth failed")


class Cache:
    def __init__(self, path=CACHE_FILE):
        self.path = path
        try:
            with open(path) as f:
                self.data = json.load(f)
        except (OSError, ValueError):
            self.data = {}
        self.dirty = False

    def lookup(self, ref, force=False):
        now = time.time()
        e = self.data.get(ref)
        if e and not force and now - e["checked"] < (CACHE_TTL if e.get("digest") else 1800):
            return e
        try:
            e = {"digest": remote_digest(ref), "error": None, "checked": int(now)}
        except Exception as ex:  # noqa
            e = {"digest": None, "error": str(ex)[:200], "checked": int(now)}
        self.data[ref] = e
        self.dirty = True
        return e

    def save(self):
        if not self.dirty:
            return
        d = os.path.dirname(self.path)
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, ".registry.lock"), "w") as lk:
            fcntl.flock(lk, fcntl.LOCK_EX)
            try:  # merge with whatever another process wrote meanwhile
                with open(self.path) as f:
                    merged = json.load(f)
            except (OSError, ValueError):
                merged = {}
            for k, v in self.data.items():
                if k not in merged or merged[k]["checked"] <= v["checked"]:
                    merged[k] = v
            fd, tmp = tempfile.mkstemp(dir=d, prefix=".registry-")
            with os.fdopen(fd, "w") as f:
                json.dump(merged, f)
            os.replace(tmp, self.path)


def container_status(c, cache, force=False):
    """Adds update_status: current | update | recreate | local | pinned | unknown."""
    ref = c.get("image", "")
    if "@sha256:" in ref:
        return {"update_status": "pinned"}
    if not c.get("repo_digests"):
        return {"update_status": "local", "update_note": "built locally; no registry to check"}
    e = cache.lookup(ref, force=force)
    if not e.get("digest"):
        return {"update_status": "unknown", "update_note": e.get("error"), "registry_checked": e["checked"]}
    local = {d.split("@", 1)[1] for d in c["repo_digests"] if "@" in d}
    if e["digest"] in local:
        if c.get("tag_image_id") and c.get("image_id") and c["tag_image_id"] != c["image_id"]:
            return {"update_status": "recreate", "registry_checked": e["checked"],
                    "update_note": "newer image already pulled; container not recreated yet"}
        return {"update_status": "current", "registry_checked": e["checked"]}
    return {"update_status": "update", "registry_checked": e["checked"], "remote_digest": e["digest"]}
