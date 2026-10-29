import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

def test_cloud_artifacts_shape_and_allowed_rpc():
    chain = json.loads((ROOT / 'coreiot/rulechains/smart_classroom_rulechain.json').read_text(encoding='utf-8'))
    dashboard = json.loads((ROOT / 'coreiot/dashboards/smart_classroom_dashboard.json').read_text(encoding='utf-8'))
    nodes = chain['metadata']['nodes']
    assert chain['metadata']['firstNodeIndex'] == 0
    assert any(n['configuration'].get('alarmType') == 'High Temperature' and 'CreateAlarm' in n['type'] for n in nodes)
    assert any(n['configuration'].get('alarmType') == 'High Temperature' and 'ClearAlarm' in n['type'] for n in nodes)
    assert '>= 32' in nodes[0]['configuration']['jsScript']
    assert '<= 30' in nodes[2]['configuration']['jsScript']
    widgets = dashboard['configuration']['widgets'].values()
    methods = {w['config']['settings']['methodName'] for w in widgets if w['type'] == 'rpc'}
    assert methods == {'set_mode', 'set_temperature_threshold', 'set_automation_policy'}
    assert 'set_light_state' not in json.dumps(chain) + json.dumps(dashboard)
    assert 'set_fan_state' not in json.dumps(chain) + json.dumps(dashboard)
