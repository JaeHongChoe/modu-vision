"""Controlled failed-journal strings exercise privacy; no real inspection claim."""
import hashlib,json,sqlite3,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[3]))
from PIL import Image

root=Path(sys.argv[1]).resolve();project=Path(json.loads(sys.argv[2])['project_dir']).resolve();assert project.is_relative_to(root)
source=root/'support-originals';source.mkdir();image=source/'owned.png';Image.new('RGB',(16,12),'white').save(image);digest=hashlib.sha256(image.read_bytes()).hexdigest()
print(json.dumps({'source':str(source),'image':str(image),'image_sha256':digest,'forbidden':[str(root),str(image)]}))
