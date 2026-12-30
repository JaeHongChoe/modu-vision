"""Register a pretrained file through the administrator API the way a server administrator would."""
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from xc_client import Client  # noqa: E402


def main(recipe, path):
    c = Client()
    size = os.path.getsize(path)
    r = c.call("POST", f"/api/v2/server/pretrained/{recipe}/uploads", json={"fileName": os.path.basename(path), "sizeBytes": size})
    print("start", r.status_code, r.text[:300])
    up = r.json()
    uid = up["uploadId"]
    off = 0
    with open(path, "rb") as f:
        while True:
            blk = f.read(8 * 1024 * 1024)
            if not blk:
                break
            rr = c.call("PUT", f"/api/v2/server/pretrained/uploads/{uid}", params={"offset": off}, data=blk,
                        headers={"Content-Type": "application/octet-stream"})
            print("chunk", off, rr.status_code, rr.text[:200])
            off += len(blk)
    r = c.call("POST", f"/api/v2/server/pretrained/uploads/{uid}/complete",
               json={"licenceNote": "cross-check on the development server: research use only, file from the vendor's catalogue URL"})
    print("complete", r.status_code, r.text[:600])


if __name__ == "__main__":
    main(*sys.argv[1:3])
