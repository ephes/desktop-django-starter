from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_electron_runtime_seeds_demo_content_only_for_new_packaged_database() -> None:
    runtime = (ROOT / "shells" / "electron" / "main.js").read_text()

    assert "getPackagedDatabasePath" in runtime
    assert 'path.join(app.getPath("userData"), "app.sqlite3")' in runtime
    assert 'runManageCommand(["seed_demo_content"]' in runtime
    assert "shouldSeedDemoContent" in runtime


def test_electron_packaged_children_never_write_bytecode_into_the_bundle() -> None:
    runtime = (ROOT / "shells" / "electron" / "main.js").read_text()

    environment = runtime.split("function getDjangoEnvironment", 1)[1].split("\n}\n", 1)[0]
    assert 'PYTHONDONTWRITEBYTECODE: "1"' in environment
    # migrate, seed_demo_content, runserver and db_worker all use this environment.
    assert runtime.count("env: getDjangoEnvironment(") == 2


def test_electron_smoke_profile_is_isolated_before_single_instance_lock() -> None:
    runtime = (ROOT / "shells" / "electron" / "main.js").read_text()

    isolate = runtime.index('app.setPath("userData", smokeProfileDir)')
    session = runtime.index('app.setPath("sessionData", smokeProfileDir)')
    lock = runtime.index("app.requestSingleInstanceLock()")
    ready = runtime.index("app.whenReady()")
    assert isolate < lock < ready
    assert session < lock
    assert "if (!smokeTest) {\n      win.show();" in runtime
    assert "app.exit(smokeTest ? smokeExitCode : 0);" in runtime
    # A smoke run that cannot isolate its profile or take its lock must fail.
    assert "if (!smokeProfileReady) {\n  app.exit(1);" in runtime
    assert "Another instance holds this smoke profile; failing the run." in runtime
    assert "SMOKE_DEADLINE_MS" in runtime
    assert "clearSmokeDeadline();" in runtime


def test_electron_quit_during_startup_stops_one_shot_manage_commands() -> None:
    runtime = (ROOT / "shells" / "electron" / "main.js").read_text()

    assert "startupCommandProcess = child;" in runtime
    will_quit = runtime.split('app.on("will-quit"', 1)[1]
    assert will_quit.index("await stopManagedProcess(startupCommand);") < will_quit.index(
        "await stopDjango();"
    )
    bootstrap = runtime.split("async function bootstrap()", 1)[1].split("\n}\n", 1)[0]
    assert bootstrap.count("if (quitting) {") == 4
