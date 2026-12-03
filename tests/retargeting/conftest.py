"""Resolve standalone dependencies and explicitly record unavailable Gaia left assets."""
import pytest
from modules.common.paths import add_dependency
add_dependency('dex')

def pytest_collection_modifyitems(items):
    for item in items:
        params = getattr(getattr(item, 'callspec', None), 'params', {})
        if (item.path.name == 'test_optimizer.py' and
                getattr(params.get('robot_name'), 'name', None) == 'gaia' and
                getattr(params.get('hand_type'), 'name', None) == 'left'):
            item.add_marker(pytest.mark.skip(reason='Gaia left-hand configs/assets are unavailable in upstream; three known cases'))
