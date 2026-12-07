"""SQL 移行ツールの起動口（run.bat から .venv の Python で起動する。exe の入口にもする）。"""
from sqltool.main import main

if __name__ == "__main__":
    raise SystemExit(main())
