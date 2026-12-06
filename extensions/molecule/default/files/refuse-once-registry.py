"""A registry of one image on the VM's loopback that answers its first manifest request with 503.

It lets Molecule show that a pull is asked again when the registry is in trouble, with no network beyond the VM. It
holds a single empty image, writes its manifest digest to the file named by --digest, logs every manifest answer to
the file named by --log, and answers 404 for every other name. Run as `python3 -I refuse-once-registry.py ...`.
"""

import argparse
import gzip
import hashlib
import io
import json
import platform
import tarfile
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ARCH = {"x86_64": "amd64", "aarch64": "arm64"}.get(platform.machine(), platform.machine())
MEDIA = "application/vnd.oci.image"


def digest(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


def build():
    """Return the blobs by digest and the manifest's bytes of an image whose one layer is empty."""
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w"):
        pass
    layer = gzip.compress(raw.getvalue(), mtime=0)
    rootfs = {"type": "layers", "diff_ids": [digest(raw.getvalue())]}
    config = json.dumps({"architecture": ARCH, "os": "linux", "config": {}, "rootfs": rootfs}).encode()
    manifest = json.dumps(
        {
            "schemaVersion": 2,
            "mediaType": f"{MEDIA}.manifest.v1+json",
            "config": {"mediaType": f"{MEDIA}.config.v1+json", "digest": digest(config), "size": len(config)},
            "layers": [{"mediaType": f"{MEDIA}.layer.v1.tar+gzip", "digest": digest(layer), "size": len(layer)}],
        }
    ).encode()
    return {digest(layer): layer, digest(config): config}, manifest


BLOBS, MANIFEST = build()


class Handler(BaseHTTPRequestHandler):
    refused = False
    log = None

    def reply(self, status, body=b"", kind="application/json"):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Docker-Distribution-Api-Version", "registry/2.0")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        parts = self.path.split("?")[0].rstrip("/").split("/")
        if self.path.rstrip("/") == "/v2":
            self.reply(200, b"{}")
        elif len(parts) > 3 and parts[-2] == "manifests":
            self.manifest(parts[-1])
        elif len(parts) > 3 and parts[-2] == "blobs" and parts[-1] in BLOBS:
            self.reply(200, BLOBS[parts[-1]], "application/octet-stream")
        else:
            self.reply(404, b'{"errors":[{"code":"NAME_UNKNOWN","message":"no such name"}]}')

    def manifest(self, reference):
        if reference != digest(MANIFEST):
            status = 404
        elif not Handler.refused:
            Handler.refused = True
            status = 503
        else:
            status = 200
        Path(Handler.log).open("a").write(f"manifest {status}\n")
        if status == 200:
            self.reply(200, MANIFEST, f"{MEDIA}.manifest.v1+json")
        elif status == 503:
            self.reply(503, b'{"errors":[{"code":"UNAVAILABLE","message":"try again"}]}')
        else:
            self.reply(404, b'{"errors":[{"code":"MANIFEST_UNKNOWN","message":"manifest unknown"}]}')

    def log_message(self, *args):
        pass


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--digest", required=True)
    parser.add_argument("--log", required=True)
    args = parser.parse_args()
    Handler.log = args.log
    Path(args.log).write_text("")
    Path(args.digest).write_text(digest(MANIFEST))
    HTTPServer(("127.0.0.1", args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
