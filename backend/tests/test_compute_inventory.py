
def test_inventory_reports_real_cpu_without_invented_gpu():
    from backend.engine.compute_inventory import device_inventory
    result=device_inventory()
    assert result['cpu']['available']
    assert isinstance(result['devices'],list)
    assert 'mig_supported' in result
    for row in result['devices']:
        assert row['uuid'] and row['memory_mb']>0
