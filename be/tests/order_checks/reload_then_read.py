"""Run by test_config_reload_order.py in a child pytest, in file order: the first test reloads config.py,
the second checks that every module still holds the one Config class config.py has."""
import importlib
import sys


def test_1_reloads_config():
    import config
    importlib.reload(config)


def test_2_every_module_holds_the_same_config():
    import config
    import main  # noqa: F401  (imports the app's modules)
    stale = sorted(name for name, mod in list(sys.modules.items())
                   if mod is not None and isinstance(getattr(mod, "Config", None), type)
                   and getattr(mod.Config, "__module__", "") == "config" and mod.Config is not config.Config)
    assert stale == []
