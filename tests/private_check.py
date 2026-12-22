"""Fails if the owner's own names or addresses appear anywhere in the repository (code, tests, docs, even
inside certificates and databases). The words are kept only as SHA-256 hashes, so this file doesn't give
them away. Run: python3 tests/private_check.py (from the repository). Prints OK or the files to fix."""
import hashlib, re, subprocess, sys
WORDS = {   # sha256 of a lowercase word (letters, digits and dashes) or of the first three parts of an IPv4 address
    "03b71073fd50e015293f7b21a14bc3778e2fc4da913bd7559511a7a532e01610",
    "54423e3f19178681f9803d00e317958eee9889024f090dbf4980bf179cf3da04",
    "5673ff08ccd715f6f44726b1b5a185cfdc42d02fa96d69e0c3124619ff72f293",
    "5e85509d0e1f8a19eb86d6f0d386cb1ea11b17bc8cf628ab31a266725badf592",
    "639be49c44c014f20d0986947e36c0e4bb03f94d8587066750a93ecef6dd5293",
    "76ad2b77786302b35a5e0cb9d98fc689aa851a47b3385b4bb94e9785a10b4000",
    "cc232394b45ac57de6ae44b52e0ea1091760fb2ba8f0442e3e6648844481eeac",
    "cc73f71aa4ae5d0262fce4041c448495343870c7f8697a2da80c92ae909d4aec",
    "d60893a4805c67252dd46e05c09c6dc8fde20fa3b3d331b361f3da8f50476926",
    "f2f2ee7a6f2519c9b403839bf29ce417dc249591184ae01523c4df3b01cd9673",
}
ALLOW = {"CLAUDE.md": {"5673ff08ccd715f6f44726b1b5a185cfdc42d02fa96d69e0c3124619ff72f293"}}   # the GitHub account, in the notes for working on it
h = lambda w: hashlib.sha256(w.encode()).hexdigest()
bad = {}
for f in subprocess.run(["git", "ls-files", "-z"], capture_output=True, check=True).stdout.decode().split("\0"):
    if not f:
        continue
    try:
        raw = open(f, "rb").read()
    except OSError:
        continue
    text = raw.decode("latin-1").lower()
    texts = [text]
    if f.endswith((".crt", ".pem")) and b"BEGIN CERTIFICATE" in raw:        # names inside certificates
        texts.append(subprocess.run(["openssl", "x509", "-noout", "-subject", "-ext", "subjectAltName"], input=raw,
                                    capture_output=True).stdout.decode("latin-1").lower())
    found = set()
    for t in texts:
        for w in set(re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)*", t)) | set(re.findall(r"\b\d{1,3}\.\d{1,3}\.\d{1,3}(?=\.\d)", t)):
            if h(w) in WORDS and h(w) not in ALLOW.get(f, ()):
                found.add(w[:2] + "…")
    if found:
        bad[f] = found
if bad:
    print("PROBLEM: personal details in " + ", ".join(f"{f} ({' '.join(sorted(v))})" for f, v in sorted(bad.items())))
    sys.exit(1)
print("OK")
