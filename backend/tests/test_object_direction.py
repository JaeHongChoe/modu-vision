import pytest
from backend.api.routes_annotation import AnnotationItem


def test_direction_validation():
    item=AnnotationItem(type='rotated_bbox',label='part',rotated_bbox=[10,10,8,4,20],direction_deg=350)
    assert item.model_dump()['direction_deg']==350
    with pytest.raises(ValueError):AnnotationItem(type='rotated_bbox',label='part',direction_deg=float('nan'))


def test_direction_labelme_roundtrip_preserves_target_and_axial_geometry():
    from backend.engine.annotation_formats import export_annotations,import_annotations
    rows=[{'file_name':'part.png','width':64,'height':48,'annotations':[{'type':'rotated_bbox','label':'part','rotated_bbox':[20,20,12,8,25],'direction_deg':350}]}]
    payload=export_annotations(rows,'labelme')
    restored=import_annotations(payload,'labelme')[0]['annotations'][0]
    assert restored.get('direction_deg')==350 and restored['rotated_bbox'][4]==25
