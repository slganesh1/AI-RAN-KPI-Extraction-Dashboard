import asyncio
import inspect


def pytest_configure(config):
    config.addinivalue_line(
        "markers",
        "asyncio: mark test as asynchronous and run it with asyncio.run()",
    )


def pytest_pyfunc_call(pyfuncitem):
    if "asyncio" not in pyfuncitem.keywords:
        return None
    if not inspect.iscoroutinefunction(pyfuncitem.obj):
        return None

    testargs = {
        name: pyfuncitem.funcargs[name]
        for name in pyfuncitem._fixtureinfo.argnames
    }
    asyncio.run(pyfuncitem.obj(**testargs))
    return True
