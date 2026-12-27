"""Run by test_config_reload_order.py in a child pytest, in file order. The first test reloads config.py and then
imports a module that copies the reloaded Config and helper; the second checks that conftest's _keep_one_config
put config.py back to the original objects and pointed that module back to them too."""
import importlib
import os
import sys

_original = {}


def test_1_reloads_config_and_a_module_copies_the_new_objects():
    import config
    _original["Config"], _original["helper"] = config.Config, config.support_public_url
    importlib.reload(config)
    assert config.Config is not _original["Config"]
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import config_consumer
    assert config_consumer.Config is config.Config


def test_2_config_and_the_copying_module_are_back_to_the_originals():
    import config
    import config_consumer
    assert config.Config is _original["Config"]
    assert config.support_public_url is _original["helper"]
    assert config_consumer.Config is _original["Config"]
    assert config_consumer.support_public_url is _original["helper"]
