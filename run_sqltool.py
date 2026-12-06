"""SQL 移行ツールの起動口（uv run python run_sqltool.py。exe の入口にもする）。"""
from sqltool.main import main

if __name__ == "__main__":
    raise SystemExit(main())
